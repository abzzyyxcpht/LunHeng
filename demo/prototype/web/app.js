'use strict';
const $ = id => document.getElementById(id);
const ROUTES = Object.freeze(['review','evidence','counter','changes','workflow','history','about','graph','overview','ecosystem','research-v8','workspace-v3','settings']);
const ROUTE_LABELS = Object.freeze({review:'证据预审',evidence:'联网与模型',counter:'全文反证',changes:'修订对照',workflow:'作者复核任务',history:'复审记录',about:'使用说明',graph:'证据图谱',overview:'质量总览',ecosystem:'openJiuwen 生态','research-v8':'V8 科研引擎','workspace-v3':'V8 研究工作台 V3',settings:'显示设置'});
const tabScroll = Object.create(null);
let workspaceEpoch = 0;
const nextWorkspaceEpoch = () => ++workspaceEpoch;
window.lunhengRoutes = ROUTES;
let manuscriptExample = null;
let originalPdf = null;
const revisionExamples = {
  latex: {format:'LaTeX', table:2, response:'已按表格更正摘要准确率，核对测试集数量及合计，并修改显著性表述。'},
  word: {format:'Word', table:1, response:'已将摘要中的测试准确率由 92.4% 更正为 91.4%，与表 1 的 XNet 结果一致。'},
};
function activeExample() {
  return state.input && manuscriptExample?.input === state.input ? manuscriptExample.id : null;
}
const state = {input:null, review:null, history:[], filter:'all', revision:false, dirty:false, reviewedInput:null,
  generation:0, locked:false, semantic:null, referenceChecks:[], model:null, modelStatusBusy:false, job:null, provenance:null, triage:[], fullImport:null, revisionTrack:null, counterEvidence:null,counterPack:null,counterSource:null,counterJob:null,
  panel:null, panelBusy:false, panelJob:null, claimExtractions:[]};
const SAVE_NOTICE = '旧意见只适用于旧材料。请先保存原会话；改稿前也可在“修订对照”固定基线，再保存或导出会话。';
const esc = v => String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const display = v => typeof v==='object'?lunhengJSON.stringify(v,null,2):String(v??'');
// Responses are read as text first so the record chain can be recomputed from the exact numbers
// the server wrote: JSON.parse alone cannot tell 1 from 1.0, and the hash can.
async function readResponse(r){const t=await r.text();const value=lunhengJSON.parse(t);window.lunhengIntegrity?.observe(t,value);return value}
async function api(path, body, method = body === undefined ? 'GET' : 'POST') {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45000);
  try {
    const options = {method, signal:controller.signal};
    if (body !== undefined) {
      options.headers = {'Content-Type':'application/json'};
      options.body = typeof body === 'string' ? body : lunhengJSON.stringify(body);
    }
    const response = await fetch(path, options);
    let result;
    try { result = await readResponse(response); }
    catch { throw new Error('服务未返回可读取的数据，请检查本地服务。'); }
    if (!response.ok) {
      const detail = result?.error || result?.detail;
      const error = new Error(typeof detail === 'string' ? detail : '请求失败（HTTP '+response.status+'），请检查材料或本机服务。');
      error.status = response.status;
      throw error;
    }
    return result;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('请求超时，请检查网络或本机服务后重试。');
    if (error instanceof TypeError) throw new Error('无法连接本机服务，请确认服务仍在运行。');
    throw error;
  } finally { clearTimeout(timer); }
}
function toast(t){$('toast').textContent=t;$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,3500)}
function showError(e){$('notice').textContent=e.message;$('notice').classList.add('error');toast(e.message)}

function clearError() {
  $('notice').classList.remove('error');
  $('notice').textContent = state.dirty
    ? '材料已更改，等待审查。规则复审记录仍保留；旧模型意见与作者处置已清空。请在更换材料前先保存原会话。'
    : '';
}
function setFilter(value) {
  state.filter = value;
  document.querySelectorAll('[data-filter]').forEach(button => {
    button.classList.toggle('active', button.dataset.filter === value);
  });
}
function validateDisplayInput(value) {
  const object = item => item !== null && typeof item === 'object' && !Array.isArray(item);
  if (!object(value) || !object(value.manuscript) || !object(value.experiment)) {
    throw new Error('输入必须含 manuscript 与 experiment 对象，原材料未改变。');
  }
  for (const [name, items] of [
    ['manuscript.paragraphs', value.manuscript.paragraphs ?? []],
    ['experiment.test_rows', value.experiment.test_rows ?? []],
    ['references', value.references ?? []],
  ]) {
    if (!Array.isArray(items) || items.some(item => !object(item))) {
      throw new Error(name + ' 必须为对象数组，原材料未改变。');
    }
  }
  for (const name of ['sites', 'train_ids']) {
    const items = value.experiment[name] ?? [];
    if (!Array.isArray(items) || items.some(item => typeof item !== 'string')) {
      throw new Error('experiment.' + name + ' 必须为字符串数组，原材料未改变。');
    }
  }
}
function renderPending() {
  for (const key of ['confirmed', 'unverified', 'resolved']) $(key).textContent = '—';
  $('decision').textContent = '等待审查';
  $('version').textContent = '材料已更改，等待审查';
  $('finding-total').textContent = '等待审查';
  $('export').disabled = true;
  $('save-session').disabled = true;
  $('findings').innerHTML = '<div class="empty"><h3>材料已更改，等待审查</h3><p>请发起预审或提交回应并复审。上次规则意见保留在复审记录中；旧模型意见与作者处置已清空。</p></div>';
  ['step-review', 'step-evidence', 'step-rebuttal'].forEach(id => $(id).classList.remove('current'));
}
function commitInput(value) {
  // Validate every collection used by the renderer before committing any state.
  validateDisplayInput(value);
  if (lunhengJSON.stringify(value) !== lunhengJSON.stringify(state.input)) {
    const before=lunhengJSON.clone(state.input?.manuscript||{}),after=lunhengJSON.clone(value.manuscript);
    delete before.claim_scope;delete after.claim_scope;
    if(lunhengJSON.stringify(after)!==lunhengJSON.stringify(before)){state.provenance=null;state.fullImport=null;}
    invalidateEvidence();
  }
  state.input = value;
  state.dirty = Boolean(state.review) && lunhengJSON.stringify(value) !== state.reviewedInput;
  renderInput();
  renderMaterialIdentity();
  if (state.dirty) {
    renderPending();
    status('revision-status', '材料已更改，等待审查；规则记录仍保留，旧模型意见与作者处置已清空。');
  }
  else if (state.review) renderReview();
  clearError();
  updateControls();
}
function acceptReview(result) {
  if (state.revisionTrack?.report) invalidateRevision();
  state.review = result;
  state.reviewedInput = lunhengJSON.stringify(state.input);
  state.dirty = false;
  state.history.push(result);
  setFilter('all');
  renderReview();
  clearError();
  updateControls();
}

function busy(on){state.locked=on;['run-review','rerun','load-revision','reset','apply-input','import','import-document','import-csv','recent-session','restore-draft'].forEach(id=>{if($(id))$(id).disabled=on||(['rerun','load-revision'].includes(id)&&!state.review)});document.querySelectorAll('.file-label').forEach(label=>label.classList.toggle('disabled',on));$('run-review').textContent=on?'正在处理材料…':'开始证据预审 ↗';updateControls();}
function manuscriptCounts(manuscript) {
  const paragraphs = manuscript?.paragraphs || [];
  const tables = paragraphs.filter(p => p.kind === 'table').length;
  return (paragraphs.length - tables) + ' 段原文' + (tables ? ' · ' + tables + ' 张表' : '');
}

function wordSourceLocation(paragraph, start, end) {
  const locator = paragraph?.locator;
  if (locator?.kind === 'docx-paragraph') {
    return Number.isInteger(locator.paragraph) && locator.paragraph > 0 ? 'Word 第 ' + locator.paragraph + ' 段' : 'Word 段落';
  }
  if (locator?.kind === 'docx-table') {
    const label = Number.isInteger(locator.table) && locator.table > 0 ? 'Word 第 ' + locator.table + ' 张表' : 'Word 表格';
    if (!Number.isInteger(start) || !Number.isInteger(end) || start >= end) return label;
    let cell = '';
    for (const [r, row] of (paragraph.table?.cells || []).entries()) {
      for (const [c, span] of row.entries()) {
        if (span[0] <= start && end <= span[1]) {
          if (cell) return label; // Merged cells can occupy more than one logical row or column.
          cell = ' · 第 ' + (r + 1) + ' 行第 ' + (c + 1) + ' 列';
        }
      }
    }
    return label + cell;
  }
  return '';
}
function sourceLines(p){
  const l=p.locator||{};
  const wordLocation = wordSourceLocation(p);
  if (wordLocation) return ' · ' + wordLocation;
  if(l.kind==='pdf-extracted-text' && Number.isInteger(p.page)){
    return ` · <a data-original-page="${p.page}">原 PDF 第 ${p.page} 页</a>`;
  }
  if(!['tex-lines','tex-table','markdown-table'].includes(l.kind)||!Number.isInteger(l.line_start)||!Number.isInteger(l.line_end))return Number.isInteger(p.page)?` · <a data-original-page="${p.page}">原页 ${p.page}</a>`:'';
  const source=l.source_path?` ${esc(l.source_path)}`:'';
  return ` ·${source} ${l.kind==='markdown-table'?'Markdown':'LaTeX'} 第 ${esc(l.line_start===l.line_end?l.line_start:l.line_start+'–'+l.line_end)} 行`;
}
// A table paragraph renders as a table. Every cell keeps the character range it
// occupies in the paragraph text, so a ledger anchor can be checked and marked inside it.
function sourceTable(p){
  const t=p.table,chars=Array.from(p.text),same=(a,b)=>a&&b&&a[0]===b[0]&&a[1]===b[1];
  const valid=t&&Array.isArray(t.cells)&&t.cells.every(row=>Array.isArray(row)&&row.every(c=>Array.isArray(c)&&c.length===2&&Number.isInteger(c[0])&&Number.isInteger(c[1])&&0<=c[0]&&c[0]<=c[1]&&c[1]<=chars.length));
  if(!valid)return `<p>${esc(p.text)}</p>`;
  const head=Number.isInteger(t.header_rows)?t.header_rows:0;
  const rows=t.cells.map((row,r)=>{let html='';for(let c=0;c<row.length;){let span=1;while(c+span<row.length&&same(row[c+span],row[c])&&row[c][0]!==row[c][1])span++;const carried=r>0&&row[c][0]!==row[c][1]&&same(t.cells[r-1][c],row[c]);const tag=r<head?'th':'td';const label=c<(t.label_columns||0);html+=`<${tag}${span>1?` colspan="${span}"`:''} data-start="${row[c][0]}" data-end="${row[c][1]}"${carried?' class="carried"':label?' class="row-label"':''}>${carried?'':esc(chars.slice(row[c][0],row[c][1]).join(''))}</${tag}>`;c+=span;}return `<tr>${html}</tr>`;});
  const caption=p.text.split('\n')[0];
  const captionParagraph = p.locator?.kind === 'docx-table' && Number.isInteger(p.locator.caption_paragraph)
    && state.input?.manuscript?.paragraphs?.find(item => item.kind === 'caption' && item.locator?.kind === 'docx-paragraph'
      && item.locator.paragraph === p.locator.caption_paragraph);
  const title = captionParagraph ? '' : `<p class="table-caption">${esc(caption)}</p>`;
  return `${title}<div class="source-table-wrap"><table class="source-table" aria-label="${esc(captionParagraph?.text || caption)}">${rows.slice(0,head).length?`<thead>${rows.slice(0,head).join('')}</thead>`:''}<tbody>${rows.slice(head).join('')}</tbody></table></div>`;
}
function sourceParagraph(p){
  const id=esc(paragraphSourceId(p.id));
  if(p.kind==='heading')return `<div class="source-block source-heading" id="${id}"><span class="ref">§${esc(p.id)}${sourceLines(p)}</span><h3>${esc(p.text)}</h3></div>`;
  if(p.kind==='table')return `<div class="source-block source-table-block" id="${id}"><span class="ref">表格 §${esc(p.id)}${sourceLines(p)}</span>${sourceTable(p)}</div>`;
  const kind=p.kind==='reference'?'参考文献':p.kind==='caption'?(p.locator?.kind==='docx-paragraph'?'题注':'图注'):'稿件';
  return `<div class="source-block${p.kind==='reference'?' source-reference':''}" id="${id}"><span class="ref">${kind} §${esc(p.id)}${sourceLines(p)}</span><p>${esc(p.text)}</p></div>`;
}
function section(key,title,value){return `<div class="source-block" id="src-${esc(key)}"><span class="ref">${esc(key)}</span><h3>${esc(title)}</h3>${typeof value==='string'?`<p>${esc(value)}</p>`:`<pre class="source-record">${esc(display(value))}</pre>`}</div>`}
function renderInput(){if(!state.input)return;$('input-json').value=lunhengJSON.stringify(state.input,null,2);const m=state.input.manuscript||{},e=state.input.experiment||{};let parts=[`<div class="source-block" id="src-manuscript"><h3>${esc(m.title||'导入的稿件')}</h3></div>`];if(Array.isArray(m.paragraphs))m.paragraphs.forEach(p=>parts.push(sourceParagraph(p)));parts.push(`<div class="source-block" id="src-experiment.reported_accuracy"><span class="ref">表 1 · 结构化实验记录</span><table><tr><td>报告准确率</td><td><b>${Number.isFinite(e.reported_accuracy)?formatReportedAccuracy(e)+'%':'未提供'}</b></td></tr><tr><td>测试记录</td><td>${Array.isArray(e.test_rows)?e.test_rows.length:0} 条</td></tr><tr><td>主张范围</td><td>${esc(m.claim_scope||'未提供')}</td></tr><tr><td>来源站点</td><td>${esc((e.sites||[]).join(', '))}</td></tr></table></div>`);parts.push(`<div class="source-block" id="src-experiment.train_ids"><span class="ref">训练集清单</span><p><code>${esc((e.train_ids||[]).join(' · '))}</code></p></div>`);parts.push(`<div class="source-block" id="src-experiment.test_rows"><span class="ref">测试集逐行预测</span><table><tr><td>样本 ID</td><td>真实标签</td><td>预测标签</td></tr>${(e.test_rows||[]).map(r=>`<tr><td>${esc(r.id)}</td><td>${esc(r.y_true)}</td><td>${esc(r.y_pred)}</td></tr>`).join('')}</table></div>`);(state.input.references||[]).forEach(r=>parts.push(`<div class="source-block" id="source-reference:${esc(r.id)}"><span class="ref">引用 ${esc(r.id)}</span><p>${esc(r.title)}</p><code>${esc(r.doi)}</code><p>${esc(r.provenance||r.access||'来源未提供')}</p></div>`));$('source-content').innerHTML=parts.join('');renderExperimentFields();}
function renderReview(){const r=state.review,s=r.summary||{};for(const k of ['confirmed','unverified','resolved'])$(k).textContent=s[k]??0;$('decision').textContent=s.decision||'请核对意见';$('version').textContent='材料版本 v'+r.version;$('finding-total').textContent=r.findings.length+' 张工单';$('roles').innerHTML=(r.roles||[]).map(x=>`<span>${esc(x.name||x.id)}</span>`).join('')+'<span>协调归并</span>';['step-review','step-evidence'].forEach(id=>$(id).classList.add('current'));$('step-rebuttal').classList.toggle('current',Boolean(r.rebuttal));['rerun','load-revision','export'].forEach(id=>$(id).disabled=false);renderFindings();renderHistory();
  window.lunhengInsight?.schedule();
  if(!$('graph-tab').hidden)window.lunhengGraph?.render();}
