'use strict';
(() => {
  const STYLE_ID = 'lh-v6-evidence-intel-styles';
  const PANEL_ID = 'v6-evidence-intel-panel';
  const API_INTEL = '/api/v6/evidence-intelligence';
  const API_INVALIDATION = '/api/v6/evidence-invalidation';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const CRED_LEVEL_META = Object.freeze({
    contradicted: {label: '检出冲突', verdict: '检出确定性反证冲突', tone: 'tone-danger'},
    insufficient_evidence: {label: '证据不足，暂不能确认', verdict: '证据不足，暂不能确认', tone: 'tone-warning'},
    partially_supported: {label: '间接线索待核', verdict: '存在间接线索，需作者核对', tone: 'tone-info'},
    verified_deterministic: {label: '确定性核验', verdict: '确定性规则核验支持', tone: 'tone-success'},
  });

  const BUCKET_META = Object.freeze([
    {key: 'direct_evidence', title: 'Direct 直接证据', tone: 'tone-success', empty: '无直接逐字或可复算支撑记录'},
    {key: 'indirect_evidence', title: 'Indirect 间接线索', tone: 'tone-info', empty: '无显式图表或方法上下文线索'},
    {key: 'contradictory_evidence', title: 'Contradictory 反证冲突', tone: 'tone-danger', empty: '未检出确定性反证（无反证≠证据充分）'},
    {key: 'missing_evidence', title: 'Missing 缺失证据', tone: 'tone-warning', empty: '未检出显式记录缺口'},
    {key: 'unverified_evidence', title: 'Unverified 未核实线索', tone: '', empty: '无待核实启发式或引文线索'},
  ]);

  const VERIF_METHOD_LABELS = Object.freeze({
    deterministic_rule: '确定性规则',
    heuristic_scan: '启发式扫描',
    hybrid: '规则+启发式混合',
  });

  const MODEL_INVOLVEMENT_LABELS = Object.freeze({
    none_offline: '0 模型调用（离线）',
    model_candidate_unverified: '含模型候选（待人工核对）',
  });

  const HUMAN_STATUS_LABELS = Object.freeze({
    pending_author: '待作者人工确认',
    confirmed_by_author: '作者已记录确认',
    resolved_by_rule: '确定性规则核验闭合',
  });

  const GRAPH_NODE_META = Object.freeze({
    claim: {label: '主张', tone: 'tone-accent'},
    evidence: {label: '支撑证据', tone: 'tone-success'},
    counter_evidence: {label: '反证冲突', tone: 'tone-danger'},
    citation: {label: '引文', tone: 'tone-warning'},
    figure: {label: '图示', tone: 'tone-info'},
    table: {label: '表格', tone: 'tone-info'},
    method: {label: '方法', tone: ''},
    result: {label: '结果', tone: 'tone-success'},
    conclusion: {label: '结论/边界', tone: ''},
    issue: {label: '规则工单', tone: 'tone-danger'},
    revision: {label: '版本修订', tone: 'tone-warning'},
    reviewer_comment: {label: '审稿/回复意见', tone: 'tone-agent'},
  });

  const ALL_NODE_TYPES = Object.freeze(Object.keys(GRAPH_NODE_META));

  const RELATION_LABELS = Object.freeze({
    supported_by: '直接证据支撑',
    indirectly_cued_by: '间接线索关联',
    contradicted_by: '确定性反证冲突',
    cites: '引用文献',
    references_table: '引用表格',
    references_figure: '引用图示',
    anchored_by_issue: '规则工单锚定',
    derived_from_method: '来源于方法设定',
    reports_result: '报告实验结果',
    supports_conclusion: '支撑结论/边界',
    invalidated_by_revision: '跨版本修订失效',
    addressed_by_comment: '审稿/回复意见回应',
    shared_metric: '同指标账本关联',
    shared_paragraph: '同段提取',
  });

  const INVALIDATION_LABELS = Object.freeze({
    claim_deleted: '原锚定主张已删除',
    scope_changed: '限定词或适用范围变更',
    value_changed: '锚定数值发生变动',
    table_or_figure_changed: '图表数值或图题变更',
    citation_replaced: '引文键/DOI/年份替换',
    section_moved: '段落跨章节迁移',
    locator_broken: '逐字锚点/定位失效',
    rebuttal_stale: '审稿回复信引用过期',
  });

  const SEVERITY_LABELS = Object.freeze({high: '高风险', medium: '中风险', low: '低风险'});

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
    activeTab: 'credibility', // 'credibility' | 'graph' | 'invalidation'
    credFilter: 'all', // 'all' | 'insufficient_evidence' | 'contradicted' | 'verified_deterministic' | 'partially_supported'
    claimSearch: '',
    expandedClaims: new Set(),
    activeNodeTypes: new Set(ALL_NODE_TYPES),
    highlightGaps: false,
    selectedNodeId: null,
    drawerOpen: true,
    invLoading: false,
    invError: '',
    invData: null,
    invTypeFilter: 'all',
    recheckTriggeredIds: new Set(),
  };

  function getWorkspaceState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function activeDocument() {
    const st = getWorkspaceState();
    return st.review?.input_snapshot || st.input || null;
  }

  function extractWorkspaceRebuttal(st) {
    const respEl = byId('response');
    const rawText = respEl && typeof respEl.value === 'string' ? respEl.value.trim() : '';
    if (rawText) {
      return [{id: 'REB-WORKSPACE', text: rawText}];
    }
    if (st.review?.rebuttal && typeof st.review.rebuttal === 'object') {
      const r = st.review.rebuttal;
      if (typeof r.response === 'string' && r.response.trim()) {
        return [{id: 'REB-LAST', text: r.response.trim()}];
      }
    }
    return null;
  }

  function extractPreviousBaseline(st) {
    if (st.revisionTrack?.baseline?.review?.input_snapshot) {
      return {
        document: st.revisionTrack.baseline.review.input_snapshot,
        review: st.revisionTrack.baseline.review,
        sourceLabel: '已固定修订基线 (revisionTrack)',
      };
    }
    if (Array.isArray(st.history) && st.history.length >= 2) {
      const prevRev = st.history[st.history.length - 2];
      if (prevRev?.input_snapshot) {
        return {
          document: prevRev.input_snapshot,
          review: prevRev,
          sourceLabel: `上一复审版本 (v${prevRev.version || st.history.length - 1})`,
        };
      }
    }
    return null;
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
    notify._t = setTimeout(() => { el.hidden = true; }, 3400);
  }

  function truncate(text, max = 92) {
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
    const baseHash = st.revisionTrack?.baseline?.review?.input_hash || '';
    const dirty = st.dirty ? '1' : '0';
    return `${head}|${title}|${count}|${revHash}|${baseHash}|${dirty}`;
  }

  /* =========================================================================
   * Scoped Token-Only Stylesheet (strictly tokens.css / v5_modern.css)
   * - ZERO hardcoded hex/rgb colors
   * - ZERO border-left / border-inline-start / inset left stripes
   * - ZERO font-weight > 600, ZERO negative letter-spacing, ZERO 999px pills
   * - Zero horizontal overflow down to 320px/390px viewports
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
        margin: var(--space-5) 0 var(--space-5);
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
      #${PANEL_ID} .v6-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3);
        flex-wrap: wrap;
        padding: var(--space-4) var(--space-5) var(--space-3);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }
      #${PANEL_ID} .v6-head-copy {
        min-width: 0;
        flex: 1 1 240px;
      }
      #${PANEL_ID} .v6-eyebrow {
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
      #${PANEL_ID} .v6-head-copy h2 {
        margin: 0 0 var(--space-1);
        font-family: var(--font-display);
        font-size: 18px;
        line-height: 1.35;
        color: var(--text);
      }
      #${PANEL_ID} .v6-head-copy p {
        margin: 0;
        font-size: 13px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      #${PANEL_ID} .v6-head-actions {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .v6-btn {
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
        max-width: 100%;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .v6-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--control-border);
      }
      #${PANEL_ID} .v6-btn:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .v6-btn:disabled {
        opacity: 0.55;
        cursor: not-allowed;
      }
      #${PANEL_ID} .v6-btn-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }
      #${PANEL_ID} .v6-btn-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
      }
      #${PANEL_ID} .v6-btn-link {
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
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-btn-link:hover {
        background: var(--accent-soft);
        border-color: var(--accent);
      }
      #${PANEL_ID} .v6-btn-link:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .v6-pill {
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
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-pill.tone-danger {
        background: var(--danger-soft);
        color: var(--danger);
        border-color: var(--danger);
      }
      #${PANEL_ID} .v6-pill.tone-warning {
        background: var(--warning-soft);
        color: var(--warning);
        border-color: var(--warning);
      }
      #${PANEL_ID} .v6-pill.tone-success {
        background: var(--success-soft);
        color: var(--success);
        border-color: var(--success);
      }
      #${PANEL_ID} .v6-pill.tone-info {
        background: var(--info-soft);
        color: var(--info);
        border-color: var(--info);
      }
      #${PANEL_ID} .v6-pill.tone-accent {
        background: var(--accent-soft);
        color: var(--accent);
        border-color: var(--accent);
      }
      #${PANEL_ID} .v6-pill.tone-agent {
        background: var(--agent-soft);
        color: var(--agent);
        border-color: var(--agent);
      }
      #${PANEL_ID} .v6-body {
        padding: var(--space-4) var(--space-5) var(--space-5);
        display: flex;
        flex-direction: column;
        gap: var(--space-4);
        min-width: 0;
      }
      #${PANEL_ID} .v6-kpi-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 148px), 1fr));
        gap: var(--space-3);
      }
      #${PANEL_ID} .v6-kpi {
        background: var(--surface-subtle);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        padding: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-kpi-label {
        display: block;
        font-size: 12px;
        color: var(--text-muted);
        margin-bottom: var(--space-1);
      }
      #${PANEL_ID} .v6-kpi-value {
        display: block;
        font-size: 19px;
        font-weight: 600;
        line-height: 1.25;
        color: var(--text);
        font-variant-numeric: tabular-nums;
      }
      #${PANEL_ID} .v6-kpi-sub {
        display: block;
        font-size: 12px;
        color: var(--text-secondary);
        margin-top: 2px;
      }
      #${PANEL_ID} .v6-honesty {
        padding: var(--space-3) var(--space-4);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
      }
      #${PANEL_ID} .v6-tabs {
        display: flex;
        align-items: center;
        gap: var(--space-2);
        flex-wrap: wrap;
        border-bottom: 1px solid var(--border);
        padding-bottom: var(--space-3);
      }
      #${PANEL_ID} .v6-tab {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 7px 13px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 500 13px/1.3 var(--font-body);
        cursor: pointer;
        max-width: 100%;
        transition: background var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .v6-tab:hover {
        background: var(--surface-hover);
        color: var(--text);
      }
      #${PANEL_ID} .v6-tab[aria-selected="true"] {
        background: var(--accent-soft);
        border-color: var(--accent);
        color: var(--accent);
        font-weight: 600;
      }
      #${PANEL_ID} .v6-tab:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .v6-tab-count {
        font-family: var(--font-mono);
        font-size: 11.5px;
        padding: 1px 6px;
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text-muted);
      }
      #${PANEL_ID} .v6-tab[aria-selected="true"] .v6-tab-count {
        background: var(--accent);
        color: var(--on-accent);
      }
      #${PANEL_ID} .v6-toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .v6-chip-group {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        min-width: 0;
      }
      #${PANEL_ID} .v6-filter-btn {
        padding: 5px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 500 12.5px/1.3 var(--font-body);
        cursor: pointer;
        max-width: 100%;
      }
      #${PANEL_ID} .v6-filter-btn:hover {
        background: var(--surface-hover);
        color: var(--text);
      }
      #${PANEL_ID} .v6-filter-btn[aria-pressed="true"] {
        background: var(--accent-soft);
        border-color: var(--accent);
        color: var(--accent);
        font-weight: 600;
      }
      #${PANEL_ID} .v6-search-input {
        min-width: 0;
        flex: 1 1 200px;
        max-width: 280px;
        width: 100%;
        padding: 6px 10px;
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 13px/1.3 var(--font-body);
      }
      #${PANEL_ID} .v6-mono {
        font-family: var(--font-mono);
        font-size: 11.5px;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-claim-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-claim-card {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        padding: var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-claim-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-2);
        flex-wrap: wrap;
      }
      #${PANEL_ID} .v6-claim-quote {
        margin: 0;
        font-size: 13.5px;
        line-height: 1.55;
        color: var(--text);
        word-break: break-word;
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-claim-detail {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        padding-top: var(--space-3);
        border-top: 1px solid var(--border);
        min-width: 0;
      }
      #${PANEL_ID} .v6-buckets-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
        gap: var(--space-2);
      }
      #${PANEL_ID} .v6-bucket {
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        padding: var(--space-3);
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 0;
      }
      #${PANEL_ID} .v6-bucket-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
      }
      #${PANEL_ID} .v6-bucket-item {
        padding: 6px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        display: flex;
        flex-direction: column;
        gap: 4px;
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-factors-box {
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        padding: var(--space-3);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
      }
      #${PANEL_ID} .v6-factors-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr));
        gap: var(--space-2);
      }
      #${PANEL_ID} .v6-factor-row {
        padding: 6px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      /* Sub-tab 2: 12-Node-Type Interactive Knowledge Graph */
      #${PANEL_ID} .v6-graph-layout {
        display: grid;
        grid-template-columns: minmax(0, 1fr) minmax(240px, 340px);
        gap: var(--space-4);
        align-items: start;
      }
      @media (max-width: 860px) {
        #${PANEL_ID} .v6-graph-layout {
          grid-template-columns: minmax(0, 1fr);
        }
      }
      #${PANEL_ID} .v6-graph-board {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-node-lane {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        padding: var(--space-3);
        display: flex;
        flex-direction: column;
        gap: var(--space-2);
        min-width: 0;
      }
      #${PANEL_ID} .v6-node-lane-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      #${PANEL_ID} .v6-node-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(min(100%, 190px), 1fr));
        gap: var(--space-2);
      }
      #${PANEL_ID} .v6-node-card {
        width: 100%;
        text-align: left;
        padding: var(--space-2) var(--space-3);
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        cursor: pointer;
        display: flex;
        flex-direction: column;
        gap: 4px;
        min-width: 0;
        transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease), opacity var(--dur-fast) var(--ease);
      }
      #${PANEL_ID} .v6-node-card:hover {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }
      #${PANEL_ID} .v6-node-card.is-selected {
        background: var(--accent-soft);
        border-color: var(--accent);
      }
      #${PANEL_ID} .v6-node-card.is-gap-focus {
        border-color: var(--danger);
        background: var(--danger-soft);
      }
      #${PANEL_ID} .v6-node-card.is-dim {
        opacity: 0.36;
      }
      #${PANEL_ID} .v6-node-card:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      #${PANEL_ID} .v6-node-title {
        font-size: 12.5px;
        font-weight: 600;
        line-height: 1.35;
        color: var(--text);
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-node-sub {
        font-size: 11.5px;
        line-height: 1.4;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      #${PANEL_ID} .v6-drawer {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        padding: var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-edge-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      #${PANEL_ID} .v6-edge-list li {
        padding: 7px 9px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
        display: flex;
        flex-direction: column;
        gap: 4px;
        overflow-wrap: anywhere;
      }
      /* Sub-tab 3: Cross-Version Evidence Invalidation */
      #${PANEL_ID} .v6-inv-list {
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-inv-card {
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface);
        padding: var(--space-4);
        display: flex;
        flex-direction: column;
        gap: var(--space-3);
        min-width: 0;
      }
      #${PANEL_ID} .v6-diff-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: var(--space-2);
      }
      @media (max-width: 640px) {
        #${PANEL_ID} .v6-diff-grid {
          grid-template-columns: minmax(0, 1fr);
        }
      }
      #${PANEL_ID} .v6-diff-pane {
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        padding: var(--space-3);
        display: flex;
        flex-direction: column;
        gap: 4px;
        min-width: 0;
      }
      #${PANEL_ID} .v6-diff-pane pre {
        margin: 0;
        white-space: pre-wrap;
        word-break: break-word;
        font-family: var(--font-mono);
        font-size: 12px;
        line-height: 1.45;
        color: var(--text);
      }
      #${PANEL_ID} .v6-toggle-label {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 12.5px;
        color: var(--text-secondary);
        cursor: pointer;
        padding: 4px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
      }
      #${PANEL_ID} .v6-empty {
        padding: var(--space-5) var(--space-4);
        text-align: center;
        color: var(--text-secondary);
        font-size: 13.5px;
        background: var(--surface-subtle);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
      }
      @media (max-width: 480px) {
        #${PANEL_ID} .v6-head,
        #${PANEL_ID} .v6-body {
          padding-left: var(--space-3);
          padding-right: var(--space-3);
        }
        #${PANEL_ID} .v6-search-input {
          max-width: 100%;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        #${PANEL_ID} * {
          transition: none !important;
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Navigation & Cross-Module Actions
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
      notify(`未在当前原稿视图中找到段落 ${paragraphId}（若为 QASPER 演示对比，当前工作区可能载入了另一份稿件）。`);
      return;
    }
    if (typeof focusFindingSource === 'function') {
      focusFindingSource(target);
    } else {
      target.scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center'});
    }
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

  function triggerTargetedRecheck(invId) {
    const report = viewState.invData || viewState.data?.invalidation_report;
    const item = (report?.invalidated_items || []).find(x => x.invalidation_id === invId);
    if (!item) return;

    viewState.recheckTriggeredIds.add(invId);
    const payload = item.targeted_recheck_payload || {
      scope: 'targeted_recheck',
      invalidation_id: invId,
      auto_close_allowed: false,
    };

    try {
      window.dispatchEvent(new CustomEvent('lunheng:targeted-recheck', {detail: payload}));
    } catch (_) {
      // Ignore environments without CustomEvent
    }

    // If the finding belongs to the active workspace, navigate or pre-highlight it cleanly
    const st = getWorkspaceState();
    const activeFindingIds = new Set((st.review?.findings || []).map(f => f.id));
    const matchedFid = (item.finding_ids || []).find(fid => activeFindingIds.has(fid));
    const activeParaIds = new Set((activeDocument()?.manuscript?.paragraphs || []).map(p => p.id));
    const matchedPid = (payload.paragraph_ids || []).find(pid => activeParaIds.has(pid));

    if (matchedFid) {
      notify(`已为 ${invId} 发起定向复核并定位工单 ${matchedFid}（不自动关闭原工单）。`);
      revealFindingTicket(matchedFid);
    } else if (matchedPid) {
      notify(`已为 ${invId} 发起定向复核并定位段落 ${matchedPid}（不自动关闭原工单）。`);
      jumpToParagraph(matchedPid);
    } else {
      notify(`已生成 ${invId} 定向复核清单（涉及 ${(payload.paragraph_ids || []).join(', ') || '已选变更'}；系统不自动关闭任何工单）。`);
    }
    render();
  }

  /* =========================================================================
   * API Fetch Helpers (Strict Lazy + Deduplicated)
   * ========================================================================= */
  async function postJson(endpoint, payload) {
    if (typeof api === 'function') {
      return api(endpoint, payload);
    }
    const resp = await fetch(endpoint, {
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
    const prevBase = extractPreviousBaseline(st);
    const payload = {
      document: doc,
      review: st.review || null,
      revision: st.revisionTrack?.report || null,
      previous_document: prevBase?.document || null,
      previous_review: prevBase?.review || null,
      rebuttal: extractWorkspaceRebuttal(st),
    };

    const p = (async () => {
      try {
        const result = await postJson(API_INTEL, payload);
        if (seq !== viewState.requestSeq) return null;
        viewState.data = result;
        viewState.lastKey = key;
        viewState.loading = false;
        viewState.error = '';

        if (result?.invalidation_report && !viewState.invData) {
          viewState.invData = result.invalidation_report;
        }
        const firstClaim = (result?.claims || [])[0];
        if (firstClaim && viewState.expandedClaims.size === 0) {
          viewState.expandedClaims.add(firstClaim.claim_id);
        }
        const kgNodes = result?.knowledge_graph?.nodes || [];
        if (!viewState.selectedNodeId || !kgNodes.some(n => n.id === viewState.selectedNodeId)) {
          viewState.selectedNodeId = kgNodes[0]?.id || null;
        }
        render();
        return result;
      } catch (err) {
        if (seq !== viewState.requestSeq) return null;
        viewState.loading = false;
        viewState.error = err?.message || 'V6 证据智能与图谱计算失败。';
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

  async function runInvalidationDemo() {
    ensureMounted();
    viewState.activeTab = 'invalidation';
    viewState.invLoading = true;
    viewState.invError = '';
    viewState.invTypeFilter = 'all';
    render();
    try {
      const result = await postJson(API_INVALIDATION, {mode: 'qasper_demo'});
      viewState.invData = result;
      viewState.invLoading = false;
      viewState.invError = '';
      render();
      notify(`已完成 QASPER 修订证据失效对比：检出 ${result?.summary?.total_invalidations ?? 0} 项失效事件（0 模型调用）。`);
      return result;
    } catch (err) {
      viewState.invLoading = false;
      viewState.invError = err?.message || 'QASPER 修订证据失效对比失败。';
      render();
      return null;
    }
  }

  async function compareWorkspaceBaseline() {
    const st = getWorkspaceState();
    const doc = activeDocument();
    const prevBase = extractPreviousBaseline(st);
    if (!doc || !prevBase) {
      notify('当前工作区尚未固定修订基线（可在“修订对照”固定基线，或点击一键演示 QASPER 对比）。');
      return null;
    }
    viewState.activeTab = 'invalidation';
    viewState.invLoading = true;
    viewState.invError = '';
    viewState.invTypeFilter = 'all';
    render();
    try {
      const result = await postJson(API_INVALIDATION, {
        previous_document: prevBase.document,
        previous_review: prevBase.review,
        current_document: doc,
        current_review: st.review || null,
        rebuttal: extractWorkspaceRebuttal(st),
      });
      viewState.invData = result;
      viewState.invLoading = false;
      viewState.invError = '';
      render();
      notify(`已完成工作区跨版本失效检测：检出 ${result?.summary?.total_invalidations ?? 0} 项失效事件。`);
      return result;
    } catch (err) {
      viewState.invLoading = false;
      viewState.invError = err?.message || '工作区跨版本证据失效检测失败。';
      render();
      return null;
    }
  }

  /* =========================================================================
   * Sub-tab 1: 证据可信度与五类证据桶
   * ========================================================================= */
  function renderCredibilityTab(data) {
    const claims = Array.isArray(data.claims) ? data.claims : [];
    const counts = {
      all: claims.length,
      insufficient_evidence: claims.filter(c => c.credibility?.level === 'insufficient_evidence').length,
      contradicted: claims.filter(c => c.credibility?.level === 'contradicted').length,
      verified_deterministic: claims.filter(c => c.credibility?.level === 'verified_deterministic').length,
      partially_supported: claims.filter(c => c.credibility?.level === 'partially_supported').length,
    };

    const q = viewState.claimSearch.trim().toLowerCase();
    const filtered = claims.filter(c => {
      if (viewState.credFilter !== 'all' && c.credibility?.level !== viewState.credFilter) return false;
      if (!q) return true;
      const hay = [
        c.claim_id, c.paragraph_id, c.section_label, c.claim_text,
        c.credibility?.verdict_label, c.source_locator?.label,
        ...(c.related_finding_ids || []),
      ].join(' ').toLowerCase();
      return hay.includes(q);
    });

    const filters = [
      ['all', `全部 (${counts.all})`],
      ['insufficient_evidence', `证据不足，暂不能确认 (${counts.insufficient_evidence})`],
      ['contradicted', `检出冲突 (${counts.contradicted})`],
      ['verified_deterministic', `确定性核验 (${counts.verified_deterministic})`],
      ['partially_supported', `间接线索待核 (${counts.partially_supported})`],
    ];

    const cardsHtml = filtered.length
      ? filtered.map(c => {
          const cred = c.credibility || {};
          const meta = CRED_LEVEL_META[cred.level] || CRED_LEVEL_META.insufficient_evidence;
          const isOpen = viewState.expandedClaims.has(c.claim_id);
          const buckets = c.evidence_buckets || {};
          const fids = Array.isArray(c.related_finding_ids) ? c.related_finding_ids : [];

          let detailHtml = '';
          if (isOpen) {
            const bucketsHtml = BUCKET_META.map(bm => {
              const items = Array.isArray(buckets[bm.key]) ? buckets[bm.key] : [];
              const itemsHtml = items.length
                ? items.map(it => `<div class="v6-bucket-item">
                    <div><strong>${esc(it.summary)}</strong></div>
                    ${it.quote ? `<div class="v6-mono">“${esc(truncate(it.quote, 120))}”</div>` : ''}
                    <div class="v6-chip-group">
                      ${it.paragraph_id ? `<button type="button" class="v6-btn-link" data-v6-jump="${esc(it.paragraph_id)}">定位 ${esc(it.paragraph_id)} ↗</button>` : ''}
                      ${it.finding_id ? `<button type="button" class="v6-btn-link" data-v6-ticket="${esc(it.finding_id)}">工单 ${esc(it.finding_id)} ↗</button>` : ''}
                    </div>
                  </div>`).join('')
                : `<div class="v6-mono">${esc(bm.empty)}</div>`;
              return `<section class="v6-bucket">
                <div class="v6-bucket-head">
                  <strong>${esc(bm.title)}</strong>
                  <span class="v6-pill ${items.length ? bm.tone : ''}">${items.length}</span>
                </div>
                ${itemsHtml}
              </section>`;
            }).join('');

            const factors = Array.isArray(cred.factors) ? cred.factors : [];
            const factorsHtml = factors.map(f => {
              const valText = typeof f.value === 'boolean' ? (f.value ? '是' : '否') : String(f.value ?? '—');
              const fTone = f.key === 'has_counterevidence' || f.key === 'citation_error_detected'
                ? (f.value ? 'tone-danger' : '')
                : (f.key === 'has_direct_verbatim_basis' && f.value ? 'tone-success' : '');
              return `<div class="v6-factor-row">
                <div class="v6-bucket-head">
                  <strong>${esc(f.label)}</strong>
                  <span class="v6-pill ${fTone}">${esc(valText)}</span>
                </div>
                <div>${esc(f.reason)}</div>
              </div>`;
            }).join('');

            detailHtml = `<div class="v6-claim-detail">
              <div class="v6-honesty">
                <strong>可解释可信度判据（无不透明数值打分）：</strong>${esc(cred.explanation || '')}
              </div>
              <div class="v6-buckets-grid">${bucketsHtml}</div>
              <div class="v6-factors-box">
                <strong>透明核验因子清单（7 项公开布尔/来源因子）</strong>
                <div class="v6-factors-grid">${factorsHtml}</div>
              </div>
            </div>`;
          }

          return `<article class="v6-claim-card" data-v6-claim-id="${esc(c.claim_id)}">
            <div class="v6-claim-head">
              <div class="v6-chip-group">
                <strong>${esc(c.claim_id)}</strong>
                <span class="v6-pill ${meta.tone}">${esc(cred.verdict_label || meta.verdict)}</span>
                <span class="v6-pill">${esc(c.section_label || c.section_key)}</span>
                <span class="v6-pill">${esc(VERIF_METHOD_LABELS[c.verification_method] || c.verification_method)}</span>
                <span class="v6-pill">${esc(MODEL_INVOLVEMENT_LABELS[c.model_involvement] || c.model_involvement)}</span>
                <span class="v6-pill ${c.human_confirmation_status === 'resolved_by_rule' ? 'tone-success' : 'tone-warning'}">${esc(HUMAN_STATUS_LABELS[c.human_confirmation_status] || c.human_confirmation_status)}</span>
                ${c.invalidated ? '<span class="v6-pill tone-danger">跨版本受影响</span>' : ''}
              </div>
              <div class="v6-chip-group">
                <button type="button" class="v6-btn-link" data-v6-jump="${esc(c.paragraph_id)}">定位原稿 (${esc(c.paragraph_id)}) ↗</button>
                ${fids.slice(0, 2).map(fid => `<button type="button" class="v6-btn-link" data-v6-ticket="${esc(fid)}">工单 ${esc(truncate(fid, 24))} ↗</button>`).join('')}
                <button type="button" class="v6-btn" data-v6-toggle-claim="${esc(c.claim_id)}" aria-expanded="${String(isOpen)}">${isOpen ? '收起五桶证据' : '展开五桶证据'}</button>
              </div>
            </div>
            <p class="v6-claim-quote">${esc(c.claim_text)}</p>
            <div class="v6-chip-group">
              <span class="v6-mono">坐标：${esc(c.source_locator?.label || c.paragraph_id)}</span>
              <span class="v6-mono">五桶统计：Direct ${buckets.direct_evidence?.length || 0} · Indirect ${buckets.indirect_evidence?.length || 0} · Contradictory ${buckets.contradictory_evidence?.length || 0} · Missing ${buckets.missing_evidence?.length || 0} · Unverified ${buckets.unverified_evidence?.length || 0}</span>
            </div>
            ${detailHtml}
          </article>`;
        }).join('')
      : '<div class="v6-empty">当前筛选条件下无匹配主张。</div>';

    return `
      <div class="v6-toolbar">
        <div class="v6-chip-group" role="group" aria-label="按可信度结论筛选主张">
          ${filters.map(([k, lbl]) => `
            <button type="button" class="v6-filter-btn" data-v6-cred-filter="${esc(k)}" aria-pressed="${String(viewState.credFilter === k)}">${esc(lbl)}</button>
          `).join('')}
        </div>
        <input type="search" class="v6-search-input" id="v6-claim-search" value="${esc(viewState.claimSearch)}" placeholder="按主张编号、段落、工单检索…" aria-label="检索 V6 证据主张">
      </div>
      <div class="v6-claim-list">${cardsHtml}</div>
    `;
  }

  /* =========================================================================
   * Sub-tab 2: 交互式科研知识图谱（12 类节点）
   * ========================================================================= */
  function renderGraphTab(data) {
    const kg = data.knowledge_graph || {};
    const nodes = Array.isArray(kg.nodes) ? kg.nodes : [];
    const edges = Array.isArray(kg.edges) ? kg.edges : [];
    const countsByType = kg.stats?.counts_by_type || {};

    if (!nodes.length) {
      return '<div class="v6-empty">当前稿件尚未提取出可追溯知识图谱节点（零虚构连线）。</div>';
    }

    const typeChipsHtml = ALL_NODE_TYPES.map(t => {
      const m = GRAPH_NODE_META[t];
      const cnt = countsByType[t] || 0;
      const active = viewState.activeNodeTypes.has(t);
      return `<button type="button" class="v6-filter-btn" data-v6-node-type="${esc(t)}" aria-pressed="${String(active)}">${esc(m.label)} (${cnt})</button>`;
    }).join('');

    const visibleNodes = nodes.filter(n => viewState.activeNodeTypes.has(n.type));
    const nodeById = new Map(nodes.map(n => [n.id, n]));
    const selected = (viewState.selectedNodeId && nodeById.get(viewState.selectedNodeId)) || visibleNodes[0] || nodes[0];

    const lanesHtml = ALL_NODE_TYPES
      .filter(t => viewState.activeNodeTypes.has(t))
      .map(t => {
        const laneNodes = visibleNodes.filter(n => n.type === t);
        if (!laneNodes.length) return '';
        const meta = GRAPH_NODE_META[t];
        const cards = laneNodes.slice(0, 18).map(n => {
          const isSel = selected && n.id === selected.id;
          const isGap = Boolean(n.evidence_gap);
          const isDim = viewState.highlightGaps && !isGap && !n.invalidated;
          const cls = [
            'v6-node-card',
            isSel ? 'is-selected' : '',
            viewState.highlightGaps && isGap ? 'is-gap-focus' : '',
            isDim ? 'is-dim' : '',
          ].filter(Boolean).join(' ');
          return `<button type="button" class="${cls}" data-v6-select-node="${esc(n.id)}" aria-pressed="${String(isSel)}">
            <div class="v6-chip-group">
              <span class="v6-pill ${meta.tone}">${esc(meta.label)}</span>
              ${isGap ? '<span class="v6-pill tone-warning">证据缺口</span>' : ''}
              ${n.invalidated ? '<span class="v6-pill tone-danger">修订失效</span>' : ''}
            </div>
            <div class="v6-node-title">${esc(n.label)}</div>
            <div class="v6-node-sub">${esc(truncate(n.summary, 68))}</div>
          </button>`;
        }).join('');
        return `<section class="v6-node-lane">
          <div class="v6-node-lane-head">
            <div class="v6-chip-group">
              <span class="v6-pill ${meta.tone}">${esc(meta.label)}</span>
              <span class="v6-mono">${esc(t)} · ${laneNodes.length} 个真实节点</span>
            </div>
          </div>
          <div class="v6-node-grid">${cards}</div>
        </section>`;
      }).filter(Boolean).join('') || '<div class="v6-empty">当前筛选的节点类型在此稿件中无真实记录（系统严禁虚构不存在的节点）。</div>';

    let drawerHtml = '';
    if (selected) {
      const sMeta = GRAPH_NODE_META[selected.type] || {label: selected.type, tone: ''};
      const relEdges = edges.filter(e => e.source === selected.id || e.target === selected.id);
      const edgesHtml = relEdges.length
        ? `<ul class="v6-edge-list">${relEdges.slice(0, 14).map(e => {
            const isOut = e.source === selected.id;
            const otherId = isOut ? e.target : e.source;
            const other = nodeById.get(otherId);
            const provLbl = e.provenance === 'deterministic_fact' ? '确定性事实' : '结构关联';
            return `<li>
              <div class="v6-chip-group">
                <span class="v6-pill ${e.provenance === 'deterministic_fact' ? 'tone-accent' : ''}">${esc(provLbl)}</span>
                <span class="v6-pill">${isOut ? '→' : '←'} ${esc(RELATION_LABELS[e.relation] || e.relation)}</span>
              </div>
              <div>${esc(e.reason)}</div>
              ${other ? `<div><button type="button" class="v6-btn-link" data-v6-select-node="${esc(other.id)}">跳转节点：${esc(other.label)}</button></div>` : ''}
            </li>`;
          }).join('')}</ul>`
        : '<div class="v6-mono">该节点当前无跨节点连线。</div>';

      drawerHtml = `<aside class="v6-drawer" aria-label="知识图谱节点详情抽屉">
        <div class="v6-bucket-head">
          <strong>节点详情抽屉</strong>
          <button type="button" class="v6-btn" data-v6-toggle-drawer>${viewState.drawerOpen ? '折叠详情' : '展开详情'}</button>
        </div>
        <div class="v6-chip-group">
          <span class="v6-pill ${sMeta.tone}">${esc(sMeta.label)} (${esc(selected.type)})</span>
          ${selected.section_key ? `<span class="v6-pill">${esc(selected.section_key)}</span>` : ''}
          ${selected.evidence_gap ? '<span class="v6-pill tone-warning">存在证据缺口</span>' : '<span class="v6-pill tone-success">无缺口标记</span>'}
          ${selected.invalidated ? '<span class="v6-pill tone-danger">跨版本失效受影响</span>' : ''}
        </div>
        <div>
          <strong style="font-size:14px">${esc(selected.label)}</strong>
          <p class="v6-claim-quote" style="margin-top:6px;font-size:12.5px">${esc(selected.summary)}</p>
        </div>
        <div class="v6-chip-group">
          ${selected.paragraph_id ? `<button type="button" class="v6-btn v6-btn-primary" data-v6-jump="${esc(selected.paragraph_id)}">定位原稿 (${esc(selected.paragraph_id)}) ↗</button>` : ''}
          ${selected.finding_id ? `<button type="button" class="v6-btn" data-v6-ticket="${esc(selected.finding_id)}">查看工单 ↗</button>` : ''}
        </div>
        ${viewState.drawerOpen ? `<div>
          <div class="v6-mono" style="margin-bottom:6px">关联可追溯边（${relEdges.length} 条 · 零虚构）</div>
          ${edgesHtml}
        </div>` : ''}
      </aside>`;
    }

    return `
      <div class="v6-toolbar">
        <div class="v6-chip-group" role="group" aria-label="12 类图谱节点筛选">
          ${typeChipsHtml}
        </div>
        <div class="v6-chip-group">
          <label class="v6-toggle-label">
            <input type="checkbox" id="v6-gap-toggle" ${viewState.highlightGaps ? 'checked' : ''}>
            <span>高亮证据缺口 (${kg.stats?.evidence_gap_count ?? 0})</span>
          </label>
          <button type="button" class="v6-btn" data-v6-reset-node-types>全选 12 类</button>
        </div>
      </div>
      <div class="v6-graph-layout">
        <div class="v6-graph-board">${lanesHtml}</div>
        ${drawerHtml}
      </div>
    `;
  }

  /* =========================================================================
   * Sub-tab 3: 跨版本证据失效检测
   * ========================================================================= */
  function renderInvalidationTab(data) {
    const st = getWorkspaceState();
    const prevBase = extractPreviousBaseline(st);
    const report = viewState.invData || data.invalidation_report || null;

    const actionBar = `<div class="v6-toolbar">
      <div class="v6-chip-group">
        <button type="button" class="v6-btn v6-btn-primary" data-v6-qasper-demo ${viewState.invLoading ? 'disabled' : ''}>
          ${viewState.invLoading ? '计算对比中…' : '一键演示 QASPER 修订证据失效对比'}
        </button>
        <button type="button" class="v6-btn" data-v6-compare-workspace ${(!prevBase || viewState.invLoading) ? 'disabled' : ''}>
          对比当前工作区基线${prevBase ? `（${esc(prevBase.sourceLabel)}）` : '（需先固定基线）'}
        </button>
      </div>
      ${report?.mode === 'qasper_demo' ? '<span class="v6-pill tone-accent">QASPER 实稿演示：mutated.zip → repaired.zip（0 模型调用）</span>' : ''}
    </div>`;

    if (viewState.invError) {
      return `${actionBar}<div class="v6-empty">${esc(viewState.invError)}</div>`;
    }

    if (!report) {
      return `${actionBar}
        <div class="v6-empty">
          点击「一键演示 QASPER 修订证据失效对比」立即体验真实论文从 mutated → repaired 的 8 类证据失效检测；
          或在「修订对照」页固定基线后导入修订稿，再点击「对比当前工作区基线」。
        </div>`;
    }

    const s = report.summary || {};
    const items = Array.isArray(report.invalidated_items) ? report.invalidated_items : [];
    const countsByType = report.counts_by_type || {};

    const typeFilterBtns = [
      `<button type="button" class="v6-filter-btn" data-v6-inv-filter="all" aria-pressed="${String(viewState.invTypeFilter === 'all')}">全部 (${items.length})</button>`,
      ...Object.keys(INVALIDATION_LABELS)
        .filter(t => (countsByType[t] || 0) > 0)
        .map(t => `<button type="button" class="v6-filter-btn" data-v6-inv-filter="${esc(t)}" aria-pressed="${String(viewState.invTypeFilter === t)}">${esc(INVALIDATION_LABELS[t])} (${countsByType[t]})</button>`),
    ].join('');

    const visibleItems = viewState.invTypeFilter === 'all'
      ? items
      : items.filter(it => it.invalidation_type === viewState.invTypeFilter);

    const listHtml = visibleItems.length
      ? `<div class="v6-inv-list">${visibleItems.map(it => {
          const sevTone = it.severity === 'high' ? 'tone-danger' : (it.severity === 'medium' ? 'tone-warning' : '');
          const triggered = viewState.recheckTriggeredIds.has(it.invalidation_id);
          return `<article class="v6-inv-card" data-v6-inv-id="${esc(it.invalidation_id)}">
            <div class="v6-claim-head">
              <div class="v6-chip-group">
                <strong>${esc(it.invalidation_id)}</strong>
                <span class="v6-pill ${sevTone}">${esc(SEVERITY_LABELS[it.severity] || it.severity)}</span>
                <span class="v6-pill tone-warning">${esc(it.invalidation_label || INVALIDATION_LABELS[it.invalidation_type] || it.invalidation_type)}</span>
                <span class="v6-mono">${esc(it.invalidation_type)}</span>
                ${it.claim_id ? `<span class="v6-pill tone-accent">主张 ${esc(it.claim_id)}</span>` : ''}
                ${(it.rebuttal_indices || []).length ? `<span class="v6-pill tone-danger">回复信条目 #${it.rebuttal_indices.map(i => i + 1).join(', #')}</span>` : ''}
              </div>
              <button type="button" class="v6-btn v6-btn-primary" data-v6-targeted-recheck="${esc(it.invalidation_id)}">
                ${triggered ? '已发起定向复核 ↻' : '发起定向复核'}
              </button>
            </div>
            <p class="v6-claim-quote">${esc(it.reason)}</p>
            <div class="v6-diff-grid">
              <div class="v6-diff-pane">
                <div class="v6-mono">修订前坐标：${esc(it.before_locator?.label || '—')}</div>
                <pre>${esc(it.before_excerpt || '—')}</pre>
              </div>
              <div class="v6-diff-pane">
                <div class="v6-mono">修订后坐标：${esc(it.after_locator?.label || '（已移除或未定位）')}</div>
                <pre>${esc(it.after_excerpt || '—')}</pre>
              </div>
            </div>
            <div class="v6-chip-group">
              <span class="v6-mono">建议动作：${esc(it.recommended_action)}</span>
            </div>
            ${(it.finding_ids || []).length ? `<div class="v6-chip-group">
              ${it.finding_ids.map(fid => `<button type="button" class="v6-btn-link" data-v6-ticket="${esc(fid)}">关联工单：${esc(fid)} ↗</button>`).join('')}
            </div>` : ''}
            ${triggered ? `<div class="v6-honesty">
              <strong>定向复核载荷已生成（auto_close_allowed = false）：</strong>
              段落 ${esc((it.targeted_recheck_payload?.paragraph_ids || []).join(', ') || '—')} ·
              工单 ${esc((it.targeted_recheck_payload?.finding_ids || []).join(', ') || '—')}。
              请通过确定性规则重算确认，系统不自动关闭任何工单。
            </div>` : ''}
          </article>`;
        }).join('')}</div>`
      : '<div class="v6-empty">两版材料在当前筛选维度下未检出证据失效事件。</div>';

    return `
      ${actionBar}
      <div class="v6-kpi-strip">
        <div class="v6-kpi"><span class="v6-kpi-label">检出失效事件</span><span class="v6-kpi-value">${esc(s.total_invalidations ?? items.length)}</span><span class="v6-kpi-sub">高风险 ${esc(s.high_severity_count ?? 0)} 项</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">受影响主张</span><span class="v6-kpi-value">${esc(s.affected_claim_count ?? 0)}</span><span class="v6-kpi-sub">需重新确认证据桶</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">受影响工单</span><span class="v6-kpi-value">${esc(s.affected_finding_count ?? 0)}</span><span class="v6-kpi-sub">严禁自动关闭</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">过期回复信条目</span><span class="v6-kpi-value">${esc(s.affected_rebuttal_count ?? 0)}</span><span class="v6-kpi-sub">需同步更新引文与数值</span></div>
      </div>
      <div class="v6-honesty">${esc(report.honesty_notice || '')}</div>
      <div class="v6-chip-group" role="group" aria-label="按失效类型筛选">${typeFilterBtns}</div>
      ${listHtml}
    `;
  }

  /* =========================================================================
   * Master Render & Event Binding
   * ========================================================================= */
  function render() {
    const panel = byId(PANEL_ID);
    if (!panel) return;
    const badge = byId('v6-status-pill');
    const body = byId('v6-panel-body');
    if (!body) return;

    if (viewState.loading && !viewState.data) {
      if (badge) badge.textContent = '计算中…';
      body.innerHTML = '<div class="v6-empty">正在本机确定性构建 V6 五桶证据智能、12 类科研知识图谱与失效监测（0 模型调用）…</div>';
      return;
    }

    if (viewState.error && !viewState.data) {
      if (badge) badge.textContent = '暂不可用';
      body.innerHTML = `<div class="v6-empty">
        <p style="margin:0 0 10px">${esc(viewState.error)}</p>
        <button type="button" class="v6-btn v6-btn-primary" data-v6-refresh>重新计算</button>
      </div>`;
      bindEvents(panel);
      return;
    }

    const data = viewState.data;
    if (!data && !viewState.invData && !viewState.invLoading && !viewState.invError) {
      if (badge) badge.textContent = '等待稿件';
      body.innerHTML = `<div class="v6-empty">
        <p style="margin:0 0 10px">载入稿件并完成预审后，将在此生成五类证据桶、透明可信度判定、12 类知识图谱与跨版本失效检测。</p>
        <button type="button" class="v6-btn v6-btn-primary" data-v6-qasper-demo>一键演示 QASPER 修订证据失效对比</button>
      </div>`;
      bindEvents(panel);
      return;
    }

    if (!data) {
      if (badge) badge.textContent = viewState.invLoading ? '对比计算中…' : 'QASPER 跨版本失效演示';
      body.innerHTML = renderInvalidationTab({invalidation_report: viewState.invData});
      bindEvents(panel);
      return;
    }

    if (badge) {
      badge.textContent = viewState.loading ? '刷新中…' : 'V6 离线确定性 · 无打分偏倚';
    }

    const s = data.summary || {};
    const invCount = (viewState.invData || data.invalidation_report)?.summary?.total_invalidations ?? s.invalidation_count ?? 0;

    const tabs = [
      {id: 'credibility', label: '证据可信度与五类证据桶', count: s.claim_count ?? 0},
      {id: 'graph', label: '交互式科研知识图谱（12 类节点）', count: `${s.graph_node_count ?? 0} 节点`},
      {id: 'invalidation', label: '跨版本证据失效检测', count: invCount},
    ];

    let tabHtml = '';
    if (viewState.activeTab === 'credibility') tabHtml = renderCredibilityTab(data);
    else if (viewState.activeTab === 'graph') tabHtml = renderGraphTab(data);
    else tabHtml = renderInvalidationTab(data);

    body.innerHTML = `
      <div class="v6-kpi-strip">
        <div class="v6-kpi"><span class="v6-kpi-label">结构化主张总数</span><span class="v6-kpi-value">${esc(s.claim_count ?? 0)}</span><span class="v6-kpi-sub">确定性核验 ${esc(s.verified_deterministic_count ?? 0)} 条</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">证据不足，暂不能确认</span><span class="v6-kpi-value">${esc(s.insufficient_evidence_count ?? 0)}</span><span class="v6-kpi-sub">无反证 ≠ 证据充分</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">检出确定性冲突</span><span class="v6-kpi-value">${esc(s.contradicted_count ?? 0)}</span><span class="v6-kpi-sub">待作者确认 ${esc(s.pending_author_count ?? 0)} 条</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">科研知识图谱规模</span><span class="v6-kpi-value">${esc(s.graph_node_count ?? 0)} / ${esc(s.graph_edge_count ?? 0)}</span><span class="v6-kpi-sub">覆盖 ${esc(s.graph_node_types_present ?? 0)} / 12 类真实节点</span></div>
        <div class="v6-kpi"><span class="v6-kpi-label">跨版本证据失效项</span><span class="v6-kpi-value">${esc(invCount)}</span><span class="v6-kpi-sub">仅触发定向复核，不自动关闭</span></div>
      </div>
      <div class="v6-honesty">${esc(data.honesty_notice || '')}</div>
      <div class="v6-tabs" role="tablist" aria-label="V6 证据智能子视图">
        ${tabs.map(t => `<button type="button" class="v6-tab" role="tab" data-v6-tab="${esc(t.id)}" aria-selected="${String(viewState.activeTab === t.id)}">
          <span>${esc(t.label)}</span>
          <span class="v6-tab-count">${esc(t.count)}</span>
        </button>`).join('')}
      </div>
      <div role="tabpanel">${tabHtml}</div>
    `;

    bindEvents(panel);
  }

  function bindEvents(panel) {
    panel.querySelectorAll('[data-v6-refresh]').forEach(btn => {
      btn.onclick = () => refresh(true);
    });
    panel.querySelectorAll('[data-v6-tab]').forEach(btn => {
      btn.onclick = () => {
        viewState.activeTab = btn.dataset.v6Tab;
        render();
      };
    });
    panel.querySelectorAll('[data-v6-cred-filter]').forEach(btn => {
      btn.onclick = () => {
        viewState.credFilter = btn.dataset.v6CredFilter;
        render();
      };
    });
    panel.querySelectorAll('[data-v6-toggle-claim]').forEach(btn => {
      btn.onclick = () => {
        const cid = btn.dataset.v6ToggleClaim;
        if (viewState.expandedClaims.has(cid)) viewState.expandedClaims.delete(cid);
        else viewState.expandedClaims.add(cid);
        render();
      };
    });
    panel.querySelectorAll('[data-v6-jump]').forEach(btn => {
      btn.onclick = () => jumpToParagraph(btn.dataset.v6Jump);
    });
    panel.querySelectorAll('[data-v6-ticket]').forEach(btn => {
      btn.onclick = () => revealFindingTicket(btn.dataset.v6Ticket);
    });
    panel.querySelectorAll('[data-v6-node-type]').forEach(btn => {
      btn.onclick = () => {
        const t = btn.dataset.v6NodeType;
        if (viewState.activeNodeTypes.has(t)) {
          if (viewState.activeNodeTypes.size > 1) viewState.activeNodeTypes.delete(t);
        } else {
          viewState.activeNodeTypes.add(t);
        }
        render();
      };
    });
    panel.querySelectorAll('[data-v6-reset-node-types]').forEach(btn => {
      btn.onclick = () => {
        viewState.activeNodeTypes = new Set(ALL_NODE_TYPES);
        viewState.highlightGaps = false;
        render();
      };
    });
    const gapToggle = byId('v6-gap-toggle');
    if (gapToggle) {
      gapToggle.onchange = () => {
        viewState.highlightGaps = Boolean(gapToggle.checked);
        render();
      };
    }
    panel.querySelectorAll('[data-v6-select-node]').forEach(btn => {
      btn.onclick = () => {
        viewState.selectedNodeId = btn.dataset.v6SelectNode;
        viewState.drawerOpen = true;
        render();
      };
    });
    panel.querySelectorAll('[data-v6-toggle-drawer]').forEach(btn => {
      btn.onclick = () => {
        viewState.drawerOpen = !viewState.drawerOpen;
        render();
      };
    });
    panel.querySelectorAll('[data-v6-qasper-demo]').forEach(btn => {
      btn.onclick = () => runInvalidationDemo();
    });
    panel.querySelectorAll('[data-v6-compare-workspace]').forEach(btn => {
      btn.onclick = () => compareWorkspaceBaseline();
    });
    panel.querySelectorAll('[data-v6-inv-filter]').forEach(btn => {
      btn.onclick = () => {
        viewState.invTypeFilter = btn.dataset.v6InvFilter;
        render();
      };
    });
    panel.querySelectorAll('[data-v6-targeted-recheck]').forEach(btn => {
      btn.onclick = () => triggerTargetedRecheck(btn.dataset.v6TargetedRecheck);
    });
    const searchInput = byId('v6-claim-search');
    if (searchInput) {
      searchInput.oninput = () => {
        const pos = searchInput.selectionStart;
        viewState.claimSearch = searchInput.value;
        render();
        const nextInput = byId('v6-claim-search');
        if (nextInput) {
          nextInput.focus();
          if (typeof pos === 'number') nextInput.setSelectionRange(pos, pos);
        }
      };
    }
  }

  /* =========================================================================
   * Mount & Lifecycle Observers (Strict Lazy Visibility + 140ms Debounce)
   * ========================================================================= */
  function placePanel(graphTab, panel) {
    const v5Panel = byId('v5-consistency-panel');
    if (v5Panel && v5Panel.parentNode === graphTab) {
      if (v5Panel.nextElementSibling !== panel) {
        v5Panel.insertAdjacentElement('afterend', panel);
      }
      return;
    }
    const evidenceChain = byId('evidence-chain');
    if (evidenceChain && evidenceChain.parentNode === graphTab) {
      if (panel.parentNode !== graphTab) {
        evidenceChain.insertAdjacentElement('afterend', panel);
      }
      return;
    }
    if (panel.parentNode !== graphTab) {
      graphTab.appendChild(panel);
    }
  }

  function ensureMounted() {
    injectScopedStyles();
    const graphTab = byId('graph-tab');
    if (!graphTab) return null;

    let panel = byId(PANEL_ID);
    if (!panel) {
      panel = document.createElement('section');
      panel.id = PANEL_ID;
      panel.setAttribute('aria-labelledby', 'v6-panel-title');
      panel.innerHTML = `
        <div class="v6-head">
          <div class="v6-head-copy">
            <span class="v6-eyebrow">V6 证据智能与科研知识图谱</span>
            <h2 id="v6-panel-title">五类证据桶 · 透明可信度 · 12 类知识图谱 · 跨版本失效监测</h2>
            <p>逐主张拆解直接/间接/反证/缺失/未核实五类证据，以透明布尔因子替代黑盒打分，并监测跨版本修订与回复信失效。</p>
          </div>
          <div class="v6-head-actions">
            <span class="v6-pill tone-accent" id="v6-status-pill">就绪</span>
            <button type="button" class="v6-btn" data-v6-refresh>刷新分析</button>
          </div>
        </div>
        <div class="v6-body" id="v6-panel-body"></div>
      `;
      panel.querySelector('[data-v6-refresh]')?.addEventListener('click', () => refresh(true));
    }

    placePanel(graphTab, panel);
    viewState.mounted = true;
    return panel;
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
          scheduleRefresh(140);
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

  window.lunhengV6EvidenceIntel = {
    refresh,
    runInvalidationDemo,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
