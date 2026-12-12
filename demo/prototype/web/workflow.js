'use strict';
const authorFlow={run:null,busy:false,job:null,runtime:null,runtimeLoading:false,requestSerial:0,undo:null};
const FLOW_STATES={awaiting_author:'等待作者回应',completed:'复核完成',running:'任务运行中',failed:'任务未完成'};
const FLOW_EVENT_NAMES = {
  workflow_started: '任务启动', workflow_completed: '任务结束', workflow_paused: '已暂停，等待作者',
  human_prompt: '已向作者发出补证请求', human_replied: '已收到作者回应', log: '运行日志',
};

function workflowSourceRecord(anchor, snapshot) {
  const ref = anchor.ref;
  if (anchor.kind === 'reference') {
    const cited = (snapshot.references || []).find(item => item.id === ref);
    if (!cited) return '';
    return `<div><dt>引文 ${esc(ref)}</dt><dd>${esc([cited.title, cited.doi, cited.excerpt].filter(Boolean).join('\n') || '仅有编号')}</dd></div>`;
  }
  if (anchor.kind === 'manuscript' && ref === 'manuscript') {
    return `<div><dt>稿件标题</dt><dd>${esc(snapshot.manuscript.title || '未提供')}</dd></div>`;
  }
  const exp = snapshot.experiment;
  let value;
  if (anchor.kind === 'table' && ref === 'experiment.test_rows') {
    const rows = exp.test_rows || [];
    value = rows.slice(0, 5).map(row => `${row.id}　真实 ${row.y_true}　预测 ${row.y_pred}`);
    value.unshift(`${rows.length} 条${rows.length > 5 ? '，列出前 5 条' : ''}`);
  } else if ((['data', 'table'].includes(anchor.kind) && ref === 'experiment.train_ids') ||
             (anchor.kind === 'data' && ref === 'experiment.sites')) {
    const items = (ref === 'experiment.train_ids' ? exp.train_ids : exp.sites) || [];
    value = [`${items.length} 条${items.length > 5 ? '，列出前 5 条' : ''}`, items.slice(0, 5).join('、')];
  } else if (anchor.kind === 'table' && ref === 'experiment.reported_accuracy') {
    value = [Number.isFinite(exp.reported_accuracy) ? `${exp.reported_accuracy}（比例）` : '未提供'];
  } else if (anchor.kind === 'manuscript' && ref === 'manuscript.claim_scope') {
    value = [snapshot.manuscript.claim_scope || '未提供'];
  } else return '';
  return `<div><dt>${esc(anchor.label || ref)}</dt><dd>${esc(value.join('\n').trim())}</dd></div>`;
}

function workflowTicket(finding, review) {
  const resolved = finding.status === 'resolved';
  const snapshot = review.input_snapshot;
  const anchors = finding.anchors || [];
  const refs = new Set(anchors.map(paragraphAnchorRef));
  const paragraphs = (snapshot.manuscript.paragraphs || []).filter(p => refs.has(p.id));
  const sources = anchors.map(anchor => workflowSourceRecord(anchor, snapshot)).join('');
  const values = (finding.evidence || []).map(item =>
    `<div><dt>${esc(item.label)}</dt><dd>${esc(display(item.value))}</dd></div>`
  ).join('');
  return `<article class="flow-ticket"><div class="flow-ticket-heading">
    <span class="pill ${esc(finding.status)}">${esc(FINDING_LABELS[finding.status] || finding.status)}</span>
    <strong>${esc(finding.title)}</strong></div>
    <p>${esc((resolved && finding.resolution) || finding.detail)}</p>
    ${values ? `<div class="flow-evidence-label">${resolved ? '原工单记录' : '工单记录'}</div><dl>${values}</dl>` : ''}
    ${paragraphs.map(p => `<blockquote><span>${resolved ? '修订稿' : '原稿'} §${esc(p.id)} · v${esc(review.version)}</span>${esc(p.text)}</blockquote>`).join('')}
    ${sources ? `<details class="flow-source-records"><summary>查看 v${esc(review.version)} 材料记录</summary><dl>${sources}</dl></details>` : ''}
  </article>`;
}

