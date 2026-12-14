'use strict';
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let currentRun = null;
  let openedFromArchive = false;
  let owner = state.input, ownerEpoch = workspaceEpoch, ticket = 0, pending = false;

  function controls(on) {
    pending = on;
    for (const id of ['swarm-arena-start-live', 'swarm-arena-start-mock', 'swarm-arena-resume']) $(id).disabled = on;
  }
  function syncOwner() {
    if (state.input === owner && workspaceEpoch === ownerEpoch) return;
    owner = state.input; ownerEpoch = workspaceEpoch; ticket++;
    currentRun = null; openedFromArchive = false; controls(false); setPhases('idle');
    $('swarm-arena-consent').checked = false;
    $('swarm-arena-response').value = '';
    $('swarm-arena-body').hidden = true; $('swarm-arena-human').hidden = true;
    $('swarm-arena-budget').textContent = ''; $('swarm-arena-status').textContent = '';
    $('swarm-arena-badge').textContent = '尚未开始';
  }
  window.addEventListener('lunheng:state', syncOwner);

  function renderTopologySvg(status = 'idle', run = null) {
    let host = $('swarm-topology-svg-wrap');
    const phasesEl = $('swarm-arena-phases');
    if (!host && phasesEl && phasesEl.parentElement) {
      host = document.createElement('div');
      host.id = 'swarm-topology-svg-wrap';
      host.className = 'swarm-topology-wrap';
      phasesEl.parentElement.insertBefore(host, phasesEl);
    }
    if (!host) return;
    const panel = run?.swarm_panel || {};
    const gate = panel.gate_stats || null;
    const disputed = (panel.disputed_findings || []).length;
    const rulesCount = (run?.review?.roles || []).length || 5;
    const st = status || 'idle';
    const done = step => (st === 'completed' ? true : st === 'awaiting_author' ? step <= 4 : false);
    const active = step => (st === 'running' ? step <= 2 : st === 'awaiting_author' ? step === 5 : false);
    const cls = step => done(step) ? 'is-done' : (active(step) ? 'is-active' : 'is-idle');
    const flowCls = step => (st === 'running' || (st === 'awaiting_author' && step <= 4) || st === 'completed') ? 'is-lit' : '';
    const pulseCls = (st === 'running' || st === 'awaiting_author') ? 'is-flowing' : '';

    const gateSub = gate ? `通过 ${gate.passed} · 拦 ${gate.rejected_unbound}` : '拦截 span_unbound';
    const verifySub = run ? `保留 ${disputed} 条分歧` : '绝不多数决';
    const walSub = st === 'completed' ? '0 重复模型恢复' : (st === 'awaiting_author' ? '已暂停 · 待作者' : 'human() 持久化');

    host.innerHTML = `<svg class="swarm-topology-svg" viewBox="0 0 920 176" role="img" aria-label="WorkSwarm 双轨协同蜂群拓扑图">
      <defs>
        <marker id="sw-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M1 1.5L6.5 4L1 6.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>
        </marker>
      </defs>
      <!-- Dual-track Bezier connectors -->
      <path class="sw-edge ${flowCls(1)} ${pulseCls}" d="M126 88 C 152 88, 154 44, 184 44" marker-end="url(#sw-arrow)"/>
      <path class="sw-edge sw-edge-b ${flowCls(2)} ${pulseCls}" d="M126 88 C 152 88, 154 132, 184 132" marker-end="url(#sw-arrow)"/>
      <path class="sw-edge ${flowCls(3)}" d="M332 44 C 362 44, 364 88, 392 88" marker-end="url(#sw-arrow)"/>
      <path class="sw-edge sw-edge-b ${flowCls(3)} ${pulseCls}" d="M332 132 C 362 132, 364 88, 392 88" marker-end="url(#sw-arrow)"/>
      <path class="sw-edge ${flowCls(4)}" d="M518 88 L 548 88" marker-end="url(#sw-arrow)"/>
      <path class="sw-edge ${flowCls(5)}" d="M674 88 L 704 88" marker-end="url(#sw-arrow)"/>
      <path class="sw-edge ${st === 'completed' ? 'is-lit' : ''}" d="M806 88 L 826 88"/>

      <!-- Node 0: Frozen Manuscript -->
      <g class="sw-node ${st !== 'idle' ? 'is-done' : 'is-idle'}">
        <rect x="12" y="58" width="114" height="60" rx="10"/>
        <text class="sw-node-tag" x="69" y="76" text-anchor="middle">INPUT</text>
        <text class="sw-node-title" x="69" y="94" text-anchor="middle">冻结稿件快照</text>
        <text class="sw-node-sub" x="69" y="109" text-anchor="middle">SHA-256 锚定</text>
      </g>

      <!-- Track A: Deterministic Baseline -->
      <g class="sw-node sw-track-a ${cls(1)}">
        <rect x="184" y="14" width="148" height="60" rx="10"/>
        <text class="sw-node-tag" x="258" y="32" text-anchor="middle">TRACK A · map_parallel</text>
        <text class="sw-node-title" x="258" y="50" text-anchor="middle">确定性基线（${rulesCount} 规则）</text>
        <text class="sw-node-sub" x="258" y="65" text-anchor="middle">权威事实 · 模型不可改写</text>
      </g>

      <!-- Track B: 4-Role Blind Review -->
      <g class="sw-node sw-track-b ${cls(2)}">
        <rect x="184" y="102" width="148" height="60" rx="10"/>
        <text class="sw-node-tag" x="258" y="120" text-anchor="middle">TRACK B · parallel/agent</text>
        <text class="sw-node-title" x="258" y="138" text-anchor="middle">四角色并发盲审</text>
        <text class="sw-node-sub" x="258" y="153" text-anchor="middle">BudgetLedger 预算守护</text>
      </g>

      <!-- Verbatim Gate -->
      <g class="sw-node ${cls(3)}">
        <rect x="392" y="58" width="126" height="60" rx="10"/>
        <text class="sw-node-tag" x="455" y="76" text-anchor="middle">GATE · AgentRail</text>
        <text class="sw-node-title" x="455" y="94" text-anchor="middle">逐字证据闸门</text>
        <text class="sw-node-sub" x="455" y="109" text-anchor="middle">${esc(gateSub)}</text>
      </g>

      <!-- One-Vote Veto verify() -->
      <g class="sw-node ${cls(4)}">
        <rect x="548" y="58" width="126" height="60" rx="10"/>
        <text class="sw-node-tag" x="611" y="76" text-anchor="middle">verify() · VETO</text>
        <text class="sw-node-title" x="611" y="94" text-anchor="middle">一票否决质询</text>
        <text class="sw-node-sub" x="611" y="109" text-anchor="middle">${esc(verifySub)}</text>
      </g>

      <!-- Human WAL + Targeted Recheck -->
      <g class="sw-node ${cls(5)}">
        <rect x="704" y="58" width="104" height="60" rx="10"/>
        <text class="sw-node-tag" x="756" y="76" text-anchor="middle">human() WAL</text>
        <text class="sw-node-title" x="756" y="94" text-anchor="middle">作者关口</text>
        <text class="sw-node-sub" x="756" y="109" text-anchor="middle">${esc(walSub)}</text>
      </g>

      <g class="sw-node ${st === 'completed' ? 'is-done' : 'is-idle'}">
        <rect x="826" y="58" width="84" height="60" rx="10"/>
        <text class="sw-node-tag" x="868" y="76" text-anchor="middle">CLOSED</text>
        <text class="sw-node-title" x="868" y="94" text-anchor="middle">定向复核</text>
        <text class="sw-node-sub" x="868" y="109" text-anchor="middle">${st === 'completed' ? '✓ 已闭环' : '待恢复'}</text>
      </g>
    </svg>`;
  }

  function setPhases(status, run = null) {
    renderTopologySvg(status, run);
    const nodes = document.querySelectorAll('#swarm-arena-phases [data-swarm-phase]');
    const completedCount = status === 'completed' ? 6 : (status === 'awaiting_author' ? 4 : 0);
    nodes.forEach((node, idx) => {
      node.classList.toggle('done', idx < completedCount);
      node.classList.toggle('active', idx === completedCount && status !== 'idle');
    });
  }

  async function pollJob(jobId, serial) {
    for (let i = 0; i < 360; i++) {
      await new Promise(r => setTimeout(r, 700));
      if (serial !== ticket) return null;
      const resp = await fetch('/api/jobs/' + encodeURIComponent(jobId), {cache: 'no-store'});
      if (!resp.ok) throw new Error('任务状态查询失败');
      const job = await resp.json();
      const st = job.state || job.status;
      if (st === 'completed') return job.result;
      if (st === 'failed' || st === 'interrupted') {
        throw new Error(job.error || '双轨协同蜂群执行失败');
      }
    }
    throw new Error('双轨协同蜂群仍在后台运行，请稍后刷新');
  }

  function renderRun(run) {
    currentRun = run;
    if (run) window.dispatchEvent(new CustomEvent('lunheng:swarm-run', {detail: {run}}));
    const badge = $('swarm-arena-badge');
    const budgetEl = $('swarm-arena-budget');
    const body = $('swarm-arena-body');
    const humanBox = $('swarm-arena-human');
    if (!run) return;
    setPhases(run.status, run);
    if (badge) {
      const labelMap = {awaiting_author: 'WAL 暂停 · 等待作者补证', completed: '已完成闭环复核', failed: '执行失败'};
      badge.textContent = (run.mock_mode ? '离线夹具 · ' : '模型运行 · ') + (labelMap[run.status] || run.status);
      badge.className = 'pill ' + (run.status === 'completed' ? 'resolved' : (run.status === 'awaiting_author' ? 'unverified' : 'neutral'));
    }
    const panel = run.swarm_panel || {};
    const b = panel.budget || {};
    if (budgetEl) {
      const spent = Number(b.spent ?? 0);
      const total = Number(b.total ?? 24000);
      const pct = total > 0 ? Math.min(100, Math.round((spent / total) * 100)) : 0;
      budgetEl.innerHTML = `<span class="swarm-budget-inline"><span>BudgetLedger：<b>${spent.toLocaleString()}</b> / ${total.toLocaleString()} tokens (${pct}%) · ${esc(panel.model || '—')}</span><span class="swarm-budget-bar"><i style="width:${pct}%"></i></span></span>`;
    }
    if (body) {
      body.hidden = false;
      const roles = (run.review && run.review.roles) || [];
      const blind = panel.blind_roles || [];
      const gate = panel.gate_stats || {total: 0, passed: 0, rejected_unbound: 0};
      const verified = panel.verified_findings || [];
      const disputed = panel.disputed_findings || [];
      const rejected = panel.rejected_proposals || [];

      const rejectedHtml = rejected.length ? `
        <details class="swarm-quarantine-box">
          <summary>🛡️ 查看逐字证据闸门已拦截的 ${rejected.length} 条未绑定引文（span_unbound）</summary>
          <div class="swarm-quarantine-list">${rejected.map(item => `
            <div class="swarm-quarantine-item">
              <div class="exp-card-head">
                <b>${esc(item.title || '未命名候选')}</b>
                <span class="pill confirmed">SPAN_UNBOUND 已拦截 · ${esc(item.role_name || item.role_id || '')}</span>
              </div>
              <p style="margin:4px 0 0;font-size:12.5px;color:var(--text-secondary);">未能逐字匹配的引文（目标 ${esc(item.paragraph_id || '—')}）：<code>“${esc(item.quote || '')}”</code></p>
            </div>`).join('')}</div>
        </details>` : '';

      const disputeHtml = disputed.length ? disputed.map(item => {
        const objections = (item.votes || []).filter(v => v.decision === 'fail');
        const supports = (item.votes || []).filter(v => v.decision === 'pass');
        return `<article class="swarm-dispute-card">
          <div class="swarm-dispute-head">
            <span>⚡ 一票否决保留分歧 · ${esc(item.title)}</span>
            <span>${esc(item.paragraph_id)} · 绝不多数决</span>
          </div>
          <div class="swarm-dispute-cols">
            <div class="swarm-dispute-col">
              <h4>提出方与支持论据（${esc(item.role_name)}）</h4>
              <p style="margin:0 0 6px;">${esc(item.reason)}</p>
              <blockquote style="margin:0 0 6px;font-size:12px;">“${esc(item.quote)}”</blockquote>
              ${supports.map(s => `<p class="muted" style="margin:4px 0 0;font-size:12px;">✓ ${esc(s.role_name)}：${esc(s.feedback)}</p>`).join('')}
            </div>
            <div class="swarm-dispute-col">
              <h4>反对方质询论据（SwarmFlow verify()）</h4>
              ${objections.map(o => `<p style="margin:0 0 6px;color:var(--danger);">✗ <b>${esc(o.role_name)}</b>：${esc(o.feedback)}</p>`).join('')}
              <p class="muted" style="margin:6px 0 0;font-size:12px;">程序按 one-vote veto 语义保留双方观点，最终由作者结合原始材料裁决。</p>
            </div>
          </div>
        </article>`;
      }).join('') : '<p class="muted" style="margin:8px 0 0;">本轮交叉质询未出现反对票分歧。</p>';

      const verifiedHtml = verified.length ? `<div style="margin-top:10px;display:flex;flex-direction:column;gap:8px;">${verified.map(item => `
        <div class="exp-card">
          <div class="exp-card-head">
            <b>${esc(item.title)}</b>
            <span class="pill resolved">${esc(item.status === 'corroborated' ? '同源角色意见一致 · 待复核' : '单一来源待核实')} · ${esc(item.paragraph_id)}</span>
          </div>
          <p style="margin:0 0 4px;font-size:13px;">${esc(item.reason)}</p>
          <small class="muted">原文逐字锚点：“${esc(item.quote)}” · 建议：${esc(item.suggested_action)}</small>
        </div>`).join('')}</div>` : '';

      body.innerHTML = `
        <div class="swarm-tracks">
          <div class="swarm-track-card">
            <h3>轨道 A · 确定性事实基线 <span class="pill resolved">map_parallel · 本机规则</span></h3>
            <div class="swarm-role-grid">${roles.map(r => `
              <div class="swarm-role-card"><b>${esc(r.name || r.id)}</b><span class="muted">发现 ${(r.findings || []).length} 项 · 规则复算</span></div>`).join('')}</div>
          </div>
          <div class="swarm-track-card">
            <h3>轨道 B · 四角色并发盲审 <span class="inv-badge">parallel + agent()</span></h3>
            <div class="swarm-role-grid">${blind.map(r => `
              <div class="swarm-role-card"><b>${esc(r.name)}</b><span class="muted">通过 ${r.accepted} 条 · 闸门拦截 ${r.rejected} 条</span></div>`).join('')}</div>
          </div>
        </div>
        <div class="swarm-funnel">
          <span><b>逐字证据闸门漏斗</b></span>
          <span>盲审候选总数：<strong>${gate.total}</strong></span>
          <span style="color:var(--success);">✓ 逐字命中放行：<strong>${gate.passed}</strong></span>
          <span style="color:var(--danger);">✗ 拦截未绑定引文（span_unbound）：<strong>${gate.rejected_unbound}</strong></span>
          <span>交叉质询保留分歧：<strong>${disputed.length}</strong></span>
        </div>
        ${rejectedHtml}
        ${disputeHtml}
        ${verifiedHtml}
        ${run.status === 'completed' ? '<div class="swarm-wal-complete-banner">✓ WorkSwarm WAL 恢复与定向复核已完成 · Journal 已复用前序盲审投票（0 重复模型费用）· 已签发新版审计链</div>' : ''}
        <p class="muted" style="margin:10px 0 0;font-size:12px;">诚实边界：${esc(panel.caveat || '')}（运行编号：<code>${esc(run.run_id)}</code>）</p>`;
    }
    if (humanBox) {
      humanBox.hidden = run.status !== 'awaiting_author';
      if (!humanBox.hidden && !humanBox.querySelector('.swarm-stance-presets')) {
        const bar = document.createElement('div');
        bar.className = 'swarm-stance-presets';
        bar.innerHTML = '<button type="button" class="text-btn" data-stance="0">填写证据位置</button><button type="button" class="text-btn" data-stance="1">填写修订说明</button>';
        bar.querySelectorAll('[data-stance]').forEach((btn, idx) => {
          btn.onclick = () => {
            const ta = $('swarm-arena-response');
            if (ta) {
              ta.placeholder = idx === 0 ? '请写明段落或表格位置、原文及你的判断。' : '请写明实际修改内容、适用范围与尚缺材料。';
              ta.focus();
            }
          };
        });
        const ta = $('swarm-arena-response');
        if (ta && ta.parentElement) ta.parentElement.insertBefore(bar, ta);
      }
    }
  }

  async function startSwarm(mockMode) {
    syncOwner();
    if (pending || state.locked) return;
    const status = $('swarm-arena-status');
    if (!state.input) {
      status.textContent = '请先在「证据预审」载入一份稿件。';
      return;
    }
    if (!mockMode && !$('swarm-arena-consent')?.checked) {
      status.textContent = '请先勾选上方的联网模型授权同意，或点击「离线蜂群引擎体验」。';
      return;
    }
    setPhases('running');
    status.textContent = mockMode
      ? '正在启动 WorkSwarm 真实引擎（离线夹具模式：map_parallel + parallel/agent + 逐字闸门 + verify 一票否决 + human WAL）…'
      : '正在启动 WorkSwarm 双轨协同蜂群并调用已配置 openJiuwen 模型执行 4 角色盲审与交叉质询…';
    const serial = ++ticket;
    controls(true);
    const consent = $('swarm-arena-consent').checked;
    $('swarm-arena-consent').checked = false;
    try {
      const submitted = await api('/api/agentic-workflow/start', {
        input: state.input,
        provenance: state.provenance || undefined,
        consent,
        mock_mode: Boolean(mockMode),
        token_budget: 24000,
      });
      const result = await pollJob(submitted.job_id || submitted.id, serial);
      if (!result || serial !== ticket) return;
      openedFromArchive = false;
      renderRun(result);
      status.textContent = result.status === 'awaiting_author'
        ? `双轨蜂群已真实暂停于 WorkSwarm WAL 人工关口（run_id: ${result.run_id}）。请审阅分歧并提交作者回应以恢复定向复核。`
        : `双轨蜂群已完成全部 6 阶段复核（run_id: ${result.run_id}）。`;
      toast('WorkSwarm 双轨协同蜂群阶段完成');
    } catch (err) {
      if (serial !== ticket) return;
      setPhases('idle');
      status.textContent = '启动失败：' + err.message;
    } finally { if (serial === ticket) controls(false); }
  }

  async function resumeSwarm() {
    const status = $('swarm-arena-status');
    syncOwner();
    if (pending || state.locked || !currentRun || !currentRun.pending) return;
    const text = ($('swarm-arena-response')?.value || '').trim();
    if (!text) {
      status.textContent = '请先填写作者核查与修改说明。';
      return;
    }
    const previous = currentRun.history?.[0]?.input_snapshot;
    if (openedFromArchive && previous && (state.dirty || !state.review ||
        currentRun.history[0].input_hash !== state.review.input_hash) &&
        !window.confirm('使用当前稿件「' + (state.input.manuscript.title || '未命名稿件') +
          '」作为这次复核的修订材料？原任务为「' + (previous.manuscript.title || '未命名稿件') + '」。')) return;
    status.textContent = '正在从 WorkSwarm WAL 恢复蜂群任务并执行定向确定性复核（Journal 自动复用前序结果）…';
    const serial = ++ticket;
    controls(true);
    try {
      const submitted = await api('/api/agentic-workflow/respond', {
        run_id: currentRun.run_id,
        correlation_id: currentRun.pending.correlation_id,
        response: text,
        input: state.input,
        provenance: state.provenance || undefined,
      });
      const result = await pollJob(submitted.job_id || submitted.id, serial);
      if (!result || serial !== ticket) return;
      renderRun(result);
      status.textContent = `已从 WAL 成功恢复并完成定向复核！历史版本数：${(result.history || []).length}。`;
      toast('WAL 恢复与定向复核已完成');
    } catch (err) {
      if (serial !== ticket) return;
      status.textContent = '恢复失败：' + err.message;
    } finally { if (serial === ticket) controls(false); }
  }

  if ($('swarm-arena-start-live')) $('swarm-arena-start-live').onclick = () => startSwarm(false);
  if ($('swarm-arena-start-mock')) $('swarm-arena-start-mock').onclick = () => startSwarm(true);
  if ($('swarm-arena-resume')) $('swarm-arena-resume').onclick = resumeSwarm;

  const archive = document.createElement('div');
  archive.className = 'button-row';
  archive.innerHTML = '<button type="button" class="text-btn" data-list-runs>读取已存蜂群任务</button><select aria-label="选择已存蜂群任务" hidden></select><button type="button" class="btn small" data-open-run hidden>打开任务</button>';
  $('swarm-arena-status').after(archive);
  const select = archive.querySelector('select');
  const openRun = archive.querySelector('[data-open-run]');
  archive.querySelector('[data-list-runs]').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const data = await api('/api/agentic-workflows');
      select.replaceChildren(...data.runs.map(item => new Option(
        (item.title || '未命名稿件') + ' · ' + item.run_id.slice(-8) + ' · ' + (item.status === 'awaiting_author' ? '等待作者' : item.status), item.run_id)));
      select.hidden = openRun.hidden = !select.options.length;
      $('swarm-arena-status').textContent = !data.available ? data.reason : data.runs.length ? '选择一项记录打开。' : '本机尚无双轨蜂群任务。';
    } catch (error) { $('swarm-arena-status').textContent = '任务列表读取失败：' + error.message; }
    finally { button.disabled = false; }
  };
  openRun.onclick = async () => {
    if (pending || !select.value) return;
    const serial = ++ticket;
    controls(true);
    try {
      const run = await api('/api/agentic-workflows/' + encodeURIComponent(select.value));
      if (serial !== ticket) return;
      openedFromArchive = true;
      renderRun(run);
      $('swarm-arena-response').value = '';
      $('swarm-arena-status').textContent = run.status === 'awaiting_author'
        ? '已打开等待作者的任务。提交将使用当前工作区的材料，请核对稿名与修订内容。' : '已打开本机保存的运行记录。';
    } catch (error) { if (serial === ticket) $('swarm-arena-status').textContent = '任务读取失败：' + error.message; }
    finally { if (serial === ticket) controls(false); }
  };

  setPhases('idle');
  window.lunhengSwarmArena = {startSwarm, renderRun};
})();
