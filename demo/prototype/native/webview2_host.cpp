// Copyright (c) 2026 LunHeng. Apache-2.0.
// Self-contained native Win32 Microsoft Edge WebView2 host DLL for Tkinter.
// Zero external SDK headers or Python COM callbacks (completely GIL-safe).

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <unknwn.h>
#include <atomic>
#include <string>

namespace {

// Official Microsoft Edge WebView2 COM IIDs (verified against WebView2.h 1.0.2903.40)
const GUID IID_IUnknownLocal = {
    0x00000000, 0x0000, 0x0000, {0xc0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46}};
const GUID IID_EnvCompleted = {
    0x4e8a3389, 0xc9d8, 0x4bd2, {0xb6, 0xb5, 0x12, 0x4f, 0xee, 0x6c, 0xc1, 0x4d}};
const GUID IID_CtrlCompleted = {
    0x6c4819f3, 0xc9b7, 0x4260, {0x81, 0x27, 0xc9, 0xf5, 0xbd, 0xe7, 0xf6, 0x8c}};

typedef HRESULT(STDMETHODCALLTYPE* ReleaseFn)(void*);
typedef HRESULT(STDMETHODCALLTYPE* CreateCtrlFn)(void*, HWND, void*);
typedef HRESULT(STDMETHODCALLTYPE* PutVisibleFn)(void*, BOOL);
typedef HRESULT(STDMETHODCALLTYPE* PutBoundsFn)(void*, RECT);
typedef HRESULT(STDMETHODCALLTYPE* NotifyMovedFn)(void*);
typedef HRESULT(STDMETHODCALLTYPE* CloseCtrlFn)(void*);
typedef HRESULT(STDMETHODCALLTYPE* GetWebViewFn)(void*, void**);
typedef HRESULT(STDMETHODCALLTYPE* GetSettingsFn)(void*, void**);
typedef HRESULT(STDMETHODCALLTYPE* NavigateFn)(void*, LPCWSTR);
typedef HRESULT(STDMETHODCALLTYPE* ExecScriptFn)(void*, LPCWSTR, void*);
typedef HRESULT(STDMETHODCALLTYPE* SimpleCallFn)(void*);
typedef HRESULT(STDMETHODCALLTYPE* PutBoolFn)(void*, BOOL);

typedef HRESULT(STDAPICALLTYPE* CreateEnvInternalFn)(
    bool checkRunningInstance,
    int runtimeType,
    PCWSTR userDataFolder,
    IUnknown* environmentOptions,
    void* environmentCreatedHandler);

template <typename Fn>
inline Fn vtable_fn(void* obj, size_t slot) {
    void** vtbl = *reinterpret_cast<void***>(obj);
    return reinterpret_cast<Fn>(vtbl[slot]);
}

inline void com_release(void*& ptr) {
    if (ptr) {
        vtable_fn<ReleaseFn>(ptr, 2)(ptr);
        ptr = nullptr;
    }
}

struct WebViewHost {
    std::atomic<LONG> refcount{1};
    std::atomic<int> state{0};  // 0 = init, 1 = ready, -1 = error
    std::atomic<LONG> last_hr{S_OK};
    std::atomic<bool> destroyed{false};
    bool visible{true};
    HWND parent{nullptr};
    HMODULE dll{nullptr};
    void* env{nullptr};
    void* ctrl{nullptr};
    void* webview{nullptr};
    std::wstring pending_url;

    void add_ref() { refcount.fetch_add(1, std::memory_order_relaxed); }
    void release() {
        if (refcount.fetch_sub(1, std::memory_order_acq_rel) == 1) {
            delete this;
        }
    }
};

// Pure COM vtable layout: NO virtual destructor (slots must be strictly 0=QI, 1=AddRef, 2=Release, 3=Invoke).
struct HandlerBase : IUnknown {
    LONG refs{1};
    GUID expected_iid;
    WebViewHost* host;

