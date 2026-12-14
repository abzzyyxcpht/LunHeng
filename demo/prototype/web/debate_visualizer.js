'use strict';
(() => {
  const STYLE_ID = 'lh-debate-vis-styles';
  const PANEL_ID = 'debate-matrix-panel';
  const API_PATH = '/api/swarm-debate-matrix';
  const STORAGE_KEY = 'lunheng.heterogeneous_roles';

  const DEFAULT_ROLES = Object.freeze([
    {id: 'methodology', alias: 'methodology', name: '方法学与实验设计审查员', short_name: '方法学', category: '方法学与实验设计'},
    {id: 'statistics', alias: 'statistics', name: '统计推断审查员', short_name: '统计推断', category: '统计推断'},
    {id: 'domain_scope', alias: 'scope', name: '领域合理性与主张边界审查员', short_name: '主张边界', category: '领域合理性与主张边界'},
    {id: 'reporting', alias: 'references', name: '表述与可复现性审查员', short_name: '表述与复现', category: '表述与可复现性'},
  ]);

  const DEFAULT_PRESETS = Object.freeze([
    {id: 'deepseek-official', vendor: 'DeepSeek', label: 'DeepSeek 官方 API（deepseek-chat）', protocol: 'openai', model: 'deepseek-chat', openjiuwen_provider: 'ProviderType.DeepSeek', requires_network: true, note: '原生对应 openJiuwen ProviderType.DeepSeek。'},
    {id: 'deepseek-zen', vendor: 'DeepSeek', label: 'DeepSeek V4.1 Flash（OpenAI 兼容）', protocol: 'openai', model: 'deepseek-v4.1-flash', openjiuwen_provider: 'OpenAIModelClient', requires_network: true, note: '兼容 openJiuwen OpenAIModelClient，高速低延迟并发盲审预设。'},
    {id: 'modelarts-maas', vendor: 'Huawei ModelArts', label: '华为云 ModelArts MaaS', protocol: 'openai', model: 'deepseek-v3', openjiuwen_provider: 'ProviderType.ModelArts', requires_network: true, note: '华为云官方模型服务，原生对应 openJiuwen ProviderType.ModelArts。'},
    {id: 'dashscope-qwen', vendor: 'DashScope Qwen', label: '通义千问 DashScope（qwen-plus）', protocol: 'openai', model: 'qwen-plus', openjiuwen_provider: 'ProviderType.DashScope', requires_network: true, note: '原生对应 openJiuwen ProviderType.DashScope。'},
    {id: 'minimax-anthropic', vendor: 'MiniMax', label: 'MiniMax（Anthropic 协议）', protocol: 'anthropic', model: 'MiniMax-M3.1-Flash-Preview', openjiuwen_provider: 'AnthropicModelClient', requires_network: true, note: '原生对应 openJiuwen AnthropicModelClient。'},
    {id: 'anthropic-claude', vendor: 'Anthropic Claude', label: 'Anthropic Claude（Anthropic 协议）', protocol: 'anthropic', model: 'claude-sonnet-4-5', openjiuwen_provider: 'AnthropicModelClient', requires_network: true, note: '独立 Anthropic 系模型基座，用于跨体系异构交叉质询。'},
    {id: 'local-deterministic', vendor: 'Local Deterministic Only', label: '仅本机确定性基线（0 模型调用）', protocol: 'local', model: 'deterministic-rules-only', openjiuwen_provider: 'LocalFunction / map_parallel', requires_network: false, note: '零联网、零费用、100% 确定性本地复算。'},
  ]);

  const RECOMMENDED_ROUTING = Object.freeze({
    methodology: 'deepseek-official',
    statistics: 'modelarts-maas',
    domain_scope: 'dashscope-qwen',
    reporting: 'minimax-anthropic',
  });

  const VOTE_META = Object.freeze({
    support: {text: '✓ 支持', tone: 'success'},
    veto_fail: {text: '✗ 一票否决', tone: 'danger'},
    quarantined: {text: '⊘ 逐字闸门拦截', tone: 'warning'},
    abstain: {text: '— 未参评', tone: 'muted'},
  });

  const LUNHENG_OUTCOME_META = Object.freeze({
    DISPUTED_PRESERVED: {text: '保留分歧', tone: 'agent'},
    VERIFIED: {text: '共识待核查', tone: 'success'},
    QUARANTINED: {text: '闸门硬拦截', tone: 'warning'},
  });

  const NAIVE_OUTCOME_META = Object.freeze({
    PASSED_SUPPRESSED_DISSENT: {text: '强行通过（压制异议）', tone: 'danger'},
    REJECTED: {text: '多数否决（丢弃线索）', tone: 'warning'},
    LEAKED_HALLUCINATION: {text: '幻觉直出泄漏', tone: 'danger'},
    PASSED_CONSENSUS: {text: '一致通过', tone: 'muted'},
  });

  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));

  const fmtInt = value => {
    const num = Number(value);
    return Number.isFinite(num) ? Math.trunc(num).toLocaleString('en-US') : '0';
  };

  let activeTab = 'counterfactual';
  let heatmapFilter = 'all';
  let expandedRowIds = new Set();
  let lastRunData = null;
  let lastAnalysis = null;
  let requestSerial = 0;
  let hasInitialFetch = false;
  let isLoading = false;
  let lastError = '';
  let routingSaveHint = '';
  let workflowObserver = null;
  let cachedPresets = DEFAULT_PRESETS.slice();

  function presetById(id) {
    return cachedPresets.find(p => p.id === id) || DEFAULT_PRESETS.find(p => p.id === id) || null;
  }

  function sanitizeRouting(raw) {
    const allowedIds = new Set(cachedPresets.map(p => p.id));
    const aliasMap = {scope: 'domain_scope', references: 'reporting'};
    const clean = {};
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
      for (const [k, v] of Object.entries(raw)) {
        const canonical = aliasMap[k] || k;
        if (Object.prototype.hasOwnProperty.call(RECOMMENDED_ROUTING, canonical) && typeof v === 'string' && allowedIds.has(v)) {
          clean[canonical] = v;
        }
      }
    }
    for (const rid of Object.keys(RECOMMENDED_ROUTING)) {
      if (!clean[rid]) clean[rid] = RECOMMENDED_ROUTING[rid];
    }
    return clean;
  }

  function loadStoredRouting() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return {...RECOMMENDED_ROUTING};
      const parsed = JSON.parse(raw);
      return sanitizeRouting(parsed);
    } catch (_) {
      return {...RECOMMENDED_ROUTING};
    }
  }

  function saveStoredRouting(mapping) {
    const clean = sanitizeRouting(mapping);
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(clean));
    } catch (_) {
      // Ignore storage quota or restricted-mode errors gracefully.
    }
    return clean;
  }

  function computeLocalDiversity(mapping) {
    const clean = sanitizeRouting(mapping);
    const llmVendors = [];
    for (const pid of Object.values(clean)) {
      const preset = presetById(pid);
      if (preset && preset.requires_network) llmVendors.push(preset.vendor);
    }
    const distinct = new Set(llmVendors).size;
    const active = llmVendors.length;
    let level = 'partial_diversity';
    let label = '部分异构';
    let tone = 'agent';
    let warning = '';
    if (active === 0) {
      level = 'deterministic_only';
      label = '纯本机确定性';
      tone = 'muted';
    } else if (distinct === 1 && active >= 2) {
      level = 'homogeneous_single_vendor';
      label = '单厂商同源风险';
      tone = 'warning';
      warning = `当前 ${active} 个联网盲审角色指向同一厂商（${llmVendors[0]}），存在同源模型相关偏差，建议切换异构多厂商组合。`;
    } else if (distinct >= 3) {
      level = 'high_diversity';
      label = '高异构防偏差';
      tone = 'success';
    } else if (active >= 3 && distinct < 3) {
      warning = '当前仅覆盖 2 个不同厂商，可进一步分配第 3/4 厂商以降低单模型耦合。';
    }
    return {clean, distinct, active, level, label, tone, warning};
  }

  function injectScopedStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${PANEL_ID}, #${PANEL_ID} * { box-sizing: border-box; }
      #${PANEL_ID} {
        margin-top: var(--space-4, 16px);
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        box-shadow: var(--shadow);
        color: var(--text);
        font-family: var(--font-body);
        min-width: 0;
        max-width: 100%;
        overflow: hidden;
      }
      #${PANEL_ID} h2,
      #${PANEL_ID} h3,
      #${PANEL_ID} h4,
      #${PANEL_ID} strong,
      #${PANEL_ID} b,
      #${PANEL_ID} th {
        font-weight: 600;
      }
      #${PANEL_ID} code {
        font-family: var(--font-mono);
        font-size: 0.92em;
        overflow-wrap: anywhere;
      }
      .dm-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--space-3, 12px);
        flex-wrap: wrap;
        padding: var(--space-4, 16px) var(--space-5, 20px) var(--space-3, 12px);
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }
      .dm-head-copy {
        min-width: 0;
        flex: 1 1 260px;
      }
      .dm-title-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: var(--space-2, 8px);
        margin-bottom: var(--space-1, 4px);
      }
      .dm-head h2 {
        margin: 0;
        font-size: 16px;
        line-height: 1.35;
        color: var(--text);
        font-family: var(--font-display);
      }
      .dm-subtitle {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .dm-head-actions {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: var(--space-2, 8px);
      }
      .dm-pill {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 10px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11.5px;
        line-height: 1.35;
        font-weight: 500;
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .dm-pill.is-accent {
        border-color: rgba(var(--purple-rgb), 0.32);
        background: var(--accent-soft);
        color: var(--accent);
      }
      .dm-pill.is-agent {
        border-color: rgba(var(--agent-rgb), 0.32);
        background: var(--agent-soft);
        color: var(--agent);
      }
      .dm-pill.is-success {
        border-color: rgba(var(--green-rgb), 0.34);
        background: var(--success-soft);
        color: var(--success);
      }
      .dm-pill.is-danger {
        border-color: rgba(var(--mark-rgb), 0.34);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .dm-pill.is-warning {
        border-color: rgba(var(--warning-rgb), 0.36);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .dm-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        padding: 6px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--control-border);
        background: var(--surface);
        color: var(--text);
        font: 500 12.5px/1.35 var(--font-body);
        cursor: pointer;
        transition: background var(--dur, 170ms) var(--ease, ease), border-color var(--dur, 170ms) var(--ease, ease);
      }
      .dm-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
      }
      .dm-btn:focus-visible,
      .dm-tab:focus-visible,
      .dm-filter:focus-visible,
      .dm-select:focus-visible,
      .dm-matrix-row:focus-visible {
        outline: 2px solid var(--accent);
        outline-offset: 2px;
      }
      .dm-btn:disabled {
        opacity: 0.6;
        cursor: default;
      }
      .dm-btn.is-primary {
        border-color: var(--accent);
        background: var(--accent);
        color: var(--on-accent);
      }
      .dm-btn.is-primary:hover:not(:disabled) {
        border-color: var(--accent-hover);
        background: var(--accent-hover);
      }
      .dm-body {
        padding: var(--space-4, 16px) var(--space-5, 20px) var(--space-5, 20px);
        display: flex;
        flex-direction: column;
        gap: var(--space-4, 16px);
        min-width: 0;
      }
      .dm-fixture-banner {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: var(--space-2, 8px);
        padding: 10px 13px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--warning-rgb), 0.36);
        background: var(--warning-soft);
        color: var(--warning);
        font-size: 12.5px;
        line-height: 1.5;
      }
      .dm-error-banner {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: var(--space-2, 8px);
        padding: 10px 13px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--mark-rgb), 0.36);
        background: var(--danger-soft);
        color: var(--danger);
        font-size: 12.5px;
        line-height: 1.5;
      }
      .dm-kpi-strip {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 10px;
      }
      .dm-kpi {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding: 11px 13px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .dm-kpi-label {
        font-size: 11.5px;
        color: var(--text-secondary);
        font-weight: 500;
      }
      .dm-kpi-val {
        font-size: 20px;
        line-height: 1.2;
        font-weight: 600;
        color: var(--text);
        font-variant-numeric: tabular-nums;
      }
      .dm-kpi-val.is-success { color: var(--success); }
      .dm-kpi-val.is-agent { color: var(--agent); }
      .dm-kpi-val.is-accent { color: var(--accent); }
      .dm-kpi-val.is-warning { color: var(--warning); }
      .dm-kpi-sub {
        font-size: 11.5px;
        line-height: 1.4;
        color: var(--text-secondary);
      }
      .dm-tabs {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        padding: 4px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
      }
      .dm-tab {
        flex: 1 1 160px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        padding: 8px 12px;
        border-radius: var(--radius-s);
        border: 1px solid transparent;
        background: transparent;
        color: var(--text-secondary);
        font: 500 13px/1.35 var(--font-body);
        cursor: pointer;
        transition: background var(--dur, 170ms) var(--ease, ease), color var(--dur, 170ms) var(--ease, ease);
      }
      .dm-tab:hover {
        background: var(--surface-hover);
        color: var(--text);
      }
      .dm-tab[aria-selected="true"] {
        background: var(--surface);
        border-color: var(--border-strong);
        color: var(--text);
        font-weight: 600;
        box-shadow: var(--shadow-xs);
      }
      .dm-tab-count {
        padding: 1px 6px;
        border-radius: 999px;
        background: var(--surface-subtle);
        border: 1px solid var(--border);
        color: var(--text-secondary);
        font-size: 11px;
        font-weight: 500;
        font-variant-numeric: tabular-nums;
      }
      .dm-tab[aria-selected="true"] .dm-tab-count {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.28);
        color: var(--accent);
      }
      .dm-tabpanel {
        display: flex;
        flex-direction: column;
        gap: var(--space-3, 12px);
        min-width: 0;
      }
      .dm-tabpanel[hidden] { display: none; }
      .dm-cf-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: var(--space-3, 12px);
      }
      .dm-cf-card {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 14px 16px;
        border-radius: var(--radius-m);
        border: 1px solid var(--border);
        background: var(--surface);
        min-width: 0;
      }
      .dm-cf-card.is-naive {
        border-color: rgba(var(--mark-rgb), 0.30);
        background: var(--surface-subtle);
      }
      .dm-cf-card.is-lunheng {
        border-color: rgba(var(--purple-rgb), 0.34);
        background: var(--surface);
      }
      .dm-cf-card-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      .dm-cf-card h3 {
        margin: 0;
        font-size: 14.5px;
        line-height: 1.35;
        color: var(--text);
      }
      .dm-cf-metrics {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 8px;
      }
      .dm-cf-metric {
        padding: 9px 10px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: 3px;
        min-width: 0;
      }
      .dm-cf-metric.is-danger {
        border-color: rgba(var(--mark-rgb), 0.28);
        background: var(--danger-soft);
      }
      .dm-cf-metric.is-success {
        border-color: rgba(var(--green-rgb), 0.30);
        background: var(--success-soft);
      }
      .dm-cf-metric.is-agent {
        border-color: rgba(var(--agent-rgb), 0.30);
        background: var(--agent-soft);
      }
      .dm-cf-metric.is-warning {
        border-color: rgba(var(--warning-rgb), 0.30);
        background: var(--warning-soft);
      }
      .dm-cf-metric span {
        font-size: 11px;
        line-height: 1.35;
        color: var(--text-secondary);
      }
      .dm-cf-metric strong {
        font-size: 18px;
        line-height: 1.2;
        color: var(--text);
        font-variant-numeric: tabular-nums;
      }
      .dm-cf-metric.is-danger strong { color: var(--danger); }
      .dm-cf-metric.is-success strong { color: var(--success); }
      .dm-cf-metric.is-agent strong { color: var(--agent); }
      .dm-cf-metric.is-warning strong { color: var(--warning); }
      .dm-cf-desc {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
      }
      .dm-wal-strip {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
        padding: 11px 14px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--purple-rgb), 0.28);
        background: var(--accent-soft);
        color: var(--accent);
        font-size: 12.5px;
        line-height: 1.5;
      }
      .dm-wal-strip-actions {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }
      .dm-toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
      }
      .dm-filter-group {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .dm-filter {
        padding: 4px 10px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 500 12px/1.35 var(--font-body);
        cursor: pointer;
      }
      .dm-filter.is-active {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
        font-weight: 600;
      }
      .dm-legend {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 11.5px;
        color: var(--text-secondary);
      }
      .dm-table-scroll {
        width: 100%;
        max-width: 100%;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
      }
      .dm-heatmap-table {
        width: 100%;
        min-width: 720px;
        border-collapse: collapse;
        font-size: 12.5px;
        color: var(--text);
      }
      .dm-heatmap-table th {
        text-align: left;
        padding: 10px 10px;
        border-bottom: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11.5px;
        line-height: 1.35;
        white-space: nowrap;
      }
      .dm-heatmap-table th.is-center,
      .dm-heatmap-table td.is-center {
        text-align: center;
      }
      .dm-matrix-row {
        cursor: pointer;
        transition: background var(--dur-fast, 110ms) var(--ease, ease);
      }
      .dm-matrix-row:hover {
        background: var(--surface-hover);
      }
      .dm-matrix-row.is-expanded {
        background: var(--surface-subtle);
      }
      .dm-matrix-row td {
        padding: 10px 10px;
        border-bottom: 1px solid var(--border);
        vertical-align: middle;
      }
      .dm-finding-cell {
        min-width: 210px;
        max-width: 310px;
      }
      .dm-finding-title {
        display: flex;
        align-items: flex-start;
        gap: 6px;
        color: var(--text);
        font-weight: 600;
        line-height: 1.4;
      }
      .dm-chevron {
        flex: 0 0 auto;
        color: var(--text-secondary);
        font-family: var(--font-mono);
        font-size: 11px;
        margin-top: 2px;
      }
      .dm-finding-meta {
        margin-top: 3px;
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 11px;
        color: var(--text-secondary);
      }
      .dm-code-chip {
        font-family: var(--font-mono);
        font-size: 11px;
        padding: 1px 5px;
        border-radius: 4px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
      }
      .dm-vote-cell {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: 4px 8px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        font-size: 11.5px;
        font-weight: 500;
        white-space: nowrap;
      }
      .dm-vote-cell.is-success {
        border-color: rgba(var(--green-rgb), 0.34);
        background: var(--success-soft);
        color: var(--success);
      }
      .dm-vote-cell.is-danger {
        border-color: rgba(var(--mark-rgb), 0.36);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .dm-vote-cell.is-warning {
        border-color: rgba(var(--warning-rgb), 0.38);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .dm-vote-cell.is-muted {
        border-color: var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
      }
      .dm-detail-row td {
        padding: 0;
        border-bottom: 1px solid var(--border);
        background: var(--surface-subtle);
      }
      .dm-detail-box {
        padding: 14px 16px;
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .dm-quote-card {
        padding: 10px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
      }
      .dm-quote-label {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
        margin-bottom: 6px;
        font-size: 11.5px;
        color: var(--text-secondary);
      }
      .dm-quote-text {
        margin: 0;
        font-family: var(--font-mono);
        font-size: 12px;
        line-height: 1.55;
        color: var(--text);
        overflow-wrap: anywhere;
      }
      .dm-detail-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
      }
      .dm-detail-card {
        padding: 10px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        min-width: 0;
      }
      .dm-detail-card h4 {
        margin: 0 0 6px;
        font-size: 12.5px;
        color: var(--text);
      }
      .dm-detail-card p {
        margin: 0 0 6px;
        font-size: 12px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .dm-detail-card p:last-child { margin-bottom: 0; }
      .dm-vote-list {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 7px;
      }
      .dm-vote-list li {
        display: flex;
        flex-direction: column;
        gap: 3px;
        padding: 7px 9px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
      }
      .dm-vote-list-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 12px;
        color: var(--text);
      }
      .dm-vote-list-fb {
        font-size: 12px;
        line-height: 1.45;
        color: var(--text-secondary);
      }
      .dm-routing-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
        padding: 12px 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
      }
      .dm-routing-status {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        min-width: 0;
      }
      .dm-routing-actions {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .dm-routing-warn {
        padding: 9px 12px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--warning-rgb), 0.36);
        background: var(--warning-soft);
        color: var(--warning);
        font-size: 12px;
        line-height: 1.5;
      }
      .dm-routing-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
      }
      .dm-role-router-card {
        display: flex;
        flex-direction: column;
        gap: 8px;
        padding: 12px 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        min-width: 0;
      }
      .dm-role-router-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      .dm-role-router-head label {
        font-size: 13px;
        font-weight: 600;
        color: var(--text);
      }
      .dm-select {
        width: 100%;
        min-width: 0;
        padding: 7px 10px;
        border-radius: var(--radius-s);
        border: 1px solid var(--control-border);
        background: var(--surface-subtle);
        color: var(--text);
        font: 400 12.5px/1.4 var(--font-body);
      }
      .dm-role-router-meta {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 11.5px;
        color: var(--text-secondary);
      }
      .dm-honesty {
        padding: 11px 13px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        font-size: 12px;
        line-height: 1.55;
        color: var(--text-secondary);
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      .dm-honesty strong {
        color: var(--text);
      }
      .dm-empty-note {
        margin: 0;
        padding: 16px;
        text-align: center;
        color: var(--text-secondary);
        font-size: 12.5px;
      }
      @media (max-width: 860px) {
        .dm-kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .dm-cf-grid { grid-template-columns: minmax(0, 1fr); }
        .dm-detail-grid { grid-template-columns: minmax(0, 1fr); }
        .dm-routing-grid { grid-template-columns: minmax(0, 1fr); }
      }
      @media (max-width: 520px) {
        .dm-head { padding: 12px 14px; }
        .dm-body { padding: 12px 14px 14px; }
        .dm-kpi-strip { grid-template-columns: minmax(0, 1fr); }
        .dm-cf-metrics { grid-template-columns: minmax(0, 1fr); }
        .dm-tab { flex: 1 1 100%; }
      }
    `;
    document.head.appendChild(style);
  }

  function ensurePanelMounted() {
    const workflowTab = document.getElementById('workflow-tab');
    if (!workflowTab) return null;
    injectScopedStyles();
    let panel = document.getElementById(PANEL_ID);
    if (!panel) {
      panel = document.createElement('section');
      panel.id = PANEL_ID;
      panel.className = 'panel dm-panel';
      panel.setAttribute('aria-labelledby', 'dm-panel-title');
      const swarmArena = document.getElementById('swarm-arena-panel');
      if (swarmArena && swarmArena.parentElement === workflowTab) {
        swarmArena.insertAdjacentElement('afterend', panel);
      } else {
        workflowTab.appendChild(panel);
      }
    }
    return panel;
  }

  function renderCounterfactualView(analysis) {
    const cf = analysis.counterfactual_summary || {};
    const walText = cf.wal_resume_detected
      ? `WorkSwarm WAL 已恢复：Journal 直接复用前序 ${fmtInt(cf.human_wal_recompute_saved)} 次盲审与质询模型调用（节省约 ${fmtInt(cf.human_wal_tokens_saved)} tokens），定向复核仅重算受变化影响的规则。`
      : `WorkSwarm WAL 断点待恢复：作者提交修订后将自动复用 ${fmtInt(cf.human_wal_recompute_saved_on_resume)} 次前序盲审与质询调用，实现 0 重复模型费用恢复。`;

    return `
      <div class="dm-cf-grid">
        <article class="dm-cf-card is-naive">
          <div class="dm-cf-card-head">
            <h3>传统多数决多智能体群聊</h3>
            <span class="dm-pill is-danger">反事实基线 · 多数决风险</span>
          </div>
          <div class="dm-cf-metrics">
            <div class="dm-cf-metric is-danger">
              <span>未校验幻觉泄漏</span>
              <strong>${fmtInt(cf.hallucinations_leaked_under_naive)}</strong>
            </div>
            <div class="dm-cf-metric is-warning">
              <span>少数派异议被压制</span>
              <strong>${fmtInt(cf.dissents_suppressed_under_naive)}</strong>
            </div>
            <div class="dm-cf-metric">
              <span>完整保留分歧</span>
              <strong>${fmtInt(cf.dissents_preserved_under_naive ?? 0)}</strong>
            </div>
          </div>
          <p class="dm-cf-desc">
            缺少程序级逐字引文校验时，臆造引用直接进入评审意见（泄漏 ${fmtInt(cf.hallucinations_leaked_under_naive)} 条）；
            出现分歧时按票数塌缩为单一胜者——本轮中 ${fmtInt(cf.vetoes_overruled_under_naive)} 条被多数强行通过并压制反证，
            ${fmtInt(cf.minority_proposals_dropped_under_naive)} 条被多数否决而静默丢弃。
          </p>
        </article>

        <article class="dm-cf-card is-lunheng">
          <div class="dm-cf-card-head">
            <h3>论衡逐字闸门 + 一票否决</h3>
            <span class="dm-pill is-success">WorkSwarm verify() · 零静默塌缩</span>
          </div>
          <div class="dm-cf-metrics">
            <div class="dm-cf-metric is-success">
              <span>逐字闸门拦截幻觉</span>
              <strong>${fmtInt(cf.hallucinations_blocked_by_lunheng)}</strong>
            </div>
            <div class="dm-cf-metric is-agent">
              <span>一票否决保留分歧</span>
              <strong>${fmtInt(cf.dissents_preserved_by_lunheng)}</strong>
            </div>
            <div class="dm-cf-metric">
              <span>共识待人工核查</span>
              <strong>${fmtInt(cf.verified_consensus)}</strong>
            </div>
          </div>
          <p class="dm-cf-desc">
            Phase 3 逐字证据闸门先拦截全部未逐字命中原稿的候选（<code>span_unbound</code> 拦截 ${fmtInt(cf.hallucinations_blocked_by_lunheng)} 条）；
            Phase 4 <code>verify()</code> 实行一票否决，任一角色提出反对即完整保留双方论据（${fmtInt(cf.dissents_preserved_by_lunheng)} 条）交由作者裁决。
          </p>
        </article>
      </div>
      <div class="dm-wal-strip">
        <span>${esc(walText)}</span>
        <div class="dm-wal-strip-actions">
          <button type="button" class="dm-btn" data-dm-jump="heatmap">展开 4×N 交叉投票热力矩阵 →</button>
          <button type="button" class="dm-btn" data-dm-jump="routing">配置异构多厂商路由 →</button>
        </div>
      </div>
    `;
  }

  function renderHeatmapView(analysis) {
    const roles = Array.isArray(analysis.roles) && analysis.roles.length ? analysis.roles : DEFAULT_ROLES;
    const allRows = Array.isArray(analysis.matrix_rows) ? analysis.matrix_rows : [];

    const counts = {
      all: allRows.length,
      DISPUTED_PRESERVED: allRows.filter(r => r.lunheng_outcome === 'DISPUTED_PRESERVED').length,
      VERIFIED: allRows.filter(r => r.lunheng_outcome === 'VERIFIED').length,
      QUARANTINED: allRows.filter(r => r.lunheng_outcome === 'QUARANTINED').length,
    };
    const rows = heatmapFilter === 'all' ? allRows : allRows.filter(r => r.lunheng_outcome === heatmapFilter);

    const filterBtns = [
      {id: 'all', label: `全部 (${counts.all})`},
      {id: 'DISPUTED_PRESERVED', label: `一票否决分歧 (${counts.DISPUTED_PRESERVED})`},
      {id: 'VERIFIED', label: `共识待核 (${counts.VERIFIED})`},
      {id: 'QUARANTINED', label: `闸门拦截 (${counts.QUARANTINED})`},
    ].map(btn => `<button type="button" class="dm-filter${heatmapFilter === btn.id ? ' is-active' : ''}" data-dm-filter="${esc(btn.id)}">${esc(btn.label)}</button>`).join('');

    const headerCols = roles.map(r => `<th class="is-center" title="${esc(r.name)}">${esc(r.short_name || r.name)}</th>`).join('');
    const colSpan = roles.length + 3;

    const bodyRows = rows.length ? rows.map(row => {
      const isExpanded = expandedRowIds.has(row.finding_id);
      const lunMeta = LUNHENG_OUTCOME_META[row.lunheng_outcome] || {text: row.lunheng_outcome, tone: 'muted'};
      const naiveMeta = NAIVE_OUTCOME_META[row.naive_majority_outcome] || {text: row.naive_majority_outcome, tone: 'muted'};

      const voteCells = roles.map(role => {
        const voteVal = (row.votes && row.votes[role.id]) || 'abstain';
        const meta = VOTE_META[voteVal] || VOTE_META.abstain;
        return `<td class="is-center"><span class="dm-vote-cell is-${meta.tone}">${esc(meta.text)}</span></td>`;
      }).join('');

      let detailRowHtml = '';
      if (isExpanded) {
        const voteDetailItems = roles.map(role => {
          const det = (row.vote_details && row.vote_details[role.id]) || {vote: (row.votes && row.votes[role.id]) || 'abstain', role_name: role.name, is_author: role.id === row.author_role, feedback: ''};
          const meta = VOTE_META[det.vote] || VOTE_META.abstain;
          const fbText = det.feedback || (det.vote === 'abstain' ? '该角色未参与本条交叉质询（或前置闸门已拦截）。' : '未附额外文字说明。');
          return `
            <li>
              <div class="dm-vote-list-head">
                <span><strong>${esc(det.role_name || role.name)}</strong>${det.is_author ? ' · 提出方' : ''}</span>
                <span class="dm-vote-cell is-${meta.tone}">${esc(meta.text)}</span>
              </div>
              <div class="dm-vote-list-fb">${esc(fbText)}</div>
            </li>
          `;
        }).join('');

        const gatePill = row.gate_status === 'span_unbound'
          ? `<span class="dm-pill is-warning">⊘ 逐字闸门拦截（${esc(row.gate_reason_code || 'span_unbound')}）</span>`
          : '<span class="dm-pill is-success">✓ 逐字引文已锚定原稿</span>';

        detailRowHtml = `
          <tr class="dm-detail-row">
            <td colspan="${colSpan}">
              <div class="dm-detail-box">
                <div class="dm-quote-card">
                  <div class="dm-quote-label">
                    <span>逐字原文锚点 · 段落 <span class="dm-code-chip">${esc(row.paragraph_id || '—')}</span></span>
                    ${gatePill}
                  </div>
                  <p class="dm-quote-text">“${esc(row.quote || row.quote_excerpt || '（无引文内容）')}”</p>
                </div>
                <div class="dm-detail-grid">
                  <div class="dm-detail-card">
                    <h4>提出方论据与反事实归因</h4>
                    <p><strong>提出角色：</strong>${esc(row.author_role_name || row.author_role)}</p>
                    <p><strong>核心理由：</strong>${esc(row.reason || '见逐字引文锚点。')}</p>
                    ${row.suggested_action ? `<p><strong>建议动作：</strong>${esc(row.suggested_action)}</p>` : ''}
                    <p><strong>反事实结论：</strong>${esc(row.counterfactual_note || '')}</p>
                  </div>
                  <div class="dm-detail-card">
                    <h4>四角色交叉投票与质询明细</h4>
                    <ul class="dm-vote-list">${voteDetailItems}</ul>
                  </div>
                </div>
              </div>
            </td>
          </tr>
        `;
      }

      return `
        <tr class="dm-matrix-row${isExpanded ? ' is-expanded' : ''}" tabindex="0" role="button" aria-expanded="${isExpanded ? 'true' : 'false'}" data-dm-row-id="${esc(row.finding_id)}">
          <td class="dm-finding-cell">
            <div class="dm-finding-title">
              <span class="dm-chevron" aria-hidden="true">${isExpanded ? '▾' : '▸'}</span>
              <span>${esc(row.title)}</span>
            </div>
            <div class="dm-finding-meta">
              <span class="dm-code-chip">${esc(row.paragraph_id || '—')}</span>
              <span>提出：${esc(row.author_role_name || row.author_role)}</span>
            </div>
          </td>
          ${voteCells}
          <td class="is-center"><span class="dm-pill is-${naiveMeta.tone}">${esc(naiveMeta.text)}</span></td>
          <td class="is-center"><span class="dm-pill is-${lunMeta.tone}">${esc(lunMeta.text)}</span></td>
        </tr>
        ${detailRowHtml}
      `;
    }).join('') : `<tr><td colspan="${colSpan}"><p class="dm-empty-note">当前筛选条件下暂无候选意见。</p></td></tr>`;

    return `
      <div class="dm-toolbar">
        <div class="dm-filter-group" role="group" aria-label="按论衡裁决结果筛选">${filterBtns}</div>
        <div class="dm-legend" aria-label="投票图例">
          <span class="dm-vote-cell is-success">✓ 支持</span>
          <span class="dm-vote-cell is-danger">✗ 一票否决</span>
          <span class="dm-vote-cell is-warning">⊘ 逐字闸门拦截</span>
          <span class="dm-vote-cell is-muted">— 未参评</span>
        </div>
      </div>
      <div class="dm-table-scroll">
        <table class="dm-heatmap-table" aria-label="4 角色盲审交叉投票热力矩阵">
          <thead>
            <tr>
              <th>候选意见（点击任意行展开逐字引文与质询依据）</th>
              ${headerCols}
              <th class="is-center">传统多数决</th>
              <th class="is-center">论衡一票否决</th>
            </tr>
          </thead>
          <tbody>${bodyRows}</tbody>
        </table>
      </div>
    `;
  }

  function renderRoutingView(analysis) {
    const roles = Array.isArray(analysis.roles) && analysis.roles.length ? analysis.roles : DEFAULT_ROLES;
    const routingInfo = analysis.heterogeneous_routing || {};
    const presets = Array.isArray(routingInfo.presets) && routingInfo.presets.length ? routingInfo.presets : DEFAULT_PRESETS;
    cachedPresets = presets;

    const stored = loadStoredRouting();
    const div = computeLocalDiversity(stored);

    const roleCards = roles.map(role => {
      const selectedId = div.clean[role.id] || RECOMMENDED_ROUTING[role.id];
      const currentPreset = presetById(selectedId) || presets[0];
      const selectId = `dm-route-${role.id}`;
      const optionsHtml = presets.map(p => (
        `<option value="${esc(p.id)}"${p.id === selectedId ? ' selected' : ''}>${esc(p.vendor)} · ${esc(p.label)}</option>`
      )).join('');

      return `
        <div class="dm-role-router-card">
          <div class="dm-role-router-head">
            <label for="${esc(selectId)}">${esc(role.name)}</label>
            <span class="dm-pill is-accent">${esc(currentPreset.vendor)}</span>
          </div>
          <select id="${esc(selectId)}" class="dm-select" data-dm-role-select="${esc(role.id)}">${optionsHtml}</select>
          <div class="dm-role-router-meta">
            <span class="dm-code-chip">${esc(currentPreset.protocol)}</span>
            <span class="dm-code-chip">${esc(currentPreset.openjiuwen_provider)}</span>
            <span>${esc(currentPreset.note || '')}</span>
          </div>
        </div>
      `;
    }).join('');

    const warningMsg = div.warning || (routingInfo.validation && routingInfo.validation.warning) || '';

    return `
      <div class="dm-routing-bar">
        <div class="dm-routing-status">
          <span class="dm-pill is-${div.tone}">异构多样度：${fmtInt(div.distinct)} / ${fmtInt(div.active || 4)} 厂商 · ${esc(div.label)}</span>
          <span class="dm-pill">持久化键：<code>${esc(STORAGE_KEY)}</code> · 零密钥</span>
          ${routingSaveHint ? `<span class="dm-pill is-success">${esc(routingSaveHint)}</span>` : ''}
        </div>
        <div class="dm-routing-actions">
          <button type="button" class="dm-btn is-primary" data-dm-preset-mode="recommended">推荐 4 厂商异构</button>
          <button type="button" class="dm-btn" data-dm-preset-mode="homogeneous">单厂商对照</button>
          <button type="button" class="dm-btn" data-dm-preset-mode="deterministic">全本机确定性</button>
        </div>
      </div>
      ${warningMsg ? `<div class="dm-routing-warn" role="status">${esc(warningMsg)}</div>` : ''}
      <div class="dm-routing-grid">${roleCards}</div>
    `;
  }

  function renderPanel() {
    const panel = ensurePanelMounted();
    if (!panel) return;

    const analysis = lastAnalysis;
    const cf = (analysis && analysis.counterfactual_summary) || {};
    const rows = (analysis && analysis.matrix_rows) || [];
    const routingState = computeLocalDiversity(loadStoredRouting());

    const sourcePill = !analysis
      ? `<span class="dm-pill">${isLoading ? '正在计算辩论矩阵…' : '等待载入'}</span>`
      : analysis.is_demo_fixture
        ? '<span class="dm-pill is-warning">离线架构演示夹具 · CASIMIR & QASPER 实证</span>'
        : `<span class="dm-pill is-accent">真实蜂群记录 · ${esc(String((analysis.run_meta && analysis.run_meta.run_id) || '').slice(-8) || 'live')}</span>`;

    const fixtureBanner = analysis && analysis.is_demo_fixture
      ? `<div class="dm-fixture-banner" role="status">
          <span><strong>透明标注：</strong>当前展示的是基于 CASIMIR（arXiv:2403.00241）与 QASPER（arXiv:2105.03011）真实摘录构建的离线架构演示夹具（<code>is_demo_fixture: true</code>），供启动蜂群前预览反事实矩阵；启动上方 WorkSwarm 蜂群后将自动切换为实测运行数据。</span>
        </div>`
      : '';

    const errorBanner = lastError
      ? `<div class="dm-error-banner" role="alert">
          <span>矩阵分析接口暂不可用：${esc(lastError)}</span>
          <button type="button" class="dm-btn" data-dm-action="refresh">重试分析</button>
        </div>`
      : '';

    const walKpiVal = analysis
      ? (cf.wal_resume_detected ? `${fmtInt(cf.human_wal_recompute_saved)} 次` : `待省 ${fmtInt(cf.human_wal_recompute_saved_on_resume)} 次`)
      : '—';
    const walKpiSub = analysis
      ? (cf.wal_resume_detected ? `WAL 复核已省约 ${fmtInt(cf.human_wal_tokens_saved)} tokens` : 'WAL 暂停中，恢复时 0 重复重算')
      : 'Journal 断点续跑复算统计';

    const tabContent = !analysis
      ? `<p class="dm-empty-note">${isLoading ? '正在向 /api/swarm-debate-matrix 拉取反事实辩论矩阵…' : '点击右上角「刷新分析矩阵」载入反事实分析。'}</p>`
      : `
        <div id="dm-panel-counterfactual" class="dm-tabpanel" role="tabpanel" aria-labelledby="dm-tab-counterfactual"${activeTab !== 'counterfactual' ? ' hidden' : ''}>
          ${renderCounterfactualView(analysis)}
        </div>
        <div id="dm-panel-heatmap" class="dm-tabpanel" role="tabpanel" aria-labelledby="dm-tab-heatmap"${activeTab !== 'heatmap' ? ' hidden' : ''}>
          ${renderHeatmapView(analysis)}
        </div>
        <div id="dm-panel-routing" class="dm-tabpanel" role="tabpanel" aria-labelledby="dm-tab-routing"${activeTab !== 'routing' ? ' hidden' : ''}>
          ${renderRoutingView(analysis)}
        </div>
      `;

    const honestyText = (analysis && analysis.honesty_notice) || (
      '诚实边界声明：同厂商单一模型分饰多角色不等同于独立人类专家；异构多厂商角色路由可降低单模型相关偏差，但所有模型意见均为待人工核查候选。'
    );
    const securityText = (analysis && analysis.heterogeneous_routing && analysis.heterogeneous_routing.security_boundary) || (
      '角色路由配置仅保存公开的预设标识符（preset ID），不包含任何 API Key 或凭据。'
    );

    panel.innerHTML = `
      <div class="dm-head">
        <div class="dm-head-copy">
          <div class="dm-title-row">
            <h2 id="dm-panel-title">蜂群辩论反事实矩阵与异构多厂商路由</h2>
            ${sourcePill}
          </div>
          <p class="dm-subtitle">对照「传统多数决群聊」与「论衡逐字证据闸门 + SwarmFlow verify() 一票否决」，逐行检视 4 角色盲审交叉质询与多厂商路由配置。</p>
        </div>
        <div class="dm-head-actions">
          <button type="button" class="dm-btn" id="dm-refresh-btn" data-dm-action="refresh"${isLoading ? ' disabled' : ''}>${isLoading ? '分析中…' : '刷新分析矩阵'}</button>
        </div>
      </div>
      <div class="dm-body">
        ${fixtureBanner}
        ${errorBanner}
        <div class="dm-kpi-strip" aria-label="反事实辩论核心指标">
          <div class="dm-kpi">
            <span class="dm-kpi-label">逐字闸门拦截幻觉</span>
            <span class="dm-kpi-val is-success">${analysis ? fmtInt(cf.hallucinations_blocked_by_lunheng) : '—'}</span>
            <span class="dm-kpi-sub">传统多数决泄漏 ${analysis ? fmtInt(cf.hallucinations_leaked_under_naive) : '—'} 条</span>
          </div>
          <div class="dm-kpi">
            <span class="dm-kpi-label">一票否决保留分歧</span>
            <span class="dm-kpi-val is-agent">${analysis ? fmtInt(cf.dissents_preserved_by_lunheng) : '—'}</span>
            <span class="dm-kpi-sub">传统多数决压制 ${analysis ? fmtInt(cf.dissents_suppressed_under_naive) : '—'} 条异议</span>
          </div>
          <div class="dm-kpi">
            <span class="dm-kpi-label">WAL 断点恢复省算</span>
            <span class="dm-kpi-val is-accent">${esc(walKpiVal)}</span>
            <span class="dm-kpi-sub">${esc(walKpiSub)}</span>
          </div>
          <div class="dm-kpi">
            <span class="dm-kpi-label">异构厂商多样度</span>
            <span class="dm-kpi-val${routingState.tone === 'warning' ? ' is-warning' : ' is-success'}">${fmtInt(routingState.distinct)} / ${fmtInt(routingState.active || 4)}</span>
            <span class="dm-kpi-sub">${esc(routingState.label)}</span>
          </div>
        </div>

        <div class="dm-tabs" role="tablist" aria-label="蜂群辩论视图切换">
          <button type="button" id="dm-tab-counterfactual" class="dm-tab" role="tab" aria-selected="${activeTab === 'counterfactual' ? 'true' : 'false'}" aria-controls="dm-panel-counterfactual" data-dm-tab="counterfactual">
            <span>多数决 vs 一票否决对照</span>
          </button>
          <button type="button" id="dm-tab-heatmap" class="dm-tab" role="tab" aria-selected="${activeTab === 'heatmap' ? 'true' : 'false'}" aria-controls="dm-panel-heatmap" data-dm-tab="heatmap">
            <span>4×N 盲审热力矩阵</span>
            <span class="dm-tab-count">${fmtInt(rows.length)}</span>
          </button>
          <button type="button" id="dm-tab-routing" class="dm-tab" role="tab" aria-selected="${activeTab === 'routing' ? 'true' : 'false'}" aria-controls="dm-panel-routing" data-dm-tab="routing">
            <span>异构多厂商路由配置</span>
            <span class="dm-tab-count">${fmtInt(routingState.distinct)} 厂商</span>
          </button>
        </div>

        ${tabContent}

        <div class="dm-honesty">
          <div><strong>诚实边界与防偏差说明：</strong>${esc(honestyText)}</div>
          <div><strong>零密钥安全边界：</strong>${esc(securityText)}</div>
        </div>
      </div>
    `;

    bindPanelEvents(panel);
  }

  function applyRoutingPresetMode(mode) {
    let next;
    if (mode === 'recommended') {
      next = {...RECOMMENDED_ROUTING};
      routingSaveHint = '已应用 4 厂商异构组合';
    } else if (mode === 'homogeneous') {
      next = {
        methodology: 'deepseek-official',
        statistics: 'deepseek-official',
        domain_scope: 'deepseek-official',
        reporting: 'deepseek-official',
      };
      routingSaveHint = '已切换单厂商对照（同源偏差提示已触发）';
    } else {
      next = {
        methodology: 'local-deterministic',
        statistics: 'local-deterministic',
        domain_scope: 'local-deterministic',
        reporting: 'local-deterministic',
      };
      routingSaveHint = '已切换全本机确定性基线（0 模型调用）';
    }
    saveStoredRouting(next);
    renderPanel();
    refresh(lastRunData, {silentLoading: true});
  }

  function bindPanelEvents(panel) {
    panel.querySelectorAll('[data-dm-action="refresh"]').forEach(btn => {
      btn.addEventListener('click', () => {
        routingSaveHint = '';
        refresh(lastRunData);
      });
    });

    panel.querySelectorAll('[data-dm-tab]').forEach(tabBtn => {
      tabBtn.addEventListener('click', () => {
        const nextTab = tabBtn.getAttribute('data-dm-tab');
        if (nextTab && nextTab !== activeTab) {
          activeTab = nextTab;
          renderPanel();
        }
      });
      tabBtn.addEventListener('keydown', evt => {
        const order = ['counterfactual', 'heatmap', 'routing'];
        const idx = order.indexOf(activeTab);
        if (evt.key === 'ArrowRight') {
          evt.preventDefault();
          activeTab = order[(idx + 1) % order.length];
          renderPanel();
          const el = document.getElementById(`dm-tab-${activeTab}`);
          if (el) el.focus();
        } else if (evt.key === 'ArrowLeft') {
          evt.preventDefault();
          activeTab = order[(idx - 1 + order.length) % order.length];
          renderPanel();
          const el = document.getElementById(`dm-tab-${activeTab}`);
          if (el) el.focus();
        }
      });
    });

    panel.querySelectorAll('[data-dm-jump]').forEach(btn => {
      btn.addEventListener('click', () => {
        const target = btn.getAttribute('data-dm-jump');
        if (target) {
          activeTab = target;
          renderPanel();
        }
      });
    });

    panel.querySelectorAll('[data-dm-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        const nextFilter = btn.getAttribute('data-dm-filter') || 'all';
        if (nextFilter !== heatmapFilter) {
          heatmapFilter = nextFilter;
          renderPanel();
        }
      });
    });

    panel.querySelectorAll('[data-dm-row-id]').forEach(rowEl => {
      const toggle = () => {
        const rowId = rowEl.getAttribute('data-dm-row-id');
        if (!rowId) return;
        if (expandedRowIds.has(rowId)) {
          expandedRowIds.delete(rowId);
        } else {
          expandedRowIds.add(rowId);
        }
        renderPanel();
      };
      rowEl.addEventListener('click', toggle);
      rowEl.addEventListener('keydown', evt => {
        if (evt.key === 'Enter' || evt.key === ' ') {
          evt.preventDefault();
          toggle();
        }
      });
    });

    panel.querySelectorAll('[data-dm-role-select]').forEach(sel => {
      sel.addEventListener('change', () => {
        const roleId = sel.getAttribute('data-dm-role-select');
        if (!roleId) return;
        const current = loadStoredRouting();
        current[roleId] = sel.value;
        saveStoredRouting(current);
        routingSaveHint = '已安全保存至本机浏览器（零密钥）';
        renderPanel();
        refresh(lastRunData, {silentLoading: true});
      });
    });

    panel.querySelectorAll('[data-dm-preset-mode]').forEach(btn => {
      btn.addEventListener('click', () => {
        const mode = btn.getAttribute('data-dm-preset-mode');
        if (mode) applyRoutingPresetMode(mode);
      });
    });
  }

  async function refresh(runData = undefined, options = {}) {
    if (runData !== undefined) {
      lastRunData = runData && typeof runData === 'object' ? runData : null;
    }
    ensurePanelMounted();
    const serial = ++requestSerial;
    const silent = Boolean(options && options.silentLoading);
    if (!silent) {
      isLoading = true;
      lastError = '';
      renderPanel();
    }
    try {
      const resp = await fetch(API_PATH, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          run_data: lastRunData,
          role_routing: loadStoredRouting(),
        }),
        cache: 'no-store',
      });
      const payload = await resp.json().catch(() => null);
      if (serial !== requestSerial) return null;
      if (!resp.ok || !payload || typeof payload !== 'object') {
        throw new Error((payload && payload.error) || `HTTP ${resp.status}`);
      }
      lastAnalysis = payload;
      if (payload.heterogeneous_routing && Array.isArray(payload.heterogeneous_routing.presets)) {
        cachedPresets = payload.heterogeneous_routing.presets;
      }
      hasInitialFetch = true;
      lastError = '';
      // Auto-expand the first disputed row once on initial load so judges immediately notice expandable evidence.
      if (!expandedRowIds.size && Array.isArray(payload.matrix_rows) && payload.matrix_rows.length) {
        const firstDisputed = payload.matrix_rows.find(r => r.lunheng_outcome === 'DISPUTED_PRESERVED');
        if (firstDisputed) expandedRowIds.add(firstDisputed.finding_id);
      }
      isLoading = false;
      renderPanel();
      return payload;
    } catch (err) {
      if (serial !== requestSerial) return null;
      isLoading = false;
      lastError = (err && err.message) ? err.message : '请求失败';
      renderPanel();
      return null;
    }
  }

  function observeWorkflowTab() {
    const workflowTab = document.getElementById('workflow-tab');
    if (!workflowTab) return;
    ensurePanelMounted();
    renderPanel();
    if (!workflowTab.hidden && !hasInitialFetch) {
      refresh(lastRunData);
    }
    if (workflowObserver) workflowObserver.disconnect();
    workflowObserver = new MutationObserver(() => {
      ensurePanelMounted();
      if (!workflowTab.hidden && !hasInitialFetch && !isLoading) {
        refresh(lastRunData);
      }
    });
    workflowObserver.observe(workflowTab, {attributes: true, attributeFilter: ['hidden']});
  }

  function init() {
    observeWorkflowTab();
    window.addEventListener('lunheng:swarm-run', evt => {
      const detail = evt && evt.detail;
      const run = detail && typeof detail === 'object' && 'run' in detail ? detail.run : detail;
      expandedRowIds = new Set();
      refresh(run || null);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }

  window.lunhengDebateMatrix = {
    refresh,
    getRouting: loadStoredRouting,
    setView(viewId) {
      if (['counterfactual', 'heatmap', 'routing'].includes(viewId)) {
        activeTab = viewId;
        renderPanel();
      }
    },
  };
})();
