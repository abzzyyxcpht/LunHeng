'use strict';
(() => {
  const STYLE_ID = 'lh-v5-planner-styles';
  const PANEL_ID = 'v5-planner-panel';
  const PALETTE_ROW_ID = 'lh-v5-palette-agent-row';

  const API_TASKS = '/api/agent/tasks';
  const API_PLAN_EXECUTE = '/api/agent/plan-execute';
  const API_RESUME = '/api/agent/tasks/resume';
  const API_CANCEL = '/api/agent/tasks/cancel';
  const API_COMMAND_ROUTE = '/api/agent/command-route';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const MISSION_TEMPLATES = Object.freeze([
    {
      id: 'stats_repro',
      label: '统计与样本量专项核查',
      hint: '规则基线 → 有理数复算 → 子集限定词消歧',
      goal: '统计与样本量专项核查',
      pauseAfterStep: null,
    },
    {
      id: 'submission_12d',
      label: '投稿前 12 维全量体检',
      hint: '规则基线 → 12 维体检 → 离线引文 → 影响分析 → 回复信',
      goal: '投稿前 12 维全量体检与审稿回复信准备',
      pauseAfterStep: null,
    },
    {
      id: 'citation_deep',
      label: '文献与反证深度核查',
      hint: '规则基线 → 引文抗 SSRF → 影响分析 → ReAct 深查',
      goal: '文献与反证深度核查',
      pauseAfterStep: null,
    },
    {
      id: 'checkpoint_demo',
      label: '可断点暂停演示',
      hint: '执行前 2 步后暂停于 SQLite WAL，可一键零重算恢复',
      goal: '可断点暂停演示',
      pauseAfterStep: 2,
    },
  ]);

  const STATUS_META = Object.freeze({
    planned: {label: '已规划', tone: 'neutral'},
    running: {label: '执行中', tone: 'agent'},
    paused: {label: '已暂停', tone: 'warning'},
    completed: {label: '已完成', tone: 'success'},
    failed: {label: '执行失败', tone: 'danger'},
    cancelled: {label: '已取消', tone: 'neutral'},
    pending: {label: '待执行', tone: 'neutral'},
    skipped: {label: '跳过', tone: 'warning'},
  });

  const TAB_LABELS = Object.freeze({
    review: '证据预审',
    evidence: '联网与模型',
    counter: '全文反证',
    changes: '修订对照',
    workflow: '作者复核任务',
    history: '复审记录',
    about: '使用说明',
    settings: '显示设置',
    graph: '证据图谱',
    overview: '质量总览',
    ecosystem: 'openJiuwen 生态',
  });

  const viewState = {
    activeTask: null,
    recentTasks: [],
    busy: false,
    loadingTasks: false,
    activeTemplateId: 'stats_repro',
    paletteHooked: false,
    paletteTimer: null,
    paletteSeq: 0,
    lastRoutedCommand: null,
  };

  function getWorkspaceState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function jsonEncode(obj) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(obj);
    }
    return JSON.stringify(obj);
  }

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
    notify._timer = setTimeout(() => { el.hidden = true; }, 3400);
  }

  function switchTab(tabName) {
    if (!tabName) return false;
    if (typeof showTab === 'function') {
      showTab(tabName);
      return true;
    }
    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab(tabName);
      return true;
    }
    const navBtn = document.querySelector(`.sidebar .nav[data-tab="${tabName}"]`);
    if (navBtn) {
      navBtn.click();
      return true;
    }
    return false;
  }

  function triggerDownload(content, mimeType, filename) {
    if (typeof downloadText === 'function') {
      downloadText(content, mimeType, filename);
      return;
    }
    const blob = new Blob([content], {type: mimeType || 'text/markdown;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename || 'LunHeng-Mission-Report.md';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
  }

  function formatTime(isoStr) {
    if (!isoStr) return '';
    const d = new Date(isoStr);
    if (!Number.isFinite(d.getTime())) return '';
    return d.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  }

  async function requestJson(url, payload, method = payload === undefined ? 'GET' : 'POST') {
    if (typeof api === 'function') {
      return api(url, payload, method);
    }
    const opts = {method, cache: 'no-store'};
    if (payload !== undefined) {
      opts.headers = {'Content-Type': 'application/json'};
      opts.body = jsonEncode(payload);
    }
    const resp = await fetch(url, opts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data?.error || `请求失败（HTTP ${resp.status}）`);
    }
    return data;
  }

  /* =========================================================================
   * Scoped Token-Only Stylesheet
   * - Strictly tokens.css variables (Light & Dark)
   * - Zero border-left / border-inline-start
   * - Zero font-weight > 600
   * - Zero hardcoded hex colors
   * - 320px viewport safe
   * ========================================================================= */
  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${PANEL_ID}, #${PANEL_ID} *, #${PALETTE_ROW_ID}, #${PALETTE_ROW_ID} * {
        box-sizing: border-box;
      }

      #${PANEL_ID} {
        margin: 0 0 var(--space-5);
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-l);
        box-shadow: var(--shadow);
        color: var(--text);
        font-family: var(--font-body);
        font-weight: 400;
        min-width: 0;
        max-width: 100%;
        overflow: hidden;
      }

      #${PANEL_ID} h2,
      #${PANEL_ID} h3,
      #${PANEL_ID} b,
      #${PANEL_ID} strong,
      #${PANEL_ID} th,
      #${PALETTE_ROW_ID} b,
      #${PALETTE_ROW_ID} strong {
        font-weight: 600;
      }

      #${PANEL_ID} .v5p-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-4) var(--space-5) var(--space-3);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }

      #${PANEL_ID} .v5p-head-copy {
        min-width: 0;
        flex: 1 1 240px;
      }

      #${PANEL_ID} .v5p-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        margin-bottom: var(--space-1);
        padding: 2px 9px;
        border-radius: 999px;
        border: 1px solid rgba(var(--purple-rgb), 0.28);
        background: var(--accent-soft);
        color: var(--accent);
        font-size: 11.5px;
        font-weight: 500;
        line-height: 1.4;
      }

      #${PANEL_ID} .v5p-head h2 {
        margin: 0;
        font-family: var(--font-display);
        font-size: 17px;
        line-height: 1.35;
        color: var(--text);
      }

      #${PANEL_ID} .v5p-head p {
        margin: var(--space-1) 0 0;
        font-size: 13px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-templates {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-tpl-btn {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 3px;
        width: 100%;
        min-width: 0;
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        color: var(--text);
        text-align: left;
        cursor: pointer;
        font-family: var(--font-body);
        transition: border-color var(--dur-fast) var(--ease),
                    background var(--dur-fast) var(--ease),
                    box-shadow var(--dur-fast) var(--ease);
      }

      #${PANEL_ID} .v5p-tpl-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }

      #${PANEL_ID} .v5p-tpl-btn.is-active {
        background: var(--accent-soft);
        border-color: var(--accent);
        box-shadow: var(--shadow-xs);
      }

      #${PANEL_ID} .v5p-tpl-btn strong {
        font-size: 13px;
        line-height: 1.35;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-tpl-btn.is-active strong {
        color: var(--accent);
      }

      #${PANEL_ID} .v5p-tpl-btn small {
        font-size: 11.5px;
        line-height: 1.4;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-composer {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-field-label {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: var(--space-2);
        flex-wrap: wrap;
        font-size: 12.5px;
        font-weight: 500;
        color: var(--text-secondary);
      }

      #${PANEL_ID} .v5p-goal-input {
        width: 100%;
        min-height: 58px;
        padding: 9px 12px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 13.5px/1.5 var(--font-body);
        resize: vertical;
        transition: border-color var(--dur-fast) var(--ease);
      }

      #${PANEL_ID} .v5p-goal-input:focus {
        outline: 2px solid rgba(var(--purple-rgb), 0.28);
        outline-offset: 1px;
        border-color: var(--accent);
      }

      #${PANEL_ID} .v5p-consent {
        display: flex;
        align-items: flex-start;
        gap: var(--space-2);
        font-size: 12.5px;
        line-height: 1.45;
        color: var(--text-secondary);
        cursor: pointer;
      }

      #${PANEL_ID} .v5p-consent input {
        margin-top: 2px;
        accent-color: var(--accent);
        flex: 0 0 auto;
      }

      #${PANEL_ID} .v5p-actions {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 34px;
        padding: 6px 13px;
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 500 13px/1.35 var(--font-body);
        cursor: pointer;
        white-space: nowrap;
        transition: background var(--dur-fast) var(--ease),
                    border-color var(--dur-fast) var(--ease),
                    color var(--dur-fast) var(--ease);
      }

      #${PANEL_ID} .v5p-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--control-border);
      }

      #${PANEL_ID} .v5p-btn.is-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }

      #${PANEL_ID} .v5p-btn.is-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
      }

      #${PANEL_ID} .v5p-btn.is-agent {
        background: var(--agent-soft);
        border-color: rgba(var(--agent-rgb), 0.42);
        color: var(--agent);
      }

      #${PANEL_ID} .v5p-btn.is-agent:hover:not(:disabled) {
        background: var(--agent);
        border-color: var(--agent);
        color: var(--on-accent);
      }

      #${PANEL_ID} .v5p-btn.is-danger {
        background: var(--danger-soft);
        border-color: rgba(var(--mark-rgb), 0.36);
        color: var(--danger);
      }

      #${PANEL_ID} .v5p-btn.is-danger:hover:not(:disabled) {
        background: var(--danger);
        border-color: var(--danger);
        color: var(--on-accent);
      }

      #${PANEL_ID} .v5p-btn:disabled {
        opacity: 0.48;
        cursor: not-allowed;
      }

      #${PANEL_ID} .v5p-btn.is-mini {
        min-height: 28px;
        padding: 3px 9px;
        font-size: 12px;
      }

      #${PANEL_ID} .v5p-status-line {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-status-line.is-error {
        color: var(--danger);
      }

      #${PANEL_ID} .v5p-chip {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 11.5px;
        font-weight: 500;
        line-height: 1.45;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        white-space: nowrap;
      }

      #${PANEL_ID} .v5p-chip.tone-success {
        background: var(--success-soft);
        border-color: rgba(var(--green-rgb), 0.34);
        color: var(--success);
      }

      #${PANEL_ID} .v5p-chip.tone-warning {
        background: var(--warning-soft);
        border-color: rgba(var(--warning-rgb), 0.38);
        color: var(--warning);
      }

      #${PANEL_ID} .v5p-chip.tone-danger {
        background: var(--danger-soft);
        border-color: rgba(var(--mark-rgb), 0.38);
        color: var(--danger);
      }

      #${PANEL_ID} .v5p-chip.tone-agent {
        background: var(--agent-soft);
        border-color: rgba(var(--agent-rgb), 0.36);
        color: var(--agent);
      }

      #${PANEL_ID} .v5p-chip.tone-accent {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.34);
        color: var(--accent);
      }

      #${PANEL_ID} .v5p-summary-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-kpi {
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-kpi span {
        display: block;
        font-size: 11.5px;
        color: var(--text-muted);
      }

      #${PANEL_ID} .v5p-kpi strong {
        display: block;
        margin-top: 2px;
        font-size: 15px;
        color: var(--text);
        font-family: var(--font-mono);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-rationale {
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-dag-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        margin: 0;
        padding: 0;
        list-style: none;
        min-width: 0;
      }

      #${PANEL_ID} .v5p-step-card {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        padding: var(--space-3) var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-step-card.is-completed {
        border-color: rgba(var(--green-rgb), 0.34);
      }

      #${PANEL_ID} .v5p-step-card.is-paused {
        border-color: rgba(var(--warning-rgb), 0.44);
      }

      #${PANEL_ID} .v5p-step-card.is-failed {
        border-color: rgba(var(--mark-rgb), 0.44);
      }

      #${PANEL_ID} .v5p-step-top {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-step-title-group {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      #${PANEL_ID} .v5p-step-index {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-width: 24px;
        height: 24px;
        padding: 0 7px;
        border-radius: 999px;
        background: var(--surface-subtle);
        border: 1px solid var(--border-strong);
        color: var(--text);
        font: 600 11.5px/1 var(--font-mono);
      }

      #${PANEL_ID} .v5p-step-card.is-completed .v5p-step-index {
        background: var(--success-soft);
        border-color: rgba(var(--green-rgb), 0.4);
        color: var(--success);
      }

      #${PANEL_ID} .v5p-step-card.is-paused .v5p-step-index {
        background: var(--warning-soft);
        border-color: rgba(var(--warning-rgb), 0.45);
        color: var(--warning);
      }

      #${PANEL_ID} .v5p-step-title {
        font-size: 14px;
        line-height: 1.35;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-tool-code {
        font: 500 11.5px/1.35 var(--font-mono);
        padding: 2px 7px;
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        border: 1px solid var(--border);
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-step-badges {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-step-meta {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        font-size: 12px;
        color: var(--text-muted);
      }

      #${PANEL_ID} .v5p-step-reason {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-step-details {
        border-top: 1px solid var(--border);
        padding-top: var(--space-2);
        font-size: 12.5px;
        color: var(--text-secondary);
      }

      #${PANEL_ID} .v5p-step-details summary {
        cursor: pointer;
        font-weight: 500;
        color: var(--accent);
        list-style: none;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-step-details summary::-webkit-details-marker {
        display: none;
      }

      #${PANEL_ID} .v5p-evidence-body {
        margin-top: var(--space-2);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
      }

      #${PANEL_ID} .v5p-anchor-list {
        margin: 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      #${PANEL_ID} .v5p-anchor-item {
        padding: 7px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 3px;
        min-width: 0;
      }

      #${PANEL_ID} .v5p-anchor-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-anchor-item code {
        font: 500 11.5px/1.35 var(--font-mono);
        color: var(--agent);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-anchor-quote {
        margin: 0;
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-recent-section {
        border-top: 1px solid var(--border);
        padding-top: var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-recent-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-recent-head h3 {
        margin: 0;
        font-size: 14px;
        color: var(--text);
      }

      #${PANEL_ID} .v5p-recent-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
      }

      #${PANEL_ID} .v5p-recent-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        min-width: 0;
      }

      #${PANEL_ID} .v5p-recent-row.is-selected {
        border-color: var(--accent);
        background: var(--accent-soft);
      }

      #${PANEL_ID} .v5p-recent-copy {
        min-width: 0;
        flex: 1 1 200px;
        display: flex;
        flex-direction: column;
        gap: 2px;
      }

      #${PANEL_ID} .v5p-recent-copy strong {
        font-size: 13px;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-recent-copy small {
        font-size: 11.5px;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v5p-recent-actions {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v5p-empty {
        padding: var(--space-4);
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-muted);
        text-align: center;
      }

      /* Ctrl+K Command Palette top Agent Intent Banner */
      #${PALETTE_ROW_ID} {
        margin: 0 var(--space-3) var(--space-2);
        padding: 10px 12px;
        border: 1px solid rgba(var(--purple-rgb), 0.36);
        border-radius: var(--radius-m);
        background: var(--accent-soft);
        color: var(--text);
        font-family: var(--font-body);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
      }

      #${PALETTE_ROW_ID}[hidden] {
        display: none;
      }

      #${PALETTE_ROW_ID} .v5p-pal-copy {
        min-width: 0;
        flex: 1 1 200px;
        display: flex;
        flex-direction: column;
        gap: 3px;
      }

      #${PALETTE_ROW_ID} .v5p-pal-tags {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }

      #${PALETTE_ROW_ID} .v5p-pal-badge {
        display: inline-flex;
        align-items: center;
        padding: 1px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 500;
        background: var(--accent);
        color: var(--on-accent);
      }

      #${PALETTE_ROW_ID} .v5p-pal-tab {
        display: inline-flex;
        align-items: center;
        padding: 1px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 500;
        border: 1px solid var(--border-strong);
        background: var(--surface);
        color: var(--text-secondary);
      }

      #${PALETTE_ROW_ID} .v5p-pal-confirm-tag {
        display: inline-flex;
        align-items: center;
        padding: 1px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 500;
        border: 1px solid rgba(var(--warning-rgb), 0.42);
        background: var(--warning-soft);
        color: var(--warning);
      }

      #${PALETTE_ROW_ID} .v5p-pal-title {
        font-size: 13.5px;
        line-height: 1.35;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      #${PALETTE_ROW_ID} .v5p-pal-desc {
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PALETTE_ROW_ID} .v5p-pal-run {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-height: 32px;
        padding: 6px 12px;
        border: 1px solid var(--accent);
        border-radius: var(--radius-s);
        background: var(--accent);
        color: var(--on-accent);
        font: 500 12.5px/1.3 var(--font-body);
        cursor: pointer;
        white-space: nowrap;
        flex: 0 0 auto;
        transition: background var(--dur-fast) var(--ease);
      }

      #${PALETTE_ROW_ID} .v5p-pal-run:hover {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
      }

      @media (max-width: 640px) {
        #${PANEL_ID} .v5p-head,
        #${PANEL_ID} .v5p-body {
          padding-left: var(--space-3);
          padding-right: var(--space-3);
        }
        #${PANEL_ID} .v5p-templates {
          grid-template-columns: 1fr;
        }
        #${PANEL_ID} .v5p-summary-strip {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        #${PANEL_ID} .v5p-btn {
          white-space: normal;
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Panel Rendering & Task Operations
   * ========================================================================= */
  function statusChipHtml(status) {
    const meta = STATUS_META[status] || {label: status || '未知', tone: 'neutral'};
    return `<span class="v5p-chip tone-${esc(meta.tone)}">${esc(meta.label)}</span>`;
  }

  function setStatusMessage(msg, isError = false) {
    const el = byId('v5-planner-status');
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle('is-error', Boolean(isError));
  }

  function syncToolbarControls() {
    const runBtn = byId('v5-planner-run');
    const pauseBtn = byId('v5-planner-pause-demo');
    const resumeBtn = byId('v5-planner-resume');
    const cancelBtn = byId('v5-planner-cancel');
    const exportBtn = byId('v5-planner-export');
    const badge = byId('v5-planner-badge');
    const task = viewState.activeTask;
    const status = task?.status || 'idle';

    if (runBtn) runBtn.disabled = viewState.busy;
    if (pauseBtn) pauseBtn.disabled = viewState.busy;
    if (resumeBtn) resumeBtn.disabled = viewState.busy || !task || !['paused', 'failed'].includes(status);
    if (cancelBtn) cancelBtn.disabled = viewState.busy || !task || !['planned', 'running', 'paused', 'failed'].includes(status);
    if (exportBtn) exportBtn.disabled = !task || !String(task.mission_report || '').trim();

    if (badge) {
      if (viewState.busy) {
        badge.className = 'v5p-chip tone-agent';
        badge.textContent = '正在执行 DAG…';
      } else if (!task) {
        badge.className = 'v5p-chip tone-neutral';
        badge.textContent = '就绪 · SQLite WAL';
      } else {
        const meta = STATUS_META[status] || {label: status, tone: 'neutral'};
        badge.className = `v5p-chip tone-${meta.tone}`;
        badge.textContent = meta.label;
      }
    }
  }

  function renderActiveTask() {
    const host = byId('v5-planner-dag');
    if (!host) return;
    const task = viewState.activeTask;
    if (!task) {
      host.innerHTML = `<div class="v5p-empty">选择上方科研任务模板或输入自定义目标，点击「规划并执行任务」动态生成执行 DAG；或点击「分步暂停演练」体验 SQLite WAL 断点暂停与零重算恢复。</div>`;
      syncToolbarControls();
      return;
    }

    const plan = task.plan || {};
    const steps = Array.isArray(plan.steps) ? plan.steps : [];
    const results = task.results || {};
    const stepRecords = Array.isArray(results.steps) ? results.steps : [];
    const recById = new Map(stepRecords.map(r => [r.step_id, r]));
    const prog = task.progress || {
      total_steps: steps.length,
      completed_steps: steps.filter(s => s.status === 'completed').length,
    };
    const resumeCount = Number(results.resume_count || 0);
    const recomputed = Number(results.recomputed_completed_steps || 0);

    const kpiHtml = `
      <div class="v5p-summary-strip" aria-label="任务执行概览">
        <div class="v5p-kpi"><span>执行进度</span><strong>${esc(prog.completed_steps)} / ${esc(prog.total_steps)} 步</strong></div>
        <div class="v5p-kpi"><span>真实累计耗时</span><strong>${esc(task.elapsed_ms ?? 0)} ms</strong></div>
        <div class="v5p-kpi"><span>WAL 恢复 / 重算</span><strong>${esc(resumeCount)} 次 / ${esc(recomputed)} 重算</strong></div>
        <div class="v5p-kpi"><span>模型调用边界</span><strong>${task.allow_model ? '已授权模型' : '0 LLM 离线'}</strong></div>
      </div>
      <div class="v5p-rationale">
        <strong>动态规划依据（<code>${esc(task.task_id)}</code>）：</strong>${esc(plan.planner_rationale || '')}
      </div>`;

    const stepsHtml = steps.map((step, idx) => {
      const sid = step.step_id || `step_${idx + 1}`;
      const rec = recById.get(sid) || null;
      const st = step.status || 'pending';
      const deps = Array.isArray(step.depends_on) ? step.depends_on : [];
      const trackBadge = step.track === 'B_agent'
        ? '<span class="v5p-chip tone-agent">轨道 B · Agent</span>'
        : '<span class="v5p-chip tone-accent">轨道 A · 确定性</span>';
      const msText = rec && rec.elapsed_ms != null ? `${rec.elapsed_ms} ms` : '—';
      const findingsBadge = rec && rec.status === 'completed'
        ? `<span class="v5p-chip tone-neutral">检出/关注 ${esc(rec.findings_count ?? 0)}</span>`
        : '';
      const anchors = Array.isArray(rec?.anchors) ? rec.anchors : [];

      const anchorsHtml = anchors.length
        ? `<ul class="v5p-anchor-list">${anchors.slice(0, 6).map(a => {
            const loc = [a.finding_id, a.paragraph_id || a.ref, a.source_path, a.source_lines ? `L${a.source_lines}` : '']
              .filter(Boolean).join(' · ');
            const canLocate = Boolean(a.paragraph_id && typeof window.navigateEvidenceSource === 'function');
            return `<li class="v5p-anchor-item">
              <div class="v5p-anchor-head">
                <code>${esc(loc || a.kind || 'anchor')}</code>
                ${canLocate ? `<button type="button" class="v5p-btn is-mini" data-v5-locate-pid="${esc(a.paragraph_id)}" data-v5-locate-quote="${esc(a.quote || '')}">定位原文 ↗</button>` : ''}
              </div>
              ${a.label ? `<span>${esc(a.label)}</span>` : ''}
              ${a.quote ? `<p class="v5p-anchor-quote">“${esc(a.quote)}”</p>` : ''}
            </li>`;
          }).join('')}</ul>`
        : '<span class="muted">本步骤无额外文本锚点摘录。</span>';

      const detailsSection = rec
        ? `<details class="v5p-step-details" ${st === 'failed' || (idx === 0 && st === 'completed') ? 'open' : ''}>
            <summary>
              <span>${esc(rec.summary || '展开查看本步真实证据')}</span>
              <span>查看证据（${anchors.length} 锚点 · 执行 ${esc(rec.execution_count ?? 1)} 次）▾</span>
            </summary>
            <div class="v5p-evidence-body">
              ${rec.error ? `<p class="v5p-status-line is-error">错误：${esc(rec.error)}</p>` : ''}
              ${anchorsHtml}
            </div>
          </details>`
        : '';

      return `<li class="v5p-step-card is-${esc(st)}">
        <div class="v5p-step-top">
          <div class="v5p-step-title-group">
            <span class="v5p-step-index">${idx + 1}</span>
            <strong class="v5p-step-title">${esc(step.title || sid)}</strong>
            <code class="v5p-tool-code">${esc(step.tool_name || '')}</code>
          </div>
          <div class="v5p-step-badges">
            ${trackBadge}
            ${findingsBadge}
            <span class="v5p-chip tone-neutral">${esc(msText)}</span>
            ${statusChipHtml(st)}
          </div>
        </div>
        <div class="v5p-step-meta">
          <span>节点 ID：<code>${esc(sid)}</code></span>
          <span>前置依赖：${deps.length ? deps.map(d => `<code>${esc(d)}</code>`).join(' ') : '无（根节点）'}</span>
        </div>
        <p class="v5p-step-reason">规划依据：${esc(step.reason || '')}</p>
        ${detailsSection}
      </li>`;
    }).join('');

    host.innerHTML = `${kpiHtml}<ol class="v5p-dag-list">${stepsHtml}</ol>`;
    syncToolbarControls();
  }

  function renderRecentTasks() {
    const host = byId('v5-planner-recent');
    if (!host) return;
    if (viewState.loadingTasks && !viewState.recentTasks.length) {
      host.innerHTML = '<div class="v5p-empty">正在读取本机 SQLite WAL 任务持久化记录…</div>';
      return;
    }
    if (!viewState.recentTasks.length) {
      host.innerHTML = '<div class="v5p-empty">尚无历史自主规划任务。执行任意任务后会自动持久化至本地 SQLite WAL。</div>';
      return;
    }
    const activeId = viewState.activeTask?.task_id;
    host.innerHTML = viewState.recentTasks.slice(0, 8).map(t => {
      const prog = t.progress || {completed_steps: 0, total_steps: (t.plan?.steps || []).length};
      const canResume = ['paused', 'failed'].includes(t.status);
      const canCancel = ['planned', 'running', 'paused', 'failed'].includes(t.status);
      return `<div class="v5p-recent-row ${t.task_id === activeId ? 'is-selected' : ''}">
        <div class="v5p-recent-copy">
          <strong>${esc(t.goal)}</strong>
          <small>${esc(t.manuscript_title)} · ${esc(prog.completed_steps)}/${esc(prog.total_steps)} 步 · ${esc(t.elapsed_ms ?? 0)} ms · ${esc(formatTime(t.updated_at))}</small>
        </div>
        <div class="v5p-recent-actions">
          ${statusChipHtml(t.status)}
          <button type="button" class="v5p-btn is-mini" data-v5-inspect-task="${esc(t.task_id)}">查看 DAG</button>
          ${canResume ? `<button type="button" class="v5p-btn is-mini is-agent" data-v5-resume-task="${esc(t.task_id)}">恢复</button>` : ''}
          ${canCancel ? `<button type="button" class="v5p-btn is-mini is-danger" data-v5-cancel-task="${esc(t.task_id)}">取消</button>` : ''}
        </div>
      </div>`;
    }).join('');
  }

  async function refreshTasks() {
    viewState.loadingTasks = true;
    renderRecentTasks();
    try {
      const data = await requestJson(API_TASKS);
      viewState.recentTasks = Array.isArray(data?.tasks) ? data.tasks : [];
      if (viewState.activeTask) {
        const refreshed = viewState.recentTasks.find(t => t.task_id === viewState.activeTask.task_id);
        if (refreshed) {
          viewState.activeTask = refreshed;
          renderActiveTask();
        }
      }
    } catch (_) {
      // Keep current list silently when API is not yet mounted
    } finally {
      viewState.loadingTasks = false;
      renderRecentTasks();
    }
    return viewState.recentTasks;
  }

  async function planAndRun(goalOverride = null, options = {}) {
    const ws = getWorkspaceState();
    if (!ws.input) {
      setStatusMessage('当前工作区尚未载入稿件，请先在「证据预审」载入材料或点击一键实稿场景。', true);
      notify('请先载入稿件再执行自主科研任务规划。');
      return null;
    }
    const inputEl = byId('v5-planner-goal');
    const goalText = String(goalOverride ?? inputEl?.value ?? '').trim() || MISSION_TEMPLATES[0].goal;
    if (inputEl && goalOverride) {
      inputEl.value = goalText;
    }
    const allowModel = typeof options.allow_model === 'boolean'
      ? options.allow_model
      : Boolean(byId('v5-planner-allow-model')?.checked);
    const pauseAfterStep = options.pause_after_step ?? null;

    viewState.busy = true;
    syncToolbarControls();
    setStatusMessage(
      pauseAfterStep
        ? `正在动态规划 DAG 并执行前 ${pauseAfterStep} 步（随后暂停于 SQLite WAL 断点）…`
        : '正在分析任务目标与稿件结构，动态生成执行 DAG 并逐步执行…'
    );
    try {
      const body = {
        goal: goalText,
        document: ws.input,
        allow_model: allowModel,
      };
      if (pauseAfterStep != null) {
        body.pause_after_step = pauseAfterStep;
      }
      const task = await requestJson(API_PLAN_EXECUTE, body, 'POST');
      viewState.activeTask = task;
      renderActiveTask();
      if (task.status === 'paused') {
        setStatusMessage(`任务已按预期暂停于 SQLite WAL 断点（已完成 ${task.progress?.completed_steps || 0}/${task.progress?.total_steps || 0} 步），点击「从断点恢复」即可零重算继续执行。`);
        notify('任务已暂停于 WAL 断点，可随时恢复');
      } else if (task.status === 'completed') {
        setStatusMessage(`自主科研任务已完成（共 ${task.progress?.total_steps || 0} 步 · ${task.elapsed_ms ?? 0} ms · ${task.allow_model ? '已授权模型' : '0 LLM 离线确定性'}）。`);
        notify('自主科研任务规划与执行已完成');
      } else {
        setStatusMessage(`任务结束，当前状态：${task.status}${task.error ? `（${task.error}）` : ''}。`, task.status === 'failed');
      }
      await refreshTasks();
      return task;
    } catch (err) {
      setStatusMessage(`任务规划执行失败：${err.message}`, true);
      notify(`任务规划执行失败：${err.message}`);
      return null;
    } finally {
      viewState.busy = false;
      syncToolbarControls();
    }
  }

  async function resumeTask(taskId = null) {
    const ws = getWorkspaceState();
    const targetId = taskId || viewState.activeTask?.task_id;
    if (!targetId) {
      setStatusMessage('没有可恢复的断点任务。', true);
      return null;
    }
    if (!ws.input) {
      setStatusMessage('当前工作区未载入稿件，无法恢复执行剩余步骤。', true);
      return null;
    }
    viewState.busy = true;
    syncToolbarControls();
    setStatusMessage(`正在从 SQLite WAL 加载 ${targetId} 并恢复未完成步骤（已完成步骤零重算）…`);
    try {
      const task = await requestJson(API_RESUME, {
        task_id: targetId,
        document: ws.input,
        retry_failed: true,
      }, 'POST');
      viewState.activeTask = task;
      renderActiveTask();
      const resumedSteps = task.results?.last_resumed_step_ids || [];
      setStatusMessage(
        `断点恢复完成：本次续跑 ${resumedSteps.length} 步（${resumedSteps.join(', ') || '无'}），`
        + `已完成步骤重算 ${task.results?.recomputed_completed_steps ?? 0} 次，总耗时 ${task.elapsed_ms ?? 0} ms。`
      );
      notify('已从 WAL 断点零重算恢复完成');
      await refreshTasks();
      return task;
    } catch (err) {
      setStatusMessage(`断点恢复失败：${err.message}`, true);
      notify(`断点恢复失败：${err.message}`);
      return null;
    } finally {
      viewState.busy = false;
      syncToolbarControls();
    }
  }

  async function cancelTask(taskId = null) {
    const targetId = taskId || viewState.activeTask?.task_id;
    if (!targetId) return null;
    viewState.busy = true;
    syncToolbarControls();
    try {
      const task = await requestJson(API_CANCEL, {task_id: targetId}, 'POST');
      if (viewState.activeTask?.task_id === targetId) {
        viewState.activeTask = task;
        renderActiveTask();
      }
      setStatusMessage(`已取消任务 ${targetId}（已完成的只读步骤证据已保留）。`);
      notify('已取消未完成步骤');
      await refreshTasks();
      return task;
    } catch (err) {
      setStatusMessage(`取消任务失败：${err.message}`, true);
      return null;
    } finally {
      viewState.busy = false;
      syncToolbarControls();
    }
  }

  function exportMissionReport() {
    const task = viewState.activeTask;
    if (!task || !task.mission_report) {
      notify('暂无可导出的任务审计报告。');
      return;
    }
    const safeId = String(task.task_id || 'mission').replace(/[^A-Za-z0-9_-]/g, '');
    triggerDownload(task.mission_report, 'text/markdown;charset=utf-8', `LunHeng-Mission-${safeId}.md`);
    notify('已导出任务审计报告 (.md)');
  }

  function selectTemplate(templateId) {
    const tpl = MISSION_TEMPLATES.find(item => item.id === templateId);
    if (!tpl) return;
    viewState.activeTemplateId = tpl.id;
    const inputEl = byId('v5-planner-goal');
    if (inputEl) inputEl.value = tpl.goal;
    document.querySelectorAll(`#${PANEL_ID} [data-v5-tpl]`).forEach(btn => {
      const active = btn.dataset.v5Tpl === tpl.id;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function mountPlannerPanel() {
    if (byId(PANEL_ID)) return byId(PANEL_ID);
    const workflowTab = byId('workflow-tab');
    if (!workflowTab) return null;

    injectScopedStyles();

    const panel = document.createElement('section');
    panel.id = PANEL_ID;
    panel.setAttribute('aria-labelledby', 'v5-planner-title');
    panel.innerHTML = `
      <div class="v5p-head">
        <div class="v5p-head-copy">
          <span class="v5p-eyebrow">V5 Autonomous Planner · SQLite WAL</span>
          <h2 id="v5-planner-title">自主科研任务规划与恢复中心</h2>
          <p>根据自然语言核查目标与当前稿件结构（表格、CSV、引文、多文件源码）动态生成执行 DAG，每步实时写入 SQLite WAL，支持断点暂停、零重算恢复与审计报告导出。</p>
        </div>
        <span class="v5p-chip tone-neutral" id="v5-planner-badge">就绪 · SQLite WAL</span>
      </div>
      <div class="v5p-body">
        <div class="v5p-templates" role="group" aria-label="快捷科研任务模板">
          ${MISSION_TEMPLATES.map(tpl => `
            <button type="button" class="v5p-tpl-btn ${tpl.id === viewState.activeTemplateId ? 'is-active' : ''}" data-v5-tpl="${esc(tpl.id)}" aria-pressed="${String(tpl.id === viewState.activeTemplateId)}">
              <strong>${esc(tpl.label)}</strong>
              <small>${esc(tpl.hint)}</small>
            </button>`).join('')}
        </div>

        <div class="v5p-composer">
          <label class="v5p-field-label" for="v5-planner-goal">
            <span>自然语言科研核查目标（支持中英文）</span>
            <span class="muted">Ctrl + Enter 快速执行</span>
          </label>
          <textarea id="v5-planner-goal" class="v5p-goal-input" rows="2" maxlength="1000" placeholder="例如：统计与样本量专项核查 / 投稿前 12 维全量体检与回复信准备 / 文献与反证深度核查">${esc(MISSION_TEMPLATES[0].goal)}</textarea>
          <label class="v5p-consent" for="v5-planner-allow-model">
            <input type="checkbox" id="v5-planner-allow-model">
            <span>仅本次允许轨道 B（ReAct 深度调查）调用已配置模型（默认不勾选：全程 0 LLM 离线确定性执行，绝不自动关闭规则工单）。</span>
          </label>
          <div class="v5p-actions">
            <button type="button" class="v5p-btn is-primary" id="v5-planner-run">规划并执行任务 ↗</button>
            <button type="button" class="v5p-btn is-agent" id="v5-planner-pause-demo">分步暂停演练（停在第 2 步）</button>
            <button type="button" class="v5p-btn" id="v5-planner-resume" disabled>从断点恢复 ↻</button>
            <button type="button" class="v5p-btn is-danger" id="v5-planner-cancel" disabled>取消任务</button>
            <button type="button" class="v5p-btn" id="v5-planner-export" disabled>导出任务审计报告 (.md)</button>
          </div>
          <p id="v5-planner-status" class="v5p-status-line" role="status" aria-live="polite">轨道 A 确定性工具默认零密钥本地运行；选择模板或输入任务目标即可生成定制执行 DAG。</p>
        </div>

        <div id="v5-planner-dag" aria-live="polite"></div>

        <div class="v5p-recent-section">
          <div class="v5p-recent-head">
            <h3>本机持久化任务记录（SQLite WAL）</h3>
            <button type="button" class="v5p-btn is-mini" id="v5-planner-refresh">刷新记录</button>
          </div>
          <div id="v5-planner-recent" class="v5p-recent-list"></div>
        </div>
      </div>
    `;

    // Mount cleanly ABOVE #swarm-arena-panel without touching Swarm Arena DOM
    const swarmPanel = byId('swarm-arena-panel');
    if (swarmPanel && swarmPanel.parentNode === workflowTab) {
      workflowTab.insertBefore(panel, swarmPanel);
    } else {
      const heading = workflowTab.querySelector('.heading');
      if (heading && heading.nextSibling) {
        workflowTab.insertBefore(panel, heading.nextSibling);
      } else {
        workflowTab.appendChild(panel);
      }
    }

    // Bind events via delegation
    panel.addEventListener('click', event => {
      const tplBtn = event.target.closest('[data-v5-tpl]');
      if (tplBtn) {
        selectTemplate(tplBtn.dataset.v5Tpl);
        return;
      }
      const inspectBtn = event.target.closest('[data-v5-inspect-task]');
      if (inspectBtn) {
        const tid = inspectBtn.dataset.v5InspectTask;
        const found = viewState.recentTasks.find(t => t.task_id === tid);
        if (found) {
          viewState.activeTask = found;
          const inputEl = byId('v5-planner-goal');
          if (inputEl) inputEl.value = found.goal || '';
          renderActiveTask();
          renderRecentTasks();
          setStatusMessage(`已加载持久化任务 ${tid}（状态：${STATUS_META[found.status]?.label || found.status}）。`);
        }
        return;
      }
      const resumeRowBtn = event.target.closest('[data-v5-resume-task]');
      if (resumeRowBtn) {
        void resumeTask(resumeRowBtn.dataset.v5ResumeTask);
        return;
      }
      const cancelRowBtn = event.target.closest('[data-v5-cancel-task]');
      if (cancelRowBtn) {
        void cancelTask(cancelRowBtn.dataset.v5CancelTask);
        return;
      }
      const locBtn = event.target.closest('[data-v5-locate-pid]');
      if (locBtn && typeof window.navigateEvidenceSource === 'function') {
        const pid = locBtn.dataset.v5LocatePid;
        const quote = locBtn.dataset.v5LocateQuote || '';
        window.navigateEvidenceSource({
          paragraphId: pid,
          quote: quote.slice(0, 80),
          originTab: 'workflow',
          title: '任务规划锚点定位',
          returnLabel: '返回任务规划中心',
        });
      }
    });

    byId('v5-planner-run')?.addEventListener('click', () => {
      void planAndRun();
    });
    byId('v5-planner-pause-demo')?.addEventListener('click', () => {
      const inputEl = byId('v5-planner-goal');
      const goalVal = String(inputEl?.value || '').trim() || '可断点暂停演示';
      void planAndRun(goalVal, {pause_after_step: 2});
    });
    byId('v5-planner-resume')?.addEventListener('click', () => {
      void resumeTask();
    });
    byId('v5-planner-cancel')?.addEventListener('click', () => {
      void cancelTask();
    });
    byId('v5-planner-export')?.addEventListener('click', exportMissionReport);
    byId('v5-planner-refresh')?.addEventListener('click', () => {
      void refreshTasks();
    });
    byId('v5-planner-goal')?.addEventListener('keydown', ev => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
        ev.preventDefault();
        void planAndRun();
      }
    });

    renderActiveTask();
    renderRecentTasks();
    return panel;
  }

  /* =========================================================================
   * Ctrl+K Command Palette Natural-Language Agent Intent Hook
   * ========================================================================= */
  function fallbackLocalRoute(query) {
    const q = String(query || '').trim();
    if (!q) return {matched: false};
    if (/(对比|比较|版本对比|compare\s+version)/i.test(q)) {
      const demo = /qasper/i.test(q) ? 'qasper' : null;
      return {
        matched: true,
        intent: 'compare_versions',
        label: demo ? '对比 QASPER 修订前后版本' : '打开版本差异对比面板',
        action_type: 'compare_versions',
        target_tab: 'history',
        params: demo ? {demo} : {},
        requires_confirmation: false,
        explanation: '切换到「复审记录」并展示跨版本差异对比。',
      };
    }
    if (/(加载|载入|切换|load).*(qasper|casimir|合成实验)/i.test(q)) {
      const fid = /casimir/i.test(q) ? 'casimir_original' : (/修复|repaired/i.test(q) ? 'qasper_repaired' : (/qasper/i.test(q) ? 'qasper_mutated' : 'synthetic_benchmark'));
      return {
        matched: true,
        intent: 'load_fixture',
        label: `载入内置实稿场景（${fid}）`,
        action_type: 'load_fixture',
        target_tab: 'review',
        params: {fixture_id: fid},
        requires_confirmation: true,
        explanation: '将替换当前工作区稿件并执行本机确定性预审，需点击确认。',
      };
    }
    if (/(审稿回复信|回复信|rebuttal)/i.test(q)) {
      return {
        matched: true,
        intent: 'open_rebuttal',
        label: '打开审稿回复信工作台',
        action_type: 'open_rebuttal_studio',
        target_tab: 'review',
        params: {style: 'academic_zh'},
        requires_confirmation: false,
        explanation: '打开确定性逐点审稿回复信草拟窗口。',
      };
    }
    if (/(a\s*\/?\s*b\s*回归|回归门禁|演进门禁)/i.test(q)) {
      return {
        matched: true,
        intent: 'run_evolution_ab_gate',
        label: '运行自演进 A/B 回归门禁检验',
        action_type: 'run_evolution_ab_gate',
        target_tab: 'settings',
        params: {preset: 'safe_qualifier'},
        requires_confirmation: true,
        explanation: '跳转至自演进门禁并执行候选规则 A/B 回归检验，需点击确认。',
      };
    }
    if (/(沙盒试修|试修沙盒|patch\s*sandbox)/i.test(q)) {
      return {
        matched: true,
        intent: 'open_patch_sandbox',
        label: '打开在线沙盒试修工作台',
        action_type: 'open_patch_studio',
        target_tab: 'review',
        params: {},
        requires_confirmation: false,
        explanation: '打开内存级沙盒试修窗口，不改写原稿。',
      };
    }
    if (/(生态护栏|护栏沙盒|rail\s*sandbox)/i.test(q)) {
      return {
        matched: true,
        intent: 'open_ecosystem_sandbox',
        label: '查看 openJiuwen 生态护栏沙盒',
        action_type: 'open_ecosystem_sandbox',
        target_tab: 'ecosystem',
        params: {section: 'rail_sandbox'},
        requires_confirmation: false,
        explanation: '切换到「openJiuwen 生态」并定位至实时护栏攻防沙盒。',
      };
    }
    if (/(规划|任务规划|全量体检|12\s*维体检|统计与复现|断点暂停)/i.test(q)) {
      return {
        matched: true,
        intent: 'plan_research_task',
        label: `规划并执行自主科研任务：${q.slice(0, 28)}`,
        action_type: 'plan_and_execute_task',
        target_tab: 'workflow',
        params: {goal: q, allow_model: false},
        requires_confirmation: true,
        explanation: '切换到自主任务规划中心并按该目标动态编排 DAG，需点击确认。',
      };
    }
    return {matched: false};
  }

  async function routeCommand(query) {
    const q = String(query || '').trim();
    if (!q) return {matched: false};
    try {
      const res = await requestJson(API_COMMAND_ROUTE, {query: q}, 'POST');
      if (res && typeof res.matched === 'boolean') return res;
    } catch (_) {
      // Graceful client-side router fallback
    }
    return fallbackLocalRoute(q);
  }

  function executeRoutedAction(cmd) {
    if (!cmd || !cmd.matched) return;
    const dialog = byId('lunheng-palette');
    if (dialog?.open) dialog.close();

    const action = cmd.action_type;
    const params = cmd.params || {};

    if (action === 'load_fixture') {
      switchTab('review');
      if (window.lunhengInnovations && typeof window.lunhengInnovations.loadScenarioFixture === 'function') {
        window.lunhengInnovations.loadScenarioFixture(params.fixture_id || 'qasper_mutated');
      } else {
        document.querySelector(`[data-fixture="${params.fixture_id || 'qasper_mutated'}"]`)?.click();
      }
      return;
    }

    if (action === 'open_rebuttal_studio') {
      switchTab('review');
      setTimeout(() => {
        if (window.lunhengRebuttalStudio && typeof window.lunhengRebuttalStudio.open === 'function') {
          if (params.style && typeof window.lunhengRebuttalStudio.setStyle === 'function') {
            window.lunhengRebuttalStudio.setStyle(params.style);
          }
          window.lunhengRebuttalStudio.open();
        } else {
          byId('open-rebuttal-studio')?.click();
        }
      }, 60);
      return;
    }

    if (action === 'run_evolution_ab_gate') {
      switchTab('settings');
      setTimeout(() => {
        const panel = byId('evolution-ab-panel');
        panel?.scrollIntoView({behavior: 'smooth', block: 'start'});
        if (window.lunhengEvolutionArena && typeof window.lunhengEvolutionArena.runGate === 'function') {
          const presetObj = window.lunhengEvolutionArena.presets?.[params.preset || 'safe_qualifier'];
          void window.lunhengEvolutionArena.runGate(presetObj ? {...presetObj} : null);
        } else {
          byId('evo-ab-preset-safe')?.click();
        }
      }, 90);
      return;
    }

    if (action === 'compare_versions') {
      switchTab('history');
      setTimeout(() => {
        const panel = byId('version-compare-panel');
        panel?.scrollIntoView({behavior: 'smooth', block: 'start'});
        if (params.demo === 'qasper' && window.lunhengVersionCompare && typeof window.lunhengVersionCompare.compareDemo === 'function') {
          void window.lunhengVersionCompare.compareDemo();
        }
      }, 90);
      return;
    }

    if (action === 'open_patch_studio') {
      switchTab('review');
      setTimeout(() => {
        if (window.lunhengPatchStudio && typeof window.lunhengPatchStudio.open === 'function') {
          window.lunhengPatchStudio.open();
        } else {
          byId('open-patch-workbench')?.click();
        }
      }, 60);
      return;
    }

    if (action === 'plan_and_execute_task') {
      switchTab('workflow');
      mountPlannerPanel();
      setTimeout(() => {
        byId(PANEL_ID)?.scrollIntoView({behavior: 'smooth', block: 'start'});
        void planAndRun(params.goal || cmd.query || MISSION_TEMPLATES[0].goal, {
          allow_model: Boolean(params.allow_model),
        });
      }, 80);
      return;
    }

    if (action === 'open_ecosystem_sandbox' || action === 'open_benchmark_replay') {
      switchTab('ecosystem');
      setTimeout(() => {
        const targetId = params.section === 'connector_sandbox'
          ? 'connector-sandbox-panel'
          : (params.section === 'benchmark_replay' ? 'benchmark-replay-mount' : 'eco-sandbox-title');
        byId(targetId)?.scrollIntoView({behavior: 'smooth', block: 'start'});
      }, 180);
      return;
    }

    if (action === 'run_deterministic_review') {
      switchTab('review');
      setTimeout(() => {
        const btn = byId('run-review');
        if (btn && !btn.disabled) btn.click();
      }, 60);
      return;
    }

    if (action === 'start_mock_swarm') {
      switchTab('workflow');
      setTimeout(() => {
        byId('swarm-arena-panel')?.scrollIntoView({behavior: 'smooth', block: 'start'});
        const btn = byId('swarm-arena-start-mock');
        if (btn && !btn.disabled) btn.click();
      }, 90);
      return;
    }

    if (action === 'open_investigator') {
      byId('open-investigator')?.click();
      return;
    }

    if (cmd.target_tab) {
      switchTab(cmd.target_tab);
    }
  }

  function renderPaletteAgentRow(cmd) {
    const row = byId(PALETTE_ROW_ID);
    if (!row) return;
    viewState.lastRoutedCommand = cmd && cmd.matched ? cmd : null;
    if (!cmd || !cmd.matched) {
      row.hidden = true;
      row.innerHTML = '';
      return;
    }
    const tabLabel = TAB_LABELS[cmd.target_tab] || cmd.target_tab || '当前页';
    const confirmTag = cmd.requires_confirmation
      ? '<span class="v5p-pal-confirm-tag">需点击确认执行</span>'
      : '<span class="v5p-pal-tab">只读预览</span>';
    const btnLabel = cmd.requires_confirmation ? '确认执行 ↗' : '打开 ↗';

    row.innerHTML = `
      <div class="v5p-pal-copy">
        <div class="v5p-pal-tags">
          <span class="v5p-pal-badge">Agent 智能意图指令</span>
          <span class="v5p-pal-tab">目标页：${esc(tabLabel)}</span>
          ${confirmTag}
        </div>
        <strong class="v5p-pal-title">${esc(cmd.label)}</strong>
        <span class="v5p-pal-desc">${esc(cmd.explanation || '')}</span>
      </div>
      <button type="button" class="v5p-pal-run" id="lh-v5-palette-confirm-btn">${esc(btnLabel)}</button>
    `;
    row.hidden = false;

    const btn = byId('lh-v5-palette-confirm-btn');
    if (btn) {
      btn.onclick = ev => {
        ev.preventDefault();
        ev.stopPropagation();
        executeRoutedAction(cmd);
      };
    }
  }

  function hookCommandPalette() {
    if (viewState.paletteHooked) return true;
    const dialog = byId('lunheng-palette');
    const input = byId('palette-input');
    const results = byId('palette-results');
    if (!dialog || !input || !results) return false;

    injectScopedStyles();
    if (!byId(PALETTE_ROW_ID)) {
      const row = document.createElement('div');
      row.id = PALETTE_ROW_ID;
      row.setAttribute('role', 'region');
      row.setAttribute('aria-label', 'Agent 智能意图指令');
      row.hidden = true;
      results.parentNode.insertBefore(row, results);
    }

    input.addEventListener('input', () => {
      const q = input.value.trim();
      clearTimeout(viewState.paletteTimer);
      if (!q || q.length < 2) {
        viewState.paletteSeq++;
        renderPaletteAgentRow(null);
        return;
      }
      const seq = ++viewState.paletteSeq;
      viewState.paletteTimer = setTimeout(async () => {
        const res = await routeCommand(q);
        if (seq !== viewState.paletteSeq || !dialog.open) return;
        renderPaletteAgentRow(res);
      }, 120);
    });

    dialog.addEventListener('close', () => {
      clearTimeout(viewState.paletteTimer);
      viewState.paletteSeq++;
      renderPaletteAgentRow(null);
    });

    viewState.paletteHooked = true;
    return true;
  }

  /* =========================================================================
   * Boot & Tab Visibility Observer
   * ========================================================================= */
  function observeWorkflowTab() {
    const workflowTab = byId('workflow-tab');
    if (!workflowTab) return;
    if (!workflowTab.hidden) {
      void refreshTasks();
    }
    if (typeof MutationObserver === 'function') {
      const observer = new MutationObserver(() => {
        if (!workflowTab.hidden) {
          mountPlannerPanel();
          void refreshTasks();
        }
      });
      observer.observe(workflowTab, {attributes: true, attributeFilter: ['hidden']});
    }
  }

  function boot() {
    injectScopedStyles();
    mountPlannerPanel();
    observeWorkflowTab();
    if (!hookCommandPalette()) {
      setTimeout(hookCommandPalette, 250);
    }
  }

  window.lunhengPlannerStudio = {
    planAndRun,
    resumeTask,
    cancelTask,
    refreshTasks,
    routeCommand,
    getState: () => ({
      activeTask: viewState.activeTask,
      recentTasks: [...viewState.recentTasks],
      busy: viewState.busy,
      lastRoutedCommand: viewState.lastRoutedCommand,
    }),
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, {once: true});
  } else {
    boot();
  }
})();