    HandlerBase(const GUID& iid, WebViewHost* h) : expected_iid(iid), host(h) {
        host->add_ref();
    }

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (IsEqualGUID(riid, IID_IUnknownLocal) || IsEqualGUID(riid, expected_iid)) {
            *ppv = static_cast<IUnknown*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    ULONG STDMETHODCALLTYPE AddRef() override {
        return static_cast<ULONG>(InterlockedIncrement(&refs));
    }
    ULONG STDMETHODCALLTYPE Release() override {
        LONG r = InterlockedDecrement(&refs);
        if (r == 0) {
            host->release();
            delete this;
        }
        return static_cast<ULONG>(r);
    }
    virtual HRESULT STDMETHODCALLTYPE Invoke(HRESULT hr, void* result) = 0;
};

struct CtrlHandler final : HandlerBase {
    explicit CtrlHandler(WebViewHost* h) : HandlerBase(IID_CtrlCompleted, h) {}

    HRESULT STDMETHODCALLTYPE Invoke(HRESULT hr, void* ctrl_ptr) override {
        if (host->destroyed.load(std::memory_order_acquire)) {
            if (ctrl_ptr) {
                vtable_fn<CloseCtrlFn>(ctrl_ptr, 24)(ctrl_ptr);
            }
            return S_OK;
        }
        if (FAILED(hr) || !ctrl_ptr) {
            host->last_hr.store(FAILED(hr) ? hr : E_FAIL, std::memory_order_release);
            host->state.store(-1, std::memory_order_release);
            return S_OK;
        }
        vtable_fn<SimpleCallFn>(ctrl_ptr, 1)(ctrl_ptr);  // AddRef
        host->ctrl = ctrl_ptr;

        void* wv_ptr = nullptr;
        HRESULT hr_wv = vtable_fn<GetWebViewFn>(ctrl_ptr, 25)(ctrl_ptr, &wv_ptr);
        if (FAILED(hr_wv) || !wv_ptr) {
            host->last_hr.store(FAILED(hr_wv) ? hr_wv : E_FAIL, std::memory_order_release);
            host->state.store(-1, std::memory_order_release);
            return S_OK;
        }
        host->webview = wv_ptr;

        // Disable bottom-left hover URL bubble for crisp native-app presentation
        void* settings = nullptr;
        if (SUCCEEDED(vtable_fn<GetSettingsFn>(wv_ptr, 3)(wv_ptr, &settings)) && settings) {
            vtable_fn<PutBoolFn>(settings, 10)(settings, FALSE);  // put_IsStatusBarEnabled
            com_release(settings);
        }

        RECT rc{0, 0, 0, 0};
        if (GetClientRect(host->parent, &rc) && rc.right > 0 && rc.bottom > 0) {
            vtable_fn<PutBoundsFn>(ctrl_ptr, 6)(ctrl_ptr, rc);
        }
        vtable_fn<PutVisibleFn>(ctrl_ptr, 4)(ctrl_ptr, host->visible ? TRUE : FALSE);
        if (!host->pending_url.empty()) {
            vtable_fn<NavigateFn>(wv_ptr, 5)(wv_ptr, host->pending_url.c_str());
        }
        host->state.store(1, std::memory_order_release);
        return S_OK;
    }
};

struct EnvHandler final : HandlerBase {
    explicit EnvHandler(WebViewHost* h) : HandlerBase(IID_EnvCompleted, h) {}

