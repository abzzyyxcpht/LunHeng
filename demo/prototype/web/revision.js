'use strict';
// One immutable baseline survives edits; current model conclusions never inherit it.
const REVISION_LABELS={unchanged:'原文未变',relocated:'位置迁移',context_changed:'上下文已变',missing:'当前材料未找到',ambiguous:'存在多处匹配'};
const DEPENDENCY_LABELS={input:'材料版本',manuscript:'稿件',experiment:'实验记录',references:'参考文献',reference_checks:'引文核验',provenance:'文件来源',review_scope:'审查范围',fact_values:'计算数值',fact_sources:'计算来源'};
function currentPayload(){return {review:state.review,history:state.history,semantic:state.semantic,reference_checks:state.referenceChecks,triage:state.triage,provenance:state.provenance};}
function revisionControls(){
  const blocked=state.locked||Boolean(state.semanticBusy)||Boolean(state.referenceBusy);
  $('pin-baseline').disabled=blocked||state.dirty||!state.review||Boolean(state.revisionTrack);
  $('compare-revision').disabled=blocked||state.dirty||!state.review||!state.revisionTrack;
  $('clear-baseline').disabled=blocked||!state.revisionTrack;
}
function invalidateRevision(){if(state.revisionTrack)state.revisionTrack.report=null;renderRevision();}
function restoreRevision(value){state.revisionTrack=value?lunhengJSON.clone(value):null;renderRevision();}
function ruleSnapshotSide(review, finding, label) {
  const heading = `<b>${label} · v${esc(review.version)}</b>`;
  if (!finding) return `<section>${heading}<p>这版结果未列出该编号。</p></section>`;
  const source = new Map((review.input_snapshot?.manuscript?.paragraphs || []).map(p => [p.id, p]));
  const excerpts = (finding.anchors || []).flatMap(anchor => {
    const paragraph = source.get(paragraphAnchorRef(anchor));
    if (!paragraph || !anchor.quote || !Number.isInteger(anchor.start) || !Number.isInteger(anchor.end)) return [];
    const text = Array.from(paragraph.text || '');
    if (anchor.start < 0 || anchor.end > text.length || anchor.end <= anchor.start ||
        text.slice(anchor.start, anchor.end).join('') !== anchor.quote) return [];
    const locator = anchor.source_path ? `${anchor.source_path} · ${anchor.source_line_start ?? '行号未记录'}` : paragraph.id;
    return [`<blockquote>${esc(anchor.quote)} <small>· ${esc(locator)}</small></blockquote>`];
  });
  return `<section>${heading}<p>${esc(FINDING_LABELS[finding.status] || finding.status)}</p>
    <p>${esc(finding.status === 'resolved' ? finding.resolution || '此版记录为已解决。' : finding.detail)}</p>
    ${excerpts.join('') || '<small>此版未记录能按字符位置核对的文本摘录。</small>'}</section>`;
}