function localTimeMarkup(timestamp) {
  const date = timestamp && new Date(timestamp);
  if (!date || !Number.isFinite(date.getTime())) return '';
  return `<time datetime="${esc(timestamp)}" title="${esc(timestamp)}">${esc(date.toLocaleString('zh-CN', {hour12:false}))}</time>`;
}

function renderHistory() {
  const engineNames = {'offline-rules': '本机规则', 'openjiuwen-workflow': 'openJiuwen 工作流'};
  const reviews = state.history.slice().reverse();
  const panel = $('history-content');
  panel.innerHTML = reviews.map(review => {
    const {summary, rebuttal} = review;
    const event = review.events?.at(-1);
    const time = localTimeMarkup(event?.timestamp);
    let response = '';
    if (rebuttal) {
      const roleNames = new Map((review.roles || []).map(role => [role.id, role.name || role.id]));
      const changed = (rebuttal.changed_roles || []).map(id => roleNames.get(id) || id);
      const closed = rebuttal.closed_ids || [];
      const titles = new Map(review.findings.map(finding => [finding.id, finding.title]));
      response = `<div class="history-reply"><h4>作者回应</h4><p>${esc(rebuttal.response || '未填写')}</p>
        <p>${rebuttal.changed ? '材料有修改' : '材料未变化'} · ${changed.length ? '重新核查 ' + esc(changed.join('、')) : '沿用已有检查结果'}
        · 本轮关闭 ${closed.length} 项</p>${closed.length ? `<details class="history-closures"><summary>查看已关闭的工单</summary><ul>
          ${closed.map(id => `<li>${esc(titles.get(id) || '工单')}<code>${esc(id)}</code></li>`).join('')}</ul></details>` : ''}</div>`;
    }
    const check = review.integrity || {};
    return `<article class="history-entry" data-history-head="${esc(check.chain_head || '')}">
      <div class="history-meta"><span>版本 ${esc(review.version)} · ${rebuttal ? '修订复核' : '初次核查'}</span>${time}</div>
      <h3>${esc(review.input_snapshot?.manuscript?.title || '未命名稿件')}</h3>
      <p><b>${esc(summary.decision)}</b> · 已确认 ${esc(summary.confirmed)} 项 · 待核实 ${esc(summary.unverified)} 项 · 已解决 ${esc(summary.resolved)} 项</p>
      ${response}
      <details class="history-audit"><summary>查看校验值与运行记录</summary>
        <dl><dt>执行方式</dt><dd>${esc(engineNames[review.mode] || review.mode || '未记录')}</dd>
        <dt>材料 SHA-256</dt><dd><code>${esc(review.input_hash)}</code></dd>
        <dt>结果 SHA-256</dt><dd><code>${esc(check.result_hash || '未记录')}</code></dd>
        <dt>链头 SHA-256</dt><dd><code>${esc(check.chain_head || '未记录')}</code></dd></dl>
        <details class="history-events"><summary>原始事件（${review.events?.length || 0}）</summary><pre></pre></details>
      </details></article>`;
  }).join('');
  panel.querySelectorAll('.history-events').forEach((details, index) => {
    details.addEventListener('toggle', () => {
      const pre = details.querySelector('pre');
      if (details.open && !pre.textContent) pre.textContent = lunhengJSON.stringify(reviews[index].events || [], null, 2);
    });
  });
}
async function reset() {
  const epoch = nextWorkspaceEpoch();
  busy(true);
  try {
    const value = await api('/api/sample');
    if (epoch !== workspaceEpoch) return;
    validateDisplayInput(value);
    invalidateEvidence();
    state.provenance=null;state.fullImport=null;
    state.input = value;
    manuscriptExample = {input:value, id:'classification'};
    $('finding-search').value = '';
    $('finding-search-status').textContent = '';
    $('clear-finding-search').hidden = true;
    state.review = null;
    state.reviewedInput = null;
    state.history = [];
    state.revision = false;
    state.dirty = false;
    setFilter('all');
    renderInput();
    renderMaterialIdentity();
    for (const key of ['confirmed','unverified','resolved']) $(key).textContent = '—';
    $('decision').textContent = '待开始';
    $('version').textContent = '尚未审查';
    $('finding-total').textContent = '未开始';
    $('findings').innerHTML = '<div class="empty"><h3>尚未核查这份稿件</h3><p>开始本机核查后，在这里逐条查看问题和原文依据。</p></div>';
    $('export').disabled = true;
    $('save-session').disabled = true;
    status('import-status','已载入合成示例。导入自己的稿件后，不会沿用示例实验数据。');
    $('response').value = '';
    status('revision-status', '尚未载入修订材料');
    $('input-editor').hidden = true;
    $('show-input').textContent = '查看结构化输入';
    $('show-input').setAttribute('aria-expanded', 'false');
    ['step-review','step-evidence','step-rebuttal'].forEach(id => $(id).classList.remove('current'));
    $('history-content').textContent = '先完成一次预审，记录将出现在这里。';
    clearError();
  } catch (error) { showError(error); }
  finally { busy(false); }
  window.lunhengInsight?.schedule();
}
$('run-review').onclick = async () => {
  const epoch = nextWorkspaceEpoch();
  const requestedInput = lunhengJSON.stringify(state.input);
  busy(true);
  try {
    const result = await api('/api/review', state.input);
    if (epoch !== workspaceEpoch || requestedInput !== lunhengJSON.stringify(state.input)) {
      toast('材料已更换，已丢弃上一版预审结果');
      return;
    }
    acceptReview(result);
    toast('预审完成，点击工单查看证据');
  } catch (error) { showError(error); }
  finally { busy(false); }
};
$('load-revision').onclick = async () => {
  if (state.locked || !state.review) return;
  const example = activeExample();
  const pair = revisionExamples[example];
  if (example !== 'classification' && !pair) {
    $('revision-files').click();
    return;
  }
  busy(true);
  try {
    if (pair) {
      const revisedId = example + '-revised';
      const file = await fetchExampleFile(revisedId);
      await loadMaterials({document:file}, true);
      manuscriptExample = {input:state.input, id:revisedId};
      renderMaterialIdentity();
      state.revision = true;
      if (!$('response').value.trim()) $('response').value = pair.response;
      status('revision-status', '已载入 ' + pair.format + ' 修订稿。确认作者回应后即可复核。');
      toast('修订稿已载入');
      return;
    }
    const revised = await api('/api/sample-revision');
    commitInput(revised);
    manuscriptExample = {input:revised, id:'classification'};
    state.revision = true;
    status('revision-status', '已载入示例补证版本，等待提交复审');
    if (!$('response').value) $('response').value = '已调整合成训练清单、修正报告准确率并收窄结论。仅演示记录一致性，未执行真实重训。全文未补充，请保留待核实事项。';
    toast('修订材料已载入，尚未提交复审');
  } catch (error) { status('revision-status', error.message, true); showError(error); }
  finally { busy(false); }
};
$('rerun').onclick = async () => {
  if (state.locked || !state.review) return;
  if (!$('response').value.trim()) {
    toast('请填写作者回应');
    $('response').focus();
    return;
  }
  const epoch = nextWorkspaceEpoch(), review = state.review, input = state.input;
  busy(true);
  try {
    const result = await api('/api/rebuttal', {review, input, response:$('response').value});
    if (epoch !== workspaceEpoch || review !== state.review || input !== state.input) return;
    acceptReview(result);
    status('revision-status', state.review.rebuttal?.changed ? '材料已变化，已复核相关工单' : '材料没有变化，原有问题继续保留');
    toast('复审完成，请查看状态变化与复核记录');
  } catch (error) { if (epoch === workspaceEpoch) showError(error); }
  finally { if (epoch === workspaceEpoch) busy(false); }
};
$('reset').onclick = () => {
  const url = new URL(location.href);
  if (activeExample() && activeExample() !== 'classification') {
    url.hash = '';
    history.replaceState(null, '', url);
    location.reload();
    return;
  }
  url.searchParams.delete('example');
  url.searchParams.delete('session');
  history.replaceState(null, '', url);
  return reset();
};
$('show-input').onclick = () => {
  const hide = !$('input-editor').hidden;
  $('input-editor').hidden = hide;
  $('show-input').setAttribute('aria-expanded', String(!hide));
  $('show-input').textContent = hide ? '查看结构化输入' : '收起结构化输入';
};
$('apply-input').onclick = () => {
  try {
    commitInput(lunhengJSON.parse($('input-json').value));
    $('input-editor').hidden = true;
    $('show-input').textContent = '查看结构化输入';
    $('show-input').setAttribute('aria-expanded', 'false');
    toast('输入已更新，请发起审查或复审');
  } catch (error) { showError(error); }
};
document.querySelectorAll('[data-filter]').forEach(button => button.onclick = () => {
  if (button.dataset.filter === state.filter) { setFilter(button.dataset.filter); return; }
  setFilter(button.dataset.filter);
  if (state.review) renderFindings();
});
['finding-severity','finding-role','finding-location','finding-sort'].forEach(id => {
  $(id).onchange = () => { if (state.review) renderFindings(); };
});
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>showTab(b.dataset.tab));
function authorSessionPayload() {
  return {...currentPayload(), revision:state.revisionTrack, counterevidence:state.counterEvidence,
    expert_panel:state.panel, claim_extractions:state.claimExtractions || []};
}
$('export').onclick=()=>{
  if(state.dirty||!state.review)return;
  const {review, history:reviews, ...attachments}=authorSessionPayload();
  const audit={format:'lunheng.audit.v5',project:'论衡 LunHeng',team:'不爱吃冻梨',
    scope:'规则审计；DOI仅元数据核验；模型候选与必要性复核均非真值；作者处置不自动关闭规则工单',reviews,...attachments};
  downloadText(lunhengJSON.stringify(audit,null,2),'application/json','LunHeng-v5-audit-v'+review.version+'.json');
  toast('审计包已导出，包含原始候选、复核结果与作者处置记录');
};

// Optional evidence never changes the deterministic review or its issue counts.
function showTab(tab, options = {}) {
  if (!ROUTES.includes(tab)) return;
  const current = ROUTES.find(key => !$(key+'-tab').hidden);
  if (current === tab && !options.scroll) return;
  if (current && current !== tab) tabScroll[current] = window.scrollY;
  if (options.history !== false && location.hash !== '#' + tab) history.pushState(null, '', '#' + tab);
  document.querySelectorAll('[data-tab]').forEach(button => {
    if (button.dataset.tab === tab) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  });
  document.querySelectorAll('[data-tab]').forEach(button => button.classList.toggle('active',button.dataset.tab===tab));
  const activeNavBtn = document.querySelector(`.sidebar .nav[data-tab="${tab}"]`);
  const advGroup = $('nav-advanced-group');
  if (activeNavBtn && activeNavBtn.closest('.nav-advanced-group')) {
    activeNavBtn.closest('.nav-advanced-group').open = true;
  } else if (advGroup) {
    advGroup.open = false;
  }
  const active = document.querySelector('.sidebar .nav.active');
  if (active && matchMedia('(max-width: 650px)').matches) {
    const nav = active.parentElement;
    const button = active.getBoundingClientRect(), strip = nav.getBoundingClientRect();
    if (button.left < strip.left || button.right > strip.right)
      nav.scrollLeft += button.left - strip.left - (strip.width - button.width) / 2;
  }
  ROUTES.forEach(key => $(key+'-tab').hidden=key!==tab);
  const stage = document.querySelector('.cmd-eyebrow');
  if (stage) stage.textContent = `科研质量工作台 / ${ROUTE_LABELS[tab]}`;
  const root = document.documentElement;
  const scrollBehavior = root.style.scrollBehavior;
  root.style.scrollBehavior = 'auto';
  window.scrollTo(0, options.scroll === 'top' ? 0 : (tabScroll[tab] || 0));
  root.style.scrollBehavior = scrollBehavior;
  const heading = $(tab+'-tab').querySelector('h1');
  if (heading) { heading.tabIndex = -1; heading.focus({preventScroll: true}); }
  if(tab==='history'){loadSessions(); window.lunhengDossier?.load();}
  if(tab==='graph') window.lunhengGraph?.render();
  if(tab==='overview') window.lunhengInsight?.refresh();
  if(tab==='ecosystem') window.lunhengEcosystem?.refresh();
  if(tab==='counter')renderCounter();
  if(tab==='workflow'){renderWorkflow();refreshWorkflows();if(!authorFlow.runtime)loadWorkflowRuntime();}
  window.lunhengNavigator?.recordPage(tab);
}
function status(id,message,error=false) {
  const target = id === 'import-status' ? $('import-message') : $(id);
  target.textContent=message;
  target.classList.toggle('error-text',error);
  if (id === 'import-status') {
    const notes = $('import-notes');
    notes.hidden = true;
    notes.open = false;
    notes.querySelector('ul').replaceChildren();
  }
}
async function loadRecentSession() {
  const button = $('recent-session');
  if (!button) return;
  try {
    const result = await api('/api/sessions');
    const recent = Array.isArray(result.sessions) ? result.sessions[0] : null;
    button.hidden = !recent;
    if (!recent) return;
    button.querySelector('strong').textContent = recent.title || '未命名稿件';
    button.querySelector('small').textContent = `v${recent.version} · 点击继续`;
    button.onclick = () => restoreSession(recent.id);
  } catch { button.hidden = true; }
}
document.addEventListener('DOMContentLoaded', loadRecentSession, {once: true});

