'use strict';
(() => {
  const STYLE_ID = 'lh-v5-projects-styles';
  const PROJECTS_PANEL_ID = 'v5-projects-panel';
  const READINESS_PANEL_ID = 'v5-readiness-panel';
  const ACTIVE_PROJECT_KEY = 'lunheng.v5.active_project_id';

  const API_PROJECTS = '/api/projects';
  const API_PROJECTS_UPDATE = '/api/projects/update';
  const API_PROJECTS_LINK = '/api/projects/link';
  const API_PROJECTS_UNLINK = '/api/projects/unlink';
  const API_PROJECTS_CHECKLIST = '/api/projects/checklist';
  const API_READINESS = '/api/submission-readiness';
  const API_SESSIONS = '/api/sessions';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const ROLE_LABELS = Object.freeze({
    primary: '主稿',
    revision: '修订稿',
    baseline: '基线版',
    appendix: '补充材料',
    comparison: '对照版',
  });

  const CHECKLIST_CATEGORIES = Object.freeze({
    general: '通用',
    formatting: '格式排版',
    reproducibility: '数据与代码',
    compliance: '伦理与合规',
    rebuttal: '回复审稿',
  });

  const STATUS_META = Object.freeze({
    attention: {label: '待修订', tone: 'warning', groupTitle: '待修订项（需核对正文、表格或工单）'},
    missing_declaration: {label: '未检出声明', tone: 'info', groupTitle: '未检出声明项（建议投稿前自查补齐）'},
    pass: {label: '通过', tone: 'success', groupTitle: '已通过项（已检出对应证据或规则通过）'},
    not_applicable: {label: '不适用', tone: 'neutral', groupTitle: '不适用项'},
  });

  const GROUP_ORDER = Object.freeze(['attention', 'missing_declaration', 'pass', 'not_applicable']);

  const hubState = {
    projectsSnapshot: null,
    activeProjectId: '',
    showArchived: false,
    showCreateForm: false,
    confirmDeleteProjectId: '',
    savedSessions: [],
    projectsLoading: false,
    projectsBusy: false,
    projectsError: '',
    projectsStatus: '',

    readinessData: null,
    readinessLoading: false,
    readinessError: '',
    readinessFilter: 'all',
    readinessKey: '',
    readinessSeq: 0,
    readinessTimer: 0,
  };

  try {
    hubState.activeProjectId = localStorage.getItem(ACTIVE_PROJECT_KEY) || '';
  } catch (_) {
    hubState.activeProjectId = '';
  }

  function persistActiveProjectId(id) {
    hubState.activeProjectId = String(id || '');
    try {
      if (hubState.activeProjectId) {
        localStorage.setItem(ACTIVE_PROJECT_KEY, hubState.activeProjectId);
      } else {
        localStorage.removeItem(ACTIVE_PROJECT_KEY);
      }
    } catch (_) {
      // Ignore storage restrictions in private contexts.
    }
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

  function jsonStringify(value) {
    if (typeof lunhengJSON !== 'undefined' && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(value);
    }
    return JSON.stringify(value);
  }

  async function requestJson(url, options = {}) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const msg = typeof data?.error === 'string'
        ? data.error
        : `请求失败（HTTP ${response.status}）`;
      const err = new Error(msg);
      err.status = response.status;
      throw err;
    }
    return data;
  }

  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${PROJECTS_PANEL_ID}, #${PROJECTS_PANEL_ID} *,
      #${READINESS_PANEL_ID}, #${READINESS_PANEL_ID} * {
        box-sizing: border-box;
      }

      #${PROJECTS_PANEL_ID},
      #${READINESS_PANEL_ID} {
        margin: var(--space-4) 0;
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

      #${PROJECTS_PANEL_ID} strong,
      #${PROJECTS_PANEL_ID} b,
      #${READINESS_PANEL_ID} strong,
      #${READINESS_PANEL_ID} b {
        font-weight: 600;
      }

      .v5-head {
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

      .v5-head-copy {
        min-width: 0;
        flex: 1 1 240px;
      }

      .v5-head-copy h2 {
        margin: 0 0 var(--space-1);
        font-family: var(--font-display);
        font-size: 16px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
      }

      .v5-head-copy p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
      }

      .v5-head-actions {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }

      .v5-pill {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 10px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11.5px;
        line-height: 1.4;
        font-weight: 500;
        max-width: 100%;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }

      .v5-pill.is-accent {
        border-color: rgba(var(--purple-rgb), 0.34);
        background: var(--accent-soft);
        color: var(--accent);
      }

      .v5-pill.is-success {
        border-color: rgba(var(--green-rgb), 0.34);
        background: var(--success-soft);
        color: var(--success);
      }

      .v5-pill.is-warning {
        border-color: rgba(var(--warning-rgb), 0.38);
        background: var(--warning-soft);
        color: var(--warning);
      }

      .v5-pill.is-danger {
        border-color: rgba(var(--mark-rgb), 0.34);
        background: var(--danger-soft);
        color: var(--danger);
      }

      .v5-pill.is-info {
        border-color: rgba(var(--agent-rgb), 0.34);
        background: var(--info-soft);
        color: var(--info);
      }

      .v5-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 32px;
        padding: 5px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--control-border);
        background: var(--surface);
        color: var(--text);
        font-family: var(--font-body);
        font-size: 12.5px;
        line-height: 1.3;
        font-weight: 500;
        cursor: pointer;
        text-decoration: none;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
        max-width: 100%;
      }

      .v5-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }

      .v5-btn:disabled {
        opacity: 0.52;
        cursor: not-allowed;
      }

      .v5-btn-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }

      .v5-btn-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
        color: var(--on-accent);
      }

      .v5-btn-subtle {
        border-color: var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        min-height: 28px;
        padding: 3px 9px;
        font-size: 12px;
      }

      .v5-btn-danger {
        border-color: rgba(var(--mark-rgb), 0.38);
        background: var(--danger-soft);
        color: var(--danger);
      }

      .v5-btn-danger:hover:not(:disabled) {
        border-color: var(--danger);
        background: var(--danger-soft);
      }

      .v5-btn:focus-visible,
      .v5-input:focus-visible,
      .v5-select:focus-visible,
      .v5-textarea:focus-visible,
      .v5-anchor-chip:focus-visible,
      .v5-filter-btn:focus-visible,
      .v5-project-card:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }

      .v5-toggle-label {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 12.5px;
        color: var(--text-secondary);
        cursor: pointer;
        user-select: none;
      }

      .v5-input,
      .v5-select,
      .v5-textarea {
        width: 100%;
        min-width: 0;
        padding: 7px 10px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font-family: var(--font-body);
        font-size: 13px;
        line-height: 1.4;
        font-weight: 400;
      }

      .v5-input,
      .v5-select {
        min-height: 34px;
      }

      .v5-textarea {
        resize: vertical;
        min-height: 58px;
      }

      .v5-create-form {
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
      }

      .v5-form-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(210px, 100%), 1fr));
        gap: var(--space-3);
        min-width: 0;
      }

      .v5-field {
        display: flex;
        flex-direction: column;
        gap: var(--space-1);
        min-width: 0;
      }

      .v5-field label {
        font-size: 12px;
        font-weight: 500;
        color: var(--text-secondary);
      }

      .v5-status {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.45;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      .v5-status.is-error {
        color: var(--danger);
      }

      .v5-projects-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(min(250px, 100%), 1fr));
        gap: var(--space-3);
        min-width: 0;
      }

      .v5-project-card {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        cursor: pointer;
        text-align: left;
        min-width: 0;
        transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease);
      }

      .v5-project-card:hover {
        border-color: var(--border-strong);
        background: var(--surface-hover);
      }

      .v5-project-card.is-active {
        border-color: var(--accent);
        background: var(--surface);
        box-shadow: var(--shadow-xs);
      }

      .v5-project-card.is-archived {
        opacity: 0.78;
      }

      .v5-project-card-top {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-project-name {
        margin: 0;
        font-size: 14px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      .v5-project-badges {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
        flex-shrink: 0;
      }

      .v5-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
        min-width: 0;
      }

      .v5-tag {
        display: inline-flex;
        align-items: center;
        padding: 1px 7px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface);
        color: var(--text-muted);
        font-size: 11px;
        line-height: 1.45;
        max-width: 100%;
        overflow-wrap: anywhere;
      }

      .v5-project-meta {
        display: flex;
        flex-wrap: wrap;
        gap: var(--space-2);
        font-size: 11.5px;
        color: var(--text-muted);
      }

      .v5-project-card-actions {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: auto;
        padding-top: var(--space-1);
        border-top: 1px solid var(--border);
      }

      .v5-workspace-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr));
        gap: var(--space-4);
        min-width: 0;
      }

      .v5-subcard {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        padding: var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }

      .v5-subcard-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }

      .v5-subcard-head h3 {
        margin: 0;
        font-size: 14px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
      }

      .v5-inline-row {
        display: flex;
        flex-wrap: wrap;
        gap: var(--space-2);
        align-items: center;
        min-width: 0;
      }

      .v5-inline-row > .v5-input,
      .v5-inline-row > .v5-select {
        flex: 1 1 150px;
      }

      .v5-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-list-item {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
        padding: var(--space-2) var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        min-width: 0;
      }

      .v5-list-main {
        display: flex;
        align-items: flex-start;
        gap: var(--space-2);
        min-width: 0;
        flex: 1 1 180px;
      }

      .v5-list-copy {
        min-width: 0;
        flex: 1 1 auto;
      }

      .v5-list-title {
        display: block;
        font-size: 13px;
        line-height: 1.4;
        font-weight: 500;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      .v5-list-title.is-done {
        text-decoration: line-through;
        color: var(--text-muted);
      }

      .v5-list-sub {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 3px;
        font-size: 11.5px;
        color: var(--text-muted);
      }

      .v5-empty {
        margin: 0;
        padding: var(--space-3);
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text-muted);
        font-size: 12.5px;
        line-height: 1.5;
      }

      /* 12-Dimension Readiness Center */
      .v5-summary-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr));
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-metric-box {
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 0;
      }

      .v5-metric-box span {
        font-size: 11.5px;
        color: var(--text-muted);
      }

      .v5-metric-box strong {
        font-family: var(--font-display);
        font-size: 20px;
        line-height: 1.25;
        font-weight: 600;
        color: var(--text);
      }

      .v5-metric-box small {
        font-size: 11px;
        color: var(--text-secondary);
      }

      .v5-metric-box.is-success strong { color: var(--success); }
      .v5-metric-box.is-warning strong { color: var(--warning); }
      .v5-metric-box.is-info strong { color: var(--info); }

      .v5-filter-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-filter-group {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }

      .v5-filter-btn {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 4px 11px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-family: var(--font-body);
        font-size: 12px;
        font-weight: 500;
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
      }

      .v5-filter-btn:hover {
        background: var(--surface-hover);
        color: var(--text);
      }

      .v5-filter-btn.is-active {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
      }

      .v5-group-section {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-group-title {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        margin: 0;
        font-size: 13px;
        font-weight: 600;
        color: var(--text-secondary);
      }

      .v5-dim-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr));
        gap: var(--space-3);
        min-width: 0;
      }

      .v5-dim-card {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }

      .v5-dim-card.is-attention {
        border-color: rgba(var(--warning-rgb), 0.42);
      }

      .v5-dim-card.is-missing_declaration {
        border-color: rgba(var(--agent-rgb), 0.34);
      }

      .v5-dim-card.is-pass {
        border-color: rgba(var(--green-rgb), 0.32);
      }

      .v5-dim-top {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        min-width: 0;
      }

      .v5-dim-title-wrap {
        min-width: 0;
        flex: 1 1 auto;
      }

      .v5-dim-title {
        margin: 0;
        font-size: 13.5px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      .v5-dim-cat {
        display: inline-block;
        margin-top: 2px;
        font-size: 11px;
        color: var(--text-muted);
      }

      .v5-dim-detail {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      .v5-dim-hint {
        margin: 0;
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      .v5-anchors {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }

      .v5-anchor-chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 3px 9px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--purple-rgb), 0.3);
        background: var(--accent-soft);
        color: var(--accent);
        font-family: var(--font-body);
        font-size: 11.5px;
        line-height: 1.35;
        font-weight: 500;
        cursor: pointer;
        max-width: 100%;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
      }

      .v5-anchor-chip:hover {
        border-color: var(--accent);
        background: var(--surface);
      }

      .v5-honesty-banner {
        margin: 0;
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        font-size: 12px;
        line-height: 1.55;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      @media (max-width: 640px) {
        .v5-head {
          padding: var(--space-3);
        }
        .v5-body {
          padding: var(--space-3);
        }
        .v5-subcard {
          padding: var(--space-3);
        }
        .v5-head-actions {
          width: 100%;
        }
        .v5-btn {
          flex: 1 1 auto;
        }
      }
    `;
    document.head.appendChild(style);
  }

  // =========================================================================
  // Part A: Multi-Project Switcher & Workspace Manager (#history-tab)
  // =========================================================================

  function getActiveProject() {
    const snap = hubState.projectsSnapshot;
    if (!snap || !Array.isArray(snap.projects)) return null;
    return snap.projects.find(p => p.id === hubState.activeProjectId)
      || snap.active_project
      || snap.projects[0]
      || null;
  }

  function applyProjectsSnapshot(data) {
    if (!data || !Array.isArray(data.projects)) return;
    hubState.projectsSnapshot = data;
    const exists = data.projects.some(p => p.id === hubState.activeProjectId);
    if (!exists) {
      persistActiveProjectId(data.active_project_id || data.projects[0]?.id || '');
    }
  }

  async function refreshSavedSessions() {
    try {
      const data = await requestJson(API_SESSIONS, {method: 'GET'});
      hubState.savedSessions = Array.isArray(data.sessions) ? data.sessions : [];
    } catch (_) {
      hubState.savedSessions = [];
    }
  }

  async function refreshProjects(preferredActiveId = null) {
    ensureProjectsPanelMounted();
    if (preferredActiveId) persistActiveProjectId(preferredActiveId);
    hubState.projectsLoading = true;
    hubState.projectsError = '';
    renderProjectsPanel();
    try {
      const query = new URLSearchParams();
      if (hubState.activeProjectId) query.set('active', hubState.activeProjectId);
      query.set('include_archived', '1');
      const [projData] = await Promise.all([
        requestJson(`${API_PROJECTS}?${query.toString()}`, {method: 'GET'}),
        refreshSavedSessions(),
      ]);
      applyProjectsSnapshot(projData);
      hubState.projectsError = '';
    } catch (error) {
      hubState.projectsError = error.status === 404
        ? '项目空间接口尚未接入服务（GET /api/projects 返回 404）。'
        : `项目空间读取失败：${error.message}`;
    } finally {
      hubState.projectsLoading = false;
      renderProjectsPanel();
    }
    return getActiveProject();
  }

  function ensureProjectsPanelMounted() {
    const existing = byId(PROJECTS_PANEL_ID);
    if (existing) return existing;
    const historyTab = byId('history-tab');
    if (!historyTab) return null;

    injectScopedStyles();

    const panel = document.createElement('section');
    panel.id = PROJECTS_PANEL_ID;
    panel.className = 'panel v5-projects-panel';
    panel.setAttribute('aria-labelledby', 'v5-projects-heading');

    const vcPanel = byId('version-compare-panel');
    const dossierSection = byId('dossier-section') || historyTab.querySelector('.dossier-panel');
    if (vcPanel && vcPanel.parentNode === historyTab) {
      vcPanel.insertAdjacentElement('beforebegin', panel);
    } else if (dossierSection && dossierSection.parentNode === historyTab) {
      dossierSection.insertAdjacentElement('afterend', panel);
    } else {
      const layout = historyTab.querySelector('.history-layout');
      if (layout && layout.parentNode === historyTab) {
        layout.insertAdjacentElement('beforebegin', panel);
      } else {
        historyTab.appendChild(panel);
      }
    }

    return panel;
  }

  async function handleCreateProject(form) {
    const name = String(form.querySelector('#v5-prj-name')?.value || '').trim();
    const venue = String(form.querySelector('#v5-prj-venue')?.value || '').trim();
    const tagsRaw = String(form.querySelector('#v5-prj-tags')?.value || '').trim();
    const notes = String(form.querySelector('#v5-prj-notes')?.value || '').trim();
    if (!name) {
      hubState.projectsStatus = '请先填写项目名称。';
      renderProjectsPanel();
      return;
    }
    hubState.projectsBusy = true;
    hubState.projectsStatus = '正在创建科研项目…';
    renderProjectsPanel();
    try {
      const tags = tagsRaw ? tagsRaw.split(/[,，]/).map(t => t.trim()).filter(Boolean) : [];
      const data = await requestJson(API_PROJECTS, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({name, venue_target: venue, tags, notes}),
      });
      if (data.project?.id) persistActiveProjectId(data.project.id);
      applyProjectsSnapshot(data);
      hubState.showCreateForm = false;
      hubState.projectsStatus = `已创建项目「${data.project?.name || name}」。`;
      notify(hubState.projectsStatus);
    } catch (error) {
      hubState.projectsStatus = `创建失败：${error.message}`;
    } finally {
      hubState.projectsBusy = false;
      renderProjectsPanel();
    }
  }

  async function handleUpdateProject(projectId, patch, successMsg) {
    hubState.projectsBusy = true;
    hubState.confirmDeleteProjectId = '';
    try {
      const data = await requestJson(API_PROJECTS_UPDATE, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({project_id: projectId, ...patch}),
      });
      applyProjectsSnapshot(data);
      hubState.projectsStatus = successMsg;
      notify(successMsg);
    } catch (error) {
      hubState.projectsStatus = `更新失败：${error.message}`;
    } finally {
      hubState.projectsBusy = false;
      renderProjectsPanel();
    }
  }

  async function handleDeleteProject(projectId) {
    if (hubState.confirmDeleteProjectId !== projectId) {
      hubState.confirmDeleteProjectId = projectId;
      renderProjectsPanel();
      return;
    }
    hubState.projectsBusy = true;
    hubState.confirmDeleteProjectId = '';
    try {
      const data = await requestJson(`${API_PROJECTS}/${encodeURIComponent(projectId)}`, {
        method: 'DELETE',
      });
      if (hubState.activeProjectId === projectId) persistActiveProjectId('');
      applyProjectsSnapshot(data);
      hubState.projectsStatus = '已删除所选项目（不影响原已保存的审计会话）。';
      notify(hubState.projectsStatus);
    } catch (error) {
      hubState.projectsStatus = `删除失败：${error.message}`;
    } finally {
      hubState.projectsBusy = false;
      renderProjectsPanel();
    }
  }

  async function handleLinkSession(projectId, sessionId, manuscriptTitle, roleLabel) {
    if (!projectId || !sessionId) {
      hubState.projectsStatus = '请先选择要关联的已保存会话。';
      renderProjectsPanel();
      return;
    }
    hubState.projectsBusy = true;
    try {
      const data = await requestJson(API_PROJECTS_LINK, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({
          project_id: projectId,
          session_id: sessionId,
          manuscript_title: manuscriptTitle || '',
          role_label: roleLabel || 'primary',
        }),
      });
      applyProjectsSnapshot(data);
      hubState.projectsStatus = '已将所选会话关联到当前科研项目。';
      notify(hubState.projectsStatus);
    } catch (error) {
      hubState.projectsStatus = `关联失败：${error.message}`;
    } finally {
      hubState.projectsBusy = false;
      renderProjectsPanel();
    }
  }

  async function handleLinkCurrentWorkspace(projectId) {
    if (!projectId) return;
    const urlSid = new URLSearchParams(location.search).get('session') || '';
    const title = (typeof state !== 'undefined' && state?.input?.manuscript?.title)
      ? String(state.input.manuscript.title)
      : '当前稿件';
    const roleLabel = String(byId('v5-link-role')?.value || 'primary');

    if (urlSid && /^[0-9a-f]{32}$/.test(urlSid)) {
      return handleLinkSession(projectId, urlSid, title, roleLabel);
    }
    if (typeof saveWorkspaceSession === 'function' && typeof state !== 'undefined' && state?.review && !state?.dirty) {
      hubState.projectsBusy = true;
      hubState.projectsStatus = '正在保存当前会话并关联至项目…';
      renderProjectsPanel();
      try {
        const saved = await saveWorkspaceSession();
        if (!saved?.id) throw new Error('未能获取已保存会话 ID');
        await refreshSavedSessions();
        await handleLinkSession(projectId, saved.id, title, roleLabel);
      } catch (error) {
        hubState.projectsBusy = false;
        hubState.projectsStatus = `保存并关联失败：${error.message}`;
        renderProjectsPanel();
      }
      return;
    }
    hubState.projectsStatus = '当前工作区尚未完成预审或存在未复审变更；请先完成预审并保存会话，或从下方列表选择已有会话。';
    renderProjectsPanel();
  }

  async function handleUnlinkSession(projectId, sessionId) {
    hubState.projectsBusy = true;
    try {
      const data = await requestJson(API_PROJECTS_UNLINK, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({project_id: projectId, session_id: sessionId}),
      });
      applyProjectsSnapshot(data);
      hubState.projectsStatus = '已取消该会话的项目关联。';
      notify(hubState.projectsStatus);
    } catch (error) {
      hubState.projectsStatus = `取消关联失败：${error.message}`;
    } finally {
      hubState.projectsBusy = false;
      renderProjectsPanel();
    }
  }

  async function handleChecklistAction(payload, successMsg) {
    hubState.projectsBusy = true;
    try {
      const data = await requestJson(API_PROJECTS_CHECKLIST, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify(payload),
      });
      applyProjectsSnapshot(data);
      if (successMsg) {
        hubState.projectsStatus = successMsg;
        notify(successMsg);
      }
    } catch (error) {
      hubState.projectsStatus = `任务更新失败：${error.message}`;
    } finally {
      hubState.projectsBusy = false;
      renderProjectsPanel();
    }
  }

  function renderProjectsPanel() {
    const panel = ensureProjectsPanelMounted();
    if (!panel) return;

    const snap = hubState.projectsSnapshot;
    const allProjects = Array.isArray(snap?.projects) ? snap.projects : [];
    const visibleProjects = hubState.showArchived
      ? allProjects
      : allProjects.filter(p => p.status !== 'archived');
    const active = getActiveProject();
    const counts = snap?.counts || {total: 0, active: 0, archived: 0, linked_sessions_total: 0};

    const canQuickLinkCurrent = Boolean(
      active && (
        /^[0-9a-f]{32}$/.test(new URLSearchParams(location.search).get('session') || '')
        || (typeof state !== 'undefined' && state?.review && !state?.dirty && typeof saveWorkspaceSession === 'function')
      )
    );

    const createFormHtml = hubState.showCreateForm ? `
      <form class="v5-create-form" id="v5-create-project-form">
        <div class="v5-form-grid">
          <div class="v5-field">
            <label for="v5-prj-name">项目名称（必填）</label>
            <input id="v5-prj-name" class="v5-input" type="text" maxlength="120" required placeholder="例如：ACL 2026 主稿预审">
          </div>
          <div class="v5-field">
            <label for="v5-prj-venue">目标期刊 / 会议</label>
            <input id="v5-prj-venue" class="v5-input" type="text" maxlength="120" placeholder="例如：Nature Machine Intelligence / NeurIPS">
          </div>
          <div class="v5-field">
            <label for="v5-prj-tags">标签（逗号分隔）</label>
            <input id="v5-prj-tags" class="v5-input" type="text" maxlength="240" placeholder="例如：NLP, 多文件 LaTeX, 复审">
          </div>
        </div>
        <div class="v5-field">
          <label for="v5-prj-notes">项目备注（可选）</label>
          <textarea id="v5-prj-notes" class="v5-textarea" maxlength="4000" placeholder="记录截稿日期、双盲要求或关键审稿关注点…"></textarea>
        </div>
        <div class="v5-inline-row">
          <button type="submit" class="v5-btn v5-btn-primary" ${hubState.projectsBusy ? 'disabled' : ''}>创建科研项目</button>
          <button type="button" class="v5-btn" id="v5-cancel-create">取消</button>
        </div>
      </form>
    ` : '';

    const cardsHtml = visibleProjects.length ? `
      <div class="v5-projects-grid" role="list" aria-label="科研项目列表">
        ${visibleProjects.map(p => {
          const isActive = active && p.id === active.id;
          const isArchived = p.status === 'archived';
          const isConfirmDel = hubState.confirmDeleteProjectId === p.id;
          const chk = p.checklist_summary || {total: 0, completed: 0};
          return `
            <article class="v5-project-card ${isActive ? 'is-active' : ''} ${isArchived ? 'is-archived' : ''}"
                     role="listitem" tabindex="0" data-v5-select-project="${esc(p.id)}"
                     aria-current="${isActive ? 'true' : 'false'}">
              <div class="v5-project-card-top">
                <h3 class="v5-project-name">${esc(p.name)}</h3>
                <div class="v5-project-badges">
                  ${p.pinned ? '<span class="v5-pill is-accent">置顶</span>' : ''}
                  ${isArchived ? '<span class="v5-pill">已归档</span>' : ''}
                  ${isActive ? '<span class="v5-pill is-success">当前</span>' : ''}
                </div>
              </div>
              ${p.venue_target ? `<div class="v5-project-meta"><span>目标：<strong>${esc(p.venue_target)}</strong></span></div>` : ''}
              ${Array.isArray(p.tags) && p.tags.length ? `<div class="v5-tags">${p.tags.map(t => `<span class="v5-tag">${esc(t)}</span>`).join('')}</div>` : ''}
              <div class="v5-project-meta">
                <span>关联会话 ${esc(p.session_count ?? 0)}</span>
                <span>·</span>
                <span>清单 ${esc(chk.completed)}/${esc(chk.total)}</span>
              </div>
              <div class="v5-project-card-actions">
                <button type="button" class="v5-btn v5-btn-subtle" data-v5-pin="${esc(p.id)}" ${hubState.projectsBusy ? 'disabled' : ''}>${p.pinned ? '取消置顶' : '置顶'}</button>
                <button type="button" class="v5-btn v5-btn-subtle" data-v5-archive="${esc(p.id)}" ${hubState.projectsBusy ? 'disabled' : ''}>${isArchived ? '恢复活跃' : '归档'}</button>
                <button type="button" class="v5-btn v5-btn-subtle ${isConfirmDel ? 'v5-btn-danger' : ''}" data-v5-delete-project="${esc(p.id)}" ${hubState.projectsBusy ? 'disabled' : ''}>${isConfirmDel ? '确认删除' : '删除'}</button>
              </div>
            </article>
          `;
        }).join('')}
      </div>
    ` : `<p class="v5-empty">${allProjects.length ? '当前没有活跃项目，可勾选“显示已归档”恢复或新建项目。' : '尚未创建科研项目，点击右上角“新建项目”开始组织稿件会话。'}</p>`;

    const sessionOptionsHtml = hubState.savedSessions.length
      ? hubState.savedSessions.map(s => `<option value="${esc(s.id)}" data-title="${esc(s.title || '未命名稿件')}">${esc(s.title || '未命名稿件')} · v${esc(s.version ?? 1)} (${esc(String(s.id || '').slice(0, 8))})</option>`).join('')
      : '<option value="">暂无已保存会话（请先在下方保存）</option>';

    const workspaceDetailHtml = active ? `
      <div class="v5-workspace-grid">
        <section class="v5-subcard" aria-label="当前项目关联会话">
          <div class="v5-subcard-head">
            <h3>关联会话 · ${esc(active.name)}</h3>
            <span class="v5-pill">${esc(active.session_count ?? 0)} 份关联</span>
          </div>
          ${active.notes ? `<p class="v5-status">备注：${esc(active.notes)}</p>` : ''}
          <div class="v5-inline-row">
            <select id="v5-link-session-select" class="v5-select" aria-label="选择已保存会话">${sessionOptionsHtml}</select>
            <select id="v5-link-role" class="v5-select" aria-label="会话角色标签" style="flex:0 1 116px;">
              <option value="primary">主稿</option>
              <option value="revision">修订稿</option>
              <option value="baseline">基线版</option>
              <option value="appendix">补充材料</option>
            </select>
          </div>
          <div class="v5-inline-row">
            <button type="button" class="v5-btn" id="v5-link-selected-btn" ${!hubState.savedSessions.length || hubState.projectsBusy ? 'disabled' : ''}>关联所选会话</button>
            <button type="button" class="v5-btn v5-btn-primary" id="v5-link-current-btn" ${!canQuickLinkCurrent || hubState.projectsBusy ? 'disabled' : ''} title="将当前打开或已完成预审的会话保存并关联到此项目">关联当前工作区会话</button>
          </div>
          ${Array.isArray(active.linked_sessions) && active.linked_sessions.length ? `
            <ul class="v5-list">
              ${active.linked_sessions.map(item => `
                <li class="v5-list-item">
                  <div class="v5-list-main">
                    <div class="v5-list-copy">
                      <span class="v5-list-title">${esc(item.manuscript_title || '未命名会话')}</span>
                      <div class="v5-list-sub">
                        <span class="v5-pill is-accent">${esc(ROLE_LABELS[item.role_label] || item.role_label || '主稿')}</span>
                        <code>${esc(String(item.session_id || '').slice(0, 10))}</code>
                        ${item.linked_at ? `<span>${esc(formatTime(item.linked_at))}</span>` : ''}
                      </div>
                    </div>
                  </div>
                  <div class="v5-inline-row">
                    <a class="v5-btn v5-btn-subtle" href="/?session=${encodeURIComponent(item.session_id)}" target="_blank" rel="noopener">打开 ↗</a>
                    <button type="button" class="v5-btn v5-btn-subtle" data-v5-unlink-session="${esc(item.session_id)}" ${hubState.projectsBusy ? 'disabled' : ''}>取消关联</button>
                  </div>
                </li>
              `).join('')}
            </ul>
          ` : '<p class="v5-empty">当前项目尚未关联已保存会话。完成预审并保存后可在此归入项目，不会自动填充虚拟论文。</p>'}
        </section>

        <section class="v5-subcard" aria-label="投稿前自建任务清单">
          <div class="v5-subcard-head">
            <h3>投稿前自建任务</h3>
            <span class="v5-pill">${esc(active.checklist_summary?.completed ?? 0)} / ${esc(active.checklist_summary?.total ?? 0)} 已完成</span>
          </div>
          <form id="v5-checklist-form" class="v5-inline-row">
            <input id="v5-chk-title" class="v5-input" type="text" maxlength="240" placeholder="添加自查事项，如：核对匿名代码仓库与伦理编号…" required>
            <select id="v5-chk-category" class="v5-select" aria-label="任务分类" style="flex:0 1 116px;">
              ${Object.entries(CHECKLIST_CATEGORIES).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('')}
            </select>
            <input id="v5-chk-due" class="v5-input" type="date" aria-label="截止日期" style="flex:0 1 138px;">
            <button type="submit" class="v5-btn v5-btn-primary" ${hubState.projectsBusy ? 'disabled' : ''}>添加任务</button>
          </form>
          ${Array.isArray(active.checklist) && active.checklist.length ? `
            <ul class="v5-list">
              ${active.checklist.map(item => `
                <li class="v5-list-item">
                  <label class="v5-list-main" style="cursor:pointer;">
                    <input type="checkbox" data-v5-toggle-chk="${esc(item.id)}" ${item.completed ? 'checked' : ''} ${hubState.projectsBusy ? 'disabled' : ''}>
                    <span class="v5-list-copy">
                      <span class="v5-list-title ${item.completed ? 'is-done' : ''}">${esc(item.title)}</span>
                      <span class="v5-list-sub">
                        <span class="v5-tag">${esc(CHECKLIST_CATEGORIES[item.category] || item.category || '通用')}</span>
                        ${item.due_date ? `<span>截止 ${esc(item.due_date)}</span>` : ''}
                      </span>
                    </span>
                  </label>
                  <button type="button" class="v5-btn v5-btn-subtle" data-v5-del-chk="${esc(item.id)}" aria-label="删除任务" ${hubState.projectsBusy ? 'disabled' : ''}>移除</button>
                </li>
              `).join('')}
            </ul>
          ` : '<p class="v5-empty">暂无自建投稿任务，可按格式排版、开源链接、伦理材料或审稿回复逐条记录。</p>'}
        </section>
      </div>
    ` : '';

    panel.innerHTML = `
      <div class="v5-head">
        <div class="v5-head-copy">
          <h2 id="v5-projects-heading">科研项目空间</h2>
          <p>按目标期刊或会议归档真实审稿会话与投稿前自建任务；纯本机 SQLite WAL 持久化，不生成虚拟论文。</p>
        </div>
        <div class="v5-head-actions">
          <span class="v5-pill is-accent">${esc(counts.active ?? 0)} 个活跃项目</span>
          <label class="v5-toggle-label">
            <input type="checkbox" id="v5-show-archived" ${hubState.showArchived ? 'checked' : ''}>
            <span>显示已归档 (${esc(counts.archived ?? 0)})</span>
          </label>
          <button type="button" class="v5-btn v5-btn-primary" id="v5-toggle-create">${hubState.showCreateForm ? '收起新建' : '+ 新建项目'}</button>
          <button type="button" class="v5-btn" id="v5-refresh-projects" ${hubState.projectsLoading ? 'disabled' : ''}>刷新</button>
        </div>
      </div>
      <div class="v5-body">
        ${createFormHtml}
        ${hubState.projectsError ? `<p class="v5-status is-error" role="alert">${esc(hubState.projectsError)}</p>` : ''}
        ${hubState.projectsStatus ? `<p class="v5-status" role="status" aria-live="polite">${esc(hubState.projectsStatus)}</p>` : ''}
        ${hubState.projectsLoading && !snap ? '<p class="v5-status">正在读取本机科研项目空间…</p>' : `${cardsHtml}${workspaceDetailHtml}`}
      </div>
    `;

    bindProjectsPanelEvents(panel, active);
  }

  function bindProjectsPanelEvents(panel, active) {
    panel.querySelector('#v5-toggle-create')?.addEventListener('click', () => {
      hubState.showCreateForm = !hubState.showCreateForm;
      hubState.confirmDeleteProjectId = '';
      renderProjectsPanel();
      if (hubState.showCreateForm) panel.querySelector('#v5-prj-name')?.focus();
    });

    panel.querySelector('#v5-cancel-create')?.addEventListener('click', () => {
      hubState.showCreateForm = false;
      renderProjectsPanel();
    });

    panel.querySelector('#v5-show-archived')?.addEventListener('change', event => {
      hubState.showArchived = Boolean(event.target.checked);
      renderProjectsPanel();
    });

    panel.querySelector('#v5-refresh-projects')?.addEventListener('click', () => {
      refreshProjects();
    });

    panel.querySelector('#v5-create-project-form')?.addEventListener('submit', event => {
      event.preventDefault();
      handleCreateProject(event.currentTarget);
    });

    panel.querySelectorAll('[data-v5-select-project]').forEach(card => {
      const select = () => {
        const pid = card.dataset.v5SelectProject;
        if (!pid || pid === hubState.activeProjectId) return;
        persistActiveProjectId(pid);
        hubState.confirmDeleteProjectId = '';
        renderProjectsPanel();
      };
      card.addEventListener('click', event => {
        if (event.target.closest('button, a, input, select')) return;
        select();
      });
      card.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
          if (event.target !== card) return;
          event.preventDefault();
          select();
        }
      });
    });

    const allProjects = Array.isArray(hubState.projectsSnapshot?.projects)
      ? hubState.projectsSnapshot.projects
      : [];
    const byProjectId = new Map(allProjects.map(p => [p.id, p]));

    panel.querySelectorAll('[data-v5-pin]').forEach(btn => {
      btn.addEventListener('click', event => {
        event.stopPropagation();
        const proj = byProjectId.get(btn.dataset.v5Pin);
        if (!proj) return;
        handleUpdateProject(
          proj.id,
          {pinned: !proj.pinned},
          proj.pinned ? `已取消置顶「${proj.name}」。` : `已置顶项目「${proj.name}」。`
        );
      });
    });

    panel.querySelectorAll('[data-v5-archive]').forEach(btn => {
      btn.addEventListener('click', event => {
        event.stopPropagation();
        const proj = byProjectId.get(btn.dataset.v5Archive);
        if (!proj) return;
        const nextStatus = proj.status === 'archived' ? 'active' : 'archived';
        handleUpdateProject(
          proj.id,
          {status: nextStatus},
          nextStatus === 'archived' ? `已归档项目「${proj.name}」。` : `已恢复项目「${proj.name}」为活跃状态。`
        );
      });
    });

    panel.querySelectorAll('[data-v5-delete-project]').forEach(btn => {
      btn.addEventListener('click', event => {
        event.stopPropagation();
        handleDeleteProject(btn.dataset.v5DeleteProject);
      });
    });

    panel.querySelector('#v5-link-selected-btn')?.addEventListener('click', () => {
      if (!active) return;
      const select = panel.querySelector('#v5-link-session-select');
      const roleSelect = panel.querySelector('#v5-link-role');
      const sid = String(select?.value || '').trim();
      const opt = select?.selectedOptions?.[0];
      const title = String(opt?.dataset?.title || '').trim();
      handleLinkSession(active.id, sid, title, String(roleSelect?.value || 'primary'));
    });

    panel.querySelector('#v5-link-current-btn')?.addEventListener('click', () => {
      if (!active) return;
      handleLinkCurrentWorkspace(active.id);
    });

    panel.querySelectorAll('[data-v5-unlink-session]').forEach(btn => {
      btn.addEventListener('click', () => {
        if (!active) return;
        handleUnlinkSession(active.id, btn.dataset.v5UnlinkSession);
      });
    });

    panel.querySelector('#v5-checklist-form')?.addEventListener('submit', event => {
      event.preventDefault();
      if (!active) return;
      const titleInput = panel.querySelector('#v5-chk-title');
      const catSelect = panel.querySelector('#v5-chk-category');
      const dueInput = panel.querySelector('#v5-chk-due');
      const title = String(titleInput?.value || '').trim();
      if (!title) return;
      handleChecklistAction(
        {
          action: 'add',
          project_id: active.id,
          title,
          category: String(catSelect?.value || 'general'),
          due_date: String(dueInput?.value || ''),
        },
        '已添加投稿前自建任务。'
      );
    });

    panel.querySelectorAll('[data-v5-toggle-chk]').forEach(box => {
      box.addEventListener('change', () => {
        handleChecklistAction(
          {action: 'toggle', item_id: box.dataset.v5ToggleChk, completed: Boolean(box.checked)},
          ''
        );
      });
    });

    panel.querySelectorAll('[data-v5-del-chk]').forEach(btn => {
      btn.addEventListener('click', () => {
        handleChecklistAction(
          {action: 'delete', item_id: btn.dataset.v5DelChk},
          '已移除该条自建任务。'
        );
      });
    });
  }

  // =========================================================================
  // Part B: 12-Dimension Pre-Submission Readiness Center (#overview-tab)
  // =========================================================================

  function ensureReadinessPanelMounted() {
    const existing = byId(READINESS_PANEL_ID);
    if (existing) return existing;
    const overviewTab = byId('overview-tab');
    if (!overviewTab) return null;

    injectScopedStyles();

    const panel = document.createElement('section');
    panel.id = READINESS_PANEL_ID;
    panel.className = 'panel v5-readiness-panel';
    panel.setAttribute('aria-labelledby', 'v5-readiness-heading');

    const overviewBody = byId('overview-body');
    if (overviewBody && overviewBody.parentNode === overviewTab) {
      overviewBody.insertAdjacentElement('afterend', panel);
    } else {
      overviewTab.appendChild(panel);
    }
    return panel;
  }

  function currentReadinessPayload() {
    if (typeof state === 'undefined' || !state) return null;
    const reviewObj = (!state.dirty && state.review) ? state.review : null;
    const doc = (reviewObj && reviewObj.input_snapshot) || state.input;
    if (!doc || typeof doc !== 'object' || !doc.manuscript) return null;
    return {
      document: doc,
      review: reviewObj,
      revision: state.revisionTrack || null,
    };
  }

  function readinessSignature(payload) {
    if (!payload) return '';
    const paras = Array.isArray(payload.document?.manuscript?.paragraphs)
      ? payload.document.manuscript.paragraphs
      : [];
    const firstId = paras[0]?.id || '';
    const lastId = paras[paras.length - 1]?.id || '';
    const revHash = payload.review?.integrity?.chain_head || payload.review?.input_hash || 'norev';
    const revVer = payload.review?.version ?? 0;
    const revFindings = Array.isArray(payload.review?.findings) ? payload.review.findings.length : 0;
    const refLen = Array.isArray(payload.document?.references) ? payload.document.references.length : 0;
    const hasRevision = payload.revision ? 1 : 0;
    return [
      payload.document?.manuscript?.title || '',
      paras.length,
      firstId,
      lastId,
      refLen,
      revHash,
      revVer,
      revFindings,
      hasRevision,
    ].join('|');
  }

  async function refreshReadiness(force = false) {
    ensureReadinessPanelMounted();
    const payload = currentReadinessPayload();
    if (!payload) {
      hubState.readinessData = null;
      hubState.readinessKey = '';
      hubState.readinessError = '';
      renderReadinessPanel();
      return null;
    }
    const sig = readinessSignature(payload);
    if (!force && hubState.readinessData && sig === hubState.readinessKey) {
      renderReadinessPanel();
      return hubState.readinessData;
    }

    const seq = ++hubState.readinessSeq;
    hubState.readinessLoading = true;
    hubState.readinessError = '';
    renderReadinessPanel();

    try {
      const data = await requestJson(API_READINESS, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify(payload),
      });
      if (seq !== hubState.readinessSeq) return null;
      hubState.readinessData = data;
      hubState.readinessKey = sig;
      hubState.readinessError = '';
      return data;
    } catch (error) {
      if (seq !== hubState.readinessSeq) return null;
      hubState.readinessError = error.status === 404
        ? '12 维就绪检查接口尚未接入服务（POST /api/submission-readiness 返回 404）。'
        : `就绪检查失败：${error.message}`;
      return null;
    } finally {
      if (seq === hubState.readinessSeq) {
        hubState.readinessLoading = false;
        renderReadinessPanel();
      }
    }
  }

  function scheduleReadinessRefresh() {
    clearTimeout(hubState.readinessTimer);
    hubState.readinessTimer = setTimeout(() => {
      const overviewTab = byId('overview-tab');
      if (overviewTab && !overviewTab.hidden) {
        refreshReadiness(false);
      } else {
        // Invalidate cached key so opening overview-tab triggers fresh analysis.
        hubState.readinessKey = '';
      }
    }, 180);
  }

  function exportReadinessMarkdown() {
    const data = hubState.readinessData;
    if (!data || !data.markdown_checklist) {
      notify('暂无可导出的投稿就绪清单，请先完成核查。');
      return;
    }
    const slug = String(data.manuscript_title || 'manuscript')
      .replace(/[\\/:*?"<>|\s]+/g, '_')
      .slice(0, 48) || 'manuscript';
    const filename = `lunheng-readiness-${slug}.md`;
    const blob = new Blob([data.markdown_checklist], {type: 'text/markdown; charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    notify(`已导出 ${filename}`);
  }

  function jumpToEvidenceAnchor(anchor, opener) {
    if (!anchor) return;
    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('review');
    }

    const pid = anchor.paragraph_id || (anchor.kind === 'paragraph' ? anchor.ref : '');
    let jumped = false;

    if (pid && typeof window.navigateEvidenceSource === 'function') {
      jumped = Boolean(window.navigateEvidenceSource({
        paragraphId: pid,
        quote: anchor.quote || undefined,
        origin: opener || document.body,
        originTab: 'overview',
        title: anchor.label || `§${pid}`,
        location: `12 维就绪检查 · ${anchor.label || pid}`,
        returnLabel: '返回质量总览 →',
      }));
    }

    if (!jumped && typeof findingSourceTarget === 'function') {
      const target = findingSourceTarget({
        kind: anchor.kind || (pid ? 'paragraph' : 'table'),
        ref: anchor.ref || pid || '',
        paragraph_id: pid || undefined,
      });
      if (target) {
        if (typeof focusFindingSource === 'function') {
          focusFindingSource(target, target.querySelector('.ref') || target);
        } else {
          target.scrollIntoView({behavior: 'smooth', block: 'center'});
        }
        jumped = true;
      }
    }

    if (!jumped && pid && typeof paragraphSourceTarget === 'function') {
      const block = paragraphSourceTarget(pid);
      if (block) {
        if (typeof emphasizeSourceBlock === 'function') emphasizeSourceBlock(block);
        block.scrollIntoView({behavior: 'smooth', block: 'center'});
        jumped = true;
      }
    }

    if (jumped) {
      notify(`已定位到稿件证据：${anchor.label || pid || anchor.ref}`);
    } else {
      notify(`当前原稿栏未找到定位目标（${anchor.ref || '无锚点'}）。`);
    }
  }

  function renderDimensionCard(dim) {
    const meta = STATUS_META[dim.status] || {label: dim.status, tone: 'neutral'};
    const anchors = Array.isArray(dim.evidence_anchors) ? dim.evidence_anchors : [];
    const anchorsHtml = anchors.length ? `
      <div class="v5-anchors" aria-label="证据锚点">
        ${anchors.map((anc, idx) => `
          <button type="button" class="v5-anchor-chip"
                  data-v5-dim-id="${esc(dim.id)}"
                  data-v5-anc-idx="${idx}"
                  title="${esc(anc.quote || anc.label || anc.ref)}">
            <span>↗</span><span>${esc(anc.label || anc.ref)}</span>
          </button>
        `).join('')}
      </div>
    ` : '';

    return `
      <article class="v5-dim-card is-${esc(dim.status)}">
        <div class="v5-dim-top">
          <div class="v5-dim-title-wrap">
            <h4 class="v5-dim-title">${esc(dim.title)}</h4>
            <span class="v5-dim-cat">${esc(dim.category_label || dim.category || '')}</span>
          </div>
          <span class="v5-pill is-${esc(meta.tone)}">${esc(meta.label)}</span>
        </div>
        <p class="v5-dim-detail">${esc(dim.detail)}</p>
        ${anchorsHtml}
        <p class="v5-dim-hint">建议：${esc(dim.action_hint)}</p>
      </article>
    `;
  }

  function renderReadinessPanel() {
    const panel = ensureReadinessPanelMounted();
    if (!panel) return;

    const data = hubState.readinessData;
    const summary = data?.summary;
    const findings = data?.finding_counts;
    const dims = Array.isArray(data?.dimensions) ? data.dimensions : [];
    const activeFilter = hubState.readinessFilter;

    let bodyHtml = '';
    if (hubState.readinessError) {
      bodyHtml = `<p class="v5-status is-error" role="alert">${esc(hubState.readinessError)}</p>`;
    } else if (hubState.readinessLoading && !data) {
      bodyHtml = '<p class="v5-status">正在对当前稿件执行 12 维本机确定性就绪核查（0 模型调用）…</p>';
    } else if (!data) {
      bodyHtml = '<p class="v5-empty">载入稿件并完成预审后，将自动展示 12 维投稿前就绪核查明细与可跳转证据锚点。</p>';
    } else {
      const filterButtons = [
        {key: 'all', label: `全部 (${summary.checked_total})`},
        {key: 'attention', label: `待修订 (${summary.attention_count})`},
        {key: 'missing_declaration', label: `未检出声明 (${summary.missing_declaration_count})`},
        {key: 'pass', label: `通过 (${summary.pass_count})`},
      ];
      if (summary.not_applicable_count > 0) {
        filterButtons.push({key: 'not_applicable', label: `不适用 (${summary.not_applicable_count})`});
      }

      const groupsToShow = activeFilter === 'all' ? GROUP_ORDER : [activeFilter];
      const groupedHtml = groupsToShow.map(statusKey => {
        const items = dims.filter(d => d.status === statusKey);
        if (!items.length) return '';
        const meta = STATUS_META[statusKey] || {label: statusKey, tone: 'neutral', groupTitle: statusKey};
        return `
          <section class="v5-group-section" aria-label="${esc(meta.label)}">
            <h3 class="v5-group-title">
              <span class="v5-pill is-${esc(meta.tone)}">${esc(meta.label)} · ${items.length}</span>
              <span>${esc(meta.groupTitle)}</span>
            </h3>
            <div class="v5-dim-grid">${items.map(renderDimensionCard).join('')}</div>
          </section>
        `;
      }).filter(Boolean).join('') || '<p class="v5-empty">当前筛选条件下暂无对应维度。</p>';

      bodyHtml = `
        <div class="v5-summary-strip" aria-label="12 维核查覆盖计数（无综合打分）">
          <div class="v5-metric-box">
            <span>已检维度</span>
            <strong>${esc(summary.checked_total)} / 12</strong>
            <small>适用 ${esc(summary.applicable_total)} 项${summary.not_applicable_count ? ` · 不适用 ${esc(summary.not_applicable_count)}` : ''}</small>
          </div>
          <div class="v5-metric-box is-success">
            <span>通过</span>
            <strong>${esc(summary.pass_count)} / ${esc(summary.applicable_total)}</strong>
            <small>已检出证据或规则通过</small>
          </div>
          <div class="v5-metric-box is-warning">
            <span>待修订</span>
            <strong>${esc(summary.attention_count)}</strong>
            <small>存在冲突或需核对缺口</small>
          </div>
          <div class="v5-metric-box is-info">
            <span>未检出声明</span>
            <strong>${esc(summary.missing_declaration_count)}</strong>
            <small>声明缺口不等于错误</small>
          </div>
        </div>
        <div class="v5-filter-bar">
          <div class="v5-filter-group" role="group" aria-label="按就绪状态筛选">
            ${filterButtons.map(btn => `
              <button type="button" class="v5-filter-btn ${activeFilter === btn.key ? 'is-active' : ''}"
                      data-v5-readiness-filter="${esc(btn.key)}"
                      aria-pressed="${activeFilter === btn.key ? 'true' : 'false'}">${esc(btn.label)}</button>
            `).join('')}
          </div>
          ${findings ? `<span class="v5-pill">Track A 工单：已确认 ${esc(findings.confirmed)} · 待核实 ${esc(findings.needs_verification)} · 已解决 ${esc(findings.resolved)}</span>` : ''}
        </div>
        ${groupedHtml}
        <p class="v5-honesty-banner">${esc(data.honesty_notice || '声明缺口提示不等于研究存在错误，仅用于投稿前自查补齐；不预测期刊录用结果。')}</p>
      `;
    }

    panel.innerHTML = `
      <div class="v5-head">
        <div class="v5-head-copy">
          <h2 id="v5-readiness-heading">投稿前 12 维智能就绪检查中心</h2>
          <p>纯本机确定性核查当前稿件正文、表格、引文与 Track A 规则结果（0 模型调用，不生成论文综合分）。</p>
        </div>
        <div class="v5-head-actions">
          <button type="button" class="v5-btn" id="v5-readiness-refresh" ${hubState.readinessLoading ? 'disabled' : ''}>重新核查</button>
          <button type="button" class="v5-btn v5-btn-primary" id="v5-readiness-export" ${!data?.markdown_checklist ? 'disabled' : ''}>导出投稿就绪清单 (.md)</button>
        </div>
      </div>
      <div class="v5-body">${bodyHtml}</div>
    `;

    panel.querySelector('#v5-readiness-refresh')?.addEventListener('click', () => {
      refreshReadiness(true);
    });
    panel.querySelector('#v5-readiness-export')?.addEventListener('click', () => {
      exportReadinessMarkdown();
    });
    panel.querySelectorAll('[data-v5-readiness-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        hubState.readinessFilter = btn.dataset.v5ReadinessFilter || 'all';
        renderReadinessPanel();
      });
    });

    const dimById = new Map(dims.map(d => [d.id, d]));
    panel.querySelectorAll('[data-v5-dim-id]').forEach(chip => {
      chip.addEventListener('click', () => {
        const dim = dimById.get(chip.dataset.v5DimId);
        const idx = Number(chip.dataset.v5AncIdx);
        const anchor = dim?.evidence_anchors?.[idx];
        if (anchor) jumpToEvidenceAnchor(anchor, chip);
      });
    });
  }

  // =========================================================================
  // Lifecycle & Observers
  // =========================================================================

  function observeTabsAndState() {
    const historyTab = byId('history-tab');
    const overviewTab = byId('overview-tab');

    if (historyTab) {
      if (!historyTab.hidden) refreshProjects();
      if (typeof MutationObserver === 'function') {
        const obsHistory = new MutationObserver(() => {
          if (!historyTab.hidden) {
            ensureProjectsPanelMounted();
            refreshProjects();
          }
        });
        obsHistory.observe(historyTab, {attributes: true, attributeFilter: ['hidden']});
      }
    }

    if (overviewTab) {
      if (!overviewTab.hidden) refreshReadiness(false);
      if (typeof MutationObserver === 'function') {
        const obsOverview = new MutationObserver(() => {
          if (!overviewTab.hidden) {
            ensureReadinessPanelMounted();
            refreshReadiness(false);
          }
        });
        obsOverview.observe(overviewTab, {attributes: true, attributeFilter: ['hidden']});
      }
    }

    window.addEventListener('lunheng:state', () => {
      scheduleReadinessRefresh();
      if (historyTab && !historyTab.hidden) {
        renderProjectsPanel();
      }
    });

    if (typeof BroadcastChannel === 'function') {
      try {
        const ch = new BroadcastChannel('lunheng-saved-sessions');
        ch.addEventListener('message', event => {
          if (event.data === 'changed' && historyTab && !historyTab.hidden) {
            refreshProjects();
          }
        });
      } catch (_) {
        // Ignore BroadcastChannel restriction in isolated environments.
      }
    }

    byId('save-session')?.addEventListener('click', () => {
      setTimeout(() => {
        if (historyTab && !historyTab.hidden) refreshProjects();
      }, 650);
    });
  }

  function init() {
    ensureProjectsPanelMounted();
    ensureReadinessPanelMounted();
    observeTabsAndState();
  }

  window.lunhengProjectsHub = {
    refreshProjects,
    refreshReadiness,
    getActiveProject,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