function renderRuleComparison(baseline, report) {
  let panel = $('rule-comparison');
  if (!panel) {
    panel = document.createElement('section');
    panel.id = 'rule-comparison';
    panel.className = 'rule-comparison';
    $('revision-items').before(panel);
  }
  const before = baseline?.review, after = state.review;
  panel.hidden = !report || state.dirty || !after || !before ||
    report.baseline_input_hash !== before.input_hash || report.target_input_hash !== after.input_hash;
  if (panel.hidden) { panel.replaceChildren(); return; }
  const left = new Map(before.findings.map(f => [f.id, f]));
  const right = new Map(after.findings.map(f => [f.id, f]));
  const ids = [...new Set([...left.keys(), ...right.keys()])];
  const rows = ids.map(id => {
    const old = left.get(id), current = right.get(id);
    const status = f => FINDING_LABELS[f?.status] || f?.status || '未列出';
    return `<details data-rule-delta="${esc(id)}"><summary>${esc((current || old).title)} · ${esc(status(old))} → ${esc(status(current))}</summary>
      <small>${esc(id)}</small><div class="rule-versions">${ruleSnapshotSide(before, old, '基线')}${ruleSnapshotSide(after, current, '当前')}</div>
      ${current ? `<button class="text-btn" data-current-rule="${esc(id)}">查看当前工单 ↗</button>` : ''}
      ${after.rebuttal?.closed_ids?.includes(id) && after.events?.at(-1)?.previous_hash === before.integrity?.chain_head
        ? `<button class="text-btn" data-rule-proof="${esc(id)}">查看本次关闭的前后依据 ↗</button>` : ''}</details>`;
  });
  panel.innerHTML = `<h3>两版规则工单 · ${ids.length}</h3><p>按工单编号对照两次规则记录。某版未列出该编号时，关闭状态仍以复核记录为准。</p>${rows.join('')}`;
  panel.querySelectorAll('[data-current-rule]').forEach(button => {
    button.onclick = () => window.lunhengRevealFinding?.(button.dataset.currentRule);
  });
  panel.querySelectorAll('[data-rule-proof]').forEach(button => {
    button.onclick = () => window.lunhengRevealClosure(button.dataset.ruleProof);
  });
}
function renderRevision(){
  if(!$('revision-items'))return;
  const track=state.revisionTrack,base=track?.baseline,report=track?.report;
  renderRuleComparison(base,report);
  $('revision-baseline-title').textContent=base?.review?.input_snapshot?.manuscript?.title||'尚未固定审查基线';
  $('revision-baseline-meta').textContent=base?`已保留 ${(base.semantic?.findings||[]).length} 条候选、${(base.semantic?.withheld_findings||[]).length} 条弃权意见和 ${(base.triage||[]).length} 条作者处置。${base.counterevidence?'范围外反证核验也已保留。':''}改稿后仍可回看。`:'完成一次预审后固定当前版，再导入修订稿。固定基线只在本机处理。';
  $('revision-state').textContent=report?'已生成修订影响报告':base?'基线已保留 · 等待对照':'等待基线';
  $('revision-summary').hidden=!report;
  $('revision-changed').textContent=report?Object.entries(report.dependencies_changed).filter(([,v])=>v===true).map(([k])=>DEPENDENCY_LABELS[k]||k).join('、')||'没有变化':'';
  $('revision-item-count').textContent=report?String(report.items.length):'—';
  $('revision-recheck-count').textContent=report?String(report.items.filter(x=>x.requires_recheck).length):'—';
  $('revision-hash').textContent=report?`基线 ${report.baseline_hash}\n当前材料 ${report.target_input_hash}\n报告 ${report.report_hash}`:'';
  const targets = [];
  const paragraphs = new Map((state.input?.manuscript?.paragraphs || []).map(p => [p.id, p]));
  $('revision-items').innerHTML=report?report.items.map(item=>{
    const oldCounter=base.counterevidence?.result?.decisions?.find(d=>d.candidate_id===item.candidate_id);
    const decisions=((item.prior_decisions||[]).map(d=>`<p><b>${esc(TRIAGE_LABELS[d.action]||d.action)}</b> · ${esc(d.note)}</p>`).join('')||'<p>旧版尚未记录处置。</p>')+(oldCounter?`<p><b>旧版反证核验：</b>${oldCounter.verdict==='counterevidence_found'?'找到可能补足缺口的原文':oldCounter.verdict==='conflicting_evidence'?'存在相互冲突的陈述':'入选片段仍不足以判断'}。${esc(oldCounter.reason)}</p>`:'');
    const evidence = item.evidence.map(e => {
      const links = e.matches.map((m, i) => {
        const hasRange = e.position_unit === 'unicode-code-points' && e.index_base === 0 && e.end_exclusive === true
          && Number.isInteger(m.start) && Number.isInteger(m.end);
        const position = e.match_count > 1 ? (hasRange ? ' · 匹配 ' + (i + 1) + '/' + e.match_count : ' · 仅定位到段落') : '';
        targets.push({
          paragraphId:m.paragraph_id, quote:hasRange || e.match_count === 1 ? e.original.quote : undefined,
          start:hasRange ? m.start : undefined, end:hasRange ? m.end : undefined,
          title:item.title, location:'修订对照 · 新稿' + position,
          originTab:'changes', returnLabel:'返回这条修订对照 →',
        });
        const location = wordSourceLocation(paragraphs.get(m.paragraph_id), m.start, m.end) || (m.page ? '第 ' + m.page + ' 页' : '');
        return `<button class="anchor" data-revision-anchor="${esc(m.paragraph_id)}">新稿 §${esc(m.paragraph_id)}${location?' · '+esc(location):''}${esc(position)} ↗</button>`;
      }).join('');
      return `<section class="revision-evidence"><div class="revision-evidence-heading"><b>${esc(REVISION_LABELS[e.status]||e.status)}</b><span>旧 §${esc(e.original.paragraph_id)} → ${e.match_count} 处匹配</span></div><blockquote>${esc(e.original.quote)}</blockquote><div class="revision-matches">${links||'<p>可能已改写、删除或不在当前范围内。需要重新核对，不能据此关闭意见。</p>'}${e.matches_truncated?'<p>仅展示前 8 处匹配；存在定位歧义。</p>':''}</div></section>`;
    }).join('');
    return `<article class="panel revision-item" data-revision-item="${esc(item.candidate_id)}"><div class="panel-heading"><div><span class="eyebrow">${esc(item.candidate_id)} · ${item.source_group==='withheld'?'历史弃权意见':'历史候选'}</span><h2>${esc(item.title)}</h2></div><span class="pill ${item.requires_recheck?'unverified':'neutral'}">${item.requires_recheck?'需要重新判断':'材料绑定未变'}</span></div><div class="revision-item-body">${evidence}<details class="revision-decisions"><summary>查看旧版作者处置 · 不代表新稿结论</summary>${decisions}</details></div></article>`;
  }).join('')||'<div class="empty"><h3>基线中没有模型候选</h3><p>上方仍显示材料与计算依赖的变化；规则结果请在证据预审中查看。</p></div>':'<div class="empty"><h3>把旧意见与新证据接起来</h3><p>固定基线 → 导入修订稿 → 完成规则预审 → 对照修订影响。</p><p>所有匹配都可以回到原文；旧引文消失不会自动变成“已解决”。</p></div>';
  $('revision-items').querySelectorAll('[data-revision-anchor]').forEach((button, i) => {
    bindEvidenceLink(button, 'revision-evidence-' + i, targets[i], () =>
      !state.dirty && state.revisionTrack?.report === report && state.review?.input_hash === report.target_input_hash);
  });
  revisionControls();
}
$('pin-baseline').onclick=async()=>{
  if(!state.review||state.dirty||state.revisionTrack)return;
  const epoch=workspaceEpoch, review=state.review;
  busy(true);
  try{
    const payload=currentPayload();
    const audit={format:'lunheng.audit.v5',reviews:payload.history,semantic:payload.semantic,reference_checks:payload.reference_checks,triage:payload.triage,provenance:payload.provenance,counterevidence:state.counterEvidence};
    const baseline=await api('/api/import-audit',{audit});
    if(epoch!==workspaceEpoch || review!==state.review || state.dirty) return;
    state.revisionTrack={baseline,report:null};renderRevision();
    status('revision-track-status','当前审查已固定为基线。现在可导入修订稿；请导出或保存会话，以便关闭页面后恢复。');
  }catch(e){if(epoch===workspaceEpoch)status('revision-track-status',e.message,true);}finally{if(epoch===workspaceEpoch)busy(false);}
};
$('compare-revision').onclick=async()=>{
  if(!state.revisionTrack||!state.review||state.dirty)return;
  const epoch=workspaceEpoch, track=state.revisionTrack, review=state.review;
  busy(true);status('revision-track-status','正在本机逐条对照原文与依赖…');
  try{
    const report=await api('/api/revision',{baseline:state.revisionTrack.baseline,current:currentPayload()});
    if(epoch!==workspaceEpoch || track!==state.revisionTrack || review!==state.review || state.dirty) return;
    state.revisionTrack.report=report;renderRevision();
    status('revision-track-status','修订影响已更新。本步骤没有模型请求；需要判断意见是否解决时，请对当前稿件单独发起审查。');
  }catch(e){if(epoch===workspaceEpoch)status('revision-track-status',e.message,true);}finally{if(epoch===workspaceEpoch)busy(false);}
};
$('clear-baseline').onclick=()=>{state.revisionTrack=null;renderRevision();status('revision-track-status','已从当前工作区移除基线；已经导出或保存的记录不受影响。');};
renderRevision();