function updateControls() {
  $('author-report').hidden = $('export').hidden = !state.review;
  const example = activeExample();
  const pair = revisionExamples[example];
  $('reset').textContent = example && example !== 'classification' ? '重开这份稿例' : '重置示例';
  $('load-revision').textContent = example === 'classification' ? '载入示例补证版本'
    : pair ? '载入 ' + pair.format + ' 修订稿' : '选择修订材料';
  $('revision-help').textContent = (pair || example === 'classification') ? '可载入随稿修订版本，核对作者回应后提交复审。'
    : '可选修订稿、实验 CSV 或结构化稿件 JSON。单独换稿会沿用训练和测试记录，报告值与适用范围请按新稿确认。';
  if(typeof workflowControls==='function')workflowControls();
  if(typeof revisionControls==='function')revisionControls();
  if(typeof counterControls==='function')counterControls();
  const unavailable=state.locked||!state.input;
  ['reported-accuracy','claim-scope','source-sites','confirm-experiment'].forEach(id=>$(id).disabled=unavailable);
  $('check-references').disabled=unavailable||Boolean(state.referenceBusy)||Boolean(state.semanticBusy)||state.modelStatusBusy;
  $('run-semantic').disabled=unavailable||Boolean(state.semanticBusy)||Boolean(state.referenceBusy)||state.modelStatusBusy||state.model?.configured!==true;
  $('run-panel').disabled=unavailable||Boolean(state.panelBusy)||Boolean(state.semanticBusy)||state.modelStatusBusy||state.model?.configured!==true;
  $('save-session').disabled=state.locked||!state.review||state.dirty||Boolean(state.semanticBusy)||Boolean(state.referenceBusy);
  $('refresh-model').disabled=state.locked||Boolean(state.semanticBusy)||Boolean(state.referenceBusy)||state.modelStatusBusy;
  $('export').disabled=state.locked||!state.review||state.dirty;
  document.querySelectorAll('[data-session]').forEach(button=>button.disabled=state.locked);
  document.querySelectorAll('[data-triage-action], [data-triage-note]').forEach(control=>control.disabled=state.locked||Boolean(state.semanticBusy)||Boolean(state.referenceBusy));
  ['scope-start','scope-end','apply-scope'].forEach(id=>$(id).disabled=unavailable||!state.fullImport||Boolean(state.semanticBusy)||Boolean(state.referenceBusy));
  $('import-audit').disabled=state.locked||Boolean(state.semanticBusy)||Boolean(state.referenceBusy);
  window.dispatchEvent(new Event('lunheng:state'));
}
function renderMaterialIdentity() {
  const title=state.input?.manuscript?.title||'未命名稿件';
  document.title = title + ' · 论衡';
  $('case-title').textContent=title;
  const descriptions = {latex:'合成研究稿 · 附修订稿', 'latex-revised':'合成研究稿 · 已载入修订稿',
    word:'合成 Word 稿 · 附修订稿', 'word-revised':'合成 Word 稿 · 已载入修订稿',
    qasper:'公开论文 · NAACL 2021', excerpt:'离线审计包 · 人工候选摘录'};
  $('case-description').textContent=descriptions[activeExample()] || (state.input?.synthetic?'合成稿件与结构化实验记录':'已载入的稿件与实验记录');
  $('evidence-material').textContent=title;
  renderScope();
}
function formatReportedAccuracy(experiment) {
  if(!Number.isFinite(experiment.reported_accuracy))return '';
  const digits=experiment.reported_accuracy_decimals;
  return Number.isInteger(digits)&&digits>=0&&digits<=12?(experiment.reported_accuracy*100).toFixed(digits):String(Number((experiment.reported_accuracy*100).toFixed(8)));
}
function percentageDecimals(raw) {
  const match=/^(?:\d+(?:\.(\d*))?|\.(\d+))(?:e([+-]?\d+))?$/i.exec(raw);
  if(!match)throw new Error('请填写有效的百分数。');
  const digits=Math.max(0,(match[1]||match[2]||'').length-Number(match[3]||0));
  if(digits>12)throw new Error('报告准确率最多保留 12 位小数，请按原稿填写；原材料未改变。');
  return digits;
}
function renderExperimentFields() {
  const experiment=state.input?.experiment||{};
  const shown=formatReportedAccuracy(experiment);
  $('reported-accuracy').value=shown;
  $('claim-scope').value=['local','global'].includes(state.input?.manuscript?.claim_scope)?state.input.manuscript.claim_scope:'unspecified';
  $('source-sites').value=(experiment.sites||[]).join(', ');
  const accuracy=experiment.reported_accuracy;
  let note='报告准确率未提供；可按稿件填写，也可留空审查。';
  if(typeof accuracy==='number'){
    note='已显示当前材料值；修改后请点击确认。';
    if(!Number.isInteger(experiment.reported_accuracy_decimals)){
      const exact=new Intl.NumberFormat('en-US',{style:'percent',useGrouping:false,maximumSignificantDigits:21}).format(accuracy);
      if(exact!==shown+'%')note='稿件中的准确率为 '+exact+'，输入框显示约值。只修改来源或范围会保留稿件原值。';
    }
  }
  status('experiment-info-status',note);
}
$('confirm-experiment').onclick=()=>{
  if(!state.input||state.locked)return;
  try {
    const field=$('reported-accuracy');
    const raw=field.value.trim();
    if(!field.checkValidity()||field.validity.badInput||(raw!==''&&(!Number.isFinite(Number(raw))||Number(raw)<0||Number(raw)>100)))throw new Error('报告准确率请输入 0 到 100 的百分数，或留空表示未提供；原材料未改变。');
    const scope=$('claim-scope').value;
    if(!['unspecified','local','global'].includes(scope))throw new Error('请选择有效的结论范围，原材料未改变。');
    const value=lunhengJSON.clone(state.input);
    if(raw!==formatReportedAccuracy(state.input.experiment)){
      if(raw===''){delete value.experiment.reported_accuracy;delete value.experiment.reported_accuracy_decimals;}
      else {
        const [mantissa,power='0']=raw.toLowerCase().split('e');
        value.experiment.reported_accuracy_decimals=percentageDecimals(raw);
        value.experiment.reported_accuracy=Number(mantissa+'e'+(Number(power)-2));
      }
    }
    value.manuscript.claim_scope=scope;
    value.experiment.sites=[...new Set($('source-sites').value.split(/[,，]/).map(site=>site.trim()).filter(Boolean))];
    commitInput(value);
    if(raw==='')status('experiment-info-status','已确认：报告准确率未提供；审查会保留这一缺口。');
    else if(Number.isInteger(value.experiment.reported_accuracy_decimals))status('experiment-info-status','已确认报告准确率 '+raw+'%（小数 '+value.experiment.reported_accuracy_decimals+' 位）。');
    toast('实验信息已确认，请审查当前材料');
  } catch(error){status('experiment-info-status',error.message,true);}
};
function invalidateEvidence() {
  if (typeof restoreClaimExtractions === 'function') restoreClaimExtractions();
  if(typeof invalidateRevision==='function')invalidateRevision();
  if(typeof invalidateCounter==='function')invalidateCounter();
  state.generation++;
  clearTimeout(state.pollTimer);
  state.job=null;
  state.semantic=null;
  renderComputedFacts();
  clearTriage();
  state.referenceChecks=[];
  state.semanticBusy=false;
  state.referenceBusy=false;
  $('model-consent').checked=false;
  $('resume-poll').hidden=true;
  $('semantic-count').textContent='尚无结果';
  $('semantic-meta').textContent='';
  clearSemanticSummary();
  $('semantic-findings').innerHTML='<div class="empty"><span>◇</span><h3>从候选意见回到证据</h3><p>当前材料尚无模型结果。发起审查前，请确认上方模型服务并勾选同意。</p></div>';
  state.panel=null;state.panelBusy=false;state.panelJob=null;
  $('panel-consent').checked=false;
  $('panel-resume-poll').hidden=true;
  $('panel-count').textContent='尚未发起';
  $('panel-roles').replaceChildren();$('panel-findings').replaceChildren();$('panel-disagreements').replaceChildren();$('panel-rejected').replaceChildren();
  status('panel-status','当前材料尚未发起多角色评审。'+SAVE_NOTICE);
  $('reference-results').replaceChildren();
  $('reference-count').textContent='未核验';
  status('reference-status','当前材料尚未发起联网查询。');
  status('semantic-status','当前材料尚未发起模型审查。'+SAVE_NOTICE);
}
function warningsText(warnings) {
  return Array.isArray(warnings)?warnings.map(item=>typeof item==='string'?item:display(item)).join('；'):'';
}
function pageRanges(pages) {
  if(!pages.length)return '无';
  const groups=[];let first=pages[0],last=first;
  for(const value of pages.slice(1)){if(value===last+1)last=value;else{groups.push(first===last?String(first):first+'–'+last);first=last=value;}}
  groups.push(first===last?String(first):first+'–'+last);return groups.join('、');
}
function validateScopeDisplay(scope) {
  if(scope==null)return;
  if(typeof scope!=='object'||Array.isArray(scope)||scope.kind!=='pdf-page-range'||!Number.isInteger(scope.total_pages)||scope.total_pages<1||scope.total_pages>100||!Number.isInteger(scope.start_page)||!Number.isInteger(scope.end_page)||scope.start_page<1||scope.end_page<scope.start_page||scope.end_page>scope.total_pages||typeof scope.source_document_hash!=='string')throw new Error('PDF 范围记录无效，当前材料未改变。');
  const selected=Array.from({length:scope.end_page-scope.start_page+1},(_,i)=>scope.start_page+i);
  const omitted=Array.from({length:scope.total_pages},(_,i)=>i+1).filter(n=>!selected.includes(n));
  if(lunhengJSON.stringify(scope.reviewed_pages)!==lunhengJSON.stringify(selected)||lunhengJSON.stringify(scope.omitted_pages)!==lunhengJSON.stringify(omitted))throw new Error('PDF 覆盖页码记录无效，当前材料未改变。');
}
function rememberOriginalPdf(file, sha256) {
  if (originalPdf?.sha256 === sha256) return;
  const url = URL.createObjectURL(file.type === 'application/pdf' ? file : file.slice(0, file.size, 'application/pdf'));
  if (originalPdf) URL.revokeObjectURL(originalPdf.url);
  originalPdf = {sha256, url};
}

function originalPageUrl(page) {
  const source = state.provenance;
  return source?.media_type === 'application/pdf' && originalPdf && originalPdf.sha256 === source.sha256 &&
    Number.isInteger(page) && page >= 1 && page <= source.page_count ? originalPdf.url + '#page=' + page : null;
}

function updateOriginalPageLink(link) {
  const page = Number(link.dataset.originalPage);
  const url = originalPageUrl(page);
  if (url) {
    link.href = url; link.target = '_blank'; link.rel = 'noopener';
    const scope = link.classList.contains('page-cell')
      ? (link.classList.contains('included') ? '，本次已覆盖' : '，本次未覆盖') : '';
    link.setAttribute('aria-label', '在新标签页打开原 PDF 第 ' + page + ' 页' + scope);
  } else {
    link.removeAttribute('href');
    link.removeAttribute('aria-label');
  }
  if (link.id === 'source-original-page') link.hidden = !url;
}

function pdfPageControls(provenance) {
  const available = Boolean(originalPageUrl(1));
  document.querySelectorAll('a[data-original-page]').forEach(updateOriginalPageLink);
  $('attach-original-controls').hidden = !provenance || available;
  $('scope-page-hint').textContent = available ? '点页码打开原 PDF ↗' : '原 PDF 物理页码';
}

$('attach-original-pdf').onchange = async event => {
  const input = event.target, file = input.files[0];
  input.value = '';
  const source = state.provenance;
  if (!file || source?.media_type !== 'application/pdf') return;
  try {
    if (file.size > 10 * 1024 * 1024) throw new Error('原 PDF 不能超过 10 MiB。');
    const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
    if (state.provenance?.sha256 !== source.sha256) return;
    const hex = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
    if (hex !== source.sha256) throw new Error('文件与审查时的 PDF 不同，请选择当时使用的原件。');
    rememberOriginalPdf(file, hex);
    pdfPageControls(state.provenance);
    $('scope-pages').querySelector('a.included')?.focus({preventScroll:true});
    toast('原 PDF 已关联，可按页打开');
  } catch (error) {
    if (state.provenance?.sha256 === source.sha256) status('attach-original-status', error.message, true);
  }
};

