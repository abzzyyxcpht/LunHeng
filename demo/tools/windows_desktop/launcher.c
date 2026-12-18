/* Apache-2.0. Run the native desktop workbench in the foreground GUI process. */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

#define CAP 32768
static wchar_t root[CAP], runtime[CAP], dll[CAP], python[CAP], tcl[CAP], tk[CAP];
typedef int (__cdecl *PythonMain)(int, wchar_t **);

static int path(wchar_t *buffer, const wchar_t *relative) {
    return swprintf(buffer, CAP, L"%ls\\%ls", root, relative) > 0;
}

static int failure(void) {
    MessageBoxW(NULL, L"无法载入桌面运行时。请完整解压免安装包，或重新安装论衡。", L"论衡", MB_OK | MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR line, int show) {
    (void)instance; (void)previous; (void)line; (void)show;
    DWORD n = GetModuleFileNameW(NULL, root, CAP);
    if (!n || n >= CAP) return failure();
    wchar_t *slash = wcsrchr(root, L'\\');
    if (!slash) return failure();
    *slash = 0;
    if (!path(runtime, L"runtime") || !path(dll, L"runtime\\python313.dll") ||
        !path(python, L"runtime\\python.exe") || !path(tcl, L"runtime\\tcl\\tcl8.6") ||
        !path(tk, L"runtime\\tcl\\tk8.6")) return failure();
    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32 | LOAD_LIBRARY_SEARCH_USER_DIRS) ||
        !AddDllDirectory(runtime) || !SetEnvironmentVariableW(L"TCL_LIBRARY", tcl) ||
        !SetEnvironmentVariableW(L"TK_LIBRARY", tk) ||
        !SetEnvironmentVariableW(L"LUNHENG_WORKSWARM_PYTHON", python)) return failure();
    HMODULE lib = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!lib) return failure();
    PythonMain run = (PythonMain)(void *)GetProcAddress(lib, "Py_Main");
    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    wchar_t **args = calloc((size_t)argc + 6, sizeof(*args));
    if (!run || !argv || !args) return failure();
    args[0] = python; args[1] = L"-B"; args[2] = L"-X"; args[3] = L"utf8";
    args[4] = L"-m"; args[5] = L"prototype.desktop_app";
    for (int i = 1; i < argc; ++i) args[i + 5] = argv[i];
    int result = run(argc + 5, args);
    if (result && result != 2) failure();
    LocalFree(argv);
    free(args);
    return result;
}
