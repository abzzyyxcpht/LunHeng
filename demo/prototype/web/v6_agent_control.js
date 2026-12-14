'use strict';
(() => {
  const STYLE_ID = 'lh-v6-agent-control-styles';
  const PANEL_ID = 'v6-agent-control-panel';
  const ACTIVE_PROJECT_KEY = 'lunheng.v5.active_project_id';

  const API_TOOLS = '/api/v6/tools';
  const API_RUNS = '/api/v6/agent/runs';
  const API_RESUME = '/api/v6/agent/runs/resume';
  const API_REPLAN = '/api/v6/agent/runs/replan';
  const API_CANCEL = '/api/v6/agent/runs/cancel';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const GOAL_PRESETS = Object.freeze([
    {
      id: 'comprehensive_replan_hitl',
      label: '全面一致性审查 + 动态重规划与人工确认',
      hint: '规则基线 → 发现确认冲突时动态增补证据智能与 HITL 审批关口',
      goal: '全面检查论文结果、方法、图表和结论一致性并触发动态重规划与人工确认',
    },
    {
      id: 'stats_citations',
      label: '统计复算、消歧与引文离线核查',
      hint: '精确有理数复算 · 限定词消歧 · 引文防 SSRF（缺失前置条件安全跳过）',
      goal: '统计复算、子集限定词消歧与引文元数据离线核查',
    },
    {
      id: 'venue_invalidation',
      label: '目标刊物规范差距与证据失效基线',
      hint: 'ACL/NeurIPS 投稿差距体检 + SHA-256 证据依赖指纹锁定',
      goal: '面向 ACL 与 NeurIPS 的目标刊物规范差距分析并建立证据失效依赖基线',
    },
    {
      id: 'deep_rebuttal',
      label: '深度反证调查与回复信草拟',
      hint: '轨道 A 证据链 + 轨道 B 离线 ReAct 调查 + 逐点回复信草稿',
      goal: '执行全文深度反证调查、证据链研判并草拟逐点审稿回复信',
    },
  ]);

  const FILTER_TABS = Object.freeze([
    {key: 'all', label: '全部'},
    {key: 'awaiting_human', label: '等待人工确认'},
    {key: 'paused', label: '已暂停'},
    {key: 'completed', label: '已完成'},
    {key: 'failed', label: '已失败'},
    {key: 'cancelled', label: '已取消'},
  ]);

  const STATUS_META = Object.freeze({
    planned: {label: '已规划', tone: 'neutral'},
    running: {label: '执行中', tone: 'agent'},
    awaiting_human: {label: '等待人工确认', tone: 'warning'},
    paused: {label: '已暂停', tone: 'warning'},
    completed: {label: '已完成', tone: 'success'},
    failed: {label: '已失败', tone: 'danger'},
    cancelled: {label: '已取消', tone: 'neutral'},
    pending: {label: '待执行', tone: 'neutral'},
    skipped_precondition: {label: '前置条件跳过', tone: 'info'},
    skipped_dependency: {label: '依赖未满足跳过', tone: 'warning'},
    rejected: {label: '已退回', tone: 'danger'},
  });

  const TRACK_META = Object.freeze({
    A_deterministic: {label: '轨道 A · 确定性', tone: 'accent'},
    B_agent: {label: '轨道 B · Agent', tone: 'agent'},
    human_gate: {label: '人工审批关口', tone: 'warning'},
  });

  const PERM_LABELS = Object.freeze({
    read_only: '只读',
    local_audit: '本地审计写入',
    external_consent_required: '外部需显式授权',
    human_approval_required: '强制人工审批',
  });

  const SIDE_EFFECT_LABELS = Object.freeze({
    none: '无副作用',
    local_state_write: '仅写本机 WAL',
    external_read: '可选外发只读',
    author_decision_required: '需作者裁决',
  });

  const ACTION_TYPE_LABELS = Object.freeze({
    confirm_evidence_sufficiency: '确认证据充分性并继续后续步骤',
    close_finding_proposal: '工单关闭提案审批（规则工单不可自动关闭）',
    approve_evolution: '候选规则演进审批',
    finalize_author_report: '作者最终审计报告定稿确认',
    external_side_effect: '外部模型/网络调用确认',
  });

  const REPLAN_EXTRA_OPTIONS = Object.freeze([
    {name: 'evidence_intelligence', label: '证据链智能研判'},
    {name: 'evidence_invalidation', label: '证据失效指纹'},
    {name: 'venue_gap_analysis', label: '目标刊物差距'},
    {name: 'rebuttal_preview', label: '逐点回复信草稿'},
    {name: 'react_deep_investigation', label: 'ReAct 深度调查'},
  ]);

  const ctrlState = {
    manifest: null,
    toolsOpen: false,
    runs: [],
    activeRun: null,
    filterStatus: 'all',
    activePresetId: GOAL_PRESETS[0].id,
    scopeByProject: false,
    busy: false,
    loadingRuns: false,
    loadingTools: false,
    statusMessage: '就绪：支持 12 项注册能力、动态重规划、预算硬上限与作者人工确认关口（默认 0 模型本地确定性运行）。',
    statusIsError: false,
  };

  function getWorkspaceState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function getActiveProjectId() {
    try {
      return String(localStorage.getItem(ACTIVE_PROJECT_KEY) || '').trim();
    } catch (_) {
      return '';
    }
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

  function unwrapRun(data) {
    if (data && data.run && typeof data.run === 'object' && data.run.run_id) {
      return data.run;
    }
    return data && typeof data === 'object' ? data : null;
  }

  function unwrapRunList(data) {
    if (Array.isArray(data)) return data;
    if (Array.isArray(data?.runs)) return data.runs;
    if (Array.isArray(data?.tasks)) return data.tasks;
    return [];
  }

  function unwrapManifest(data) {
    if (data && Array.isArray(data.tools)) return data;
    if (data && data.manifest && Array.isArray(data.manifest.tools)) return data.manifest;
    return null;
  }

  function chipHtml(label, tone = 'neutral') {
    return `<span class="v6c-chip tone-${esc(tone)}">${esc(label)}</span>`;
  }

  function statusChipHtml(status) {
    const meta = STATUS_META[status] || {label: status || '未知', tone: 'neutral'};
    return chipHtml(meta.label, meta.tone);
  }

  function trackChipHtml(track) {
    const meta = TRACK_META[track] || {label: track || '工具', tone: 'neutral'};
    return chipHtml(meta.label, meta.tone);
  }

  function setStatus(message, isError = false) {
    ctrlState.statusMessage = message;
    ctrlState.statusIsError = Boolean(isError);
    const el = byId('v6-agent-status');
    if (el) {
      el.textContent = message;
      el.classList.toggle('is-error', ctrlState.statusIsError);
    }
  }

  /* =========================================================================
   * Scoped Token-Only Stylesheet (V5/V6 Cool Slate Minimalism)
   * - Strictly CSS variables from tokens.css / v5_modern.css
   * - Zero hardcoded hex literals
   * - Zero border-left / border-inline-start
   * - Zero font-weight > 600, zero negative letter-spacing
   * - Zero horizontal overflow down to 390px (and 320px)
   * ========================================================================= */
  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${PANEL_ID}, #${PANEL_ID} * {
        box-sizing: border-box;
      }

      #${PANEL_ID} {
        margin: 0 0 var(--space-5);
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-l);
        box-shadow: var(--shadow-xs);
        color: var(--text);
        font-family: var(--font-body);
        font-weight: 400;
        letter-spacing: 0;
        min-width: 0;
        max-width: 100%;
        overflow: hidden;
      }

      #${PANEL_ID} h2,
      #${PANEL_ID} h3,
      #${PANEL_ID} h4,
      #${PANEL_ID} b,
      #${PANEL_ID} strong,
      #${PANEL_ID} th {
        font-weight: 600;
        letter-spacing: 0;
      }

      #${PANEL_ID} .v6c-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-4) var(--space-5) var(--space-3);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-head-copy {
        min-width: 0;
        flex: 1 1 240px;
      }

      #${PANEL_ID} .v6c-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        margin-bottom: var(--space-1);
        padding: 2px 8px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--agent-rgb), 0.28);
        background: var(--agent-soft);
        color: var(--agent);
        font-size: 11.5px;
        font-weight: 500;
        line-height: 1.4;
      }

      #${PANEL_ID} .v6c-head h2 {
        margin: 0;
        font-family: var(--font-display);
        font-size: 17px;
        line-height: 1.35;
        color: var(--text);
      }

      #${PANEL_ID} .v6c-head p {
        margin: var(--space-1) 0 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-head-tools {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 8px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11.5px;
        font-weight: 500;
        line-height: 1.4;
        max-width: 100%;
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-chip.tone-accent {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.30);
        color: var(--accent);
      }

      #${PANEL_ID} .v6c-chip.tone-agent,
      #${PANEL_ID} .v6c-chip.tone-info {
        background: var(--agent-soft);
        border-color: rgba(var(--agent-rgb), 0.30);
        color: var(--agent);
      }

      #${PANEL_ID} .v6c-chip.tone-success {
        background: var(--success-soft);
        border-color: rgba(var(--green-rgb), 0.30);
        color: var(--success);
      }

      #${PANEL_ID} .v6c-chip.tone-warning {
        background: var(--warning-soft);
        border-color: rgba(var(--warning-rgb), 0.32);
        color: var(--warning);
      }

      #${PANEL_ID} .v6c-chip.tone-danger {
        background: var(--danger-soft);
        border-color: rgba(var(--mark-rgb), 0.32);
        color: var(--danger);
      }

      #${PANEL_ID} .v6c-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 32px;
        padding: 5px 12px;
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 500 12.5px/1.35 var(--font-body);
        cursor: pointer;
        max-width: 100%;
        transition: background var(--dur-fast) var(--ease),
                    border-color var(--dur-fast) var(--ease),
                    color var(--dur-fast) var(--ease);
      }

      #${PANEL_ID} .v6c-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--control-border);
      }

      #${PANEL_ID} .v6c-btn:disabled {
        opacity: 0.48;
        cursor: not-allowed;
      }

      #${PANEL_ID} .v6c-btn.is-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
        font-weight: 600;
      }

      #${PANEL_ID} .v6c-btn.is-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
      }

      #${PANEL_ID} .v6c-btn.is-agent {
        background: var(--agent-soft);
        border-color: rgba(var(--agent-rgb), 0.36);
        color: var(--agent);
      }

      #${PANEL_ID} .v6c-btn.is-agent:hover:not(:disabled) {
        background: var(--agent);
        border-color: var(--agent);
        color: var(--on-accent);
      }

      #${PANEL_ID} .v6c-btn.is-warning {
        background: var(--warning-soft);
        border-color: rgba(var(--warning-rgb), 0.36);
        color: var(--warning);
      }

      #${PANEL_ID} .v6c-btn.is-danger {
        background: var(--danger-soft);
        border-color: rgba(var(--mark-rgb), 0.36);
        color: var(--danger);
      }

      #${PANEL_ID} .v6c-btn.is-danger:hover:not(:disabled) {
        background: var(--danger);
        border-color: var(--danger);
        color: var(--on-accent);
      }

      #${PANEL_ID} .v6c-btn.is-mini {
        min-height: 27px;
        padding: 3px 9px;
        font-size: 12px;
      }

      /* Tool Capability Registry Drawer */
      #${PANEL_ID} .v6c-tools-drawer {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        padding: var(--space-3) var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-tools-drawer[hidden] {
        display: none;
      }

      #${PANEL_ID} .v6c-drawer-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v6c-drawer-head h3 {
        margin: 0;
        font-size: 14px;
        color: var(--text);
      }

      #${PANEL_ID} .v6c-tools-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-tool-card {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        padding: 10px 12px;
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-tool-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v6c-tool-name {
        font: 500 11.5px/1.35 var(--font-mono);
        color: var(--agent);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-tool-desc {
        margin: 0;
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-pill-row {
        display: flex;
        align-items: center;
        gap: 5px;
        flex-wrap: wrap;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-schema-details {
        border-top: 1px solid var(--border);
        padding-top: 6px;
        font-size: 11.5px;
        color: var(--text-muted);
      }

      #${PANEL_ID} .v6c-schema-details summary {
        cursor: pointer;
        color: var(--accent);
        font-weight: 500;
      }

      #${PANEL_ID} .v6c-schema-pre {
        margin: 6px 0 0;
        padding: 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 400 11px/1.45 var(--font-mono);
        max-height: 160px;
        overflow: auto;
        white-space: pre-wrap;
        word-break: break-word;
      }

      /* Launch & Budget Composer */
      #${PANEL_ID} .v6c-presets {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-preset-btn {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 3px;
        width: 100%;
        min-width: 0;
        padding: 9px 11px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        color: var(--text);
        text-align: left;
        cursor: pointer;
        font-family: var(--font-body);
        transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease);
      }

      #${PANEL_ID} .v6c-preset-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }

      #${PANEL_ID} .v6c-preset-btn.is-active {
        background: var(--accent-soft);
        border-color: var(--accent);
      }

      #${PANEL_ID} .v6c-preset-btn strong {
        font-size: 12.5px;
        line-height: 1.35;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-preset-btn.is-active strong {
        color: var(--accent);
      }

      #${PANEL_ID} .v6c-preset-btn small {
        font-size: 11.5px;
        line-height: 1.4;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-composer {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        padding: var(--space-3) var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-label {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        gap: var(--space-2);
        flex-wrap: wrap;
        font-size: 12px;
        font-weight: 500;
        color: var(--text-secondary);
      }

      #${PANEL_ID} .v6c-textarea,
      #${PANEL_ID} .v6c-input {
        width: 100%;
        min-width: 0;
        padding: 7px 10px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 13px/1.45 var(--font-body);
      }

      #${PANEL_ID} .v6c-textarea {
        min-height: 54px;
        resize: vertical;
      }

      #${PANEL_ID} .v6c-budget-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-budget-field {
        display: flex;
        flex-direction: column;
        gap: 4px;
        font-size: 11.5px;
        color: var(--text-secondary);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-budget-field input {
        width: 100%;
        min-width: 0;
        min-height: 32px;
        padding: 4px 8px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 500 12.5px/1.3 var(--font-mono);
      }

      #${PANEL_ID} .v6c-consent {
        display: flex;
        align-items: flex-start;
        gap: var(--space-2);
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        cursor: pointer;
      }

      #${PANEL_ID} .v6c-consent input {
        margin-top: 2px;
        accent-color: var(--accent);
        flex: 0 0 auto;
      }

      #${PANEL_ID} .v6c-action-row {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-status-line {
        margin: 0;
        font-size: 12px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-status-line.is-error {
        color: var(--danger);
      }

      /* Resource & Budget Meters (Estimate vs Measured) */
      #${PANEL_ID} .v6c-meters-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
        gap: var(--space-3);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-meter-card {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        padding: var(--space-3);
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-meter-title {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
        font-size: 12.5px;
        color: var(--text);
      }

      #${PANEL_ID} .v6c-meter-note {
        margin: 0;
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-bar-track {
        width: 100%;
        height: 6px;
        border-radius: var(--radius-s);
        background: var(--border);
        overflow: hidden;
      }

      #${PANEL_ID} .v6c-bar-fill {
        height: 100%;
        border-radius: var(--radius-s);
        background: var(--accent);
        transition: width var(--dur) var(--ease);
      }

      #${PANEL_ID} .v6c-bar-fill.is-warn {
        background: var(--warning);
      }

      #${PANEL_ID} .v6c-kpi-mini-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 6px;
      }

      #${PANEL_ID} .v6c-kpi-mini {
        padding: 6px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-kpi-mini span {
        display: block;
        font-size: 11px;
        color: var(--text-muted);
      }

      #${PANEL_ID} .v6c-kpi-mini strong {
        display: block;
        margin-top: 2px;
        font: 600 13px/1.3 var(--font-mono);
        color: var(--text);
        overflow-wrap: anywhere;
      }

      /* Human-in-the-Loop Checkpoint Approval Card */
      #${PANEL_ID} .v6c-hitl-card {
        border: 1px solid rgba(var(--warning-rgb), 0.42);
        border-radius: var(--radius-m);
        background: var(--warning-soft);
        padding: var(--space-3) var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-hitl-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v6c-hitl-head h3 {
        margin: 0;
        font-size: 14px;
        color: var(--warning);
      }

      #${PANEL_ID} .v6c-hitl-copy {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      /* Dynamic Replan Trail */
      #${PANEL_ID} .v6c-section-box {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        padding: var(--space-3) var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-section-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v6c-section-head h3 {
        margin: 0;
        font-size: 13.5px;
        color: var(--text);
      }

      #${PANEL_ID} .v6c-replan-list {
        margin: 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      #${PANEL_ID} .v6c-replan-item {
        padding: 8px 10px;
        border: 1px solid rgba(var(--agent-rgb), 0.28);
        border-radius: var(--radius-s);
        background: var(--agent-soft);
        display: flex;
        flex-direction: column;
        gap: 4px;
        font-size: 12px;
        line-height: 1.45;
        color: var(--text);
        min-width: 0;
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-replan-controls {
        border-top: 1px solid var(--border);
        padding-top: var(--space-2);
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-tool-checks {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
      }

      #${PANEL_ID} .v6c-tool-check {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        font-size: 12px;
        color: var(--text-secondary);
        cursor: pointer;
      }

      /* Execution Steps DAG */
      #${PANEL_ID} .v6c-step-list {
        margin: 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-step-card {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        padding: 10px 12px;
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-step-card.is-completed {
        border-color: rgba(var(--green-rgb), 0.34);
      }

      #${PANEL_ID} .v6c-step-card.is-awaiting_human,
      #${PANEL_ID} .v6c-step-card.is-paused {
        border-color: rgba(var(--warning-rgb), 0.40);
      }

      #${PANEL_ID} .v6c-step-card.is-failed,
      #${PANEL_ID} .v6c-step-card.is-rejected {
        border-color: rgba(var(--mark-rgb), 0.40);
      }

      #${PANEL_ID} .v6c-step-top {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v6c-step-left {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-step-idx {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-width: 22px;
        height: 22px;
        padding: 0 6px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border-strong);
        background: var(--surface-subtle);
        font: 600 11px/1 var(--font-mono);
        color: var(--text);
      }

      #${PANEL_ID} .v6c-step-meta {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
        font-size: 11.5px;
        color: var(--text-muted);
      }

      #${PANEL_ID} .v6c-step-summary {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-anchors {
        margin: 6px 0 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 5px;
      }

      #${PANEL_ID} .v6c-anchor {
        padding: 6px 9px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        font-size: 11.5px;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-anchor-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
        margin-bottom: 2px;
      }

      /* Unified Run List & Filter Tabs */
      #${PANEL_ID} .v6c-filter-bar {
        display: flex;
        align-items: center;
        gap: 4px;
        flex-wrap: wrap;
        padding: 4px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
      }

      #${PANEL_ID} .v6c-filter-tab {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        min-height: 28px;
        padding: 4px 9px;
        border: 1px solid transparent;
        border-radius: var(--radius-s);
        background: transparent;
        color: var(--text-secondary);
        font: 500 12px/1.3 var(--font-body);
        cursor: pointer;
      }

      #${PANEL_ID} .v6c-filter-tab:hover {
        background: var(--surface-hover);
        color: var(--text);
      }

      #${PANEL_ID} .v6c-filter-tab.is-active {
        background: var(--surface);
        border-color: var(--border);
        color: var(--text);
        font-weight: 600;
        box-shadow: var(--shadow-xs);
      }

      #${PANEL_ID} .v6c-filter-tab span {
        font: 500 11px/1.2 var(--font-mono);
        color: var(--text-muted);
      }

      #${PANEL_ID} .v6c-runs-list {
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-width: 0;
      }

      #${PANEL_ID} .v6c-run-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: 9px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        min-width: 0;
      }

      #${PANEL_ID} .v6c-run-row.is-selected {
        border-color: var(--accent);
        background: var(--accent-soft);
      }

      #${PANEL_ID} .v6c-run-copy {
        min-width: 0;
        flex: 1 1 200px;
        display: flex;
        flex-direction: column;
        gap: 3px;
      }

      #${PANEL_ID} .v6c-run-copy strong {
        font-size: 13px;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-run-copy small {
        font-size: 11.5px;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }

      #${PANEL_ID} .v6c-run-actions {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }

      #${PANEL_ID} .v6c-empty {
        padding: var(--space-4);
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        color: var(--text-muted);
        font-size: 12.5px;
        line-height: 1.5;
        text-align: center;
      }

      #${PANEL_ID} .v6c-replan-input {
        flex: 1 1 180px;
      }

      @media (max-width: 640px) {
        #${PANEL_ID} .v6c-head,
        #${PANEL_ID} .v6c-body {
          padding-left: var(--space-3);
          padding-right: var(--space-3);
        }
        #${PANEL_ID} .v6c-presets,
        #${PANEL_ID} .v6c-tools-grid,
        #${PANEL_ID} .v6c-meters-grid,
        #${PANEL_ID} .v6c-budget-grid {
          grid-template-columns: 1fr;
        }
        #${PANEL_ID} .v6c-btn {
          white-space: normal;
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Rendering Helpers
   * ========================================================================= */
  function renderToolsDrawer() {
    const drawer = byId('v6-tools-drawer');
    const toggleBtn = byId('v6-toggle-tools');
    if (toggleBtn) {
      const count = ctrlState.manifest?.tool_count ?? ctrlState.manifest?.tools?.length ?? 12;
      toggleBtn.textContent = ctrlState.toolsOpen ? `收起工具注册表 (${count})` : `工具能力注册表 (${count})`;
      toggleBtn.setAttribute('aria-expanded', String(ctrlState.toolsOpen));
    }
    if (!drawer) return;
    drawer.hidden = !ctrlState.toolsOpen;
    if (!ctrlState.toolsOpen) return;

    if (ctrlState.loadingTools && !ctrlState.manifest) {
      drawer.innerHTML = '<div class="v6c-empty">正在读取 V6 工具能力注册表清单…</div>';
      return;
    }
    const manifest = ctrlState.manifest;
    if (!manifest || !Array.isArray(manifest.tools) || !manifest.tools.length) {
      drawer.innerHTML = '<div class="v6c-empty">暂未获取到 V6 工具能力清单（请确认后端 `/api/v6/tools` 已挂载）。</div>';
      return;
    }

    const tracks = manifest.tracks || {};
    const cardsHtml = manifest.tools.map(tool => {
      const permLabel = PERM_LABELS[tool.permission_level] || tool.permission_level;
      const sideLabel = SIDE_EFFECT_LABELS[tool.side_effects] || tool.side_effects;
      const preList = Array.isArray(tool.preconditions) && tool.preconditions.length
        ? tool.preconditions.join(', ')
        : '无';
      const taskTypes = Array.isArray(tool.task_types) ? tool.task_types.join(' / ') : '';
      const retry = tool.retry_policy || {};
      const schemaPreview = JSON.stringify(
        {input_schema: tool.input_schema, output_schema: tool.output_schema},
        null,
        2
      );
      return `<article class="v6c-tool-card">
        <div class="v6c-tool-head">
          <div>
            <strong>${esc(tool.title)}</strong>
            <div class="v6c-tool-name">${esc(tool.name)}</div>
          </div>
          ${trackChipHtml(tool.track)}
        </div>
        <p class="v6c-tool-desc">${esc(tool.description)}</p>
        <div class="v6c-pill-row">
          ${chipHtml(`权限：${permLabel}`, tool.permission_level === 'human_approval_required' ? 'warning' : 'neutral')}
          ${chipHtml(sideLabel, 'neutral')}
          ${chipHtml(tool.idempotent ? '幂等可重放' : '非幂等人工态', tool.idempotent ? 'success' : 'warning')}
          ${tool.parallel_safe ? chipHtml('可并行', 'info') : chipHtml('串行受控', 'neutral')}
          ${tool.mcp_mapped ? chipHtml('MCP 已映射', 'accent') : ''}
          ${tool.openjiuwen_compatible ? chipHtml('openJiuwen 兼容', 'agent') : ''}
        </div>
        <div class="v6c-step-meta">
          <span>能力域：<code>${esc(taskTypes)}</code></span>
          <span>前置条件：<code>${esc(preList)}</code></span>
          <span>超时 ${esc(tool.timeout_s)}s · 重试上限 ${esc(retry.max_retries ?? 0)}</span>
        </div>
        <details class="v6c-schema-details">
          <summary>查看输入 / 输出 JSON Schema</summary>
          <pre class="v6c-schema-pre">${esc(schemaPreview)}</pre>
        </details>
      </article>`;
    }).join('');

    drawer.innerHTML = `
      <div class="v6c-drawer-head">
        <h3>V6 工具能力注册表（${esc(manifest.tool_count || manifest.tools.length)} 项注册能力）</h3>
        <div class="v6c-pill-row">
          ${chipHtml(`轨道 A 确定性 ${tracks.A_deterministic ?? 0}`, 'accent')}
          ${chipHtml(`轨道 B Agent ${tracks.B_agent ?? 0}`, 'agent')}
          ${chipHtml(`人工关口 ${tracks.human_gate ?? 0}`, 'warning')}
          ${chipHtml(`MCP 映射 ${manifest.mcp_mapped_count ?? 0}`, 'info')}
        </div>
      </div>
      <p class="v6c-meter-note">${esc(manifest.epistemic_notice || '')}</p>
      <div class="v6c-tools-grid">${cardsHtml}</div>
    `;
  }

  function renderActiveRun() {
    const host = byId('v6-agent-active');
    const badge = byId('v6-agent-badge');
    const run = ctrlState.activeRun;

    if (badge) {
      if (ctrlState.busy) {
        badge.className = 'v6c-chip tone-agent';
        badge.textContent = '编排执行中…';
      } else if (!run) {
        badge.className = 'v6c-chip tone-neutral';
        badge.textContent = 'V6 就绪 · SQLite WAL';
      } else {
        const meta = STATUS_META[run.status] || {label: run.status, tone: 'neutral'};
        badge.className = `v6c-chip tone-${meta.tone}`;
        badge.textContent = meta.label;
      }
    }

    if (!host) return;
    if (!run) {
      host.innerHTML = '<div class="v6c-empty">选择上方目标预设或输入科研核查目标，点击「启动自主规划执行」即可体验能力驱动 DAG、动态重规划、预算硬上限与作者人工审批关口。</div>';
      return;
    }

    const budget = run.budget || {};
    const usage = run.usage || {};
    const steps = Array.isArray(run.steps) ? run.steps : [];
    const replans = Array.isArray(run.replan_history) ? run.replan_history : [];
    const pendingCp = run.pending_checkpoint || (Array.isArray(run.checkpoints) ? run.checkpoints.find(c => c.status === 'pending') : null);

    const maxTools = Math.max(1, Number(budget.max_tool_calls || 12));
    const usedTools = Number(usage.tool_calls || 0);
    const toolBarPct = Math.min(100, Math.round((usedTools / maxTools) * 100));
    const toolNearCap = usedTools >= maxTools;

    const stepsTotal = Number(usage.steps_total ?? steps.length);
    const stepsDone = Number(usage.steps_completed ?? steps.filter(s => s.status === 'completed').length);
    const tokensText = usage.tokens_reported === null || usage.tokens_reported === undefined
      ? (Number(usage.model_calls || 0) === 0 ? '0 LLM（未回报）' : '未回报')
      : String(usage.tokens_reported);

    const metersHtml = `
      <div class="v6c-meters-grid" aria-label="资源预估与实测消耗">
        <div class="v6c-meter-card">
          <div class="v6c-meter-title">
            <strong>运行前预估范围（预估值）</strong>
            ${chipHtml('预估值 · 仅作规划参考', 'info')}
          </div>
          <p class="v6c-meter-note">${esc(budget.estimated_range_label || '预估值：以实际工具执行为准')}</p>
          <div class="v6c-kpi-mini-grid">
            <div class="v6c-kpi-mini"><span>工具调用上限</span><strong>${esc(budget.max_tool_calls ?? 12)} 次</strong></div>
            <div class="v6c-kpi-mini"><span>时长硬上限</span><strong>${esc(budget.max_wall_s ?? 30)} s</strong></div>
            <div class="v6c-kpi-mini"><span>重试上限</span><strong>${esc(budget.max_retries ?? 2)} 次</strong></div>
            <div class="v6c-kpi-mini"><span>模型调用上限</span><strong>${esc(budget.max_model_calls ?? 0)} 次</strong></div>
          </div>
        </div>

        <div class="v6c-meter-card">
          <div class="v6c-meter-title">
            <strong>实测消耗（真实度量）</strong>
            ${statusChipHtml(run.status)}
          </div>
          <div class="v6c-bar-track" aria-hidden="true">
            <div class="v6c-bar-fill ${toolNearCap ? 'is-warn' : ''}" style="width:${toolBarPct}%"></div>
          </div>
          <p class="v6c-meter-note">工具调用实测 ${esc(usedTools)} / ${esc(maxTools)} 次 · 步骤完成 ${esc(stepsDone)} / ${esc(stepsTotal)} 步${run.pause_reason ? ` · 暂停原因：${esc(run.pause_reason)}` : ''}</p>
          <div class="v6c-kpi-mini-grid">
            <div class="v6c-kpi-mini"><span>实测累计耗时</span><strong>${esc(usage.elapsed_ms ?? 0)} ms</strong></div>
            <div class="v6c-kpi-mini"><span>Token 消耗</span><strong>${esc(tokensText)}</strong></div>
            <div class="v6c-kpi-mini"><span>实际重试次数</span><strong>${esc(usage.retries ?? 0)} 次</strong></div>
            <div class="v6c-kpi-mini"><span>零重算跳过步</span><strong>${esc(usage.skipped_already_completed_count ?? 0)} 步</strong></div>
          </div>
        </div>
      </div>
    `;

    // Inline Author Human-in-the-Loop Approval Card
    const hitlHtml = (run.status === 'awaiting_human' && pendingCp)
      ? `<section class="v6c-hitl-card" role="region" aria-label="作者人工确认审批关口">
          <div class="v6c-hitl-head">
            <h3>需要作者人工确认（HITL 敏感动作关口）</h3>
            <div class="v6c-pill-row">
              ${chipHtml(ACTION_TYPE_LABELS[pendingCp.action_type] || pendingCp.action_type, 'warning')}
              ${chipHtml(pendingCp.checkpoint_id, 'neutral')}
            </div>
          </div>
          <p class="v6c-hitl-copy"><strong>触发原因：</strong>${esc(pendingCp.reason || '')}</p>
          <p class="v6c-hitl-copy"><strong>当前证据摘要：</strong>${esc(pendingCp.evidence_summary || '')}</p>
          <label class="v6c-label" for="v6-hitl-note">
            <span>作者审批备注（可选，写入审计轨迹；不会自动关闭确定性规则工单）</span>
          </label>
          <textarea id="v6-hitl-note" class="v6c-textarea" rows="2" maxlength="1000" placeholder="例如：已核对表格与正文差异，批准继续完成审计报告或退回重规划…"></textarea>
          <div class="v6c-action-row">
            <button type="button" class="v6c-btn is-primary" data-v6-hitl-decision="approve" data-v6-cp-id="${esc(pendingCp.checkpoint_id)}" ${ctrlState.busy ? 'disabled' : ''}>批准继续</button>
            <button type="button" class="v6c-btn is-warning" data-v6-hitl-decision="reject" data-v6-cp-id="${esc(pendingCp.checkpoint_id)}" ${ctrlState.busy ? 'disabled' : ''}>退回重规划</button>
            <button type="button" class="v6c-btn is-agent" data-v6-hitl-decision="request_revision" data-v6-cp-id="${esc(pendingCp.checkpoint_id)}" ${ctrlState.busy ? 'disabled' : ''}>要求修订并锁指纹</button>
            <button type="button" class="v6c-btn is-danger" data-v6-cancel-run="${esc(run.run_id)}" ${ctrlState.busy ? 'disabled' : ''}>取消任务</button>
          </div>
        </section>`
      : '';

    // Dynamic Replan Trail + Manual Replan Controls
    const replanItemsHtml = replans.length
      ? `<ul class="v6c-replan-list">${replans.map(rp => {
          const added = Array.isArray(rp.added_tools) && rp.added_tools.length
            ? rp.added_tools.join(', ')
            : (Array.isArray(rp.added_steps) && rp.added_steps.length ? rp.added_steps.join(', ') : '无新增');
          const skipped = Array.isArray(rp.skipped_steps) && rp.skipped_steps.length
            ? ` · 跳过：${rp.skipped_steps.join(', ')}`
            : '';
          return `<li class="v6c-replan-item">
            <div><strong>${esc(rp.trigger_step || 'replan')}</strong> (${esc(rp.trigger_tool || '')}) → <strong>动态增补：${esc(added)}</strong>${esc(skipped)} · <span>${esc(formatTime(rp.timestamp))}</span></div>
            <div>原因：${esc(rp.reason || '')}</div>
          </li>`;
        }).join('')}</ul>`
      : '<p class="v6c-meter-note">尚未触发动态重规划。当规则基线检出已确认冲突或作者发起手动重规划时，完整轨迹将记录于此。</p>';

    const canManualReplan = run.status !== 'cancelled';
    const manualReplanHtml = canManualReplan
      ? `<div class="v6c-replan-controls">
          <div class="v6c-label"><span>手动动态重规划（已完成幂等步骤零重算）</span></div>
          <div class="v6c-tool-checks">
            ${REPLAN_EXTRA_OPTIONS.map(opt => `
              <label class="v6c-tool-check">
                <input type="checkbox" name="v6-replan-extra" value="${esc(opt.name)}">
                <span>${esc(opt.label)}</span>
              </label>`).join('')}
          </div>
          <div class="v6c-action-row">
            <input type="text" id="v6-replan-goal" class="v6c-input v6c-replan-input" placeholder="可选：输入追加/调整后的研究核查目标" value="">
            <button type="button" class="v6c-btn is-agent" id="v6-replan-submit" ${ctrlState.busy ? 'disabled' : ''}>应用重规划并续跑 ↻</button>
            ${['paused', 'failed'].includes(run.status) ? `<button type="button" class="v6c-btn is-primary" data-v6-resume-run="${esc(run.run_id)}" ${ctrlState.busy ? 'disabled' : ''}>零重算恢复执行 ↻</button>` : ''}
            ${['planned', 'running', 'paused', 'failed', 'awaiting_human'].includes(run.status) ? `<button type="button" class="v6c-btn is-danger" data-v6-cancel-run="${esc(run.run_id)}" ${ctrlState.busy ? 'disabled' : ''}>取消任务</button>` : ''}
          </div>
        </div>`
      : '';

    const replanSectionHtml = `
      <section class="v6c-section-box" aria-label="动态重规划轨迹">
        <div class="v6c-section-head">
          <h3>动态重规划轨迹（${esc(replans.length)} 次调整）</h3>
          ${chipHtml(`运行 ID：${run.run_id}`, 'neutral')}
        </div>
        ${replanItemsHtml}
        ${manualReplanHtml}
      </section>
    `;

    // Execution DAG Steps
    const stepsHtml = steps.map((step, idx) => {
      const st = step.status || 'pending';
      const deps = Array.isArray(step.depends_on) ? step.depends_on : [];
      const anchors = Array.isArray(step.anchors) ? step.anchors : [];
      const anchorsHtml = anchors.length
        ? `<details class="v6c-schema-details" ${st === 'failed' || idx === 0 ? 'open' : ''}>
            <summary>查看真实逐字锚点（${anchors.length} 条）</summary>
            <ul class="v6c-anchors">${anchors.slice(0, 6).map(a => {
              const loc = [a.finding_id, a.paragraph_id || a.ref, a.source_path, a.source_lines ? `L${a.source_lines}` : ''].filter(Boolean).join(' · ');
              const canLocate = Boolean(a.paragraph_id && typeof window.navigateEvidenceSource === 'function');
              return `<li class="v6c-anchor">
                <div class="v6c-anchor-top">
                  <code>${esc(loc || a.kind || 'anchor')}</code>
                  ${canLocate ? `<button type="button" class="v6c-btn is-mini" data-v6-locate-pid="${esc(a.paragraph_id)}" data-v6-locate-quote="${esc(a.quote || '')}">定位原文 ↗</button>` : ''}
                </div>
                ${a.label ? `<div>${esc(a.label)}</div>` : ''}
                ${a.quote ? `<div>“${esc(a.quote)}”</div>` : ''}
              </li>`;
            }).join('')}</ul>
          </details>`
        : '';

      return `<li class="v6c-step-card is-${esc(st)}">
        <div class="v6c-step-top">
          <div class="v6c-step-left">
            <span class="v6c-step-idx">${idx + 1}</span>
            <strong>${esc(step.title || step.step_id)}</strong>
            <code class="v6c-tool-name">${esc(step.tool_name || '')}</code>
            ${step.dynamically_added ? chipHtml('动态增补', 'agent') : ''}
          </div>
          <div class="v6c-pill-row">
            ${trackChipHtml(step.track)}
            ${chipHtml(`${step.elapsed_ms ?? 0} ms`, 'neutral')}
            ${statusChipHtml(st)}
          </div>
        </div>
        <div class="v6c-step-meta">
          <span>节点：<code>${esc(step.step_id)}</code></span>
          <span>前置依赖：${deps.length ? deps.map(d => `<code>${esc(d)}</code>`).join(' ') : '无（根节点）'}</span>
          <span>执行次数：${esc(step.execution_count ?? 0)}（尝试 ${esc(step.attempts ?? 0)}）</span>
        </div>
        ${step.summary ? `<p class="v6c-step-summary">${esc(step.summary)}</p>` : `<p class="v6c-step-summary">${esc(step.reason || '')}</p>`}
        ${step.error ? `<p class="v6c-status-line is-error">错误：${esc(step.error)}</p>` : ''}
        ${anchorsHtml}
      </li>`;
    }).join('');

    host.innerHTML = `
      ${metersHtml}
      ${hitlHtml}
      ${replanSectionHtml}
      <section class="v6c-section-box" aria-label="能力执行 DAG">
        <div class="v6c-section-head">
          <h3>能力驱动执行 DAG（${esc(steps.length)} 步 · Kahn 拓扑验证${run.dag_validation?.valid ? '通过' : '异常'}）</h3>
          ${chipHtml(run.allow_model ? '已授权模型调用' : '0 LLM 本地离线', run.allow_model ? 'agent' : 'accent')}
        </div>
        <ol class="v6c-step-list">${stepsHtml}</ol>
      </section>
    `;
  }

  function renderRunList() {
    const filterHost = byId('v6-filter-tabs');
    const listHost = byId('v6-runs-list');
    const runs = Array.isArray(ctrlState.runs) ? ctrlState.runs : [];

    if (filterHost) {
      filterHost.innerHTML = FILTER_TABS.map(tab => {
        const count = tab.key === 'all'
          ? runs.length
          : runs.filter(r => r.status === tab.key).length;
        const active = ctrlState.filterStatus === tab.key;
        return `<button type="button" class="v6c-filter-tab ${active ? 'is-active' : ''}" data-v6-filter="${esc(tab.key)}" aria-pressed="${String(active)}">${esc(tab.label)} <span>${esc(count)}</span></button>`;
      }).join('');
    }

    if (!listHost) return;
    if (ctrlState.loadingRuns && !runs.length) {
      listHost.innerHTML = '<div class="v6c-empty">正在读取本机 V6 Agent 运行记录…</div>';
      return;
    }

    const filtered = ctrlState.filterStatus === 'all'
      ? runs
      : runs.filter(r => r.status === ctrlState.filterStatus);

    if (!filtered.length) {
      listHost.innerHTML = '<div class="v6c-empty">当前筛选条件下暂无 V6 智能体运行记录。</div>';
      return;
    }

    const activeId = ctrlState.activeRun?.run_id;
    listHost.innerHTML = filtered.slice(0, 12).map(r => {
      const u = r.usage || {};
      const replanN = Array.isArray(r.replan_history) ? r.replan_history.length : 0;
      const canResume = ['paused', 'failed'].includes(r.status);
      const canApprove = r.status === 'awaiting_human';
      const canCancel = ['planned', 'running', 'paused', 'failed', 'awaiting_human'].includes(r.status);
      return `<div class="v6c-run-row ${r.run_id === activeId ? 'is-selected' : ''}">
        <div class="v6c-run-copy">
          <strong>${esc(r.goal)}</strong>
          <small>${esc(r.manuscript_title)} · ${esc(u.steps_completed ?? 0)}/${esc(u.steps_total ?? 0)} 步 · 工具调用 ${esc(u.tool_calls ?? 0)} 次 · 重规划 ${esc(replanN)} 次 · ${esc(u.elapsed_ms ?? 0)} ms · ${esc(formatTime(r.updated_at))}</small>
        </div>
        <div class="v6c-run-actions">
          ${statusChipHtml(r.status)}
          <button type="button" class="v6c-btn is-mini" data-v6-inspect-run="${esc(r.run_id)}">${canApprove ? '去审批' : '查看'}</button>
          ${canResume ? `<button type="button" class="v6c-btn is-mini is-agent" data-v6-resume-run="${esc(r.run_id)}">恢复</button>` : ''}
          ${canCancel ? `<button type="button" class="v6c-btn is-mini is-danger" data-v6-cancel-run="${esc(r.run_id)}">取消</button>` : ''}
        </div>
      </div>`;
    }).join('');
  }

  function syncLaunchControls() {
    const runBtn = byId('v6-agent-start');
    const budgetDemoBtn = byId('v6-agent-budget-demo');
    if (runBtn) runBtn.disabled = ctrlState.busy;
    if (budgetDemoBtn) budgetDemoBtn.disabled = ctrlState.busy;
  }

  /* =========================================================================
   * API Actions
   * ========================================================================= */
  async function loadToolManifest() {
    ctrlState.loadingTools = true;
    renderToolsDrawer();
    try {
      const data = await requestJson(API_TOOLS);
      const manifest = unwrapManifest(data);
      if (manifest) {
        ctrlState.manifest = manifest;
      }
    } catch (_) {
      // Keep graceful state if API is not yet mounted
    } finally {
      ctrlState.loadingTools = false;
      renderToolsDrawer();
    }
    return ctrlState.manifest;
  }

  async function refresh() {
    ctrlState.loadingRuns = true;
    renderRunList();
    try {
      const params = new URLSearchParams();
      if (ctrlState.scopeByProject) {
        const pid = getActiveProjectId();
        if (pid) params.set('project_id', pid);
      }
      const query = params.toString();
      const url = query ? `${API_RUNS}?${query}` : API_RUNS;
      const data = await requestJson(url);
      ctrlState.runs = unwrapRunList(data);
      if (ctrlState.activeRun) {
        const fresh = ctrlState.runs.find(r => r.run_id === ctrlState.activeRun.run_id);
        if (fresh) {
          ctrlState.activeRun = fresh;
          renderActiveRun();
        }
      } else if (ctrlState.runs.length) {
        ctrlState.activeRun = ctrlState.runs[0];
        renderActiveRun();
      }
    } catch (_) {
      // Graceful when route not yet mounted
    } finally {
      ctrlState.loadingRuns = false;
      renderRunList();
    }
    if (!ctrlState.manifest) {
      void loadToolManifest();
    }
    return ctrlState.runs;
  }

  function readBudgetInputs(override = {}) {
    const toolCap = Number(override.max_tool_calls ?? byId('v6-budget-tools')?.value ?? 12);
    const wallCap = Number(override.max_wall_s ?? byId('v6-budget-wall')?.value ?? 30);
    const retryCap = Number(override.max_retries ?? byId('v6-budget-retries')?.value ?? 2);
    return {
      max_tool_calls: Number.isFinite(toolCap) && toolCap >= 1 ? Math.round(toolCap) : 12,
      max_wall_s: Number.isFinite(wallCap) && wallCap >= 1 ? wallCap : 30,
      max_retries: Number.isFinite(retryCap) && retryCap >= 0 ? Math.round(retryCap) : 2,
    };
  }

  async function startGoal(goalOverride = null, options = {}) {
    const ws = getWorkspaceState();
    if (!ws.input) {
      setStatus('当前工作区尚未载入稿件，请先在「证据预审」载入稿件或一键加载实稿夹具。', true);
      notify('请先载入稿件再启动 V6 自主规划执行。');
      return null;
    }
    const goalInput = byId('v6-agent-goal');
    const goalText = String(goalOverride ?? goalInput?.value ?? '').trim() || GOAL_PRESETS[0].goal;
    if (goalInput && goalOverride) {
      goalInput.value = goalText;
    }
    const allowModel = typeof options.allow_model === 'boolean'
      ? options.allow_model
      : Boolean(byId('v6-agent-allow-model')?.checked);
    const budget = readBudgetInputs(options.budget || {});
    const projectId = String(options.project_id ?? getActiveProjectId() ?? '');

    ctrlState.busy = true;
    syncLaunchControls();
    setStatus('正在基于 12 项注册能力动态编排执行 DAG 并检查预算与前置条件…');

    try {
      const payload = {
        document: ws.input,
        goal: goalText,
        project_id: projectId,
        budget,
        allow_model: allowModel,
      };
      if (options.pause_after_step != null) {
        payload.pause_after_step = options.pause_after_step;
      }
      if (options.idempotency_key) {
        payload.idempotency_key = options.idempotency_key;
      }
      if (options.force_new) {
        payload.force_new = true;
      }
      const res = await requestJson(API_RUNS, payload, 'POST');
      const run = unwrapRun(res);
      ctrlState.activeRun = run;
      renderActiveRun();

      if (run?.status === 'awaiting_human') {
        const rpCount = Array.isArray(run.replan_history) ? run.replan_history.length : 0;
        setStatus(`执行已触发 ${rpCount} 次动态重规划并安全暂停于作者人工确认关口（awaiting_human），请核对证据后选择批准或退回。`);
        notify('任务已暂停于作者人工确认关口');
      } else if (run?.status === 'paused' && run?.pause_reason === 'budget_limit_reached') {
        setStatus(`已触发预算硬上限（${run.usage?.tool_calls ?? 0}/${run.budget?.max_tool_calls ?? 0} 次调用），任务已安全暂停。`);
        notify('已达预算上限，任务安全暂停');
      } else if (run?.status === 'completed') {
        setStatus(`任务已完成：实测工具调用 ${run.usage?.tool_calls ?? 0} 次 · 耗时 ${run.usage?.elapsed_ms ?? 0} ms（${run.allow_model ? '已授权模型' : '0 LLM 本地确定性'}）。`);
        notify('V6 智能体任务执行完成');
      } else {
        setStatus(`任务已更新，状态：${STATUS_META[run?.status]?.label || run?.status}${run?.error ? `（${run.error}）` : ''}。`, run?.status === 'failed');
      }
      await refresh();
      return run;
    } catch (err) {
      setStatus(`启动 V6 任务失败：${err.message}`, true);
      notify(`启动失败：${err.message}`);
      return null;
    } finally {
      ctrlState.busy = false;
      syncLaunchControls();
      renderActiveRun();
    }
  }

  async function resumeRun(runId, options = {}) {
    const ws = getWorkspaceState();
    const targetId = runId || ctrlState.activeRun?.run_id;
    if (!targetId) return null;
    if (!ws.input) {
      setStatus('当前工作区尚未载入稿件，无法恢复执行。', true);
      return null;
    }

    ctrlState.busy = true;
    syncLaunchControls();
    setStatus(`正在恢复任务 ${targetId}（已完成幂等步骤零重算）…`);
    try {
      const payload = {
        run_id: targetId,
        document: ws.input,
      };
      if (options.decision) payload.decision = options.decision;
      if (options.checkpoint_id) payload.checkpoint_id = options.checkpoint_id;
      if (options.author_note) payload.author_note = options.author_note;
      if (options.budget) payload.budget = options.budget;

      const res = await requestJson(API_RESUME, payload, 'POST');
      const run = unwrapRun(res);
      ctrlState.activeRun = run;
      renderActiveRun();

      if (options.decision === 'approve') {
        setStatus(`作者已批准关口并完成恢复：跳过已完成步骤 ${run?.usage?.skipped_already_completed_count ?? 0} 步，当前状态「${STATUS_META[run?.status]?.label || run?.status}」。`);
        notify('已批准关口并完成零重算恢复');
      } else if (options.decision === 'reject') {
        setStatus('作者已退回关口并记录至审计轨迹，可在下方发起手动重规划或取消任务。');
        notify('已退回关口，等待重规划');
      } else if (options.decision === 'request_revision') {
        setStatus('已记录修订要求并增补证据失效依赖追踪步骤，任务暂停待作者修订后复核。');
        notify('已记录修订要求');
      } else {
        setStatus(`恢复完成：跳过已完成步骤 ${run?.usage?.skipped_already_completed_count ?? 0} 步，当前状态「${STATUS_META[run?.status]?.label || run?.status}」。`);
        notify('任务已零重算恢复');
      }
      await refresh();
      return run;
    } catch (err) {
      setStatus(`恢复或审批失败：${err.message}`, true);
      notify(`操作失败：${err.message}`);
      return null;
    } finally {
      ctrlState.busy = false;
      syncLaunchControls();
      renderActiveRun();
    }
  }

  async function replanActiveRun() {
    const ws = getWorkspaceState();
    const run = ctrlState.activeRun;
    if (!run?.run_id) return null;
    if (!ws.input) {
      setStatus('当前工作区尚未载入稿件，无法执行重规划。', true);
      return null;
    }
    const newGoal = String(byId('v6-replan-goal')?.value || '').trim();
    const extraTools = Array.from(
      document.querySelectorAll(`#${PANEL_ID} input[name="v6-replan-extra"]:checked`)
    ).map(el => el.value);

    ctrlState.busy = true;
    syncLaunchControls();
    setStatus('正在执行动态重规划并校验 DAG 无环性（保留已完成步骤零重算）…');
    try {
      const res = await requestJson(API_REPLAN, {
        run_id: run.run_id,
        document: ws.input,
        new_goal: newGoal,
        extra_tools: extraTools,
      }, 'POST');
      const updated = unwrapRun(res);
      ctrlState.activeRun = updated;
      renderActiveRun();
      setStatus(`手动重规划已完成：累计跳过已算步骤 ${updated?.usage?.skipped_already_completed_count ?? 0} 步，当前状态「${STATUS_META[updated?.status]?.label || updated?.status}」。`);
      notify('动态重规划已完成');
      await refresh();
      return updated;
    } catch (err) {
      setStatus(`重规划失败：${err.message}`, true);
      notify(`重规划失败：${err.message}`);
      return null;
    } finally {
      ctrlState.busy = false;
      syncLaunchControls();
      renderActiveRun();
    }
  }

  async function cancelRun(runId, reason = '作者在 V6 控制台取消任务') {
    const targetId = runId || ctrlState.activeRun?.run_id;
    if (!targetId) return null;
    ctrlState.busy = true;
    syncLaunchControls();
    try {
      const res = await requestJson(API_CANCEL, {run_id: targetId, reason}, 'POST');
      const updated = unwrapRun(res);
      if (ctrlState.activeRun?.run_id === targetId) {
        ctrlState.activeRun = updated;
        renderActiveRun();
      }
      setStatus(`已取消任务 ${targetId}（已完成的只读证据快照已保留）。`);
      notify('任务已取消');
      await refresh();
      return updated;
    } catch (err) {
      setStatus(`取消任务失败：${err.message}`, true);
      return null;
    } finally {
      ctrlState.busy = false;
      syncLaunchControls();
      renderActiveRun();
    }
  }

  function selectPreset(presetId) {
    const preset = GOAL_PRESETS.find(p => p.id === presetId);
    if (!preset) return;
    ctrlState.activePresetId = preset.id;
    const goalEl = byId('v6-agent-goal');
    if (goalEl) goalEl.value = preset.goal;
    document.querySelectorAll(`#${PANEL_ID} [data-v6-preset]`).forEach(btn => {
      const active = btn.dataset.v6Preset === preset.id;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  /* =========================================================================
   * Panel Mount & Event Binding
   * ========================================================================= */
  function mountPanel() {
    if (byId(PANEL_ID)) return byId(PANEL_ID);
    const workflowTab = byId('workflow-tab');
    if (!workflowTab) return null;

    injectScopedStyles();

    const panel = document.createElement('section');
    panel.id = PANEL_ID;
    panel.setAttribute('aria-labelledby', 'v6-agent-title');
    panel.innerHTML = `
      <div class="v6c-head">
        <div class="v6c-head-copy">
          <span class="v6c-eyebrow">V6 Agent Orchestrator · Tool Registry &amp; Dynamic Replanner</span>
          <h2 id="v6-agent-title">自主智能体控制台与动态重规划中心</h2>
          <p>基于 12 项声明式工具能力与 Kahn 无环 DAG 校验，在运行中根据真实审查发现自动重规划、执行预算硬上限并在敏感动作前强制暂停等待作者人工确认。</p>
        </div>
        <div class="v6c-head-tools">
          <button type="button" class="v6c-btn is-mini" id="v6-toggle-tools" aria-expanded="false">工具能力注册表 (12)</button>
          <span class="v6c-chip tone-neutral" id="v6-agent-badge">V6 就绪 · SQLite WAL</span>
        </div>
      </div>

      <div class="v6c-body">
        <section id="v6-tools-drawer" class="v6c-tools-drawer" hidden aria-label="工具能力注册表"></section>

        <div class="v6c-presets" role="group" aria-label="V6 智能体核查预设">
          ${GOAL_PRESETS.map(p => `
            <button type="button" class="v6c-preset-btn ${p.id === ctrlState.activePresetId ? 'is-active' : ''}" data-v6-preset="${esc(p.id)}" aria-pressed="${String(p.id === ctrlState.activePresetId)}">
              <strong>${esc(p.label)}</strong>
              <small>${esc(p.hint)}</small>
            </button>`).join('')}
        </div>

        <div class="v6c-composer">
          <label class="v6c-label" for="v6-agent-goal">
            <span>智能体研究与核查目标（能力驱动选型 · 支持中英文）</span>
            <span class="muted">Ctrl + Enter 快速启动</span>
          </label>
          <textarea id="v6-agent-goal" class="v6c-textarea" rows="2" maxlength="1000" placeholder="输入核查目标，例如：全面检查论文结果、方法、图表和结论一致性并触发动态重规划与人工确认">${esc(GOAL_PRESETS[0].goal)}</textarea>

          <div class="v6c-budget-grid" aria-label="预算上限配置">
            <label class="v6c-budget-field" for="v6-budget-tools">
              <span>最大工具调用次数（max_tool_calls）</span>
              <input id="v6-budget-tools" type="number" min="1" max="50" step="1" value="12">
            </label>
            <label class="v6c-budget-field" for="v6-budget-wall">
              <span>最长执行时长秒数（max_wall_s）</span>
              <input id="v6-budget-wall" type="number" min="1" max="300" step="1" value="30">
            </label>
            <label class="v6c-budget-field" for="v6-budget-retries">
              <span>最大重试次数（max_retries）</span>
              <input id="v6-budget-retries" type="number" min="0" max="5" step="1" value="2">
            </label>
          </div>

          <label class="v6c-consent" for="v6-agent-allow-model">
            <input type="checkbox" id="v6-agent-allow-model">
            <span>允许轨道 B（ReAct 深度调查）在需要时调用已配置模型（默认关闭：全程 0 LLM 离线确定性执行，绝不伪造 Token、绝不自动关闭规则工单）。</span>
          </label>

          <div class="v6c-action-row">
            <button type="button" class="v6c-btn is-primary" id="v6-agent-start">启动自主规划执行 ↗</button>
            <button type="button" class="v6c-btn is-agent" id="v6-agent-budget-demo">预算限额演示（1 次调用即停）</button>
            <button type="button" class="v6c-btn" id="v6-agent-refresh">刷新运行列表</button>
          </div>
          <p id="v6-agent-status" class="v6c-status-line" role="status" aria-live="polite">${esc(ctrlState.statusMessage)}</p>
        </div>

        <div id="v6-agent-active" aria-live="polite"></div>

        <section class="v6c-section-box" aria-label="统一智能体任务控制列表">
          <div class="v6c-section-head">
            <h3>统一智能体任务控制列表（SQLite WAL）</h3>
            <label class="v6c-consent" for="v6-scope-project">
              <input type="checkbox" id="v6-scope-project">
              <span>仅看当前项目</span>
            </label>
          </div>
          <div id="v6-filter-tabs" class="v6c-filter-bar" role="tablist" aria-label="按状态筛选运行记录"></div>
          <div id="v6-runs-list" class="v6c-runs-list"></div>
        </section>
      </div>
    `;

    // Mount cleanly ABOVE #v5-planner-panel (or #swarm-arena-panel) without disturbing sibling DOM.
    const v5Panel = byId('v5-planner-panel');
    const swarmPanel = byId('swarm-arena-panel');
    if (v5Panel && v5Panel.parentNode === workflowTab) {
      workflowTab.insertBefore(panel, v5Panel);
    } else if (swarmPanel && swarmPanel.parentNode === workflowTab) {
      workflowTab.insertBefore(panel, swarmPanel);
    } else {
      const heading = workflowTab.querySelector('.heading');
      if (heading && heading.nextSibling) {
        workflowTab.insertBefore(panel, heading.nextSibling);
      } else {
        workflowTab.appendChild(panel);
      }
    }

    // Delegated click handlers
    panel.addEventListener('click', event => {
      const presetBtn = event.target.closest('[data-v6-preset]');
      if (presetBtn) {
        selectPreset(presetBtn.dataset.v6Preset);
        return;
      }
      const filterBtn = event.target.closest('[data-v6-filter]');
      if (filterBtn) {
        ctrlState.filterStatus = filterBtn.dataset.v6Filter || 'all';
        renderRunList();
        return;
      }
      const inspectBtn = event.target.closest('[data-v6-inspect-run]');
      if (inspectBtn) {
        const rid = inspectBtn.dataset.v6InspectRun;
        const found = ctrlState.runs.find(r => r.run_id === rid);
        if (found) {
          ctrlState.activeRun = found;
          renderActiveRun();
          renderRunList();
          setStatus(`已载入运行记录 ${rid}（状态：${STATUS_META[found.status]?.label || found.status}）。`);
        }
        return;
      }
      const hitlBtn = event.target.closest('[data-v6-hitl-decision]');
      if (hitlBtn) {
        const decision = hitlBtn.dataset.v6HitlDecision;
        const cpId = hitlBtn.dataset.v6CpId;
        const note = String(byId('v6-hitl-note')?.value || '').trim();
        if (ctrlState.activeRun?.run_id) {
          void resumeRun(ctrlState.activeRun.run_id, {
            decision,
            checkpoint_id: cpId,
            author_note: note,
          });
        }
        return;
      }
      const resumeBtn = event.target.closest('[data-v6-resume-run]');
      if (resumeBtn) {
        const rid = resumeBtn.dataset.v6ResumeRun;
        const target = ctrlState.runs.find(r => r.run_id === rid) || ctrlState.activeRun;
        const opts = {};
        if (target?.pause_reason === 'budget_limit_reached') {
          opts.budget = {
            max_tool_calls: Math.max(12, Number(target.budget?.max_tool_calls || 1) + 10),
          };
        }
        void resumeRun(rid, opts);
        return;
      }
      const cancelBtn = event.target.closest('[data-v6-cancel-run]');
      if (cancelBtn) {
        void cancelRun(cancelBtn.dataset.v6CancelRun);
        return;
      }
      if (event.target.closest('#v6-replan-submit')) {
        void replanActiveRun();
        return;
      }
      const locBtn = event.target.closest('[data-v6-locate-pid]');
      if (locBtn && typeof window.navigateEvidenceSource === 'function') {
        window.navigateEvidenceSource({
          paragraphId: locBtn.dataset.v6LocatePid,
          quote: (locBtn.dataset.v6LocateQuote || '').slice(0, 80),
          originTab: 'workflow',
          title: 'V6 智能体证据锚点定位',
          returnLabel: '返回 V6 控制台',
        });
      }
    });

    byId('v6-toggle-tools')?.addEventListener('click', () => {
      ctrlState.toolsOpen = !ctrlState.toolsOpen;
      if (ctrlState.toolsOpen && !ctrlState.manifest) {
        void loadToolManifest();
      } else {
        renderToolsDrawer();
      }
    });

    byId('v6-agent-start')?.addEventListener('click', () => {
      void startGoal();
    });

    byId('v6-agent-budget-demo')?.addEventListener('click', () => {
      void startGoal(null, {budget: {max_tool_calls: 1}});
    });

    byId('v6-agent-refresh')?.addEventListener('click', () => {
      void refresh();
    });

    byId('v6-scope-project')?.addEventListener('change', ev => {
      ctrlState.scopeByProject = Boolean(ev.target.checked);
      void refresh();
    });

    byId('v6-agent-goal')?.addEventListener('keydown', ev => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
        ev.preventDefault();
        void startGoal();
      }
    });

    renderToolsDrawer();
    renderActiveRun();
    renderRunList();
    return panel;
  }

  function observeWorkflowTab() {
    const workflowTab = byId('workflow-tab');
    if (!workflowTab) return;
    if (!workflowTab.hidden) {
      void refresh();
      void loadToolManifest();
    }
    if (typeof MutationObserver === 'function') {
      const observer = new MutationObserver(() => {
        if (!workflowTab.hidden) {
          mountPanel();
          void refresh();
        }
      });
      observer.observe(workflowTab, {attributes: true, attributeFilter: ['hidden']});
    }
  }

  function boot() {
    injectScopedStyles();
    mountPanel();
    observeWorkflowTab();
  }

  window.lunhengV6AgentControl = {
    refresh,
    startGoal,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, {once: true});
  } else {
    boot();
  }
})();