function renderScope() {
  const provenance=state.provenance,scope=state.input?.review_scope;
  const visible=provenance?.media_type==='application/pdf';
  $('pdf-scope').hidden=!visible;
  if(!visible){$('coverage-evidence').hidden=true;pdfPageControls(null);return;}
  const total=provenance.page_count;
  const pages=scope?.reviewed_pages||Array.from({length:total},(_,i)=>i+1);
  const omitted=scope?.omitted_pages||[];
  const coverage='当前审查材料 '+pages.length+' / '+total+' 页 · 原 PDF 物理页 '+pageRanges(pages);
  $('scope-coverage').textContent=coverage;
  $('scope-omitted').textContent='未覆盖页：'+pageRanges(omitted)+'。'+(omitted.length?'这些页面内容尚不确定；当前范围未找到的证据，可能在其他页面。':'已载入全部文字页；图表、公式及阅读顺序仍需核对原 PDF。');
  $('coverage-evidence').textContent=coverage+'。'+(omitted.length?'未覆盖页 '+pageRanges(omitted)+' 内容尚不确定，候选判断仅适用于当前材料。':'判断仍受文字提取质量限制。');
  $('coverage-evidence').hidden=false;
  $('scope-start').max=$('scope-end').max=total;
  $('scope-start').value=scope?.start_page||1;$('scope-end').value=scope?.end_page||total;
  $('scope-reimport').hidden=Boolean(state.fullImport);
  $('scope-pages').innerHTML=Array.from({length:total},(_,i)=>`<a data-original-page="${i+1}" class="page-cell${pages.includes(i+1)?' included':''}" title="原 PDF 第 ${i+1} 页 · ${pages.includes(i+1)?'当前材料':'未覆盖'}">${i+1}</a>`).join('');
  status('attach-original-status', '选择审查时使用的 PDF，即可按页查看。');
  pdfPageControls(provenance);
  updateControls();
}
function replaceWithSelectedInput(result) {
  validateDisplayInput(result.document);validateScopeDisplay(result.document.review_scope);
  if(!result.provenance||lunhengJSON.stringify(result.document.review_scope)!==lunhengJSON.stringify(result.provenance.review_scope))throw new Error('服务返回的 PDF 范围不完整，当前材料未改变。');
  invalidateEvidence();
  state.input=lunhengJSON.clone(result.document);state.provenance=lunhengJSON.clone(result.provenance);
  state.review=null;state.reviewedInput=null;state.history=[];state.revision=false;state.dirty=false;
  setFilter('all');renderInput();renderMaterialIdentity();
  for(const key of ['confirmed','unverified','resolved'])$(key).textContent='—';
  $('decision').textContent='待开始';$('version').textContent='范围已更新，等待审查';$('finding-total').textContent='未开始';
  $('findings').innerHTML='<div class="empty"><h3>审查范围已更新</h3><p>请开始证据预审。上一范围的规则记录、模型候选与作者处置已清空。</p></div>';
  $('history-content').textContent='当前范围尚无审查记录。';$('response').value='';
  status('revision-status', '新范围作为新的材料开始审查。');
  ['step-review','step-evidence','step-rebuttal'].forEach(id=>$(id).classList.remove('current'));
  $('rerun').disabled=$('load-revision').disabled=true;
  clearError();updateControls();
}
$('apply-scope').onclick=async()=>{
  if(!state.fullImport||state.locked)return;
  const start=Number($('scope-start').value),end=Number($('scope-end').value);
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<1||start>end||end>state.fullImport.provenance.page_count){status('scope-status','请输入有效的原 PDF 物理页码，起始页不得大于结束页。',true);return;}
  busy(true);
  try {
    const base=lunhengJSON.clone(state.fullImport.document);
    base.experiment=lunhengJSON.clone(state.input.experiment);
    base.manuscript.claim_scope=state.input.manuscript.claim_scope;
    const result=await api('/api/scope',{input:base,provenance:state.fullImport.provenance,start_page:start,end_page:end});
    replaceWithSelectedInput(result);
    status('scope-status','范围已应用；请开始预审。原实验记录保留，旧审查与处置已清空。');
    status('import-status',warningsText(result.warnings));toast('审查范围已更新，尚未调用模型或保存');
  } catch(error){status('scope-status','范围未改变：'+error.message,true);}
  finally{busy(false);}
};
async function fileBase64(file) {
  const bytes=new Uint8Array(await file.arrayBuffer());
  let binary='';
  for(let offset=0;offset<bytes.length;offset+=32768)binary+=String.fromCharCode(...bytes.subarray(offset,offset+32768));
  return btoa(binary);
}
document.querySelectorAll('.file-label').forEach(label=>label.addEventListener('keydown',event=>{
  if(event.key==='Enter'||event.key===' '){event.preventDefault();if(!label.querySelector('input').disabled)label.querySelector('input').click();}
}));

