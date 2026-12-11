'use strict';

// Presentation-only coordinator. All reviews and downloads use existing API handlers.
(() => {
  const routes = new Set(window.lunhengRoutes || []);
  const steps = ['input', 'review', 'evidence', 'rebuttal', 'report'];
  let action = 'review';
  let proofKey = null;
  let proofView = null;
  let sourceContext = null;
  const sourceTrail = document.createElement('div');
  sourceTrail.id = 'source-evidence-context';
  sourceTrail.className = 'source-evidence-context';
  sourceTrail.hidden = true;
  sourceTrail.innerHTML = `<div class="source-context-copy" role="status" aria-atomic="true">
    <div class="source-context-line"><span id="source-evidence-position" hidden></span><span class="source-context-location"></span>
      <a id="source-original-page" data-original-page="" hidden></a></div>
    <p class="source-context-title"></p><p class="source-context-note" hidden></p></div>
    <div class="source-context-actions"><div id="source-evidence-steps" role="group" aria-label="浏览本工单依据" hidden>
      <button id="source-evidence-prev" type="button" class="text-btn">上一处</button>
      <button id="source-evidence-next" type="button" class="text-btn">下一处</button></div>
    <button id="return-to-finding" type="button" class="text-btn">返回这条工单 →</button></div>`;
  $('source-content').before(sourceTrail);

  function sourceIsCurrent() {
    if (!sourceContext) return false;
    if (sourceContext.origin) return state.input === sourceContext.input && state.generation === sourceContext.generation
      && (!sourceContext.isCurrent || sourceContext.isCurrent());
    return !state.dirty && Boolean(state.review) && state.review === sourceContext.review;
  }

  function updateSourceControls(blocked) {
    $('return-to-finding').disabled = Boolean(blocked);
    const ctx = sourceContext;
    $('source-evidence-prev').disabled = Boolean(blocked || !ctx?.findingId || ctx.index === 0);
    $('source-evidence-next').disabled = Boolean(blocked || !ctx?.findingId || ctx.index + 1 >= ctx.count);
  }

  function showSourceTrail(context, location, title, note, back) {
    sourceContext = {...context, review:state.review};
    sourceTrail.dataset.mode = context.findingId ? 'finding' : 'source';
    sourceTrail.classList.toggle('source-context-unmatched', Boolean(context.unmatched));
    const paragraph = context.paragraphId && state.input?.manuscript?.paragraphs?.find(p => p.id === context.paragraphId);
    const wordLocation = wordSourceLocation(paragraph, context.start, context.end);
    sourceTrail.querySelector('.source-context-location').textContent =
      wordLocation && !location?.includes(wordLocation) ? [location, wordLocation].filter(Boolean).join(' · ') : location;
    const originalLink = $('source-original-page');
    const page = state.provenance?.media_type === 'application/pdf' ? paragraph?.page : null;
    originalLink.dataset.originalPage = page || '';
    originalLink.textContent = page ? '原 PDF 第 ' + page + ' 页 ↗' : '';
    updateOriginalPageLink(originalLink);
    sourceTrail.querySelector('.source-context-title').textContent = title;
    const caution = sourceTrail.querySelector('.source-context-note');
    caution.textContent = note; caution.hidden = !note;
    const index = $('source-evidence-position');
    index.textContent = context.findingId ? '第 ' + (context.index + 1) + ' / ' + context.count + ' 处' : '';
    index.hidden = !context.findingId; $('source-evidence-steps').hidden = !context.findingId;
    $('return-to-finding').textContent = back;
    sourceTrail.hidden = false; updateSourceControls(state.locked);
  }

  function revealFinding(id) {
    let finding = [...$('findings').querySelectorAll('[data-finding]')].find(item => item.dataset.finding === id);
    if (!finding) {
      setFilter('all');
      $('finding-search').value = id;
      renderFindings();
      finding = [...$('findings').querySelectorAll('[data-finding]')].find(item => item.dataset.finding === id);
    }
    if (!finding) return;
    focusArea('.review-panel', '#findings');
    finding.querySelector('details').open = true;
    finding.tabIndex = -1;
    finding.focus({preventScroll: true});
    finding.scrollIntoView({block: 'center', behavior: 'auto'});
  }

  // A ledger anchor quotes the exact characters it read. Mark them inside the
  // paragraph block, but only after the quote matches the text on screen.
  function highlightSpan(anchor) {
    document.querySelectorAll('#source-content .claim-original-text').forEach(node => node.remove());
    document.querySelectorAll('#source-content mark.evidence-span').forEach(mark => mark.replaceWith(document.createTextNode(mark.textContent)));
    document.querySelectorAll('#source-content .evidence-cell').forEach(item => item.classList.remove('evidence-cell'));
    if (anchor?.kind !== 'span' || !Number.isInteger(anchor.start) || !Number.isInteger(anchor.end)) return;
    const block = paragraphSourceTarget(anchor.paragraph_id);
    if (!block) return;
    // A table cell knows where its text sits in the paragraph; mark inside the cell that holds the quote.
    const cell = [...block.querySelectorAll('.source-table [data-start]')].find(item =>
      Number(item.dataset.start) <= anchor.start && anchor.end <= Number(item.dataset.end) && !item.classList.contains('carried'));
    const host = cell || block.querySelector('p, h3');
    if (!host) return;
    const offset = cell ? Number(cell.dataset.start) : 0;
    // Offsets count characters the way the backend does, not UTF-16 code units.
    const characters = Array.from(host.textContent);
    const start = anchor.start - offset, end = anchor.end - offset;
    if (start < 0 || end <= start || end > characters.length || characters.slice(start, end).join('') !== anchor.quote) return;
    const mark = document.createElement('mark');
    mark.className = 'evidence-span';
    mark.textContent = anchor.quote;
    host.replaceChildren(document.createTextNode(characters.slice(0, start).join('')),
      mark, document.createTextNode(characters.slice(end).join('')));
    cell?.classList.add('evidence-cell');
    return mark;
  }

  function checkedSpan(text, start, end, quote) {
    return Number.isInteger(start) && Number.isInteger(end) && start >= 0 && end <= text.length && start < end
      && text.slice(start, end).join('') === quote;
  }

  function markSource(anchor, text, block) {
    let mark = highlightSpan(anchor);
    if (!mark) {
      // A typeset table can omit delimiters and repeated headings. Show the exact source string in that block.
      const raw = document.createElement('details');
      raw.className = 'claim-original-text'; raw.open = true;
      const summary = document.createElement('summary'); summary.textContent = '段落原始文本';
      const body = document.createElement('p');
      mark = document.createElement('mark'); mark.className = 'evidence-span'; mark.textContent = anchor.quote;
      body.append(text.slice(0, anchor.start).join(''), mark, text.slice(anchor.end).join(''));
      raw.append(summary, body); block.append(raw);
    }
    return mark;
  }

  function focusSource(target) {
    target.tabIndex = -1;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'center', behavior:'auto'});
  }

  function locateSpan(anchor) {
    const paragraph = state.input?.manuscript?.paragraphs?.find(p => p.id === anchor.paragraph_id);
    const block = paragraph && paragraphSourceTarget(paragraph.id);
    const text = Array.from(paragraph?.text || '');
    if (!block || !checkedSpan(text, anchor.start, anchor.end, anchor.quote)) {
      toast('当前稿件中没有匹配的原文位置。'); return;
    }
    sourceContext = null; sourceTrail.hidden = true;
    showTab('review');
    const mark = markSource(anchor, text, block);
    focusSource(mark);
    return mark;
  }

  function readFindingAnchor(finding, index) {
    if (!finding || !state.review || state.dirty || state.locked) return;
    const anchors = finding?.anchors || [];
    const anchor = anchors[index];
    if (!anchor) return;
    const target = findingSourceTarget(anchor);
    const historic = finding.status === 'resolved';
    let note = historic ? '此工单保留历史依据，旁边显示当前材料。' : '';
    highlightSpan(null);
    if (!target) note = '当前稿件没有这处位置。可继续查看其他依据。';
    else if (anchor.kind === 'span') {
      const paragraph = state.input?.manuscript?.paragraphs?.find(p => p.id === anchor.paragraph_id);
      const text = Array.from(paragraph?.text || '');
      const matches = checkedSpan(text, anchor.start, anchor.end, anchor.quote);
      const sameContext = !historic || !anchor.context_quote || checkedSpan(text, anchor.context_start, anchor.context_end, anchor.context_quote);
      if (matches && sameContext) {
        markSource(anchor, text, target);
        if (historic) note = '历史引文在当前稿件的此处仍能逐字对应。';
      } else {
        note = historic ? '历史引文或附近文字已变化，仅定位到当前段落。' : '引文未能按记录位置匹配，仅定位到当前段落。';
      }
    }
    const unmatched = !target || anchor.kind === 'span' && !target.querySelector('mark.evidence-span');
    showSourceTrail({findingId:finding.id, index, count:anchors.length, unmatched, paragraphId:paragraphAnchorRef(anchor),
      start:unmatched ? null : anchor.start, end:unmatched ? null : anchor.end},
      anchor.source_path ? `${anchor.source_path} · LaTeX 第 ${anchor.source_line_start === anchor.source_line_end ? anchor.source_line_start : anchor.source_line_start + '–' + anchor.source_line_end} 行` : anchor.label || anchor.ref,
      finding.title, note, '返回这条工单 →');
    if (target) focusFindingSource(target, target.querySelector('.ref') || target);
    else focusSource($('source-evidence-position'));
  }

  window.addEventListener('lunheng:source', event => {
    const finding = state.review?.findings.find(item => item.id === event.detail.findingId);
    const index = event.detail.anchorIndex;
    if (Number.isInteger(index) && finding?.anchors?.[index]?.ref === event.detail.ref) readFindingAnchor(finding, index);
  });
  function stepSource(direction) {
    if (!sourceIsCurrent() || !sourceContext.findingId || state.locked) return;
    const finding = state.review.findings.find(item => item.id === sourceContext.findingId);
    readFindingAnchor(finding, sourceContext.index + direction);
  }
  $('source-evidence-prev').onclick = () => stepSource(-1);
  $('source-evidence-next').onclick = () => stepSource(1);

  window.navigateEvidenceSource = options => {
    const {paragraphId, quote, origin, originTab, title, location, returnLabel, resolveOrigin, isCurrent} = options;
    if (!origin || !routes.has(originTab)) return false;
    const context = {input:state.input, generation:state.generation, origin, originTab, resolveOrigin, isCurrent, paragraphId};
    if (options.fieldAnchor) {
      const target = findingSourceTarget(options.fieldAnchor);
      if (!target) return false;
      showTab('review');
      highlightSpan(null);
      showSourceTrail(context, location, title, '', returnLabel);
      focusFindingSource(target, target.querySelector('.ref') || target);
      return true;
    }
    const paragraph = state.input?.manuscript?.paragraphs?.find(p => p.id === paragraphId);
    const block = paragraph && paragraphSourceTarget(paragraph.id);
    if (!block) return false;
    const text = Array.from(paragraph.text);
    let {start, end} = options;
    let note = '';
    if (typeof quote === 'string' && quote.trim()) {
      if (start == null && end == null) {
        const first = paragraph.text.indexOf(quote);
        if (first === -1) note = '这段文字未找到该引文，仅定位到段落。';
        else if (paragraph.text.indexOf(quote, first + 1) !== -1) note = '引文在本段出现多次，仅定位到段落。';
        else { start = Array.from(paragraph.text.slice(0, first)).length; end = start + Array.from(quote).length; }
      } else if (!checkedSpan(text, start, end, quote)) note = '记录位置与当前引文不符，仅定位到段落。';
    } else note = '此处仅定位到当前段落。';
    showTab('review');
    highlightSpan(null);
    const mark = !note && markSource({kind:'span', paragraph_id:paragraphId, start, end, quote}, text, block);
    showSourceTrail({...context, unmatched:Boolean(note), start:note ? null : start, end:note ? null : end}, [location, '§' + paragraphId].filter(Boolean).join(' · '),
      title || '查看原文', note, returnLabel || '返回来源 →');
    emphasizeSourceBlock(block);
    if (mark) focusSource(mark);
    else {
      block.tabIndex = -1; block.focus({preventScroll:true});
      (block.querySelector('.ref') || block).scrollIntoView({block:'center', behavior:'auto'});
    }
    return true;
  };
  $('return-to-finding').onclick = () => {
    if (!sourceIsCurrent()) return;
    if (sourceContext.origin) {
      const {origin, originTab, resolveOrigin} = sourceContext;
      sourceContext = null; sourceTrail.hidden = true;
      showTab(originTab);
      const button = resolveOrigin ? resolveOrigin() : origin;
      if (button?.isConnected && !button.disabled) {
        button.focus({preventScroll:true}); button.scrollIntoView({block:'center', behavior:'auto'});
      }
      return;
    }
    if (sourceContext.changeButton) {
      const button = sourceContext.changeButton;
      sourceContext = null; sourceTrail.hidden = true;
      if (button.isConnected) {
        $('proof-details').open = true;
        button.focus({preventScroll:true});
        button.scrollIntoView({block:'center', behavior:'auto'});
      }
      return;
    }
    revealFinding(sourceContext.findingId);
  };

  function changeNote(message) {
    const note = document.createElement('p');
    note.className = 'proof-change-note';
    note.textContent = message;
    return note;
  }

  function compareSide(point, side, version, changes, location) {
    const figure = document.createElement('figure');
    figure.dataset.changeSide = side;
    const caption = document.createElement('figcaption');
    caption.textContent = (side === 'before' ? '原稿' : '修订稿') + ' · v' + version;
    if (location) {
      const source = document.createElement('small'); source.textContent = location; caption.append(source);
    }
    const text = Array.from(point.text), quote = document.createElement('blockquote');
    let cursor = 0;
    for (const change of changes) {
      const start = change[side + '_start'], end = change[side + '_end'];
      if (!Number.isInteger(start) || !Number.isInteger(end) || start < cursor || end < start || end > text.length) {
        throw new Error('变更位置超出引文范围。');
      }
      quote.append(text.slice(cursor, start).join(''));
      if (end > start) {
        const mark = document.createElement(side === 'before' ? 'del' : 'ins');
        const changed = text.slice(start, end).join('');
        const core = changed.trim() || changed;
        const at = changed.indexOf(core);
        mark.textContent = core;
        quote.append(changed.slice(0, at), mark, changed.slice(at + core.length));
      }
      cursor = end;
    }
    quote.append(text.slice(cursor).join(''));
    figure.append(caption, quote);
    return figure;
  }

  function locateChange(point, changes, button, title) {
    if (state.locked || state.dirty || state.review !== proofView?.review || button.disabled) return;
    let target;
    if (point.kind === 'paragraph' || point.kind === 'table') {
      const paragraph = state.input?.manuscript?.paragraphs?.find(p => p.id === point.ref);
      const text = Array.from(paragraph?.text || '');
      if (!paragraph || !Number.isInteger(point.start) || !Number.isInteger(point.end) || point.start < 0 ||
          point.end > text.length || text.slice(point.start, point.end).join('') !== point.text) {
        toast('当前修订稿中未找到这段引文。'); return;
      }
      const added = changes.find(c => c.after_end > c.after_start);
      let start = point.kind === 'paragraph' && added ? point.start + added.after_start : point.start;
      let end = point.kind === 'paragraph' && added ? point.start + added.after_end : point.end;
      if (point.kind === 'paragraph' && added && text.slice(start, end).join('').trim()) {
        while (!text[start].trim()) start++;
        while (!text[end - 1].trim()) end--;
      }
      target = locateSpan({kind:'span', ref:point.ref, paragraph_id:point.ref, start, end,
        quote:text.slice(start, end).join('')});
    } else {
      if (point.kind === 'reference') target = findingSourceTarget({kind:'reference', ref:point.ref});
      if (point.kind === 'field') {
        const ref = point.ref === 'experiment.reported_accuracy_decimals' ? 'experiment.reported_accuracy' : point.ref;
        const kind = ref === 'manuscript.claim_scope' ? 'manuscript'
          : ['experiment.reported_accuracy', 'experiment.test_rows'].includes(ref) ? 'table' : 'data';
        target = findingSourceTarget({kind, ref});
        const fieldLabel = {'experiment.reported_accuracy':'报告准确率', 'manuscript.claim_scope':'主张范围', 'experiment.sites':'来源站点'}[ref];
        if (target && fieldLabel) {
          target = [...target.querySelectorAll('tr')].find(row => row.cells[0]?.textContent === fieldLabel) || target;
        }
      }
      if (target) {
        showTab('review');
        highlightSpan(null);
        target.tabIndex = -1;
        target.focus({preventScroll:true}); target.scrollIntoView({block:'center', behavior:'auto'});
      }
    }
    if (!target) { toast('当前修订稿中没有对应位置。'); return; }
    showSourceTrail({changeButton:button, paragraphId:['paragraph','table'].includes(point.kind) ? point.ref : null, start:point.start, end:point.end},
      '修订稿 · ' + (point.location || point.ref), title, '', '返回这处对照 →');
  }

  function renderComparison(item, view) {
    const fragment = document.createDocumentFragment();
    let changed = 0, incomplete = 0, unchanged = 0;
    for (const evidence of item.evidence) {
      if (evidence.status === 'unchanged') { unchanged++; continue; }
      if (evidence.status !== 'changed') { incomplete++; continue; }
      const {before, after, changes} = evidence;
      if (typeof before?.text !== 'string' || typeof after?.text !== 'string' || !Array.isArray(changes)) {
        throw new Error('两版引文不完整。');
      }
      const pair = document.createElement('section');
      pair.className = 'proof-change-pair';
      const title = document.createElement('h4');
      const label = (evidence.label || '').replace(/ · “[^”]+”$/, '');
      title.textContent = label || after.location || after.ref;
      title.title = [evidence.label, before.location].filter(Boolean).join(' · ');
      const commonLocation = before.location && before.location === after.location;
      if (commonLocation && before.location !== evidence.label) {
        const parts = before.location.split(' · ');
        const remaining = parts.filter(part => !label.includes(part) && !(parts.length > 1 && part === before.ref));
        if (remaining.length) {
          const source = document.createElement('small'); source.textContent = remaining.join(' · '); title.append(source);
        }
      }
      const grid = document.createElement('div'); grid.className = 'proof-change-sides';
      const old = compareSide(before, 'before', view.previous.version, changes, !commonLocation && before.location);
      const revised = compareSide(after, 'after', view.review.version, changes, !commonLocation && after.location);
      const link = document.createElement('button'); link.type = 'button'; link.className = 'text-btn';
      link.disabled = Boolean(view.blocked);
      link.dataset.changeLocate = item.id;
      link.textContent = after.kind === 'field' ? '定位修订记录 ↗' : after.kind === 'table' ? '定位修订单元格 ↗' : '定位修订原文 ↗';
      link.setAttribute('aria-label', link.textContent.replace(' ↗', '') + '，' + (after.location || label));
      link.title = after.location || after.ref;
      link.onclick = () => locateChange(after, changes, link, item.title);
      revised.append(link); grid.append(old, revised); pair.append(title, grid);
      const shared = Array.isArray(evidence.shared_with)
        ? view.review.findings.filter(f => f.id !== item.id && evidence.shared_with.includes(f.id)) : [];
      if (shared.length) {
        const note = changeNote('同一处改动也见于');
        for (const [index, peer] of shared.entries()) {
          const link = document.createElement('button');
          link.type = 'button'; link.className = 'proof-related'; link.dataset.relatedClosure = peer.id;
          link.textContent = peer.title;
          if (index) note.append('、');
          note.append(link);
        }
        pair.append(note);
      }
      fragment.append(pair);
      changed++;
    }
    if (changed && unchanged === 1 && !incomplete) {
      const reference = item.evidence.find(e => e.status === 'unchanged');
      if (['paragraph', 'table'].includes(reference.after.kind)) {
        fragment.append(changeNote('两版相同的参照：' + reference.label + '。'));
      }
    }
    if (incomplete) {
      fragment.append(changeNote('有 ' + incomplete + ' 处依据未能在两版中一一定位。'));
    } else if (!changed) {
      fragment.append(changeNote(unchanged ? '已定位的依据在两版中一致。' : '这项工单缺少可对照的依据。'));
    }
    return fragment;
  }

  async function loadProofChanges() {
    const view = proofView;
    if (!view || view.phase !== 'ready' || !view.closed.size || !$('proof-details').open || state.locked || state.dirty) return;
    const status = $('proof-change-status'), retry = $('proof-change-retry');
    retry.hidden = true;
    if (!view.previous) {
      view.phase = 'missing';
      status.textContent = '本记录缺少直接前版，无法显示两版改动。';
      return;
    }
    view.phase = 'loading'; status.textContent = '正在本机核对两版依据…';
    try {
      const result = await api('/api/recheck-changes', {review:view.review, history:[view.previous]});
      if (view !== proofView || state.dirty || view.review !== state.review) return;
      const matches = (stamp, review) => stamp?.version === review.version && stamp.input_hash === review.input_hash &&
        stamp.chain_head === review.integrity?.chain_head;
      if (result.status !== 'available' || !matches(result.before, view.previous) || !matches(result.after, view.review)
          || !Array.isArray(result.items) || result.items.length !== view.closed.size) throw new Error();
      const cards = new Map([...$('proof-items').querySelectorAll('[data-proof-change-id]')].map(card => [card.dataset.proofChangeId, card]));
      const prepared = new Map();
      for (const item of result.items) {
        if (!cards.has(item.id) || prepared.has(item.id) || !Array.isArray(item.evidence)) throw new Error();
        prepared.set(item.id, renderComparison(item, view));
      }
      for (const [id, note] of prepared) {
        const card = cards.get(id), body = card.querySelector('.proof-comparison');
        body.replaceChildren(note); body.hidden = false; card.classList.add('has-proof-comparison');
      }
      view.phase = 'done'; status.textContent = '';
    } catch {
      if (view !== proofView || state.dirty || view.review !== state.review) return;
      view.phase = 'failed'; status.textContent = '本次未能读取两版对照。'; retry.hidden = false;
    }
  }

  $('proof-details').addEventListener('toggle', loadProofChanges);
  $('proof-change-retry').onclick = () => {
    if (proofView?.phase === 'failed') { proofView.phase = 'ready'; loadProofChanges(); }
  };


  function renderProof(blocked) {
    const review = state.review;
    const panel = $('review-proof');
    panel.hidden = !review;
    if (!review) { proofKey = null; proofView = null; return; }
    panel.setAttribute('aria-busy', String(Boolean(state.locked)));
    $('proof-details').hidden = Boolean(state.dirty);
    $('proof-version').textContent = state.dirty ? '材料待核查' : `材料版本 v${review.version}`;
    if (state.dirty) {
      proofKey = null; proofView = null;
      $('proof-summary').textContent = '材料已更新 · 等待复核';
      $('proof-method').textContent = '上一版的结论不适用于新材料。提交回应并复核后，再查看哪些问题有了新的证据。';
      return;
    }
    const reply = review.rebuttal;
    const roles = review.roles || [];
    const changedRoles = new Set(reply?.changed_roles || []);
    const roleNames = roles.filter(role => changedRoles.has(role.id)).map(role => role.name || role.id);
    const remaining = (review.summary?.confirmed || 0) + (review.summary?.unverified || 0);
    $('proof-summary').textContent = reply
      ? `本轮新增关闭 ${reply.closed_ids?.length || 0} 项 · 仍有 ${remaining} 项需处理`
      : `本轮核查记录 · ${review.findings.length} 张可定位工单`;
    $('proof-method').textContent = reply
      ? `${reply.changed ? '材料已变化' : '材料未变化'}。${roleNames.length ? `重新检查：${roleNames.join('、')}。` : '本轮沿用已有检查结果。'}${roles.length > roleNames.length && roleNames.length ? `另 ${roles.length - roleNames.length} 类检查沿用未变化的记录。` : ''}作者说明已留存，不能单独作为关闭依据。`
      : `${roles.length} 类检查已完成，结果来自本机对材料的确定性核对。展开工单记录，再回到原文与实验记录查看依据。`;
    const key = review.integrity?.result_hash || JSON.stringify(review);
    const previousHash = review.events?.at(-1)?.previous_hash;
    const previous = reply && state.history.find(item => item.version === review.version - 1
      && previousHash && item.integrity?.chain_head === previousHash);
    if (proofKey !== key || proofView?.review !== review || proofView?.previous !== previous) {
      proofKey = key;
      if (sourceContext?.changeButton) { sourceContext = null; sourceTrail.hidden = true; }
      const prior = new Map((previous?.findings || []).map(item => [item.id, item]));
      const labels = {confirmed: '已确认', unverified: '待核实', resolved: '已解决'};
      const closed = new Set(reply?.closed_ids || []);
      proofView = {review, previous, closed, phase:'ready'};
      $('proof-change-status').textContent = ''; $('proof-change-retry').hidden = true;
      const justClosed = review.findings.filter(item => closed.has(item.id));
      const commonResolution = justClosed.length > 1 && justClosed[0].resolution &&
        justClosed.every(item => item.resolution === justClosed[0].resolution) ? justClosed[0].resolution : '';
      const ordered = justClosed.length ? [...justClosed, ...review.findings.filter(item => !closed.has(item.id))] : review.findings;
      $('proof-items').innerHTML = ordered.map(item => {
        const old = prior.get(item.id);
        const transition = old ? `${labels[old.status] || old.status} → ${labels[item.status] || item.status}`
          : labels[item.status] || item.status;
        const fresh = closed.has(item.id);
        const note = item.status === 'resolved' ? item.resolution || '保留此前已解决状态，请查看历史复核记录。' : item.action;
        return `<article class="proof-item"${fresh ? ' data-proof-change-id="' + esc(item.id) + '"' : ''}>
          <div class="proof-copy"><div class="proof-item-heading"><span class="pill ${esc(item.status)} proof-transition">${esc(transition)}</span>${fresh ? '<span class="proof-new">本轮新增关闭</span>' : ''}</div><h3>${esc(item.title)}</h3>
          ${fresh && commonResolution ? '' : '<p>' + esc(note) + '</p>'}</div>
          ${fresh ? '<div class="proof-comparison" hidden></div>' : ''}
          <button class="text-btn" data-proof-finding="${esc(item.id)}" aria-label="查看${esc(item.title)}的工单依据">${item.status === 'resolved' ? '查看工单与历史依据' : '查看工单依据'} →</button></article>`;
      }).join('') || '<p class="proof-empty">本次检查未生成工单。这仅表示当前规则未发现问题，不代表研究结论已获验证。</p>';
      if (commonResolution) {
        const note = changeNote(commonResolution); note.classList.add('proof-common-resolution'); $('proof-items').append(note);
      }
      $('proof-binding').textContent = `本轮材料校验值：${review.input_hash || '未提供'}。用于核对材料与记录的一致性，不是第三方存证。`;
      $('proof-details').open = Boolean(reply);
    }
    proofView.blocked = Boolean(blocked);
    panel.querySelectorAll('[data-proof-finding], [data-change-locate]').forEach(button => { button.disabled = Boolean(blocked); });
    loadProofChanges();
  }

  $('proof-items').addEventListener('click', event => {
    const related = event.target.closest('[data-related-closure]');
    if (related) {
      const card = $('proof-items').querySelector(`[data-proof-change-id="${CSS.escape(related.dataset.relatedClosure)}"]`);
      const heading = card?.querySelector('h3');
      if (heading) {
        heading.tabIndex = -1;
        heading.focus({preventScroll:true});
        card.scrollIntoView({block:'start', behavior:'auto'});
      }
      return;
    }
    const button = event.target.closest('[data-proof-finding]');
    if (!button || button.disabled || state.dirty) return;
    setFilter('all');
    $('finding-search').value = button.dataset.proofFinding;
    renderFindings();
    revealFinding(button.dataset.proofFinding);
  });

  function focusArea(selector, focusSelector) {
    showTab('review');
    const area = document.querySelector(selector);
    const target = document.querySelector(focusSelector || selector);
    if (!area || !target) return;
    if (!target.matches('button, input, textarea, summary')) target.tabIndex = -1;
    target.focus({preventScroll: true});
    area.scrollIntoView({block: 'center', behavior: 'auto'});
  }

  // ---- The review's own art: the balance, the pulse of the numbers, the seal ----
  const balance = document.querySelector('.balance');
  const SVG = 'http://www.w3.org/2000/svg';
  const seen = {result: null, head: null};

  function setPan(name, x, y, blocks) {
    const pan = balance.querySelector('.' + name);
    pan.style.setProperty('--x', x.toFixed(1) + 'px');
    pan.style.setProperty('--y', y.toFixed(1) + 'px');
    pan.querySelector('.pan').classList.toggle('empty', blocks.length === 0);
    const holder = pan.querySelector('.weights');
    holder.replaceChildren();
    blocks.forEach((kind, index) => {
      const mass = document.createElementNS(SVG, 'use');
      mass.setAttribute('href', '#balance-mass');
      mass.setAttribute('class', 'weight ' + kind);
      mass.setAttribute('x', String((index - (blocks.length - 1) / 2) * 10));
      mass.setAttribute('y', String(58 + (index % 2)));
      holder.append(mass);
    });
  }

  // A beam balance: evidence sinks under each confirmed issue, the claim recovers under each
  // resolved one. It only restates the counts printed below it, never adds a judgement.
  function renderBalance() {
    const review = state.review && !state.dirty ? state.review : null;
    const count = name => Number(review?.summary?.[name]) || 0;
    const confirmed = count('confirmed'), unverified = count('unverified'), resolved = count('resolved');
    const tilt = -Math.max(-9, Math.min(9, 2.4 * (confirmed - resolved)));
    const angle = tilt * Math.PI / 180;
    const left = [...Array(Math.min(confirmed, 3)).fill('confirmed'), ...Array(unverified ? Math.min(unverified, 2) : 0).fill('unverified')];
    const right = Array(Math.min(resolved, 4)).fill('resolved');
    balance.style.setProperty('--tilt', tilt + 'deg');
    setPan('pan-left', 130 - 86 * Math.cos(angle), 30 - 86 * Math.sin(angle), left);
    setPan('pan-right', 130 + 86 * Math.cos(angle), 30 + 86 * Math.sin(angle), right);
    balance.querySelector('title').textContent = review
      ? `天平示意：已确认 ${confirmed} 项，待核实 ${unverified} 项，已解决 ${resolved} 项`
      : '天平示意：尚未核查';
  }

  function pulseNumbers() {
    const head = state.review?.integrity?.result_hash || null;
    const changed = Boolean(head) && head !== seen.result;
    seen.result = head;
    if (!changed) return;
    document.querySelectorAll('.stats strong').forEach(node => {
      node.classList.remove('flash');
      void node.offsetWidth;
      node.classList.add('flash');
    });
  }

  // The seal appears only after the browser has recomputed every link of the record chain.
  async function renderSeal() {
    const seal = $('chain-seal');
    if (!seal) return;
    const review = !state.dirty && state.review;
    const head = review?.integrity?.chain_head;
    if (seal.review !== review) seal.hidden = true;
    seal.review = review;
    seal.dataset.head = head || '';
    if (!head) { seal.hidden = true; return; }
    await window.lunhengIntegrity?.settle();
    if (state.review !== review || state.dirty) return;
    const verdict = window.lunhengIntegrity?.status(review) || 'unknown';
    const detail = window.lunhengIntegrity?.detail(review);
    seal.hidden = verdict === 'unknown';
    if (verdict === 'unknown') return;
    seal.classList.toggle('broken', verdict === 'broken');
    [...'校验一致'].forEach((letter, index) => { seal.children[index].textContent = verdict === 'broken' ? [...'校验不符'][index] : letter; });
    seal.setAttribute('aria-label', verdict === 'broken' ? '浏览器重算记录链，与记录中的哈希不一致'
      : `浏览器已重算记录链（${detail.events} 个事件），结果一致`);
    seal.title = verdict === 'broken'
      ? `浏览器逐环重算后与记录不符：${detail.reason}。这份记录在生成后被改动过，或不是由本机服务生成。`
      : `浏览器按 SHA-256 逐环重算了这份记录的 ${detail.events} 个事件，与记录中的哈希一致。这只说明记录内部一致，不是第三方存证，也不证明材料真实。`;
    if (head !== seen.head) {
      seen.head = head;
      seal.style.animation = 'none';
      void seal.offsetWidth;
      seal.style.animation = '';
    }
  }

  function renderReviewArt() {
    if (balance) renderBalance();
    pulseNumbers();
    renderSeal();
  }

  // ---- Resizable columns ----
  const splitter = $('pane-splitter');
  const grid = document.querySelector('.work-grid');
  const SHARE = {min: 30, max: 70, rest: 46, key: 'lunheng.sourceShare'};
  const share = () => Number(splitter.getAttribute('aria-valuenow'));

  function setShare(percent) {
    const value = Math.max(SHARE.min, Math.min(SHARE.max, percent));
    grid.style.setProperty('--source-share', value + 'fr');
    grid.style.setProperty('--tickets-share', (100 - value) + 'fr');
    splitter.setAttribute('aria-valuenow', String(Math.round(value)));
    try { sessionStorage.setItem(SHARE.key, String(value)); } catch { /* storage may be unavailable */ }
  }

  if (splitter) {
    let saved;
    try { saved = Number(sessionStorage.getItem(SHARE.key)); } catch { /* use the default split */ }
    setShare(saved >= SHARE.min && saved <= SHARE.max ? saved : SHARE.rest);
    splitter.addEventListener('pointerdown', event => {
      if (event.button !== 0 || splitter.hasAttribute('data-dragging')) return;
      const left = grid.getBoundingClientRect().left, width = grid.getBoundingClientRect().width;
      splitter.setAttribute('data-dragging', 'true');
      grid.classList.add('dragging');
      splitter.setPointerCapture(event.pointerId);
      const move = moved => {
        if (moved.pointerId === event.pointerId) setShare((moved.clientX - left) / width * 100);
      };
      move(event);
      splitter.addEventListener('pointermove', move);
      // Pointer capture ends on release and cancellation, including OS-level touch interruptions.
      splitter.addEventListener('lostpointercapture', () => {
        splitter.removeEventListener('pointermove', move);
        splitter.removeAttribute('data-dragging');
        grid.classList.remove('dragging');
      }, {once: true});
    });
    splitter.addEventListener('dblclick', () => setShare(SHARE.rest));
    splitter.addEventListener('keydown', event => {
      const step = {ArrowLeft: -3, ArrowRight: 3, Home: SHARE.min - share(), End: SHARE.max - share()}[event.key];
      if (step === undefined) return;
      event.preventDefault();
      setShare(share() + step);
    });
  }

  // ---- Keyboard through the tickets ----
  // J and K move between tickets, Enter opens or closes the one in hand, L locates it in the manuscript.
  document.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    if (event.target.closest?.('input, textarea, select, [contenteditable="true"]')) return;
    if ($('review-tab').hidden || !state.review || state.dirty) return;
    const key = event.key.toLowerCase();
    if (!['j', 'k', 'l', 'enter'].includes(key)) return;
    const tickets = [...$('findings').querySelectorAll('[data-finding]')];
    if (!tickets.length) return;
    const held = document.activeElement?.closest?.('[data-finding]');
    const at = held ? tickets.indexOf(held) : key === 'k' ? tickets.length : -1;
    if (key === 'enter' || key === 'l') {
      if (!held || document.activeElement !== held && key === 'enter') return;
      const details = held.querySelector('details');
      if (key === 'enter') { details.open = !details.open; event.preventDefault(); return; }
      details.open = true;
      held.querySelector('button.anchor')?.click();
      return;
    }
    const next = tickets[key === 'j' ? Math.min(tickets.length - 1, at + 1) : Math.max(0, at - 1)];
    if (!next || next === held) return;
    event.preventDefault();
    next.setAttribute('tabindex', '-1');
    next.focus({preventScroll: true});
    next.scrollIntoView({block: 'nearest', behavior: 'auto'});
  });

  function firstTableConflict() {
    if (state.dirty) return null;
    const conflicts = state.review?.findings.filter(item => item.status === 'confirmed' && item.id.startsWith('ledger.table_conflict.'));
    if (revisionExamples[activeExample()]) {
      return conflicts?.find(item => item.id === 'ledger.table_conflict.accuracy.test.xnet');
    }
    return conflicts?.[0];
  }

  function renderGuide() {
    const input = state.input;
    const review = state.review;
    const summary = review?.summary || {};
    const blocked = !input || state.locked || state.semanticBusy || state.referenceBusy || state.panelBusy || authorFlow.busy;
    const current = Boolean(review && !state.dirty);
    renderFindingControls();
    if (sourceContext && !sourceIsCurrent()) {
      sourceContext = null;
      sourceTrail.hidden = true;
      highlightSpan(null);
    }
    updateSourceControls(blocked);
    document.querySelector('.stats').hidden = !review;
    const repeated = current && Boolean(review.rebuttal);
    const noFindings = current && review.findings.length === 0;
    const example = activeExample();
    const publicLedger = example === 'qasper' && current && review.roles.some(role => role.id === 'ledger');
    const tableFinding = firstTableConflict();
    action = state.dirty ? 'rebuttal' : repeated || (noFindings && !publicLedger) ? 'report' : current ? 'evidence' : 'review';
    const labels = {review: '开始本机核查', evidence: '定位问题与证据', rebuttal: '提交回应并复核', report: '下载作者报告'};
    if (publicLedger) labels.evidence = '打开数值底稿';
    if (tableFinding) labels.evidence = '核对正文与表格';
    $('guide-primary').textContent = state.locked ? '正在处理材料…' : labels[action];
    $('guide-primary').disabled = Boolean(blocked);
    const material = {latex:'合成 LaTeX 稿例', 'latex-revised':'合成 LaTeX 修订稿',
      word:'合成 Word 稿例', 'word-revised':'合成 Word 修订稿', qasper:'QASPER 公开论文'}[example]
      || (state.provenance?.media_type === 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' ? 'Word 稿件' : '');
    $('guide-material').textContent = input
      ? `${material || (input.synthetic ? '合成示例' : '当前稿件')} · ${manuscriptCounts(input.manuscript)} · ${input.experiment?.test_rows?.length || 0} 条测试记录`
      : '正在载入材料';
    $('review-title').textContent = input?.manuscript?.title || '当前稿件';
    let title = '待核查。';
    let detail = input?.synthetic ? '可以先核查这份示例，也可以导入自己的稿件。' : '核对稿件中的数值、实验记录与引文。';
    const pair = revisionExamples[example];
    if (pair) detail = '从摘要里的测试准确率开始，核对表 ' + pair.table + ' 的原始数字。';
    if (example === 'qasper') detail = '核查后打开数值底稿，查看摘要里的问题数和论文数。';
    if (state.dirty) {
      title = '修订稿待复核。';
      detail = '请填写本次修改，再核对受影响的工单。';
    } else if (repeated) {
      title = summary.confirmed > 0 ? `复核后仍有 ${summary.confirmed} 项已确认问题。`
        : summary.unverified > 0 ? `复核完成，仍有 ${summary.unverified} 项待核实。` : '本轮工单已全部处理。';
      detail = `本版已解决 ${summary.resolved || 0} 项。作者报告内附回应和复核依据。`;
    } else if (current) {
      title = '核查完成。';
      detail = noFindings ? '本次规则检查没有生成工单，可下载报告。'
        : `已确认 ${summary.confirmed || 0} 项，待核实 ${summary.unverified || 0} 项。打开工单查看依据。`;
      if (publicLedger) detail = '在数值底稿的“待辨认”中，点数字可回到 PDF 的对应页。';
      if (tableFinding) detail = pair
        ? '摘要与表 ' + pair.table + ' 的测试准确率不同。核对原文后，可在“修订复核”载入配套修订稿。'
        : '表格与正文的数值不同。打开工单，逐处核对两份原文依据。';
    }
    $('guide-title').textContent = title;
    $('guide-detail').textContent = detail;
    for (const step of steps) {
      const button = $('step-' + step);
      button.classList.toggle('current', action === step);
      if (action === step) button.setAttribute('aria-current', 'step');
      else button.removeAttribute('aria-current');
      button.disabled = Boolean(blocked || (step === 'report' && !current) || (['rebuttal', 'evidence'].includes(step) && !review));
    }
    $('finding-search').disabled = !current;
    if (state.dirty) $('finding-search-status').textContent = '等待复核';
    renderProof(blocked);
    renderReviewArt();
  }

  $('guide-primary').onclick = () => {
    if ($('guide-primary').disabled) return;
    if (action === 'review') $('run-review').click();
    else if (action === 'report') $('author-report').click();
    else if (action === 'rebuttal') {
      if (!$('response').value.trim()) focusArea('.rebuttal-panel', '#response');
      $('rerun').click();
    } else if (activeExample() === 'qasper' && !$('numeric-evidence').hidden) {
      const ledger = $('numeric-evidence');
      ledger.open = true;
      ledger.querySelector('summary').focus({preventScroll:true});
      ledger.scrollIntoView({block:'start'});
    } else {
      const f = firstTableConflict();
      if (!f) { focusArea('.review-panel', '#findings'); return; }
      revealFinding(f.id);
      const at = f.anchors.findIndex(a => state.input.manuscript.paragraphs.some(p => p.id === a.ref && p.kind === 'table'));
      $('findings').querySelector(`[data-finding="${CSS.escape(f.id)}"] [data-anchor-index="${at}"]`)?.click();
    }
  };
  $('guide-workflow').onclick = () => showTab('workflow');
  document.querySelectorAll('[data-guide-step]').forEach(button => {
    button.onclick = () => {
      switch (button.dataset.guideStep) {
        case 'input': focusArea('.import-toolbar', '#import-document'); break;
        case 'review': focusArea('.action-bar', '#run-review'); break;
        case 'evidence': focusArea('.review-panel', '#findings'); break;
        case 'rebuttal': focusArea('.rebuttal-panel', '#response'); break;
        case 'report': window.openAuthorReportPreview(button); break;
      }
    };
  });
  $('finding-search').addEventListener('input', renderFindings);
  $('clear-finding-search').onclick = () => {
    $('finding-search').value = '';
    renderFindings();
    $('finding-search').focus();
  };
  window.addEventListener('lunheng:state', renderGuide);
  document.querySelector('.skip-link').addEventListener('click', event => {
    event.preventDefault();
    $('workspace').focus();
  });

  const restoreRoute = () => {
    let name;
    try { name = decodeURIComponent(location.hash.slice(1)); } catch { return; }
    if (routes.has(name) || !name) { showTab(name || 'review', {history: false}); return; }
    const target = document.getElementById(name);
    const section = target?.closest('main > section');
    const route = section?.id.replace(/-tab$/, '');
    if (!routes.has(route)) return;
    showTab(route, {history: false});
    // Switching routes can rebuild evidence DOM, so reacquire the anchor.
    const anchor = document.getElementById(name);
    if (!anchor) return;
    if (anchor.tagName === 'DETAILS') anchor.open = true;
    anchor.tabIndex = -1;
    anchor.focus({preventScroll: true});
    anchor.scrollIntoView({block: 'center', behavior: 'auto'});
  };
  window.addEventListener('hashchange', restoreRoute);
  restoreRoute();
  renderGuide();
})();
