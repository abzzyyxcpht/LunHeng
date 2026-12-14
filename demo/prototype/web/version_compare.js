'use strict';
(() => {
  const STYLE_ID = 'lh-ver-cmp-styles';
  const PANEL_ID = 'version-compare-panel';
  const API_SESSIONS = '/api/sessions';
  const API_COMPARE = '/api/sessions/compare';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const SEVERITY_LABELS = Object.freeze({high: '高风险', medium: '中风险', low: '低风险'});
  const STATUS_LABELS = Object.freeze({
    confirmed: '已确认',
    unverified: '待核实',
    needs_verification: '待核实',
    resolved: '已解决',
    clear: '已通过',
    closed: '已关闭',
    absent: '新版本已消除',
  });
  const FILE_STATUS_LABELS = Object.freeze({
    modified: '已修改',
    added: '新增',
    removed: '已移除',
    unchanged: '未变化',
  });

  const viewState = {
    sessions: [],
    loadingSessions: false,
    comparing: false,
    lastResult: null,
    requestSeq: 0,
    mounted: false,
  };

  function notify(message) {
    if (typeof toast === 'function') {
      toast(message);
      return;
    }
    const el = byId('toast');
    if (!el) return;
    el.textContent = message;
    el.hidden = false;
    clearTimeout(notify._timer);
    notify._timer = setTimeout(() => { el.hidden = true; }, 3200);
  }

  function formatTime(value) {
    if (!value) return '';
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return '';
    return date.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function shortHash(value, len = 12) {
    const s = String(value || '').trim();
    if (!s) return '—';
    return s.length > len ? s.slice(0, len) : s;
  }

  function signedNum(n) {
    const num = Number(n);
    if (!Number.isFinite(num)) return '—';
    return num > 0 ? `+${num}` : String(num);
  }

  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${PANEL_ID}, #${PANEL_ID} * {
        box-sizing: border-box;
      }
      #${PANEL_ID} {
        margin: 0 0 var(--space-4);
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        box-shadow: var(--shadow);
        color: var(--text);
        font-family: var(--font-body);
        font-weight: 400;
        min-width: 0;
        max-width: 100%;
        overflow: hidden;
      }
      #${PANEL_ID} strong,
      #${PANEL_ID} b {
        font-weight: 600;
      }
      .vc-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-4) var(--space-5) var(--space-3);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }
      .vc-head-copy {
        min-width: 0;
        flex: 1 1 240px;
      }
      .vc-head-copy h2 {
        margin: 0 0 var(--space-1);
        font-family: var(--font-display);
        font-size: 16px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
      }
      .vc-head-copy p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .vc-head-badges {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: var(--space-2);
      }
      .vc-pill {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 4px 11px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11.5px;
        line-height: 1.35;
        font-weight: 500;
        flex-shrink: 0;
        white-space: nowrap;
        max-width: 100%;
      }
      .vc-pill.is-accent {
        border-color: rgba(var(--purple-rgb), 0.32);
        background: var(--accent-soft);
        color: var(--accent);
      }
      .vc-pill.is-agent {
        border-color: rgba(var(--agent-rgb), 0.32);
        background: var(--agent-soft);
        color: var(--agent);
      }
      .vc-pill.is-success {
        border-color: rgba(var(--green-rgb), 0.34);
        background: var(--success-soft);
        color: var(--success);
      }
      .vc-pill.is-danger {
        border-color: rgba(var(--mark-rgb), 0.34);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .vc-pill.is-warning {
        border-color: rgba(var(--warning-rgb), 0.38);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .vc-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }
      .vc-controls {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .vc-select-row {
        display: grid;
        grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
        gap: var(--space-2);
        align-items: end;
        min-width: 0;
      }
      .vc-field {
        display: flex;
        flex-direction: column;
        gap: var(--space-1);
        min-width: 0;
      }
      .vc-field label {
        font-size: 12px;
        line-height: 1.35;
        font-weight: 500;
        color: var(--text-secondary);
      }
      .vc-field select {
        width: 100%;
        min-width: 0;
        height: 36px;
        padding: 0 10px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font-family: var(--font-body);
        font-size: 13px;
        font-weight: 400;
        text-overflow: ellipsis;
      }
      .vc-field select:focus-visible,
      .vc-btn:focus-visible,
      .vc-details summary:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      .vc-action-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: var(--space-2);
        min-width: 0;
      }
      .vc-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 34px;
        padding: 6px 13px;
        border-radius: var(--radius-s);
        border: 1px solid var(--control-border);
        background: var(--surface);
        color: var(--text);
        font-family: var(--font-body);
        font-size: 13px;
        line-height: 1.35;
        font-weight: 500;
        cursor: pointer;
        transition: background-color var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
        max-width: 100%;
      }
      .vc-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }
      .vc-btn:disabled {
        opacity: 0.52;
        cursor: not-allowed;
      }
      .vc-btn-primary {
        border-color: var(--accent);
        background: var(--accent);
        color: var(--on-accent);
        font-weight: 600;
      }
      .vc-btn-primary:hover:not(:disabled) {
        border-color: var(--accent-hover);
        background: var(--accent-hover);
      }
      .vc-btn-soft {
        border-color: rgba(var(--purple-rgb), 0.34);
        background: var(--accent-soft);
        color: var(--accent);
        font-weight: 500;
      }
      .vc-btn-soft:hover:not(:disabled) {
        border-color: var(--accent);
        background: var(--accent-soft);
      }
      .vc-btn-swap {
        height: 36px;
        padding: 0 10px;
        font-size: 12.5px;
        white-space: nowrap;
      }
      .vc-status {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
        min-height: 18px;
      }
      .vc-status.is-error {
        padding: 8px 12px;
        border: 1px solid rgba(var(--mark-rgb), 0.34);
        border-radius: var(--radius-s);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .vc-empty {
        padding: var(--space-4);
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
      }
      .vc-empty h3 {
        margin: 0;
        font-size: 14px;
        line-height: 1.4;
        font-weight: 600;
        color: var(--text);
      }
      .vc-empty p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
      }
      .vc-verdict-bar {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: var(--space-3);
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .vc-verdict-copy {
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 0;
        flex: 1 1 260px;
      }
      .vc-version-pair {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 12.5px;
        line-height: 1.45;
        color: var(--text);
        min-width: 0;
      }
      .vc-ver-tag {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 3px 9px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .vc-ver-tag code {
        font-family: var(--font-mono);
        font-size: 11px;
        color: var(--text-muted);
      }
      .vc-verdict-summary {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .vc-kpi-strip {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: var(--space-3);
        min-width: 0;
      }
      .vc-kpi-card {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding: var(--space-3) var(--space-3);
        border: 1px solid var(--border);
        border-top-width: 2px;
        border-radius: var(--radius-s);
        background: var(--surface);
        min-width: 0;
      }
      .vc-kpi-card.is-success {
        border-top-color: var(--success);
      }
      .vc-kpi-card.is-danger {
        border-top-color: var(--danger);
      }
      .vc-kpi-card.is-warning {
        border-top-color: var(--warning);
      }
      .vc-kpi-card.is-accent {
        border-top-color: var(--accent);
      }
      .vc-kpi-label {
        font-size: 12px;
        line-height: 1.35;
        font-weight: 500;
        color: var(--text-secondary);
      }
      .vc-kpi-value {
        font-family: var(--font-display);
        font-size: 20px;
        line-height: 1.25;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        color: var(--text);
        overflow-wrap: anywhere;
      }
      .vc-kpi-card.is-success .vc-kpi-value { color: var(--success); }
      .vc-kpi-card.is-danger .vc-kpi-value { color: var(--danger); }
      .vc-kpi-card.is-warning .vc-kpi-value { color: var(--warning); }
      .vc-kpi-card.is-accent .vc-kpi-value { color: var(--accent); }
      .vc-kpi-sub {
        font-size: 11.5px;
        line-height: 1.45;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }
      .vc-delta-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: var(--space-3);
        min-width: 0;
      }
      .vc-col {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .vc-col-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        padding-bottom: var(--space-2);
        border-bottom: 1px solid var(--border);
      }
      .vc-col-head h3 {
        margin: 0;
        font-size: 13.5px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
      }
      .vc-finding-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }
      .vc-finding-card {
        display: flex;
        flex-direction: column;
        gap: 6px;
        padding: 10px 11px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        min-width: 0;
      }
      .vc-finding-meta {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 5px;
        min-width: 0;
      }
      .vc-finding-id {
        font-family: var(--font-mono);
        font-size: 11px;
        line-height: 1.35;
        color: var(--text-muted);
        word-break: break-all;
      }
      .vc-finding-title {
        margin: 0;
        font-size: 13px;
        line-height: 1.4;
        font-weight: 600;
        color: var(--text);
        overflow-wrap: anywhere;
      }
      .vc-finding-detail {
        margin: 0;
        font-size: 12px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .vc-finding-anchors {
        display: flex;
        flex-wrap: wrap;
        gap: 5px;
      }
      .vc-anchor-chip {
        display: inline-flex;
        padding: 2px 7px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11px;
        line-height: 1.35;
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .vc-col-empty {
        margin: 0;
        padding: var(--space-3) var(--space-2);
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-muted);
        text-align: center;
      }
      .vc-files-box {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .vc-files-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: var(--space-2);
      }
      .vc-files-head h3 {
        margin: 0;
        font-size: 13.5px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
      }
      .vc-file-badges {
        display: flex;
        flex-wrap: wrap;
        gap: var(--space-2);
        min-width: 0;
      }
      .vc-file-badge {
        display: inline-flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        padding: 6px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font-size: 12px;
        line-height: 1.4;
        max-width: 100%;
        min-width: 0;
      }
      .vc-file-badge code {
        font-family: var(--font-mono);
        font-size: 11px;
        color: var(--text-secondary);
        word-break: break-all;
      }
      .vc-details {
        font-size: 12px;
        color: var(--text-secondary);
      }
      .vc-details summary {
        cursor: pointer;
        font-weight: 500;
        color: var(--accent);
        padding: 2px 0;
      }
      .vc-hash-table {
        margin-top: var(--space-2);
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .vc-hash-row {
        display: flex;
        flex-direction: column;
        gap: 2px;
        padding: 6px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-family: var(--font-mono);
        font-size: 11px;
        color: var(--text-secondary);
        word-break: break-all;
      }
      .vc-scope-note {
        margin: 0;
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12px;
        line-height: 1.55;
        color: var(--text-muted);
      }
      @media (max-width: 1080px) {
        .vc-delta-grid {
          grid-template-columns: 1fr;
        }
      }
      @media (max-width: 780px) {
        .vc-kpi-strip {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .vc-select-row {
          grid-template-columns: 1fr;
        }
        .vc-btn-swap {
          width: 100%;
        }
      }
      @media (max-width: 460px) {
        .vc-head,
        .vc-body {
          padding-left: var(--space-3);
          padding-right: var(--space-3);
        }
        .vc-controls,
        .vc-files-box,
        .vc-verdict-bar {
          padding: var(--space-3);
        }
        .vc-kpi-strip {
          grid-template-columns: 1fr;
        }
        .vc-action-row .vc-btn {
          width: 100%;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .vc-btn {
          transition: none;
        }
      }
    `;
    document.head.appendChild(style);
  }

  function setStatus(message, isError = false) {
    const el = byId('vc-status');
    if (!el) return;
    el.textContent = message || '';
    el.classList.toggle('is-error', Boolean(isError));
  }

  function updateControlsDisabled() {
    const leftSel = byId('vc-left-select');
    const rightSel = byId('vc-right-select');
    const cmpBtn = byId('vc-compare-btn');
    const swapBtn = byId('vc-swap-btn');
    const demoBtn = byId('vc-demo-btn');
    const refreshBtn = byId('vc-refresh-btn');
    const hasEnough = viewState.sessions.length >= 2;
    const busyNow = viewState.comparing;

    if (leftSel) leftSel.disabled = !hasEnough || busyNow;
    if (rightSel) rightSel.disabled = !hasEnough || busyNow;
    if (swapBtn) swapBtn.disabled = !hasEnough || busyNow;
    if (cmpBtn) {
      const same = leftSel && rightSel && leftSel.value && leftSel.value === rightSel.value;
      cmpBtn.disabled = !hasEnough || busyNow || Boolean(same);
    }
    if (demoBtn) demoBtn.disabled = busyNow;
    if (refreshBtn) refreshBtn.disabled = viewState.loadingSessions || busyNow;
  }

  function renderSessionOptions() {
    const leftSel = byId('vc-left-select');
    const rightSel = byId('vc-right-select');
    if (!leftSel || !rightSel) return;

    const prevLeft = leftSel.value;
    const prevRight = rightSel.value;
    const list = viewState.sessions;

    if (list.length < 2) {
      const hint = list.length === 0
        ? '暂无已保存会话（可直接点击下方 QASPER 一键对比）'
        : '仅 1 份已保存会话，再保存 1 份即可跨会话对比';
      leftSel.innerHTML = `<option value="">${esc(hint)}</option>`;
      rightSel.innerHTML = `<option value="">${esc(hint)}</option>`;
      updateControlsDisabled();
      return;
    }

    const opts = list.map(item => {
      const when = formatTime(item.saved_at);
      const label = `${item.title || '未命名稿件'} · v${item.version ?? '—'}${when ? ' · ' + when : ''}`;
      return `<option value="${esc(item.id)}">${esc(label)}</option>`;
    }).join('');

    leftSel.innerHTML = opts;
    rightSel.innerHTML = opts;

    const ids = new Set(list.map(x => x.id));
    // list is ordered newest-first: default A (earlier) = index 1, B (later) = index 0
    leftSel.value = ids.has(prevLeft) ? prevLeft : list[1].id;
    rightSel.value = ids.has(prevRight) ? prevRight : list[0].id;
    if (leftSel.value === rightSel.value && list.length >= 2) {
      leftSel.value = list[1].id;
      rightSel.value = list[0].id;
    }
    updateControlsDisabled();
  }

  async function refreshSessions() {
    if (viewState.loadingSessions) return viewState.sessions;
    viewState.loadingSessions = true;
    updateControlsDisabled();
    try {
      const response = await fetch(API_SESSIONS, {method: 'GET', cache: 'no-store'});
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const data = await response.json();
      viewState.sessions = Array.isArray(data.sessions) ? data.sessions : [];
      renderSessionOptions();
    } catch (_) {
      viewState.sessions = [];
      renderSessionOptions();
    } finally {
      viewState.loadingSessions = false;
      updateControlsDisabled();
    }
    return viewState.sessions;
  }

  function renderFindingCard(item, kind) {
    const sev = String(item.severity || 'medium').toLowerCase();
    const sevTone = sev === 'high' ? 'is-danger' : (sev === 'medium' ? 'is-warning' : '');
    const statusBefore = STATUS_LABELS[item.status_before] || item.status_before || '—';
    const statusAfter = STATUS_LABELS[item.status_after] || item.status_after || '—';

    let transitionPill = '';
    if (kind === 'resolved') {
      transitionPill = `<span class="vc-pill is-success">${esc(statusBefore)} → ${esc(statusAfter)}</span>`;
    } else if (kind === 'new') {
      const regLabel = item.regression_kind === 'reopened' ? '重开回归' : '新增回归';
      transitionPill = `<span class="vc-pill is-danger">${esc(regLabel)} · ${esc(statusAfter)}</span>`;
    } else {
      const tone = item.bucket_after === 'confirmed' ? 'is-danger' : 'is-warning';
      const label = item.status_changed ? `${statusBefore} → ${statusAfter}` : statusAfter;
      transitionPill = `<span class="vc-pill ${tone}">${esc(label)}</span>`;
    }

    const anchors = (kind === 'resolved' ? item.anchors_before : item.anchors_after) || [];
    const anchorHtml = anchors.length
      ? `<div class="vc-finding-anchors">${anchors.slice(0, 3).map(a => {
        const txt = a.label || a.paragraph_id || a.ref || '锚点';
        const src = a.source_path ? ` (${a.source_path}${a.source_line_start ? ':' + a.source_line_start : ''})` : '';
        return `<span class="vc-anchor-chip">${esc(txt + src)}</span>`;
      }).join('')}</div>`
      : '';

    return `<article class="vc-finding-card">
      <div class="vc-finding-meta">
        ${transitionPill}
        <span class="vc-pill ${sevTone}">${esc(SEVERITY_LABELS[sev] || sev)}</span>
        <span class="vc-pill">${esc(item.role_label || item.role || '规则')}</span>
      </div>
      <h4 class="vc-finding-title">${esc(item.title || item.id)}</h4>
      <code class="vc-finding-id">${esc(item.id)}</code>
      ${item.detail ? `<p class="vc-finding-detail">${esc(item.detail)}</p>` : ''}
      ${anchorHtml}
    </article>`;
  }

  function renderSourceFileChanges(sfc) {
    if (!sfc || !sfc.available) {
      return `<section class="vc-files-box" aria-label="源文件 SHA-256 变更追踪">
        <div class="vc-files-head">
          <h3>源文件 SHA-256 指纹追踪</h3>
          <span class="vc-pill">未附带逐文件映射</span>
        </div>
        <p class="vc-finding-detail">当前两份快照未提供可比对的 source_files 哈希表（多文件 LaTeX ZIP 工程或带归档指纹的会话会自动展示逐文件 SHA-256 差异）。</p>
      </section>`;
    }

    const changed = []
      .concat(sfc.modified || [], sfc.added || [], sfc.removed || []);
    const unchanged = sfc.unchanged || [];

    const badgesHtml = changed.length
      ? `<div class="vc-file-badges">${changed.map(entry => {
        const tone = entry.status === 'modified' ? 'is-warning' : (entry.status === 'added' ? 'is-accent' : 'is-danger');
        const label = FILE_STATUS_LABELS[entry.status] || entry.status;
        const hashText = entry.status === 'modified'
          ? `${shortHash(entry.before_sha256, 10)} → ${shortHash(entry.after_sha256, 10)}`
          : (entry.after_sha256 ? shortHash(entry.after_sha256, 12) : shortHash(entry.before_sha256, 12));
        const fullTitle = `${entry.path} | before: ${entry.before_sha256 || '—'} | after: ${entry.after_sha256 || '—'}`;
        return `<span class="vc-file-badge" title="${esc(fullTitle)}">
          <span class="vc-pill ${tone}">${esc(label)}</span>
          <strong>${esc(entry.path)}</strong>
          <code>${esc(hashText)}</code>
        </span>`;
      }).join('')}</div>`
      : '<p class="vc-finding-detail">所有已追踪源文件的 SHA-256 指纹完全一致，未发现文件内容变更。</p>';

    const detailsRows = changed.map(entry =>
      `<div class="vc-hash-row"><strong>${esc(entry.path)} [${esc(entry.status)}]</strong><span>A: ${esc(entry.before_sha256 || '—')}</span><span>B: ${esc(entry.after_sha256 || '—')}</span></div>`
    ).join('') + unchanged.map(entry =>
      `<div class="vc-hash-row"><span>${esc(entry.path)} [unchanged]</span><span>SHA-256: ${esc(entry.before_sha256 || '—')}</span></div>`
    ).join('');

    return `<section class="vc-files-box" aria-label="源文件 SHA-256 变更追踪">
      <div class="vc-files-head">
        <h3>源文件 SHA-256 指纹变更</h3>
        <div class="vc-head-badges">
          <span class="vc-pill ${sfc.changed_count > 0 ? 'is-warning' : 'is-success'}">变更 ${esc(sfc.changed_count)} 个</span>
          <span class="vc-pill">未变化 ${esc(sfc.unchanged_count)} 个</span>
        </div>
      </div>
      ${badgesHtml}
      <details class="vc-details">
        <summary>查看完整 64 位 SHA-256 指纹清单（共 ${esc(changed.length + unchanged.length)} 个文件）</summary>
        <div class="vc-hash-table">${detailsRows}</div>
      </details>
    </section>`;
  }

  function exportMarkdown(result = viewState.lastResult) {
    if (!result || typeof result.markdown_report !== 'string' || !result.markdown_report.trim()) {
      notify('请先执行一次跨版本对比再导出审计单。');
      return false;
    }
    const modeSlug = result.mode === 'qasper_demo' ? 'qasper-demo' : 'sessions';
    const filename = `lunheng-version-compare-${modeSlug}.md`;
    if (typeof downloadText === 'function') {
      downloadText(result.markdown_report, 'text/markdown;charset=utf-8', filename);
    } else {
      const blob = new Blob([result.markdown_report], {type: 'text/markdown;charset=utf-8'});
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1200);
    }
    notify('已导出跨版本演进审计单 (.md)');
    return true;
  }

  function renderResult(result) {
    const container = byId('vc-results');
    const modeBadge = byId('vc-mode-badge');
    if (!container) return;

    if (!result) {
      if (modeBadge) {
        modeBadge.textContent = '待对比 · 0 模型调用';
        modeBadge.className = 'vc-pill is-accent';
      }
      container.innerHTML = `<div class="vc-empty">
        <h3>随时一键验证跨版本冲突收敛</h3>
        <p>即使本机尚未保存任何会话，也可直接点击上方 <strong>⚡ 一键对比 QASPER 实稿初稿 vs 修复稿</strong>，实时运行确定性规则引擎对比多文件 LaTeX 工程（0 次 LLM 调用、0 外部联网），查看冲突关闭、零回归证明与逐文件 SHA-256 指纹差异。</p>
      </div>`;
      return;
    }

    const left = result.left || {};
    const right = result.right || {};
    const m = result.metrics || {};
    const verdict = result.verdict || {};
    const resolved = Array.isArray(result.resolved_findings) ? result.resolved_findings : [];
    const added = Array.isArray(result.new_findings) ? result.new_findings : [];
    const persistent = Array.isArray(result.persistent_findings) ? result.persistent_findings : [];
    const anchorBefore = m.anchor_coverage_before || {};
    const anchorAfter = m.anchor_coverage_after || {};
    const anchorDelta = m.anchor_coverage_delta || {};

    if (modeBadge) {
      modeBadge.textContent = result.mode === 'qasper_demo' ? 'QASPER 实稿对比 · 0 LLM' : '已保存会话对比 · 0 LLM';
      modeBadge.className = 'vc-pill is-agent';
    }

    const verdictTone = verdict.code === 'improved'
      ? 'is-success'
      : (verdict.code === 'regressed' ? 'is-danger' : (verdict.code === 'mixed' ? 'is-warning' : ''));

    const anchorValueText = (anchorBefore.denominator > 0 || anchorAfter.denominator > 0)
      ? `${anchorBefore.numerator ?? 0}/${anchorBefore.denominator ?? 0} → ${anchorAfter.numerator ?? 0}/${anchorAfter.denominator ?? 0}`
      : '0/0（无分母）';

    const anchorSubText = anchorDelta.reason
      ? anchorDelta.reason
      : `${anchorBefore.display || '—'} → ${anchorAfter.display || '—'}（${signedNum(anchorDelta.percent_points)} pp）`;

    const leftHashShort = shortHash(left.input_hash || left.chain_head, 10);
    const rightHashShort = shortHash(right.input_hash || right.chain_head, 10);

    container.innerHTML = `
      <div class="vc-verdict-bar">
        <div class="vc-verdict-copy">
          <div class="vc-version-pair">
            <span class="vc-pill ${verdictTone}">${esc(verdict.label || '对比完成')}</span>
            <span class="vc-ver-tag" title="${esc(left.input_hash || '')}">
              <strong>A: ${esc(left.title || '基准版本')}</strong>
              <code>v${esc(left.version ?? '—')} · #${esc(leftHashShort)}</code>
            </span>
            <span aria-hidden="true">→</span>
            <span class="vc-ver-tag" title="${esc(right.input_hash || '')}">
              <strong>B: ${esc(right.title || '对比版本')}</strong>
              <code>v${esc(right.version ?? '—')} · #${esc(rightHashShort)}</code>
            </span>
          </div>
          <p class="vc-verdict-summary">${esc(verdict.summary || '')}</p>
        </div>
        <button type="button" class="vc-btn vc-btn-soft" id="vc-export-md">⬇️ 导出版本演进审计单 (.md)</button>
      </div>

      <div class="vc-kpi-strip" role="region" aria-label="跨版本关键指标变化">
        <div class="vc-kpi-card ${resolved.length > 0 ? 'is-success' : ''}">
          <span class="vc-kpi-label">已关闭冲突</span>
          <span class="vc-kpi-value">${esc(resolved.length)}</span>
          <span class="vc-kpi-sub">已确认：${esc(m.confirmed_before ?? 0)} → ${esc(m.confirmed_after ?? 0)}（${esc(signedNum(m.confirmed_delta ?? 0))}）</span>
        </div>
        <div class="vc-kpi-card ${added.length > 0 ? 'is-danger' : 'is-success'}">
          <span class="vc-kpi-label">新增回归</span>
          <span class="vc-kpi-value">${esc(added.length)}</span>
          <span class="vc-kpi-sub">${added.length === 0 ? '未引入新增或重开冲突' : '存在新增或重开工单，需复核'}</span>
        </div>
        <div class="vc-kpi-card ${persistent.length > 0 ? 'is-warning' : ''}">
          <span class="vc-kpi-label">仍待核实</span>
          <span class="vc-kpi-value">${esc(persistent.length)}</span>
          <span class="vc-kpi-sub">待核实：${esc(m.needs_verification_before ?? 0)} → ${esc(m.needs_verification_after ?? 0)}（${esc(signedNum(m.needs_verification_delta ?? 0))}）</span>
        </div>
        <div class="vc-kpi-card is-accent">
          <span class="vc-kpi-label">锚点覆盖变化</span>
          <span class="vc-kpi-value">${esc(anchorValueText)}</span>
          <span class="vc-kpi-sub">${esc(anchorSubText)}</span>
        </div>
      </div>

      <div class="vc-delta-grid" role="region" aria-label="工单演进明细">
        <section class="vc-col">
          <div class="vc-col-head">
            <h3>已关闭冲突</h3>
            <span class="vc-pill ${resolved.length > 0 ? 'is-success' : ''}">${esc(resolved.length)} 项</span>
          </div>
          <div class="vc-finding-list">
            ${resolved.length
              ? resolved.map(item => renderFindingCard(item, 'resolved')).join('')
              : '<p class="vc-col-empty">本轮对比暂无已关闭工单。</p>'}
          </div>
        </section>

        <section class="vc-col">
          <div class="vc-col-head">
            <h3>新增回归</h3>
            <span class="vc-pill ${added.length > 0 ? 'is-danger' : 'is-success'}">${esc(added.length)} 项</span>
          </div>
          <div class="vc-finding-list">
            ${added.length
              ? added.map(item => renderFindingCard(item, 'new')).join('')
              : '<p class="vc-col-empty">无新增或重开回归工单（0 项）。</p>'}
          </div>
        </section>

        <section class="vc-col">
          <div class="vc-col-head">
            <h3>仍待核实 / 持续未决</h3>
            <span class="vc-pill ${persistent.length > 0 ? 'is-warning' : ''}">${esc(persistent.length)} 项</span>
          </div>
          <div class="vc-finding-list">
            ${persistent.length
              ? persistent.map(item => renderFindingCard(item, 'persistent')).join('')
              : '<p class="vc-col-empty">无持续未决工单。</p>'}
          </div>
        </section>
      </div>

      ${renderSourceFileChanges(result.source_file_changes)}

      <p class="vc-scope-note">
        <strong>诚实边界与统计口径：</strong>${esc(result.honest_scope || '')}
        （段落数：${esc(m.paragraph_count_before ?? 0)} → ${esc(m.paragraph_count_after ?? 0)} · LLM 调用：0 · 联网请求：0）
      </p>
    `;

    const exportBtn = byId('vc-export-md');
    if (exportBtn) {
      exportBtn.addEventListener('click', () => exportMarkdown(result));
    }
  }

  async function postCompare(body, progressText) {
    const seq = ++viewState.requestSeq;
    viewState.comparing = true;
    updateControlsDisabled();
    setStatus(progressText || '正在执行本机确定性跨版本对比…', false);

    try {
      const response = await fetch(API_COMPARE, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.error || ('HTTP ' + response.status));
      }
      if (seq !== viewState.requestSeq) return data;
      viewState.lastResult = data;
      renderResult(data);
      const m = data.metrics || {};
      setStatus(
        `对比完成：已关闭 ${m.resolved_count ?? 0} 项，新增回归 ${m.new_count ?? 0} 项，持续未决 ${m.persistent_count ?? 0} 项（0 LLM 调用）。`,
        false
      );
      return data;
    } catch (error) {
      if (seq === viewState.requestSeq) {
        setStatus('跨版本对比失败：' + (error.message || '未知错误'), true);
      }
      throw error;
    } finally {
      if (seq === viewState.requestSeq) {
        viewState.comparing = false;
        updateControlsDisabled();
      }
    }
  }

  async function compareDemo() {
    ensureMounted();
    return postCompare(
      {mode: 'qasper_demo'},
      '正在本机运行 QASPER 实稿初稿 vs 修复稿确定性对比（0 模型调用）…'
    );
  }

  async function compareSessions(leftId, rightId) {
    ensureMounted();
    const lId = String(leftId ?? byId('vc-left-select')?.value ?? '').trim();
    const rId = String(rightId ?? byId('vc-right-select')?.value ?? '').trim();
    if (!lId || !rId) {
      const msg = '请先在下拉框中选择基准版本 A 与对比版本 B。';
      setStatus(msg, true);
      throw new Error(msg);
    }
    if (lId === rId) {
      const msg = '基准版本 A 与对比版本 B 不能为同一会话，请选择两个不同版本。';
      setStatus(msg, true);
      throw new Error(msg);
    }
    return postCompare(
      {left_session_id: lId, right_session_id: rId},
      '正在读取两份已保存会话并计算跨版本演进指标…'
    );
  }

  function ensureMounted() {
    if (byId(PANEL_ID)) return byId(PANEL_ID);
    const historyTab = byId('history-tab');
    if (!historyTab) return null;

    injectScopedStyles();

    const panel = document.createElement('section');
    panel.id = PANEL_ID;
    panel.className = 'panel vc-panel';
    panel.setAttribute('aria-labelledby', 'vc-heading');
    panel.innerHTML = `
      <div class="vc-head">
        <div class="vc-head-copy">
          <h2 id="vc-heading">📊 跨版本演进对比工作台</h2>
          <p>逐项核对两版审计快照的冲突关闭、新增回归、锚点覆盖与源文件 SHA-256 指纹变化；纯本机确定性计算。</p>
        </div>
        <div class="vc-head-badges">
          <span class="vc-pill is-accent" id="vc-mode-badge">待对比 · 0 模型调用</span>
        </div>
      </div>
      <div class="vc-body">
        <div class="vc-controls">
          <div class="vc-select-row">
            <div class="vc-field">
              <label for="vc-left-select">基准版本 A（较早）</label>
              <select id="vc-left-select" aria-label="基准版本 A"></select>
            </div>
            <button type="button" class="vc-btn vc-btn-swap" id="vc-swap-btn" title="互换基准版本 A 与对比版本 B" aria-label="互换基准版本与对比版本">⇄ 互换</button>
            <div class="vc-field">
              <label for="vc-right-select">对比版本 B（较新）</label>
              <select id="vc-right-select" aria-label="对比版本 B"></select>
            </div>
          </div>
          <div class="vc-action-row">
            <button type="button" class="vc-btn vc-btn-primary" id="vc-demo-btn">⚡ 一键对比 QASPER 实稿初稿 vs 修复稿</button>
            <button type="button" class="vc-btn" id="vc-compare-btn" disabled>🔍 对比所选版本</button>
            <button type="button" class="vc-btn" id="vc-refresh-btn">刷新会话选项</button>
          </div>
        </div>
        <p class="vc-status" id="vc-status" role="status" aria-live="polite"></p>
        <div id="vc-results"></div>
      </div>
    `;

    const dossierSection = byId('dossier-section') || historyTab.querySelector('.dossier-panel');
    if (dossierSection && dossierSection.parentNode === historyTab) {
      dossierSection.insertAdjacentElement('afterend', panel);
    } else {
      historyTab.appendChild(panel);
    }

    byId('vc-demo-btn')?.addEventListener('click', () => {
      compareDemo().catch(() => {});
    });
    byId('vc-compare-btn')?.addEventListener('click', () => {
      compareSessions().catch(() => {});
    });
    byId('vc-refresh-btn')?.addEventListener('click', () => {
      refreshSessions();
    });
    byId('vc-swap-btn')?.addEventListener('click', () => {
      const l = byId('vc-left-select');
      const r = byId('vc-right-select');
      if (!l || !r || !l.value || !r.value) return;
      const tmp = l.value;
      l.value = r.value;
      r.value = tmp;
      updateControlsDisabled();
    });
    byId('vc-left-select')?.addEventListener('change', updateControlsDisabled);
    byId('vc-right-select')?.addEventListener('change', updateControlsDisabled);

    renderSessionOptions();
    renderResult(viewState.lastResult);
    viewState.mounted = true;
    return panel;
  }

  function observeHistoryTab() {
    const historyTab = byId('history-tab');
    if (!historyTab) return;

    if (!historyTab.hidden) {
      refreshSessions();
    }

    if (typeof MutationObserver === 'function') {
      const observer = new MutationObserver(() => {
        if (!historyTab.hidden) {
          ensureMounted();
          refreshSessions();
        }
      });
      observer.observe(historyTab, {attributes: true, attributeFilter: ['hidden']});
    }

    if (typeof BroadcastChannel === 'function') {
      try {
        const ch = new BroadcastChannel('lunheng-saved-sessions');
        ch.addEventListener('message', event => {
          if (event.data === 'changed') refreshSessions();
        });
      } catch (_) {
        // Ignore BroadcastChannel restriction in isolated contexts.
      }
    }

    byId('refresh-sessions')?.addEventListener('click', () => refreshSessions());
    byId('dossier-refresh')?.addEventListener('click', () => refreshSessions());
    byId('save-session')?.addEventListener('click', () => {
      setTimeout(() => refreshSessions(), 600);
    });
  }

  function init() {
    ensureMounted();
    observeHistoryTab();
  }

  window.lunhengVersionCompare = {
    compareDemo,
    compareSessions,
    refreshSessions,
    exportMarkdown,
    getLastResult: () => viewState.lastResult,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