async function loadModelStatus() {
  if(state.modelStatusBusy||state.counterJob)return;
  state.modelStatusBusy=true;updateControls();
  try {
    const model=await api('/api/model-status');
    if(state.model&&JSON.stringify(model)!==JSON.stringify(state.model)) {
      state.generation++;
      if (typeof cancelClaimExtraction === 'function') cancelClaimExtraction('配置已更新，发送前请重新确认模型。');
      clearTimeout(state.pollTimer);
      state.job=null;state.semantic=null;state.semanticBusy=false;invalidateCounter();
      state.panel=null;state.panelJob=null;state.panelBusy=false;
      $('panel-consent').checked=false;$('panel-resume-poll').hidden=true;
      renderPanel();
      status('panel-status','模型配置已更换，旧评审团结果与轮询已清空；需重新确认同意后发起。'+SAVE_NOTICE);
      clearTriage();clearSemanticSummary();
      $('semantic-meta').textContent='';
      $('semantic-count').textContent='模型配置已更换 · 等待重新审查';
      $('semantic-findings').innerHTML='<div class="empty"><h3>模型配置已更换</h3><p>旧模型意见与作者处置已清空。请重新确认同意后发起审查。</p></div>';
      status('semantic-status','模型配置已更换，旧模型意见与作者处置已清空。'+SAVE_NOTICE);
    }
    state.model=model;
    $('model-name').textContent=state.model.model||'未指定模型';
    $('model-provider').textContent=[state.model.provider||'模型服务',state.model.base_url||'',state.model.protocol||''].filter(Boolean).join(' · ');
    $('model-ready').textContent=state.model.configured?'本机已配置':'需本机配置';
    $('model-ready').className='pill '+(state.model.configured?'resolved':'unverified');
    if(!state.model.configured)status('semantic-status','请先在本机完成模型配置，再刷新；页面无需输入 API 密钥。');
  } catch(error) {
    state.model=null;
    $('model-ready').textContent='配置状态不可用';
    $('model-provider').textContent='无法读取本机模型配置';
    status('semantic-status',error.message,true);
  } finally {
    state.modelStatusBusy=false;
    if(typeof renderCounter==='function')renderCounter();
    updateControls();
  }
}
$('refresh-model').onclick=()=>{ $('model-consent').checked=false;loadModelStatus(); };
function safeSourceLink(raw) {
  try {const url=new URL(raw);return url.protocol==='https:'?url.href:null;}catch{return null;}
}
function renderReferences() {
  const labels={verified:'元数据已核验',found:'DOI 已找到',matched:'元数据匹配',match:'元数据匹配',exists:'DOI 已找到',metadata_match:'元数据匹配',metadata_mismatch:'元数据不一致',mismatch:'元数据不一致',not_found:'未找到 DOI',invalid:'DOI 格式无效',invalid_doi:'DOI 格式无效',unverified:'尚未核实',unavailable:'暂不可用 · 未完成核验',error:'查询失败',network_error:'网络查询失败',missing:'未提供 DOI',missing_doi:'未提供 DOI',skipped:'未查询'};
  const fieldNames={doi:'DOI',title:'标题',year:'年份',authors:'作者'};
  $('reference-count').textContent=state.referenceChecks.length+' 条记录';
  $('reference-results').innerHTML=state.referenceChecks.map(check=>{
    const url=safeSourceLink(check.source_url);
    const compared=Array.isArray(check.compared_fields)?check.compared_fields:[];
    const mismatched=Array.isArray(check.mismatched_fields)?check.mismatched_fields:[];
    const onlyDoi=compared.length===1&&compared[0]==='doi';
    const label=check.status==='metadata_match'&&onlyDoi?'DOI 已找到 · 仅比较 DOI':labels[check.status]||check.status||'待核对';
    return `<article class="reference-result"><div class="finding-head"><span class="pill neutral">${esc(label)}</span><span class="finding-id">${esc(check.reference_id||check.id)}</span></div><h3>${esc(check.title||check.metadata?.title||check.doi||'未提供 DOI')}</h3><code>${esc(check.doi)}</code><p>已比较字段：${compared.length?esc(compared.map(field=>fieldNames[field]||field).join('、')):'无（本次未完成字段比较）'}</p>${onlyDoi?'<p>仅比较 DOI；标题、作者和年份未提供，未作比较。</p>':''}${check.message||check.error||check.reason?`<p>${esc(check.message||check.error||check.reason)}</p>`:''}${mismatched.length?`<p class="error-text">存在差异：${esc(mismatched.map(field=>fieldNames[field]||field).join('、'))}</p>`:''}${url?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">查看元数据来源 ↗</a>`:''}<p class="muted">仅核验元数据；全文与主张支持关系仍需核对。</p></article>`;
  }).join('');
}
$('check-references').onclick=async()=>{
  if(state.modelStatusBusy)return;
  const generation=state.generation;
  state.referenceBusy=true;updateControls();
  status('reference-status','正在向 Crossref 查询 DOI 元数据…');
  try {
    const result=await api('/api/references',{input:state.input});
    if(generation!==state.generation)return;
    if(!Array.isArray(result.checks))throw new Error('核验响应缺少记录，请重试。');
    state.referenceChecks=result.checks;renderReferences();invalidateRevision();invalidateCounter();
    clearTriage();
    $('model-consent').checked=false;
    if(state.semantic) {
      state.semantic=null;
      state.job=null;
      clearTimeout(state.pollTimer);
      $('semantic-count').textContent='引文核验已更新 · 等待重新审查';
      $('semantic-meta').textContent='';
      clearSemanticSummary();
      $('semantic-findings').innerHTML='<div class="empty"><h3>引文核验记录已更新</h3><p>旧模型候选已移除。请确认新的核验记录，再重新发起模型审查。</p></div>';
      status('semantic-status','引文核验记录已更新，请重新模型审查。旧模型意见与作者处置已清空。'+SAVE_NOTICE);
    }
    status('reference-status',result.checks.length?'查询完成；请逐条查看核验状态。'+warningsText(result.warnings):'当前材料中没有可核验的引用记录。');
  } catch(error) {if(generation===state.generation)status('reference-status','DOI 核验失败：'+error.message,true);}
  finally {if(generation===state.generation){state.referenceBusy=false;updateControls();}}
};
function clearSemanticSummary() {
  renderComputedFacts();
  $('semantic-denominators').replaceChildren();
  $('quality-status').textContent='必要性复核尚未开始';
  $('quality-status').className='quality-status';
}
const TRIAGE_LABELS={accept:'采纳',defer:'暂缓',reject:'拒绝'};
function clearTriage() {
  state.triage=[];
  renderTriageHistory();
}
function renderTriageHistory() {
  $('triage-total').textContent=state.triage.length+' 条处置事件';
  $('triage-history').innerHTML=state.triage.length?state.triage.slice().reverse().map(event=>`<article class="triage-event"><div class="finding-head"><span class="pill neutral">${esc(TRIAGE_LABELS[event.action]||event.action)}</span><b>${esc(event.candidate_id)}</b><span class="finding-id">#${esc(event.sequence)} · ${esc(event.created_at)}</span></div><p>${esc(event.note)}</p><details><summary>查看材料与事件校验值</summary><p class="hash">材料 ${esc(event.input_hash)}<br>候选 ${esc(event.candidate_hash)}<br>事件 ${esc(event.hash)}<br>前序 ${esc(event.previous_hash||'首条事件')}</p></details></article>`).join(''):'<p class="muted">尚未记录作者处置。请在候选意见下选择采纳、暂缓或拒绝，并写明理由。</p>';
}
function semanticSources(finding) {
  return finding.evidence?.length ? finding.evidence :
    [{paragraph_id:finding.paragraph_id, quote:finding.quote, role:'claim'}];
}

function bindEvidenceLink(button, id, source, isCurrent) {
  button.id = id;
  function resolveOrigin() {
    if (!isCurrent()) return null;
    const control = $(id);
    for (let group = control?.closest('details'); group; group = group.parentElement?.closest('details')) group.open = true;
    return control;
  }
  button.onclick = () => {
    if (!isCurrent()) { toast('来源记录已更新，请重新选择证据。'); return; }
    if (!window.navigateEvidenceSource({...source, origin:button, resolveOrigin, isCurrent})) {
      toast('当前稿件中未找到段落 §' + source.paragraphId + '。');
    }
  };
}

function semanticCard(finding,index,withheld=false) {
  const basis={direct_conflict:'材料内冲突（模型判断）',material_gap:'材料缺口',optional_suggestion:'可选建议'};
  const assessment={keep:'复核保留',downgrade:'已降为可选建议',unassessed:'必要性未完成复核',abstain:'复核弃权'};
  const evidence=semanticSources(finding);
  const events=state.triage.filter(event=>event.candidate_id===finding.id);
  const last=events[events.length-1];
  const labels={claim:'主张',context:'上下文',counterevidence:'相反证据'};
  return `<article class="finding semantic-finding${withheld?' withheld-finding':''}" data-candidate="${esc(finding.id)}"><div class="finding-head"><span class="pill ${withheld?'neutral':'unverified'}">${esc(withheld?'复核弃权':basis[finding.basis]||'模型候选 · 待人工复核')}</span><span class="finding-id">${esc(finding.id)} · ${esc(finding.severity||'未分级')}</span></div><h3>${esc(finding.title)}</h3><p>${esc(finding.reason)}</p><div class="evidence-box"><div class="evidence-title">原文证据 <span>${evidence.length} 处 · 逐条定位</span></div>${evidence.map(item=>`<div class="evidence-item"><button class="anchor" data-semantic-anchor="${esc(item.paragraph_id)}">${esc(labels[item.role]||'证据')} · 稿件 §${esc(item.paragraph_id)} ↗</button><blockquote>${esc(item.quote)}</blockquote></div>`).join('')}<p class="action-note">建议核对：${esc(finding.suggested_action)}</p></div>${renderFactLinks(finding)}<div class="assessment-note"><b>${esc(withheld?'复核弃权':assessment[finding.assessment]||'必要性未完成复核')}</b><p>${esc(finding.assessment_reason||'此意见尚未经过必要性复核，请自行核对已有材料。')}</p></div>${withheld?'<p class="muted">本条保留用于追溯，不列入优先处理意见。弃权不证明原始意见错误。</p>':`<div class="triage-current" data-triage-state>作者处置：<b>${last?esc(TRIAGE_LABELS[last.action]):'未处理'}</b>${last?`<p>${esc(last.note)}</p>`:''}</div><details class="triage-editor"><summary>${last?'更新作者处置':'记录作者处置'}</summary><label for="triage-note-${index}">处理理由 <span>必填 · 1–1000 字</span></label><textarea id="triage-note-${index}" data-triage-note maxlength="1000" placeholder="说明为何采纳、暂缓或拒绝，可引用已有材料。"></textarea><div class="button-row">${Object.entries(TRIAGE_LABELS).map(([action,label])=>`<button class="btn small" data-triage-action="${action}">${label}</button>`).join('')}</div><p class="task-status" data-triage-status role="status">处置只记录作者判断，不自动确认意见或关闭规则工单。</p></details>${events.length?`<details class="candidate-history"><summary>本条处置历史 · ${events.length} 次</summary>${events.map(event=>`<p>#${esc(event.sequence)} ${esc(TRIAGE_LABELS[event.action])} · ${esc(event.created_at)}<br>${esc(event.note)}</p>`).join('')}</details>`:''}`}</article>`;
}
async function recordTriage(button) {
  if(state.locked||state.semanticBusy||state.referenceBusy||!state.semantic)return;
  const card=button.closest('[data-candidate]');
  const field=card.querySelector('[data-triage-note]');
  const note=field.value.trim();
  const message=card.querySelector('[data-triage-status]');
  if(!note||note.length>1000){message.textContent='请填写 1–1000 字的处理理由，空白不能作为理由。';message.classList.add('error-text');field.focus();return;}
  const candidateId=card.dataset.candidate;
  const generation=state.generation;
  busy(true);
  message.textContent='正在记录作者处置…';
  try {
    const result=await api('/api/triage',{input:state.input,semantic:state.semantic,reference_checks:state.referenceChecks,triage:state.triage,candidate_id:candidateId,action:button.dataset.triageAction,note});
    if(generation!==state.generation)return;
    validateTriage(result.triage);
    state.triage=result.triage;
    const optionalOpen=$('optional-findings')?.open;
    const withheldOpen=$('withheld-findings')?.open;
    renderSemantic();renderTriageHistory();
    if($('optional-findings'))$('optional-findings').open=Boolean(optionalOpen);
    if($('withheld-findings'))$('withheld-findings').open=Boolean(withheldOpen);
    toast('已记录“'+TRIAGE_LABELS[button.dataset.triageAction]+'”及理由；规则工单状态不变');
  } catch(error){message.textContent='处置未保存：'+error.message;message.classList.add('error-text');}
  finally{busy(false);}
}
function validateTriage(events) {
  if(!Array.isArray(events)||events.some(event=>!event||typeof event!=='object'||!Number.isInteger(event.sequence)||typeof event.candidate_id!=='string'||!TRIAGE_LABELS[event.action]||typeof event.note!=='string'||!event.note.trim()||event.note.length>1000||['candidate_hash','input_hash','semantic_hash','hash','created_at'].some(key=>typeof event[key]!=='string')))throw new Error('作者处置记录格式无效，当前记录未改变。');
}
function validateSemanticDisplay(result) {
  if(!result||typeof result!=='object'||Array.isArray(result)||!Array.isArray(result.findings))throw new Error('模型结果结构无效，当前记录未改变。');
  for(const key of ['findings','withheld_findings','generated_findings','rejected_findings']) {
    const items=result[key]??[];
    if(!Array.isArray(items)||items.some(item=>!item||typeof item!=='object'||Array.isArray(item)))throw new Error('模型候选记录结构无效，当前记录未改变。');
    for(const item of items){
      if(item.evidence!==undefined&&(!Array.isArray(item.evidence)||item.evidence.some(source=>!source||typeof source!=='object'||Array.isArray(source))))throw new Error('模型多段证据结构无效，当前记录未改变。');
      if(item.fact_ids!==undefined&&(!Array.isArray(item.fact_ids)||item.fact_ids.some(id=>typeof id!=='string')))throw new Error('计算事实引用结构无效，当前记录未改变。');
    }
  }
  if(result.computed_facts!==undefined){const pack=result.computed_facts;if(!pack||typeof pack!=='object'||Array.isArray(pack)||pack.schema_version!=='lunheng.computed-facts.v1'||!Array.isArray(pack.facts)||pack.facts.some(fact=>!fact||typeof fact!=='object'||Array.isArray(fact)||typeof fact.id!=='string')||typeof pack.input_hash!=='string'||typeof pack.facts_hash!=='string')throw new Error('计算事实包无效，当前记录未改变。');}
}
function factSummary(fact) {
  const percent=value=>Number.isFinite(value)?String(Number(value.toFixed(8)))+'%':'未提供';
  if(fact.id==='accuracy')return {title:'准确率复算',value:fact.exact_fraction||'无法复算',detail:'正确 '+(fact.correct_count??'未知')+' / 总数 '+(fact.total_count??'未知')+' · '+percent(fact.percent)};
  if(fact.id.startsWith('confusion.label.'))return {title:'类别 '+fact.label+' · 混淆计数',value:'召回率 '+percent(fact.recall?.percent),detail:'真正 '+(fact.true_positive??'未知')+' · 假正 '+(fact.false_positive??'未知')+' · 假负 '+(fact.false_negative??'未知')+' · 真负 '+(fact.true_negative??'未知')};
  if(fact.id==='split.overlap')return {title:'训练 / 测试交集',value:fact.overlap_count==null?'无法核对':fact.overlap_count+' 个编号',detail:'训练 '+(fact.train_count??'未知')+' · 测试 '+(fact.test_count??'未知')+'；仅据所提供清单'};
  if(fact.id==='accuracy.reported_comparison')return {title:'报告值与复算值',value:fact.compatible===true?'数值相容':fact.compatible===false?'数值不相容':'材料不足',detail:'报告 '+percent(fact.reported_percent)+' · '+(fact.reported_accuracy_decimals==null?'原记录未声明精度，按旧版精确比较':'按百分数小数 '+fact.reported_accuracy_decimals+' 位比较')};
  return {title:fact.id,value:'计算记录',detail:'展开查看来源与数值'};
}
function renderComputedFacts() {
  const pack=state.semantic?.computed_facts;
  $('computed-facts-panel').hidden=!pack;
  if(!pack){$('computed-facts').replaceChildren();$('facts-hash').textContent='';return;}
  $('computed-facts').innerHTML=pack.facts.map(fact=>{const text=factSummary(fact);return `<article class="fact-card" id="fact-${esc(fact.id)}"><span>${esc(text.title)}</span><b>${esc(text.value)}</b><p>${esc(text.detail)}</p><details><summary>复算数值与来源</summary><pre>${esc(display(fact))}</pre></details></article>`;}).join('');
  $('facts-hash').textContent='材料校验值 '+pack.input_hash+' · 事实校验值 '+pack.facts_hash;
}
function renderFactLinks(finding) {
  const ids=finding.fact_ids||[];
  const pack=state.semantic?.computed_facts;
  if(!ids.length||!pack)return '<p class="fact-citation muted">本条未关联计算事实；请核对原文与实验记录。</p>';
  const facts=ids.map(id=>pack.facts.find(fact=>fact.id===id)).filter(Boolean);
  return '<div class="fact-citation"><b>本条关联计算记录</b>'+facts.map(fact=>{const text=factSummary(fact);return `<a href="#fact-${esc(fact.id)}">${esc(text.title)} · ${esc(text.value)}</a>`;}).join('')+'<p>关联可复算数值，不等于候选判断正确。</p></div>';
}
function renderSemantic() {
  const result=state.semantic;
  if(!result)return;
  renderComputedFacts();
  const findings=Array.isArray(result.findings)?result.findings:[];
  const rejected=Array.isArray(result.rejected_findings)?result.rejected_findings:[];
  const withheld=Array.isArray(result.withheld_findings)?result.withheld_findings:[];
  const generated=Array.isArray(result.generated_findings)?result.generated_findings.length:findings.length+withheld.length;
  const optional=findings.filter(finding=>finding.basis==='optional_suggestion');
  const actionable=findings.filter(finding=>finding.basis!=='optional_suggestion');
  $('semantic-count').textContent=findings.length+' 条候选 · 待人工复核'+(rejected.length?' · '+rejected.length+' 条未通过校验':'');
  $('semantic-denominators').innerHTML=`<p class="generation-total">初始生成 <b>${generated+rejected.length}</b> 条 <span>引文校验通过 ${generated} · 未通过 ${rejected.length}</span></p><div class="opinion-counts"><span>优先核对 <b>${actionable.length}</b></span><span>可选建议 <b>${optional.length}</b></span><span>复核弃权 <b>${withheld.length}</b></span></div>`;
  const quality=result.quality||{};
  const qualityLabels={completed:'必要性复核已完成（模型判断）',skipped:'必要性复核未执行',failed:'必要性复核失败 · 不能视为已通过'};
  $('quality-status').textContent=(qualityLabels[quality.status]||'必要性复核未提供 · 仍需人工判断')+'。'+(quality.status==='completed'?'复核只判断意见是否需要提出，不证明研究结论或候选意见正确。':'当前意见保留为未完成复核；不会自动重试模型调用。')+(quality.error?' 原因：'+display(quality.error):'');
  $('quality-status').className='quality-status'+(quality.status==='failed'?' error-text':'');
  $('semantic-meta').textContent=[result.model||state.model?.model||'模型未返回名称',result.model_calls?'模型调用：生成 '+display(result.model_calls.generation)+' 次 / 复核 '+display(result.model_calls.necessity)+' 次':'',Number.isFinite(result.elapsed_ms)?'生成 '+(result.elapsed_ms/1000).toFixed(1)+' 秒':'',Number.isFinite(quality.elapsed_ms)?'复核 '+(quality.elapsed_ms/1000).toFixed(1)+' 秒':'',result.usage?'生成用量 '+display(result.usage):'',quality.usage?'复核用量 '+display(quality.usage):'',result.total_usage?'总用量 '+display(result.total_usage):'总用量未提供'].filter(Boolean).join(' · ');
  $('semantic-findings').innerHTML=(actionable.length?'<h3 class="group-heading">优先核对 <span>先查看材料内冲突与缺口</span></h3>'+actionable.map((finding,index)=>semanticCard(finding,index)).join(''):'<div class="empty"><h3>本次没有优先核对的意见</h3><p>这不代表稿件没有问题；可展开下方记录并结合规则工单检查。</p></div>')+`<details id="optional-findings" class="opinion-group"><summary>可选建议 <b>${optional.length}</b><span>按研究目标决定是否采纳</span></summary>${optional.length?optional.map((finding,index)=>semanticCard(finding,actionable.length+index)).join(''):'<p class="muted">本次没有可选建议。</p>'}</details><details id="withheld-findings" class="opinion-group"><summary>复核弃权 <b>${withheld.length}</b><span>保留原始意见与弃权理由</span></summary>${withheld.length?withheld.map((finding,index)=>semanticCard(finding,findings.length+index,true)).join(''):'<p class="muted">本次没有复核弃权意见。</p>'}</details>`;
  if(rejected.length)$('semantic-findings').insertAdjacentHTML('beforeend','<div class="notice"><b>未采用的候选意见</b>'+rejected.map(item=>'<p>'+esc(item.reason||item.code||'未通过证据检查')+'</p>').join('')+'<p>原始模型输出保留在审计包中；通过校验的意见仍需人工判断。</p></div>');
  const ordered = [...actionable, ...optional, ...withheld];
  $('semantic-findings').querySelectorAll('[data-candidate]').forEach((card, index) => {
    const finding = ordered[index], sources = semanticSources(finding);
    card.querySelectorAll('[data-semantic-anchor]').forEach((button, i) => {
      const source = sources[i];
      bindEvidenceLink(button, 'semantic-evidence-' + index + '-' + i, {
        paragraphId:source.paragraph_id, quote:source.quote, originTab:'evidence',
        title:finding.title, location:'候选意见', returnLabel:'返回这条候选意见 →',
      }, () => state.semantic === result);
    });
  });
  document.querySelectorAll('[data-triage-action]').forEach(button=>button.onclick=()=>recordTriage(button));
  updateControls();
}
async function pollJob(generation,jobId) {
  if(generation!==state.generation||state.job!==jobId)return;
  try {
    const job=await api('/api/jobs/'+encodeURIComponent(jobId));
    if(generation!==state.generation||state.job!==jobId)return;
    if(job.state==='completed') {
      validateSemanticDisplay(job.result);
      state.semantic=job.result;state.semanticBusy=false;state.job=null;
      renderSemantic();status('semantic-status','审查完成。'+(job.result.quality?.status==='failed'?'必要性复核失败，当前意见未经完整复核；不会自动重试。':'所有候选意见仍需人工复核。'));
      $('resume-poll').hidden=true;updateControls();
    } else if(['failed','interrupted'].includes(job.state)) {
      state.semanticBusy=false;state.job=null;
      $('semantic-count').textContent='任务失败 · 无新结果';
      $('semantic-findings').innerHTML='<div class="empty"><h3>本次未生成可用结果</h3><p>请根据上方错误检查模型配置或网络后重试。</p></div>';
      status('semantic-status','模型审查失败：'+(typeof job.error==='string'?job.error:display(job.error||'服务未返回原因'))+'。请检查配置或稍后重试。',true);
      updateControls();
    } else if(['queued','running'].includes(job.state)) {
      status('semantic-status',job.recovery==='unavailable'?'任务仍在运行，但状态落盘失败；重启后不能恢复，请等待本次结果。':(job.state==='queued'?'任务已排队，等待模型服务…':'模型正在审查当前材料…'));
      state.pollTimer=setTimeout(()=>pollJob(generation,jobId),1000);
    } else throw new Error('未知任务状态，请重新查询。');
  } catch(error) {
    if(generation!==state.generation)return;
    if ([404, 410].includes(error.status)) {
      state.semanticBusy=false;state.job=null;
      status('semantic-status','任务不存在或本地服务已重启，本次任务已中断，请重新发起。',true);
      $('resume-poll').hidden=true;
    } else {
      status('semantic-status','任务查询中断：'+error.message+' 已提交的任务可能仍在执行，请继续查询。',true);
      $('resume-poll').hidden=false;
    }
    updateControls();
  }
}
$('run-semantic').onclick=async()=>{
  if(state.modelStatusBusy||state.locked)return;
  if(!$('model-consent').checked){status('semantic-status','请先勾选同意发送当前稿件，再发起模型审查。',true);$('model-consent').focus();return;}
  if(!state.input||!state.model?.configured)return;
  const generation=state.generation;
  invalidateCounter();state.semanticBusy=true;updateControls();
  state.semantic=null;
  clearTriage();clearSemanticSummary();
  $('semantic-count').textContent='等待本次结果';
  $('semantic-meta').textContent='';
  $('semantic-findings').innerHTML='<div class="empty"><h3>审查任务进行中</h3><p>本次结果将在完成后显示，尚未生成可复核候选。</p></div>';
  $('model-consent').checked=false;
  $('resume-poll').hidden=true;
  status('semantic-status','正在提交模型审查任务…');
  try {
    const job=await api('/api/semantic',{input:state.input,reference_checks:state.referenceChecks,consent:true});
    if(generation!==state.generation)return;
    if(typeof job.job_id!=='string')throw new Error('服务没有返回任务编号。');
    state.job=job.job_id;
    status('semantic-status','任务已排队，等待模型服务…');
    await pollJob(generation,job.job_id);
  } catch(error) {
    if(generation!==state.generation)return;
    state.semanticBusy=false;
    $('semantic-count').textContent='提交失败 · 无新结果';
    $('semantic-findings').innerHTML='<div class="empty"><h3>未取得本次任务结果</h3><p>请根据上方错误检查服务后重试。</p></div>';
    status('semantic-status','模型任务提交失败：'+error.message,true);updateControls();
  }
};
$('resume-poll').onclick=()=>{
  if(state.job){$('resume-poll').hidden=true;pollJob(state.generation,state.job);}
};
// Four-role panel: blind review, verbatim span gate, cross-examination, program adjudication.
const PANEL_STATUS={corroborated:'多角色一致 · 仍需人工复核',disputed:'存在分歧 · 保留双方论证',single_source:'单一角色来源 · 待人工确认',span_unbound:'引文未绑定 · 已拒收'};
const PANEL_VERDICT={agree:'同意',dispute:'反对',extend:'同意并补充'};
function validatePanelDisplay(result) {
  if(!result||typeof result!=='object'||Array.isArray(result)||result.schema_version!=='lunheng.expert-panel.v1'||!Array.isArray(result.findings))throw new Error('评审团结果结构无效，当前记录未改变。');
  for(const key of ['findings','disagreements','rejected','roles']){
    const items=result[key]??[];
    if(!Array.isArray(items)||items.some(item=>!item||typeof item!=='object'||Array.isArray(item)))throw new Error('评审团结果结构无效，当前记录未改变。');
  }
  for(const finding of result.findings){
    if(typeof finding.id!=='string'||typeof finding.paragraph_id!=='string'||typeof finding.quote!=='string')throw new Error('评审团意见结构无效，当前记录未改变。');
    if(!Object.prototype.hasOwnProperty.call(PANEL_STATUS,finding.status))throw new Error('评审团意见状态无效，当前记录未改变。');
  }
}
function panelRoleNames(result) {
  const names={};
  for(const role of result.roles||[])if(role&&typeof role.id==='string')names[role.id]=role.name||role.id;
  return names;
}
function panelRoleLabel(names,id) { return names[id]||String(id??'未提供'); }
function renderPanel() {
  const result=state.panel;
  if(!result){$('panel-count').textContent='尚未发起';$('panel-roles').replaceChildren();$('panel-findings').replaceChildren();$('panel-disagreements').replaceChildren();$('panel-rejected').replaceChildren();return;}
  const names=panelRoleNames(result);
  const findings=result.findings||[],disagreements=result.disagreements||[],rejected=result.rejected||[];
  const counts={corroborated:0,disputed:0,single_source:0,span_unbound:0};
  for(const finding of findings)if(counts[finding.status]!==undefined)counts[finding.status]+=1;
  $('panel-count').textContent=findings.length+' 条意见 · 多角色一致 '+counts.corroborated+' · 分歧 '+counts.disputed+' · 拒收 '+rejected.length;
  $('panel-roles').innerHTML=(result.roles||[]).map(role=>{
    const blind=role.blind||{},cross=role.cross_exam||{};
    const failed=role.status!=='completed';
    const error=(blind.error||cross.error);
    return `<article class="fact-card"><span>${esc(role.name||role.id)}</span><b>${esc((blind.findings||[]).length)} 条意见</b><p>${esc(failed?'未完成':'已完成')} · 盲审轮 ${esc(blind.status==='completed'?'完成':'未完成')} · 交叉质询轮 ${esc(cross.status==='completed'?'完成':cross.status==='skipped'?'未执行':'未完成')}</p>${error?`<p class="error-text">${esc(error.message||error.code||'未提供原因')}</p>`:''}</article>`;
  }).join('');
  $('panel-findings').innerHTML=findings.length?findings.map(finding=>{
    const both=(finding.supporting_roles||[]).filter(id=>(finding.objecting_roles||[]).includes(id));
    const proposals=Array.isArray(finding.proposals)?finding.proposals:[];
    const proposalDetails=proposals.length?`<details><summary>各角色原始建议</summary><p class="muted">共享证据组状态不等于每条建议独立获得支持，需逐条人工核对。</p>${proposals.map(proposal=>`<div class="assessment-note"><b>${esc(panelRoleLabel(names,proposal.role))}</b><h4>${esc(proposal.title)}</h4><p>${esc(proposal.reason)}</p><p class="action-note">建议：${esc(proposal.suggested_action||'未提供')}</p></div>`).join('')}</details>`:'';
    return `<article class="finding"><div class="finding-head"><span class="pill ${finding.status==='disputed'?'confirmed':'neutral'}">${esc(PANEL_STATUS[finding.status]||finding.status)}</span><span class="finding-id">${esc(finding.id)} · ${esc(finding.severity||'未分级')}</span></div><h3>${esc(finding.title)}</h3><p>${esc(finding.reason)}</p><div class="evidence-box"><div class="evidence-title">${finding.status==='span_unbound'?'模型提交的引文 · 未通过原文校验':'原文逐字证据'}</div><button class="anchor" data-panel-anchor="${esc(finding.paragraph_id)}">稿件 §${esc(finding.paragraph_id)} ↗</button><blockquote>${esc(finding.quote)}</blockquote><p class="action-note">建议：${esc(finding.suggested_action||'未提供')}</p></div>${proposalDetails}<p class="muted">支持角色：${esc((finding.supporting_roles||[]).map(id=>panelRoleLabel(names,id)).join('、')||'无')}；反对角色：${esc((finding.objecting_roles||[]).map(id=>panelRoleLabel(names,id)).join('、')||'无')}</p>${both.length?`<p class="muted">注意：${esc(both.map(id=>panelRoleLabel(names,id)).join('、'))} 同时出现在支持方与反对方（该角色对同一位置的不同措辞提出了异议）；此处原样保留，未做取舍。</p>`:''}</article>`;
  }).join(''):'<div class="empty"><span>◇</span><h3>本次没有通过逐字证据闸门的意见</h3><p>这不表示稿件没有问题；可查看下方被闸门拒收的原因码。</p></div>';
  $('panel-disagreements').innerHTML=disagreements.length?`<h3 class="group-heading">保留的分歧 <span>未做多数决合并</span></h3>`+disagreements.map(record=>`<article class="finding"><h3>${esc(record.title||record.finding_id)}</h3><p class="muted">支持角色：${esc((record.supporting_roles||[]).map(id=>panelRoleLabel(names,id)).join('、')||'无')}；反对角色：${esc((record.objecting_roles||[]).map(id=>panelRoleLabel(names,id)).join('、')||'无')}</p>${(record.arguments||[]).map(argument=>`<div class="assessment-note"><b>${esc(argument.side==='support'?'支持方':'反对方')} · ${esc(panelRoleLabel(names,argument.role))}${argument.verdict?' · '+esc(PANEL_VERDICT[argument.verdict]||argument.verdict):''}</b><p>${esc(argument.reason||'')}</p></div>`).join('')}<p class="muted">${esc(record.note||'分歧被原样保留；未做多数决合并。')}</p></article>`).join(''):'<p class="muted">本轮没有被保留的分歧。</p>';
  $('panel-rejected').innerHTML=rejected.length?`<h3 class="group-heading">被闸门拒收的意见 <span>原因码</span></h3><table><thead><tr><th>角色</th><th>原因码</th><th>说明</th></tr></thead><tbody>${rejected.map(item=>`<tr><td>${esc(panelRoleLabel(names,item.role))}</td><td>${esc(item.code||'未提供')}</td><td>${esc(item.reason||'')}</td></tr>`).join('')}</tbody></table>`:'';
  $('panel-findings').querySelectorAll('[data-panel-anchor]').forEach((button, index) => {
    const finding = findings[index], unbound = finding.status === 'span_unbound';
    bindEvidenceLink(button, 'panel-evidence-' + index, {
      paragraphId:finding.paragraph_id, quote:unbound ? undefined : finding.quote, originTab:'evidence',
      title:finding.title, location:unbound ? '所指段落 · 引文未绑定' : '评审团意见',
      returnLabel:'返回这条评审团意见 →',
    }, () => state.panel === result);
  });
}
async function pollPanelJob(generation,jobId) {
  if(generation!==state.generation||state.panelJob!==jobId)return;
  try {
    const job=await api('/api/jobs/'+encodeURIComponent(jobId));
    if(generation!==state.generation||state.panelJob!==jobId)return;
    if(job.state==='completed') {
      validatePanelDisplay(job.result);
      state.panel=job.result;state.panelBusy=false;state.panelJob=null;
      renderPanel();
      status('panel-status','评审团运行结束（'+job.result.status+'）。所有意见仍需人工复核；角色之间的一致不等于独立信源印证。');
      $('panel-resume-poll').hidden=true;updateControls();
    } else if(['failed','interrupted'].includes(job.state)) {
      state.panelBusy=false;state.panelJob=null;
      $('panel-count').textContent='任务失败 · 无新结果';
      $('panel-findings').innerHTML='<div class="empty"><h3>本次未生成可用结果</h3><p>请检查模型配置或网络后重试；失败不会自动重试。</p></div>';
      status('panel-status','评审团任务失败：'+(typeof job.error==='string'?job.error:display(job.error||'服务未返回原因'))+'。',true);
      updateControls();
    } else if(['queued','running'].includes(job.state)) {
      status('panel-status',job.recovery==='unavailable'?'任务仍在运行，但状态落盘失败；重启后不能恢复，请等待本次结果。':(job.state==='queued'?'任务已排队，等待模型服务…':'评审团正在审查当前材料…'));
      setTimeout(()=>pollPanelJob(generation,jobId),1000);
    } else throw new Error('未知任务状态，请重新查询。');
  } catch(error) {
    if(generation!==state.generation)return;
    if ([404, 410].includes(error.status)) {
      state.panelBusy=false;state.panelJob=null;
      status('panel-status','任务不存在或本地服务已重启，本次任务已中断，请重新发起。',true);
      $('panel-resume-poll').hidden=true;
    } else {
      status('panel-status','任务查询中断：'+error.message+' 已提交的任务可能仍在执行，请继续查询。',true);
      $('panel-resume-poll').hidden=false;
    }
    updateControls();
  }
}
$('run-panel').onclick=async()=>{
  if(state.modelStatusBusy||state.locked||state.panelBusy)return;
  if(!$('panel-consent').checked){status('panel-status','请先勾选同意发送当前稿件，再发起多角色评审。',true);$('panel-consent').focus();return;}
  if(!state.input||!state.model?.configured)return;
  const generation=state.generation;
  state.panelBusy=true;state.panel=null;updateControls();
  $('panel-count').textContent='等待本次结果';
  $('panel-status').textContent='正在提交多角色评审任务…';
  $('panel-consent').checked=false;
  $('panel-resume-poll').hidden=true;
  try {
    const job=await api('/api/expert-panel',{input:state.input,consent:true});
    if(generation!==state.generation)return;
    if(typeof job.job_id!=='string')throw new Error('服务没有返回任务编号。');
    state.panelJob=job.job_id;
    status('panel-status','任务已排队，等待模型服务…');
    await pollPanelJob(generation,job.job_id);
  } catch(error) {
    if(generation!==state.generation)return;
    state.panelBusy=false;
    $('panel-count').textContent='提交失败 · 无新结果';
    status('panel-status','评审团任务提交失败：'+error.message,true);updateControls();
  }
};
$('panel-resume-poll').onclick=()=>{
  if(state.panelJob){$('panel-resume-poll').hidden=true;pollPanelJob(state.generation,state.panelJob);}
};
const SAVED_PAGE_SIZE = 8;
const savedList = {items:[], page:0, request:0, error:'', epoch:0};

function savedRow(item, expandedId) {
  const title = esc(item.title || '未命名稿件'), id = esc(item.id), version = esc(item.version);
  const detailsId = 'saved-session-actions-' + id, expanded = item.id === expandedId;
  return `<div class="session-row" data-saved-id="${id}" role="listitem">
    <div class="saved-session-copy"><button type="button" class="saved-report-title" data-session-report="${id}" title="${title}" aria-label="预览《${title}》第 ${version} 版报告">${title}</button>
    <p>版本 ${version} · ${localTimeMarkup(item.saved_at)}</p></div>
    <div class="saved-session-actions"><button type="button" class="btn small" data-session="${id}">恢复会话</button>
    <button type="button" class="text-btn" data-session-more="${id}" aria-expanded="${expanded}" aria-controls="${detailsId}">更多</button></div>
    <div id="${detailsId}" class="saved-session-more" role="group" aria-label="此会话的更多操作" ${expanded ? '' : 'hidden'}>
      <a class="text-btn" data-session-open="${id}" target="_blank" rel="noopener" href="/?session=${encodeURIComponent(item.id)}">新标签页打开 ↗</a>
      <button type="button" class="text-btn" data-session-export="${id}">下载审计 JSON</button>
      <button type="button" class="text-btn" data-session-remove="${id}">移除本机保存</button>
    </div></div>`;
}

function renderSavedList(keepFocusedRecord = false, epoch = null) {
  const list = $('session-list'), total = savedList.items.length, search = $('session-search');
  const active = document.activeElement, focusedRow = active.closest('#session-list [data-saved-id]');
  const expandedId = list.querySelector('[data-session-more][aria-expanded="true"]')?.dataset.sessionMore;
  if (!total) search.value = '';
  const searchText = search.value;
  const query = searchText.trim().toLowerCase();
  const matching = savedList.items.filter(item => (item.title || '未命名稿件').toLowerCase().includes(query));
  const pages = Math.ceil(matching.length / SAVED_PAGE_SIZE);
  // Another tab can insert a record ahead of the one the reader is using.
  if (keepFocusedRecord && focusedRow && (epoch === null || epoch === savedList.epoch)) {
    const index = matching.findIndex(item => item.id === focusedRow.dataset.savedId);
    if (index >= 0) savedList.page = Math.floor(index / SAVED_PAGE_SIZE);
  }
  savedList.page = Math.max(0, Math.min(savedList.page, pages - 1));
  const start = savedList.page * SAVED_PAGE_SIZE, rows = matching.slice(start, start + SAVED_PAGE_SIZE);
  $('session-search-tools').hidden = !total;
  $('clear-session-search').hidden = !searchText;
  $('session-list-controls').hidden = !total;
  $('session-pagination').hidden = pages <= 1;
  $('session-prev').disabled = savedList.page === 0;
  $('session-next').disabled = savedList.page + 1 >= pages;
  const range = rows.length ? '第 ' + (start + 1) + '–' + (start + rows.length) + ' 条，' : '';
  $('session-range').textContent = !total ? '' : range + (query ? '匹配 ' + matching.length + ' 条 / 本机 ' + total + ' 条' : '共 ' + total + ' 条');
  const action = focusedRow && active.getAttributeNames().find(name => name.startsWith('data-session'));
  list.innerHTML = rows.length ? rows.map(item => savedRow(item, expandedId)).join('') : total
    ? '<p id="session-no-match" class="muted">没有匹配的稿件。</p>'
    : '<p class="muted">本机尚无已保存的会话。</p>';
  list.querySelectorAll('[data-session]').forEach(button => { button.disabled = Boolean(state.locked); });
  const pagerLostFocus = $('session-pagination').contains(active) && ($('session-pagination').hidden || active.disabled);
  const searchLostFocus = !total && $('session-search-tools').contains(active);
  if (focusedRow || searchLostFocus || pagerLostFocus) {
    const replacement = action && list.querySelector('[' + action + '="' + CSS.escape(focusedRow.dataset.savedId) + '"]');
    const otherPage = pagerLostFocus && pages > 1 && (active === $('session-prev') ? $('session-next') : $('session-prev'));
    const target = replacement || otherPage || (total ? search : $('refresh-sessions'));
    queueMicrotask(() => { if (target.isConnected && !target.disabled) target.focus({preventScroll:true}); });
  }
}

function closeSavedMenu(focus = false) {
  const button = $('session-list').querySelector('[data-session-more][aria-expanded="true"]');
  if (!button) return;
  button.setAttribute('aria-expanded', 'false');
  $(button.getAttribute('aria-controls')).hidden = true;
  if (focus) button.focus({preventScroll:true});
}

$('session-list').addEventListener('click', event => {
  const control = event.target.closest('button,a');
  if (!control || control.disabled) return;
  const row = control.closest('[data-saved-id]');
  if (!row) return;
  const id = row.dataset.savedId, action = control.dataset;
  if (action.sessionMore !== undefined) {
    const wasOpen = control.getAttribute('aria-expanded') === 'true';
    closeSavedMenu();
    if (!wasOpen) {
      control.setAttribute('aria-expanded', 'true');
      const menu = $(control.getAttribute('aria-controls'));
      menu.hidden = false; menu.scrollIntoView({block:'nearest', behavior:'auto'});
    }
    return;
  }
  if (action.sessionReport !== undefined) window.openSavedReportPreview(id, control);
  if (action.session !== undefined && !state.locked) restoreSession(id);
  if (action.sessionExport !== undefined) {
    closeSavedMenu(true); window.exportSavedAudit(id);
  }
  if (action.sessionRemove !== undefined) {
    const item = savedList.items.find(session => session.id === id);
    if (item) {
      const opener = row.querySelector('[data-session-more]');
      closeSavedMenu(true);
      window.requestSessionRemoval(item, opener);
    }
  }
});
$('session-list').addEventListener('keydown', event => {
  if (event.key === 'Escape' && $('session-list').querySelector('[data-session-more][aria-expanded="true"]')) {
    event.preventDefault(); closeSavedMenu(true);
  }
});
document.addEventListener('click', event => {
  if (!event.target.closest('[data-session-more], .saved-session-more')) closeSavedMenu();
});
$('session-list').addEventListener('focusout', event => {
  const row = event.target.closest('[data-saved-id]');
  if (row && event.relatedTarget && !row.contains(event.relatedTarget)) closeSavedMenu();
});
$('session-search').addEventListener('input', () => { savedList.epoch += 1; savedList.page = 0; renderSavedList(); });
$('clear-session-search').onclick = () => {
  $('session-search').value = ''; savedList.epoch += 1; savedList.page = 0;
  renderSavedList(); $('session-search').focus();
};
function changeSavedPage(step) {
  savedList.epoch += 1;
  savedList.page += step;
  renderSavedList();
}
$('session-prev').onclick = () => changeSavedPage(-1);
$('session-next').onclick = () => changeSavedPage(1);

async function loadSessions() {
  const request = ++savedList.request;
  const epoch = savedList.epoch;
  $('refresh-sessions').setAttribute('aria-disabled', 'true');
  $('session-list').setAttribute('aria-busy', 'true');
  try {
    const result = await api('/api/sessions');
    if (request !== savedList.request) return;
    if (!Array.isArray(result.sessions) || result.sessions.some(item => !item || typeof item.id !== 'string'
        || (item.title != null && typeof item.title !== 'string'))) throw new Error('会话列表格式无效。');
    savedList.items = result.sessions;
    if (savedList.error && $('session-status').textContent === savedList.error) status('session-status', '');
    savedList.error = '';
    renderSavedList(true, epoch);
  } catch (error) {
    if (request !== savedList.request) return;
    savedList.error = '读取会话失败：' + error.message;
    status('session-status', savedList.error, true);
  } finally {
    if (request === savedList.request) {
      $('session-list').removeAttribute('aria-busy');
      $('refresh-sessions').removeAttribute('aria-disabled');
    }
  }
}
$('refresh-sessions').onclick = () => {
  if (!$('refresh-sessions').hasAttribute('aria-disabled')) loadSessions();
};
$('save-session').onclick=async()=>{
  if(!state.review||state.dirty)return;
  busy(true);
  try {
    await saveWorkspaceSession();
    status('session-status','当前会话已保存到本机。');
    window.lunhengDossier?.load();
    await loadSessions();await loadRecentSession();toast('当前会话已保存');
  } catch(error){status('session-status','保存失败：'+error.message,true);}
  finally{busy(false);}
};
function validateSavedReview(review) {
  const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
  if(!object(review)||!Number.isInteger(review.version)||review.version<1||typeof review.input_hash!=='string'||!object(review.summary)||!Array.isArray(review.findings)||review.findings.some(item=>!object(item)))throw new Error('会话历史含无效规则审查，当前材料未改变。');
  if(['confirmed','unverified','resolved'].some(key=>!Number.isInteger(review.summary[key])||review.summary[key]<0))throw new Error('会话历史统计无效，当前材料未改变。');
  validateDisplayInput(review.input_snapshot);
  for(const key of ['roles','events'])if(review[key]!==undefined&&(!Array.isArray(review[key])||review[key].some(item=>!object(item))))throw new Error('会话历史记录结构无效，当前材料未改变。');
  for(const finding of review.findings)for(const key of ['anchors','evidence'])if(finding[key]!==undefined&&(!Array.isArray(finding[key])||finding[key].some(item=>!object(item))))throw new Error('会话历史证据结构无效，当前材料未改变。');
}
function applySavedSession(saved) {
    if(!saved||typeof saved!=='object'||Array.isArray(saved))throw new Error('会话结构无效，当前材料未改变。');
    const review=saved.review;
    validateSavedReview(review);
    const history=saved.history===undefined?[review]:saved.history;
    if(!Array.isArray(history)||!history.length)throw new Error('会话历史必须为非空审查数组，当前材料未改变。');
    history.forEach(validateSavedReview);
    const last=history[history.length-1];
    if(last.version!==review.version||last.input_hash!==review.input_hash||last.integrity?.chain_head!==review.integrity?.chain_head)throw new Error('会话历史末版与当前审查不一致，当前材料未改变。');
    if(saved.semantic)validateSemanticDisplay(saved.semantic);
    if(saved.reference_checks!==undefined&&(!Array.isArray(saved.reference_checks)||saved.reference_checks.some(check=>!check||typeof check!=='object'||Array.isArray(check))))throw new Error('会话中的引文记录无效，当前材料未改变。');
    validateTriage(saved.triage??[]);
    if(saved.provenance!==undefined&&saved.provenance!==null&&(typeof saved.provenance!=='object'||Array.isArray(saved.provenance)))throw new Error('会话来源记录无效，当前材料未改变。');
    for(const item of history)validateScopeDisplay(item.input_snapshot.review_scope);
    validateScopeDisplay(saved.provenance?.review_scope);
    if(saved.provenance?.media_type==='application/pdf'&&(!Number.isInteger(saved.provenance.page_count)||saved.provenance.page_count<1||saved.provenance.page_count>100))throw new Error('PDF 页数记录无效，当前材料未改变。');
    if(JSON.stringify(review.input_snapshot.review_scope)!==JSON.stringify(saved.provenance?.review_scope))throw new Error('PDF 材料范围与来源记录不一致，当前材料未改变。');
    if(saved.revision!==undefined&&saved.revision!==null&&(!saved.revision.baseline||typeof saved.revision.baseline!=='object'))throw new Error('修订基线无效，当前材料未改变。');
    if(saved.expert_panel!==undefined&&saved.expert_panel!==null)validatePanelDisplay(saved.expert_panel);
    const extractions=saved.claim_extractions===undefined?[]:saved.claim_extractions;
    const paragraphs=new Map((review.input_snapshot.manuscript.paragraphs||[]).map(p=>[p.id,p]));
    if(!Array.isArray(extractions)||extractions.some(item=>!item||
      !paragraphs.has(item.paragraph_id)||!validClaimResult(item,paragraphs.get(item.paragraph_id),review.input_hash))||
      new Set(extractions.map(item=>item.paragraph_id)).size!==extractions.length)throw new Error('数值主张摘录与当前审查材料不匹配。');
    // All fields consumed by renderers have passed validation. Commit once.
    const next=window.lunhengJSON.clone({semantic:saved.semantic||null,reference_checks:saved.reference_checks||[],triage:saved.triage||[],provenance:saved.provenance||null});
    invalidateEvidence();
    state.provenance=next.provenance;state.fullImport=null;
    state.input=window.lunhengJSON.clone(review.input_snapshot);
    state.history=history.slice(0,-1);state.revision=false;
    renderInput();renderMaterialIdentity();acceptReview(review);
    state.semantic=next.semantic;state.referenceChecks=next.reference_checks;state.triage=next.triage;
    state.panel=saved.expert_panel||null;
    restoreRevision(saved.revision);
    restoreClaimExtractions(extractions);
    renderTriageHistory();
    renderReferences();renderSemantic();renderPanel();restoreCounter(saved.counterevidence);
    if(state.semantic)status('semantic-status','已恢复保存时的模型候选，尚待人工复核；未发起新调用。');
    if(state.panel)status('panel-status','已恢复保存时的评审团记录；未发起新调用。');
    if(state.referenceChecks.length)status('reference-status','已恢复保存时的核验记录；未重新联网查询。');
    $('response').value='';
    status('revision-status', '已恢复保存时的审查材料，可继续补证复审。');
    status('import-status','已恢复本地会话，稿件与实验记录来自保存的输入快照。');
    updateControls();
}
async function restoreSession(id, openedFromLink = false) {
  const epoch = nextWorkspaceEpoch();
  busy(true);
  try {
    const saved=await api('/api/sessions/'+encodeURIComponent(id));
    if (epoch !== workspaceEpoch) return;
    applySavedSession(saved);
    const url = new URL(location.href);
    if (url.searchParams.has('example') || url.searchParams.has('session')) {
      url.searchParams.delete('example');
      url.searchParams.set('session', id);
      history.replaceState(null, '', url);
    }
    status('session-status','已恢复本地会话 · v'+saved.review.version+'。');
    toast(openedFromLink ? '已在本页打开保存的稿件' : '会话已恢复，可返回证据预审继续');
    window.lunhengNavigator?.recordArchive(id);
    if (openedFromLink) window.lunhengNavigator?.openArchiveTarget(id);
  } catch(error){
    if (epoch !== workspaceEpoch) return;
    if (openedFromLink) {
      await reset();
      if (error.status === 404 || error.status === 400) {
        const url = new URL(location.href);
        url.searchParams.delete('session');
        url.hash = 'history';
        history.replaceState(null, '', url);
      }
      showTab('history', {history:false});
    }
    status('session-status','恢复失败：'+error.message,true);
  }
  finally{if(epoch===workspaceEpoch)busy(false);}
}
function planImport(files) {
  const plan = {};
  for (const file of files) {
    const kind = /\.(docx|tex|md|txt|pdf|zip)$/i.test(file.name) ? 'document'
      : /\.csv$/i.test(file.name) ? 'csv' : /\.json$/i.test(file.name) ? 'json' : null;
    if (!kind) throw new Error('无法读取“' + file.name + '”。请选择 Word（.docx）、LaTeX 源文件/工程（.tex/.zip）、Markdown、TXT、PDF、实验 CSV 或审计 JSON。');
    if (plan[kind]) throw new Error('一次可加载一份稿件和一份实验 CSV，JSON 请单独导入。');
    plan[kind] = file;
  }
  if (plan.json && files.length > 1) throw new Error('请单独导入 JSON，以免覆盖同批的稿件或实验记录。');
  return plan;
}

async function readImportJson(file, source) {
  const limit = source === 'import' ? 2 : 5;
  if (file.size > limit * 1024 * 1024) throw new Error('JSON 文件不能超过 ' + limit + ' MiB。');
  const raw = await file.text();
  let value;
  try { value = lunhengJSON.parse(raw); } catch { throw new Error('“' + file.name + '”不是有效的 JSON，请检查文件内容。'); }
  const audit = source === 'import-audit' || (source !== 'import' && (Array.isArray(value?.reviews) || String(value?.format).startsWith('lunheng.audit.')));
  if (audit) {
    if (source === 'revision-files') throw new Error('此文件是审计包。请在“复审记录”恢复审计包，或在此选择改后的稿件。');
    if (state.semanticBusy || state.referenceBusy) throw new Error('请等当前证据核验结束，再恢复审计包。');
    // Preserve signed numbers such as 1.0. Re-serializing the parsed object can change their hashes.
    const saved = await api('/api/import-audit', '{"audit":' + raw + '}');
    applySavedSession(saved);
    status('session-status', '审计包已导入并通过校验，尚未保存到本机。点击“保存当前会话”可留存。');
    status('import-status', '已载入 ' + file.name + '，恢复 ' + state.history.length + ' 版审查记录。');
    return 'history';
  }
  if (file.size > 2 * 1024 * 1024) throw new Error('结构化稿件不能超过 2 MiB。');
  commitInput(value);
  status('import-status', '已载入 ' + file.name + '，共 ' + manuscriptCounts(value.manuscript) + '。');
  return 'review';
}

async function readManuscript(file) {
  if (file.size > 10 * 1024 * 1024) throw new Error('稿件不能超过 10 MiB。');
  const result = await api('/api/import', {filename: file.name, content_base64: await fileBase64(file)});
  validateDisplayInput(result.document);
  return result;
}

async function readExperiment(file) {
  if (file.size > 2 * 1024 * 1024) throw new Error('CSV 不能超过 2 MiB。');
  const result = await api('/api/experiment', {content: await file.text()});
  if (!Array.isArray(result.experiment?.train_ids) || !Array.isArray(result.experiment?.test_rows)) {
    throw new Error('服务返回的实验记录不完整。');
  }
  return result;
}

async function loadMaterials(plan, revising) {
  if (!plan.document && !state.input) throw new Error('请先载入稿件，或同时选择稿件与 CSV。');
  // Stage both reads. A failed CSV must never leave a new paper with the old experiment.
  const paper = plan.document ? await readManuscript(plan.document) : null;
  const csv = plan.csv ? await readExperiment(plan.csv) : null;
  const next = lunhengJSON.clone(paper ? paper.document : state.input);
  const previous = state.input?.experiment || {};
  const keptRows = revising && paper && !csv && (previous.train_ids?.length || previous.test_rows?.length);
  if (keptRows) {
    next.experiment.train_ids = lunhengJSON.clone(previous.train_ids || []);
    next.experiment.test_rows = lunhengJSON.clone(previous.test_rows || []);
  }
  if (csv) {
    next.experiment.train_ids = csv.experiment.train_ids;
    next.experiment.test_rows = csv.experiment.test_rows;
  }
  const provenanceChanged = paper && lunhengJSON.stringify(state.provenance) !== lunhengJSON.stringify(paper.provenance || null);
  commitInput(next);
  if (paper) {
    state.provenance = paper.provenance || null;
    if (provenanceChanged) { invalidateRevision(); invalidateCounter(); }
    state.fullImport = paper.provenance?.media_type === 'application/pdf' ? paper : null;
    if (state.fullImport) rememberOriginalPdf(plan.document, paper.provenance.sha256);
    state.revision = false;
    if (!revising) $('response').value = '';
    renderScope();
  }
  $('experiment-info').open = true;
  const names = [plan.document?.name, plan.csv?.name].filter(Boolean).join('、');
  const counts = [];
  if (paper) counts.push(manuscriptCounts(next.manuscript));
  if (csv) counts.push(csv.experiment.train_ids.length + ' 条训练记录', csv.experiment.test_rows.length + ' 条测试记录');
  if (keptRows) counts.push('沿用 ' + next.experiment.train_ids.length + ' 条训练记录、' + next.experiment.test_rows.length + ' 条测试记录');
  status('import-status', '已载入 ' + names + '。' + counts.join(' · ') + (paper && !csv && !keptRows ? '。实验记录待补。' : '。'));
  const warnings = [...(paper?.warnings || []), ...(csv?.warnings || [])]
    .filter(message => !((csv || keptRows) && typeof message === 'string' && message.startsWith('未导入实验数据')));
  const notes = $('import-notes');
  for (const message of warnings) {
    const item = document.createElement('li');
    item.textContent = typeof message === 'string' ? message : display(message);
    notes.querySelector('ul').append(item);
  }
  notes.hidden = !warnings.length;
  return 'review';
}

async function importFiles(files, source) {
  if (!files.length) return;
  if (state.locked) { toast('正在处理上一份材料，请稍后再导入。'); return; }
  const revising = source === 'revision-files';
  busy(true);
  let failure = source === 'import-audit' ? '审计导入失败' : '导入失败';
  try {
    if (revising && !state.review) throw new Error('请先核查当前稿件，再载入修订材料。');
    const plan = planImport(files);
    if (source === 'import-csv' && (!plan.csv || files.length !== 1)) throw new Error('请单独选择一份 .csv 实验记录。');
    if ((source === 'import' || source === 'import-audit') && !plan.json) throw new Error('请选择 .json 文件。');
    if (plan.csv && !plan.document) failure = 'CSV 导入失败';
    const progress = '正在读取 ' + files.map(file => file.name).join('、') + '…';
    status('import-status', progress);
    if (revising) status('revision-status', progress);
    const route = plan.json ? await readImportJson(plan.json, source) : await loadMaterials(plan, revising);
    if (revising) {
      state.revision = true;
      status('revision-status', $('import-message').textContent + '等待提交复审。');
    }
    if (source === 'drop' && $(route + '-tab').hidden) showTab(route);
    toast($('import-message').textContent);
  } catch (error) {
    const message = failure + '：' + error.message + (files.length > 1 ? ' 本批文件均未载入。' : '');
    status('import-status', message, true);
    if (revising) status('revision-status', message, true);
    if (source === 'import-audit') status('session-status', message, true);
    showError(new Error(message));
  } finally { busy(false); }
}

for (const id of ['import-document', 'import-csv', 'import', 'import-audit', 'revision-files']) {
  $(id).onchange = async event => {
    const input = event.target;
    try { await importFiles(Array.from(input.files), id); }
    finally { input.value = ''; }
  };
}

(function enableDrop() {
  const veil = document.createElement('div');
  veil.className = 'drop-veil';
  veil.hidden = true;
  veil.setAttribute('aria-hidden', 'true');
  veil.innerHTML = '<div class="drop-sheet"><p class="drop-title"></p><p class="drop-detail"></p></div>';
  document.body.append(veil);
  const carriesFiles = event => Array.from(event.dataTransfer?.types || []).includes('Files');
  const receiver = event => event.target?.closest?.('label')?.control;
  const revisionArea = event => Boolean(event.target?.closest?.('.rebuttal-panel'));
  let depth = 0;
  const clear = () => { depth = 0; veil.hidden = true; };
  window.addEventListener('dragenter', event => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    depth++;
    const target = receiver(event);
    veil.querySelector('.drop-title').textContent = state.locked || target?.disabled ? '当前正在处理材料'
      : target?.id === 'counter-full-file' ? '补充原始全文 PDF' : revisionArea(event) ? '松开以载入修订材料' : '松开以导入';
    veil.querySelector('.drop-detail').textContent = target?.id === 'counter-full-file'
      ? '本机核对原 PDF 与当前审查范围。' : revisionArea(event) ? '已填写的作者回应会随稿保留。'
      : '稿件可随附一份实验 CSV。材料或审计 JSON 请单独放入。';
    veil.hidden = false;
  });
  window.addEventListener('dragover', event => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = state.locked || receiver(event)?.disabled ? 'none' : 'copy';
  });
  window.addEventListener('dragleave', event => {
    if (!depth) return;
    depth--;
    if (!depth || (event.target === document.documentElement && !event.relatedTarget)) clear();
  });
  window.addEventListener('blur', clear);
  window.addEventListener('dragend', clear);
  window.addEventListener('drop', event => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    clear();
    const target = receiver(event);
    const files = Array.from(event.dataTransfer.files);
    if (target?.disabled) { toast('当前正在处理材料，请稍后再导入。'); return; }
    if (!files.length || Array.from(event.dataTransfer.items || []).some(item => item.webkitGetAsEntry?.()?.isDirectory)) {
      toast('请拖入文件。LaTeX 项目请选择主 .tex 文件。');
      return;
    }
    if (target?.id === 'counter-full-file') {
      if (files.length !== 1 || !/\.pdf$/i.test(files[0].name)) { toast('请单独放入当前审查对应的完整 PDF。'); return; }
      target.files = event.dataTransfer.files;
      void target.onchange({target});
      return;
    }
    const source = revisionArea(event) ? 'revision-files'
      : ['import-csv', 'import', 'import-audit'].includes(target?.id) ? target.id : 'drop';
    void importFiles(files, source);
  });
})();
loadModelStatus();

