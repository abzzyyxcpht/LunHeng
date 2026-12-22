'use strict';
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let currentStatus = null;
  let mutation = 0, busy = false;
  function setBusy(on) {
    busy = on;
    for (const id of ['cfg-save','cfg-test','cfg-clear-key','cfg-provider','cfg-protocol','cfg-base-url','cfg-model','cfg-api-key'])
      if ($(id)) $(id).disabled = on;
    $('model-preset-grid')?.querySelectorAll('button').forEach(button => { button.disabled = on; });
  }
  function confirmDestination(payload, saving) {
    const dest = payload.base_url.replace(/\/+$/, '');
    if (!currentStatus?.configured || dest === currentStatus.base_url ||
        payload.api_key && (!saving || !currentStatus.environment_key)) return true;
    if (!window.confirm('将当前凭据用于以下新服务地址？\n' + dest)) return false;
    payload.reuse_key_for = dest;
    return true;
  }

  let liveActivityModel = null;
  window.lunhengSetModelActivity = (active, modelName) => {
    liveActivityModel = active ? (modelName || currentStatus?.model || '模型') : null;
    if (currentStatus) renderTopbar(currentStatus);
  };

  function renderTopbar(data) {
    const badge = $('cmd-model-badge');
    const label = $('cmd-model-label');
    if (!badge || !label) return;
    const configured = Boolean(data && data.configured);
    if (liveActivityModel) {
      badge.classList.toggle('is-live', true);
      label.textContent = `${liveActivityModel} · 在线调用中`;
    } else {
      badge.classList.toggle('is-live', false);
      label.textContent = configured ? '模型已配置 · 当前空闲' : 'openJiuwen 离线编排';
    }
    badge.title = configured
      ? `openJiuwen 模型已配置：${data.provider} · ${data.model}（${data.protocol}）；在线调用时此处显示实时状态`
      : '当前零密钥离线模式；点击配置 openJiuwen 多协议模型引擎';
  }

  function renderSettings(data) {
    currentStatus = data;
    renderTopbar(data);
    const pill = $('model-engine-pill');
    if (pill) {
      pill.textContent = data.configured ? `已配置 · ${data.environment_key ? '环境变量' : 'DPAPI'}` : '未配置密钥（离线可用）';
      pill.className = 'pill ' + (data.configured ? 'resolved' : 'neutral');
    }
    if ($('cfg-provider')) $('cfg-provider').value = data.provider || '';
    if ($('cfg-protocol')) $('cfg-protocol').value = data.protocol || 'openai';
    if ($('cfg-base-url')) $('cfg-base-url').value = data.base_url || '';
    if ($('cfg-model')) $('cfg-model').value = data.model || '';
    const grid = $('model-preset-grid');
    if (grid && Array.isArray(data.presets)) {
      grid.innerHTML = data.presets.map(preset => {
        const active = preset.base_url === data.base_url && preset.model === data.model;
        return `<button type="button" class="preset-card ${active ? 'active' : ''}" data-preset="${esc(preset.id)}">
          <b>${esc(preset.label)}</b>
          <small>${esc(preset.model)} · ${esc(preset.note)}</small>
        </button>`;
      }).join('');
      grid.querySelectorAll('[data-preset]').forEach(btn => {
        btn.onclick = () => {
          const hit = data.presets.find(p => p.id === btn.dataset.preset);
          if (!hit) return;
          $('cfg-provider').value = hit.provider;
          $('cfg-protocol').value = hit.protocol;
          $('cfg-base-url').value = hit.base_url;
          $('cfg-model').value = hit.model;
          grid.querySelectorAll('.preset-card').forEach(el => el.classList.toggle('active', el === btn));
          $('cfg-status').textContent = `已填充「${hit.label}」模板，点击「保存配置与密钥」生效。`;
        };
      });
    }
  }

  async function refresh() {
    const ticket = ++mutation;
    try {
      const resp = await fetch('/api/model-config', {cache: 'no-store'});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const data = await resp.json();
      if (ticket === mutation && !busy) renderSettings(data);
    } catch (error) {
      if (ticket === mutation && !busy) $('cfg-status').textContent = '模型设置读取失败：' + error.message;
    }
  }

  async function save() {
    if (busy) return;
    const status = $('cfg-status');
    const payload = {
      provider: ($('cfg-provider')?.value || '').trim(),
      protocol: $('cfg-protocol')?.value || 'openai',
      base_url: ($('cfg-base-url')?.value || '').trim(),
      model: ($('cfg-model')?.value || '').trim(),
    };
    const keyVal = ($('cfg-api-key')?.value || '').trim();
    if (keyVal) payload.api_key = keyVal;
    if (!confirmDestination(payload, true)) return;
    mutation++; setBusy(true);
    status.textContent = '正在校验并安全保存至本机配置与 DPAPI 密钥库…';
    try {
      const data = await api('/api/model-config', payload);
      if ($('cfg-api-key')) $('cfg-api-key').value = '';
      renderSettings(data);
      status.textContent = `已保存：${data.provider} · ${data.model}（${data.environment_key ? '运行时优先使用环境变量' : data.configured ? '本机 DPAPI 凭据可用' : '尚未设置密钥'}）。`;
      if (typeof loadModelStatus === 'function') loadModelStatus();
      toast('openJiuwen 模型引擎配置已更新');
    } catch (err) {
      status.textContent = '保存失败：' + err.message;
    } finally { setBusy(false); }
  }

  async function testConn() {
    if (busy) return;
    const status = $('cfg-status');
    const payload = {
      provider: ($('cfg-provider')?.value || '').trim(),
      protocol: $('cfg-protocol')?.value || 'openai',
      base_url: ($('cfg-base-url')?.value || '').trim(),
      model: ($('cfg-model')?.value || '').trim(),
    };
    const keyVal = ($('cfg-api-key')?.value || '').trim();
    if (keyVal) payload.api_key = keyVal;
    if (!confirmDestination(payload, false)) return;
    mutation++; setBusy(true);
    status.textContent = '正在通过 openjiuwen.core.foundation.llm 发起单次连通性测试…';
    try {
      const data = await api('/api/model-test', payload);
      status.textContent = `连通成功！模型 ${data.model} 响应正常，延迟 ${data.elapsed_ms} ms（${data.sdk}）。`;
      toast('模型连通性测试通过');
    } catch (err) {
      status.textContent = '连通性测试失败：' + err.message;
    } finally { setBusy(false); }
  }

  async function clearKey() {
    if (busy || !window.confirm('清除当前 Windows 用户保存的论衡模型凭据？')) return;
    mutation++; setBusy(true);
    const status = $('cfg-status');
    try {
      const data = await api('/api/model-config', {clear_key: true});
      $('cfg-api-key').value = '';
      renderSettings(data);
      status.textContent = '已清除本机保存的 DPAPI 密钥（如设置了环境变量 LUNHENG_API_KEY 需另行移除）。';
      if (typeof loadModelStatus === 'function') loadModelStatus();
    } catch (err) {
      status.textContent = '清除失败：' + err.message;
    } finally { setBusy(false); }
  }

  if ($('cfg-save')) $('cfg-save').onclick = save;
  if ($('cfg-test')) $('cfg-test').onclick = testConn;
  if ($('cfg-clear-key')) $('cfg-clear-key').onclick = clearKey;
  if ($('cmd-model-badge')) $('cmd-model-badge').onclick = () => showTab('settings');

  // Collapsible sidebar button + '[' / ']' shortcut for distraction-free editorial reading
  const sidebarBtn = $('toggle-sidebar');
  const toggleSidebar = force => {
    const collapsed = typeof force === 'boolean' ? force : !document.body.classList.contains('sidebar-collapsed');
    document.body.classList.toggle('sidebar-collapsed', collapsed);
    if (sidebarBtn) sidebarBtn.setAttribute('aria-pressed', String(collapsed));
  };
  if (sidebarBtn) sidebarBtn.onclick = () => toggleSidebar();
  document.addEventListener('keydown', e => {
    if (e.defaultPrevented || e.isComposing || e.repeat || e.target.isContentEditable ||
        document.querySelector('dialog[open], #investigator-drawer.open') ||
        e.target.closest?.('input, textarea, select, [role="textbox"]') ||
        e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === '[') toggleSidebar(true);
    else if (e.key === ']') toggleSidebar(false);
  });

  // 1-click quick light/dark theme toggle in sidebar footer (syncs with display_preferences radios)
  const quickThemeBtn = $('quick-theme-toggle');
  const syncThemeBtnLabel = () => {
    if (!quickThemeBtn) return;
    const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    quickThemeBtn.textContent = isDark ? '☀ 浅色' : '☾ 深色';
  };
  if (quickThemeBtn) {
    quickThemeBtn.onclick = () => {
      const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
      const target = document.querySelector(`input[name="theme"][value="${isDark ? 'light' : 'dark'}"]`);
      if (target) {
        target.click();
      } else {
        document.documentElement.setAttribute('data-theme', isDark ? 'light' : 'dark');
      }
      setTimeout(syncThemeBtnLabel, 30);
    };
    document.querySelectorAll('input[name="theme"]').forEach(el => {
      el.addEventListener('change', () => setTimeout(syncThemeBtnLabel, 30));
    });
    syncThemeBtnLabel();
  }

  window.lunhengModelSettings = {refresh, getStatus: () => currentStatus, toggleSidebar};
  refresh();
})();
