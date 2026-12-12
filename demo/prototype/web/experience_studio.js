'use strict';
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let source = null;
  let operation = 0;
  const CAT_LABELS = {
    false_positive_pattern: '疑似误报 / 语境限定',
    domain_convention: '领域术语口径',
    revision_playbook: '高频修订清单',
  };
  const STATUS_LABELS = {
    pending: '待作者审签',
    approved: '已批准生效',
    rejected: '已拒绝',
    rolled_back: '已回滚',
  };

  function render(snapshot) {
    const pill = $('evo-version-pill');
    if (pill) {
      pill.textContent = `演进 v${snapshot.active_evolution_version || 0}`;
      pill.className = 'pill ' + (snapshot.active_evolution_version > 0 ? 'resolved' : 'neutral');
    }
    const expRoot = $('exp-list');
    if (expRoot) {
      const items = snapshot.experiences || [];
      expRoot.innerHTML = items.length ? items.map(item => `
        <article class="exp-card">
          <div class="exp-card-head">
            <div><span class="pill neutral">${esc(CAT_LABELS[item.category] || item.category)}</span> <b>${esc(item.title)}</b></div>
            <button type="button" class="text-btn" data-del-exp="${esc(item.id)}">移除</button>
          </div>
          <p class="muted" style="margin:0 0 4px;font-size:12px;">触发片段：<code>${esc(item.pattern_text)}</code></p>
          <p style="margin:0;font-size:13px;">${esc(item.guidance)}</p>
        </article>`).join('')
        : '<p class="muted" style="margin:4px 0;">尚无已沉淀经验。可在任意工单卡点击「沉淀经验」，或在此手动录入（例如 CASIMIR large/small 子集限定词）。</p>';
      expRoot.querySelectorAll('[data-del-exp]').forEach(btn => {
        btn.onclick = async () => {
          if (!window.confirm('移除这条本机审稿经验？')) return;
          const ticket = ++operation;
          btn.disabled = true;
          try {
            const resp = await fetch('/api/experience/' + encodeURIComponent(btn.dataset.delExp), {method: 'DELETE'});
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || '删除失败');
            if (ticket !== operation) return;
            render(data);
            toast('已移除经验条目');
          } catch (err) {
            $('exp-status').textContent = '移除失败：' + err.message;
          } finally { btn.disabled = false; }
        };
      });
    }

    const evoRoot = $('evo-list');
    if (evoRoot) {
      const props = snapshot.proposals || [];
      evoRoot.innerHTML = props.length ? props.map(prop => `
        <article class="evo-card">
          <div class="evo-card-head">
            <div><b>${esc(prop.title)}</b> <span class="pill ${prop.status === 'approved' ? 'resolved' : (prop.status === 'pending' ? 'unverified' : 'neutral')}">${esc(STATUS_LABELS[prop.status] || prop.status)}</span></div>
            <small class="muted">${esc(prop.operator_id || 'react_llm')}</small>
          </div>
          <p class="muted" style="margin:0 0 6px;font-size:12.5px;">${esc(prop.rationale)}</p>
          <div class="evo-diff">
            <pre class="evo-before">【变更前】\n${esc(prop.before_snippet)}</pre>
            <pre class="evo-after">【变更后（需人工批准）】\n${esc(prop.after_snippet)}</pre>
          </div>
          <div class="button-row">
            ${prop.status === 'pending' ? `<button type="button" class="btn primary small" data-evo-decide="${esc(prop.id)}" data-decision="approve">批准并通过 LLMCallOperator 生效</button><button type="button" class="btn small" data-evo-decide="${esc(prop.id)}" data-decision="reject">拒绝</button>` : ''}
            ${prop.status === 'approved' ? `<button type="button" class="btn small" data-evo-decide="${esc(prop.id)}" data-decision="rollback">一键回滚此演进</button>` : ''}
          </div>
        </article>`).join('') : '';
      evoRoot.querySelectorAll('[data-evo-decide]').forEach(btn => {
        btn.onclick = async () => {
          const ticket = ++operation;
          btn.disabled = true;
          try {
            const data = await api('/api/experience/decision', {
              proposal_id: btn.dataset.evoDecide,
              decision: btn.dataset.decision,
            });
            if (ticket !== operation) return;
            render(data);
            toast(btn.dataset.decision === 'approve' ? '演进提案已人工批准并激活' : '演进提案状态已更新');
          } catch (err) {
            $('exp-status').textContent = '审签操作失败：' + err.message;
          } finally { btn.disabled = false; }
        };
      });
    }
  }

  async function refresh() {
    const ticket = ++operation;
    try {
      const resp = await fetch('/api/experience', {cache: 'no-store'});
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const data = await resp.json();
      if (ticket === operation) render(data);
    } catch (error) { if (ticket === operation) $('exp-status').textContent = '经验库读取失败：' + error.message; }
  }

  async function addExperience() {
    const status = $('exp-status');
    const ticket = ++operation;
    $('exp-add').disabled = true;
    try {
      const data = await api('/api/experience', {
        category: $('exp-category')?.value || 'false_positive_pattern',
        title: ($('exp-title')?.value || '').trim(),
        pattern_text: ($('exp-pattern')?.value || '').trim(),
        guidance: ($('exp-guidance')?.value || '').trim(),
        source_finding_id: source?.review === state.review && !state.dirty ? source.id : undefined,
      });
      if (ticket !== operation) return;
      source = null;
      if ($('exp-title')) $('exp-title').value = '';
      if ($('exp-pattern')) $('exp-pattern').value = '';
      if ($('exp-guidance')) $('exp-guidance').value = '';
      render(data);
      status.textContent = '已保存至本机 SQLite 经验记忆库；可点击「生成 openJiuwen 演进提案」预览注入 Diff。';
      toast('审稿经验已沉淀');
    } catch (err) {
      status.textContent = '保存失败：' + err.message;
    } finally { $('exp-add').disabled = false; }
  }

  async function evolve() {
    const status = $('exp-status');
    const ticket = ++operation;
    $('exp-evolve').disabled = true;
    status.textContent = '正在基于本机经验与护栏统计生成待人工审签的 openJiuwen 演进提案…';
    try {
      const receipt = window.lunhengInvestigator?.lastInvestigationId?.() || null;
      const data = await api('/api/experience/evolve', {investigation_id: receipt});
      if (ticket !== operation) return;
      render(data);
      status.textContent = '已生成演进提案（pending 状态，尚未自动生效），请查看前后 Diff 后决定是否批准。';
    } catch (err) {
      status.textContent = '生成提案失败：' + err.message;
    } finally { $('exp-evolve').disabled = false; }
  }

  function prefillFromFinding(finding) {
    if (!finding) return;
    source = {id: finding.id, review: state.review};
    showTab('settings');
    if ($('exp-category')) $('exp-category').value = 'false_positive_pattern';
    if ($('exp-title')) $('exp-title').value = `${finding.title || finding.id}（语境核查经验）`.slice(0, 110);
    const quote = (finding.anchors && finding.anchors[0] && (finding.anchors[0].quote || finding.anchors[0].label)) || finding.detail || '';
    if ($('exp-pattern')) $('exp-pattern').value = String(quote).slice(0, 400);
    if ($('exp-guidance')) $('exp-guidance').value = `复查 ${finding.id} 时须结合上下文限定词核验，避免把不同子集或实验条件误判为冲突。`;
    $('experience-studio-panel')?.scrollIntoView({behavior: 'smooth', block: 'start'});
    $('exp-title')?.focus();
    toast('已将工单信息填入经验沉淀表单，可修改后保存');
  }

  if ($('exp-add')) $('exp-add').onclick = addExperience;
  if ($('exp-evolve')) $('exp-evolve').onclick = evolve;

  window.lunhengExperience = {refresh, prefillFromFinding};
  refresh();
})();
