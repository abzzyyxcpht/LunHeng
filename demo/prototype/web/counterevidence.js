'use strict';
function assessmentHTML(d){
  if(!d.assessment)return '<p class="muted">历史直接裁定记录，未使用本版四项补足条件。</p>';
  const labels={answer_status:['回答完整性',{complete:'完整回答',partial:'部分回答',absent:'未回答'}],study_match:['研究对象',{same:'同一研究',different:'不同研究',uncertain:'不确定'}],consistency:['证据一致性',{consistent:'一致',conflicting:'存在冲突',uncertain:'不确定'}],source_kind:['来源性质',{study_report:'研究陈述',citation_only:'仅参考文献',instruction:'指令文本',uncertain:'不确定'}]};
  return '<div class="counter-assessment">'+Object.entries(labels).map(([k,[title,values]])=>`<div><span>${title}</span><b>${esc(values[d.assessment[k]]||'不确定')}</b></div>`).join('')+'</div><p class="muted">四项条件由模型判断；全部满足才显示可能补足，仍需人工核对。</p>';
}
function fullSource(){const source=state.counterSource||state.counterEvidence?.full_source||state.fullImport;return source?{document:source.document,provenance:source.provenance}:null;}
function invalidateCounter(){
  state.counterEvidence=null;state.counterPack=null;state.counterSource=null;
  clearTimeout(state.counterPollTimer);state.counterJob=null;
  if($('counter-consent'))$('counter-consent').checked=false;
  renderCounter();
}
function restoreCounter(value){state.counterEvidence=value?lunhengJSON.clone(value):null;state.counterPack=value?.result?.pack||null;state.counterSource=value?.full_source||null;renderCounter();}
function counterControls(){
  if(!$('prepare-counter'))return;
  const unavailable=state.locked||state.semanticBusy||state.referenceBusy||state.modelStatusBusy;
  $('counter-full-file').disabled=Boolean(unavailable);
  $('prepare-counter').disabled=Boolean(unavailable||!state.review||state.dirty||!state.semantic||!fullSource());
  $('run-counter').disabled=Boolean(unavailable||!state.counterPack?.candidates?.length||state.model?.configured!==true);
  $('counter-consent').disabled=Boolean(unavailable);
}
function renderCounter(){
  if(!$('counter-candidates'))return;
  const pack=state.counterPack,result=state.counterEvidence?.result;
  $('counter-model-target').textContent='核验服务：'+(state.model?.model||'请先在本机完成模型配置');
  const source=fullSource();
  $('counter-source-status').textContent=source?`已载入完整原稿：${source.provenance?.filename||source.document?.manuscript?.title||'PDF'} · ${source.provenance?.page_count||'?'} 页。将先验证它与当前审查范围来自同一文件。`:'需要当前审查范围对应的完整原始 PDF。可重新补充原文件，不会替换当前工作区。';
  $('counter-coverage').hidden=!pack;
  const coverage=pack?.coverage||{};
  $('counter-indexed').textContent=pack?pageRanges(coverage.indexed_pages||[]):'—';
  $('counter-searched').textContent=pack?pageRanges(coverage.search_pages||[]):'—';
  $('counter-selected').textContent=pack?pageRanges(coverage.selected_pages||[]):'—';
  $('counter-unselected').textContent=pack?pageRanges(coverage.unselected_pages||[]):'—';
  $('counter-count').textContent=pack?`${pack.candidates.length} 条意见有检索片段`:'等待本机检索';
  $('counter-candidates').innerHTML=pack?(pack.candidates.map(c=>`<article class="panel counter-candidate" data-counter-candidate="${esc(c.candidate_id)}"><div class="panel-heading"><div><span class="eyebrow">OUTSIDE THE REVIEWED PAGES</span><h2>${esc(c.title)}</h2></div><span class="pill neutral">${c.snippets.length} 个候选片段</span></div><div class="counter-body">${c.snippets.map(s=>`<details class="counter-snippet" id="counter-${esc(s.snippet_id)}"><summary>第 ${esc(s.page)} 页 · ${esc(s.paragraph_id)} · 查看完整入选片段</summary><blockquote>${esc(s.text)}</blockquote><span class="hash">原段落字符 ${s.start}–${s.end} · ${esc(s.snippet_id)}</span></details>`).join('')}</div></article>`).join('')||'<div class="empty"><h3>当前没有可提交的范围外片段</h3><p>只追查保留的“材料缺口”意见；没有命中也不证明缺失成立。</p></div>'):'<div class="empty"><h3>先检查遗漏页，再判断材料缺口</h3><p>完成范围内模型审查后，点“本机检索遗漏页”。你可以先看入选片段，再决定是否请求模型核验。</p></div>';
  $('counter-skipped').textContent=pack?.skipped_candidates?.length?`另有 ${pack.skipped_candidates.length} 条不适用或无有效命中的候选，未送模型。原意见保持原样。`:'';
  $('counter-results').innerHTML=result?(result.decisions.map(d=>`<article class="panel counter-decision" data-counter-decision="${esc(d.candidate_id)}"><div class="panel-heading"><h2>${d.verdict==='counterevidence_found'?'找到可能补足缺口的原文':d.verdict==='conflicting_evidence'?'检索到相互冲突的陈述':'入选片段仍不足以判断'}</h2><span class="pill ${d.verdict==='counterevidence_found'?'neutral':'unverified'}">模型核验 · 待人工确认</span></div><div class="counter-body">${assessmentHTML(d)}<p>${esc(d.reason)}</p>${d.evidence.map(e=>`<div class="counter-evidence"><a href="#counter-${esc(e.snippet_id)}" data-counter-anchor="${esc(e.snippet_id)}">原稿第 ${esc(e.page)} 页 · ${esc(e.paragraph_id)} ↗</a><blockquote>${esc(e.quote)}</blockquote></div>`).join('')}<p class="muted">补足缺口的判断仍可能出错；原候选与规则工单没有被自动关闭。</p></div></article>`).join('')+`<p class="muted">状态：${esc(result.status)}${result.error?' · '+esc(result.error.message||result.error.code):''} · 本次模型请求 ${esc(result.model_calls)} 次 · 未通过输出校验 ${result.rejected_decisions?.length||0} 条。原始记录随审计包保留。</p>`):'';
  document.querySelectorAll('[data-counter-anchor]').forEach(a=>a.onclick=()=>{const e=document.getElementById('counter-'+a.dataset.counterAnchor);if(e){e.open=true;e.scrollIntoView({behavior:'smooth',block:'center'});}});
  counterControls();
}
$('counter-full-file').onchange=async event=>{
  const file=event.target.files[0];if(!file)return;busy(true);
  try{
    if(!/\.pdf$/i.test(file.name)||file.size>10*1024*1024)throw new Error('请选择不超过 10 MiB 的原始 PDF。');
    const reviewed=state.review?.input_snapshot;
    if(reviewed?.review_scope?.kind!=='pdf-page-range')throw new Error('请先打开这份 PDF 的选页审计。');
    const source=await api('/api/import',{filename:file.name,content_base64:await fileBase64(file),
      reviewed_pdf:{sha256:reviewed.review_scope.source_document_hash,title:reviewed.manuscript.title}});
    const full={document:source.document,provenance:source.provenance};
    const pack=await api('/api/counterevidence-preview',{session:currentPayload(),full_source:full});
    rememberOriginalPdf(file, source.provenance.sha256);
    pdfPageControls(state.provenance);
    state.counterSource=full;state.counterPack=pack;state.counterEvidence=null;
    $('counter-consent').checked=false;renderCounter();
    status('counter-status','原稿与审查范围已匹配，已在本机完成检索。尚未发送片段到模型。');
  }catch(e){status('counter-status',e.message,true);}finally{busy(false);event.target.value='';}
};
$('prepare-counter').onclick=async()=>{
  if(!state.review||state.dirty||!fullSource())return;busy(true);
  try{
    const source=lunhengJSON.clone(fullSource());
    const pack=await api('/api/counterevidence-preview',{session:currentPayload(),full_source:source});
    state.counterSource=source;state.counterPack=pack;state.counterEvidence=null;$('counter-consent').checked=false;
    renderCounter();status('counter-status','本机检索完成。下面显示实际入选片段；尚未请求模型。');
  }catch(e){status('counter-status',e.message,true);}finally{busy(false);}
};
async function pollCounter(generation,jobId,source){
  try{
    const job=await api('/api/jobs/'+encodeURIComponent(jobId));
    if(generation!==state.generation||jobId!==state.counterJob)return;
    if(job.state==='completed'){
      state.counterEvidence={full_source:source,result:job.result};state.counterPack=job.result.pack;
      state.counterJob=null;busy(false);renderCounter();
      status('counter-status',job.result.status==='completed'?'核验完成。请核对原文；当前意见未自动关闭。':'本次核验未形成完整判断，详情见下方记录。',job.result.status==='failed');
      $('counter-resume').hidden=true;
    }else if(['failed','interrupted'].includes(job.state)){
      state.counterJob=null;busy(false);status('counter-status',job.error||'任务失败，未返回核验结果。',true);$('counter-resume').hidden=true;
    }else if(['running','queued'].includes(job.state)){
      status('counter-status','正在核验入选反证片段；最多一次模型请求，失败不会自动重试。');
      state.counterPollTimer=setTimeout(()=>pollCounter(generation,jobId,source),1200);
    }else throw new Error('任务返回未知状态。');
  }catch(e){
    if(generation!==state.generation)return;
    if ([404, 410].includes(e.status)) {
      state.counterJob=null;busy(false);
      status('counter-status','任务不存在或本地服务已重启，本次任务已中断，请重新发起。',true);
      $('counter-resume').hidden=true;
    } else {
      status('counter-status',`状态查询中断：${e.message} 原任务可能仍在执行，请继续查询，避免重复提交。`,true);
      $('counter-resume').hidden=false;
    }
  }
}
$('run-counter').onclick=async()=>{
  if(state.modelStatusBusy||state.locked)return;
  if(!$('counter-consent').checked){status('counter-status','请先单独同意发送当前候选与入选全文片段。',true);return;}
  if(!state.counterPack?.candidates?.length||!fullSource())return;
  const source=lunhengJSON.clone(fullSource()),generation=state.generation;busy(true);$('counter-consent').checked=false;
  state.counterEvidence=null;renderCounter();status('counter-status','正在提交反证核验任务…');
  try{
    const job=await api('/api/counterevidence',{session:currentPayload(),full_source:source,consent:true});
    if(typeof job.job_id!=='string')throw new Error('服务未返回任务编号。');
    state.counterJob=job.job_id;state.counterSource=source;await pollCounter(generation,job.job_id,source);
  }catch(e){busy(false);status('counter-status',e.message,true);}
};
$('counter-resume').onclick=()=>{if(state.counterJob){$('counter-resume').hidden=true;pollCounter(state.generation,state.counterJob,fullSource());}};
renderCounter();
