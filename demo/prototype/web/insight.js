'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const pct = value => value == null ? '—' : (value * 100).toFixed(value === 0 || value === 1 ? 0 : 1) + '%';
  const STATUS = {confirmed: '已确认', unverified: '待核实', resolved: '已解决', clear: '通过'};
  const SEVERITY = {high: '高', medium: '中', low: '低'};

  const model = {data: null, review: null, pending: 0, error: '', stale: false, timer: 0, key: ''};

  function signature(payload) {
    return [workspaceEpoch, payload.review.integrity?.chain_head || payload.review.input_hash, payload.review.version,
      (payload.review.findings || []).length, state.dirty ? 1 : 0, payload.history.length].join('|');
  }

  function currentPayload() {
    const review = state.review;
    const input = review?.input_snapshot || state.input;
    if (!review || !input) return null;
    return {input, review, history: state.history || [], provenance: state.provenance || undefined,
      material_changed: Boolean(state.dirty)};
  }

  function schedule() {
    clearTimeout(model.timer);
    model.timer = setTimeout(refresh, 140);
  }

  function clearChrome() {
    const pill = $('cmd-quality');
    if (pill) pill.hidden = true;
    const label = $('cmd-material');
    const meta = $('cmd-meta');
    if (label) label.textContent = (state.input && state.input.manuscript && state.input.manuscript.title) || '当前材料';
    if (meta) {
      const paragraphs = (state.input && state.input.manuscript && state.input.manuscript.paragraphs) || [];
      meta.textContent = paragraphs.length ? paragraphs.length + ' 段' : '';
    }
  }

  async function refresh(force = false) {
    const payload = currentPayload();
    if (!payload) { ++model.pending; model.data = null; model.key = ''; clearChrome(); render(); return; }
    const key = signature(payload);
    if (!force && model.data && key === model.key) { render(); return; }
    const ticket = ++model.pending;
    try {
      const response = await fetch('/api/insights', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: lunhengJSON.stringify(payload),
      });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const data = await response.json();
      if (ticket !== model.pending || payload.review !== state.review || state.dirty || key !== signature(payload)) return;
      model.data = data;
      model.review = payload.review;
      model.key = key;
      model.error = '';
      model.stale = Boolean(state.dirty);
    } catch (error) {
      if (ticket !== model.pending || payload.review !== state.review || key !== signature(payload)) return;
      model.error = '质量指标读取失败';
      model.stale = true;
    }
    render();
  }

  function meter(label, value, denominator, hint) {
    const width = value == null ? 0 : Math.max(2, Math.min(100, value * 100));
    return `<div class="qs-meter" title="${esc(hint)}">
      <span class="qs-meter-label">${esc(label)}</span>
      <span class="qs-meter-track" role="img" aria-label="${esc(label + ' ' + pct(value))}"><i style="width:${width}%"></i></span>
      <b>${pct(value)}</b>${denominator ? `<small>${esc(denominator)}</small>` : ''}
    </div>`;
  }

  function renderStrip() {
    const strip = $('quality-strip');
    if (!strip) return;
    if (!state.review) { strip.hidden = true; return; }
    const data = model.data;
    if (!data) { strip.hidden = true; return; }
    strip.hidden = false;
    const findings = data.findings, evidence = data.evidence, resolution = data.resolution;
    const material = data.material, versions = data.versions;
    const pill = $('cmd-quality'), pillText = $('cmd-quality-text');
    if (pill && pillText) {
      pill.hidden = false;
      pill.classList.toggle('is-risk', findings.high_open > 0);
      pill.classList.toggle('is-stale', model.stale);
      pillText.textContent = `${model.stale ? '上一版 · ' : ''}证据覆盖 ${pct(evidence.anchored_coverage)} · ${findings.high_open} 高风险`;
      pill.onclick = () => window.lunhengApp?.showTab('overview');
      pill.title = '证据锚点覆盖率与高风险未决工单；点击打开质量总览';
    }
    const materialLabel = $('cmd-material'), materialMeta = $('cmd-meta');
    if (materialLabel) materialLabel.textContent = material.title || '当前材料';
    if (materialMeta) materialMeta.textContent = `${material.paragraphs} 段 · ${material.source_documents} 个来源`
      + (versions.review_version ? ` · 审查 v${versions.review_version}` : '');
    $('quality-strip-body').innerHTML = `
      <div class="qs-figure">
        <span class="eyebrow">质量快照</span>
        <b>${findings.total}</b><span>张工单</span>
        <em class="qs-risk ${findings.high_open ? 'has-risk' : ''}">${findings.high_open} 高风险未决</em>
        ${model.stale ? '<em class="qs-stale">材料已更改 · 指标对应上次审查</em>' : ''}
      </div>
      <div class="qs-meters">
        ${meter('证据锚点覆盖', evidence.anchored_coverage, evidence.anchored_findings + '/' + findings.total, '带有可解析锚点的工单占比')}
        ${meter('来源可追溯', evidence.source_linked_coverage, evidence.source_linked_findings + '/' + findings.total, '能回到来源文件或源行范围的工单占比')}
        ${meter('解决率', resolution.rate, resolution.resolved + '/' + resolution.denominator, '已解决 ÷（已确认 + 已解决）')}
      </div>
      <div class="qs-actions">
        <button type="button" class="text-btn" id="quality-strip-open">展开总览 ↗</button>
        <button type="button" class="icon-btn" id="quality-strip-refresh" title="重新计算质量指标" aria-label="重新计算质量指标">↻</button>
      </div>`;
    $('quality-strip-open').onclick = () => window.lunhengApp?.showTab('overview');
    $('quality-strip-refresh').onclick = () => refresh(true);
  }

  function kpi(value, label, note, tone = '', ratio = null) {
    let ring = '';
    if (typeof ratio === 'number' && Number.isFinite(ratio)) {
      const clamped = Math.max(0, Math.min(1, ratio));
      const r = 13, c = 2 * Math.PI * r;
      const offset = (c * (1 - clamped)).toFixed(2);
      ring = `<svg class="kpi-ring" viewBox="0 0 34 34" aria-hidden="true"><circle class="ring-track" cx="17" cy="17" r="${r}"/><circle class="ring-fill" cx="17" cy="17" r="${r}" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${offset}"/></svg>`;
    }
    return `<div class="kpi ${tone}"><div class="kpi-ring-row"><span class="kpi-value">${value}</span>${ring}</div><span class="kpi-label">${esc(label)}</span>${note ? `<span class="kpi-note">${esc(note)}</span>` : ''}</div>`;
  }

  function bar(rows) {
    const total = rows.reduce((sum, row) => sum + row.count, 0);
    if (!total) return '<p class="muted">尚无记录。</p>';
    return `<div class="dist-bar" role="img" aria-label="${esc(rows.map(r => r.label + ' ' + r.count).join('，'))}">${rows.map(row =>
      row.count ? `<i class="dist-${row.key}" style="width:${(row.count / total * 100).toFixed(2)}%" title="${esc(row.label + ' ' + row.count)}"></i>` : ''
    ).join('')}</div>
    <ul class="dist-legend">${rows.map(row => `<li><i class="dist-dot dist-${row.key}"></i><span>${esc(row.label)}</span><b>${row.count}</b></li>`).join('')}</ul>`;
  }

  function findingRows(ids, data) {
    const findings = (state.review?.findings || []);
    const byId = new Map(findings.map(f => [f.id, f]));
    return ids.map(id => {
      const finding = byId.get(id) || {id, title: id};
      return `<li><button type="button" class="risk-row" data-graph-finding="${esc(id)}">
        <span class="sev sev-${esc(finding.severity || 'low')}">${esc(SEVERITY[finding.severity] || '—')}</span>
        <span class="risk-title">${esc(finding.title || id)}</span>
        <span class="risk-state">${esc(STATUS[finding.status] || finding.status || '')}</span>
      </button></li>`;
    }).join('');
  }

  function radarCard(coverage) {
    const roles = (coverage && Array.isArray(coverage.roles) && coverage.roles.length) ? coverage.roles : [];
    if (!roles.length) return '';
    const cx = 150, cy = 122, maxR = 78;
    const n = roles.length;
    const pts = roles.map((role, idx) => {
      const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / n;
      const executed = role.status === 'executed';
      const checks = Math.max(1, Number(role.checks_total || 0));
      const open = Number(role.open_findings || 0);
      const ratio = !executed ? 0.14 : Math.max(0.22, Math.min(1, (checks - Math.min(open, checks)) / checks));
      const x = cx + Math.cos(angle) * maxR * ratio;
      const y = cy + Math.sin(angle) * maxR * ratio;
      const lx = cx + Math.cos(angle) * (maxR + 24);
      const ly = cy + Math.sin(angle) * (maxR + 18);
      return {role, idx, angle, executed, checks, open, ratio, x, y, lx, ly};
    });
    const ringPoly = scale => pts.map(p => `${(cx + Math.cos(p.angle) * maxR * scale).toFixed(1)},${(cy + Math.sin(p.angle) * maxR * scale).toFixed(1)}`).join(' ');
    const dataPoly = pts.map(p => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    const roleShort = name => String(name || '').replace(/(审查员|核查员|员)$/, '') || String(name || '');
    const svg = `<svg class="coverage-radar-svg" viewBox="0 0 300 244" role="img" aria-label="五类确定性规则无未决比例雷达图">
      ${[0.25, 0.5, 0.75, 1].map(s => `<polygon class="radar-ring" points="${ringPoly(s)}"/>`).join('')}
      ${pts.map(p => `<line class="radar-axis" x1="${cx}" y1="${cy}" x2="${(cx + Math.cos(p.angle) * maxR).toFixed(1)}" y2="${(cy + Math.sin(p.angle) * maxR).toFixed(1)}"/>`).join('')}
      <polygon class="radar-area" points="${dataPoly}"/>
      ${pts.map(p => `<circle class="radar-dot ${p.open > 0 ? 'has-open' : 'is-clear'}" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.2"><title>${esc(p.role.name)}：已执行 ${p.checks} 项 · 未决 ${p.open} 项</title></circle>`).join('')}
      ${pts.map(p => `<text class="radar-label" x="${p.lx.toFixed(1)}" y="${p.ly.toFixed(1)}" text-anchor="${Math.abs(Math.cos(p.angle)) < 0.2 ? 'middle' : (Math.cos(p.angle) > 0 ? 'start' : 'end')}" dominant-baseline="middle">${esc(roleShort(p.role.name))}</text>`).join('')}
    </svg>`;
    const legend = pts.map(p => `
      <button type="button" class="radar-legend-row" data-radar-role="${esc(p.role.id || '')}" title="跳转到证据预审并筛选「${esc(p.role.name)}」工单">
        <i class="radar-dot-swatch ${p.open > 0 ? 'has-open' : 'is-clear'}"></i>
        <span class="radar-legend-name">${esc(p.role.name)}</span>
        <b>${p.open > 0 ? `${p.open} 未决` : '0 未决'}</b>
        <small>${p.checks} 项规则</small>
      </button>`).join('');
    return `<section class="panel overview-card span-2 radar-card">
      <div class="panel-heading">
        <div><h3>五维确定性核查轮廓（Radar）</h3><p class="muted">外圈代表该维度无未决规则工单，内缩代表存在需复核项；点击维度可直达筛选工单。不构成论文评分。</p></div>
        <span class="pill neutral">${coverage.executed_roles} / ${coverage.expected_roles} 维已复算</span>
      </div>
      <div class="radar-layout">
        <div class="radar-canvas">${svg}</div>
        <div class="radar-legend">${legend}</div>
      </div>
    </section>`;
  }

  function coverageCard(coverage) {
    return `<section class="panel overview-card span-2 coverage-card"><div class="panel-heading"><div><h3>核查覆盖与执行记录</h3><p class="muted">五类角色均读取当前审查的 roles 与 checks；缺记录不等于已通过。</p></div><span class="pill neutral">${coverage.executed_roles} / ${coverage.expected_roles} 类</span></div>
      <div class="coverage-grid">${coverage.roles.map(role => `<div class="coverage-role ${esc(role.status)}"><span class="coverage-mark" aria-hidden="true">${role.status === 'executed' ? '✓' : '—'}</span><div><b>${esc(role.name)}</b><small>${role.status === 'executed' ? `已记录 ${role.checks_total} 项检查 · ${role.open_findings} 张未决` : '旧记录未提供此角色结果'}</small></div></div>`).join('')}</div>
      <p class="coverage-boundary">检查记录：${coverage.checks.total} 项 · 通过 ${coverage.checks.clear} · 已确认 ${coverage.checks.confirmed} · 待核实 ${coverage.checks.unverified} · 失败 ${coverage.checks.failed}。覆盖率只描述执行记录，不评价科学质量。</p></section>`;
  }

  function checklistCard(items) {
    const labels = {done: '已核对', attention: '待处理', confirm: '作者确认', not_required: '暂不需要'};
    return `<section class="panel overview-card span-2 checklist-card"><div class="panel-heading"><div><h3>投稿准备清单</h3><p class="muted">由上述真实核查状态派生，不代表期刊录用标准，也不预测论文质量。</p></div></div>
      <div class="checklist-grid">${items.map(item => `<div class="checklist-row ${esc(item.status)}"><span class="checklist-status">${esc(labels[item.status] || item.status)}</span><div><b>${esc(item.title)}</b><p>${esc(item.detail)}</p><small>${esc(item.action)}</small></div></div>`).join('')}</div></section>`;
  }

  function renderOverview() {
    const root = $('overview-body');
    if (!root) return;
    if (!state.review) {
      root.innerHTML = `<div class="empty-state"><span class="empty-mark">衡</span><h3>先完成一次证据预审</h3>
        <p>质量总览只统计已产生的真实工单与来源，不会用示例数据填充。</p>
        <button type="button" class="btn primary" id="overview-start">回到证据预审 ↗</button></div>`;
      $('overview-start').onclick = () => window.lunhengApp?.showTab('review');
      return;
    }
    if (!model.data) {
      root.innerHTML = `<p class="muted">${model.error ? '质量指标暂不可用：' + esc(model.error) : '正在计算质量指标…'}</p>`;
      return;
    }
    const data = model.data, findings = data.findings, evidence = data.evidence,
      resolution = data.resolution, material = data.material, versions = data.versions;
    root.innerHTML = `
      <div class="overview-head">
        <div><span class="eyebrow">RESEARCH QUALITY</span><h2>${esc(material.title || '当前材料')}</h2>
          <p>${material.paragraphs} 段 · ${material.tables} 张表 · ${material.source_documents} 个来源文件${material.pages ? ' · ' + material.pages + ' 页' : ''} · 审查版本 v${esc(versions.review_version ?? '—')}</p></div>
        <div class="overview-head-side">
          <span class="stamp ${model.stale ? 'stale' : ''}">${model.stale ? '材料已更改' : '与当前审查同步'}</span>
          <button type="button" class="btn small" id="overview-refresh">重新计算</button>
        </div>
      </div>
      <div class="kpi-grid">
        ${kpi(findings.total, '工单总数', '来自确定性规则')}
        ${kpi(findings.high_open, '高风险未决', '严重度 high 且未解决', findings.high_open ? 'tone-risk' : 'tone-clear', findings.total ? findings.high_open / findings.total : 0)}
        ${kpi(pct(evidence.anchored_coverage), '证据锚点覆盖', evidence.anchored_findings + ' / ' + findings.total + ' 张可定位', '', evidence.anchored_coverage ?? 0)}
        ${kpi(pct(evidence.source_linked_coverage), '来源可追溯', evidence.source_linked_findings + ' / ' + findings.total + ' 张有来源', '', evidence.source_linked_coverage ?? 0)}
        ${kpi(pct(resolution.rate), '解决率', resolution.resolved + ' / ' + resolution.denominator + ' 张已解决', resolution.rate === 1 ? 'tone-clear' : '', resolution.rate ?? 0)}
        ${kpi(versions.history_reviews, '版本深度', '本会话保留的审查版本')}
      </div>
      <section class="panel dual-track-banner" aria-label="openJiuwen 双轨智能体协作概览">
        <div class="dual-track-item">
          <span class="inv-badge">轨道 A · 确定性基线</span>
          <b>${data.coverage.executed_roles} / ${data.coverage.expected_roles} 规则专家已复算</b>
          <small class="muted">0 幻觉权威事实底稿，模型意见不可自动关闭</small>
        </div>
        <div class="dual-track-item">
          <span class="inv-badge">轨道 B · openJiuwen Agent</span>
          <b>ReAct 6 工具链 + VerbatimEvidenceRail</b>
          <small class="muted">逐字引文校验、WorkSwarm 一票否决与 LLMCallOperator 演进</small>
        </div>
        <div class="dual-track-actions">
          <button type="button" class="btn small" id="ov-open-inv">⚡ 打开 AI 调查员</button>
          <button type="button" class="btn small" id="ov-open-swarm">双轨协同蜂群 ↗</button>
          <button type="button" class="btn small" id="ov-open-eco">🛡️ openJiuwen 生态</button>
          <button type="button" class="btn small" id="ov-open-evo">演进工作室</button>
        </div>
      </section>
      <div class="overview-grid">
        ${radarCard(data.coverage)}
        ${coverageCard(data.coverage)}
        ${checklistCard(data.submission_checklist)}
        <section class="panel overview-card"><div class="panel-heading"><div><h3>工单状态分布</h3><p class="muted">规则结论，不含模型候选。</p></div></div>
          ${bar([
            {key: 'confirmed', label: '已确认', count: findings.by_status.confirmed},
            {key: 'unverified', label: '待核实', count: findings.by_status.unverified},
            {key: 'resolved', label: '已解决', count: findings.by_status.resolved},
            {key: 'clear', label: '通过', count: findings.by_status.clear},
          ])}</section>
        <section class="panel overview-card"><div class="panel-heading"><div><h3>严重度分布</h3><p class="muted">来自每条工单的 severity 字段。</p></div></div>
          ${bar([
            {key: 'high', label: '高', count: findings.by_severity.high},
            {key: 'medium', label: '中', count: findings.by_severity.medium},
            {key: 'low', label: '低', count: findings.by_severity.low},
          ])}</section>
        <section class="panel overview-card span-2"><div class="panel-heading"><div><h3>高风险未决</h3><p class="muted">优先处理这些工单；点击进入图谱查看证据链。</p></div><button type="button" class="text-btn" data-open-graph>在证据图谱中查看 ↗</button></div>
          ${findings.high_open ? `<ul class="risk-list">${findingRows((state.review.findings || []).filter(f => f.severity === 'high' && !['resolved', 'clear'].includes(f.status)).map(f => f.id), data)}</ul>` : '<p class="clear-note">当前没有高风险未决工单。</p>'}</section>
        <section class="panel overview-card span-2"><div class="panel-heading"><div><h3>证据缺口</h3><p class="muted">没有可解析锚点，或有锚点但回不到来源文件的工单。</p></div></div>
          <div class="gap-grid">
            <div><h4>无可解析锚点 · ${evidence.orphan_findings.length}</h4>${evidence.orphan_findings.length ? `<ul class="risk-list">${findingRows(evidence.orphan_findings, data)}</ul>` : '<p class="clear-note">每条工单都能回到稿件位置。</p>'}</div>
            <div><h4>有位置但无来源 · ${evidence.unlinked_findings.length}</h4>${evidence.unlinked_findings.length ? `<ul class="risk-list">${findingRows(evidence.unlinked_findings, data)}</ul>` : '<p class="clear-note">所有可定位工单都带有来源文件或源行范围。</p>'}</div>
          </div></section>
      </div>
      <details class="definitions"><summary>这些指标如何计算</summary><dl>${Object.entries(data.definitions).map(([key, text]) => `<dt>${esc(key)}</dt><dd>${esc(text)}</dd>`).join('')}</dl></details>`;
    $('overview-refresh').onclick = () => refresh(true);
    if ($('ov-open-inv')) $('ov-open-inv').onclick = () => window.lunhengInvestigator?.open(null);
    if ($('ov-open-swarm')) $('ov-open-swarm').onclick = () => window.lunhengApp?.showTab('workflow');
    if ($('ov-open-eco')) $('ov-open-eco').onclick = () => window.lunhengApp?.showTab('ecosystem');
    if ($('ov-open-evo')) $('ov-open-evo').onclick = () => window.lunhengApp?.showTab('settings');
    root.querySelectorAll('[data-radar-role]').forEach(btn => btn.onclick = () => {
      const roleId = btn.dataset.radarRole;
      window.lunhengApp?.showTab('review');
      const sel = $('finding-role');
      if (sel && roleId) {
        sel.value = roleId;
        if (typeof renderFindings === 'function') renderFindings();
        window.lunhengInnovations?.enhanceRoleBar();
      }
    });
    root.querySelectorAll('[data-open-graph]').forEach(button => button.onclick = () => window.lunhengApp?.showTab('graph'));
    root.querySelectorAll('[data-graph-finding]').forEach(button => button.onclick = () => {
      window.lunhengApp?.showTab('graph');
      window.lunhengGraph?.focus(button.dataset.graphFinding);
    });
  }

  function render() {
    renderStrip();
    renderOverview();
    const payload = currentPayload();
    window.lunhengQueue?.render(payload && signature(payload) === model.key && !model.error ? model.data : null);
  }

  window.addEventListener('lunheng:state', () => {
    model.stale = Boolean(state.review && state.dirty);
    if (!state.review || (model.review && model.review !== state.review)) {
      ++model.pending;
      model.data = null;
      model.review = null;
      model.key = '';
      model.error = '';
      clearChrome();
    }
    if (state.review && !state.dirty) schedule();
    render();
  });

  window.lunhengInsight = {schedule, refresh, render};
  document.addEventListener('DOMContentLoaded', () => {});
  // app.js is loaded before this file; run after it has bound the first review.
  setTimeout(() => { if (state.review) schedule(); }, 0);
})();
