'use strict';
(() => {
  const STYLE_ID = 'lh-v6-benchmark-workbench-styles';
  const MOUNT_ID = 'v6-benchmark-workbench';

  const API_CASES = '/api/v6/benchmark/cases';
  const API_RUN = '/api/v6/benchmark/run';
  const API_HISTORY = '/api/v6/benchmark/history';
  const API_COMPARE = '/api/v6/benchmark/compare';

  const DEFAULT_MODES = [
    {id: 'pure_rules_v5', name: '纯规则 V5 基线', short_name: 'Pure Rules V5'},
    {id: 'v5_consistency_stack', name: 'V5 一致性栈', short_name: 'V5 Consistency'},
    {id: 'v6_evidence_intel', name: 'V6 证据智能引擎', short_name: 'V6 Evidence Intel'},
    {id: 'v6_agent_planner', name: 'V6 自主规划 Agent', short_name: 'V6 Agent Planner'},
  ];

  const DIFFICULTY_LABELS = Object.freeze({
    easy: '基础',
    medium: '中等',
    hard: '高难',
  });

  const VERDICT_LABELS = Object.freeze({
    issue_detected: '检出问题',
    qualifier_false_positive_guarded: '限定词防误报',
    insufficient_evidence_flagged: '证据不足待补证',
    invalidation_detected: '跨版本证据失效',
    graceful_error_handled: '畸形输入优雅容错',
    false_positive_confirmed: '假阳性误报',
    no_issue_detected: '未检出',
    generic_unverified_only: '仅泛化提示',
    partial_isolated_only: '仅孤立工单',
    partial_ungrounded: '定位不足',
    unhandled_or_spurious: '异常/伪造',
  });

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const fmtPct = (v, digits = 1) => (
    typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—'
  );
  const fmtMs = v => (
    typeof v === 'number' && Number.isFinite(v) ? `${v.toFixed(v >= 100 ? 1 : 2)} ms` : '—'
  );
  const fmtUsd = v => (
    typeof v === 'number' && Number.isFinite(v) ? `$${v.toFixed(4)}` : '$0.0000'
  );
  const fmtTime = iso => {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString('zh-CN', {hour12: false});
  };

  function notify(msg) {
    if (typeof window.toast === 'function') {
      window.toast(msg);
      return;
    }
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(notify._timer);
    notify._timer = setTimeout(() => { el.hidden = true; }, 3200);
  }

  const wbState = {
    catalog: null,
    modes: DEFAULT_MODES.slice(),
    selectedModes: DEFAULT_MODES.map(m => m.id),
    selectedCaseIds: [],
    difficultyFilter: 'all',
    categoryFilter: 'all',
    drillFilter: 'all', // 'all' | 'failed' | 'improved' | 'hard'
    repeats: 1,
    runLabel: '',
    running: false,
    loadingCatalog: false,
    comparing: false,
    error: '',
    currentRun: null,
    history: [],
    compareRunA: '',
    compareRunB: '',
    compareResult: null,
    expandedCaseIds: {},
    casesSelectorOpen: false,
  };

  let ecoObserver = null;

  function injectScopedStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      .v6bm-root, .v6bm-root * {
        box-sizing: border-box;
      }
      .v6bm-root {
        display: flex;
        flex-direction: column;
        gap: 16px;
        width: 100%;
        max-width: 100%;
        min-width: 0;
        margin-top: 18px;
        color: var(--text);
        font-family: var(--font-body);
        letter-spacing: 0;
        overflow-x: clip;
      }
      .v6bm-panel {
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        box-shadow: var(--shadow);
        overflow: hidden;
        min-width: 0;
        max-width: 100%;
      }
      .v6bm-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 12px;
        padding: 16px 18px 14px;
        border-bottom: 1px solid var(--border);
        background: var(--surface);
      }
      .v6bm-head-copy {
        min-width: 0;
        flex: 1 1 280px;
      }
      .v6bm-head h2 {
        margin: 0 0 4px;
        font-size: 16px;
        line-height: 1.35;
        font-weight: 600;
        color: var(--text);
        letter-spacing: 0;
      }
      .v6bm-head p {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .v6bm-head-actions {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }
      .v6bm-body {
        padding: 16px 18px 18px;
        display: flex;
        flex-direction: column;
        gap: 16px;
        min-width: 0;
      }
      .v6bm-chip-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }
      .v6bm-chip {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 9px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-size: 11.5px;
        font-weight: 500;
        line-height: 1.35;
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .v6bm-chip.is-accent {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
      }
      .v6bm-chip.is-agent {
        border-color: var(--agent);
        background: var(--agent-soft);
        color: var(--agent);
      }
      .v6bm-chip.is-success {
        border-color: var(--success);
        background: var(--success-soft);
        color: var(--success);
      }
      .v6bm-chip.is-warning {
        border-color: var(--warning);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .v6bm-chip.is-danger {
        border-color: var(--danger);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .v6bm-controls {
        display: flex;
        flex-direction: column;
        gap: 12px;
        padding: 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .v6bm-control-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
        min-width: 0;
      }
      .v6bm-control-group {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        min-width: 0;
      }
      .v6bm-control-label {
        font-size: 12px;
        font-weight: 600;
        color: var(--text-secondary);
        white-space: nowrap;
      }
      .v6bm-mode-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 6px 10px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border-strong);
        background: var(--surface);
        color: var(--text);
        font-size: 12.5px;
        font-weight: 500;
        cursor: pointer;
        user-select: none;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
      }
      .v6bm-mode-pill:hover {
        background: var(--surface-hover);
      }
      .v6bm-mode-pill.is-checked {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
      }
      .v6bm-mode-pill input {
        margin: 0;
        accent-color: var(--accent);
      }
      .v6bm-select,
      .v6bm-input {
        min-height: 32px;
        padding: 5px 10px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border-strong);
        background: var(--surface);
        color: var(--text);
        font-family: var(--font-body);
        font-size: 12.5px;
        max-width: 100%;
      }
      .v6bm-input {
        min-width: 180px;
      }
      .v6bm-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 34px;
        padding: 6px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border-strong);
        background: var(--surface);
        color: var(--text);
        font-family: var(--font-body);
        font-size: 12.5px;
        font-weight: 500;
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
      }
      .v6bm-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--control-border);
      }
      .v6bm-btn:disabled {
        opacity: 0.58;
        cursor: not-allowed;
      }
      .v6bm-btn-primary {
        border-color: var(--accent);
        background: var(--accent);
        color: var(--on-accent);
        font-weight: 600;
      }
      .v6bm-btn-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
        color: var(--on-accent);
      }
      .v6bm-btn-sm {
        min-height: 28px;
        padding: 4px 9px;
        font-size: 12px;
      }
      .v6bm-btn-sm.is-active {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--accent);
        font-weight: 600;
      }
      .v6bm-case-picker {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 6px;
        padding-top: 8px;
        border-top: 1px solid var(--border);
      }
      .v6bm-case-check {
        display: flex;
        align-items: flex-start;
        gap: 6px;
        padding: 6px 8px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        font-size: 11.5px;
        line-height: 1.35;
        color: var(--text-secondary);
        cursor: pointer;
        min-width: 0;
      }
      .v6bm-case-check.is-selected {
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--text);
      }
      .v6bm-case-check input {
        margin: 2px 0 0;
        accent-color: var(--accent);
        flex-shrink: 0;
      }
      .v6bm-case-check-text {
        min-width: 0;
        overflow-wrap: anywhere;
      }
      .v6bm-case-check-id {
        font-family: var(--font-mono);
        font-weight: 600;
        color: var(--text);
      }
      .v6bm-notice {
        padding: 10px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        font-size: 12px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .v6bm-notice.is-danger {
        border-color: var(--danger);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .v6bm-notice.is-success {
        border-color: var(--success);
        background: var(--success-soft);
        color: var(--success);
      }
      .v6bm-notice.is-warning {
        border-color: var(--warning);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .v6bm-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 10px;
        min-width: 0;
      }
      .v6bm-kpi-card {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding: 12px 13px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .v6bm-kpi-card span {
        font-size: 11.5px;
        color: var(--text-muted);
      }
      .v6bm-kpi-card strong {
        font-family: var(--font-mono);
        font-size: 16px;
        font-weight: 600;
        color: var(--text);
        line-height: 1.25;
        overflow-wrap: anywhere;
      }
      .v6bm-kpi-card small {
        font-size: 11.5px;
        line-height: 1.4;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .v6bm-section-title {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
        margin: 0;
      }
      .v6bm-section-title h3 {
        margin: 0;
        font-size: 14px;
        font-weight: 600;
        color: var(--text);
      }
      .v6bm-table-wrap {
        width: 100%;
        max-width: 100%;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
      }
      .v6bm-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 12px;
        line-height: 1.45;
      }
      .v6bm-table th,
      .v6bm-table td {
        padding: 9px 10px;
        border-bottom: 1px solid var(--border);
        text-align: left;
        vertical-align: top;
      }
      .v6bm-table thead th {
        background: var(--surface-subtle);
        color: var(--text-secondary);
        font-weight: 600;
        white-space: nowrap;
      }
      .v6bm-table tbody tr:last-child td {
        border-bottom: 0;
      }
      .v6bm-table tbody tr.v6bm-case-row {
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease);
      }
      .v6bm-table tbody tr.v6bm-case-row:hover {
        background: var(--surface-hover);
      }
      .v6bm-th-tip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        cursor: help;
        border-bottom: 1px dotted var(--border-strong);
      }
      .v6bm-mono {
        font-family: var(--font-mono);
        font-size: 11.5px;
      }
      .v6bm-verdict-pill {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 7px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
        white-space: nowrap;
      }
      .v6bm-verdict-pill.is-pass {
        background: var(--success-soft);
        color: var(--success);
        border: 1px solid var(--success);
      }
      .v6bm-verdict-pill.is-fail {
        background: var(--danger-soft);
        color: var(--danger);
        border: 1px solid var(--danger);
      }
      .v6bm-verdict-pill.is-neutral {
        background: var(--surface-subtle);
        color: var(--text-secondary);
        border: 1px solid var(--border);
      }
      .v6bm-cell-sub {
        display: block;
        margin-top: 3px;
        font-size: 11px;
        color: var(--text-muted);
        overflow-wrap: anywhere;
      }
      .v6bm-detail-row td {
        background: var(--surface-subtle);
        padding: 12px 14px;
      }
      .v6bm-detail-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
      }
      .v6bm-detail-box {
        padding: 10px 12px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        min-width: 0;
        font-size: 12px;
        line-height: 1.5;
      }
      .v6bm-detail-box h4 {
        margin: 0 0 6px;
        font-size: 12px;
        font-weight: 600;
        color: var(--text);
      }
      .v6bm-summary-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
        min-width: 0;
      }
      .v6bm-summary-card {
        padding: 12px 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-width: 0;
      }
      .v6bm-summary-card h4 {
        margin: 0;
        font-size: 13px;
        font-weight: 600;
        color: var(--text);
      }
      .v6bm-summary-list {
        margin: 0;
        padding-left: 16px;
        display: flex;
        flex-direction: column;
        gap: 5px;
        font-size: 12px;
        line-height: 1.5;
        color: var(--text-secondary);
      }
      .v6bm-summary-list li {
        overflow-wrap: anywhere;
      }
      .v6bm-details {
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        padding: 8px 12px;
      }
      .v6bm-details summary {
        cursor: pointer;
        font-size: 12.5px;
        font-weight: 600;
        color: var(--text-secondary);
      }
      .v6bm-history-bar {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        padding: 12px 14px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .v6bm-delta-pos {
        color: var(--success);
        font-weight: 600;
      }
      .v6bm-delta-neg {
        color: var(--danger);
        font-weight: 600;
      }
      .v6bm-delta-zero {
        color: var(--text-muted);
      }
      @media (max-width: 960px) {
        .v6bm-kpi-grid {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .v6bm-case-picker {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .v6bm-summary-grid,
        .v6bm-detail-grid {
          grid-template-columns: 1fr;
        }
      }
      @media (max-width: 560px) {
        .v6bm-head,
        .v6bm-body {
          padding: 12px;
        }
        .v6bm-kpi-grid,
        .v6bm-case-picker {
          grid-template-columns: 1fr;
        }
        .v6bm-input {
          min-width: 0;
          width: 100%;
        }
      }
    `;
    document.head.appendChild(style);
  }

  async function apiJson(url, options = {}) {
    const res = await fetch(url, {
      headers: {'Content-Type': 'application/json', ...(options.headers || {})},
      ...options,
    });
    const text = await res.text();
    let payload = null;
    try {
      payload = text ? JSON.parse(text) : {};
    } catch (_err) {
      throw new Error(`接口 ${url} 返回非 JSON 内容 (HTTP ${res.status})`);
    }
    if (!res.ok) {
      const msg = (payload && (payload.error || payload.message || payload.detail)) || `HTTP ${res.status}`;
      throw new Error(String(msg));
    }
    return payload;
  }

  function getFilteredCases() {
    const all = wbState.catalog?.cases || [];
    return all.filter(c => {
      if (wbState.difficultyFilter !== 'all' && c.difficulty !== wbState.difficultyFilter) return false;
      if (wbState.categoryFilter !== 'all' && c.category !== wbState.categoryFilter) return false;
      return true;
    });
  }

  function buildClientMarkdownFallback(run) {
    if (run && typeof run.markdown_report === 'string' && run.markdown_report.trim()) {
      return run.markdown_report;
    }
    const modes = run?.modes_evaluated || [];
    const mm = run?.mode_metrics || {};
    const lines = [
      '# LunHeng (论衡) V6 科研 Benchmark 对比评测报告',
      '',
      `- 运行编号：\`${run?.run_id || ''}\``,
      `- 数据集：\`${run?.dataset_version || ''}\``,
      `- 时间：${run?.completed_at || ''}`,
      '',
      '| 模式 | 通过/总数 | Precision | Recall | F1 | Grounding | Citation Acc | FPR | FNR | Hallucination | Human Agree | Recovery | Avg ms | LLM Calls |',
      '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ];
    modes.forEach(m => {
      const s = mm[m] || {};
      lines.push(
        `| ${s.mode_name || m} | ${s.passed_cases || 0}/${s.total_cases || 0} | ${fmtPct(s.precision)} | ${fmtPct(s.recall)} | ${fmtPct(s.f1)} | ${fmtPct(s.evidence_grounding_rate)} | ${fmtPct(s.citation_accuracy)} | ${fmtPct(s.false_positive_rate)} | ${fmtPct(s.false_negative_rate)} | ${fmtPct(s.hallucination_rate)} | ${fmtPct(s.human_agreement)} | ${fmtPct(s.recovery_success_rate)} | ${fmtMs(s.avg_latency_ms)} | ${s.model_call_count ?? 0} |`
      );
    });
    return lines.join('\n') + '\n';
  }

  function exportMarkdown(run = wbState.currentRun) {
    if (!run) {
      notify('请先运行一次 Benchmark 或从历史记录加载结果后再导出报告。');
      return;
    }
    const md = buildClientMarkdownFallback(run);
    const blob = new Blob([md], {type: 'text/markdown;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `lunheng-v6-benchmark-${run.run_id || 'report'}.md`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    notify('已导出 V6 Benchmark Markdown 评测报告');
  }

  async function load({force = false} = {}) {
    if (wbState.loadingCatalog) return wbState.catalog;
    if (wbState.catalog && !force) {
      render();
      return wbState.catalog;
    }
    wbState.loadingCatalog = true;
    wbState.error = '';
    render();
    try {
      const [catalogRes, historyRes] = await Promise.all([
        apiJson(API_CASES),
        apiJson(API_HISTORY).catch(() => ({runs: []})),
      ]);
      wbState.catalog = catalogRes;
      if (Array.isArray(catalogRes.modes) && catalogRes.modes.length) {
        wbState.modes = catalogRes.modes;
        if (!wbState.selectedModes.length) {
          wbState.selectedModes = catalogRes.modes.map(m => m.id);
        }
      }
      if (!wbState.selectedCaseIds.length && Array.isArray(catalogRes.cases)) {
        wbState.selectedCaseIds = catalogRes.cases.map(c => c.case_id);
      }
      const runs = Array.isArray(historyRes?.runs) ? historyRes.runs : (Array.isArray(historyRes) ? historyRes : []);
      wbState.history = runs;
      if (runs.length >= 2 && !wbState.compareRunA && !wbState.compareRunB) {
        wbState.compareRunA = runs[1].run_id;
        wbState.compareRunB = runs[0].run_id;
      } else if (runs.length === 1 && !wbState.compareRunB) {
        wbState.compareRunA = runs[0].run_id;
        wbState.compareRunB = runs[0].run_id;
      }
    } catch (err) {
      wbState.error = err?.message || '无法读取 V6 冻结 Benchmark 案例清单';
    } finally {
      wbState.loadingCatalog = false;
      render();
    }
    return wbState.catalog;
  }

  async function runBenchmark(overrides = {}) {
    const modes = Array.isArray(overrides.modes) && overrides.modes.length
      ? overrides.modes
      : wbState.selectedModes;
    const caseIds = Array.isArray(overrides.case_ids) && overrides.case_ids.length
      ? overrides.case_ids
      : wbState.selectedCaseIds;
    const repeats = Number(overrides.repeats || wbState.repeats || 1);
    const label = String(overrides.label ?? wbState.runLabel ?? '').trim();

    if (!modes.length) {
      notify('请至少选择 1 种执行模式。');
      return null;
    }
    if (!caseIds.length) {
      notify('请至少选择 1 个冻结测试案例。');
      return null;
    }

    wbState.running = true;
    wbState.error = '';
    wbState.compareResult = null;
    render();
    try {
      const payload = await apiJson(API_RUN, {
        method: 'POST',
        body: JSON.stringify({
          modes,
          case_ids: caseIds,
          repeats,
          label: label || undefined,
          save: true,
        }),
      });
      wbState.currentRun = payload;
      try {
        const hist = await apiJson(API_HISTORY);
        wbState.history = Array.isArray(hist?.runs) ? hist.runs : [];
        if (wbState.history.length >= 2) {
          wbState.compareRunB = wbState.history[0].run_id;
          wbState.compareRunA = wbState.history[1].run_id;
        } else if (wbState.history.length === 1) {
          wbState.compareRunA = wbState.history[0].run_id;
          wbState.compareRunB = wbState.history[0].run_id;
        }
      } catch (_ignored) {
        // History reload failure should not mask a successful benchmark run
      }
      notify(`已完成真实 Benchmark：${payload.case_count} 案例 × ${payload.modes_evaluated?.length || 0} 模式（${payload.total_elapsed_ms} ms）`);
      return payload;
    } catch (err) {
      wbState.error = err?.message || '运行 V6 Benchmark 失败';
      notify(wbState.error);
      return null;
    } finally {
      wbState.running = false;
      render();
    }
  }

  async function compareRuns(runIdA = wbState.compareRunA, runIdB = wbState.compareRunB) {
    if (!runIdA || !runIdB) {
      notify('请选择两条历史运行记录进行版本回归对比。');
      return null;
    }
    wbState.comparing = true;
    wbState.error = '';
    render();
    try {
      const diff = await apiJson(API_COMPARE, {
        method: 'POST',
        body: JSON.stringify({run_id_a: runIdA, run_id_b: runIdB}),
      });
      wbState.compareResult = diff;
      notify(diff.verdict_summary || '版本回归差异对比完成');
      return diff;
    } catch (err) {
      wbState.error = err?.message || '版本对比失败';
      notify(wbState.error);
      return null;
    } finally {
      wbState.comparing = false;
      render();
    }
  }

  function renderMetricHeader(metricKey, shortLabel, defs) {
    const def = defs?.[metricKey];
    const tip = def ? `${def.label} — 公式：${def.formula}。${def.description}` : shortLabel;
    return `<th title="${esc(tip)}"><span class="v6bm-th-tip">${esc(shortLabel)}</span></th>`;
  }

  function buildMetricsTableHtml(run) {
    const modes = run.modes_evaluated || [];
    const mm = run.mode_metrics || {};
    const defs = run.metric_definitions || wbState.catalog?.metric_definitions || {};
    const rows = modes.map(m => {
      const s = mm[m] || {};
      const cm = s.confusion_matrix || {};
      const recCell = s.recovery_supported
        ? `<span class="v6bm-verdict-pill ${s.recovery_success_rate >= 1 ? 'is-pass' : 'is-fail'}">${esc(fmtPct(s.recovery_success_rate, 0))}</span>
           <span class="v6bm-cell-sub">${esc(s.recovery_counts?.passed ?? 0)}/${esc(s.recovery_counts?.attempted ?? 0)} WAL</span>`
        : `<span class="v6bm-verdict-pill is-neutral">N/A (0%)</span><span class="v6bm-cell-sub">无状态</span>`;
      const latSub = run.repeats >= 2 && typeof s.latency_stdev_ms === 'number'
        ? `±${s.latency_stdev_ms.toFixed(2)} ms`
        : `P95 ${fmtMs(s.p95_latency_ms)}`;
      return `
        <tr>
          <td>
            <strong>${esc(s.mode_name || m)}</strong>
            <span class="v6bm-cell-sub v6bm-mono">${esc(m)} · TP=${cm.tp ?? 0} FP=${cm.fp ?? 0} TN=${cm.tn ?? 0} FN=${cm.fn ?? 0}</span>
          </td>
          <td class="v6bm-mono">${esc(s.passed_cases ?? 0)}/${esc(s.total_cases ?? 0)}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.precision))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.recall))}</td>
          <td class="v6bm-mono"><strong>${esc(fmtPct(s.f1))}</strong></td>
          <td class="v6bm-mono">${esc(fmtPct(s.evidence_grounding_rate))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.citation_accuracy))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.false_positive_rate))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.false_negative_rate))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.hallucination_rate))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.human_agreement))}</td>
          <td class="v6bm-mono">${esc(fmtPct(s.task_completion_rate))}</td>
          <td>${recCell}</td>
          <td class="v6bm-mono">${esc(fmtMs(s.avg_latency_ms))}<span class="v6bm-cell-sub">${esc(latSub)}</span></td>
          <td class="v6bm-mono">${esc(s.model_call_count ?? 0)}<span class="v6bm-cell-sub">${esc(fmtUsd(s.cost_per_task_usd))}</span></td>
        </tr>`;
    }).join('');

    const formulaRows = Object.entries(defs).map(([k, d]) => `
      <tr>
        <td class="v6bm-mono">${esc(k)}</td>
        <td>${esc(d.label || '')}</td>
        <td class="v6bm-mono">${esc(d.formula || '')}</td>
        <td>${esc(d.description || '')}</td>
      </tr>`).join('');

    return `
      <div class="v6bm-section-title">
        <h3>四模式横向对比指标表（悬停列头查看精确公式）</h3>
        <div class="v6bm-chip-row">
          <span class="v6bm-chip is-accent">Run: <span class="v6bm-mono">${esc(run.run_id)}</span></span>
          <span class="v6bm-chip">${esc(run.case_count)} 案例 · ${esc(run.repeats)} 轮</span>
          <span class="v6bm-chip is-success">0 模型调用 · ${esc(run.total_elapsed_ms)} ms</span>
        </div>
      </div>
      <div class="v6bm-table-wrap">
        <table class="v6bm-table">
          <thead>
            <tr>
              <th>执行模式</th>
              <th>通过/总数</th>
              ${renderMetricHeader('precision', 'Precision', defs)}
              ${renderMetricHeader('recall', 'Recall', defs)}
              ${renderMetricHeader('f1', 'F1', defs)}
              ${renderMetricHeader('evidence_grounding_rate', 'Grounding', defs)}
              ${renderMetricHeader('citation_accuracy', 'Citation Acc', defs)}
              ${renderMetricHeader('false_positive_rate', 'FPR', defs)}
              ${renderMetricHeader('false_negative_rate', 'FNR', defs)}
              ${renderMetricHeader('hallucination_rate', 'Hallucination', defs)}
              ${renderMetricHeader('human_agreement', 'Human Agree', defs)}
              ${renderMetricHeader('task_completion_rate', 'Completion', defs)}
              ${renderMetricHeader('recovery_success_rate', 'WAL Recovery', defs)}
              ${renderMetricHeader('avg_latency_ms', 'Avg Latency', defs)}
              ${renderMetricHeader('model_call_count', 'LLM / Cost', defs)}
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      <details class="v6bm-details">
        <summary>展开全部指标精确计算公式与口径说明（${Object.keys(defs).length} 项）</summary>
        <div class="v6bm-table-wrap" style="margin-top:8px;">
          <table class="v6bm-table">
            <thead>
              <tr><th>指标键</th><th>中文名</th><th>计算公式</th><th>口径说明</th></tr>
            </thead>
            <tbody>${formulaRows}</tbody>
          </table>
        </div>
      </details>`;
  }

  function buildComparisonSummaryHtml(run) {
    const comp = run.comparison_summary || {};
    const improvements = comp.improvements || [];
    const unchanged = comp.unchanged || [];
    const failures = comp.remaining_failures || [];
    const recs = comp.mode_recommendations || [];

    const impHtml = improvements.length
      ? improvements.map(i => `<li><strong class="v6bm-mono">${esc(i.case_id)}</strong> ${esc(i.title)}：基线 <code>${esc(i.baseline_verdict)}</code> → V6 <code>${esc(i.target_verdict)}</code>（${esc(i.why_improved)}）</li>`).join('')
      : '<li>本次所选子集中暂无新增超越基线的案例。</li>';

    const uncHtml = unchanged.length
      ? unchanged.map(u => `<li><strong class="v6bm-mono">${esc(u.case_id)}</strong> ${esc(u.title)}（<code>${esc(u.outcome)}</code>）：${esc(u.note)}</li>`).join('')
      : '<li>无持平案例。</li>';

    const failHtml = failures.length
      ? failures.slice(0, 12).map(f => `<li><span class="v6bm-chip">${esc(f.mode_name || f.mode)}</span> <strong class="v6bm-mono">${esc(f.case_id)}</strong>：期望 <code>${esc(f.expected_verdict)}</code>，实得 <code>${esc(f.actual_verdict)}</code> — ${esc(f.reason)}</li>`).join('')
      : '<li>本次所选模式下全部案例均已通过（仍受下方离线边界约束）。</li>';

    const recHtml = recs.map(r => `<li><strong>${esc(r.scenario)}</strong> → <code>${esc(r.recommended_mode)}</code>：${esc(r.rationale)}</li>`).join('');

    return `
      <div class="v6bm-section-title">
        <h3>诚实对比分析与局限披露</h3>
        <div class="v6bm-chip-row">
          <span class="v6bm-chip is-success">V6 提升 ${esc(improvements.length)} 项</span>
          <span class="v6bm-chip">纯规则已持平 ${esc(unchanged.length)} 项</span>
          <span class="v6bm-chip ${comp.regressions_count > 0 ? 'is-danger' : 'is-accent'}">回归 ${esc(comp.regressions_count ?? 0)} 项</span>
          <span class="v6bm-chip is-warning">跨模式未通过 ${esc(failures.length)} 条</span>
        </div>
      </div>
      <div class="v6bm-summary-grid">
        <div class="v6bm-summary-card">
          <h4>V6 相对纯规则基线的真实提升（${esc(comp.baseline_mode || 'pure_rules_v5')} → ${esc(comp.target_mode || 'v6_evidence_intel')}）</h4>
          <ul class="v6bm-summary-list">${impHtml}</ul>
        </div>
        <div class="v6bm-summary-card">
          <h4>纯规则已持平案例（不夸大增量）</h4>
          <ul class="v6bm-summary-list">${uncHtml}</ul>
        </div>
        <div class="v6bm-summary-card">
          <h4>诚实披露：仍存在的未通过项与离线边界</h4>
          <ul class="v6bm-summary-list">${failHtml}</ul>
        </div>
        <div class="v6bm-summary-card">
          <h4>按科研审计场景的模式选择建议</h4>
          <ul class="v6bm-summary-list">${recHtml}</ul>
        </div>
      </div>`;
  }

  function buildDrilldownTableHtml(run) {
    const modes = run.modes_evaluated || [];
    const allItems = run.case_drilldown || [];
    const baseMode = run.comparison_summary?.baseline_mode || modes[0];
    const targetMode = run.comparison_summary?.target_mode || modes[modes.length - 1];

    const items = allItems.filter(item => {
      if (wbState.drillFilter === 'hard') return item.difficulty === 'hard';
      if (wbState.drillFilter === 'failed') {
        return modes.some(m => !item.modes?.[m]?.passed);
      }
      if (wbState.drillFilter === 'improved') {
        return Boolean(item.modes?.[targetMode]?.passed && !item.modes?.[baseMode]?.passed);
      }
      return true;
    });

    const modeHeaders = modes.map(m => `<th>${esc(run.mode_catalog?.[m]?.short_name || m)}</th>`).join('');

    const rowsHtml = items.map(item => {
      const expanded = Boolean(wbState.expandedCaseIds[item.case_id]);
      const diffTone = item.difficulty === 'hard' ? 'is-danger' : (item.difficulty === 'medium' ? 'is-warning' : 'is-success');
      const modeCells = modes.map(m => {
        const mv = item.modes?.[m] || {};
        const verdictText = VERDICT_LABELS[mv.actual_verdict] || mv.actual_verdict || '—';
        const recTag = mv.recovery_attempted ? ` · WAL ${mv.recovery_passed ? 'OK' : 'FAIL'}` : '';
        return `
          <td>
            <span class="v6bm-verdict-pill ${mv.passed ? 'is-pass' : 'is-fail'}">${mv.passed ? 'PASS' : 'FAIL'}</span>
            <span class="v6bm-cell-sub">${esc(verdictText)}${esc(recTag)}</span>
            <span class="v6bm-cell-sub v6bm-mono">${esc(fmtMs(mv.latency_ms))}</span>
          </td>`;
      }).join('');

      const targetMv = item.modes?.[targetMode] || item.modes?.[modes[0]] || {};
      const expLocs = (item.expected_evidence_locators || []).join(', ') || '—';
      const hitLocs = (targetMv.matched_locators || []).join(', ') || '未命中';

      let detailRow = '';
      if (expanded) {
        const modeBoxes = modes.map(m => {
          const mv = item.modes?.[m] || {};
          return `
            <div class="v6bm-detail-box">
              <h4>${esc(run.mode_catalog?.[m]?.name || m)} — <span class="v6bm-verdict-pill ${mv.passed ? 'is-pass' : 'is-fail'}">${mv.passed ? 'PASS' : 'FAIL'}</span></h4>
              <div><strong>实测判定：</strong><code>${esc(mv.actual_verdict || '—')}</code></div>
              <div><strong>命中定位：</strong><code>${esc((mv.matched_locators || []).join(', ') || '无')}</code>（命中率 ${esc(fmtPct(mv.locator_hit_ratio, 0))}）</div>
              <div><strong>全部返回锚点：</strong><span class="v6bm-mono">${esc((mv.actual_evidence_locators || []).slice(0, 8).join(', ') || '无')}</span></div>
              <div><strong>诊断说明：</strong>${esc(mv.reason || '—')}</div>
            </div>`;
        }).join('');
        detailRow = `
          <tr class="v6bm-detail-row">
            <td colspan="${5 + modes.length}">
              <div class="v6bm-detail-box" style="margin-bottom:10px;">
                <h4>人工标注与评分标准（${esc(item.case_id)} · ${esc(item.category)}）</h4>
                <div><strong>任务描述：</strong>${esc(item.task_description)}</div>
                <div><strong>人工标注：</strong>${esc(item.human_annotation)}</div>
                <div><strong>评分细则：</strong>${esc(item.grading_rubric?.human_rationale || '—')}</div>
              </div>
              <div class="v6bm-detail-grid">${modeBoxes}</div>
            </td>
          </tr>`;
      }

      return `
        <tr class="v6bm-case-row" data-v6bm-toggle-case="${esc(item.case_id)}">
          <td>
            <strong class="v6bm-mono">${esc(item.case_id)}</strong> ${expanded ? '▾' : '▸'}
            <div>${esc(item.title)}</div>
            <span class="v6bm-cell-sub">${esc(item.source)} · ${esc(item.license)}</span>
          </td>
          <td><span class="v6bm-chip ${diffTone}">${esc(DIFFICULTY_LABELS[item.difficulty] || item.difficulty)}</span></td>
          <td><code>${esc(item.expected_verdict)}</code><span class="v6bm-cell-sub">${esc(VERDICT_LABELS[item.expected_verdict] || '')}</span></td>
          ${modeCells}
          <td>
            <div><strong>期望：</strong><span class="v6bm-mono">${esc(expLocs)}</span></div>
            <span class="v6bm-cell-sub"><strong>目标命中：</strong><span class="v6bm-mono">${esc(hitLocs)}</span></span>
          </td>
        </tr>${detailRow}`;
    }).join('');

    return `
      <div class="v6bm-section-title">
        <h3>逐案例钻取明细（点击任意行展开人工标注与各模式失败原因）</h3>
        <div class="v6bm-control-group">
          <button type="button" class="v6bm-btn v6bm-btn-sm ${wbState.drillFilter === 'all' ? 'is-active' : ''}" data-v6bm-drill="all">全部 (${allItems.length})</button>
          <button type="button" class="v6bm-btn v6bm-btn-sm ${wbState.drillFilter === 'improved' ? 'is-active' : ''}" data-v6bm-drill="improved">仅 V6 提升项</button>
          <button type="button" class="v6bm-btn v6bm-btn-sm ${wbState.drillFilter === 'failed' ? 'is-active' : ''}" data-v6bm-drill="failed">仅含失败项</button>
          <button type="button" class="v6bm-btn v6bm-btn-sm ${wbState.drillFilter === 'hard' ? 'is-active' : ''}" data-v6bm-drill="hard">仅高难案例</button>
        </div>
      </div>
      <div class="v6bm-table-wrap">
        <table class="v6bm-table">
          <thead>
            <tr>
              <th>案例与数据来源</th>
              <th>难度</th>
              <th>期望结论</th>
              ${modeHeaders}
              <th>期望 vs 实测定位</th>
            </tr>
          </thead>
          <tbody>
            ${rowsHtml || `<tr><td colspan="${5 + modes.length}">当前筛选条件下暂无匹配案例。</td></tr>`}
          </tbody>
        </table>
      </div>`;
  }

  function buildHistoryAndDiffHtml() {
    const runs = wbState.history || [];
    const optionsA = runs.map(r => (
      `<option value="${esc(r.run_id)}" ${r.run_id === wbState.compareRunA ? 'selected' : ''}>${esc(r.run_id)} · ${esc(r.label)} (${esc(fmtTime(r.created_at))})</option>`
    )).join('');
    const optionsB = runs.map(r => (
      `<option value="${esc(r.run_id)}" ${r.run_id === wbState.compareRunB ? 'selected' : ''}>${esc(r.run_id)} · ${esc(r.label)} (${esc(fmtTime(r.created_at))})</option>`
    )).join('');

    let diffHtml = '';
    if (wbState.compareResult) {
      const diff = wbState.compareResult;
      const modeRows = (diff.common_modes || []).map(m => {
        const md = diff.mode_diffs?.[m] || {};
        const d = md.metric_deltas || {};
        const fmtDelta = (k, isPct = true) => {
          const item = d[k];
          if (!item) return '—';
          const cls = item.status === 'improved' ? 'v6bm-delta-pos' : (item.status === 'regressed' ? 'v6bm-delta-neg' : 'v6bm-delta-zero');
          const txt = isPct ? `${item.delta >= 0 ? '+' : ''}${(item.delta * 100).toFixed(1)}%` : `${item.delta >= 0 ? '+' : ''}${item.delta.toFixed(2)} ms`;
          return `<span class="${cls} v6bm-mono">${esc(txt)}</span>`;
        };
        return `
          <tr>
            <td><strong>${esc(md.mode_name || m)}</strong></td>
            <td>${fmtDelta('f1')}</td>
            <td>${fmtDelta('precision')}</td>
            <td>${fmtDelta('recall')}</td>
            <td>${fmtDelta('false_positive_rate')}</td>
            <td>${fmtDelta('hallucination_rate')}</td>
            <td>${fmtDelta('human_agreement')}</td>
            <td>${fmtDelta('avg_latency_ms', false)}</td>
            <td class="v6bm-mono">+${esc(md.improved_case_count || 0)} / -${esc(md.regressed_case_count || 0)}</td>
          </tr>`;
      }).join('');

      const flipsHtml = (diff.case_flips || []).length
        ? `<ul class="v6bm-summary-list">${diff.case_flips.map(f => `<li><span class="v6bm-verdict-pill ${f.flip === 'improved' ? 'is-pass' : 'is-fail'}">${f.flip === 'improved' ? 'IMPROVED' : 'REGRESSED'}</span> <strong>${esc(f.mode_name)} · ${esc(f.case_id)}</strong>：${esc(f.before_verdict)} → ${esc(f.after_verdict)}（${esc(f.after_reason)}）</li>`).join('')}</ul>`
        : '<div class="v6bm-notice">两版运行在所有共同案例上无通过/失败翻转。</div>';

      diffHtml = `
        <div class="v6bm-notice ${diff.regression_detected ? 'is-danger' : 'is-success'}">
          <strong>版本回归对比结论：</strong>${esc(diff.verdict_summary)}
        </div>
        <div class="v6bm-table-wrap">
          <table class="v6bm-table">
            <thead>
              <tr>
                <th>模式</th><th>Δ F1</th><th>Δ Precision</th><th>Δ Recall</th>
                <th>Δ FPR</th><th>Δ Hallucination</th><th>Δ Human Agree</th>
                <th>Δ Avg Latency</th><th>案例翻转 (+ / -)</th>
              </tr>
            </thead>
            <tbody>${modeRows}</tbody>
          </table>
        </div>
        ${flipsHtml}`;
    }

    return `
      <div class="v6bm-section-title">
        <h3>历史评测记录与版本回归对比（SQLite WAL 持久化）</h3>
        <span class="v6bm-chip">${esc(runs.length)} 条已存历史运行</span>
      </div>
      <div class="v6bm-history-bar">
        <span class="v6bm-control-label">基线 Run A：</span>
        <select class="v6bm-select" id="v6bm-compare-a" ${runs.length ? '' : 'disabled'}>
          ${optionsA || '<option value="">暂无已存历史运行</option>'}
        </select>
        <span class="v6bm-control-label">候选 Run B：</span>
        <select class="v6bm-select" id="v6bm-compare-b" ${runs.length ? '' : 'disabled'}>
          ${optionsB || '<option value="">暂无已存历史运行</option>'}
        </select>
        <button type="button" class="v6bm-btn" id="v6bm-compare-btn" ${runs.length && !wbState.comparing ? '' : 'disabled'}>
          ${wbState.comparing ? '对比中…' : '对比版本回归差异'}
        </button>
      </div>
      ${diffHtml}`;
  }

  function render() {
    const host = document.getElementById(MOUNT_ID);
    if (!host) return;
    injectScopedStyles();

    const catalog = wbState.catalog;
    const allCases = catalog?.cases || [];
    const filteredCases = getFilteredCases();
    const categories = Array.from(new Set(allCases.map(c => c.category)));
    const selectedCount = wbState.selectedCaseIds.length;
    const totalCount = allCases.length || 15;

    const modePillsHtml = wbState.modes.map(m => {
      const checked = wbState.selectedModes.includes(m.id);
      return `
        <label class="v6bm-mode-pill ${checked ? 'is-checked' : ''}">
          <input type="checkbox" data-v6bm-mode="${esc(m.id)}" ${checked ? 'checked' : ''}>
          <span>${esc(m.name)}</span>
        </label>`;
    }).join('');

    const casePickerHtml = wbState.casesSelectorOpen ? `
      <div class="v6bm-case-picker">
        ${filteredCases.map(c => {
          const sel = wbState.selectedCaseIds.includes(c.case_id);
          return `
            <label class="v6bm-case-check ${sel ? 'is-selected' : ''}">
              <input type="checkbox" data-v6bm-case="${esc(c.case_id)}" ${sel ? 'checked' : ''}>
              <span class="v6bm-case-check-text">
                <span class="v6bm-case-check-id">${esc(c.case_id)}</span> · ${esc(DIFFICULTY_LABELS[c.difficulty] || c.difficulty)}<br>
                ${esc(c.title)}
              </span>
            </label>`;
        }).join('')}
      </div>` : '';

    const run = wbState.currentRun;
    let bodyContent = '';
    if (run) {
      const v6m = run.mode_metrics?.v6_evidence_intel || run.mode_metrics?.[run.modes_evaluated?.[run.modes_evaluated.length - 1]] || {};
      const basem = run.mode_metrics?.pure_rules_v5 || run.mode_metrics?.[run.modes_evaluated?.[0]] || {};
      const planm = run.mode_metrics?.v6_agent_planner;
      bodyContent = `
        <div class="v6bm-kpi-grid">
          <div class="v6bm-kpi-card">
            <span>V6 证据智能 F1 / 人工一致率</span>
            <strong>${esc(fmtPct(v6m.f1))} / ${esc(fmtPct(v6m.human_agreement))}</strong>
            <small>对比纯规则基线 F1 ${esc(fmtPct(basem.f1))}（${esc(basem.passed_cases ?? 0)}/${esc(basem.total_cases ?? 0)} 通过）</small>
          </div>
          <div class="v6bm-kpi-card">
            <span>误报率 FPR / 幻觉率</span>
            <strong>${esc(fmtPct(v6m.false_positive_rate))} / ${esc(fmtPct(v6m.hallucination_rate))}</strong>
            <small>纯规则基线 FPR ${esc(fmtPct(basem.false_positive_rate))}（CASIMIR 限定词边界）</small>
          </div>
          <div class="v6bm-kpi-card">
            <span>WAL 断点恢复成功率</span>
            <strong>${planm ? esc(fmtPct(planm.recovery_success_rate, 0)) : '未选规划模式'}</strong>
            <small>${planm ? esc(planm.recovery_note || '') : '勾选 V6 自主规划 Agent 以实测 pause→resume'}</small>
          </div>
          <div class="v6bm-kpi-card">
            <span>实测外部模型调用 / 费用</span>
            <strong>0 次 / $0.0000</strong>
            <small>100% 本机离线引擎实测 · 总耗时 ${esc(run.total_elapsed_ms)} ms</small>
          </div>
        </div>
        ${buildMetricsTableHtml(run)}
        ${buildComparisonSummaryHtml(run)}
        ${buildDrilldownTableHtml(run)}
      `;
    } else if (wbState.loadingCatalog) {
      bodyContent = '<div class="v6bm-notice">正在读取 15 类冻结科研 Benchmark 案例与历史记录…</div>';
    } else {
      bodyContent = `
        <div class="v6bm-notice">
          已载入 <strong>${esc(totalCount)} 个冻结科研 Benchmark 案例</strong>（含 QASPER / CASIMIR 两篇 CC BY 4.0 真实 arXiv LaTeX 工程夹具与 13 项 Apache-2.0 可控科研失效模式）。
          点击上方 <strong>「立即运行真实 ${esc(selectedCount || totalCount)} 案例 Benchmark」</strong> 在本机真实引擎上执行零密钥离线对比评测。
        </div>`;
    }

    host.innerHTML = `
      <section class="v6bm-panel" aria-label="V6 真实可运行科研 Benchmark 工作台">
        <div class="v6bm-head">
          <div class="v6bm-head-copy">
            <h2>V6 真实可运行科研 Benchmark 工作台</h2>
            <p>在同一冻结 15 案例集上并行实测 4 种执行模式（纯规则 V5 / V5 一致性栈 / V6 证据智能 / V6 自主规划 Agent），所有指标均由本机真实引擎计算、公式透明、零虚报。</p>
          </div>
          <div class="v6bm-head-actions">
            <button type="button" class="v6bm-btn v6bm-btn-primary" id="v6bm-run-btn" ${wbState.running ? 'disabled' : ''}>
              ${wbState.running ? '正在本机运行真实 Benchmark…' : `立即运行真实 ${esc(selectedCount || totalCount)} 案例 Benchmark`}
            </button>
            <button type="button" class="v6bm-btn" id="v6bm-export-btn" ${run ? '' : 'disabled'}>导出 Benchmark 报告 (.md)</button>
          </div>
        </div>
        <div class="v6bm-body">
          ${wbState.error ? `<div class="v6bm-notice is-danger"><strong>执行提示：</strong>${esc(wbState.error)}</div>` : ''}
          <div class="v6bm-controls">
            <div class="v6bm-control-row">
              <div class="v6bm-control-group">
                <span class="v6bm-control-label">对比模式：</span>
                ${modePillsHtml}
              </div>
            </div>
            <div class="v6bm-control-row">
              <div class="v6bm-control-group">
                <span class="v6bm-control-label">案例筛选：</span>
                <select class="v6bm-select" id="v6bm-diff-filter" aria-label="按难度筛选">
                  <option value="all" ${wbState.difficultyFilter === 'all' ? 'selected' : ''}>全部难度 (${allCases.length})</option>
                  <option value="easy" ${wbState.difficultyFilter === 'easy' ? 'selected' : ''}>基础 (easy)</option>
                  <option value="medium" ${wbState.difficultyFilter === 'medium' ? 'selected' : ''}>中等 (medium)</option>
                  <option value="hard" ${wbState.difficultyFilter === 'hard' ? 'selected' : ''}>高难 (hard)</option>
                </select>
                <select class="v6bm-select" id="v6bm-cat-filter" aria-label="按类别筛选">
                  <option value="all" ${wbState.categoryFilter === 'all' ? 'selected' : ''}>全部 15 类失效模式</option>
                  ${categories.map(cat => `<option value="${esc(cat)}" ${wbState.categoryFilter === cat ? 'selected' : ''}>${esc(cat)}</option>`).join('')}
                </select>
                <button type="button" class="v6bm-btn v6bm-btn-sm" id="v6bm-select-all">全选 15 案例</button>
                <button type="button" class="v6bm-btn v6bm-btn-sm" id="v6bm-select-filtered">仅选当前筛选 (${filteredCases.length})</button>
                <button type="button" class="v6bm-btn v6bm-btn-sm" id="v6bm-toggle-picker">
                  ${wbState.casesSelectorOpen ? '收起逐案勾选' : `逐案勾选 (${selectedCount}/${allCases.length || 15})`}
                </button>
              </div>
              <div class="v6bm-control-group">
                <span class="v6bm-control-label">重复轮次：</span>
                <select class="v6bm-select" id="v6bm-repeats" aria-label="重复轮次">
                  <option value="1" ${wbState.repeats === 1 ? 'selected' : ''}>1 轮（快速）</option>
                  <option value="2" ${wbState.repeats === 2 ? 'selected' : ''}>2 轮（含标准差 / CI）</option>
                  <option value="3" ${wbState.repeats === 3 ? 'selected' : ''}>3 轮（稳定耗时）</option>
                </select>
                <input type="text" class="v6bm-input" id="v6bm-label-input" placeholder="可选：本次评测标签" value="${esc(wbState.runLabel)}">
              </div>
            </div>
            ${casePickerHtml}
          </div>
          ${bodyContent}
          ${buildHistoryAndDiffHtml()}
          <div class="v6bm-notice">
            <strong>认知诚实声明：</strong>${esc(run?.epistemic_notice || catalog?.epistemic_notice || '本工作台全部结果来自本机确定性引擎实测，不虚报精度，不隐藏失败案例。')}
          </div>
        </div>
      </section>`;

    bindEvents(host);
  }

  function bindEvents(host) {
    const runBtn = host.querySelector('#v6bm-run-btn');
    if (runBtn) runBtn.addEventListener('click', () => runBenchmark());

    const exportBtn = host.querySelector('#v6bm-export-btn');
    if (exportBtn) exportBtn.addEventListener('click', () => exportMarkdown());

    host.querySelectorAll('[data-v6bm-mode]').forEach(cb => {
      cb.addEventListener('change', () => {
        const id = cb.dataset.v6bmMode;
        if (cb.checked) {
          if (!wbState.selectedModes.includes(id)) wbState.selectedModes.push(id);
        } else {
          wbState.selectedModes = wbState.selectedModes.filter(m => m !== id);
        }
        render();
      });
    });

    const diffSel = host.querySelector('#v6bm-diff-filter');
    if (diffSel) {
      diffSel.addEventListener('change', () => {
        wbState.difficultyFilter = diffSel.value;
        render();
      });
    }

    const catSel = host.querySelector('#v6bm-cat-filter');
    if (catSel) {
      catSel.addEventListener('change', () => {
        wbState.categoryFilter = catSel.value;
        render();
      });
    }

    const selAllBtn = host.querySelector('#v6bm-select-all');
    if (selAllBtn) {
      selAllBtn.addEventListener('click', () => {
        wbState.difficultyFilter = 'all';
        wbState.categoryFilter = 'all';
        wbState.selectedCaseIds = (wbState.catalog?.cases || []).map(c => c.case_id);
        render();
      });
    }

    const selFiltBtn = host.querySelector('#v6bm-select-filtered');
    if (selFiltBtn) {
      selFiltBtn.addEventListener('click', () => {
        wbState.selectedCaseIds = getFilteredCases().map(c => c.case_id);
        render();
      });
    }

    const togglePicker = host.querySelector('#v6bm-toggle-picker');
    if (togglePicker) {
      togglePicker.addEventListener('click', () => {
        wbState.casesSelectorOpen = !wbState.casesSelectorOpen;
        render();
      });
    }

    host.querySelectorAll('[data-v6bm-case]').forEach(cb => {
      cb.addEventListener('change', () => {
        const cid = cb.dataset.v6bmCase;
        if (cb.checked) {
          if (!wbState.selectedCaseIds.includes(cid)) wbState.selectedCaseIds.push(cid);
        } else {
          wbState.selectedCaseIds = wbState.selectedCaseIds.filter(x => x !== cid);
        }
        render();
      });
    });

    const repSel = host.querySelector('#v6bm-repeats');
    if (repSel) {
      repSel.addEventListener('change', () => {
        wbState.repeats = Math.max(1, Number(repSel.value) || 1);
      });
    }

    const labelInput = host.querySelector('#v6bm-label-input');
    if (labelInput) {
      labelInput.addEventListener('input', () => {
        wbState.runLabel = labelInput.value;
      });
    }

    host.querySelectorAll('[data-v6bm-drill]').forEach(btn => {
      btn.addEventListener('click', () => {
        wbState.drillFilter = btn.dataset.v6bmDrill || 'all';
        render();
      });
    });

    host.querySelectorAll('[data-v6bm-toggle-case]').forEach(row => {
      row.addEventListener('click', () => {
        const cid = row.dataset.v6bmToggleCase;
        wbState.expandedCaseIds[cid] = !wbState.expandedCaseIds[cid];
        render();
      });
    });

    const cmpA = host.querySelector('#v6bm-compare-a');
    if (cmpA) cmpA.addEventListener('change', () => { wbState.compareRunA = cmpA.value; });

    const cmpB = host.querySelector('#v6bm-compare-b');
    if (cmpB) cmpB.addEventListener('change', () => { wbState.compareRunB = cmpB.value; });

    const cmpBtn = host.querySelector('#v6bm-compare-btn');
    if (cmpBtn) cmpBtn.addEventListener('click', () => compareRuns());
  }

  function ensureHostAttached() {
    let host = document.getElementById(MOUNT_ID);
    if (host) return host;

    const ecoBody = document.getElementById('ecosystem-body');
    const ecoTab = document.getElementById('ecosystem-tab');
    const parent = ecoBody || ecoTab;
    if (!parent) return null;

    host = document.createElement('div');
    host.id = MOUNT_ID;
    host.className = 'v6bm-root';
    parent.appendChild(host);
    return host;
  }

  function mount(target) {
    injectScopedStyles();
    let host = null;
    if (typeof target === 'string') {
      host = document.querySelector(target);
    } else if (target && target.nodeType === 1) {
      host = target;
    } else {
      host = ensureHostAttached();
    }
    if (!host) return null;
    host.id = host.id || MOUNT_ID;
    host.classList.add('v6bm-root');
    render();
    if (!wbState.catalog && !wbState.loadingCatalog) {
      load();
    }
    return host;
  }

  function initAutoMount() {
    const ecoBody = document.getElementById('ecosystem-body');
    const tryAttach = () => {
      if (document.getElementById(MOUNT_ID)) return;
      const host = ensureHostAttached();
      if (host) {
        render();
        if (!wbState.catalog && !wbState.loadingCatalog) {
          load();
        }
      }
    };

    tryAttach();
    if (ecoBody && !ecoObserver && typeof MutationObserver === 'function') {
      ecoObserver = new MutationObserver(() => {
        if (!document.getElementById(MOUNT_ID)) {
          tryAttach();
        }
      });
      ecoObserver.observe(ecoBody, {childList: true});
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAutoMount);
  } else {
    initAutoMount();
  }

  window.lunhengV6Benchmark = {
    load,
    runBenchmark,
    compareRuns,
    exportMarkdown,
    mount,
    getState: () => ({...wbState}),
  };
})();