    HRESULT STDMETHODCALLTYPE Invoke(HRESULT hr, void* env_ptr) override {
        if (host->destroyed.load(std::memory_order_acquire)) {
            return S_OK;
        }
        if (FAILED(hr) || !env_ptr) {
            host->last_hr.store(FAILED(hr) ? hr : E_FAIL, std::memory_order_release);
            host->state.store(-1, std::memory_order_release);
            return S_OK;
        }
        vtable_fn<SimpleCallFn>(env_ptr, 1)(env_ptr);  // AddRef
        host->env = env_ptr;

        auto* ctrl_handler = new CtrlHandler(host);
        HRESULT hr_c = vtable_fn<CreateCtrlFn>(env_ptr, 3)(env_ptr, host->parent, ctrl_handler);
        ctrl_handler->Release();
        if (FAILED(hr_c)) {
            host->last_hr.store(hr_c, std::memory_order_release);
            host->state.store(-1, std::memory_order_release);
        }
        return S_OK;
    }
};

}  // namespace

extern "C" {

__declspec(dllexport) void* wv2_create(
    HWND parent,
    const wchar_t* dll_path,
    const wchar_t* user_data_dir,
    const wchar_t* initial_url) {
    if (!parent || !dll_path || !user_data_dir) return nullptr;
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);

    HMODULE mod = LoadLibraryW(dll_path);
    if (!mod) return nullptr;
    void* raw_proc = reinterpret_cast<void*>(
        GetProcAddress(mod, "CreateWebViewEnvironmentWithOptionsInternal"));
    auto create_env = reinterpret_cast<CreateEnvInternalFn>(raw_proc);
    if (!create_env) {
        FreeLibrary(mod);
        return nullptr;
    }

    auto* host = new WebViewHost();
    host->parent = parent;
    host->dll = mod;
    if (initial_url) host->pending_url = initial_url;

    auto* env_handler = new EnvHandler(host);
    HRESULT hr = create_env(true, 0, user_data_dir, nullptr, env_handler);
    env_handler->Release();
    if (FAILED(hr)) {
        host->last_hr.store(hr, std::memory_order_release);
        host->state.store(-1, std::memory_order_release);
    }
    return host;
}

__declspec(dllexport) int wv2_state(void* handle) {
    if (!handle) return -1;
    return static_cast<WebViewHost*>(handle)->state.load(std::memory_order_acquire);
}

__declspec(dllexport) long wv2_last_hr(void* handle) {
    if (!handle) return E_POINTER;
    return static_cast<WebViewHost*>(handle)->last_hr.load(std::memory_order_acquire);
}

__declspec(dllexport) void wv2_resize(void* handle) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire) || !host->ctrl) return;
    RECT rc{0, 0, 0, 0};
    if (GetClientRect(host->parent, &rc) && rc.right > 0 && rc.bottom > 0) {
        vtable_fn<PutBoundsFn>(host->ctrl, 6)(host->ctrl, rc);
    }
}

__declspec(dllexport) void wv2_notify_moved(void* handle) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire) || !host->ctrl) return;
    vtable_fn<NotifyMovedFn>(host->ctrl, 23)(host->ctrl);
}

__declspec(dllexport) void wv2_set_visible(void* handle, int visible) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    host->visible = (visible != 0);
    if (host->destroyed.load(std::memory_order_acquire) || !host->ctrl) return;
    vtable_fn<PutVisibleFn>(host->ctrl, 4)(host->ctrl, host->visible ? TRUE : FALSE);
    if (host->visible) {
        wv2_resize(handle);
        wv2_notify_moved(handle);
    }
}

__declspec(dllexport) void wv2_navigate(void* handle, const wchar_t* url) {
    if (!handle || !url) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire)) return;
    host->pending_url = url;
    if (host->webview) {
        vtable_fn<NavigateFn>(host->webview, 5)(host->webview, url);
    }
}

__declspec(dllexport) void wv2_exec_js(void* handle, const wchar_t* script) {
    if (!handle || !script) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire) || !host->webview) return;
    vtable_fn<ExecScriptFn>(host->webview, 29)(host->webview, script, nullptr);
}

__declspec(dllexport) void wv2_reload(void* handle) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire) || !host->webview) return;
    vtable_fn<SimpleCallFn>(host->webview, 31)(host->webview);
}

__declspec(dllexport) void wv2_go_back(void* handle) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire) || !host->webview) return;
    vtable_fn<SimpleCallFn>(host->webview, 40)(host->webview);
}

__declspec(dllexport) void wv2_go_forward(void* handle) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.load(std::memory_order_acquire) || !host->webview) return;
    vtable_fn<SimpleCallFn>(host->webview, 41)(host->webview);
}

__declspec(dllexport) void wv2_destroy(void* handle) {
    if (!handle) return;
    auto* host = static_cast<WebViewHost*>(handle);
    if (host->destroyed.exchange(true, std::memory_order_acq_rel)) return;
    if (host->ctrl) {
        vtable_fn<CloseCtrlFn>(host->ctrl, 24)(host->ctrl);
    }
    com_release(host->webview);
    com_release(host->ctrl);
    com_release(host->env);
    host->release();
}

}  // extern "C"