async function fetchLocalFile(path) {
  const response = await fetch(path);
  if (!response.ok) {
    const value = await response.json().catch(() => ({}));
    throw new Error(value.error || '无法读取本机文件。');
  }
  const filename = decodeURIComponent(response.headers.get('Content-Disposition').split("''").pop());
  const blob = await response.blob();
  return new File([blob], filename, {type:blob.type});
}

function fetchExampleFile(id) { return fetchLocalFile('/api/examples/' + id); }

async function openRequestedExample(id) {
  const resources = new Map([['latex','latex-original'], ['word','word-original'], ['qasper','qasper'], ['excerpt','claim-audit']]);
  busy(true);
  try {
    if (!resources.has(id)) throw new Error('这个稿例不存在。');
    const file = await fetchExampleFile(resources.get(id));
    if (id === 'excerpt') {
      await readImportJson(file, 'import-audit');
      if (!location.hash || location.hash === '#claim-extraction-panel') {
        showTab('evidence', {history:false});
        const panel = $('claim-extraction-panel');
        panel.tabIndex = -1;
        panel.focus({preventScroll:true});
        panel.scrollIntoView({block:'start'});
      }
    } else {
      await loadMaterials({document:file}, false);
      $('experiment-info').open = false;
    }
    manuscriptExample = {input:state.input, id};
    renderMaterialIdentity();
  } catch (error) {
    await reset();
    showError(new Error('稿例未载入。' + error.message + (state.input ? ' 当前显示默认示例。' : '')));
  } finally { busy(false); }
}

const entryQuery = new URLSearchParams(location.search);
const requestedExample = entryQuery.get('example');
if (entryQuery.has('session')) {
  document.addEventListener('DOMContentLoaded', () => restoreSession(entryQuery.get('session'), true), {once:true});
} else if (requestedExample) {
  document.addEventListener('DOMContentLoaded', () => openRequestedExample(requestedExample), {once:true});
} else {
  reset();
  const initialHash = location.hash.slice(1);
  const queryTab = entryQuery.get('tab');
  if (!initialHash) {
    const landing = ROUTES.includes(queryTab) ? queryTab : 'workspace-v3';
    history.replaceState(null, '', '#' + landing);
    showTab(landing, {history:false});
  } else if (ROUTES.includes(initialHash)) {
    showTab(initialHash, {history:false});
  }
}
window.lunhengApp = {showTab};
