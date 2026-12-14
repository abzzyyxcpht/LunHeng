'use strict';
(() => {
  const STYLE_ID = 'lh-v6-workspace-styles';
  const CONTEXT_STRIP_ID = 'v6-project-context-strip';
  const VENUE_PANEL_ID = 'v6-venue-plan-panel';
  const ACTIVE_PROJECT_KEY = 'lunheng.v5.active_project_id';
  const ACTIVE_TEMPLATE_PREFIX = 'lunheng.v6.project_template.';

  const API_PROJECTS = '/api/projects';
  const API_PROJECT_CHECKLIST = '/api/projects/checklist';
  const API_V6_CONTEXT = '/api/v6/project-context';
  const API_V6_TIMELINE = '/api/v6/project-timeline';
  const API_V6_TEMPLATES = '/api/v6/venue-templates';
  const API_V6_GAP = '/api/v6/venue-gap-analysis';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const GAP_STATUS_META = Object.freeze({
    unsatisfied: {label: '未满足', tone: 'danger'},
    partially_satisfied: {label: '部分满足', tone: 'warning'},
    needs_verification: {label: '待核实', tone: 'info'},
    satisfied: {label: '已满足', tone: 'success'},
    not_applicable: {label: '不适用', tone: 'neutral'},
  });

  const SEVERITY_META = Object.freeze({
    blocking: {label: '阻断', tone: 'danger'},
    major: {label: '重要', tone: 'warning'},
    minor: {label: '次要', tone: 'info'},
    info: {label: '提示', tone: 'neutral'},
  });

  const MODULE_LABELS = Object.freeze({
    all: '全部模块',
    review: '证据预审',
    venue_templates: '投稿模板',
    agent: 'V6 智能体',
    reader: '原稿批注',
    checklist: '项目工单',
    author_note: '作者里程碑',
  });

  const ACTOR_LABELS = Object.freeze({
    all: '全部角色',
    author: '作者',
    track_a: '轨道 A 规则',
    v6_agent: 'V6 智能体',
  });

  const FALLBACK_TEMPLATES = Object.freeze([
    {
      id: 'generic_preprint_v1',
      name: '通用学术预印本投稿基线',
      venue_family: 'Preprint / General',
      template_authority: 'reference_guide',
      version: '1.0',
      updated_at: '2026-12-01',
      source: 'LunHeng 公开学术预印本投稿规范整理（仅供参考）',
    },
    {
      id: 'nature_portfolio_ref_v1',
      name: 'Nature 系列投稿前核查参考模板',
      venue_family: 'Nature Portfolio (Reference)',
      template_authority: 'reference_guide',
      version: '1.0',
      updated_at: '2026-12-01',
      source: 'Nature Portfolio 公开 Reporting Summary 常见要素整理（仅供参考）',
    },
    {
      id: 'acl_arr_nlp_ref_v1',
      name: 'ACL / ARR 负责任 NLP 投稿参考模板',
      venue_family: 'ACL / ARR (Reference)',
      template_authority: 'reference_guide',
      version: '1.0',
      updated_at: '2026-12-01',
      source: 'ACL / ARR 公开 Responsible NLP Checklist 常见要素整理（仅供参考）',
    },
  ]);

  const wsState = {
    projects: [],
    activeProjectId: '',
    pendingSwitchProjectId: '',
    contextData: null,
    contextLoading: false,
    contextError: '',

    timelineOpen: false,
    timelineEvents: [],
    timelineLoading: false,
    timelineModule: 'all',
    timelineActor: 'all',
    timelineNoteBusy: false,

    templates: [...FALLBACK_TEMPLATES],
    activeTemplateId: 'generic_preprint_v1',
    showCustomForm: false,
    customFormBusy: false,

    gapData: null,
    gapLoading: false,
    gapError: '',
    gapFilter: 'all',
    gapSig: '',
    gapSeq: 0,
    ticketedReqIds: new Set(),
    stateTimer: 0,
  };

  try {
    wsState.activeProjectId = localStorage.getItem(ACTIVE_PROJECT_KEY) || '';
  } catch (_) {
    wsState.activeProjectId = '';
  }

  function getAppState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function jsonStringify(value) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(value);
    }
    return JSON.stringify(value);
  }

  function notify(msg) {
    if (typeof toast === 'function') {
      toast(msg);
      return;
    }
    const el = byId('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(notify._t);
    notify._t = setTimeout(() => { el.hidden = true; }, 3400);
  }

  function formatTime(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (!Number.isFinite(d.getTime())) return String(iso).slice(0, 16);
    return d.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  async function requestJson(url, options = {}) {
    const resp = await fetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = typeof data?.error === 'string'
        ? data.error
        : `请求失败（HTTP ${resp.status}）`;
      const err = new Error(msg);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function persistActiveProjectId(pid) {
    wsState.activeProjectId = String(pid || '').trim();
    try {
      if (wsState.activeProjectId) {
        localStorage.setItem(ACTIVE_PROJECT_KEY, wsState.activeProjectId);
      }
    } catch (_) {
      // Ignore storage restriction
    }
  }

  function readStoredTemplateForProject(pid) {
    if (!pid) return '';
    try {
      return localStorage.getItem(ACTIVE_TEMPLATE_PREFIX + pid) || '';
    } catch (_) {
      return '';
    }
  }

  function persistTemplateForProject(pid, templateId) {
    if (!pid || !templateId) return;
    try {
      localStorage.setItem(ACTIVE_TEMPLATE_PREFIX + pid, templateId);
    } catch (_) {
      // Ignore storage restriction
    }
  }

  function hasUnsavedDraft() {
    const st = getAppState();
    if (st.dirty) return true;
    const respText = String(byId('response')?.value || '').trim();
    if (respText && st.review) return true;
    const openComposer = document.querySelector('#source-content .v6-note-composer textarea');
    if (openComposer && String(openComposer.value || '').trim()) return true;
    return false;
  }

  function getActiveProject() {
    if (!wsState.projects.length) return null;
    const found = wsState.projects.find(p => p.id === wsState.activeProjectId);
    if (found) return found;
    return wsState.projects.find(p => p.status === 'active') || wsState.projects[0];
  }

  function currentDocumentPayload() {
    const st = getAppState();
    const reviewObj = (!st.dirty && st.review) ? st.review : null;
    const doc = (reviewObj && reviewObj.input_snapshot) || st.input;
    if (!doc || typeof doc !== 'object' || !doc.manuscript) return null;
    return {document: doc, review: reviewObj};
  }

  function computeGapSignature(payload, templateId, projectId) {
    if (!payload) return '';
    const paras = Array.isArray(payload.document?.manuscript?.paragraphs)
      ? payload.document.manuscript.paragraphs
      : [];
    const revHash = payload.review?.integrity?.chain_head || payload.review?.input_hash || 'norev';
    const revVer = payload.review?.version ?? 0;
    return [
      projectId || '',
      templateId || '',
      payload.document?.manuscript?.title || '',
      paras.length,
      paras[0]?.id || '',
      revHash,
      revVer,
    ].join('|');
  }

  /* =========================================================================
   * Token-Only Scoped Styles
   * Invariants: ONLY tokens.css / v5_modern.css vars, zero border-left,
   * zero font-weight > 600, zero negative letter-spacing, zero overflow >= 390px.
   * ========================================================================= */
  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${CONTEXT_STRIP_ID}, #${CONTEXT_STRIP_ID} *,
      #${VENUE_PANEL_ID}, #${VENUE_PANEL_ID} * {
        box-sizing: border-box;
      }

      #${CONTEXT_STRIP_ID},
      #${VENUE_PANEL_ID} {
        margin: var(--space-4) 0;
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        box-shadow: var(--shadow-xs);
        color: var(--text);
        font-family: var(--font-body);
        font-weight: 400;
        letter-spacing: 0;
        min-width: 0;
        max-width: 100%;
        overflow: hidden;
      }

      #${CONTEXT_STRIP_ID} strong,
      #${CONTEXT_STRIP_ID} b,
      #${VENUE_PANEL_ID} strong,
      #${VENUE_PANEL_ID} b,
      #${CONTEXT_STRIP_ID} h2,
      #${CONTEXT_STRIP_ID} h3,
      #${VENUE_PANEL_ID} h2,
      #${VENUE_PANEL_ID} h3,
      #${VENUE_PANEL_ID} h4 {
        font-weight: 600;
        letter-spacing: 0;
      }

      .v6-ctx-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-3) var(--space-4);
        background: var(--surface-subtle);
        border-bottom: 1px solid var(--border);
        min-width: 0;
      }

      .v6-ctx-id {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
        flex: 1 1 240px;
      }

      .v6-ctx-eyebrow {
        font-size: 11.5px;
        font-weight: 600;
        color: var(--accent);
        background: var(--accent-soft);
        border: 1px solid rgba(var(--purple-rgb), 0.28);
        border-radius: var(--radius-s);
        padding: 2px 8px;
        white-space: nowrap;
      }

      .v6-ctx-select {
        min-height: 32px;
        max-width: 100%;
        padding: 4px 10px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 500 13px/1.3 var(--font-body);
      }

      .v6-ctx-metrics {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      .v6-pill {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 8px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        color: var(--text-secondary);
        font-size: 11.5px;
        line-height: 1.4;
        font-weight: 500;
        max-width: 100%;
        overflow-wrap: anywhere;
      }

      .v6-pill.tone-accent {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.32);
        color: var(--accent);
      }
      .v6-pill.tone-agent {
        background: var(--agent-soft);
        border-color: rgba(var(--agent-rgb), 0.32);
        color: var(--agent);
      }
      .v6-pill.tone-danger {
        background: var(--danger-soft);
        border-color: rgba(var(--mark-rgb), 0.32);
        color: var(--danger);
      }
      .v6-pill.tone-warning {
        background: var(--warning-soft);
        border-color: rgba(var(--warning-rgb), 0.34);
        color: var(--warning);
      }
      .v6-pill.tone-success {
        background: var(--success-soft);
        border-color: rgba(var(--green-rgb), 0.32);
        color: var(--success);
      }
      .v6-pill.tone-info {
        background: var(--info-soft);
        border-color: rgba(var(--agent-rgb), 0.32);
        color: var(--info);
      }
      .v6-pill.tone-neutral {
        background: var(--surface-subtle);
        border-color: var(--border);
        color: var(--text-secondary);
      }

      .v6-guard-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-3) var(--space-4);
        background: var(--warning-soft);
        border-bottom: 1px solid var(--border);
        color: var(--warning);
        font-size: 12.5px;
        line-height: 1.5;
      }

      .v6-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 30px;
        padding: 4px 11px;
        border-radius: var(--radius-s);
        border: 1px solid var(--control-border);
        background: var(--surface);
        color: var(--text);
        font: 500 12.5px/1.3 var(--font-body);
        cursor: pointer;
        max-width: 100%;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
      }

      .v6-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }

      .v6-btn:disabled {
        opacity: 0.52;
        cursor: not-allowed;
      }

      .v6-btn-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
        font-weight: 600;
      }

      .v6-btn-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
        color: var(--on-accent);
      }

      .v6-btn-agent {
        background: var(--agent);
        border-color: var(--agent);
        color: var(--on-accent);
        font-weight: 600;
      }

      .v6-btn-agent:hover:not(:disabled) {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }

      .v6-btn-subtle {
        border-color: var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 12px;
        min-height: 28px;
        padding: 3px 9px;
      }

      .v6-btn-subtle.is-active {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.36);
        color: var(--accent);
        font-weight: 600;
      }

      .v6-timeline-details {
        padding: 0;
        min-width: 0;
      }

      .v6-timeline-summary {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
        padding: var(--space-2) var(--space-4);
        cursor: pointer;
        font-size: 12.5px;
        font-weight: 500;
        color: var(--text-secondary);
        list-style: none;
      }

      .v6-timeline-summary:hover {
        background: var(--surface-hover);
        color: var(--text);
      }

      .v6-timeline-body {
        padding: var(--space-3) var(--space-4) var(--space-4);
        border-top: 1px solid var(--border);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }

      .v6-filter-row {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      .v6-filter-row select,
      .v6-filter-row input,
      .v6-custom-form input,
      .v6-custom-form select,
      .v6-custom-form textarea {
        min-height: 30px;
        padding: 4px 9px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 12.5px/1.4 var(--font-body);
        max-width: 100%;
      }

      .v6-timeline-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        max-height: 280px;
        overflow-y: auto;
      }

      .v6-timeline-item {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
        padding: var(--space-2) var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        font-size: 12.5px;
        min-width: 0;
      }

      .v6-timeline-main {
        display: flex;
        flex-direction: column;
        gap: 3px;
        flex: 1 1 220px;
        min-width: 0;
      }

      .v6-timeline-title {
        color: var(--text);
        font-weight: 500;
        overflow-wrap: anywhere;
      }

      .v6-timeline-meta {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        font-size: 11.5px;
        color: var(--text-muted);
      }

      /* Venue & Action Plan Panel */
      .v6-panel-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-4) var(--space-5) var(--space-3);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }

      .v6-panel-head h2 {
        margin: 0 0 4px;
        font-family: var(--font-display);
        font-size: 16px;
        line-height: 1.35;
        color: var(--text);
      }

      .v6-panel-head p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
      }

      .v6-panel-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }

      .v6-tpl-bar {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      .v6-authority-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
        padding: var(--space-2) var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        font-size: 12px;
        color: var(--text-secondary);
      }

      .v6-custom-form {
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
      }

      .v6-form-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
        gap: var(--space-3);
      }

      .v6-field {
        display: flex;
        flex-direction: column;
        gap: 4px;
        min-width: 0;
      }

      .v6-field label {
        font-size: 12px;
        font-weight: 500;
        color: var(--text-secondary);
      }

      .v6-check-row {
        display: flex;
        align-items: center;
        gap: var(--space-3);
        flex-wrap: wrap;
        font-size: 12px;
        color: var(--text);
      }

      .v6-check-row label {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        cursor: pointer;
      }

      .v6-kpi-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
        gap: var(--space-2);
      }

      .v6-kpi-btn {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 2px;
        padding: var(--space-2) var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text);
        cursor: pointer;
        text-align: left;
        min-width: 0;
      }

      .v6-kpi-btn:hover {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }

      .v6-kpi-btn.is-active {
        border-color: var(--accent);
        background: var(--accent-soft);
      }

      .v6-kpi-btn span {
        font-size: 11.5px;
        color: var(--text-secondary);
      }

      .v6-kpi-btn strong {
        font-size: 18px;
        line-height: 1.2;
        font-family: var(--font-mono);
        font-variant-numeric: tabular-nums;
      }

      .v6-gap-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      .v6-gap-card {
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      .v6-gap-top {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
        min-width: 0;
      }

      .v6-gap-title-row {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        min-width: 0;
        flex: 1 1 220px;
      }

      .v6-gap-title {
        font-size: 13.5px;
        font-weight: 600;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      .v6-gap-basis {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      .v6-locator-row {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }

      .v6-loc-chip {
        padding: 2px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--accent);
        font: 500 11.5px/1.3 var(--font-mono);
        cursor: pointer;
        max-width: 100%;
      }

      .v6-loc-chip:hover {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.34);
      }

      /* 4-Phase Action Plan */
      .v6-plan-box {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        padding: var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }

      .v6-plan-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
      }

      .v6-plan-head h3 {
        margin: 0 0 4px;
        font-size: 14.5px;
        color: var(--text);
      }

      .v6-plan-head p {
        margin: 0;
        font-size: 12px;
        color: var(--text-secondary);
      }

      .v6-phases-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
        gap: var(--space-3);
        min-width: 0;
      }

      .v6-phase-card {
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        padding: var(--space-3);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      .v6-phase-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
        padding-bottom: var(--space-2);
        border-bottom: 1px solid var(--border);
      }

      .v6-phase-head h4 {
        margin: 0;
        font-size: 13px;
        color: var(--text);
      }

      .v6-step-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
      }

      .v6-step-item {
        padding: var(--space-2);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 4px;
        font-size: 12px;
        min-width: 0;
      }

      .v6-step-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
      }

      .v6-step-title {
        color: var(--text);
        font-weight: 500;
        overflow-wrap: anywhere;
      }

      .v6-honesty-note {
        margin: 0;
        padding: var(--space-2) var(--space-3);
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        font-size: 12px;
        line-height: 1.5;
        color: var(--text-muted);
      }

      @media (max-width: 480px) {
        .v6-ctx-top,
        .v6-panel-head,
        .v6-panel-body,
        .v6-plan-box {
          padding-inline: var(--space-3);
        }
        .v6-phases-grid {
          grid-template-columns: minmax(0, 1fr);
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Mount Containers inside #overview-tab
   * ========================================================================= */
  function ensureContextStripMounted() {
    let strip = byId(CONTEXT_STRIP_ID);
    const overviewTab = byId('overview-tab');
    if (!overviewTab) return null;
    injectScopedStyles();
    if (!strip) {
      strip = document.createElement('section');
      strip.id = CONTEXT_STRIP_ID;
      strip.setAttribute('aria-label', '项目上下文与研究时间线');
      const overviewBody = byId('overview-body');
      if (overviewBody && overviewBody.parentNode === overviewTab) {
        overviewTab.insertBefore(strip, overviewBody);
      } else {
        overviewTab.appendChild(strip);
      }
    }
    return strip;
  }

  function ensureVenuePanelMounted() {
    const overviewTab = byId('overview-tab');
    if (!overviewTab) return null;
    injectScopedStyles();
    let panel = byId(VENUE_PANEL_ID);
    if (!panel) {
      panel = document.createElement('section');
      panel.id = VENUE_PANEL_ID;
      panel.setAttribute('aria-labelledby', 'v6-venue-plan-heading');
    }
    const readinessPanel = byId('v5-readiness-panel');
    const overviewBody = byId('overview-body');
    if (readinessPanel && readinessPanel.parentNode === overviewTab) {
      if (readinessPanel.nextElementSibling !== panel) {
        readinessPanel.insertAdjacentElement('afterend', panel);
      }
    } else if (overviewBody && overviewBody.parentNode === overviewTab) {
      if (panel.parentNode !== overviewTab) {
        overviewBody.insertAdjacentElement('afterend', panel);
      }
    } else if (panel.parentNode !== overviewTab) {
      overviewTab.appendChild(panel);
    }
    return panel;
  }

  /* =========================================================================
   * Data Loading: Projects, Context, Timeline, Templates, Gap Analysis
   * ========================================================================= */
  async function loadProjects() {
    try {
      const data = await requestJson(`${API_PROJECTS}?include_archived=0`);
      const list = Array.isArray(data?.projects) ? data.projects : [];
      wsState.projects = list;
      const validIds = new Set(list.map(p => p.id));
      if (!wsState.activeProjectId || !validIds.has(wsState.activeProjectId)) {
        const chosen = data?.active_project_id && validIds.has(data.active_project_id)
          ? data.active_project_id
          : (list[0]?.id || '');
        persistActiveProjectId(chosen);
      }
    } catch (_) {
      // Keep existing local project list if projects endpoint unavailable
    }
  }

  async function loadProjectContext() {
    const pid = wsState.activeProjectId;
    if (!pid) {
      wsState.contextData = null;
      renderContextStrip();
      return null;
    }
    wsState.contextLoading = true;
    wsState.contextError = '';
    renderContextStrip();
    try {
      const data = await requestJson(`${API_V6_CONTEXT}?project_id=${encodeURIComponent(pid)}`);
      wsState.contextData = data;
      const serverTpl = data?.settings?.active_template_id;
      const localTpl = readStoredTemplateForProject(pid);
      if (localTpl) {
        wsState.activeTemplateId = localTpl;
      } else if (serverTpl) {
        wsState.activeTemplateId = serverTpl;
      }
      if (Array.isArray(data?.timeline) && wsState.timelineModule === 'all' && wsState.timelineActor === 'all') {
        wsState.timelineEvents = data.timeline;
      }
      return data;
    } catch (err) {
      wsState.contextError = err.status === 404
        ? '项目上下文接口尚未启用（GET /api/v6/project-context）。'
        : `读取项目上下文失败：${err.message}`;
      return null;
    } finally {
      wsState.contextLoading = false;
      renderContextStrip();
    }
  }

  async function loadTimeline() {
    const pid = wsState.activeProjectId;
    if (!pid) {
      wsState.timelineEvents = [];
      renderContextStrip();
      return [];
    }
    wsState.timelineLoading = true;
    renderContextStrip();
    try {
      const qs = new URLSearchParams({project_id: pid, limit: '60'});
      if (wsState.timelineModule && wsState.timelineModule !== 'all') {
        qs.set('module', wsState.timelineModule);
      }
      if (wsState.timelineActor && wsState.timelineActor !== 'all') {
        qs.set('actor', wsState.timelineActor);
      }
      const data = await requestJson(`${API_V6_TIMELINE}?${qs.toString()}`);
      wsState.timelineEvents = Array.isArray(data?.events)
        ? data.events
        : (Array.isArray(data) ? data : []);
      return wsState.timelineEvents;
    } catch (_) {
      return wsState.timelineEvents;
    } finally {
      wsState.timelineLoading = false;
      renderContextStrip();
    }
  }

  async function recordTimelineEvent(eventType, moduleName, actor, title, detail = {}) {
    const pid = wsState.activeProjectId;
    if (!pid) return null;
    const docTitle = String(getAppState().input?.manuscript?.title || '');
    try {
      const data = await requestJson(API_V6_TIMELINE, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({
          project_id: pid,
          event_type: eventType,
          module: moduleName,
          actor,
          title,
          detail,
          manuscript_title: docTitle,
        }),
      });
      if (wsState.timelineOpen) {
        await loadTimeline();
      }
      return data;
    } catch (_) {
      return null;
    }
  }

  async function loadTemplates() {
    const pid = wsState.activeProjectId;
    try {
      const qs = pid ? `?project_id=${encodeURIComponent(pid)}` : '';
      const data = await requestJson(`${API_V6_TEMPLATES}${qs}`);
      const list = Array.isArray(data?.templates) ? data.templates : (Array.isArray(data) ? data : []);
      if (list.length) {
        wsState.templates = list;
        if (!list.some(t => t.id === wsState.activeTemplateId)) {
          wsState.activeTemplateId = list[0].id;
        }
      }
    } catch (_) {
      wsState.templates = [...FALLBACK_TEMPLATES];
    }
    renderVenuePanel();
  }

  async function loadVenueGap(templateId = null, force = false) {
    ensureVenuePanelMounted();
    if (templateId) {
      wsState.activeTemplateId = String(templateId);
      persistTemplateForProject(wsState.activeProjectId, wsState.activeTemplateId);
    }
    const payload = currentDocumentPayload();
    if (!payload) {
      wsState.gapData = null;
      wsState.gapSig = '';
      wsState.gapError = '';
      renderVenuePanel();
      return null;
    }
    const sig = computeGapSignature(payload, wsState.activeTemplateId, wsState.activeProjectId);
    if (!force && wsState.gapData && sig === wsState.gapSig) {
      renderVenuePanel();
      return wsState.gapData;
    }

    const seq = ++wsState.gapSeq;
    wsState.gapLoading = true;
    wsState.gapError = '';
    renderVenuePanel();
    try {
      const data = await requestJson(API_V6_GAP, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({
          document: payload.document,
          review: payload.review,
          template_id: wsState.activeTemplateId,
          project_id: wsState.activeProjectId || '',
        }),
      });
      if (seq !== wsState.gapSeq) return null;
      wsState.gapData = data;
      wsState.gapSig = sig;
      wsState.gapError = '';
      return data;
    } catch (err) {
      if (seq !== wsState.gapSeq) return null;
      wsState.gapError = err.status === 404
        ? '期刊模板差距分析接口尚未启用（POST /api/v6/venue-gap-analysis）。'
        : `模板差距分析失败：${err.message}`;
      return null;
    } finally {
      if (seq === wsState.gapSeq) {
        wsState.gapLoading = false;
        renderVenuePanel();
      }
    }
  }

  async function switchProject(projectId, options = {}) {
    const targetId = String(projectId || '').trim();
    if (!targetId || targetId === wsState.activeProjectId) {
      wsState.pendingSwitchProjectId = '';
      renderContextStrip();
      return {switched: false, reason: 'unchanged'};
    }
    const {force = false} = options;
    if (!force && hasUnsavedDraft()) {
      wsState.pendingSwitchProjectId = targetId;
      renderContextStrip();
      return {switched: false, reason: 'unsaved_draft'};
    }

    wsState.pendingSwitchProjectId = '';
    wsState.ticketedReqIds.clear();
    wsState.gapSig = '';
    persistActiveProjectId(targetId);

    const storedTpl = readStoredTemplateForProject(targetId);
    wsState.activeTemplateId = storedTpl || 'generic_preprint_v1';

    window.dispatchEvent(new CustomEvent('lunheng:project-changed', {
      detail: {projectId: targetId},
    }));

    await Promise.all([loadProjectContext(), loadTemplates()]);
    await loadVenueGap(wsState.activeTemplateId, true);
    if (window.lunhengV6ReaderMax && typeof window.lunhengV6ReaderMax.refreshAnnotations === 'function') {
      void window.lunhengV6ReaderMax.refreshAnnotations();
    }
    const active = getActiveProject();
    notify(`已切换至科研项目：${active?.name || targetId}（批注、模板与时间线已隔离加载）`);
    return {switched: true, projectId: targetId};
  }

  /* =========================================================================
   * Actions: Convert Gap to Ticket & Launch V6 Agent Control Center
   * ========================================================================= */
  async function convertGapToTicket(gap) {
    if (!gap) return;
    const pid = wsState.activeProjectId;
    if (!pid) {
      notify('请先选择或创建一个科研项目，再将缺口转为项目工单。');
      return;
    }
    const ticket = gap.suggested_ticket_payload || {};
    const title = String(ticket.title || gap.title || gap.requirement_id).slice(0, 220);
    const category = String(ticket.category || 'general');
    try {
      await requestJson(API_PROJECT_CHECKLIST, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({
          action: 'add',
          project_id: pid,
          title,
          category,
          due_date: wsState.contextData?.settings?.deadline_iso || '',
        }),
      });
      wsState.ticketedReqIds.add(gap.requirement_id);
      await recordTimelineEvent(
        'gap_ticket_created',
        'checklist',
        'author',
        `由缺口转为工单：${gap.title}`,
        {requirement_id: gap.requirement_id, template_id: wsState.activeTemplateId, severity: gap.severity}
      );
      await loadProjectContext();
      renderVenuePanel();
      notify(`已转为项目待办工单：${gap.title}`);
    } catch (err) {
      notify(`转为工单失败：${err.message}`);
    }
  }

  function launchGoalInV6Agent(goalText, meta = {}) {
    const goal = String(goalText || '').trim();
    if (!goal) return false;
    const detail = {
      goal,
      projectId: wsState.activeProjectId,
      templateId: wsState.activeTemplateId,
      ...meta,
    };

    void recordTimelineEvent(
      'agent_plan_dispatched',
      'agent',
      'v6_agent',
      `向 V6 智能体派发行动计划：${goal.slice(0, 120)}`,
      {template_id: wsState.activeTemplateId, step_id: meta.stepId || ''}
    );

    const ctrl = window.lunhengV6AgentControl;
    if (ctrl && typeof ctrl === 'object') {
      const fn = ctrl.startGoal || ctrl.launchGoal || ctrl.runGoal || ctrl.submitGoal || ctrl.startTask || ctrl.openWithGoal;
      if (typeof fn === 'function') {
        if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
          window.lunhengApp.showTab('workflow');
        }
        try {
          fn.call(ctrl, goal, {project_id: wsState.activeProjectId, allow_model: false, ...detail});
          notify('已切换至 V6 智能体控制中心并启动行动计划执行。');
          return true;
        } catch (_) {
          // Fall through to event & planner fallback
        }
      }
    }

    window.dispatchEvent(new CustomEvent('lunheng:v6-agent-launch', {detail}));

    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('workflow');
    }
    if (window.lunhengPlannerStudio && typeof window.lunhengPlannerStudio.planAndRun === 'function') {
      window.lunhengPlannerStudio.planAndRun(goal, {allowModel: false});
      notify('已切换至智能体任务工作流并启动行动计划执行。');
      return true;
    }
    notify('已派发行动计划至智能体工作区。');
    return true;
  }

  function jumpToLocator(loc, opener) {
    if (!loc) return;
    const pid = loc.paragraph_id || (loc.kind === 'paragraph' ? loc.ref : '');
    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('review');
    }
    if (pid && typeof window.navigateEvidenceSource === 'function') {
      window.navigateEvidenceSource({
        paragraphId: pid,
        quote: loc.quote || undefined,
        origin: opener || document.body,
        originTab: 'overview',
        title: loc.label || `§${pid}`,
        location: `期刊模板差距分析 · ${loc.label || pid}`,
        returnLabel: '返回质量总览 →',
      });
      return;
    }
    if (pid && window.lunhengReaderPro && typeof window.lunhengReaderPro.refresh === 'function') {
      const target = byId('src-' + pid) || byId('source-paragraph:' + pid);
      if (target) target.scrollIntoView({behavior: 'smooth', block: 'center'});
    }
  }

  /* =========================================================================
   * Render A: Project Context Strip & Collapsible Timeline
   * ========================================================================= */
  function renderContextStrip() {
    const strip = ensureContextStripMounted();
    if (!strip) return;

    const active = getActiveProject();
    const ctx = wsState.contextData;
    const pending = ctx?.pending_issues || {};
    const pendingTotal = pending.total_pending_count ?? (active?.checklist_summary?.pending ?? 0);
    const sessionCount = ctx?.session_count ?? (active?.session_count ?? 0);
    const annCount = ctx?.annotation_count ?? 0;
    const taskCount = ctx?.active_task_count ?? 0;
    const deadline = ctx?.settings?.deadline_iso || '';

    const pendingTarget = wsState.pendingSwitchProjectId
      ? wsState.projects.find(p => p.id === wsState.pendingSwitchProjectId)
      : null;

    const projectOptions = wsState.projects.length
      ? wsState.projects.map(p => (
        `<option value="${esc(p.id)}" ${p.id === wsState.activeProjectId ? 'selected' : ''}>` +
        `${esc(p.name)}${p.venue_target ? ' · ' + esc(p.venue_target) : ''}</option>`
      )).join('')
      : '<option value="">默认科研项目</option>';

    const guardHtml = pendingTarget ? `
      <div class="v6-guard-bar" role="alert">
        <span>检测到当前工作区存在未保存草稿或未复审编辑。切换至「<strong>${esc(pendingTarget.name)}</strong>」将切换隔离项目上下文与原稿批注视图，是否继续？</span>
        <div class="v6-filter-row">
          <button type="button" class="v6-btn v6-btn-primary" id="v6-confirm-switch-btn">确认切换项目</button>
          <button type="button" class="v6-btn" id="v6-cancel-switch-btn">取消</button>
        </div>
      </div>
    ` : '';

    const events = Array.isArray(wsState.timelineEvents) ? wsState.timelineEvents : [];
    const timelineItemsHtml = wsState.timelineLoading
      ? '<p class="v6-honesty-note">正在读取当前项目隔离时间线…</p>'
      : (events.length ? `
        <ul class="v6-timeline-list" aria-label="项目科研审计时间线">
          ${events.map(ev => `
            <li class="v6-timeline-item">
              <div class="v6-timeline-main">
                <span class="v6-timeline-title">${esc(ev.title)}</span>
                <div class="v6-timeline-meta">
                  <span class="v6-pill tone-accent">${esc(MODULE_LABELS[ev.module] || ev.module)}</span>
                  <span class="v6-pill tone-neutral">${esc(ACTOR_LABELS[ev.actor] || ev.actor)}</span>
                  ${ev.manuscript_title ? `<span>${esc(ev.manuscript_title)}</span>` : ''}
                </div>
              </div>
              <span class="v6-pill tone-neutral">${esc(formatTime(ev.created_at))}</span>
            </li>
          `).join('')}
        </ul>
      ` : '<p class="v6-honesty-note">当前项目尚无筛选条件下的真实审计时间线记录。执行核查、转工单、批注或手动记录里程碑后将实时留痕。</p>');

    strip.innerHTML = `
      <div class="v6-ctx-top">
        <div class="v6-ctx-id">
          <span class="v6-ctx-eyebrow">V6 隔离项目工作区</span>
          <label class="sr-only" for="v6-project-switcher">切换当前科研项目</label>
          <select id="v6-project-switcher" class="v6-ctx-select" aria-label="切换当前科研项目">${projectOptions}</select>
          ${active?.venue_target ? `<span class="v6-pill tone-info">目标：${esc(active.venue_target)}</span>` : ''}
          ${deadline ? `<span class="v6-pill tone-warning">截稿：${esc(deadline)}</span>` : ''}
        </div>
        <div class="v6-ctx-metrics">
          <span class="v6-pill ${pendingTotal > 0 ? 'tone-warning' : 'tone-success'}">待处理 ${esc(pendingTotal)}</span>
          <span class="v6-pill tone-neutral">关联会话 ${esc(sessionCount)}</span>
          <span class="v6-pill tone-neutral">批注 ${esc(annCount)}</span>
          <span class="v6-pill tone-agent">任务 ${esc(taskCount)}</span>
          <button type="button" class="v6-btn v6-btn-subtle" id="v6-ctx-refresh-btn" ${wsState.contextLoading ? 'disabled' : ''}>刷新上下文</button>
        </div>
      </div>
      ${guardHtml}
      ${wsState.contextError ? `<p class="v6-honesty-note" style="margin: var(--space-2) var(--space-4);">${esc(wsState.contextError)}</p>` : ''}
      <details class="v6-timeline-details" id="v6-timeline-drawer" ${wsState.timelineOpen ? 'open' : ''}>
        <summary class="v6-timeline-summary">
          <span>项目科研审计时间线（按 project_id 严格隔离 · 当前显示 ${esc(events.length)} 条）</span>
          <span class="v6-pill tone-neutral">${wsState.timelineOpen ? '收起时间线' : '展开筛选与记录'}</span>
        </summary>
        <div class="v6-timeline-body">
          <div class="v6-filter-row">
            <label>模块
              <select id="v6-tl-module" aria-label="按模块筛选时间线">
                ${Object.entries(MODULE_LABELS).map(([k, v]) => `<option value="${esc(k)}" ${wsState.timelineModule === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}
              </select>
            </label>
            <label>角色
              <select id="v6-tl-actor" aria-label="按角色筛选时间线">
                ${Object.entries(ACTOR_LABELS).map(([k, v]) => `<option value="${esc(k)}" ${wsState.timelineActor === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}
              </select>
            </label>
            <form id="v6-tl-quick-form" class="v6-filter-row" style="flex:1 1 240px;">
              <input id="v6-tl-quick-input" type="text" maxlength="200" placeholder="记录本项目真实核查里程碑…" style="flex:1 1 160px;">
              <button type="submit" class="v6-btn v6-btn-subtle" ${wsState.timelineNoteBusy ? 'disabled' : ''}>记录里程碑</button>
            </form>
          </div>
          ${timelineItemsHtml}
        </div>
      </details>
    `;

    byId('v6-project-switcher')?.addEventListener('change', ev => {
      const nextId = ev.target.value;
      void switchProject(nextId, {force: false}).then(res => {
        if (res && res.reason === 'unsaved_draft') {
          ev.target.value = wsState.activeProjectId;
        }
      });
    });

    byId('v6-confirm-switch-btn')?.addEventListener('click', () => {
      const targetId = wsState.pendingSwitchProjectId;
      if (targetId) void switchProject(targetId, {force: true});
    });
    byId('v6-cancel-switch-btn')?.addEventListener('click', () => {
      wsState.pendingSwitchProjectId = '';
      renderContextStrip();
    });
    byId('v6-ctx-refresh-btn')?.addEventListener('click', () => {
      void refresh();
    });

    const drawer = byId('v6-timeline-drawer');
    drawer?.addEventListener('toggle', () => {
      wsState.timelineOpen = drawer.open;
      if (drawer.open) void loadTimeline();
    });

    byId('v6-tl-module')?.addEventListener('change', ev => {
      wsState.timelineModule = ev.target.value || 'all';
      void loadTimeline();
    });
    byId('v6-tl-actor')?.addEventListener('change', ev => {
      wsState.timelineActor = ev.target.value || 'all';
      void loadTimeline();
    });
    byId('v6-tl-quick-form')?.addEventListener('submit', async ev => {
      ev.preventDefault();
      const input = byId('v6-tl-quick-input');
      const title = String(input?.value || '').trim();
      if (!title || wsState.timelineNoteBusy) return;
      wsState.timelineNoteBusy = true;
      renderContextStrip();
      await recordTimelineEvent('author_milestone', 'author_note', 'author', title);
      wsState.timelineNoteBusy = false;
      await loadTimeline();
      notify('已写入当前项目时间线。');
    });
  }

  /* =========================================================================
   * Render B: Venue Template Selector, 5-State Gaps & 4-Phase Action Plan
   * ========================================================================= */
  async function submitCustomTemplateForm(form) {
    if (wsState.customFormBusy) return;
    const name = String(form.querySelector('#v6-ct-name')?.value || '').trim();
    if (!name) {
      notify('请输入自定义模板名称。');
      return;
    }
    const maxWordsRaw = String(form.querySelector('#v6-ct-max-words')?.value || '').trim();
    const absMaxRaw = String(form.querySelector('#v6-ct-abs-words')?.value || '').trim();
    const absStruct = String(form.querySelector('#v6-ct-abs-struct')?.value || 'unstructured_or_structured');
    const citeStyle = String(form.querySelector('#v6-ct-cite')?.value || 'any_consistent');
    const suppRaw = String(form.querySelector('#v6-ct-supp')?.value || '').trim();
    const extraStmtsRaw = String(form.querySelector('#v6-ct-extra-stmts')?.value || '').trim();

    const checkedStmts = [...form.querySelectorAll('input[name="v6_req_stmt"]:checked')].map(el => el.value);
    if (extraStmtsRaw) {
      extraStmtsRaw.split(/[,，]/).map(s => s.trim()).filter(Boolean).forEach(s => checkedStmts.push(s));
    }

    wsState.customFormBusy = true;
    renderVenuePanel();
    try {
      const created = await requestJson(API_V6_TEMPLATES, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({
          project_id: wsState.activeProjectId || '',
          name,
          venue_family: 'Custom Venue',
          max_words: maxWordsRaw ? Number(maxWordsRaw) : null,
          abstract_max_words: absMaxRaw ? Number(absMaxRaw) : null,
          abstract_structure: absStruct,
          citation_style: citeStyle,
          required_statements: checkedStmts,
          supplementary_requirements: suppRaw ? suppRaw.split(/[,，;；]/).map(s => s.trim()).filter(Boolean) : [],
        }),
      });
      const tpl = created?.template || created;
      wsState.showCustomForm = false;
      await loadTemplates();
      if (tpl?.id) {
        await recordTimelineEvent(
          'custom_template_created',
          'venue_templates',
          'author',
          `新建项目自定义投稿模板：${tpl.name}`,
          {template_id: tpl.id}
        );
        await loadVenueGap(tpl.id, true);
      }
      notify(`已创建并启用自定义模板：${name}`);
    } catch (err) {
      notify(`创建自定义模板失败：${err.message}`);
    } finally {
      wsState.customFormBusy = false;
      renderVenuePanel();
    }
  }

  function renderVenuePanel() {
    const panel = ensureVenuePanelMounted();
    if (!panel) return;

    const data = wsState.gapData;
    const tplMeta = data?.template || wsState.templates.find(t => t.id === wsState.activeTemplateId) || FALLBACK_TEMPLATES[0];
    const summary = data?.summary || null;
    const allGaps = Array.isArray(data?.gaps) ? data.gaps : [];
    const filteredGaps = wsState.gapFilter === 'all'
      ? allGaps
      : allGaps.filter(g => g.status === wsState.gapFilter);
    const plan = data?.action_plan || null;

    const templateButtonsHtml = wsState.templates.map(t => {
      const active = t.id === wsState.activeTemplateId;
      const badge = t.template_authority === 'user_custom' ? '自定义' : '参考';
      return `
        <button type="button" class="v6-btn v6-btn-subtle ${active ? 'is-active' : ''}"
                data-v6-select-tpl="${esc(t.id)}" aria-pressed="${active ? 'true' : 'false'}">
          <span>${esc(t.name)}</span>
          <span class="v6-pill ${t.template_authority === 'user_custom' ? 'tone-agent' : 'tone-neutral'}">${esc(badge)}</span>
        </button>
      `;
    }).join('');

    const customFormHtml = wsState.showCustomForm ? `
      <form class="v6-custom-form" id="v6-custom-template-form">
        <div class="v6-form-grid">
          <div class="v6-field">
            <label for="v6-ct-name">自定义模板名称（必填）</label>
            <input id="v6-ct-name" type="text" maxlength="120" required placeholder="例如：IEEE TPAMI 实验室内部核查模板">
          </div>
          <div class="v6-field">
            <label for="v6-ct-max-words">正文参考词数上限（可选）</label>
            <input id="v6-ct-max-words" type="number" min="100" max="200000" placeholder="例如：8000">
          </div>
          <div class="v6-field">
            <label for="v6-ct-abs-words">摘要参考词数上限（可选）</label>
            <input id="v6-ct-abs-words" type="number" min="30" max="5000" placeholder="例如：250">
          </div>
          <div class="v6-field">
            <label for="v6-ct-abs-struct">摘要结构</label>
            <select id="v6-ct-abs-struct">
              <option value="unstructured_or_structured">自由或结构化均可</option>
              <option value="structured">结构化摘要（背景/方法/结果/结论）</option>
            </select>
          </div>
          <div class="v6-field">
            <label for="v6-ct-cite">引文风格参考</label>
            <select id="v6-ct-cite">
              <option value="any_consistent">不限风格（内部一致即可）</option>
              <option value="numeric">数字编号（IEEE / Nature / Vancouver）</option>
              <option value="author_year">著者-年份（ACL / APA / Natbib）</option>
            </select>
          </div>
          <div class="v6-field">
            <label for="v6-ct-extra-stmts">额外自定义必含关键词（逗号分隔）</label>
            <input id="v6-ct-extra-stmts" type="text" maxlength="200" placeholder="例如：ClinicalTrials, 专利披露">
          </div>
        </div>
        <div class="v6-field">
          <label>必含合规与结构声明</label>
          <div class="v6-check-row">
            <label><input type="checkbox" name="v6_req_stmt" value="ethics_irb" checked>伦理/IRB</label>
            <label><input type="checkbox" name="v6_req_stmt" value="data_code_availability" checked>数据与代码可用性</label>
            <label><input type="checkbox" name="v6_req_stmt" value="conflict_of_interest" checked>利益冲突</label>
            <label><input type="checkbox" name="v6_req_stmt" value="author_contributions">作者贡献</label>
            <label><input type="checkbox" name="v6_req_stmt" value="limitations" checked>局限性章节</label>
            <label><input type="checkbox" name="v6_req_stmt" value="reproducibility" checked>可复现要素</label>
          </div>
        </div>
        <div class="v6-field">
          <label for="v6-ct-supp">补充材料核查项（逗号分隔）</label>
          <input id="v6-ct-supp" type="text" maxlength="300" placeholder="例如：匿名代码压缩包, 超参数附录表">
        </div>
        <div class="v6-filter-row">
          <button type="submit" class="v6-btn v6-btn-primary" ${wsState.customFormBusy ? 'disabled' : ''}>保存并应用至当前项目</button>
          <button type="button" class="v6-btn" id="v6-ct-cancel">取消</button>
          <span class="v6-pill tone-neutral">仅保存在当前项目空间，绝不泄露到其他项目</span>
        </div>
      </form>
    ` : '';

    let contentHtml = '';
    if (wsState.gapLoading && !data) {
      contentHtml = '<p class="v6-honesty-note">正在本地执行目标模板 5 态差距分析与行动计划规划（0 模型调用）…</p>';
    } else if (wsState.gapError) {
      contentHtml = `<p class="v6-honesty-note">${esc(wsState.gapError)}</p>`;
    } else if (!data) {
      contentHtml = '<p class="v6-honesty-note">当前工作区尚未载入稿件，请先在「证据预审」载入稿件后自动生成 5 态差距分析与行动计划。</p>';
    } else {
      const kpis = [
        {key: 'all', label: '全部要求', count: summary.total_requirements},
        {key: 'unsatisfied', label: '未满足', count: summary.unsatisfied_count},
        {key: 'partially_satisfied', label: '部分满足', count: summary.partially_satisfied_count},
        {key: 'needs_verification', label: '待核实', count: summary.needs_verification_count},
        {key: 'satisfied', label: '已满足', count: summary.satisfied_count},
        {key: 'not_applicable', label: '不适用', count: summary.not_applicable_count},
      ];

      const gapsHtml = filteredGaps.length ? `
        <div class="v6-gap-list" role="list" aria-label="目标期刊模板 5 态差距列表">
          ${filteredGaps.map((g, idx) => {
            const stMeta = GAP_STATUS_META[g.status] || {label: g.status, tone: 'neutral'};
            const sevMeta = SEVERITY_META[g.severity] || {label: g.severity, tone: 'neutral'};
            const locs = Array.isArray(g.basis?.locators) ? g.basis.locators : [];
            const isActionable = g.status !== 'satisfied' && g.status !== 'not_applicable';
            const alreadyTicketed = wsState.ticketedReqIds.has(g.requirement_id);
            return `
              <article class="v6-gap-card" role="listitem">
                <div class="v6-gap-top">
                  <div class="v6-gap-title-row">
                    <span class="v6-pill tone-${esc(sevMeta.tone)}">${esc(sevMeta.label)}</span>
                    <span class="v6-pill tone-${esc(stMeta.tone)}">${esc(stMeta.label)}</span>
                    <span class="v6-pill tone-neutral">${esc(g.category_label || g.category)}</span>
                    <span class="v6-gap-title">${esc(g.title)}</span>
                  </div>
                  ${isActionable ? `
                    <button type="button" class="v6-btn v6-btn-subtle" data-v6-ticket-idx="${idx}" ${alreadyTicketed ? 'disabled' : ''}>
                      ${alreadyTicketed ? '已转为工单' : '转为工单'}
                    </button>
                  ` : ''}
                </div>
                <p class="v6-gap-basis">${esc(g.basis?.summary || '')}${g.action_hint ? ' 建议：' + esc(g.action_hint) : ''}</p>
                ${locs.length ? `
                  <div class="v6-locator-row">
                    ${locs.slice(0, 4).map((loc, li) => `
                      <button type="button" class="v6-loc-chip" data-v6-gap-idx="${idx}" data-v6-loc-idx="${li}">
                        ${esc(loc.label || loc.ref || '定位')} ↗
                      </button>
                    `).join('')}
                  </div>
                ` : ''}
              </article>
            `;
          }).join('')}
        </div>
      ` : '<p class="v6-honesty-note">当前筛选状态下没有匹配条目。</p>';

      const phasesHtml = plan ? `
        <section class="v6-plan-box" aria-label="可执行四阶段投稿行动计划">
          <div class="v6-plan-head">
            <div>
              <h3>可执行四阶段投稿行动计划（共 ${esc(plan.total_steps)} 步 · 预计 ${esc(plan.total_estimated_minutes)} 分钟）</h3>
              <p>${esc(plan.estimate_notice || '预估工作量（仅供参考，非实际耗时）')} · 严格按前置依赖分阶段执行</p>
            </div>
            <div class="v6-filter-row">
              <span class="v6-pill tone-warning">${esc(plan.estimate_notice || '预估工作量（仅供参考，非实际耗时）')}</span>
              <button type="button" class="v6-btn v6-btn-agent" id="v6-launch-full-plan-btn">
                一键交由 V6 Agent 执行此行动计划 ↗
              </button>
            </div>
          </div>
          <div class="v6-phases-grid">
            ${(plan.phases || []).map(ph => `
              <section class="v6-phase-card">
                <div class="v6-phase-head">
                  <h4>${esc(ph.title)}</h4>
                  <span class="v6-pill tone-neutral">${esc(ph.step_count)} 步 · 预估 ${esc(ph.estimated_minutes)} 分</span>
                </div>
                ${Array.isArray(ph.steps) && ph.steps.length ? `
                  <ol class="v6-step-list">
                    ${ph.steps.map(st => `
                      <li class="v6-step-item">
                        <div class="v6-step-top">
                          <span class="v6-pill tone-${st.priority === 'P0' ? 'danger' : (st.priority === 'P1' ? 'warning' : 'info')}">${esc(st.step_id)} · ${esc(st.priority)}</span>
                          <span class="v6-pill tone-neutral">预估 ${esc(st.estimated_effort_minutes)} 分（仅供参考）</span>
                        </div>
                        <span class="v6-step-title">${esc(st.title)}</span>
                        ${Array.isArray(st.depends_on) && st.depends_on.length ? `
                          <span class="v6-timeline-meta">前置依赖：${esc(st.depends_on.slice(0, 4).join(', '))}${st.depends_on.length > 4 ? '…' : ''}</span>
                        ` : ''}
                        <div class="v6-filter-row">
                          <button type="button" class="v6-btn v6-btn-subtle" data-v6-step-goal="${esc(st.suggested_agent_goal)}" data-v6-step-id="${esc(st.step_id)}">
                            交由 Agent 执行 ↗
                          </button>
                        </div>
                      </li>
                    `).join('')}
                  </ol>
                ` : '<p class="v6-honesty-note">本阶段无待办缺口。</p>'}
              </section>
            `).join('')}
          </div>
          <p class="v6-honesty-note">${esc(plan.honesty_notice || '')}</p>
        </section>
      ` : '';

      contentHtml = `
        <div class="v6-kpi-grid" role="group" aria-label="按 5 态差距筛选">
          ${kpis.map(k => `
            <button type="button" class="v6-kpi-btn ${wsState.gapFilter === k.key ? 'is-active' : ''}"
                    data-v6-gap-filter="${esc(k.key)}" aria-pressed="${wsState.gapFilter === k.key ? 'true' : 'false'}">
              <span>${esc(k.label)}</span>
              <strong>${esc(k.count)}</strong>
            </button>
          `).join('')}
        </div>
        ${gapsHtml}
        ${phasesHtml}
        <p class="v6-honesty-note">${esc(data.honesty_notice || '')}</p>
      `;
    }

    const authLabel = tplMeta.template_authority === 'user_custom'
      ? '用户自定义模板（user_custom）'
      : '参考核查清单（reference_guide · 非出版方官方认证校验器）';

    panel.innerHTML = `
      <div class="v6-panel-head">
        <div>
          <h2 id="v6-venue-plan-heading">V6 目标期刊参考模板 · 5 态差距分析与可执行行动计划</h2>
          <p>在 12 维投稿就绪核查之上，按期刊/会议参考清单拆解 5 态差距，并生成带前置依赖的 4 阶段可执行行动计划。</p>
        </div>
        <div class="v6-filter-row">
          <button type="button" class="v6-btn v6-btn-subtle" id="v6-toggle-custom-tpl-btn">
            ${wsState.showCustomForm ? '收起自定义表单' : '+ 自定义模板'}
          </button>
          <button type="button" class="v6-btn" id="v6-venue-refresh-btn" ${wsState.gapLoading ? 'disabled' : ''}>重新评估</button>
        </div>
      </div>
      <div class="v6-panel-body">
        <div class="v6-tpl-bar" role="group" aria-label="切换投稿参考模板">${templateButtonsHtml}</div>
        <div class="v6-authority-bar">
          <span><strong>${esc(tplMeta.name)}</strong> · ${esc(authLabel)}</span>
          <span>来源：${esc(tplMeta.source || '')} · v${esc(tplMeta.version || '1.0')} · 更新 ${esc(tplMeta.updated_at || '')}</span>
        </div>
        ${customFormHtml}
        ${contentHtml}
      </div>
    `;

    panel.querySelectorAll('[data-v6-select-tpl]').forEach(btn => {
      btn.addEventListener('click', () => {
        const tid = btn.dataset.v6SelectTpl;
        if (tid) void loadVenueGap(tid, true);
      });
    });

    byId('v6-toggle-custom-tpl-btn')?.addEventListener('click', () => {
      wsState.showCustomForm = !wsState.showCustomForm;
      renderVenuePanel();
    });
    byId('v6-ct-cancel')?.addEventListener('click', () => {
      wsState.showCustomForm = false;
      renderVenuePanel();
    });
    byId('v6-custom-template-form')?.addEventListener('submit', ev => {
      ev.preventDefault();
      void submitCustomTemplateForm(ev.currentTarget);
    });
    byId('v6-venue-refresh-btn')?.addEventListener('click', () => {
      void loadVenueGap(wsState.activeTemplateId, true);
    });

    panel.querySelectorAll('[data-v6-gap-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        wsState.gapFilter = btn.dataset.v6GapFilter || 'all';
        renderVenuePanel();
      });
    });

    panel.querySelectorAll('[data-v6-ticket-idx]').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.v6TicketIdx);
        const gap = filteredGaps[idx];
        if (gap) void convertGapToTicket(gap);
      });
    });

    panel.querySelectorAll('[data-v6-gap-idx]').forEach(btn => {
      btn.addEventListener('click', () => {
        const gIdx = Number(btn.dataset.v6GapIdx);
        const lIdx = Number(btn.dataset.v6LocIdx);
        const loc = filteredGaps[gIdx]?.basis?.locators?.[lIdx];
        if (loc) jumpToLocator(loc, btn);
      });
    });

    byId('v6-launch-full-plan-btn')?.addEventListener('click', () => {
      if (plan?.combined_agent_goal) {
        launchGoalInV6Agent(plan.combined_agent_goal, {actionPlan: plan});
      }
    });

    panel.querySelectorAll('[data-v6-step-goal]').forEach(btn => {
      btn.addEventListener('click', () => {
        launchGoalInV6Agent(btn.dataset.v6StepGoal || '', {stepId: btn.dataset.v6StepId || ''});
      });
    });
  }

  /* =========================================================================
   * Lifecycle & Public API
   * ========================================================================= */
  async function refresh() {
    ensureContextStripMounted();
    ensureVenuePanelMounted();
    await loadProjects();
    await Promise.all([loadProjectContext(), loadTemplates()]);
    const overviewTab = byId('overview-tab');
    if (overviewTab && !overviewTab.hidden) {
      await loadVenueGap(wsState.activeTemplateId, false);
    }
  }

  function scheduleRefreshOnStateChange() {
    clearTimeout(wsState.stateTimer);
    wsState.stateTimer = setTimeout(() => {
      const overviewTab = byId('overview-tab');
      if (overviewTab && !overviewTab.hidden) {
        ensureVenuePanelMounted();
        void loadVenueGap(wsState.activeTemplateId, false);
      } else {
        wsState.gapSig = '';
      }
    }, 220);
  }

  function init() {
    ensureContextStripMounted();
    ensureVenuePanelMounted();
    const overviewTab = byId('overview-tab');
    if (overviewTab) {
      if (!overviewTab.hidden) {
        void refresh();
      } else {
        void loadProjects().then(() => {
          renderContextStrip();
          renderVenuePanel();
        });
      }
      if (typeof MutationObserver === 'function') {
        const obs = new MutationObserver(() => {
          if (!overviewTab.hidden) {
            ensureContextStripMounted();
            ensureVenuePanelMounted();
            void refresh();
          }
        });
        obs.observe(overviewTab, {attributes: true, attributeFilter: ['hidden']});

        // Re-anchor #v6-venue-plan-panel directly beneath #v5-readiness-panel when it mounts
        const childObs = new MutationObserver(() => {
          if (byId('v5-readiness-panel')) {
            ensureVenuePanelMounted();
          }
        });
        childObs.observe(overviewTab, {childList: true});
      }
    }

    window.addEventListener('lunheng:state', scheduleRefreshOnStateChange);
  }

  window.lunhengV6Workspace = {
    refresh,
    switchProject,
    loadVenueGap,
    getActiveProjectId: () => wsState.activeProjectId,
    recordTimelineEvent,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
