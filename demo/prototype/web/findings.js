'use strict';

const FINDING_LABELS = {all: '全部', confirmed: '已确认', unverified: '待核实', resolved: '已解决'};

function findingRole(finding) {
  if (finding.role) return finding.role;
  const prefix = String(finding.id || '').split('.')[0];
  return prefix === 'ledger' ? 'ledger' : prefix;
}

function findingMatchesLocation(finding, location) {
  if (location === 'all') return true;
  return (finding.anchors || []).some(anchor => {
    const ref = String(anchor.ref || '');
    if (location === 'reference') return anchor.kind === 'reference' || ref.startsWith('R');
    if (location === 'data') return ref.startsWith('experiment.') || anchor.kind === 'data';
    return anchor.kind === 'paragraph' || anchor.kind === 'span' || anchor.kind === 'cell' ||
      anchor.kind === 'manuscript' || Boolean(anchor.paragraph_id);
  });
}

function findingTriageValue(id) {
  return $(id)?.value || 'all';
}

function renderFindingControls() {
  const current = Boolean(state.review && !state.dirty);
  const all = current ? state.review.findings : [];
  document.querySelectorAll('[data-filter]').forEach(button => {
    const status = button.dataset.filter;
    const count = current ? (status === 'all' ? all.length : all.filter(item => item.status === status).length) : '—';
    button.innerHTML = `${FINDING_LABELS[status]} <span class="filter-count">${count}</span>`;
    button.setAttribute('aria-pressed', String(status === state.filter));
    button.disabled = !current || Boolean(state.locked);
  });
  ['finding-severity','finding-role','finding-location','finding-sort'].forEach(id => {
    if ($(id)) $(id).disabled = !current || Boolean(state.locked);
  });
}

// Manuscripts and references each own their IDs. Imported paragraphs may even
// be named "manuscript" or "experiment.test_rows"; keep the existing source links
// for ordinary paragraph IDs while reserving those four built-in blocks.
const FIXED_SOURCE_IDS = new Set(['manuscript', 'experiment.reported_accuracy', 'experiment.train_ids', 'experiment.test_rows']);
function paragraphSourceId(ref) {
  return (FIXED_SOURCE_IDS.has(ref) ? 'source-paragraph:' : 'src-') + ref;
}
function paragraphSourceTarget(ref) {
  return $(paragraphSourceId(ref));
}
function paragraphAnchorRef(anchor) {
  if (['span','cell'].includes(anchor.kind)) return anchor.paragraph_id === anchor.ref ? anchor.ref : null;
  return anchor.kind === 'paragraph' ? anchor.ref : null;
}
function findingSourceTarget(anchor) {
  const ref = anchor.ref;
  const paragraph = paragraphAnchorRef(anchor);
  if (paragraph !== null) return paragraphSourceTarget(paragraph);
  if (anchor.kind === 'reference') return $('source-reference:' + ref);
  if (anchor.kind === 'manuscript' && ref === 'manuscript') return $('src-manuscript');
  if ((anchor.kind === 'data' && ref === 'experiment.sites') ||
      (anchor.kind === 'manuscript' && ref === 'manuscript.claim_scope')) {
    return $('src-experiment.reported_accuracy');
  }
  if ((['data', 'table'].includes(anchor.kind) && ref === 'experiment.train_ids') ||
      (anchor.kind === 'table' && ['experiment.reported_accuracy', 'experiment.test_rows'].includes(ref))) {
    return $('src-' + ref);
  }
  return null;
}

let findingHighlightTimer;
function emphasizeSourceBlock(target) {
  clearTimeout(findingHighlightTimer);
  document.querySelectorAll('.source-block.highlight').forEach(item => item.classList.remove('highlight'));
  target.classList.add('highlight');
  findingHighlightTimer = setTimeout(() => target.classList.remove('highlight'), 3000);
}
function focusFindingSource(target, fallback = target) {
  emphasizeSourceBlock(target);
  // A table or a whole PDF page can be taller than the pane: bring the marked characters, not the block's middle, into view.
  const marked = target.querySelector('mark.evidence-span') || fallback;
  marked.scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center'});
  target.tabIndex = -1;
  target.focus({preventScroll: true});
}