function workflowEventView(event, run, hashes) {
  let log;
  if (event.kind === 'log' && typeof event.message === 'string') {
    try { log = JSON.parse(event.message); } catch { /* An SDK log can also be plain text. */ }
  }
  const history = run.history?.length ? run.history : [run.review];
  if (log?.operation === 'tool_completed') {
    const initial = history.find(review => review?.version === 1);
    const role = initial?.roles?.find(item => item.id === log.role);
    const title = (role?.name || log.role || '工具') + '完成核查';
    if (!role || window.lunhengIntegrity?.status(initial) !== 'verified' ||
        !hashes?.has(role.id) || hashes.get(role.id) !== log.result_hash) {
      return {title, note: '该事件尚未匹配到已保存的工具输出。'};
    }
    const count = role.findings.length;
    return {title, note: `初核 v${initial.version} · ${Object.keys(role.checks).length} 项规则记录`,
      summary: count ? `查看 ${count} 张工单及依据` : '', review: initial, findings: role.findings,
      outcome: count ? '' : '本次未开工单'};
  }
  if (log?.operation === 'targeted_recheck') {
    const review = history.find(item => item?.rebuttal && item.integrity?.result_hash === log.result_hash);
    const title = '修订稿复核完成';
    if (!review || window.lunhengIntegrity?.status(review) !== 'verified') {
      return {title, note: '该事件尚未匹配到已保存的复核结果。'};
    }
    const changed = new Set(review.rebuttal.changed_roles || []);
    const closed = new Set(review.rebuttal.closed_ids || []);
    const names = review.roles.filter(item => changed.has(item.id)).map(item => item.name || item.id);
    return {title, note: `复核 v${review.version} · ${names.length ? names.join('、') : '沿用初核结果'}`,
      outcome: `本轮关闭 ${closed.size} 张工单`, summary: closed.size ? '查看本轮关闭依据' : '',
      review, findings: review.findings.filter(item => closed.has(item.id))};
  }
  const kind = event.kind || event.event || event.type;
  let title = FLOW_EVENT_NAMES[kind] || event.label || kind || '运行事件';
  let note = '';
  if (kind === 'phase') title = event.phase || '切换阶段';
  if (event.node_type === 'human' && kind === 'agent_started') title = '打开作者回应轮次';
  if (event.node_type === 'human' && kind === 'agent_completed') title = '作者回应轮次结束';
  if (kind === 'human_replied') note = event.answer || '';
  if (kind === 'human_prompt') note = event.prompt || '';
  if (kind === 'log') note = event.message || '';
  return {title, note};
}

