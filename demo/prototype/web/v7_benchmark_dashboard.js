'use strict';
(() => {
  const MOUNT_ID = 'v7-benchmark-dashboard';
  const API_SUITE = '/api/v7/benchmark/suite';
  const API_RUN = '/api/v7/benchmark/run';
  const API_SECURITY = '/api/v7/security/audit';

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  /* Crisp monochrome inline SVG icons (zero emoji) */
  const ICO = Object.freeze({
    chart: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19h16M7 16V9m5 7V5m5 11v-4"/></svg>',
    play: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    shield: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9.5 12l1.8 1.8L15 10"/></svg>',
    alert: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3L2.5 20h19L12 3z"/><path d="M12 9v5m0 3.5v.5"/></svg>',
    check: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    refresh: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0 2 5.3"/><path d="M20 4v7h-7"/></svg>',
    cloud: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 18h10a4 4 0 0 0 .8-7.9A5.5 5.5 0 0 0 7.2 8.8 3.5 3.5 0 0 0 7 18z"/></svg>',
    lock: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  });

  const DEFAULT_TABS = Object.freeze([
    {key: 'core_v7', suiteId: 'core_v7', label: '15 例核心+V7 Agent', caseCount: 15, liveTab: false},
    {key: 'multimodal_figures', suiteId: 'multimodal_figures', label: '12 例多模态图表', caseCount: 12, liveTab: false},
    {key: 'cross_paper_fulltext', suiteId: 'cross_paper_fulltext', label: '12 例跨论文全文', caseCount: 12, liveTab: false},
    {key: 'multi_model_live', suiteId: 'multi_model_live', label: '多模型在线对照', caseCount: 15, liveTab: true},
  ]);

  const bmState = {
    activeTab: 'core_v7',
    suiteCatalog: null,
    suiteLoading: false,
    suiteError: '',
    suiteLastKey: '',
    suiteInFlightKey: '',

    repeats: 1,
    allowLiveLlm: false,
    allowExternalTransmission: false,

    runsByTab: {}, // tabKey -> run result
    runningTab: '',
    runError: '',
    runSeq: 0,
    failureModeFilter: 'all',
    showAllCases: false,

    // Security 12-item self-check
    secData: null,
    secLoading: false,
    secError: '',
    secLastKey: '',
    secInFlightKey: '',

    ecoObserver: null,
  };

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

  const fmtPct = (v, d = 1) => (typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(d)}%` : '—');
  const fmtMs = v => (typeof v === 'number' && Number.isFinite(v) ? `${v.toFixed(v >= 100 ? 0 : 1)} ms` : '—');
  const fmtUsd = v => (typeof v === 'number' && Number.isFinite(v) ? `$${v.toFixed(4)}` : '$0.0000');

  async function requestJson(url, options = {}) {
    const resp = await fetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = typeof data?.error === 'string'
        ? data.error
        : (typeof data?.detail === 'string' ? data.detail : `请求失败（HTTP ${resp.status}）`);
      const err = new Error(msg);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  /* =========================================================================
   * Suite Tab Resolution & Lazy Loaders (Strict Deduplication)
   * ========================================================================= */
  function resolveTabs() {
    const suites = Array.isArray(bmState.suiteCatalog?.suites)
      ? bmState.suiteCatalog.suites
      : (bmState.suiteCatalog?.suites && typeof bmState.suiteCatalog.suites === 'object'
        ? Object.entries(bmState.suiteCatalog.suites).map(([id, s]) => ({id, ...s}))
        : []);

    return DEFAULT_TABS.map(def => {
      const match = suites.find(s => {
        const sid = String(s.id || s.suite || s.key || '').toLowerCase();
        if (def.key === 'core_v7') return sid.includes('core') || sid.includes('agent') || sid === 'v7_core';
        if (def.key === 'multimodal_figures') return sid.includes('figure') || sid.includes('multimodal');
        if (def.key === 'cross_paper_fulltext') return sid.includes('cross') || sid.includes('paper');
        if (def.key === 'multi_model_live') return sid.includes('multi_model') || sid.includes('live') || sid.includes('model');
        return false;
      });
      return {
        ...def,
        suiteId: match ? (match.id || match.suite || match.key || def.suiteId) : def.suiteId,
        caseCount: match ? (match.case_count ?? match.count ?? (Array.isArray(match.cases) ? match.cases.length : def.caseCount)) : def.caseCount,
        description: match?.description || '',
      };
    });
  }

  async function loadSuite(force = false) {
    const key = 'suite:v7';
    if (!force && (bmState.suiteLastKey === key || bmState.suiteInFlightKey === key)) {
      return bmState.suiteCatalog;
    }
    bmState.suiteInFlightKey = key;
    bmState.suiteLoading = true;
    bmState.suiteError = '';
    render();
    try {
      const data = await requestJson(API_SUITE, {method: 'GET'});
      bmState.suiteCatalog = data;
      bmState.suiteLastKey = key;
      if (data?.latest_runs && typeof data.latest_runs === 'object') {
        const tabs = resolveTabs();
        tabs.forEach(t => {
          const hit = data.latest_runs[t.suiteId] || data.latest_runs[t.key];
          if (hit && !bmState.runsByTab[t.key]) {
            bmState.runsByTab[t.key] = hit;
          }
        });
      }
      return data;
    } catch (err) {
      bmState.suiteError = err.status === 404
        ? 'V7 评测套件接口尚未启用（GET /api/v7/benchmark/suite）。'
        : `加载 V7 评测套件失败：${err.message}`;
      return null;
    } finally {
      bmState.suiteLoading = false;
      bmState.suiteInFlightKey = '';
      render();
    }
  }

  async function loadSecurityAudit(force = false) {
    const key = 'security:v7';
    if (!force && (bmState.secLastKey === key || bmState.secInFlightKey === key)) {
      return bmState.secData;
    }
    bmState.secInFlightKey = key;
    bmState.secLoading = true;
    bmState.secError = '';
    render();
    try {
      const data = await requestJson(API_SECURITY, {method: 'GET'});
      bmState.secData = data;
      bmState.secLastKey = key;
      return data;
    } catch (err) {
      bmState.secError = err.status === 404
        ? 'V7 安全合规自检接口尚未启用（GET /api/v7/security/audit）。'
        : `读取安全合规自检失败：${err.message}`;
      return null;
    } finally {
      bmState.secLoading = false;
      bmState.secInFlightKey = '';
      render();
    }
  }

  async function runSuite(tabKey = bmState.activeTab) {
    const tabs = resolveTabs();
    const tab = tabs.find(t => t.key === tabKey) || tabs[0];
    const allowLive = Boolean(bmState.allowLiveLlm && bmState.allowExternalTransmission);

    if (bmState.allowLiveLlm && !bmState.allowExternalTransmission) {
      notify('调用在线模型必须同时勾选“明确授权外传评测样本”，当前将按离线零密钥基线执行。');
    }

    const seq = ++bmState.runSeq;
    bmState.runningTab = tab.key;
    bmState.runError = '';
    render();

    try {
      const data = await requestJson(API_RUN, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          suite: tab.suiteId,
          repeats: Math.max(1, Number(bmState.repeats) || 1),
          allow_live_llm: allowLive,
          allow_external_transmission: Boolean(bmState.allowExternalTransmission),
        }),
      });
      if (seq !== bmState.runSeq) return null;
      bmState.runsByTab[tab.key] = data;
      bmState.failureModeFilter = 'all';
      notify(`已完成「${tab.label}」评测运行。`);
      return data;
    } catch (err) {
      if (seq !== bmState.runSeq) return null;
      bmState.runError = err.status === 404
        ? 'V7 评测运行接口尚未启用（POST /api/v7/benchmark/run）。'
        : `评测运行失败：${err.message}`;
      notify(bmState.runError);
      return null;
    } finally {
      if (seq === bmState.runSeq) {
        bmState.runningTab = '';
        render();
      }
    }
  }

  /* =========================================================================
   * Result Normalizers
   * ========================================================================= */
  function extractProfiles(run) {
    if (!run || typeof run !== 'object') return [];
    const raw = run.model_profiles || run.mode_summaries || run.modes || run.models || run.profiles || [];
    const list = Array.isArray(raw)
      ? raw
      : (raw && typeof raw === 'object' ? Object.entries(raw).map(([id, v]) => ({id, ...v})) : []);

    return list.map((item, idx) => {
      const m = item.metrics || item;
      const f1 = Number(m.f1 ?? m.macro_f1 ?? m.f1_score ?? 0);
      const ci = m.f1_ci95 || m.ci_95 || m.f1_ci || item.f1_ci95 || null;
      let ciLow = f1;
      let ciHigh = f1;
      if (Array.isArray(ci) && ci.length >= 2) {
        ciLow = Number(ci[0]);
        ciHigh = Number(ci[1]);
      } else if (ci && typeof ci === 'object') {
        ciLow = Number(ci.low ?? ci.lower ?? f1);
        ciHigh = Number(ci.high ?? ci.upper ?? f1);
      } else if (typeof m.f1_ci_low === 'number' && typeof m.f1_ci_high === 'number') {
        ciLow = m.f1_ci_low;
        ciHigh = m.f1_ci_high;
      }
      const isLive = Boolean(
        item.is_live_llm
        || item.live_llm
        || String(item.execution_track || item.track || '').toLowerCase().includes('live')
        || Number(m.cost_usd ?? m.total_cost_usd ?? 0) > 0
      );
      return {
        id: String(item.id || item.mode_id || item.model_id || item.mode || `mode_${idx}`),
        name: String(item.name || item.display_name || item.model_name || item.id || item.mode || `模式 ${idx + 1}`),
        isLive,
        precision: Number.isFinite(Number(m.precision)) ? Number(m.precision) : null,
        recall: Number.isFinite(Number(m.recall)) ? Number(m.recall) : null,
        f1: Number.isFinite(f1) ? Math.max(0, Math.min(1, f1)) : 0,
        ciLow: Number.isFinite(ciLow) ? Math.max(0, Math.min(1, ciLow)) : 0,
        ciHigh: Number.isFinite(ciHigh) ? Math.max(0, Math.min(1, ciHigh)) : 0,
        fpr: Number.isFinite(Number(m.false_positive_rate ?? m.fpr)) ? Number(m.false_positive_rate ?? m.fpr) : null,
        grounding: Number.isFinite(Number(m.grounding_rate ?? m.evidence_grounding_rate))
          ? Number(m.grounding_rate ?? m.evidence_grounding_rate)
          : null,
        latencyMs: Number.isFinite(Number(m.median_latency_ms ?? m.avg_latency_ms ?? m.latency_ms))
          ? Number(m.median_latency_ms ?? m.avg_latency_ms ?? m.latency_ms)
          : 0,
        costUsd: Number.isFinite(Number(m.cost_usd ?? m.total_cost_usd ?? m.estimated_cost_usd))
          ? Number(m.cost_usd ?? m.total_cost_usd ?? m.estimated_cost_usd)
          : 0,
        profileSummary: String(item.capability_profile || item.profile_summary || item.recommended_for || item.summary || ''),
      };
    });
  }

  function extractCaseResults(run) {
    if (!run || typeof run !== 'object') return [];
    const direct = run.failure_cases || run.case_results || run.cases || [];
    const out = [];
    if (Array.isArray(direct) && direct.length) {
      direct.forEach(c => {
        out.push({
          caseId: String(c.case_id || c.id || 'CASE'),
          title: String(c.title || c.name || c.category || ''),
          modeId: String(c.mode_id || c.mode || c.model_id || 'default'),
          modeName: String(c.mode_name || c.model_name || c.mode || 'default'),
          passed: typeof c.passed === 'boolean' ? c.passed : (c.status === 'passed' || c.match === true),
          expected: String(c.expected_verdict || c.expected || '—'),
          actual: String(c.actual_verdict || c.actual || c.verdict || '—'),
          reason: String(c.failure_reason || c.reason || c.explanation || c.note || ''),
        });
      });
    }
    // Also collect nested failure cases from per-mode records if not already included
    const profilesRaw = run.model_profiles || run.mode_summaries || run.modes || [];
    if (Array.isArray(profilesRaw)) {
      const seen = new Set(out.map(x => `${x.modeId}|${x.caseId}`));
      profilesRaw.forEach(m => {
        const nested = m.failure_cases || m.case_results || [];
        if (!Array.isArray(nested)) return;
        const mid = String(m.id || m.mode_id || m.model_id || 'mode');
        const mname = String(m.name || m.display_name || mid);
        nested.forEach(c => {
          const cid = String(c.case_id || c.id || 'CASE');
          if (seen.has(`${mid}|${cid}`)) return;
          seen.add(`${mid}|${cid}`);
          out.push({
            caseId: cid,
            title: String(c.title || c.name || c.category || ''),
            modeId: mid,
            modeName: mname,
            passed: typeof c.passed === 'boolean' ? c.passed : (c.status === 'passed' || c.match === true),
            expected: String(c.expected_verdict || c.expected || '—'),
            actual: String(c.actual_verdict || c.actual || c.verdict || '—'),
            reason: String(c.failure_reason || c.reason || c.explanation || c.note || ''),
          });
        });
      });
    }
    return out;
  }

  /* =========================================================================
   * Pure Inline Monochrome / Brand-Accent SVG Charts (ZERO External CDN!)
   * ========================================================================= */
  function renderF1CiSvg(profiles) {
    if (!profiles.length) {
      return '<div class="v7-empty">运行评测后在此渲染 F1 与 95% 置信区间误差棒图。</div>';
    }
    const rowH = 38;
    const padTop = 26;
    const padBot = 28;
    const labelW = 158;
    const plotW = 240;
    const valW = 128;
    const svgW = labelW + plotW + valW;
    const svgH = padTop + profiles.length * rowH + padBot;
    const ticks = [0, 0.25, 0.5, 0.75, 1];

    const gridLines = ticks.map(t => {
      const x = labelW + t * plotW;
      return `
        <line class="v7-svg-gridline" x1="${x.toFixed(1)}" y1="${padTop - 4}" x2="${x.toFixed(1)}" y2="${svgH - padBot}" />
        <text x="${x.toFixed(1)}" y="${svgH - 8}" text-anchor="middle">${Math.round(t * 100)}%</text>
      `;
    }).join('');

    const rowsSvg = profiles.map((p, i) => {
      const yMid = padTop + i * rowH + rowH / 2;
      const barH = 14;
      const barW = Math.max(2, p.f1 * plotW);
      const xLow = labelW + p.ciLow * plotW;
      const xHigh = labelW + p.ciHigh * plotW;
      const fill = p.isLive ? 'var(--v7-agent)' : (i === profiles.length - 1 ? 'var(--v7-accent)' : 'var(--v7-line-strong)');
      const stroke = p.isLive ? 'var(--v7-agent)' : 'var(--v7-ink)';
      const shortName = p.name.length > 18 ? p.name.slice(0, 17) + '…' : p.name;
      const ciStr = `[${(p.ciLow * 100).toFixed(0)}–${(p.ciHigh * 100).toFixed(0)}%]`;
      return `
        <g>
          <text x="${labelW - 10}" y="${(yMid + 4).toFixed(1)}" text-anchor="end">${esc(shortName)}</text>
          <rect x="${labelW}" y="${(yMid - barH / 2).toFixed(1)}" width="${plotW}" height="${barH}" rx="3" fill="var(--v7-surface-subtle)" />
          <rect x="${labelW}" y="${(yMid - barH / 2).toFixed(1)}" width="${barW.toFixed(1)}" height="${barH}" rx="3" fill="${fill}" fill-opacity="0.82" />
          <line x1="${xLow.toFixed(1)}" y1="${yMid.toFixed(1)}" x2="${xHigh.toFixed(1)}" y2="${yMid.toFixed(1)}" stroke="${stroke}" stroke-width="1.8" />
          <line x1="${xLow.toFixed(1)}" y1="${(yMid - 5).toFixed(1)}" x2="${xLow.toFixed(1)}" y2="${(yMid + 5).toFixed(1)}" stroke="${stroke}" stroke-width="1.6" />
          <line x1="${xHigh.toFixed(1)}" y1="${(yMid - 5).toFixed(1)}" x2="${xHigh.toFixed(1)}" y2="${(yMid + 5).toFixed(1)}" stroke="${stroke}" stroke-width="1.6" />
          <text class="v7-svg-val" x="${labelW + plotW + 10}" y="${(yMid + 4).toFixed(1)}">${(p.f1 * 100).toFixed(1)}% ${esc(ciStr)}</text>
        </g>
      `;
    }).join('');

    return `
      <svg class="v7-chart-svg" viewBox="0 0 ${svgW} ${svgH}" role="img" aria-label="各模式 F1 与 95% 置信区间对比图">
        <title>F1 分数与 95% 置信区间误差棒图</title>
        <line class="v7-svg-axis" x1="${labelW}" y1="${padTop - 4}" x2="${labelW}" y2="${svgH - padBot}" />
        ${gridLines}
        ${rowsSvg}
      </svg>
    `;
  }

  function renderLatencyCostSvg(profiles) {
    if (!profiles.length) {
      return '<div class="v7-empty">运行评测后在此渲染延迟 (ms) 与 Token 成本 ($) 对照图。</div>';
    }
    const maxLat = Math.max(10, ...profiles.map(p => p.latencyMs || 0));
    const rowH = 38;
    const padTop = 26;
    const padBot = 28;
    const labelW = 158;
    const plotW = 210;
    const valW = 158;
    const svgW = labelW + plotW + valW;
    const svgH = padTop + profiles.length * rowH + padBot;

    const rowsSvg = profiles.map((p, i) => {
      const yMid = padTop + i * rowH + rowH / 2;
      const barH = 14;
      const latW = Math.max(3, (p.latencyMs / maxLat) * plotW);
      const fill = p.isLive ? 'var(--v7-agent)' : 'var(--v7-accent)';
      const shortName = p.name.length > 18 ? p.name.slice(0, 17) + '…' : p.name;
      const costText = p.costUsd > 0 ? fmtUsd(p.costUsd) : '$0 (离线)';
      return `
        <g>
          <text x="${labelW - 10}" y="${(yMid + 4).toFixed(1)}" text-anchor="end">${esc(shortName)}</text>
          <rect x="${labelW}" y="${(yMid - barH / 2).toFixed(1)}" width="${plotW}" height="${barH}" rx="3" fill="var(--v7-surface-subtle)" />
          <rect x="${labelW}" y="${(yMid - barH / 2).toFixed(1)}" width="${latW.toFixed(1)}" height="${barH}" rx="3" fill="${fill}" fill-opacity="0.78" />
          <text class="v7-svg-val" x="${labelW + plotW + 10}" y="${(yMid + 4).toFixed(1)}">${esc(fmtMs(p.latencyMs))} · ${esc(costText)}</text>
        </g>
      `;
    }).join('');

    return `
      <svg class="v7-chart-svg" viewBox="0 0 ${svgW} ${svgH}" role="img" aria-label="各模式中位延迟与单次成本对比图">
        <title>延迟与成本对照图</title>
        <line class="v7-svg-axis" x1="${labelW}" y1="${padTop - 4}" x2="${labelW}" y2="${svgH - padBot}" />
        <text x="${labelW}" y="${svgH - 8}" text-anchor="start">0 ms</text>
        <text x="${labelW + plotW / 2}" y="${svgH - 8}" text-anchor="middle">${Math.round(maxLat / 2)} ms</text>
        <text x="${labelW + plotW}" y="${svgH - 8}" text-anchor="end">${Math.round(maxLat)} ms</text>
        ${rowsSvg}
      </svg>
    `;
  }

  /* =========================================================================
   * Render: Security 12-Item Self-Check Compact Summary Card
   * ========================================================================= */
  function renderSecurityCard() {
    const sec = bmState.secData;
    const checks = Array.isArray(sec?.checks || sec?.items || sec?.results)
      ? (sec.checks || sec.items || sec.results)
      : [];
    const total = sec?.total_checks ?? checks.length ?? 12;
    const passed = sec?.passed_checks ?? checks.filter(c => c.passed === true || c.status === 'pass' || c.status === 'passed').length;
    const allOk = total > 0 && passed === total;

    return `
      <section class="v7-card v7-card-subtle" id="v7-security-audit-card" aria-label="V7 12 项安全合规自检摘要">
        <div class="v7-card-head">
          <div>
            <h3 class="v7-card-title">${ICO.shield} V7 12 项安全合规自检</h3>
            <p class="v7-sub">覆盖防提示词注入、抗 SSRF 白名单、零密钥外泄、ZIP 穿越拦截、模型推断阻断入库与授权外传闸门。</p>
          </div>
          <div class="v7-actions">
            ${sec ? `<span class="v7-badge ${allOk ? 'tone-success' : 'tone-warning'} v7-badge-mono">${passed} / ${total || 12} 通过</span>` : '<span class="v7-badge">等待自检</span>'}
            <button type="button" class="v7-btn v7-btn-sm" id="v7-sec-refresh-btn" ${bmState.secLoading ? 'disabled' : ''}>
              ${ICO.refresh} ${bmState.secLoading ? '自检中…' : '重新自检'}
            </button>
          </div>
        </div>

        ${bmState.secError ? `<div class="v7-banner tone-warning">${ICO.alert}<div>${esc(bmState.secError)}</div></div>` : ''}

        ${checks.length ? `
          <details class="v7-details" ${allOk ? '' : 'open'}>
            <summary>
              <span>展开查看全部 ${checks.length} 项安全合规探针明细</span>
              <span class="v7-badge ${allOk ? 'tone-success' : 'tone-danger'}">${allOk ? '全项合规' : '存在待处理项'}</span>
            </summary>
            <div class="v7-details-body">
              <div class="v7-sec-grid">
                ${checks.map((c, idx) => {
                  const ok = c.passed === true || c.status === 'pass' || c.status === 'passed';
                  let detailStr = c.detail || c.summary || c.message || '';
                  if (!detailStr && c.details && typeof c.details === 'object') {
                    detailStr = Object.entries(c.details)
                      .slice(0, 4)
                      .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`)
                      .join(' · ');
                  }
                  const msTag = typeof c.elapsed_ms === 'number' ? ` (${c.elapsed_ms.toFixed(1)} ms)` : '';
                  return `
                    <div class="v7-sec-item">
                      <div class="v7-sec-item-head">
                        <span>${esc(c.id || `SEC-${idx + 1}`)} · ${esc(c.name || c.title || '安全检查项')}</span>
                        <span class="v7-badge ${ok ? 'tone-success' : 'tone-danger'}">${ok ? `${ICO.check} 通过` : '阻断/告警'}</span>
                      </div>
                      <p>${esc(detailStr || (ok ? '实测探针验证边界有效。' : '需要核对安全配置。'))}${esc(msTag)}</p>
                    </div>
                  `;
                }).join('')}
              </div>
            </div>
          </details>
        ` : (!bmState.secError ? '<p class="v7-sub">进入本页后自动按需读取 GET /api/v7/security/audit。</p>' : '')}
      </section>
    `;
  }

  /* =========================================================================
   * Main Dashboard Render & Mount
   * ========================================================================= */
  function ensureMounted() {
    const ecoTab = byId('ecosystem-tab');
    if (!ecoTab) return null;
    let host = byId(MOUNT_ID);
    if (!host) {
      host = document.createElement('section');
      host.id = MOUNT_ID;
      host.className = 'v7-panel';
      host.setAttribute('aria-labelledby', 'v7-bm-title');
      // Append directly to #ecosystem-tab after #ecosystem-body so ecosystem_hub.js re-renders never wipe it
      ecoTab.appendChild(host);
    }
    return host;
  }

  function renderRunResults(run, activeTabDef) {
    if (bmState.runError) {
      return `<div class="v7-banner tone-warning" role="status">${ICO.alert}<div><strong>评测运行提示</strong><div>${esc(bmState.runError)}</div></div></div>`;
    }
    if (bmState.runningTab === activeTabDef.key) {
      return `<div class="v7-empty"><strong>正在运行「${esc(activeTabDef.label)}」评测套件…</strong>计算精确指标、95% CI 置信区间与失败用例溯源。</div>`;
    }
    if (!run) {
      return `<div class="v7-empty"><strong>尚未运行「${esc(activeTabDef.label)}」</strong>点击上方“运行当前套件评测”即可在本地零密钥执行确定性基线，或在显式双授权后对比真实在线模型。</div>`;
    }

    const profiles = extractProfiles(run);
    const allCases = extractCaseResults(run);
    const failedCases = allCases.filter(c => !c.passed);
    const visibleCases = (bmState.showAllCases ? allCases : failedCases).filter(c => {
      if (bmState.failureModeFilter === 'all') return true;
      return c.modeId === bmState.failureModeFilter;
    });

    const isLiveRun = Boolean(run.live_llm_used || run.allow_live_llm || profiles.some(p => p.isLive));
    const totalCases = run.case_count ?? run.total_cases ?? activeTabDef.caseCount;
    const bestProfile = profiles.length
      ? profiles.reduce((best, current) => ((Number(current.f1) || 0) > (Number(best.f1) || 0) ? current : best), profiles[0])
      : null;
    const bestF1 = bestProfile ? Number(bestProfile.f1) : null;
    const bestProfileCases = bestProfile ? allCases.filter(c => c.modeId === bestProfile.id) : [];
    const bestProfilePassed = bestProfileCases.filter(c => c.passed).length;

    return `
      <div class="v7-banner ${isLiveRun ? 'tone-agent' : 'tone-accent'}">
        ${isLiveRun ? ICO.cloud : ICO.lock}
        <div>
          <strong>${isLiveRun ? '真实在线模型实测 (需用户授权外传)' : '离线零密钥基线 (0 LLM / $0)'}</strong>
          <div>${esc(run.honesty_notice || (isLiveRun
            ? '本轮评测包含用户显式授权后的真实在线模型对照结果，与离线确定性基线严格分列展示。'
            : '本轮 100% 离线确定性引擎实测，0 模型调用、$0 外部费用、0 网络外传。'))}</div>
        </div>
      </div>

      <div class="v7-kpi-grid">
        <div class="v7-kpi">
          <span class="v7-kpi-label">评测用例规模</span>
          <span class="v7-kpi-val">${esc(totalCases)}</span>
          <span class="v7-kpi-note">重复次数 ×${esc(run.repeats || bmState.repeats)}</span>
        </div>
        <div class="v7-kpi tone-accent">
          <span class="v7-kpi-label">最高 F1 表现</span>
          <span class="v7-kpi-val">${bestF1 !== null ? fmtPct(bestF1) : '—'}</span>
          <span class="v7-kpi-note">含 95% CI 误差棒</span>
        </div>
        <div class="v7-kpi ${failedCases.length ? 'tone-warning' : 'tone-success'}">
          <span class="v7-kpi-label">跨模式失败记录</span>
          <span class="v7-kpi-val">${failedCases.length}</span>
          <span class="v7-kpi-note">${bestProfileCases.length ? `最高分模式 ${bestProfilePassed}/${bestProfileCases.length} 通过` : '含基线对照，支持逐条下钻'}</span>
        </div>
        <div class="v7-kpi ${isLiveRun ? 'tone-agent' : 'tone-success'}">
          <span class="v7-kpi-label">运行轨道</span>
          <span class="v7-kpi-val" style="font-size:15px;">${isLiveRun ? '在线对照' : '0 LLM / $0'}</span>
          <span class="v7-kpi-note">${isLiveRun ? '已获外传授权' : '离线确定性基线'}</span>
        </div>
      </div>

      <div class="v7-svg-grid">
        <div class="v7-svg-card">
          <h3>F1 与 95% CI 置信区间误差棒图</h3>
          <p>纯内联 SVG 矢量渲染（零外部图表库）；实色条代表点估计，误差棒代表 95% 置信区间。</p>
          ${renderF1CiSvg(profiles)}
        </div>
        <div class="v7-svg-card">
          <h3>中位延迟 (ms) 与成本 ($) 对照图</h3>
          <p>显式区分离线零密钥基线 ($0) 与真实在线模型延迟及 Token 成本。</p>
          ${renderLatencyCostSvg(profiles)}
        </div>
      </div>

      <div class="v7-card">
        <div class="v7-card-head">
          <h3 class="v7-card-title">模型 / 模式能力画像表 (Model Capability Profile)</h3>
          <span class="v7-badge">${profiles.length} 个参评配置</span>
        </div>
        ${profiles.length ? `
          <div class="v7-table-wrap">
            <table class="v7-table">
              <thead>
                <tr>
                  <th>模式 / 模型</th>
                  <th>评测轨道</th>
                  <th>Precision</th>
                  <th>Recall</th>
                  <th>F1 (95% CI)</th>
                  <th>FPR</th>
                  <th>延迟 / 成本</th>
                  <th>能力画像与适用场景</th>
                </tr>
              </thead>
              <tbody>
                ${profiles.map(p => `
                  <tr>
                    <td><strong>${esc(p.name)}</strong></td>
                    <td>
                      <span class="v7-badge ${p.isLive ? 'tone-agent' : 'tone-accent'}">
                        ${p.isLive ? '真实在线模型实测' : '离线零密钥基线 (0 LLM / $0)'}
                      </span>
                    </td>
                    <td class="v7-mono">${fmtPct(p.precision)}</td>
                    <td class="v7-mono">${fmtPct(p.recall)}</td>
                    <td class="v7-mono"><strong>${fmtPct(p.f1)}</strong> <span class="v7-sub">[${(p.ciLow * 100).toFixed(0)}–${(p.ciHigh * 100).toFixed(0)}%]</span></td>
                    <td class="v7-mono">${fmtPct(p.fpr)}</td>
                    <td class="v7-mono">${esc(fmtMs(p.latencyMs))} / ${esc(fmtUsd(p.costUsd))}</td>
                    <td>${esc(p.profileSummary || (p.isLive ? '在线语义补充对照' : '离线零密钥可复现基线'))}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        ` : '<div class="v7-empty">当前结果中未包含模式画像摘要。</div>'}
      </div>

      <details class="v7-details" ${failedCases.length ? 'open' : ''}>
        <summary>
          <span>失败用例下钻明细（失败 ${failedCases.length} 条 / 总记录 ${allCases.length} 条）</span>
          <span class="v7-badge ${failedCases.length ? 'tone-danger' : 'tone-success'}">
            ${failedCases.length ? '可展开核查预期 vs 实际' : '全部通过'}
          </span>
        </summary>
        <div class="v7-details-body">
          <div class="v7-toolbar">
            <div class="v7-filter-group">
              <button type="button" class="v7-seg-btn ${!bmState.showAllCases ? 'is-active' : ''}" data-v7-show-all="0">仅失败用例 (${failedCases.length})</button>
              <button type="button" class="v7-seg-btn ${bmState.showAllCases ? 'is-active' : ''}" data-v7-show-all="1">全部用例 (${allCases.length})</button>
            </div>
            ${profiles.length > 1 ? `
              <select class="v7-select" style="width:auto;min-height:28px;" aria-label="按模式筛选失败用例" data-v7-fail-mode>
                <option value="all" ${bmState.failureModeFilter === 'all' ? 'selected' : ''}>全部参评模式</option>
                ${profiles.map(p => `<option value="${esc(p.id)}" ${bmState.failureModeFilter === p.id ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}
              </select>
            ` : ''}
          </div>
          ${visibleCases.length ? `
            <div class="v7-table-wrap">
              <table class="v7-table">
                <thead>
                  <tr>
                    <th>用例 ID</th>
                    <th>模式</th>
                    <th>预期结论 (Expected)</th>
                    <th>实际结论 (Actual)</th>
                    <th>归因与说明</th>
                  </tr>
                </thead>
                <tbody>
                  ${visibleCases.map(c => `
                    <tr>
                      <td class="v7-mono"><strong>${esc(c.caseId)}</strong>${c.title ? `<div class="v7-sub">${esc(c.title)}</div>` : ''}</td>
                      <td>${esc(c.modeName)}</td>
                      <td><span class="v7-badge tone-success">${esc(c.expected)}</span></td>
                      <td><span class="v7-badge ${c.passed ? 'tone-success' : 'tone-danger'}">${esc(c.actual)}</span></td>
                      <td>${esc(c.reason || (c.passed ? '与基准预期一致。' : '未提供详细失败说明。'))}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : '<div class="v7-empty">当前筛选条件下无失败用例。</div>'}
        </div>
      </details>
    `;
  }

  function render() {
    const host = ensureMounted();
    if (!host) return;
    const tabs = resolveTabs();
    const activeTabDef = tabs.find(t => t.key === bmState.activeTab) || tabs[0];
    const currentRun = bmState.runsByTab[activeTabDef.key] || null;
    const isRunning = bmState.runningTab === activeTabDef.key;

    host.innerHTML = `
      <div class="v7-head">
        <div class="v7-head-copy">
          <span class="v7-eyebrow">${ICO.chart} Flagship V7 · 多维度评测与安全合规仪表盘</span>
          <h2 class="v7-title" id="v7-bm-title">核心+V7 Agent · 多模态图表 · 跨论文全文 · 多模型在线对照</h2>
          <p class="v7-sub">严格区分离线零密钥确定性基线与用户授权在线模型实测，提供内联 SVG 置信区间图与失败用例下钻。</p>
        </div>
        <div class="v7-actions">
          <span class="v7-badge tone-accent">${ICO.lock} 离线零密钥基线 (0 LLM / $0)</span>
          <span class="v7-badge tone-agent">${ICO.cloud} 真实在线模型实测 (需用户授权外传)</span>
        </div>
      </div>

      <div class="v7-body">
        ${bmState.suiteError ? `<div class="v7-banner tone-warning" role="status">${ICO.alert}<div>${esc(bmState.suiteError)}</div></div>` : ''}

        <div class="v7-tabs" role="tablist" aria-label="V7 基准评测套件切换">
          ${tabs.map(t => `
            <button type="button" class="v7-tab" role="tab" aria-selected="${bmState.activeTab === t.key}" data-v7-bm-tab="${esc(t.key)}">
              ${esc(t.label)} <span class="v7-tab-count">${esc(t.caseCount)}</span>
            </button>
          `).join('')}
        </div>

        <div class="v7-mode-strip">
          <div class="v7-filter-group">
            <label class="v7-check-label">
              <span>重复轮次</span>
              <select id="v7-bm-repeats" class="v7-select" style="width:auto;min-height:28px;">
                <option value="1" ${bmState.repeats === 1 ? 'selected' : ''}>1 次 (快速)</option>
                <option value="3" ${bmState.repeats === 3 ? 'selected' : ''}>3 次 (95% CI)</option>
                <option value="5" ${bmState.repeats === 5 ? 'selected' : ''}>5 次 (稳健 CI)</option>
              </select>
            </label>
            <label class="v7-check-label">
              <input type="checkbox" id="v7-bm-allow-live" ${bmState.allowLiveLlm ? 'checked' : ''}>
              <span>启用真实在线模型对照</span>
            </label>
            <label class="v7-check-label">
              <input type="checkbox" id="v7-bm-allow-ext" ${bmState.allowExternalTransmission ? 'checked' : ''}>
              <span>明确授权外传脱敏评测样本</span>
            </label>
          </div>
          <div class="v7-actions">
            <button type="button" class="v7-btn v7-btn-sm v7-btn-primary" id="v7-bm-run-btn" ${isRunning ? 'disabled' : ''}>
              ${ICO.play} ${isRunning ? '评测运行中…' : `运行「${esc(activeTabDef.label)}」`}
            </button>
          </div>
        </div>

        ${renderRunResults(currentRun, activeTabDef)}
        ${renderSecurityCard()}
      </div>
    `;

    host.querySelectorAll('[data-v7-bm-tab]').forEach(btn => {
      btn.addEventListener('click', () => {
        bmState.activeTab = btn.dataset.v7BmTab;
        bmState.failureModeFilter = 'all';
        render();
      });
    });

    byId('v7-bm-repeats')?.addEventListener('change', ev => {
      bmState.repeats = Math.max(1, Number(ev.target.value) || 1);
    });

    byId('v7-bm-allow-live')?.addEventListener('change', ev => {
      bmState.allowLiveLlm = Boolean(ev.target.checked);
      if (!bmState.allowLiveLlm) bmState.allowExternalTransmission = false;
      render();
    });

    byId('v7-bm-allow-ext')?.addEventListener('change', ev => {
      bmState.allowExternalTransmission = Boolean(ev.target.checked);
      render();
    });

    byId('v7-bm-run-btn')?.addEventListener('click', () => { void runSuite(activeTabDef.key); });
    byId('v7-sec-refresh-btn')?.addEventListener('click', () => { void loadSecurityAudit(true); });

    host.querySelectorAll('[data-v7-show-all]').forEach(btn => {
      btn.addEventListener('click', () => {
        bmState.showAllCases = btn.dataset.v7ShowAll === '1';
        render();
      });
    });

    host.querySelector('[data-v7-fail-mode]')?.addEventListener('change', ev => {
      bmState.failureModeFilter = ev.target.value || 'all';
      render();
    });
  }

  /* =========================================================================
   * Lazy Initialization on #ecosystem-tab Visibility
   * ========================================================================= */
  function hydrateIfVisible() {
    const ecoTab = byId('ecosystem-tab');
    if (!ecoTab || ecoTab.hidden) return;
    ensureMounted();
    if (!bmState.suiteLastKey && !bmState.suiteInFlightKey) {
      void loadSuite(false);
    }
    if (!bmState.secLastKey && !bmState.secInFlightKey) {
      void loadSecurityAudit(false);
    }
  }

  function init() {
    ensureMounted();
    render();
    hydrateIfVisible();

    const ecoTab = byId('ecosystem-tab');
    if (ecoTab && typeof MutationObserver === 'function' && !bmState.ecoObserver) {
      bmState.ecoObserver = new MutationObserver(() => {
        if (!ecoTab.hidden) {
          hydrateIfVisible();
        }
      });
      bmState.ecoObserver.observe(ecoTab, {attributes: true, attributeFilter: ['hidden']});
    }
  }

  window.lunhengV7Benchmark = {
    loadSuite,
    runSuite,
    loadSecurityAudit,
    getState: () => ({...bmState}),
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
