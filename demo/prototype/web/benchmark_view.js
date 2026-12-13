'use strict';
(() => {
  const STYLE_ID = 'lh-benchmark-view-styles';
  const MOUNT_ID = 'benchmark-replay-mount';
  const API_PATH = '/api/benchmark-telemetry';

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const fmtPct = (v, digits = 0) => (typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—');
  const fmtNum = v => (typeof v === 'number' && Number.isFinite(v) ? v.toLocaleString('en-US') : '—');
  const fmtFloat = (v, digits = 1) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '—');

  const STAGE_META = Object.freeze({
    connectivity: {label: 'LLM 握手', short: '握手', tone: 'agent'},
    evolution: {label: '经验自演进', short: '经验', tone: 'accent'},
    react_tool: {label: 'ReAct 工具', short: '工具', tone: 'accent'},
    rail_audit: {label: '逐字护栏', short: '护栏', tone: 'success'},
    swarm_blind_review: {label: '四角色蜂群', short: '蜂群', tone: 'agent'},
    swarm_wal: {label: 'WAL 闭环', short: 'WAL', tone: 'success'},
  });

  const TOOL_SHORT_LABEL = Object.freeze({
    connectivity_probe: '握手',
    react_llm: '经验',
    inspect_manuscript_span: '精读',
    query_audit_experience: '记忆',
    compute_verified_facts: '复算',
    search_counterevidence: '反证',
    run_deterministic_check: '规则',
    propose_verbatim_patch: '补丁',
    'audit_citations + after_invoke': '护栏',
    'parallel_blind_roles + verify()': '蜂群',
    'human() WAL checkpoint': 'WAL',
  });

  const FIELD_LABELS = Object.freeze({
    model: '模型',
    provider: '服务商',
    protocol: '协议',
    elapsed_ms: '握手耗时 (ms)',
    input_tokens: '输入 Tokens',
    output_tokens: '输出 Tokens',
    operator_id: '演进算子',
    evolution_version: '演进版本',
    approved_experiences: '已批准经验',
    context_max_tokens: '上下文上限',
    context_compressed: '上下文压缩',
    tool_name: '工具名',
    call_index: '工具调用序号',
    rail_budget: '护栏预算消耗',
    rail_gate: '白名单校验',
    patches_verified: '逐字补丁校验',
    citations_verified: '逐字引文通过',
    citations_rejected: '幻觉引文拦截',
    authority_violations: '越权表述拦截',
    framework_trace_steps: '框架轨迹总步',
    tokens: 'Token 实耗',
    blind_roles: '盲审角色数',
    gate_passed: '逐字闸门通过',
    rejected_unbound: '未绑定拦截',
    verified_count: '交叉核实数',
    disputed_count: '保留分歧数',
    budget_tokens: '蜂群预算实耗',
    started_status: '暂停状态',
    resumed_status: '恢复终态',
    history_versions: 'WAL 历史版本',
    budget_remaining: '剩余预算 Tokens',
    budget_capped: '触发熔断',
  });

  let cachedTelemetry = null;
  let inFlight = null;
  let mountedContainer = null;
  let ecoObserver = null;

  const playerState = {
    stepIndex: 0,
    playing: false,
    fast: false,
    timerId: null,
  };

  function injectScopedStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      .bm-root, .bm-root * { box-sizing: border-box; }
      .bm-root {
        display: flex;
        flex-direction: column;
        gap: 18px;
        width: 100%;
        max-width: 100%;
        min-width: 0;
        color: var(--ink);
        font-family: var(--font-body);
      }
      .bm-panel {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: var(--radius-m);
        box-shadow: var(--shadow);
        overflow: hidden;
        min-width: 0;
      }
      .bm-panel-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 12px;
        flex-wrap: wrap;
        padding: 16px 18px 12px;
        border-bottom: 1px solid var(--line);
        background: var(--surface);
      }
      .bm-panel-head h2 {
        margin: 0 0 4px;
        font-size: 16px;
        line-height: 1.35;
        font-weight: 650;
        color: var(--ink);
      }
      .bm-panel-head p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-muted, var(--ink-3));
      }
      .bm-panel-head code {
        font-family: var(--font-mono);
        font-size: 11.5px;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .bm-panel-body {
        padding: 16px 18px 18px;
        display: flex;
        flex-direction: column;
        gap: 14px;
        min-width: 0;
      }
      .bm-badge-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }
      .bm-chip {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 9px;
        border-radius: 999px;
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font: 500 11.5px/1.35 var(--font-body);
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .bm-chip.is-accent {
        border-color: rgba(var(--purple-rgb), 0.30);
        background: var(--accent-soft);
        color: var(--accent);
      }
      .bm-chip.is-agent {
        border-color: rgba(var(--agent-rgb), 0.30);
        background: var(--agent-soft);
        color: var(--agent);
      }
      .bm-chip.is-success {
        border-color: rgba(var(--green-rgb), 0.32);
        background: var(--success-soft);
        color: var(--success);
      }
      .bm-chip.is-warning {
        border-color: rgba(var(--warning-rgb), 0.36);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .bm-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 10px;
      }
      .bm-kpi-card {
        display: flex;
        flex-direction: column;
        gap: 3px;
        padding: 11px 13px;
        border-radius: var(--radius-s);
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .bm-kpi-card span {
        font-size: 11.5px;
        color: var(--text-muted, var(--ink-3));
      }
      .bm-kpi-card strong {
        font: 650 16px/1.25 var(--font-mono);
        color: var(--ink);
        overflow-wrap: anywhere;
      }
      .bm-kpi-card small {
        font-size: 11.5px;
        line-height: 1.4;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .bm-player-controls {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
        padding: 10px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--line);
        background: var(--surface-subtle);
      }
      .bm-btn-group {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
      }
      .bm-ctrl-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 5px;
        padding: 6px 11px;
        min-height: 32px;
        border-radius: 7px;
        border: 1px solid var(--border-strong);
        background: var(--surface);
        color: var(--ink);
        font: 500 12.5px/1.2 var(--font-body);
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
      }
      .bm-ctrl-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--accent);
      }
      .bm-ctrl-btn.is-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
        font-weight: 600;
      }
      .bm-ctrl-btn.is-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
      }
      .bm-ctrl-btn:disabled {
        opacity: 0.45;
        cursor: not-allowed;
      }
      .bm-scrubber-wrap {
        display: flex;
        align-items: center;
        gap: 10px;
        flex: 1 1 200px;
        min-width: 0;
      }
      .bm-scrubber {
        width: 100%;
        min-width: 0;
        accent-color: var(--accent);
        cursor: pointer;
      }
      .bm-step-counter {
        font: 600 12px/1 var(--font-mono);
        color: var(--text-secondary);
        white-space: nowrap;
      }
      .bm-step-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(76px, 1fr));
        gap: 6px;
      }
      .bm-step-pill {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 2px;
        padding: 6px 8px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface);
        color: var(--text-secondary);
        cursor: pointer;
        text-align: left;
        min-width: 0;
        transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
      }
      .bm-step-pill:hover {
        border-color: var(--border-strong);
        background: var(--surface-hover);
      }
      .bm-step-pill.is-done {
        border-color: rgba(var(--green-rgb), 0.30);
        background: color-mix(in srgb, var(--success-soft) 42%, var(--surface));
      }
      .bm-step-pill.is-active {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
        box-shadow: 0 0 0 1px rgba(var(--purple-rgb), 0.20);
      }
      .bm-step-pill b {
        font: 650 11px/1.1 var(--font-mono);
      }
      .bm-step-pill span {
        font-size: 11px;
        line-height: 1.25;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        max-width: 100%;
      }
      .bm-spotlight {
        padding: 14px 16px;
        border-radius: var(--radius-s);
        border: 1px solid rgba(var(--purple-rgb), 0.28);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 10px;
        min-width: 0;
      }
      .bm-spotlight-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
      }
      .bm-spotlight h3 {
        margin: 0;
        font-size: 15px;
        line-height: 1.4;
        color: var(--ink);
        overflow-wrap: anywhere;
      }
      .bm-spotlight-summary {
        margin: 0;
        font-size: 13px;
        line-height: 1.6;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .bm-kv-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
        gap: 8px;
      }
      .bm-kv-item {
        padding: 7px 10px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 0;
      }
      .bm-kv-item span {
        font-size: 11px;
        color: var(--text-muted, var(--ink-3));
      }
      .bm-kv-item code {
        font: 600 12px/1.35 var(--font-mono);
        color: var(--ink);
        overflow-wrap: anywhere;
      }
      .bm-excerpt-box {
        padding: 10px 12px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface);
        font-size: 12.5px;
        line-height: 1.6;
        color: var(--ink);
        overflow-wrap: anywhere;
      }
      .bm-excerpt-box b {
        display: block;
        margin-bottom: 4px;
        font-size: 11.5px;
        color: var(--accent);
      }
      .bm-role-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 8px;
      }
      .bm-role-card {
        padding: 8px 10px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: 3px;
        min-width: 0;
      }
      .bm-role-card b { font-size: 12px; color: var(--ink); overflow-wrap: anywhere; }
      .bm-role-card span { font: 600 12px/1.2 var(--font-mono); color: var(--success); }
      .bm-budget-meter {
        display: flex;
        flex-direction: column;
        gap: 5px;
        padding: 9px 11px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface);
      }
      .bm-budget-meter-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
        font-size: 12px;
        color: var(--text-secondary);
      }
      .bm-budget-meter-head code {
        font-family: var(--font-mono);
        color: var(--ink);
      }
      .bm-budget-track {
        width: 100%;
        height: 7px;
        border-radius: 999px;
        background: var(--surface-hover);
        overflow: hidden;
      }
      .bm-budget-fill {
        height: 100%;
        border-radius: 999px;
        background: var(--agent);
      }
      .bm-trace-foot {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
        padding-top: 8px;
        border-top: 1px dashed var(--line);
        font-size: 11.5px;
        color: var(--text-muted, var(--ink-3));
      }
      .bm-trace-foot code {
        font-family: var(--font-mono);
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .bm-log-details {
        border: 1px solid var(--line);
        border-radius: var(--radius-s);
        background: var(--surface);
        padding: 9px 12px;
      }
      .bm-log-details summary {
        cursor: pointer;
        font-size: 12.5px;
        font-weight: 600;
        color: var(--text-secondary);
      }
      .bm-log-list {
        margin: 10px 0 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .bm-log-row {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px 10px;
        width: 100%;
        padding: 7px 10px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        color: var(--ink);
        text-align: left;
        cursor: pointer;
        font: 12px/1.45 var(--font-body);
      }
      .bm-log-row:hover { border-color: var(--border-strong); }
      .bm-log-row.is-active {
        border-color: var(--accent);
        background: var(--accent-soft);
      }
      .bm-log-row code {
        font-family: var(--font-mono);
        font-size: 11.5px;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }

      /* Section B: Corpus + Soak + Before/After + Honesty */
      .bm-scorecard-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
      }
      .bm-score-card {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .bm-score-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
      }
      .bm-score-head h3 {
        margin: 0;
        font-size: 14px;
        line-height: 1.35;
        color: var(--ink);
      }
      .bm-stat-list {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 7px;
      }
      .bm-stat-cell {
        padding: 7px 9px;
        border-radius: 6px;
        border: 1px solid var(--line);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 0;
      }
      .bm-stat-cell span {
        font-size: 11px;
        color: var(--text-muted, var(--ink-3));
      }
      .bm-stat-cell strong {
        font: 650 14px/1.25 var(--font-mono);
        color: var(--ink);
        overflow-wrap: anywhere;
      }
      .bm-callout-warn {
        padding: 9px 11px;
        border-radius: 7px;
        border: 1px solid rgba(var(--warning-rgb), 0.38);
        background: var(--warning-soft);
        color: var(--ink);
        font-size: 12px;
        line-height: 1.5;
        overflow-wrap: anywhere;
      }
      .bm-callout-warn b {
        display: block;
        margin-bottom: 3px;
        color: var(--warning);
      }
      .bm-callout-warn code {
        font-family: var(--font-mono);
        font-size: 11px;
        overflow-wrap: anywhere;
      }
      .bm-paper-details {
        border: 1px solid var(--line);
        border-radius: 7px;
        background: var(--surface);
        padding: 7px 10px;
        font-size: 12px;
      }
      .bm-paper-details summary {
        cursor: pointer;
        font-weight: 600;
        color: var(--text-secondary);
      }
      .bm-paper-list {
        margin: 8px 0 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .bm-paper-list li {
        padding: 6px 8px;
        border-radius: 6px;
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 2px;
        overflow-wrap: anywhere;
      }
      .bm-paper-list li b {
        font: 600 11.5px/1.3 var(--font-mono);
        color: var(--accent);
      }
      .bm-paper-list li span {
        font-size: 12px;
        color: var(--ink);
      }
      .bm-paper-list li small {
        font-size: 11px;
        color: var(--text-muted, var(--ink-3));
      }

      /* Responsive Before/After Matrix (zero horizontal overflow down to 320px) */
      .bm-matrix-wrap {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .bm-matrix-title {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 6px;
      }
      .bm-matrix-title h3 {
        margin: 0;
        font-size: 14px;
        color: var(--ink);
      }
      .bm-matrix-head {
        display: grid;
        grid-template-columns: minmax(150px, 0.85fr) minmax(0, 1fr) minmax(0, 1.25fr);
        gap: 10px;
        padding: 8px 12px;
        border-radius: 7px;
        border: 1px solid var(--line);
        background: var(--surface-hover);
        font-size: 12px;
        font-weight: 600;
        color: var(--text-secondary);
      }
      .bm-matrix-row {
        display: grid;
        grid-template-columns: minmax(150px, 0.85fr) minmax(0, 1fr) minmax(0, 1.25fr);
        gap: 10px;
        padding: 11px 12px;
        border-radius: 8px;
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .bm-matrix-cell {
        display: flex;
        flex-direction: column;
        gap: 4px;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
        min-width: 0;
        overflow-wrap: anywhere;
      }
      .bm-matrix-cell strong {
        color: var(--ink);
        font-size: 13px;
      }
      .bm-matrix-cell.is-enhanced {
        color: var(--ink);
      }
      .bm-matrix-mobile-label {
        display: none;
        font-size: 11px;
        font-weight: 600;
        color: var(--text-muted, var(--ink-3));
      }
      .bm-source-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
        margin-top: 3px;
      }
      .bm-source-pills code {
        padding: 2px 6px;
        border-radius: 5px;
        border: 1px solid var(--line);
        background: var(--surface);
        font: 10.5px/1.3 var(--font-mono);
        color: var(--text-muted, var(--ink-3));
        overflow-wrap: anywhere;
      }

      /* Honesty Boundary Disclosures */
      .bm-honesty-box {
        padding: 12px 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--line);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .bm-honesty-box h3 {
        margin: 0;
        font-size: 13.5px;
        color: var(--ink);
      }
      .bm-honesty-list {
        margin: 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .bm-honesty-list li {
        display: flex;
        align-items: flex-start;
        gap: 8px;
        font-size: 12.5px;
        line-height: 1.55;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .bm-honesty-num {
        flex: none;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-width: 22px;
        height: 20px;
        padding: 0 5px;
        border-radius: 999px;
        border: 1px solid var(--line);
        background: var(--surface);
        color: var(--accent);
        font: 650 11px/1 var(--font-mono);
      }

      @media (max-width: 1120px) {
        .bm-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .bm-scorecard-grid { grid-template-columns: 1fr; }
        .bm-role-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      @media (max-width: 760px) {
        .bm-panel-head, .bm-panel-body { padding-inline: 12px; }
        .bm-matrix-head { display: none; }
        .bm-matrix-row { grid-template-columns: 1fr; gap: 8px; }
        .bm-matrix-mobile-label { display: block; }
        .bm-kpi-grid { grid-template-columns: 1fr; }
        .bm-role-grid { grid-template-columns: 1fr; }
      }
      @media (max-width: 420px) {
        .bm-stat-list { grid-template-columns: 1fr; }
        .bm-step-strip { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      }
      @media (prefers-reduced-motion: reduce) {
        .bm-root * { transition: none !important; animation: none !important; }
      }
    `;
    document.head.appendChild(style);
  }

  function stopPlayback() {
    playerState.playing = false;
    if (playerState.timerId !== null) {
      clearInterval(playerState.timerId);
      playerState.timerId = null;
    }
  }

  async function fetchBenchmarkTelemetry(force = false) {
    if (cachedTelemetry && !force) return cachedTelemetry;
    if (inFlight && !force) return inFlight;

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    inFlight = fetch(API_PATH, {
      method: 'GET',
      headers: {Accept: 'application/json'},
      signal: controller.signal,
    })
      .then(async res => {
        if (!res.ok) {
          throw new Error(`基准遥测接口返回 HTTP ${res.status}`);
        }
        const payload = await res.json();
        cachedTelemetry = payload;
        return payload;
      })
      .finally(() => {
        clearTimeout(timer);
        inFlight = null;
      });
    return inFlight;
  }

  function renderReplayActiveSection(container, replay) {
    const steps = replay.trace_steps || [];
    if (!steps.length) return;
    const idx = Math.max(0, Math.min(playerState.stepIndex, steps.length - 1));
    playerState.stepIndex = idx;
    const step = steps[idx];
    const stageInfo = STAGE_META[step.stage] || {label: step.stage, short: step.stage, tone: 'accent'};

    const playBtn = container.querySelector('[data-bm-action="toggle-play"]');
    if (playBtn) {
      playBtn.textContent = playerState.playing ? '⏸ 暂停' : '▶ 自动回放';
      playBtn.setAttribute('aria-pressed', String(playerState.playing));
    }
    const prevBtn = container.querySelector('[data-bm-action="prev"]');
    const nextBtn = container.querySelector('[data-bm-action="next"]');
    if (prevBtn) prevBtn.disabled = idx <= 0;
    if (nextBtn) nextBtn.disabled = idx >= steps.length - 1;

    const speedBtn = container.querySelector('[data-bm-action="speed"]');
    if (speedBtn) speedBtn.textContent = playerState.fast ? '1.8× 速度' : '1.0× 速度';

    const scrubber = container.querySelector('[data-bm-scrubber]');
    if (scrubber) {
      scrubber.max = String(Math.max(0, steps.length - 1));
      scrubber.value = String(idx);
    }
    const counter = container.querySelector('[data-bm-step-counter]');
    if (counter) {
      const stateTag = playerState.playing ? '回放中' : (idx === steps.length - 1 ? '已完成' : '已定格');
      counter.textContent = `${String(idx + 1).padStart(2, '0')} / ${String(steps.length).padStart(2, '0')} · ${stateTag}`;
    }

    container.querySelectorAll('[data-bm-step]').forEach(btn => {
      const sIdx = Number(btn.dataset.bmStep);
      btn.classList.toggle('is-active', sIdx === idx);
      btn.classList.toggle('is-done', sIdx < idx);
      btn.setAttribute('aria-current', sIdx === idx ? 'step' : 'false');
    });

    const spotlight = container.querySelector('[data-bm-spotlight]');
    if (spotlight) {
      const entries = Object.entries(step.evidence_fields || {}).filter(([, val]) => val !== null && val !== undefined && val !== '');
      const kvHtml = entries.length
        ? `<div class="bm-kv-grid">${entries.map(([k, val]) => `
            <div class="bm-kv-item">
              <span>${esc(FIELD_LABELS[k] || k)}</span>
              <code>${esc(typeof val === 'boolean' ? (val ? 'true' : 'false') : val)}</code>
            </div>`).join('')}</div>`
        : '';

      const answerHtml = step.stage === 'rail_audit' && replay.answer_preview
        ? `<div class="bm-excerpt-box">
            <b>deepseek-v4.1-flash 实测调查结论原文（摘自 live_deepseek_e2e.json → investigator.answer_preview）</b>
            ${esc(replay.answer_preview)}
          </div>`
        : '';

      let swarmHtml = '';
      if ((step.stage === 'swarm_blind_review' || step.stage === 'swarm_wal') && Array.isArray(replay.swarm_blind_roles) && replay.swarm_blind_roles.length) {
        const pct = replay.swarm_budget > 0 ? Math.min(100, (replay.swarm_tokens_used / replay.swarm_budget) * 100) : 0;
        swarmHtml = `
          <div class="bm-role-grid">
            ${replay.swarm_blind_roles.map(r => `
              <div class="bm-role-card">
                <b>${esc(r.name)}</b>
                <span>通过 ${esc(r.accepted)} · 拦截 ${esc(r.rejected)}</span>
              </div>`).join('')}
          </div>
          <div class="bm-budget-meter">
            <div class="bm-budget-meter-head">
              <span>WorkSwarm BudgetLedger 预算守护（capped = ${esc(String(replay.swarm_budget_capped))}）</span>
              <code>${fmtNum(replay.swarm_tokens_used)} / ${fmtNum(replay.swarm_budget)} tokens（余 ${fmtNum(replay.swarm_budget_remaining)}）</code>
            </div>
            <div class="bm-budget-track"><div class="bm-budget-fill" style="width:${pct.toFixed(1)}%"></div></div>
          </div>`;
      }

      spotlight.innerHTML = `
        <div class="bm-spotlight-head">
          <div class="bm-badge-row">
            <span class="bm-chip is-${esc(stageInfo.tone)}">STEP ${String(step.step).padStart(2, '0')} · ${esc(step.badge || stageInfo.label)}</span>
            <span class="bm-chip">${esc(step.component)}</span>
          </div>
          <span class="bm-chip ${step.status === 'pass' ? 'is-success' : 'is-warning'}">${step.status === 'pass' ? '✓ 实测通过' : '⚠ 需留意'}</span>
        </div>
        <h3>${esc(step.title)}</h3>
        <p class="bm-spotlight-summary">${esc(step.summary)}</p>
        ${kvHtml}
        ${answerHtml}
        ${swarmHtml}
        <div class="bm-trace-foot">
          <span>调用标识：<code>${esc(step.tool)}</code></span>
          <span>证据溯源：<code>${esc(step.source_pointer)}</code></span>
        </div>`;
    }

    const logList = container.querySelector('[data-bm-log-list]');
    const logSummary = container.querySelector('[data-bm-log-summary]');
    if (logSummary) {
      logSummary.textContent = `已回放轨迹明细（当前展开至第 ${idx + 1} / ${steps.length} 步，点击任意步可跳转）`;
    }
    if (logList) {
      logList.innerHTML = steps.slice(0, idx + 1).map((s, sIdx) => `
        <li>
          <button type="button" class="bm-log-row ${sIdx === idx ? 'is-active' : ''}" data-bm-jump="${sIdx}">
            <span><b>#${String(s.step).padStart(2, '0')}</b> ${esc(s.title)}</span>
            <code>${esc(s.tool)}</code>
          </button>
        </li>`).join('');
      logList.querySelectorAll('[data-bm-jump]').forEach(btn => {
        btn.addEventListener('click', () => {
          stopPlayback();
          playerState.stepIndex = Number(btn.dataset.bmJump);
          renderReplayActiveSection(container, replay);
        });
      });
    }
  }

  function startPlayback(container, replay) {
    const steps = replay.trace_steps || [];
    if (!steps.length) return;
    stopPlayback();
    if (playerState.stepIndex >= steps.length - 1) {
      playerState.stepIndex = 0;
    }
    playerState.playing = true;
    renderReplayActiveSection(container, replay);
    const delay = playerState.fast ? 850 : 1450;
    playerState.timerId = setInterval(() => {
      if (!document.body.contains(container)) {
        stopPlayback();
        return;
      }
      if (playerState.stepIndex >= steps.length - 1) {
        stopPlayback();
        renderReplayActiveSection(container, replay);
        return;
      }
      playerState.stepIndex += 1;
      renderReplayActiveSection(container, replay);
    }, delay);
  }

  function buildReplayPanelHtml(replay) {
    if (!replay || !replay.available || !(replay.trace_steps || []).length) {
      return `
        <section class="bm-panel" aria-labelledby="bm-replay-title">
          <div class="bm-panel-head">
            <div>
              <h2 id="bm-replay-title">实测真机 ReAct 轨迹回放播放器</h2>
              <p>未找到 <code>demo/evidence/subproject_a/live_deepseek_e2e.json</code>，当前以优雅降级模式展示。</p>
            </div>
            <span class="bm-chip is-warning">轨迹证据缺失</span>
          </div>
        </section>`;
    }

    const steps = replay.trace_steps;
    return `
      <section class="bm-panel" aria-labelledby="bm-replay-title">
        <div class="bm-panel-head">
          <div>
            <h2 id="bm-replay-title">实测真机 ReAct 轨迹交互回放（${esc(replay.model)} · CASIMIR 2403-00241）</h2>
            <p>直接回放固化实测记录 <code>${esc(replay.source_file)}</code> · 零 API 密钥、零隐藏联网调用 · 逐步核验工具调用、逐字引文护栏与 WAL 闭环。</p>
          </div>
          <div class="bm-badge-row">
            <span class="bm-chip is-success">真实录制 · ${steps.length} 步</span>
            <span class="bm-chip is-agent">零密钥离线可播</span>
          </div>
        </div>
        <div class="bm-panel-body">
          <div class="bm-kpi-grid">
            <div class="bm-kpi-card">
              <span>实机模型与握手</span>
              <strong>${esc(replay.model)}</strong>
              <small>连通耗时 ${fmtNum(replay.probe_ms)} ms · ${esc(replay.protocol || 'openai')}</small>
            </div>
            <div class="bm-kpi-card">
              <span>ReAct 自主工具调用</span>
              <strong>${esc(replay.tool_calls)} 次（${esc(replay.unique_tools)}/6 工具）</strong>
              <small>护栏上限 ${esc(replay.max_tool_calls)} 次 · ${esc(replay.raw_trace_steps_count)} 框架轨迹步</small>
            </div>
            <div class="bm-kpi-card">
              <span>VerbatimEvidenceRail</span>
              <strong>${esc(replay.citations_verified)} / ${esc(replay.citations_checked)} 引文通过</strong>
              <small>${esc(replay.citations_rejected)} 幻觉拦截 · ${esc(replay.authority_violations)} 越权 · ${esc(replay.patches_verified)} 逐字补丁</small>
            </div>
            <div class="bm-kpi-card">
              <span>WorkSwarm 双轨蜂群</span>
              <strong>${esc(replay.swarm_passed)} / ${esc(replay.swarm_candidates)} 锚定</strong>
              <small>预算 ${fmtNum(replay.swarm_tokens_used)} / ${fmtNum(replay.swarm_budget)} · ${esc(replay.swarm_started_status)} → ${esc(replay.swarm_resumed_status)}</small>
            </div>
          </div>

          <div class="bm-player-controls" role="region" aria-label="ReAct 轨迹回放控制条">
            <div class="bm-btn-group">
              <button type="button" class="bm-ctrl-btn is-primary" data-bm-action="toggle-play" aria-pressed="false">▶ 自动回放</button>
              <button type="button" class="bm-ctrl-btn" data-bm-action="prev">⏮ 上一步</button>
              <button type="button" class="bm-ctrl-btn" data-bm-action="next">⏭ 单步</button>
              <button type="button" class="bm-ctrl-btn" data-bm-action="reset">↺ 重置</button>
              <button type="button" class="bm-ctrl-btn" data-bm-action="speed" title="切换自动回放倍速">1.0× 速度</button>
            </div>
            <div class="bm-scrubber-wrap">
              <input type="range" class="bm-scrubber" data-bm-scrubber min="0" max="${Math.max(0, steps.length - 1)}" value="0" aria-label="轨迹回放步骤进度条">
              <span class="bm-step-counter" data-bm-step-counter>01 / ${String(steps.length).padStart(2, '0')}</span>
            </div>
          </div>

          <div class="bm-step-strip" role="group" aria-label="轨迹关键节点">
            ${steps.map((s, i) => {
              const shortLabel = TOOL_SHORT_LABEL[s.tool] || (STAGE_META[s.stage]?.short || s.stage);
              return `<button type="button" class="bm-step-pill" data-bm-step="${i}" title="${esc(s.title)}">
                <b>${String(s.step).padStart(2, '0')}</b>
                <span>${esc(shortLabel)}</span>
              </button>`;
            }).join('')}
          </div>

          <div class="bm-spotlight" data-bm-spotlight aria-live="polite"></div>

          <details class="bm-log-details">
            <summary data-bm-log-summary>已回放轨迹明细</summary>
            <ol class="bm-log-list" data-bm-log-list></ol>
          </details>
        </div>
      </section>`;
  }

  function buildPaperListHtml(cases, isDev) {
    if (!Array.isArray(cases) || !cases.length) return '';
    return `
      <details class="bm-paper-details">
        <summary>查看本组 ${cases.length} 篇开放许可论文明细</summary>
        <ul class="bm-paper-list">
          ${cases.map(c => {
            const cellNote = isDev && c.cells_total !== null
              ? ` · 单元格溯源 ${c.cells_bound}/${c.cells_total}`
              : '';
            const msNote = isDev && typeof c.elapsed_ms === 'number'
              ? ` · ${fmtFloat(c.elapsed_ms, 0)} ms`
              : '';
            return `<li>
              <b>arXiv:${esc(c.arxiv || c.id)} ${c.license ? `· ${esc(c.license)}` : ''}</b>
              <span>${esc(c.title)}</span>
              <small>检出 ${c.detected ? '✓' : '✗'} · 定位 ${c.localized ? '✓' : '✗'} · 关闭 ${c.closed ? '✓' : '✗'} · 确定性 ${c.deterministic ? '✓' : '✗'} · 原稿确认 ${esc(c.unmodified_confirmed)}${esc(cellNote)}${esc(msNote)}</small>
            </li>`;
          }).join('')}
        </ul>
      </details>`;
  }

  function buildScorecardPanelHtml(data) {
    const corpus = data.open_corpus || {};
    const dev = corpus.dev_v2 || {};
    const ho = corpus.holdout_v1 || {};
    const soak = data.soak_stability || {};
    const matrix = data.before_after_matrix || [];
    const boundaries = data.honesty_boundaries || [];
    const qb = ho.qualifier_boundary || null;

    const devCardHtml = dev.available
      ? `
        <article class="bm-score-card">
          <div class="bm-score-head">
            <h3>开发组 v2（Dev Cohort）</h3>
            <span class="bm-chip is-accent">${esc(dev.papers)} 篇独立统计</span>
          </div>
          <div class="bm-stat-list">
            <div class="bm-stat-cell"><span>探针检出 / 定位 / 关闭</span><strong>${fmtPct(dev.target_detection_rate, 0)}</strong></div>
            <div class="bm-stat-cell"><span>表格单元格溯源率</span><strong>${fmtPct(dev.cell_coverage, 2)}</strong></div>
            <div class="bm-stat-cell"><span>溯源绑定单元格</span><strong>${fmtNum(dev.cells_bound)} / ${fmtNum(dev.cells_total)}</strong></div>
            <div class="bm-stat-cell"><span>单篇平均耗时</span><strong>${fmtFloat(dev.wallclock_ms_per_paper, 1)} ms</strong></div>
            <div class="bm-stat-cell"><span>未修改原稿确认工单</span><strong>${esc(dev.unmodified_confirmed_findings)}</strong></div>
            <div class="bm-stat-cell"><span>外部模型调用</span><strong>${esc(dev.provider_calls)} 次</strong></div>
          </div>
          ${buildPaperListHtml(dev.cases, true)}
        </article>`
      : `<article class="bm-score-card"><h3>开发组 v2</h3><p class="bm-spotlight-summary">未找到 dev_v2_final.json。</p></article>`;

    const holdoutCardHtml = ho.available
      ? `
        <article class="bm-score-card">
          <div class="bm-score-head">
            <h3>冻结组 v1（Holdout Cohort）</h3>
            <span class="bm-chip is-agent">${esc(ho.papers)} 篇 · 零现场调参</span>
          </div>
          <div class="bm-stat-list">
            <div class="bm-stat-cell"><span>探针检出 / 定位 / 关闭</span><strong>${fmtPct(ho.target_detection_rate, 0)}</strong></div>
            <div class="bm-stat-cell"><span>跨次运行确定性</span><strong>${fmtPct(ho.determinism_rate, 0)}</strong></div>
            <div class="bm-stat-cell"><span>未修改原稿确认工单</span><strong>${esc(ho.unmodified_confirmed_findings)} 条</strong></div>
            <div class="bm-stat-cell"><span>外部模型调用</span><strong>${esc(ho.provider_calls)} 次</strong></div>
          </div>
          ${qb ? `
            <div class="bm-callout-warn">
              <b>诚实边界披露：${esc(qb.paper_short)} (${esc(qb.paper_id)}) 限定词误报</b>
              <div>位置：<code>${esc(qb.paragraph_id)}</code> · <code>${esc(qb.source_path)}:${esc(qb.source_line)}</code>（工单 <code>${esc(qb.finding_id)}</code>）</div>
              <div>${esc(qb.rationale)}</div>
            </div>` : ''}
          ${buildPaperListHtml(ho.cases, false)}
        </article>`
      : `<article class="bm-score-card"><h3>冻结组 v1</h3><p class="bm-spotlight-summary">未找到 holdout_final.json。</p></article>`;

    const soakCardHtml = soak.available
      ? `
        <article class="bm-score-card">
          <div class="bm-score-head">
            <h3>30 分钟连续稳定性回执</h3>
            <span class="bm-chip ${soak.passed ? 'is-success' : 'is-warning'}">${soak.passed ? '✓ 30 分钟 PASS' : '未通过'}</span>
          </div>
          <div class="bm-stat-list">
            <div class="bm-stat-cell"><span>连续运行时长</span><strong>${fmtFloat(soak.elapsed_seconds, 1)} s</strong></div>
            <div class="bm-stat-cell"><span>累计执行轮次</span><strong>${fmtNum(soak.cycles)} 轮</strong></div>
            <div class="bm-stat-cell"><span>运行异常 / 报错</span><strong>${esc(soak.errors_count)}</strong></div>
            <div class="bm-stat-cell"><span>评委原生 UI 烟测</span><strong>${esc(soak.judges_count)} 位评委</strong></div>
            <div class="bm-stat-cell"><span>外部模型调用</span><strong>${esc(soak.provider_calls)} 次</strong></div>
            <div class="bm-stat-cell"><span>成品进程终态</span><strong>${soak.launcher_alive_at_end ? '存活 Alive' : '已退出'}</strong></div>
          </div>
          <div class="bm-excerpt-box">
            <b>验证说明（soak-30min-final.json）</b>
            评委配置：${esc((soak.judges || []).join(' / '))} · 满足 30 分钟要求：${soak.meets_competition_30_minutes ? '是' : '否'}（${fmtFloat(soak.elapsed_minutes, 2)} 分钟）
          </div>
        </article>`
      : `<article class="bm-score-card"><h3>30 分钟连续稳定性</h3><p class="bm-spotlight-summary">未找到 soak-30min-final.json。</p></article>`;

    const matrixHtml = matrix.length
      ? `
        <div class="bm-matrix-wrap">
          <div class="bm-matrix-title">
            <h3>引入 openJiuwen 7 项能力前后实测对照（4 项证据化维度）</h3>
            <span class="bm-chip">每一行均绑定磁盘实测 JSON</span>
          </div>
          <div class="bm-matrix-head" aria-hidden="true">
            <span>能力维度</span>
            <span>纯规则 / 单轮提示词</span>
            <span>+openJiuwen 7 项能力（实测结果）</span>
          </div>
          ${matrix.map(row => `
            <article class="bm-matrix-row">
              <div class="bm-matrix-cell">
                <span class="bm-matrix-mobile-label">能力维度</span>
                <strong>${esc(row.dimension)}</strong>
                <div class="bm-source-pills">
                  ${(row.evidence_sources || []).map(src => `<code>${esc(src.split('/').pop())}</code>`).join('')}
                </div>
              </div>
              <div class="bm-matrix-cell">
                <span class="bm-matrix-mobile-label">${esc(row.baseline_label || '纯规则 / 单轮提示词')}</span>
                <span>${esc(row.baseline)}</span>
              </div>
              <div class="bm-matrix-cell is-enhanced">
                <span class="bm-matrix-mobile-label">${esc(row.enhanced_label || '+openJiuwen 7 项能力')}</span>
                <span>${esc(row.with_openjiuwen)}</span>
              </div>
            </article>`).join('')}
        </div>`
      : '';

    const honestyHtml = boundaries.length
      ? `
        <div class="bm-honesty-box">
          <h3>诚实口径与评测边界声明（不混合口径 · 不夸大外推）</h3>
          <ol class="bm-honesty-list">
            ${boundaries.map((line, i) => `
              <li>
                <span class="bm-honesty-num">${String(i + 1).padStart(2, '0')}</span>
                <span>${esc(line)}</span>
              </li>`).join('')}
          </ol>
        </div>`
      : '';

    return `
      <section class="bm-panel" aria-labelledby="bm-scorecard-title">
        <div class="bm-panel-head">
          <div>
            <h2 id="bm-scorecard-title">${esc(corpus.total_papers || 8)} 篇公开语料评测 · 30 分钟稳定性 · openJiuwen 前后对照记分卡</h2>
            <p>所有指标均直接解析仓库实测 JSON（零静态编造、零隐藏联网调用），开发组与冻结组严格分栏呈报。</p>
          </div>
          <div class="bm-badge-row">
            <span class="bm-chip is-warning">开发组 v2 与冻结组 v1 分开统计</span>
            <span class="bm-chip is-warning">不外推自然论文全量召回率</span>
          </div>
        </div>
        <div class="bm-panel-body">
          <div class="bm-scorecard-grid">
            ${devCardHtml}
            ${holdoutCardHtml}
            ${soakCardHtml}
          </div>
          ${matrixHtml}
          ${honestyHtml}
        </div>
      </section>`;
  }

  function bindReplayEvents(container, replay) {
    const steps = replay?.trace_steps || [];
    if (!steps.length) return;

    const playBtn = container.querySelector('[data-bm-action="toggle-play"]');
    const prevBtn = container.querySelector('[data-bm-action="prev"]');
    const nextBtn = container.querySelector('[data-bm-action="next"]');
    const resetBtn = container.querySelector('[data-bm-action="reset"]');
    const speedBtn = container.querySelector('[data-bm-action="speed"]');
    const scrubber = container.querySelector('[data-bm-scrubber]');

    if (playBtn) {
      playBtn.addEventListener('click', () => {
        if (playerState.playing) {
          stopPlayback();
          renderReplayActiveSection(container, replay);
        } else {
          startPlayback(container, replay);
        }
      });
    }
    if (prevBtn) {
      prevBtn.addEventListener('click', () => {
        stopPlayback();
        playerState.stepIndex = Math.max(0, playerState.stepIndex - 1);
        renderReplayActiveSection(container, replay);
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener('click', () => {
        stopPlayback();
        playerState.stepIndex = Math.min(steps.length - 1, playerState.stepIndex + 1);
        renderReplayActiveSection(container, replay);
      });
    }
    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        stopPlayback();
        playerState.stepIndex = 0;
        renderReplayActiveSection(container, replay);
      });
    }
    if (speedBtn) {
      speedBtn.addEventListener('click', () => {
        const wasPlaying = playerState.playing;
        playerState.fast = !playerState.fast;
        if (wasPlaying) {
          startPlayback(container, replay);
        } else {
          renderReplayActiveSection(container, replay);
        }
      });
    }
    if (scrubber) {
      scrubber.addEventListener('input', () => {
        stopPlayback();
        playerState.stepIndex = Number(scrubber.value) || 0;
        renderReplayActiveSection(container, replay);
      });
    }
    container.querySelectorAll('[data-bm-step]').forEach(btn => {
      btn.addEventListener('click', () => {
        stopPlayback();
        playerState.stepIndex = Number(btn.dataset.bmStep) || 0;
        renderReplayActiveSection(container, replay);
      });
    });

    renderReplayActiveSection(container, replay);
  }

  function renderInto(container, data) {
    stopPlayback();
    container.classList.add('bm-root');
    container.innerHTML = buildReplayPanelHtml(data.live_replay) + buildScorecardPanelHtml(data);
    bindReplayEvents(container, data.live_replay);
  }

  async function mount(target, options = {}) {
    injectScopedStyles();
    const container = typeof target === 'string'
      ? document.querySelector(target)
      : (target || document.getElementById(MOUNT_ID));
    if (!container) return null;

    mountedContainer = container;
    container.classList.add('bm-root');
    if (!cachedTelemetry || options.force) {
      container.innerHTML = `
        <section class="bm-panel">
          <div class="bm-panel-head">
            <div>
              <h2>正在读取实测基准与 ReAct 轨迹回放遥测…</h2>
              <p>从本地证据 JSON 读取开发组 v2、冻结组 v1、deepseek-v4.1-flash 实测轨迹与 30 分钟压测回执。</p>
            </div>
            <span class="bm-chip is-agent">读取中</span>
          </div>
        </section>`;
    }

    try {
      const data = await fetchBenchmarkTelemetry(Boolean(options.force));
      if (!document.body.contains(container)) return data;
      renderInto(container, data);
      return data;
    } catch (err) {
      if (document.body.contains(container)) {
        container.innerHTML = `
          <section class="bm-panel">
            <div class="bm-panel-head">
              <div>
                <h2>暂时无法载入基准与轨迹回放面板</h2>
                <p>${esc(err && err.message ? err.message : '无法访问 /api/benchmark-telemetry')}</p>
              </div>
              <button type="button" class="bm-ctrl-btn" data-bm-retry>重试读取</button>
            </div>
          </section>`;
        const retry = container.querySelector('[data-bm-retry]');
        if (retry) retry.addEventListener('click', () => mount(container, {force: true}));
      }
      return null;
    }
  }

  function unmount() {
    stopPlayback();
    if (mountedContainer) {
      mountedContainer.innerHTML = '';
      mountedContainer = null;
    }
  }

  function refresh(force = true) {
    const target = mountedContainer && document.body.contains(mountedContainer)
      ? mountedContainer
      : document.getElementById(MOUNT_ID);
    return target ? mount(target, {force}) : Promise.resolve(null);
  }

  function ensureAutoMount() {
    const explicit = document.getElementById(MOUNT_ID);
    if (explicit) {
      if (!explicit.dataset.bmMounted) {
        explicit.dataset.bmMounted = '1';
        mount(explicit);
      }
      return;
    }

    const ecoBody = document.getElementById('ecosystem-body');
    if (!ecoBody) return;

    const tryAttachToEcosystem = () => {
      if (document.getElementById(MOUNT_ID)) return;
      const hasEcoRendered = Boolean(ecoBody.querySelector('.eco-hero-strip, .eco-section-panel'));
      if (!hasEcoRendered) return;
      const host = document.createElement('div');
      host.id = MOUNT_ID;
      host.className = 'bm-root';
      host.dataset.bmMounted = '1';
      ecoBody.appendChild(host);
      mount(host);
    };

    tryAttachToEcosystem();
    if (!ecoObserver && typeof MutationObserver === 'function') {
      ecoObserver = new MutationObserver(() => {
        tryAttachToEcosystem();
      });
      ecoObserver.observe(ecoBody, {childList: true});
    }
  }

  window.addEventListener('lunheng:benchmark-mount', ev => {
    const target = ev?.detail?.container || document.getElementById(MOUNT_ID);
    if (target) mount(target, {force: Boolean(ev?.detail?.force)});
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', ensureAutoMount);
  } else {
    ensureAutoMount();
  }

  window.lunhengBenchmarkView = {
    mount,
    unmount,
    refresh,
    getTelemetry: () => cachedTelemetry,
  };
})();
