'use strict';
(() => {
  const STYLE_ID = 'lh-v5-consistency-styles';
  const PANEL_ID = 'v5-consistency-panel';
  const API_ENDPOINT = '/api/consistency-network';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const IMPACT_LABELS = Object.freeze({high: '高影响', medium: '中影响', low: '低影响'});
  const SEVERITY_LABELS = Object.freeze({high: '高风险', medium: '中风险', low: '低风险'});
  const FINDING_STATUS_LABELS = Object.freeze({
    confirmed: '已确认',
    unverified: '待核实',
    resolved: '已解决',
    clear: '已通过',
  });
  const EVIDENCE_STATUS_LABELS = Object.freeze({
    conflict_detected: '冲突',
    needs_verification: '待核实',
    verified_by_rule: '规则核验',
    candidate_unverified: '候选未核',
  });
  const CLAIM_TYPE_LABELS = Object.freeze({
    quantitative: '数值主张',
    methodological: '方法与划分',
    scope: '范围与外推',
    citation: '引文支撑',
  });
  const PROVENANCE_LABELS = Object.freeze({
    deterministic_fact: '确定性事实',
    heuristic_extraction: '结构启发式',
  });
  const EDGE_TYPE_LABELS = Object.freeze({
    finding_anchor: '工单锚点',
    shared_paragraph: '同段归属',
    shared_table: '表格交叉引用',
    shared_metric: '同指标账本',
  });
  const FIGTAB_STATUS_LABELS = Object.freeze({
    consistent: '编号一致',
    unreferenced_items: '存在未引用图表',
    dangling_reference: '发现悬空引用',
    empty: '未检出图表',
  });

  const viewState = {
    mounted: false,
    loading: false,
    error: '',
    data: null,
    lastKey: '',
    inFlightKey: '',
    inFlightPromise: null,
    debounceTimer: null,
    requestSeq: 0,
    activeTab: 'impact', // 'impact' | 'claims' | 'figtab' | 'repro'
    selectedFindingId: null,
    claimFilter: 'all', // 'all' | 'conflict_detected' | 'needs_verification' | 'verified_by_rule'
    claimSearch: '',
  };

  function getWorkspaceState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function activeDocument() {
    const st = getWorkspaceState();
    return st.review?.input_snapshot || st.input || null;
  }

  function jsonEncode(obj) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(obj);
    }
    return JSON.stringify(obj);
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
    notify._t = setTimeout(() => { el.hidden = true; }, 3200);
  }

  function truncate(text, max = 64) {
    const s = String(text ?? '').replace(/\s+/g, ' ').trim();
    return s.length > max ? s.slice(0, max - 1) + '…' : s;
  }

  function computeStateKey() {
    const st = getWorkspaceState();
    const doc = activeDocument();
    if (!doc) return '';
    const head = st.review?.integrity?.chain_head || st.review?.input_hash || '';
    const title = doc.manuscript?.title || '';
    const count = Array.isArray(doc.manuscript?.paragraphs) ? doc.manuscript.paragraphs.length : 0;
    const revHash = st.revisionTrack?.report?.report_hash || '';
    const dirty = st.dirty ? '1' : '0';
    return `${head}|${title}|${count}|${revHash}|${dirty}`;
  }

  /* =========================================================================
   * Scoped Token-Only Stylesheet
   * - Strictly tokens.css variables (Light & Dark)
   * - Zero border-left / border-inline-start
   * - Zero font-weight > 600
   * - Zero hardcoded hex / rgb colors
   * - 320px viewport safe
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
        margin: var(--space-5) 0 var(--space-4);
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
      #${PANEL_ID} strong,
      #${PANEL_ID} b,
      #${PANEL_ID} h2,
      #${PANEL_ID} h3,
      #${PANEL_ID} h4,
      #${PANEL_ID} th {
        font-weight: 600;
      }
      #${PANEL_ID} .cn-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-4) var(--space-5) var(--space-3);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }
      #${PANEL_ID} .cn-head-copy {
        min-width: 0;
        flex: 1 1 240px;
      }
      #${PANEL_ID} .cn-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: var(--space-1);
        font-size: 12px;
        font-weight: 500;
        color: var(--accent);
        background: var(--accent-soft);
        padding: 2px 8px;
        border-radius: var(--radius-s);
        margin-bottom: var(--space-1);
      }
      #${PANEL_ID} .cn-head-copy h2 {
        margin: 0 0 var(--space-1);
        font-family: var(--font-display);
        font-size: 18px;
        line-height: 1.35;
        color: var(--text);
      }
      #${PANEL_ID} .cn-head-copy p {
        margin: 0;
        font-size: 13px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      #${PANEL_ID} .cn-head-actions {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-btn {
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
        font: 500 13px/1.3 var(--font-body);
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .cn-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--control-border);
      }
      #${PANEL_ID} .cn-btn:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .cn-btn:disabled {
        opacity: 0.55;
        cursor: not-allowed;
      }
      #${PANEL_ID} .cn-btn-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }
      #${PANEL_ID} .cn-btn-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
      }
      #${PANEL_ID} .cn-btn-link {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 3px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--accent);
        font: 500 12px/1.3 var(--font-mono);
        cursor: pointer;
        max-width: 100%;
      }
      #${PANEL_ID} .cn-btn-link:hover {
        background: var(--accent-soft);
        border-color: var(--accent);
      }
      #${PANEL_ID} .cn-btn-link:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .cn-pill {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 8px;
        border-radius: var(--radius-s);
        font-size: 12px;
        font-weight: 500;
        line-height: 1.4;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        white-space: nowrap;
      }
      #${PANEL_ID} .cn-pill.tone-danger {
        background: var(--danger-soft);
        color: var(--danger);
        border-color: var(--danger);
      }
      #${PANEL_ID} .cn-pill.tone-warning {
        background: var(--warning-soft);
        color: var(--warning);
        border-color: var(--warning);
      }
      #${PANEL_ID} .cn-pill.tone-success {
        background: var(--success-soft);
        color: var(--success);
        border-color: var(--success);
      }
      #${PANEL_ID} .cn-pill.tone-info {
        background: var(--info-soft);
        color: var(--info);
        border-color: var(--info);
      }
      #${PANEL_ID} .cn-pill.tone-accent {
        background: var(--accent-soft);
        color: var(--accent);
        border-color: var(--accent);
      }
      #${PANEL_ID} .cn-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }
      #${PANEL_ID} .cn-kpi-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
        gap: var(--space-3);
      }
      #${PANEL_ID} .cn-kpi {
        background: var(--surface-subtle);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        padding: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .cn-kpi-label {
        display: block;
        font-size: 12px;
        color: var(--text-muted);
        margin-bottom: var(--space-1);
      }
      #${PANEL_ID} .cn-kpi-value {
        display: block;
        font-size: 20px;
        font-weight: 600;
        line-height: 1.25;
        color: var(--text);
        font-variant-numeric: tabular-nums;
      }
      #${PANEL_ID} .cn-kpi-sub {
        display: block;
        font-size: 12px;
        color: var(--text-secondary);
        margin-top: 2px;
      }
      #${PANEL_ID} .cn-honesty {
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
      }
      #${PANEL_ID} .cn-sections-bar {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-sec-chip {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12px;
        color: var(--text-secondary);
      }
      #${PANEL_ID} .cn-sec-chip.has-finding {
        border-color: var(--warning);
        background: var(--warning-soft);
        color: var(--warning);
      }
      #${PANEL_ID} .cn-tabs {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        border-bottom: 1px solid var(--border);
        padding-bottom: var(--space-3);
      }
      #${PANEL_ID} .cn-tab {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 7px 14px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 500 13px/1.3 var(--font-body);
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .cn-tab:hover {
        background: var(--surface-hover);
        color: var(--text);
      }
      #${PANEL_ID} .cn-tab[aria-selected="true"] {
        background: var(--accent-soft);
        border-color: var(--accent);
        color: var(--accent);
        font-weight: 600;
      }
      #${PANEL_ID} .cn-tab:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .cn-tab-count {
        font-family: var(--font-mono);
        font-size: 11.5px;
        padding: 1px 6px;
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text-muted);
      }
      #${PANEL_ID} .cn-tab[aria-selected="true"] .cn-tab-count {
        background: var(--accent);
        color: var(--on-accent);
      }
      /* Tab 1: Impact Blast Radius */
      #${PANEL_ID} .cn-impact-layout {
        display: grid;
        grid-template-columns: minmax(220px, 290px) minmax(0, 1fr);
        gap: var(--space-4);
        align-items: start;
      }
      @media (max-width: 820px) {
        #${PANEL_ID} .cn-impact-layout {
          grid-template-columns: minmax(0, 1fr);
        }
      }
      #${PANEL_ID} .cn-finding-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }
      #${PANEL_ID} .cn-finding-item {
        width: 100%;
        text-align: left;
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        color: var(--text);
        cursor: pointer;
        display: flex;
        flex-direction: column;
        gap: 6px;
        transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .cn-finding-item:hover {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }
      #${PANEL_ID} .cn-finding-item.is-selected {
        background: var(--accent-soft);
        border-color: var(--accent);
      }
      #${PANEL_ID} .cn-finding-item:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .cn-finding-item-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-finding-item-title {
        font-size: 13px;
        font-weight: 600;
        line-height: 1.35;
        color: var(--text);
        word-break: break-word;
      }
      #${PANEL_ID} .cn-finding-item-meta {
        font-size: 11.5px;
        color: var(--text-muted);
        font-family: var(--font-mono);
        word-break: break-all;
      }
      #${PANEL_ID} .cn-svg-wrap {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        overflow-x: auto;
        min-width: 0;
        max-width: 100%;
      }
      #${PANEL_ID} .cn-svg {
        display: block;
        width: 100%;
        min-width: 620px;
        height: auto;
      }
      #${PANEL_ID} .cn-svg-col-head {
        fill: var(--text-muted);
        font-size: 12px;
        font-weight: 600;
        font-family: var(--font-body);
        text-anchor: middle;
      }
      #${PANEL_ID} .cn-edge {
        fill: none;
        stroke: var(--border-strong);
        stroke-width: 1.5;
        opacity: 0.45;
        transition: opacity var(--dur-fast) var(--ease), stroke var(--dur-fast) var(--ease), stroke-width var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .cn-edge.is-dim {
        opacity: 0.14;
      }
      #${PANEL_ID} .cn-edge.is-active {
        stroke: var(--accent);
        stroke-width: 2.4;
        opacity: 1;
      }
      #${PANEL_ID} .cn-edge.is-active.edge-conflict {
        stroke: var(--danger);
      }
      #${PANEL_ID} .cn-node {
        cursor: pointer;
        transition: opacity var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .cn-node.is-dim {
        opacity: 0.34;
      }
      #${PANEL_ID} .cn-node rect {
        fill: var(--surface);
        stroke: var(--border-strong);
        stroke-width: 1.25;
      }
      #${PANEL_ID} .cn-node.kind-finding.sev-high rect {
        fill: var(--danger-soft);
        stroke: var(--danger);
      }
      #${PANEL_ID} .cn-node.kind-finding.sev-medium rect {
        fill: var(--warning-soft);
        stroke: var(--warning);
      }
      #${PANEL_ID} .cn-node.kind-table rect {
        fill: var(--info-soft);
        stroke: var(--info);
      }
      #${PANEL_ID} .cn-node.kind-claim.st-conflict rect {
        fill: var(--danger-soft);
        stroke: var(--danger);
      }
      #${PANEL_ID} .cn-node.kind-section rect {
        fill: var(--accent-soft);
        stroke: var(--accent);
      }
      #${PANEL_ID} .cn-node.is-selected rect {
        stroke-width: 2.5;
      }
      #${PANEL_ID} .cn-node-title {
        fill: var(--text);
        font-size: 12px;
        font-weight: 600;
        font-family: var(--font-body);
      }
      #${PANEL_ID} .cn-node-sub {
        fill: var(--text-secondary);
        font-size: 10.5px;
        font-family: var(--font-mono);
      }
      #${PANEL_ID} .cn-impact-detail {
        margin-top: var(--space-3);
        padding: var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
      }
      #${PANEL_ID} .cn-impact-detail-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-impact-detail h3 {
        margin: 0 0 4px;
        font-size: 15px;
        color: var(--text);
      }
      #${PANEL_ID} .cn-impact-detail p {
        margin: 0;
        font-size: 13px;
        color: var(--text-secondary);
        line-height: 1.5;
      }
      #${PANEL_ID} .cn-impact-cols {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: var(--space-3);
      }
      #${PANEL_ID} .cn-impact-box {
        padding: var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        min-width: 0;
      }
      #${PANEL_ID} .cn-impact-box h4 {
        margin: 0 0 var(--space-2);
        font-size: 12.5px;
        color: var(--text-muted);
      }
      #${PANEL_ID} .cn-path-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      #${PANEL_ID} .cn-path-list li {
        font-size: 12.5px;
        color: var(--text-secondary);
        padding: 6px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      /* Tab 2: Claim Matrix */
      #${PANEL_ID} .cn-toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-filter-group {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-filter-btn {
        padding: 5px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 500 12.5px/1.3 var(--font-body);
        cursor: pointer;
      }
      #${PANEL_ID} .cn-filter-btn[aria-pressed="true"] {
        background: var(--accent-soft);
        border-color: var(--accent);
        color: var(--accent);
        font-weight: 600;
      }
      #${PANEL_ID} .cn-search-input {
        min-width: 180px;
        flex: 0 1 260px;
        max-width: 100%;
        padding: 6px 10px;
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 13px/1.3 var(--font-body);
      }
      #${PANEL_ID} .cn-table-wrap {
        width: 100%;
        overflow-x: auto;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
      }
      #${PANEL_ID} .cn-table {
        width: 100%;
        min-width: 640px;
        border-collapse: collapse;
        font-size: 13px;
      }
      #${PANEL_ID} .cn-table th,
      #${PANEL_ID} .cn-table td {
        text-align: left;
        vertical-align: top;
        padding: 10px 12px;
        border-bottom: 1px solid var(--border);
      }
      #${PANEL_ID} .cn-table th {
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 12px;
      }
      #${PANEL_ID} .cn-table tr:last-child td {
        border-bottom: none;
      }
      #${PANEL_ID} .cn-claim-quote {
        margin: 0 0 6px;
        line-height: 1.5;
        color: var(--text);
        word-break: break-word;
      }
      #${PANEL_ID} .cn-inline-chips {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        margin-top: 4px;
      }
      #${PANEL_ID} .cn-mono {
        font-family: var(--font-mono);
        font-size: 11.5px;
        color: var(--text-muted);
      }
      /* Tab 3: Fig/Table Audit */
      #${PANEL_ID} .cn-audit-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
        gap: var(--space-3);
      }
      #${PANEL_ID} .cn-card {
        padding: var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }
      #${PANEL_ID} .cn-card h3 {
        margin: 0;
        font-size: 14px;
        color: var(--text);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      #${PANEL_ID} .cn-item-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      #${PANEL_ID} .cn-item-list li {
        padding: 8px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12.5px;
        line-height: 1.45;
        color: var(--text-secondary);
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      /* Tab 4: Reproducibility */
      #${PANEL_ID} .cn-repro-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
        gap: var(--space-3);
      }
      #${PANEL_ID} .cn-repro-card {
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-width: 0;
      }
      #${PANEL_ID} .cn-repro-card.is-detected {
        background: var(--surface);
      }
      #${PANEL_ID} .cn-repro-card.is-absent {
        background: var(--surface-subtle);
      }
      #${PANEL_ID} .cn-repro-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      #${PANEL_ID} .cn-repro-excerpt {
        margin: 0;
        padding: 6px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        word-break: break-word;
      }
      #${PANEL_ID} .cn-empty {
        padding: var(--space-6) var(--space-4);
        text-align: center;
        color: var(--text-secondary);
        font-size: 13.5px;
        background: var(--surface-subtle);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
      }
      @media (max-width: 480px) {
        #${PANEL_ID} .cn-head,
        #${PANEL_ID} .cn-body {
          padding-left: var(--space-3);
          padding-right: var(--space-3);
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Navigation & Action Helpers
   * ========================================================================= */
  function jumpToParagraph(paragraphId) {
    if (!paragraphId) return;
    const st = getWorkspaceState();
    if (st.locked) {
      notify('当前任务正在处理，请稍后再定位原稿。');
      return;
    }
    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('review');
    } else if (typeof showTab === 'function') {
      showTab('review');
    }
    const target = typeof paragraphSourceTarget === 'function'
      ? paragraphSourceTarget(paragraphId)
      : (byId('src-' + paragraphId) || byId('source-paragraph:' + paragraphId));
    if (!target) {
      notify(`未在当前原稿视图中找到段落 ${paragraphId}。`);
      return;
    }
    if (typeof focusFindingSource === 'function') {
      focusFindingSource(target);
    } else {
      target.scrollIntoView({behavior: 'smooth', block: 'center'});
    }
  }

  function openSandboxForFinding(findingId) {
    if (window.lunhengPatchStudio && typeof window.lunhengPatchStudio.open === 'function') {
      window.lunhengPatchStudio.open(findingId || null);
      return;
    }
    notify('沙盒试修组件尚未载入，请先切换到“证据预审”查看修订入口。');
  }

  function revealFindingTicket(findingId) {
    if (!findingId) return;
    if (typeof window.lunhengRevealFinding === 'function') {
      window.lunhengRevealFinding(findingId);
      return;
    }
    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('review');
    }
  }

  /* =========================================================================
   * API Fetch
   * ========================================================================= */
  async function postConsistencyNetwork(payload) {
    if (typeof api === 'function') {
      return api(API_ENDPOINT, payload);
    }
    const resp = await fetch(API_ENDPOINT, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(payload),
    });
    const text = await resp.text();
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch (_) {
      throw new Error('服务未返回有效 JSON。');
    }
    if (!resp.ok) {
      throw new Error(parsed?.error || `请求失败（HTTP ${resp.status}）`);
    }
    return parsed;
  }

  async function refresh(force = false) {
    ensureMounted();
    const doc = activeDocument();
    if (!doc) {
      viewState.data = null;
      viewState.error = '';
      viewState.loading = false;
      viewState.lastKey = '';
      render();
      return null;
    }

    const key = computeStateKey();
    if (!force && key && key === viewState.lastKey && viewState.data) {
      render();
      return viewState.data;
    }
    if (!force && key && key === viewState.inFlightKey && viewState.inFlightPromise) {
      return viewState.inFlightPromise;
    }

    const seq = ++viewState.requestSeq;
    viewState.loading = true;
    viewState.error = '';
    viewState.inFlightKey = key;
    render();

    const st = getWorkspaceState();
    const payload = {
      document: doc,
      review: st.review || null,
      revision: st.revisionTrack?.report || null,
    };

    const p = (async () => {
      try {
        const result = await postConsistencyNetwork(payload);
        if (seq !== viewState.requestSeq) return null;
        viewState.data = result;
        viewState.lastKey = key;
        viewState.loading = false;
        viewState.error = '';

        const ordered = result?.impact_network?.ordered_finding_ids || [];
        if (!viewState.selectedFindingId || !ordered.includes(viewState.selectedFindingId)) {
          viewState.selectedFindingId = ordered[0] || null;
        }
        render();
        return result;
      } catch (err) {
        if (seq !== viewState.requestSeq) return null;
        viewState.loading = false;
        viewState.error = err?.message || '科研一致性网络计算失败。';
        render();
        return null;
      } finally {
        if (seq === viewState.requestSeq) {
          viewState.inFlightKey = '';
          viewState.inFlightPromise = null;
        }
      }
    })();
    viewState.inFlightPromise = p;
    return p;
  }

  function selectFindingImpact(findingId) {
    if (!findingId) return;
    viewState.activeTab = 'impact';
    viewState.selectedFindingId = findingId;
    render();
    const panel = byId(PANEL_ID);
    if (panel) {
      panel.scrollIntoView({
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: 'nearest',
      });
    }
  }

  /* =========================================================================
   * Sub-view 1: Interactive Blast Radius SVG & Detail
   * ========================================================================= */
  function renderImpactView(data) {
    const net = data.impact_network || {};
    const orderedIds = Array.isArray(net.ordered_finding_ids) ? net.ordered_finding_ids : [];
    const blastMap = net.blast_radius || {};
    const nodes = Array.isArray(net.nodes) ? net.nodes : [];
    const edges = Array.isArray(net.edges) ? net.edges : [];

    if (!orderedIds.length) {
      return '<div class="cn-empty">当前审查未产生规则工单，尚无风险传播链可绘制。</div>';
    }

    const selectedFid = (viewState.selectedFindingId && blastMap[viewState.selectedFindingId])
      ? viewState.selectedFindingId
      : orderedIds[0];
    const selectedBr = blastMap[selectedFid] || null;

    // Collect highlighted node & edge sets for the selected finding
    const activeNodes = new Set();
    const activeEdges = new Set();
    if (selectedBr) {
      const rootNode = `finding:${selectedFid}`;
      activeNodes.add(rootNode);
      for (const path of (selectedBr.propagation_paths || [])) {
        const pNodes = Array.isArray(path.nodes) ? path.nodes : [];
        pNodes.forEach(nid => activeNodes.add(nid));
        for (let i = 0; i < pNodes.length - 1; i++) {
          activeEdges.add(`${pNodes[i]}->${pNodes[i + 1]}`);
        }
      }
    }

    // Build concise 3-column SVG layout: Findings | Tables & Claims | Sections
    const findingNodes = orderedIds
      .map(fid => nodes.find(n => n.id === `finding:${fid}`))
      .filter(Boolean);

    // Show mid-column items connected to ANY finding (prioritizing active finding's items)
    const connectedMidIds = new Set();
    for (const e of edges) {
      if (e.source.startsWith('finding:') && (e.target.startsWith('table:') || e.target.startsWith('claim:'))) {
        connectedMidIds.add(e.target);
      }
      if ((e.source.startsWith('table:') || e.source.startsWith('claim:')) &&
          (e.target.startsWith('table:') || e.target.startsWith('claim:')) &&
          (activeNodes.has(e.source) || activeNodes.has(e.target))) {
        connectedMidIds.add(e.source);
        connectedMidIds.add(e.target);
      }
    }
    const midNodesAll = nodes.filter(n => connectedMidIds.has(n.id));
    // Sort active mid nodes to top, cap display at 12 for crisp SVG legibility
    midNodesAll.sort((a, b) => {
      const aAct = activeNodes.has(a.id) ? 0 : 1;
      const bAct = activeNodes.has(b.id) ? 0 : 1;
      if (aAct !== bAct) return aAct - bAct;
      const kOrder = {table: 0, claim: 1};
      return (kOrder[a.kind] ?? 2) - (kOrder[b.kind] ?? 2);
    });
    const midNodes = midNodesAll.slice(0, 12);

    const secNodes = nodes.filter(n => n.kind === 'section');

    const W = 780;
    const rowStep = 56;
    const topPad = 46;
    const maxRows = Math.max(findingNodes.length, midNodes.length, secNodes.length, 1);
    const H = Math.max(250, topPad + maxRows * rowStep + 22);
    const colX = {f: 126, m: 390, s: 654};
    const boxW = {f: 212, m: 224, s: 184};
    const boxH = 42;

    const yPos = (idx, total) => {
      if (total <= 1) return topPad + (H - topPad - 22) / 2;
      const span = H - topPad - 36;
      return topPad + 16 + idx * (span / Math.max(total - 1, 1));
    };

    const pos = new Map();
    findingNodes.forEach((n, i) => pos.set(n.id, {x: colX.f, y: yPos(i, findingNodes.length), w: boxW.f}));
    midNodes.forEach((n, i) => pos.set(n.id, {x: colX.m, y: yPos(i, midNodes.length), w: boxW.m}));
    secNodes.forEach((n, i) => pos.set(n.id, {x: colX.s, y: yPos(i, secNodes.length), w: boxW.s}));

    const svgEdges = [];
    for (const e of edges) {
      const p1 = pos.get(e.source);
      const p2 = pos.get(e.target);
      if (!p1 || !p2) continue;
      // Only render left-to-right or mid-to-mid traceable edges
      const isAct = activeEdges.has(`${e.source}->${e.target}`) ||
        (activeNodes.has(e.source) && activeNodes.has(e.target));
      const cls = [
        'cn-edge',
        selectedBr ? (isAct ? 'is-active' : 'is-dim') : '',
        selectedBr?.impact_level === 'high' && isAct ? 'edge-conflict' : '',
      ].filter(Boolean).join(' ');

      let d;
      if (p1.x === p2.x) {
        const xRight = p1.x + p1.w / 2;
        const arc = 26;
        d = `M${xRight} ${p1.y} C${xRight + arc} ${p1.y} ${xRight + arc} ${p2.y} ${xRight} ${p2.y}`;
      } else {
        const sx = p1.x < p2.x ? p1.x + p1.w / 2 : p1.x - p1.w / 2;
        const tx = p1.x < p2.x ? p2.x - p2.w / 2 : p2.x + p2.w / 2;
        const mx = (sx + tx) / 2;
        d = `M${sx} ${p1.y} C${mx} ${p1.y} ${mx} ${p2.y} ${tx} ${p2.y}`;
      }
      svgEdges.push(
        `<path class="${cls}" d="${d}"><title>${esc(EDGE_TYPE_LABELS[e.edge_type] || e.edge_type)}：${esc(e.reason)}</title></path>`
      );
    }

    const renderNodeSvg = (n) => {
      const p = pos.get(n.id);
      if (!p) return '';
      const isSel = n.kind === 'finding' && n.finding_id === selectedFid;
      const isDim = Boolean(selectedBr) && !activeNodes.has(n.id);
      const toneCls = [
        'cn-node',
        `kind-${n.kind}`,
        n.severity ? `sev-${n.severity}` : '',
        n.evidence_status === 'conflict_detected' ? 'st-conflict' : '',
        isSel ? 'is-selected' : '',
        isDim ? 'is-dim' : '',
      ].filter(Boolean).join(' ');

      let title = '';
      let sub = '';
      let attrs = '';
      if (n.kind === 'finding') {
        title = truncate(n.label, 16);
        sub = `${SEVERITY_LABELS[n.severity] || n.severity} · ${FINDING_STATUS_LABELS[n.status] || n.status}`;
        attrs = `data-cn-select-finding="${esc(n.finding_id)}"`;
      } else if (n.kind === 'table') {
        title = truncate(n.label, 18);
        sub = truncate(n.source_locator?.label || n.paragraph_id, 24);
        attrs = `data-cn-jump="${esc(n.paragraph_id)}"`;
      } else if (n.kind === 'claim') {
        title = truncate(`${n.claim_id} · ${n.paragraph_id}`, 18);
        sub = truncate(n.claim_text || '', 22);
        attrs = `data-cn-jump="${esc(n.paragraph_id)}"`;
      } else {
        title = truncate(n.label, 14);
        sub = `${n.paragraph_count} 段 · ${n.finding_count} 工单`;
        attrs = '';
      }

      return `<g class="${toneCls}" ${attrs} tabindex="0" role="button" aria-label="${esc(n.label)}">
        <title>${esc(n.label)}${n.claim_text ? ' — ' + esc(n.claim_text) : ''}</title>
        <rect x="${p.x - p.w / 2}" y="${p.y - boxH / 2}" width="${p.w}" height="${boxH}" rx="8"></rect>
        <text class="cn-node-title" x="${p.x - p.w / 2 + 10}" y="${p.y - 3}">${esc(title)}</text>
        <text class="cn-node-sub" x="${p.x - p.w / 2 + 10}" y="${p.y + 12}">${esc(sub)}</text>
      </g>`;
    };

    const findingListHtml = orderedIds.map(fid => {
      const br = blastMap[fid];
      if (!br) return '';
      const isSel = fid === selectedFid;
      const lvlTone = br.impact_level === 'high' ? 'tone-danger' : (br.impact_level === 'medium' ? 'tone-warning' : '');
      return `<button type="button" class="cn-finding-item ${isSel ? 'is-selected' : ''}" data-cn-select-finding="${esc(fid)}" aria-pressed="${String(isSel)}">
        <div class="cn-finding-item-top">
          <span class="cn-pill ${lvlTone}">${esc(IMPACT_LABELS[br.impact_level] || br.impact_level)}</span>
          <span class="cn-pill">${esc(FINDING_STATUS_LABELS[br.status] || br.status)}</span>
        </div>
        <div class="cn-finding-item-title">${esc(br.title)}</div>
        <div class="cn-finding-item-meta">${esc(fid)}</div>
        <div class="cn-mono">牵连：${br.affected_sections.length} 章节 · ${br.affected_tables.length} 表 · ${br.affected_claim_ids.length} 主张</div>
      </button>`;
    }).join('');

    const claimById = new Map((data.claim_matrix || []).map(c => [c.claim_id, c]));
    let detailHtml = '';
    if (selectedBr) {
      const lvlTone = selectedBr.impact_level === 'high' ? 'tone-danger' : (selectedBr.impact_level === 'medium' ? 'tone-warning' : '');
      const jumpPid = selectedBr.sandbox_target?.paragraph_id || selectedBr.direct_paragraph_ids?.[0] || '';
      const secHtml = selectedBr.affected_sections.length
        ? selectedBr.affected_sections.map(s => `<span class="cn-pill tone-accent">${esc(s.label)}</span>`).join('')
        : '<span class="cn-mono">未直接牵连正文特定章节</span>';
      const tblHtml = selectedBr.affected_tables.length
        ? selectedBr.affected_tables.map(t => `<div class="cn-inline-chips">
            <button type="button" class="cn-btn-link" data-cn-jump="${esc(t.paragraph_id)}">${esc(t.table_id)} (${esc(t.paragraph_id)}) ↗</button>
            <span class="cn-mono">${esc(t.source_locator?.label || t.source_path || '')}</span>
          </div>`).join('')
        : '<span class="cn-mono">未直接牵连表格</span>';
      const clmHtml = selectedBr.affected_claim_ids.length
        ? selectedBr.affected_claim_ids.slice(0, 6).map(cid => {
            const c = claimById.get(cid);
            return `<div class="cn-inline-chips">
              <button type="button" class="cn-btn-link" data-cn-jump="${esc(c?.paragraph_id || '')}">${esc(cid)} · ${esc(c?.paragraph_id || '')} ↗</button>
              <span class="cn-mono">${esc(truncate(c?.claim_text || '', 48))}</span>
            </div>`;
          }).join('')
        : '<span class="cn-mono">无直接关联正文主张</span>';
      const pathsHtml = (selectedBr.propagation_paths || []).length
        ? `<ol class="cn-path-list">${selectedBr.propagation_paths.slice(0, 8).map(p => `<li>
            <span class="cn-pill tone-info">${esc((p.edge_types || []).map(et => EDGE_TYPE_LABELS[et] || et).join(' → '))}</span>
            <span>${esc(p.summary)}</span>
          </li>`).join('')}</ol>`
        : '<p class="cn-mono">当前工单未展开跨段落传播路径（例如缺少外部实验 CSV 记录）。</p>';

      detailHtml = `<div class="cn-impact-detail">
        <div class="cn-impact-detail-head">
          <div>
            <div class="cn-inline-chips" style="margin-bottom:6px">
              <span class="cn-pill ${lvlTone}">${esc(IMPACT_LABELS[selectedBr.impact_level] || selectedBr.impact_level)}</span>
              <span class="cn-pill">${esc(selectedBr.finding_id)}</span>
            </div>
            <h3>如果我修改此项，哪些章节、表格和结论会受牵连？</h3>
            <p>${esc(selectedBr.impact_summary)}</p>
          </div>
          <div class="cn-head-actions">
            <button type="button" class="cn-btn cn-btn-primary" data-cn-sandbox="${esc(selectedBr.finding_id)}">前往沙盒试修 ↗</button>
            ${jumpPid ? `<button type="button" class="cn-btn" data-cn-jump="${esc(jumpPid)}">定位原稿 (${esc(jumpPid)})</button>` : ''}
            <button type="button" class="cn-btn" data-cn-ticket="${esc(selectedBr.finding_id)}">查看工单</button>
          </div>
        </div>
        <div class="cn-impact-cols">
          <div class="cn-impact-box"><h4>受影响章节（${selectedBr.affected_sections.length}）</h4><div class="cn-inline-chips">${secHtml}</div></div>
          <div class="cn-impact-box"><h4>受影响表格（${selectedBr.affected_tables.length}）</h4>${tblHtml}</div>
          <div class="cn-impact-box"><h4>受影响主张（${selectedBr.affected_claim_ids.length}）</h4>${clmHtml}</div>
        </div>
        <div>
          <h4 style="margin:0 0 8px;font-size:12.5px;color:var(--text-muted)">可追溯传播链（零虚构连线 · 仅含锚点 / 同段 / 表引用 / 同指标）</h4>
          ${pathsHtml}
        </div>
      </div>`;
    }

    return `<div class="cn-impact-layout">
      <div class="cn-finding-list" role="group" aria-label="选择规则工单查看影响半径">${findingListHtml}</div>
      <div style="min-width:0">
        <div class="cn-svg-wrap">
          <svg class="cn-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="工单、表格/主张与章节的修订影响传播地图">
            <text class="cn-svg-col-head" x="${colX.f}" y="22">规则工单 (${findingNodes.length})</text>
            <text class="cn-svg-col-head" x="${colX.m}" y="22">表格与关键主张 (${midNodes.length}${midNodesAll.length > midNodes.length ? '/' + midNodesAll.length : ''})</text>
            <text class="cn-svg-col-head" x="${colX.s}" y="22">论文结构章节 (${secNodes.length})</text>
            <g>${svgEdges.join('')}</g>
            <g>${findingNodes.map(renderNodeSvg).join('')}${midNodes.map(renderNodeSvg).join('')}${secNodes.map(renderNodeSvg).join('')}</g>
          </svg>
        </div>
        ${detailHtml}
      </div>
    </div>`;
  }

  /* =========================================================================
   * Sub-view 2: Claim-Evidence-Counterevidence Matrix
   * ========================================================================= */
  function renderClaimMatrixView(data) {
    const all = Array.isArray(data.claim_matrix) ? data.claim_matrix : [];
    const counts = {
      all: all.length,
      conflict_detected: all.filter(c => c.evidence_status === 'conflict_detected').length,
      needs_verification: all.filter(c => c.evidence_status === 'needs_verification').length,
      verified_by_rule: all.filter(c => c.evidence_status === 'verified_by_rule').length,
    };
    const q = viewState.claimSearch.trim().toLowerCase();
    const filtered = all.filter(c => {
      if (viewState.claimFilter !== 'all' && c.evidence_status !== viewState.claimFilter) return false;
      if (!q) return true;
      const hay = [
        c.claim_id, c.paragraph_id, c.section_label, c.claim_text,
        c.source_locator?.label, ...(c.extracted_values || []), ...(c.related_finding_ids || []),
      ].join(' ').toLowerCase();
      return hay.includes(q);
    });

    const filters = [
      ['all', `全部 (${counts.all})`],
      ['conflict_detected', `冲突 (${counts.conflict_detected})`],
      ['needs_verification', `待核实 (${counts.needs_verification})`],
      ['verified_by_rule', `规则核验 (${counts.verified_by_rule})`],
    ];

    const toneOf = st => {
      if (st === 'conflict_detected') return 'tone-danger';
      if (st === 'needs_verification') return 'tone-warning';
      if (st === 'verified_by_rule') return 'tone-success';
      return '';
    };

    const rowsHtml = filtered.length
      ? filtered.map(c => {
          const valsHtml = (c.extracted_values || []).slice(0, 4)
            .map(v => `<span class="cn-pill">${esc(v)}</span>`).join('');
          const conflictsHtml = (c.counterevidence_or_conflicts || []).map(cf => `
            <div class="cn-inline-chips">
              <span class="cn-pill tone-danger">反证/冲突</span>
              <span>${esc(cf.summary)}${cf.opposing_quote ? `（“${esc(cf.opposing_quote)}”）` : ''}</span>
              ${cf.opposing_paragraph_id ? `<button type="button" class="cn-btn-link" data-cn-jump="${esc(cf.opposing_paragraph_id)}">定位 ${esc(cf.opposing_paragraph_id)} ↗</button>` : ''}
            </div>`).join('');
          const supportHtml = (c.supporting_anchors || []).slice(0, 3).map(sa => `
            <div class="cn-mono">锚点：${esc(sa.label || sa.paragraph_id)}${sa.quote ? ` · “${esc(truncate(sa.quote, 42))}”` : ''}</div>`).join('');
          const relFindingsHtml = (c.related_finding_ids || []).map(fid => `
            <button type="button" class="cn-btn-link" data-cn-select-finding="${esc(fid)}">影响图：${esc(fid)}</button>`).join('');

          return `<tr>
            <td>
              <div class="cn-inline-chips" style="margin-top:0">
                <strong>${esc(c.claim_id)}</strong>
                <span class="cn-pill">${esc(c.section_label || c.section)}</span>
              </div>
              <div class="cn-inline-chips">
                <button type="button" class="cn-btn-link" data-cn-jump="${esc(c.paragraph_id)}">定位 ${esc(c.paragraph_id)} ↗</button>
              </div>
              <div class="cn-mono" style="margin-top:4px">${esc(c.source_locator?.label || c.paragraph_id)}</div>
            </td>
            <td>
              <p class="cn-claim-quote">${esc(c.claim_text)}</p>
              <div class="cn-inline-chips">
                <span class="cn-pill ${c.provenance_tag === 'deterministic_fact' ? 'tone-accent' : ''}">${esc(PROVENANCE_LABELS[c.provenance_tag] || c.provenance_tag)}</span>
                <span class="cn-pill">${esc(CLAIM_TYPE_LABELS[c.claim_type] || c.claim_type)}</span>
                ${valsHtml}
              </div>
            </td>
            <td><span class="cn-pill ${toneOf(c.evidence_status)}">${esc(EVIDENCE_STATUS_LABELS[c.evidence_status] || c.evidence_status)}</span></td>
            <td>
              ${conflictsHtml}
              ${supportHtml}
              ${relFindingsHtml ? `<div class="cn-inline-chips">${relFindingsHtml}</div>` : ''}
            </td>
          </tr>`;
        }).join('')
      : '<tr><td colspan="4"><div class="cn-empty">当前筛选条件下无匹配主张。</div></td></tr>';

    return `
      <div class="cn-toolbar">
        <div class="cn-filter-group" role="group" aria-label="按证据状态筛选主张">
          ${filters.map(([key, label]) => `
            <button type="button" class="cn-filter-btn" data-cn-claim-filter="${esc(key)}" aria-pressed="${String(viewState.claimFilter === key)}">${esc(label)}</button>`).join('')}
        </div>
        <input type="search" class="cn-search-input" id="cn-claim-search" value="${esc(viewState.claimSearch)}" placeholder="按段落、数值或工单筛选主张…" aria-label="搜索主张矩阵">
      </div>
      <div class="cn-table-wrap">
        <table class="cn-table">
          <thead>
            <tr>
              <th style="width:18%">编号与定位</th>
              <th style="width:42%">逐字主张与来源属性</th>
              <th style="width:12%">核验状态</th>
              <th style="width:28%">支撑锚点与冲突反证</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>`;
  }

  /* =========================================================================
   * Sub-view 3: Figure & Table Cross-Reference Audit
   * ========================================================================= */
  function renderFigTabView(data) {
    const fta = data.figure_table_audit || {};
    const status = fta.status || 'empty';
    const statusTone = status === 'consistent'
      ? 'tone-success'
      : (status === 'dangling_reference' ? 'tone-danger' : (status === 'unreferenced_items' ? 'tone-warning' : ''));
    const definedAll = [...(fta.defined_tables || []), ...(fta.defined_figures || [])];
    const dangling = fta.dangling_references || [];
    const unref = fta.unreferenced_items || [];

    const danglingHtml = dangling.length
      ? `<ul class="cn-item-list">${dangling.map(d => `<li>
          <div class="cn-inline-chips" style="margin-top:0">
            <span class="cn-pill tone-danger">${esc(d.id)}</span>
            <strong>悬空引用（出现 ${d.mention_count} 次）</strong>
          </div>
          <span>${esc(d.reason)}</span>
          <div class="cn-inline-chips">
            ${(d.paragraph_ids || []).map(pid => `<button type="button" class="cn-btn-link" data-cn-jump="${esc(pid)}">定位引用处 ${esc(pid)} ↗</button>`).join('')}
          </div>
        </li>`).join('')}</ul>`
      : '<p class="cn-mono">未检出悬空引用，正文引用的图表编号均有对应定义。</p>';

    const unrefHtml = unref.length
      ? `<ul class="cn-item-list">${unref.map(u => `<li>
          <div class="cn-inline-chips" style="margin-top:0">
            <span class="cn-pill tone-warning">${esc(u.id)}</span>
            <strong>正文未显式引用</strong>
          </div>
          <span>${esc(truncate(u.caption || u.reason, 120))}</span>
          <div class="cn-inline-chips">
            <button type="button" class="cn-btn-link" data-cn-jump="${esc(u.paragraph_id)}">定位 ${esc(u.paragraph_id)} ↗</button>
            <span class="cn-mono">${esc(u.source_locator?.label || '')}</span>
          </div>
        </li>`).join('')}</ul>`
      : '<p class="cn-mono">所有已定义的表格与图示均在正文中被显式引用。</p>';

    const inventoryHtml = definedAll.length
      ? `<ul class="cn-item-list">${definedAll.map(item => `<li>
          <div class="cn-inline-chips" style="margin-top:0">
            <span class="cn-pill ${item.referenced ? 'tone-success' : 'tone-warning'}">${esc(item.id)}</span>
            <span class="cn-pill">${esc(item.section_label || item.section)}</span>
            <span class="cn-mono">${item.referenced ? `已被 ${item.referenced_by_paragraph_ids.length} 处引用` : '未引用'}</span>
          </div>
          <span>${esc(truncate(item.caption || '', 130))}</span>
          <div class="cn-inline-chips">
            <button type="button" class="cn-btn-link" data-cn-jump="${esc(item.paragraph_id)}">定位定义 ${esc(item.paragraph_id)} ↗</button>
            ${(item.referenced_by_paragraph_ids || []).slice(0, 4).map(pid => `<button type="button" class="cn-btn-link" data-cn-jump="${esc(pid)}">引用：${esc(pid)}</button>`).join('')}
          </div>
        </li>`).join('')}</ul>`
      : '<p class="cn-mono">当前稿件未检出显式表格或图题定义。</p>';

    return `
      <div class="cn-inline-chips" style="margin-top:0">
        <span class="cn-pill ${statusTone}">体检状态：${esc(FIGTAB_STATUS_LABELS[status] || status)}</span>
        <span class="cn-mono">定义 ${fta.summary?.defined_table_count ?? 0} 张表 · ${fta.summary?.defined_figure_count ?? 0} 幅图 · 正文引用 ${fta.summary?.referenced_count ?? 0} 个编号</span>
      </div>
      <div class="cn-audit-grid">
        <section class="cn-card">
          <h3><span>悬空引用（引用但无定义）</span><span class="cn-pill ${dangling.length ? 'tone-danger' : 'tone-success'}">${dangling.length}</span></h3>
          ${danglingHtml}
        </section>
        <section class="cn-card">
          <h3><span>孤立图表（定义但未引用）</span><span class="cn-pill ${unref.length ? 'tone-warning' : 'tone-success'}">${unref.length}</span></h3>
          ${unrefHtml}
        </section>
      </div>
      <section class="cn-card">
        <h3><span>已定义图表全量台账</span><span class="cn-pill">${definedAll.length} 项</span></h3>
        ${inventoryHtml}
      </section>`;
  }

  /* =========================================================================
   * Sub-view 4: Method Reproducibility Checklist
   * ========================================================================= */
  function renderReproView(data) {
    const repro = data.reproducibility_profile || {};
    const facets = Array.isArray(repro.facets) ? repro.facets : [];
    const cardsHtml = facets.map(f => {
      const ok = f.status === 'detected';
      const matchesHtml = (f.matches || []).slice(0, 2).map(m => `
        <div class="cn-repro-excerpt">
          <div class="cn-inline-chips" style="margin-top:0;margin-bottom:4px">
            <button type="button" class="cn-btn-link" data-cn-jump="${esc(m.paragraph_id)}">定位 ${esc(m.paragraph_id)} ↗</button>
            <span class="cn-pill">${esc(m.section_label || m.section)}</span>
            <span class="cn-mono">命中：“${esc(m.matched_text)}”</span>
          </div>
          <div>${esc(m.excerpt)}</div>
        </div>`).join('');

      return `<article class="cn-repro-card ${ok ? 'is-detected' : 'is-absent'}">
        <div class="cn-repro-head">
          <strong>${esc(f.label)}</strong>
          <span class="cn-pill ${ok ? 'tone-success' : ''}">${esc(f.status_label)}</span>
        </div>
        <div class="cn-mono">${esc(f.note)}</div>
        ${matchesHtml}
      </article>`;
    }).join('');

    return `
      <div class="cn-honesty">
        <strong>诚实边界声明：</strong>${esc(repro.boundary_notice || '')}
      </div>
      <div class="cn-inline-chips" style="margin-top:0">
        <span class="cn-pill tone-success">已检出描述：${repro.detected_count ?? 0} / ${repro.total_facets ?? 8}</span>
        <span class="cn-pill">未检出描述：${repro.not_detected_count ?? 0} 项（不直接判定为错误）</span>
      </div>
      <div class="cn-repro-grid">${cardsHtml}</div>`;
  }

  /* =========================================================================
   * Master Render
   * ========================================================================= */
  function render() {
    const panel = byId(PANEL_ID);
    if (!panel) return;

    const statusBadge = byId('cn-status-pill');
    const bodyEl = byId('cn-panel-body');
    if (!bodyEl) return;

    if (viewState.loading && !viewState.data) {
      if (statusBadge) statusBadge.textContent = '计算中…';
      bodyEl.innerHTML = '<div class="cn-empty">正在本机确定性构建科研一致性网络与影响传播地图（0 模型调用）…</div>';
      return;
    }
    if (viewState.error) {
      if (statusBadge) statusBadge.textContent = '暂不可用';
      bodyEl.innerHTML = `<div class="cn-empty">
        <p style="margin:0 0 10px">${esc(viewState.error)}</p>
        <button type="button" class="cn-btn cn-btn-primary" data-cn-refresh>重新计算</button>
      </div>`;
      bindPanelEvents(panel);
      return;
    }
    const data = viewState.data;
    if (!data) {
      if (statusBadge) statusBadge.textContent = '等待稿件';
      bodyEl.innerHTML = '<div class="cn-empty">载入稿件并完成预审后，将在此生成章节结构、主张证据矩阵、图表交叉引用与修订影响地图。</div>';
      return;
    }

    if (statusBadge) {
      statusBadge.textContent = viewState.loading ? '刷新中…' : '本机确定性 · 0 模型调用';
    }

    const s = data.summary || {};
    const ftaStatus = s.figure_table_status || 'empty';
    const secBarHtml = (data.sections || []).map(sec => `
      <span class="cn-sec-chip ${sec.finding_count ? 'has-finding' : ''}" title="${esc((sec.source_paths || []).join(', '))}">
        <strong>${esc(sec.label)}</strong>
        <span>${sec.paragraph_ids.length} 段${sec.finding_count ? ` · ${sec.finding_count} 工单` : ''}</span>
      </span>`).join('');

    const tabs = [
      {id: 'impact', label: '影响传播地图', count: s.finding_count ?? 0},
      {id: 'claims', label: '主张—证据—反证矩阵', count: s.claim_count ?? 0},
      {id: 'figtab', label: '图表交叉引用体检', count: (s.table_count ?? 0) + (s.figure_count ?? 0)},
      {id: 'repro', label: '方法可复现性清单', count: `${s.reproducibility_detected ?? 0}/${s.reproducibility_total ?? 8}`},
    ];

    let activeContentHtml = '';
    if (viewState.activeTab === 'impact') activeContentHtml = renderImpactView(data);
    else if (viewState.activeTab === 'claims') activeContentHtml = renderClaimMatrixView(data);
    else if (viewState.activeTab === 'figtab') activeContentHtml = renderFigTabView(data);
    else activeContentHtml = renderReproView(data);

    bodyEl.innerHTML = `
      <div class="cn-kpi-strip">
        <div class="cn-kpi"><span class="cn-kpi-label">论文结构章节</span><span class="cn-kpi-value">${esc(s.section_count ?? 0)}</span><span class="cn-kpi-sub">共 ${esc(s.paragraph_count ?? 0)} 段落与表格</span></div>
        <div class="cn-kpi"><span class="cn-kpi-label">高影响风险工单</span><span class="cn-kpi-value">${esc(s.high_impact_findings ?? 0)} / ${esc(s.finding_count ?? 0)}</span><span class="cn-kpi-sub">可点击追溯牵连半径</span></div>
        <div class="cn-kpi"><span class="cn-kpi-label">主张冲突 / 总主张</span><span class="cn-kpi-value">${esc(s.conflict_claim_count ?? 0)} / ${esc(s.claim_count ?? 0)}</span><span class="cn-kpi-sub">待核实 ${esc(s.needs_verification_claim_count ?? 0)} · 核验 ${esc(s.verified_claim_count ?? 0)}</span></div>
        <div class="cn-kpi"><span class="cn-kpi-label">图表交叉引用</span><span class="cn-kpi-value">${esc(FIGTAB_STATUS_LABELS[ftaStatus] || ftaStatus)}</span><span class="cn-kpi-sub">${esc(s.table_count ?? 0)} 表 · ${esc(s.figure_count ?? 0)} 图</span></div>
        <div class="cn-kpi"><span class="cn-kpi-label">可复现性要素检出</span><span class="cn-kpi-value">${esc(s.reproducibility_detected ?? 0)} / ${esc(s.reproducibility_total ?? 8)}</span><span class="cn-kpi-sub">未检出不直接判错</span></div>
      </div>
      <div class="cn-honesty">${esc(data.honesty_notice || '')}</div>
      ${secBarHtml ? `<div class="cn-sections-bar" aria-label="识别出的论文结构章节">${secBarHtml}</div>` : ''}
      <div class="cn-tabs" role="tablist" aria-label="科研一致性网络子视图">
        ${tabs.map(t => `<button type="button" class="cn-tab" role="tab" data-cn-tab="${esc(t.id)}" aria-selected="${String(viewState.activeTab === t.id)}">
          <span>${esc(t.label)}</span>
          <span class="cn-tab-count">${esc(t.count)}</span>
        </button>`).join('')}
      </div>
      <div role="tabpanel">${activeContentHtml}</div>
    `;

    bindPanelEvents(panel);
  }

  function bindPanelEvents(panel) {
    panel.querySelectorAll('[data-cn-refresh]').forEach(btn => {
      btn.onclick = () => refresh(true);
    });
    panel.querySelectorAll('[data-cn-tab]').forEach(btn => {
      btn.onclick = () => {
        viewState.activeTab = btn.dataset.cnTab;
        render();
      };
    });
    panel.querySelectorAll('[data-cn-select-finding]').forEach(el => {
      const pick = () => {
        viewState.activeTab = 'impact';
        viewState.selectedFindingId = el.dataset.cnSelectFinding;
        render();
      };
      el.onclick = pick;
      el.onkeydown = ev => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          pick();
        }
      };
    });
    panel.querySelectorAll('[data-cn-jump]').forEach(el => {
      const go = () => jumpToParagraph(el.dataset.cnJump);
      el.onclick = go;
      el.onkeydown = ev => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          go();
        }
      };
    });
    panel.querySelectorAll('[data-cn-sandbox]').forEach(btn => {
      btn.onclick = () => openSandboxForFinding(btn.dataset.cnSandbox);
    });
    panel.querySelectorAll('[data-cn-ticket]').forEach(btn => {
      btn.onclick = () => revealFindingTicket(btn.dataset.cnTicket);
    });
    panel.querySelectorAll('[data-cn-claim-filter]').forEach(btn => {
      btn.onclick = () => {
        viewState.claimFilter = btn.dataset.cnClaimFilter;
        render();
      };
    });
    const searchInput = byId('cn-claim-search');
    if (searchInput) {
      searchInput.oninput = () => {
        const pos = searchInput.selectionStart;
        viewState.claimSearch = searchInput.value;
        render();
        const nextInput = byId('cn-claim-search');
        if (nextInput) {
          nextInput.focus();
          if (typeof pos === 'number') nextInput.setSelectionRange(pos, pos);
        }
      };
    }
  }

  /* =========================================================================
   * Mount & Lifecycle Observers
   * ========================================================================= */
  function ensureMounted() {
    injectScopedStyles();
    let panel = byId(PANEL_ID);
    if (panel) {
      viewState.mounted = true;
      return panel;
    }
    const graphTab = byId('graph-tab');
    if (!graphTab) return null;

    panel = document.createElement('section');
    panel.id = PANEL_ID;
    panel.setAttribute('aria-labelledby', 'cn-panel-title');
    panel.innerHTML = `
      <div class="cn-head">
        <div class="cn-head-copy">
          <span class="cn-eyebrow">V5 科研一致性网络</span>
          <h2 id="cn-panel-title">科研一致性网络 · 主张证据矩阵 · 修订影响地图</h2>
          <p>按论文真实结构拆解章节、交叉核验图表编号、汇总逐字主张证据矩阵，并追溯每条工单修改后的牵连半径。</p>
        </div>
        <div class="cn-head-actions">
          <span class="cn-pill tone-accent" id="cn-status-pill">就绪</span>
          <button type="button" class="cn-btn" data-cn-refresh>刷新分析</button>
        </div>
      </div>
      <div class="cn-body" id="cn-panel-body"></div>
    `;

    const evidenceChain = byId('evidence-chain');
    if (evidenceChain && evidenceChain.parentNode === graphTab) {
      evidenceChain.insertAdjacentElement('afterend', panel);
    } else {
      graphTab.appendChild(panel);
    }
    panel.querySelector('[data-cn-refresh]')?.addEventListener('click', () => refresh(true));
    viewState.mounted = true;
    return panel;
  }

  function observeGraphTab() {
    const graphTab = byId('graph-tab');
    if (!graphTab) return;

    if (!graphTab.hidden) {
      refresh(false);
    }
    if (typeof MutationObserver === 'function') {
      const obs = new MutationObserver(() => {
        if (!graphTab.hidden) {
          ensureMounted();
          refresh(false);
        }
      });
      obs.observe(graphTab, {attributes: true, attributeFilter: ['hidden']});
    }
  }

  function init() {
    ensureMounted();
    observeGraphTab();
    render();
  }

  function scheduleRefresh(delayMs = 140) {
    if (viewState.debounceTimer) clearTimeout(viewState.debounceTimer);
    viewState.debounceTimer = setTimeout(() => {
      viewState.debounceTimer = null;
      const graphTab = byId('graph-tab');
      if (!graphTab || graphTab.hidden) return;
      const key = computeStateKey();
      if (key && key !== viewState.lastKey && key !== viewState.inFlightKey) {
        refresh(false);
      }
    }, delayMs);
  }

  window.addEventListener('lunheng:state', () => {
    queueMicrotask(() => {
      ensureMounted();
      const key = computeStateKey();
      if (!key) {
        viewState.data = null;
        viewState.lastKey = '';
        viewState.inFlightKey = '';
        render();
        return;
      }
      const graphTab = byId('graph-tab');
      if (graphTab && !graphTab.hidden && key !== viewState.lastKey && key !== viewState.inFlightKey) {
        scheduleRefresh(140);
      }
    });
  });

  window.lunhengConsistencyView = {
    refresh,
    selectFindingImpact,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
