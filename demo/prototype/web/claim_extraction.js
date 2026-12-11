'use strict';

const claimUI = {
  input: null, items: null, paragraphs: [], job: null, timer: null, serial: 0, querying: false, model: null,
};

const claimRejectionReasons = {
  invalid_candidate: '候选格式无效', quote_missing: '原段落中没有这句引文',
  quote_ambiguous: '引文在段落中出现多次', value_missing: '引文中没有这个数值',
  value_ambiguous: '数值在引文中出现多次', not_number: '数值格式无效', duplicate: '与已保留的候选重复',
};

function claimParagraphs() {
  const manuscript = state.input?.manuscript;
  const title = typeof manuscript?.title === 'string' ? manuscript.title.trim() : null;
  return (manuscript?.paragraphs || []).filter(p => typeof p.id === 'string' && p.id.trim()
    && Array.from(p.id).length <= 128 && typeof p.text === 'string' && p.text.trim() && Array.from(p.text).length <= 6000
    && !['title','heading','reference','code'].includes(p.kind)
    && p.text.trim() !== title && !/^ {0,3}#{1,6}[ \t]+\S.*$/.test(p.text.trimEnd()));
}

function selectedClaimParagraph() {
  return claimUI.paragraphs.find(p => p.id === $('claim-paragraph').value);
}

function renderClaimResults(paragraph) {
  const box = $('claim-results');
  box.replaceChildren();
  const record = state.claimExtractions.find(item => item.paragraph_id === paragraph?.id);
  const note = document.createElement('p'); note.className = 'claim-caption';
  if (!record) {
    note.textContent = paragraph ? '尚未提取此段。候选供人工核对，规则工单单独计算。' : '载入含正文的稿件后可选段摘录。';
    box.append(note); return;
  }
  note.textContent = record.model + ' · 保留 ' + record.claims.length + ' 条候选，' + record.rejected_count + ' 条未采用。';
  box.append(note);
  if (!record.claims.length) {
    const empty = document.createElement('p');
    empty.textContent = record.rejected_count ? '这次提出的数值均未通过原文校验。' : '模型本次没有提出数值候选。';
    box.append(empty);
  }
  record.claims.forEach((claim, index) => {
    const row = document.createElement('article'); row.className = 'claim-candidate';
    const quote = document.createElement('blockquote');
    const chars = Array.from(claim.quote), offset = claim.value_start - claim.start;
    const value = document.createElement('strong'); value.textContent = claim.value_text;
    quote.append(chars.slice(0, offset).join(''), value, chars.slice(claim.value_end - claim.start).join(''));
    const link = document.createElement('button'); link.type = 'button'; link.className = 'text-btn';
    link.dataset.claimAnchor = String(index); link.textContent = '定位原稿';
    link.setAttribute('aria-label', '在原稿中定位 ' + claim.value_text + '，第 ' + (index + 1) + ' 条候选');
    link.onclick = () => window.navigateEvidenceSource({paragraphId:paragraph.id, start:claim.value_start,
      end:claim.value_end, quote:claim.value_text, origin:link, originTab:'evidence',
      title:'数值主张摘录 · ' + claim.value_text, returnLabel:'返回本段摘录 →',
      isCurrent:() => state.claimExtractions.includes(record) && selectedClaimParagraph()?.id === paragraph.id,
      resolveOrigin:() => $('claim-results').querySelector('[data-claim-anchor="' + index + '"]')});
    row.append(quote, link); box.append(row);
  });
  if (record.rejected_count) {
    const details = document.createElement('details'), title = document.createElement('summary'), list = document.createElement('ul');
    title.textContent = '查看 ' + record.rejected_count + ' 条未采用原因';
    for (const item of record.rejected) {
      const line = document.createElement('li');
      const proposed = record.proposals?.[item.index - 1]?.value_text;
      const parts = ['第 ' + item.index + ' 条'];
      if (typeof proposed === 'string' && proposed) parts.push(proposed);
      parts.push(claimRejectionReasons[item.reason] || item.reason);
      line.textContent = parts.join(' · ');
      list.append(line);
    }
    details.append(title, list); box.append(details);
  }
}

function renderClaimSelection() {
  const paragraph = selectedClaimParagraph();
  $('claim-preview').textContent = paragraph ? paragraph.text : '当前稿件里没有可发送的段落。请选择 6000 字以内的正文、图注或表格。';
  renderClaimResults(paragraph);
}

function renderClaimControls() {
  const inputChanged = claimUI.input !== state.input;
  if (inputChanged || claimUI.items !== state.claimExtractions) {
    claimUI.input = state.input; claimUI.items = state.claimExtractions;
    const select = $('claim-paragraph'), selectedId = select.value;
    if (inputChanged) { claimUI.paragraphs = claimParagraphs(); $('claim-consent').checked = false; }
    const totals = new Map(state.claimExtractions.map(item => [item.paragraph_id, item.claims.length]));
    select.replaceChildren();
    for (const paragraph of claimUI.paragraphs) {
      const preview = Array.from(paragraph.text.trim().replace(/\s+/g, ' '));
      const snippet = preview.slice(0, 34).join('') + (preview.length > 34 ? '…' : '');
      const count = totals.has(paragraph.id) ? '（' + totals.get(paragraph.id) + ' 条候选）' : '';
      select.add(new Option('§' + paragraph.id + count + '　' + snippet, paragraph.id));
    }
    if (!inputChanged && claimUI.paragraphs.some(p => p.id === selectedId)) select.value = selectedId;
    else if (state.claimExtractions.length && totals.has(state.claimExtractions[0].paragraph_id)) select.value = state.claimExtractions[0].paragraph_id;
    else if (claimUI.paragraphs.length) select.value = (claimUI.paragraphs.find(p => /[0-9]/.test(p.text)) || claimUI.paragraphs[0]).id;
    if (!claimUI.paragraphs.length) select.add(new Option('暂无可选段落', ''));
    $('claim-tally').textContent = totals.size ? '已提取 ' + totals.size + ' 段' : '';
    renderClaimSelection();
  }
  const target = state.model?.configured ? [state.model.provider, state.model.model, state.model.base_url].filter(Boolean).join(' · ') : '';
  if (claimUI.model !== target) { claimUI.model = target; $('claim-consent').checked = false; }
  $('claim-consent-copy').textContent = target
    ? '我同意将所选段落的编号与以上原文发送至 ' + target + '。本次调用一次。'
    : '请先配置模型，再确认发送所选段落。';
  const unavailable = !claimUI.paragraphs.length || state.locked || state.modelStatusBusy || Boolean(claimUI.job);
  $('claim-paragraph').disabled = !claimUI.paragraphs.length || Boolean(claimUI.job) || state.locked;
  $('claim-consent').disabled = Boolean(unavailable || !target);
  $('run-claim-extraction').disabled = Boolean(unavailable || !target || !$('claim-consent').checked);
  $('resume-claim-poll').disabled = claimUI.querying;
}

function cancelClaimExtraction(message = '') {
  claimUI.serial++;
  clearTimeout(claimUI.timer);
  claimUI.job = null; claimUI.querying = false;
  $('resume-claim-poll').hidden = true; $('claim-consent').checked = false;
  status('claim-status', message);
}

function restoreClaimExtractions(items = []) {
  cancelClaimExtraction();
  state.claimExtractions = lunhengJSON.clone(items);
  renderClaimControls();
  if (items.length && !items.some(item => item.paragraph_id === $('claim-paragraph').value)) {
    $('claim-paragraph').value = items[0].paragraph_id;
    renderClaimSelection();
  }
}

function claimFailure(paragraph, message) {
  const saved = state.claimExtractions.some(item => item.paragraph_id === paragraph.id);
  status('claim-status', message + (saved ? ' 本段上次成功提取的结果已保留。' : ''), true);
}

function validClaimResult(result, paragraph, expectedInputHash) {
  if (!result || result.schema_version !== 'lunheng.claim-extraction.v1' || result.status !== 'completed'
      || result.paragraph_id !== paragraph.id || typeof result.model !== 'string' || !result.model.trim()
      || !/^[a-f\d]{64}$/.test(result.input_hash) || !/^[a-f\d]{64}$/.test(result.result_hash)
      || (expectedInputHash && result.input_hash !== expectedInputHash)
      || !Array.isArray(result.claims) || !Array.isArray(result.rejected) || result.rejected_count !== result.rejected.length) return false;
  const text = Array.from(paragraph.text);
  return result.claims.every(c => c && [c.start, c.end, c.value_start, c.value_end].every(Number.isInteger)
    && 0 <= c.start && c.start <= c.value_start && c.value_start < c.value_end && c.value_end <= c.end && c.end <= text.length
    && text.slice(c.start, c.end).join('') === c.quote && text.slice(c.value_start, c.value_end).join('') === c.value_text)
    && result.rejected.every(r => r && Number.isInteger(r.index) && r.index > 0 && typeof r.reason === 'string');
}

async function pollClaimJob() {
  const job = claimUI.job;
  if (!job?.id || claimUI.querying) return;
  claimUI.querying = true; $('resume-claim-poll').hidden = true;
  try {
    const reply = await api('/api/jobs/' + encodeURIComponent(job.id));
    if (claimUI.job !== job || job.generation !== state.generation) return;
    if (['running','queued'].includes(reply.state)) {
      status('claim-status', reply.state === 'queued' ? '§' + job.paragraph.id + ' 已排队。' : '模型正在读取 §' + job.paragraph.id + '。');
      claimUI.timer = setTimeout(pollClaimJob, 1000);
      return;
    }
    if (['failed', 'interrupted'].includes(reply.state)) {
      const reason = typeof reply.error === 'string' ? reply.error : reply.error?.message || '服务未返回原因。';
      claimUI.job = null; claimFailure(job.paragraph, '提取失败：' + reason); return;
    }
    if (reply.state !== 'completed') throw new Error('未识别的任务状态。');
    claimUI.job = null;
    if (!validClaimResult(reply.result, job.paragraph, !state.dirty && state.review?.input_hash)) {
      claimFailure(job.paragraph, '返回结果未通过段落与引文位置校验。'); return;
    }
    const items = state.claimExtractions.slice();
    const index = items.findIndex(item => item.paragraph_id === job.paragraph.id);
    if (index < 0) items.push(reply.result); else items[index] = reply.result;
    state.claimExtractions = items;
    status('claim-status', '§' + job.paragraph.id + ' 提取完成。保留 ' + reply.result.claims.length + ' 条候选，' + reply.result.rejected_count + ' 条未采用。');
  } catch (error) {
    if (claimUI.job !== job || job.generation !== state.generation) return;
    if ([404, 410].includes(error.status)) {
      claimUI.job = null;
      claimFailure(job.paragraph, '任务不存在或本地服务已重启，本次任务已中断，请重新发起。');
    } else {
      status('claim-status', '查询中断：' + error.message + ' 可继续查询同一任务。', true);
      $('resume-claim-poll').hidden = false;
    }
  } finally {
    if (job.serial === claimUI.serial) { claimUI.querying = false; renderClaimControls(); }
  }
}

$('run-claim-extraction').onclick = async () => {
  const paragraph = selectedClaimParagraph();
  if (!paragraph || $('run-claim-extraction').disabled || !$('claim-consent').checked || claimUI.job) return;
  const job = {paragraph, serial:++claimUI.serial, generation:state.generation, id:null};
  claimUI.job = job;
  $('claim-consent').checked = false; renderClaimControls();
  status('claim-status', '正在提交 §' + paragraph.id + '…');
  try {
    const reply = await api('/api/claim-extraction', {input:state.input, paragraph_id:paragraph.id, consent:true});
    if (claimUI.job !== job || job.generation !== state.generation) return;
    if (typeof reply.job_id !== 'string' || !reply.job_id) throw new Error('服务未返回任务编号。');
    job.id = reply.job_id;
    await pollClaimJob();
  } catch (error) {
    if (claimUI.job !== job || job.generation !== state.generation) return;
    claimUI.job = null; claimFailure(job.paragraph, '提交未取得任务结果：' + error.message); renderClaimControls();
  }
};
$('claim-paragraph').onchange = () => {
  $('claim-consent').checked = false;
  status('claim-status', '');
  renderClaimSelection(); renderClaimControls();
};
$('claim-consent').onchange = renderClaimControls;
$('resume-claim-poll').onclick = pollClaimJob;
window.addEventListener('lunheng:state', renderClaimControls);
renderClaimControls();