async function renderWorkflowEvents(run) {
  const list = $('workflow-events');
  const events = run?.events || [];
  list.replaceChildren();
  if (!events.length) {
    list.innerHTML = '<li class="muted">开始任务后显示实际框架事件。</li>';
    return;
  }
  const [hashes] = await Promise.all([window.lunhengIntegrity?.workflowRoleHashes(run), window.lunhengIntegrity?.settle()]);
  if (authorFlow.run !== run) return;
  const rows = events.map((event, index) => {
    const view = workflowEventView(event, run, hashes);
    const row = document.createElement('li');
    row.innerHTML = `<span aria-hidden="true">${index + 1}</span><div class="flow-event">
      <strong>${esc(view.title)}</strong>${view.note ? `<p>${esc(view.note)}</p>` : ''}
      ${view.outcome ? `<p>${esc(view.outcome)}</p>` : ''}
      ${view.summary ? `<details class="flow-event-tickets"><summary>${esc(view.summary)}</summary><div></div></details>` : ''}
      <details class="flow-event-raw"><summary>查看框架事件</summary><pre></pre></details></div>`;
    const tickets = row.querySelector('.flow-event-tickets');
    if (tickets) tickets.addEventListener('toggle', () => {
      if (tickets.open && !tickets.lastElementChild.childElementCount) {
        tickets.lastElementChild.innerHTML = view.findings.map(finding => workflowTicket(finding, view.review)).join('');
      }
    });
    const raw = row.querySelector('.flow-event-raw');
    raw.addEventListener('toggle', () => {
      if (raw.open && !raw.lastElementChild.textContent) {
        raw.lastElementChild.textContent = window.lunhengJSON.stringify(event, null, 2);
      }
    });
    return row;
  });
  list.replaceChildren(...rows);
}
function workflowControls(){
  if(!$('workflow-start'))return;
  const blocked=state.locked||state.semanticBusy||state.referenceBusy||state.panelBusy||authorFlow.busy;
  $('workflow-start').disabled=Boolean(blocked||!state.input||!authorFlow.runtime?.available);
  $('workflow-respond').disabled=Boolean(blocked||authorFlow.run?.status!=='awaiting_author');
  $('workflow-response').disabled=Boolean(blocked);
  $('workflow-apply').disabled=Boolean(blocked||!authorFlow.run?.review);
  $('workflow-refresh').disabled=Boolean(authorFlow.busy);
  $('author-report').disabled=!canBuildAuthorReport();
  $('workflow-undo').disabled=Boolean(blocked||!authorFlow.undo);
  document.querySelectorAll('[data-workflow-id]').forEach(b=>b.disabled=Boolean(authorFlow.busy));
  window.dispatchEvent(new Event('lunheng:state'));
}
function renderWorkflow(){
  const run=authorFlow.run,review=run?.review;
  $('workflow-state').textContent=FLOW_STATES[run?.status]||'尚未开始';
  $('workflow-run-id').textContent=run?'任务 '+run.run_id:'当前材料将作为独立任务快照保存';
  $('workflow-result').hidden=!review;
  $('workflow-result-title').textContent=review?.input_snapshot?.manuscript?.title||'';
  $('workflow-result-counts').textContent=review?`已确认 ${review.summary.confirmed} · 待核实 ${review.summary.unverified} · 已解决 ${review.summary.resolved}`:'';
  $('workflow-result-findings').innerHTML=review?review.findings.map(f=>`<article class="workflow-finding"><span class="pill ${esc(f.status)}">${esc(FINDING_LABELS[f.status]||f.status)}</span><b>${esc(f.title)}</b><p>${esc(f.status==='resolved' ? f.resolution || '保留此前已解决状态。' : f.detail)}</p></article>`).join(''):'';
  $('workflow-human-panel').hidden=run?.status!=='awaiting_author';
  $('workflow-question').textContent=run?.pending?.question||'请说明修订或补证；只填写解释不会自动关闭问题。';
  $('workflow-pending-id').textContent=run?.pending?.correlation_id||'';
  $('workflow-material-choice').textContent=run?`原任务：${run.review?.input_snapshot?.manuscript?.title||'未命名'}；当前工作区：${state.input?.manuscript?.title||'未命名'}。勾选后将当前工作区作为修订材料提交；未勾选则沿用原任务材料。`:'';
  renderWorkflowEvents(run);
  $('workflow-history-note').textContent=run?.history?.length>1?`本任务保留 ${run.history.length} 版规则记录。作者回应及材料变化见复核结果和导出报告。`:'每次任务保存输入和运行状态，刷新页面后可从下方恢复。';
  workflowControls();
}
async function refreshWorkflows(){
  try{
    const value=await api('/api/workflows');
    $('workflow-list').innerHTML=(value.runs||[]).map(r=>`<div class="session-row"><div><b>${esc(r.title||r.review?.input_snapshot?.manuscript?.title||r.run_id)}</b><p>${esc(FLOW_STATES[r.status]||r.status)} · ${esc(r.run_id)}</p></div><button class="btn small" data-workflow-id="${esc(r.run_id)}">恢复任务</button></div>`).join('')||'<p class="muted">尚无本机任务。</p>';
    document.querySelectorAll('[data-workflow-id]').forEach(b=>b.onclick=async()=>{
      authorFlow.busy=true;workflowControls();
      try{const run=await api('/api/workflows/'+encodeURIComponent(b.dataset.workflowId));validateSavedReview(run.review);authorFlow.run=run;$('workflow-response').value='';$('workflow-use-current').checked=false;renderWorkflow();status('workflow-status','已恢复本机任务状态，没有重复执行检查或请求模型。若要提交当前工作区作为修订稿，请明确勾选。');}
      catch(e){status('workflow-status',e.message,true);}finally{authorFlow.busy=false;workflowControls();}
    });
  }catch(e){status('workflow-status',e.message,true);}
  workflowControls();
}
async function loadWorkflowRuntime(){
  if (authorFlow.runtimeLoading) return;
  authorFlow.runtimeLoading = true;
  $('workflow-runtime').textContent='正在检查本机WorkSwarm运行环境…';
  try{
    const value=await api('/api/workflow/status');authorFlow.runtime=value;
    $('workflow-runtime').textContent=value.available?'WorkSwarm实际引擎可用 · 五类确定性工具并行检查 · 本流程无模型费用':(value.message||value.reason||'尚未配置WorkSwarm环境，请按运行说明安装独立环境。');
  }catch(e){$('workflow-runtime').textContent=e.message;authorFlow.runtime={available:false};}
  finally { authorFlow.runtimeLoading = false; workflowControls(); }
}
async function pollWorkflow(jobId){
  if(authorFlow.job!==jobId)return;
  try{
    const job=await api('/api/jobs/'+encodeURIComponent(jobId));
    if(authorFlow.job!==jobId)return;
    if(job.state==='completed'){
      validateSavedReview(job.result.review);authorFlow.run=job.result;authorFlow.job=null;authorFlow.busy=false;renderWorkflow();
      status('workflow-status',job.result.status==='awaiting_author'?'五类检查已完成。框架已保存等待点，补充修订材料与回应后继续。':'修订复核完成。请查看结果，再选择是否载入工作区或导出报告。');
      $('workflow-resume-poll').hidden=true;await refreshWorkflows();
    }else if(job.state==='failed'){
      authorFlow.busy=false;authorFlow.job=null;workflowControls();status('workflow-status',job.error||'任务失败；请查看本机环境后重新操作。',true);
    }else{status('workflow-status','实际框架正在执行，请稍候；本流程只运行本机工具。');setTimeout(()=>pollWorkflow(jobId),1200);}
  }catch(e){status('workflow-status','任务查询中断：'+e.message+' 请继续查询或刷新任务列表，避免重复提交。',true);$('workflow-resume-poll').hidden=false;}
}
async function submitWorkflow(path,payload){
  authorFlow.busy=true;workflowControls();status('workflow-status','正在提交本机任务…');
  try{const job=await api(path,payload);if(typeof job.job_id!=='string')throw new Error('服务未返回任务编号。');authorFlow.job=job.job_id;await pollWorkflow(job.job_id);}
  catch(e){authorFlow.busy=false;workflowControls();status('workflow-status',e.message,true);}
}
$('workflow-start').onclick=()=>{if(authorFlow.busy||state.locked||!state.input||!authorFlow.runtime?.available)return;$('workflow-response').value='';$('workflow-use-current').checked=true;submitWorkflow('/api/workflow/start',{input:window.lunhengJSON.clone(state.input),provenance:window.lunhengJSON.clone(state.provenance)});};
$('workflow-respond').onclick=()=>{
  if(authorFlow.busy||state.locked||authorFlow.run?.status!=='awaiting_author')return;
  const response=$('workflow-response').value.trim();if(!response){status('workflow-status','请填写具体回应；仅有解释不会自动关闭问题。',true);return;}
  const payload={run_id:authorFlow.run.run_id,correlation_id:authorFlow.run.pending.correlation_id,response};
  if($('workflow-use-current').checked){payload.input=window.lunhengJSON.clone(state.input);payload.provenance=window.lunhengJSON.clone(state.provenance);}
  submitWorkflow('/api/workflow/respond',payload);
};
$('workflow-apply').onclick=async()=>{
  if(state.locked||state.semanticBusy||state.referenceBusy||state.panelBusy||authorFlow.busy||!authorFlow.run?.review)return;
  const r=authorFlow.run;
  const previous=window.lunhengJSON.clone({input:state.input,reviewedInput:state.reviewedInput,semantic:state.semantic,panel:state.panel,referenceChecks:state.referenceChecks,triage:state.triage,provenance:state.provenance,revisionTrack:state.revisionTrack,counterEvidence:state.counterEvidence,fullImport:state.fullImport,dirty:state.dirty,claimExtractions:state.claimExtractions || []});
  previous.review=state.review;
  previous.history=state.history.slice();
  const drafts={response:$('response').value,inputJson:$('input-json').value,editorHidden:$('input-editor').hidden};
  const same=window.lunhengJSON.stringify(state.input)===window.lunhengJSON.stringify(r.review.input_snapshot)&&window.lunhengJSON.stringify(state.provenance||null)===window.lunhengJSON.stringify(r.provenance||null);
  busy(true);
  try{
    if(state.review&&!state.dirty)await saveWorkspaceSession();
    applySavedSession({review:r.review,history:r.history||[r.review],semantic:same?previous.semantic:null,expert_panel:same?window.lunhengJSON.clone(previous.panel):null,claim_extractions:previous.claimExtractions.filter(item=>item.input_hash===r.review.input_hash),reference_checks:same?previous.referenceChecks:[],triage:same?previous.triage:[],provenance:r.provenance||null,revision:previous.revisionTrack?{baseline:previous.revisionTrack.baseline,report:null}:null,counterevidence:same?previous.counterEvidence:null});
    authorFlow.undo={...previous,drafts};
    status('workflow-status',previous.review&&!previous.dirty?'任务结果已载入；原会话已自动保存。同一材料的模型意见与作者记录保留，可从复审记录恢复旧会话。':'任务结果已载入；本页保留载入前的草稿备份，可点“撤销载入”。关闭页面前请保存或导出。');
    showTab('review');
  }catch(e){status('workflow-status','载入停止：'+e.message,true);}finally{busy(false);}
};
$('workflow-undo').onclick=()=>{
  if(state.locked||state.semanticBusy||state.referenceBusy||state.panelBusy||authorFlow.busy)return;
  if(!authorFlow.undo)return;
  const {drafts,...old}=authorFlow.undo;
  invalidateEvidence();Object.assign(state,old);authorFlow.undo=null;
  renderInput();renderMaterialIdentity();restoreRevision(old.revisionTrack);restoreCounter(old.counterEvidence);renderReferences();renderSemantic();renderPanel();renderTriageHistory();
  restoreClaimExtractions(old.claimExtractions);
  if(old.panel)status('panel-status','已恢复保存时的评审团记录；未发起新调用。');
  if(old.dirty||!old.review)renderPending();else renderReview();
  if(drafts){
    $('response').value=drafts.response;$('input-json').value=drafts.inputJson;
    $('input-editor').hidden=drafts.editorHidden;
    $('show-input').textContent=drafts.editorHidden?'查看结构化输入':'收起结构化输入';
    $('show-input').setAttribute('aria-expanded',String(!drafts.editorHidden));
  }
  updateControls();status('workflow-status','已撤销载入，恢复上一个工作区。');showTab('review');
};
$('workflow-refresh').onclick=()=>{refreshWorkflows();loadWorkflowRuntime();};
$('workflow-resume-poll').onclick=()=>{if(authorFlow.job){$('workflow-resume-poll').hidden=true;pollWorkflow(authorFlow.job);}};
function downloadFile(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function downloadText(text,type,name){ downloadFile(new Blob([text], {type}), name); }
function canBuildAuthorReport(){
  return Boolean(state.review && !state.dirty && !state.locked && !state.semanticBusy && !state.referenceBusy && !state.panelBusy);
}
(() => {
  const dialog = $('report-preview');
  const statusLine = $('report-preview-status'), retry = $('retry-report-preview');
  const html = $('report-preview-html'), markdown = $('report-preview-markdown'), print = $('report-preview-print');
  let active = null, cache = null;

  const currentBody = () => lunhengJSON.stringify({session:authorSessionPayload()});
  const currentSource = () => ({generation:state.generation, review:state.review, body:currentBody()});
  const sameReview = source => source.generation === state.generation && source.review === state.review && !state.dirty;
  const stillBound = source => source.id || (sameReview(source) && source.body === currentBody());

  function load(source) {
    const last = cache?.source;
    if (last && (source.id ? last.id === source.id :
      last.generation === source.generation && last.review === source.review && last.body === source.body)) return cache.promise;
    const slot = {source};
    cache = slot;
    slot.promise = (async () => {
      let review = source.review, body = source.body;
      if (source.id) {
        const saved = await api('/api/sessions/' + encodeURIComponent(source.id));
        validateSavedReview(saved.review);
        review = saved.review;
        body = {session:saved};
      }
      const result = await api('/api/report', body);
      if (typeof result.html !== 'string' || !result.html || typeof result.markdown !== 'string') throw new Error('本机没有返回完整报告。');
      const title = review.input_snapshot.manuscript.title;
      return {html:result.html, markdown:result.markdown,
        title:typeof title === 'string' && title.trim() ? title : '未命名稿件', version:review.version};
    })();
    slot.promise.catch(() => { if (cache === slot) cache = null; });
    return slot.promise;
  }

  function clearFrame() {
    const frame = $('report-preview-frame');
    frame.themeObserver?.disconnect();
    frame.hidden = true;
    frame.onload = null;
    frame.removeAttribute('srcdoc');
    html.disabled = markdown.disabled = print.disabled = true;
  }
  function setStatus(message) {
    statusLine.textContent = message;
    statusLine.hidden = !message;
  }
  function refresh() {
    if (cache && !cache.source.id && !sameReview(cache.source)) cache = null;
    if (!dialog.open || !active) return;
    const allowed = active.source.id || canBuildAuthorReport();
    if (!active.stale && !stillBound(active.source)) {
      active.stale = true;
      active.report = null;
      clearFrame();
      $('report-preview-meta').textContent = '';
      setStatus('材料或核查记录已更新，请重新预览本版报告。');
      retry.hidden = false;
    }
    retry.disabled = !allowed;
    html.disabled = markdown.disabled = !active.report || !allowed;
    print.disabled = html.disabled || !active.frameReady;
  }
  function showFrame(view, report) {
    const old = $('report-preview-frame');
    const frame = old.cloneNode(false);
    frame.onload = () => {
      if (active !== view || !dialog.open || frame.contentDocument?.URL !== 'about:srcdoc') return;
      // A srcdoc iframe inherits the workbench URL for relative links. Keep fragment navigation inside the report.
      const doc = frame.contentDocument;
      // The downloaded report stays standalone. Match the live preview to the author's UI preference.
      const previewStyle = doc.createElement('style');
      previewStyle.media = 'screen';
      doc.head.appendChild(previewStyle);
      const roles = {canvas:'canvas', surface:'surface', subtle:'surface-subtle', text:'text',
        muted:'text-muted', border:'border', accent:'accent', selection:'accent-soft'};
      const syncTheme = () => {
        const sheet = getComputedStyle(document.documentElement);
        const declarations = Object.entries(roles).map(([reportRole, appRole]) =>
          '--' + reportRole + ':' + sheet.getPropertyValue('--' + appRole));
        previewStyle.textContent = ':root{' + declarations.join(';') + ';color-scheme:' + sheet.colorScheme + '}';
      };
      syncTheme();
      frame.themeObserver = new MutationObserver(syncTheme);
      frame.themeObserver.observe(document.documentElement, {attributes:true, attributeFilter:['data-theme']});
      doc.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !event.isComposing && dialog.open && active === view) {
          event.preventDefault();
          dialog.close();
        }
      });
      doc.addEventListener('click', event => {
        const link = event.target.closest?.('a[href^="#"]');
        if (!link) return;
        event.preventDefault();
        const target = doc.getElementById(link.hash.slice(1));
        if (target) {
          target.focus({preventScroll:true});
          target.scrollIntoView({block:'start'});
        }
      });
      view.frameReady = true;
      refresh();
    };
    frame.srcdoc = report.html;
    frame.hidden = false;
    old.replaceWith(frame);
  }
  async function open(source, opener) {
    const view = {source, opener};
    active = view;
    clearFrame();
    $('report-preview-meta').textContent = '';
    retry.hidden = true;
    setStatus(source.id ? '正在读取本地会话并生成报告…' : '正在生成本版报告…');
    if (!dialog.open) dialog.showModal();
    $('report-preview-title').focus({preventScroll:true});
    try {
      const report = await load(source);
      if (!dialog.open || active !== view) return;
      refresh();
      if (view.stale) return;
      view.report = report;
      $('report-preview-meta').textContent = source.id ? '已保存会话 · ' + report.title + ' · v' + report.version : '';
      setStatus('');
      showFrame(view, report);
      refresh();
    } catch (error) {
      if (!dialog.open || active !== view || view.stale) return;
      setStatus(error.message);
      retry.hidden = false;
      refresh();
    }
  }
  window.openAuthorReportPreview = opener => {
    if (canBuildAuthorReport() && !$('step-report').disabled) open(currentSource(), opener);
  };
  window.openSavedReportPreview = (id, opener) => open({id}, opener);
  retry.onclick = () => {
    if (!active || retry.disabled) return;
    open(active.source.id ? active.source : currentSource(), active.opener);
  };
  function downloadReport(report, format) {
    const title = Array.from(String(report.title).replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')).slice(0, 80).join('');
    const isHTML = format === 'html';
    downloadText(report[format], isHTML ? 'text/html;charset=utf-8' : 'text/markdown;charset=utf-8',
      '论衡_' + title + '_v' + report.version + (isHTML ? '.html' : '.md'));
  }
  function downloadPreview(format) {
    refresh();
    if (dialog.open && !html.disabled) downloadReport(active.report, format);
  }
  html.onclick = () => downloadPreview('html');
  markdown.onclick = () => downloadPreview('markdown');
  $('author-report').onclick = async () => {
    if (!canBuildAuthorReport()) return;
    const source = currentSource();
    busy(true);
    try {
      const report = await load(source);
      if (!stillBound(source)) { toast('材料已更新，请重新下载本版报告。'); return; }
      downloadReport(report, 'html');
      toast('作者报告已导出，可用浏览器打开并打印为 PDF。');
    } catch (error) { showError(error); } finally { busy(false); }
  };
  print.onclick = () => {
    refresh();
    if (!dialog.open || print.disabled) return;
    try {
      const frame = $('report-preview-frame').contentWindow;
      frame.focus();
      frame.print();
    } catch { setStatus('浏览器未能打开打印窗口，可下载 HTML 后打印。'); }
  };
  $('close-report-preview').onclick = () => dialog.close();
  dialog.addEventListener('keydown', event => event.stopPropagation());
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    const view = active;
    active = null;
    clearFrame();
    let opener = view?.opener;
    if (!opener?.isConnected && view?.source.id) {
      opener = [...document.querySelectorAll('[data-session-report]')].find(button => button.dataset.sessionReport === view.source.id);
    }
    if (!opener?.isConnected || opener.disabled) opener = document.querySelector('.nav[aria-current="page"]');
    opener?.focus({preventScroll:true});
  });
  window.addEventListener('lunheng:state', refresh);
})();
renderWorkflow();