// Search is a view of immutable rule results; it never changes counts or audit data.
function renderFindings() {
  renderFindingControls();
  if (state.dirty) { renderPending(); return; }
  const all = state.review?.findings || [];
  const query = $('finding-search').value.trim().toLocaleLowerCase();
  const severity = findingTriageValue('finding-severity');
  const role = findingTriageValue('finding-role');
  const location = findingTriageValue('finding-location');
  const selected = all.filter(finding => {
    if (state.filter !== 'all' && finding.status !== state.filter) return false;
    if (severity !== 'all' && finding.severity !== severity) return false;
    if (role !== 'all' && findingRole(finding) !== role) return false;
    if (!findingMatchesLocation(finding, location)) return false;
    const refs = new Set((finding.anchors || []).map(paragraphAnchorRef));
    const source = (state.input?.manuscript?.paragraphs || []).filter(p => refs.has(p.id)).map(p => p.text);
    const text = [finding.id, finding.title, finding.detail, finding.action, finding.resolution,
      ...source,
      ...(finding.evidence || []).map(e => `${e.label} ${display(e.value)}`),
      ...(finding.anchors || []).map(a => `${a.ref} ${a.label || ''}`)].join(' ').toLocaleLowerCase();
    return !query || text.includes(query);
  });
  const sort = findingTriageValue('finding-sort');
  const severityOrder = {high: 0, medium: 1, low: 2};
  const statusOrder = {confirmed: 0, unverified: 1, resolved: 2, clear: 3};
  selected.sort((a, b) => {
    if (sort === 'location') return String(a.anchors?.[0]?.ref || '￿').localeCompare(String(b.anchors?.[0]?.ref || '￿'), 'zh-CN');
    if (sort === 'status') return (statusOrder[a.status] ?? 9) - (statusOrder[b.status] ?? 9);
    return (severityOrder[a.severity] ?? 9) - (severityOrder[b.severity] ?? 9) || (statusOrder[a.status] ?? 9) - (statusOrder[b.status] ?? 9);
  });
  $('clear-finding-search').hidden = !query;
  $('finding-search-status').textContent = state.review ? `显示 ${selected.length} / ${all.length} 条` : '';
  if (!selected.length) {
    const filtered = Boolean(query || state.filter !== 'all' || severity !== 'all' || role !== 'all' || location !== 'all');
    $('findings').innerHTML = `<div class="empty"><h3>${filtered ? '当前筛选下没有匹配工单' : '本次规则核查未生成工单'}</h3><p>${filtered ? '可以调整关键词或问题状态。原核查记录仍保留。' : '当前规则未发现问题，不代表研究结论或数据真实性已获验证。'}</p>${filtered && all.length ? '<button id="reset-finding-filters" class="btn small">清除筛选，查看全部工单</button>' : ''}</div>`;
    const reset = $('reset-finding-filters');
    if (reset) reset.onclick = () => {
      setFilter('all');
      $('finding-search').value = '';
      ['finding-severity','finding-role','finding-location'].forEach(id => { $(id).value = 'all'; });
      renderFindings();
      $('finding-search').focus();
    };
    return;
  }
  $('findings').innerHTML = selected.map((f, index) => `
    <article class="finding" data-finding="${esc(f.id)}">
      <div class="finding-head"><div class="finding-head-left"><span class="pill ${esc(f.status)}">${esc(FINDING_LABELS[f.status] || f.status)}</span><span class="finding-id">${esc(f.id)} · ${esc(({high:'高', medium:'中', low:'低'})[f.severity] || '未标注')}优先级</span></div><div class="finding-quick-actions"><button type="button" class="finding-ai-btn" data-investigate-finding="${esc(f.id)}" title="交给 openJiuwen ReAct 调查员深挖原文与修订建议">⚡ AI 调查</button><button type="button" class="finding-exp-btn" data-exp-finding="${esc(f.id)}" title="将此工单的语境或误报特征沉淀到经验记忆库">沉淀经验</button></div></div>
      <h3>${esc(f.title)}</h3>${f.status === 'resolved'
        ? `<p class="finding-resolution">${esc(f.resolution || '保留此前已解决状态，请查看历史复核记录。')}</p>`
        : `<p>${esc(f.detail)}</p>`}
      <details ${index === 0 && f.status !== 'resolved' ? 'open' : ''}><summary><svg class="icon chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5.5l6.5 6.5L9 18.5"/></svg>${f.status === 'resolved' ? '查看原始意见与历史依据' : '查看定位与证据'}</summary><div class="evidence-box">
        ${f.status === 'resolved' ? `<p class="historical-evidence-note">下方证据与建议为原始记录；定位按钮打开当前材料，内容可能已修订。</p><p>${esc(f.detail)}</p>` : ''}
        ${(f.anchors || []).map((a, i) => `<button class="anchor" data-anchor="${esc(a.ref)}" data-anchor-index="${i}">${esc(a.label || a.ref)}</button>`).join('')}
        ${(f.evidence || []).map(e => `<p><b>${esc(e.label)}</b> ${esc(display(e.value))}</p>`).join('')}
        <p class="action-note">${f.status === 'resolved' ? '原始建议' : '下一步'}：${esc(f.action)}</p>
      </div></details>
    </article>`).join('');
  const visibleById = new Map(selected.map(finding => [finding.id, finding]));
  $('findings').querySelectorAll('[data-investigate-finding]').forEach(button => {
    button.onclick = () => {
      const finding = visibleById.get(button.dataset.investigateFinding);
      if (finding && window.lunhengInvestigator) window.lunhengInvestigator.investigateFinding(finding);
    };
  });
  $('findings').querySelectorAll('[data-exp-finding]').forEach(button => {
    button.onclick = () => {
      const finding = visibleById.get(button.dataset.expFinding);
      if (finding && window.lunhengExperience) window.lunhengExperience.prefillFromFinding(finding);
    };
  });
  $('findings').querySelectorAll('[data-anchor]').forEach(button => {
    button.onclick = () => {
      const ref = button.dataset.anchor;
      const findingId = button.closest('[data-finding]').dataset.finding;
      const anchorIndex = Number(button.dataset.anchorIndex);
      const anchor = visibleById.get(findingId)?.anchors?.[anchorIndex];
      if (!anchor || anchor.ref !== ref) { toast('当前材料中未找到此证据位置：' + ref + '。请核对原始记录或复审记录。'); return; }
      if (!findingSourceTarget(anchor)) toast('当前材料中未找到此证据位置：' + ref + '。请核对原始记录或复审记录。');
      window.dispatchEvent(new CustomEvent('lunheng:source', {detail: {
        findingId, ref, anchorIndex,
      }}));
    };
  });
}
