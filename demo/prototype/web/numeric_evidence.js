'use strict';
(() => {
  const panel = $('numeric-evidence');
  const groups = {
    unresolved:['待辨认','当前规则无法确定数值的含义、指标或所属数据集。'],
    typed:['已识别','程序已辨认数值的用途，可核对其上下文。'],
    qualified:['有限定词','这些数值带有范围、近似或其他限定。'],
    modifier:['修饰信息','重复次数等信息用于说明实验设置。'],
    excluded:['已排除','这些数字未作为报告量参与比较。'],
  };
  const labels = {
    sample_count:'样本量', correct_count:'正确数', metric_value:'指标值', repetition:'重复次数',
    train:'训练集', test:'测试集', validation:'验证集', total:'全部样本',
    accuracy:'准确率', error_rate:'错误率', precision:'精确率', recall:'召回率', f1:'F1', auc:'AUC',
    bleu:'BLEU', rouge:'ROUGE', perplexity:'困惑度', miou:'mIoU', dice:'Dice', map:'mAP', loss:'损失',
    p_value:'p 值', alpha:'显著性阈值', qualified:'带有限定', reference:'引用编号', bracketed:'括号内编号',
    embedded:'标识符内数字', year:'年份', confidence_level:'置信水平', range:'区间',
    not_a_quantity:'非报告量', split_unreadable:'数据划分不明', split_ambiguous:'数据划分不唯一',
    role_unreadable:'数值用途不明', metric_unreadable:'指标不明', metric_ambiguous:'指标不唯一',
    metric_variant:'指标变体', aggregate_column:'汇总列', spread_column:'离散程度',
  };
  let review = null, ledger = null, group = '', offset = 0, serial = 0;
  const bindings = {
    'experiment.train_ids': ['训练集清单', 'data'],
    'experiment.test_rows': ['测试逐行记录', 'table'],
  };

  function sync() {
    const current = state.dirty ? null : state.review;
    if (current === review) return;
    review = current;
    ledger = review?.roles?.find(role => role.id === 'ledger' && role.ledger_stats && role.ledger_hash);
    ++serial;
    panel.open = false;
    panel.hidden = !ledger;
    $('numeric-rows').replaceChildren();
    $('numeric-status').textContent = '';
    $('numeric-pages').hidden = true;
    $('numeric-retry').hidden = true;
    if (!ledger) return;
    const stats = ledger.ledger_stats;
    group = Object.keys(groups).find(key => stats[key] > 0) || 'unresolved';
    offset = 0;
    const total = Object.keys(groups).reduce((sum, key) => sum + (stats[key] || 0), 0);
    $('numeric-total').textContent = '共 ' + total + ' 处';
    const last = review.events?.at(-1);
    const previous = state.history.find(r => r.version === review.version - 1 && r.integrity?.chain_head === last?.previous_hash);
    const prior = previous?.roles?.find(r => r.id === 'ledger')?.ledger_hash;
    $('numeric-binding').hidden = !prior;
    $('numeric-binding').textContent = prior ? (prior === ledger.ledger_hash ? '底稿校验值与上一版一致。' : '本版底稿校验值与上一版不同。') : '';
    const controls = $('numeric-groups');
    controls.replaceChildren();
    for (const [key, [name]] of Object.entries(groups)) {
      const button = document.createElement('button');
      button.type = 'button';
      const count = document.createElement('span');
      count.textContent = stats[key] || 0;
      button.append(name + ' ', count);
      button.dataset.numericGroup = key;
      button.setAttribute('aria-pressed', String(group === key));
      button.addEventListener('click', () => { group = key; loadPage(0); });
      controls.append(button);
    }
  }

  function locate(row, origin) {
    if (state.dirty || review !== state.review) return;
    const current = review;
    const navigation = {origin, originTab:'review', title:'数值底稿 · ' + row.quote, returnLabel:'返回数值底稿 →',
      isCurrent:() => !state.dirty && state.review === current && origin.isConnected};
    if (row.source === 'records') {
      const binding = bindings[row.ref];
      if (!binding || !window.navigateEvidenceSource({...navigation, location:binding[0], fieldAnchor:{kind:binding[1], ref:row.ref}})) {
        toast('当前材料中未找到这份实验记录。');
      }
    } else {
      window.navigateEvidenceSource({...navigation, paragraphId:row.paragraph_id, start:row.start, end:row.end, quote:row.quote});
    }
  }

  function openExcerpt(pid) {
    if (state.dirty || review !== state.review) return;
    const select = $('claim-paragraph');
    if (select.disabled || !Array.from(select.options).some(option => option.value === pid)) {
      toast('当前段落暂时无法选择。'); return;
    }
    showTab('evidence');
    select.value = pid;
    select.dispatchEvent(new Event('change'));
    select.focus({preventScroll:true});
    $('claim-extraction-panel').scrollIntoView({block:'start', behavior:'auto'});
  }

  function sourceLabel(row, paragraph) {
    const locator = {...(paragraph?.locator || {}), ...(row.source_location || {})};
    const kind = row.source === 'table' ? '表格' : '原稿';
    if (row.source === 'records') return bindings[row.ref]?.[0] || row.ref;
    const wordLocation = wordSourceLocation(paragraph);
    if (wordLocation) return wordLocation;
    if (locator?.kind === 'pdf-extracted-text' && Number.isInteger(locator.page)) return '原 PDF 第 ' + locator.page + ' 页';
    if (['tex-lines', 'tex-table', 'markdown-table'].includes(locator?.kind) && Number.isInteger(locator.line_start)) {
      const lines = locator.line_end > locator.line_start ? locator.line_start + '–' + locator.line_end : locator.line_start;
      return (locator.source_path ? locator.source_path + ' · ' : '') + kind + ' 第 ' + lines + ' 行';
    }
    return kind + ' §' + row.paragraph_id;
  }

  function rowContext(row) {
    return [row.metric || row.role, row.split, row.reason].filter(Boolean).map(key => labels[key] || key).join(' · ');
  }

  function renderRow(row, paragraph, source, number, context) {
    const li = document.createElement('li'), link = document.createElement('button');
    const quote = document.createElement('mark'), line = document.createElement('span');
    const code = document.createElement('span');
    code.className = 'numeric-line-no'; code.setAttribute('aria-hidden', 'true');
    code.textContent = String(number).padStart(2, '0');
    const before = row.before || '', after = row.after || '';
    const lead = paragraph && row.start > Array.from(before).length ? '…' : '';
    const tail = paragraph && row.end + Array.from(after).length < Array.from(paragraph.text).length ? '…' : '';
    quote.textContent = row.quote;
    line.id = 'numeric-quote-' + number;
    line.append(lead + before.replace(/\s+/g, ' '), quote, after.replace(/\s+/g, ' ') + tail);
    link.type = 'button'; link.className = 'numeric-quote';
    link.setAttribute('aria-label', source + ' ↗');
    link.setAttribute('aria-describedby', line.id);
    link.title = '定位' + source + '中的“' + row.quote + '”';
    link.append(line);
    if (context) {
      const annotation = document.createElement('small');
      annotation.textContent = context; link.append(annotation);
    }
    link.addEventListener('click', () => locate(row, link));
    li.append(code, link);
    return li;
  }

  function renderRows(rows, excerptIds, start) {
    const fragment = document.createDocumentFragment();
    const paragraphs = new Map((review.input_snapshot.manuscript.paragraphs || []).map(p => [p.id, p]));
    for (let i = 0; i < rows.length;) {
      const first = rows[i], paragraph = paragraphs.get(first.paragraph_id);
      let end = i + 1;
      while (end < rows.length && rows[end].paragraph_id === first.paragraph_id && rows[end].ref === first.ref) end++;
      const source = sourceLabel(first, paragraph), context = rowContext(first);
      const shared = rows.slice(i, end).every(row => rowContext(row) === context);
      const folio = document.createElement('section'), margin = document.createElement('div');
      folio.className = 'numeric-folio'; margin.className = 'numeric-margin';
      const heading = document.createElement('h3'); heading.textContent = source; margin.append(heading);
      if (shared && context) {
        const note = document.createElement('span'); note.className = 'numeric-annotation';
        note.textContent = context; margin.append(note);
      }
      if (excerptIds.has(first.paragraph_id)) {
        const excerpt = document.createElement('button');
        excerpt.className = 'text-btn'; excerpt.type = 'button'; excerpt.textContent = '到本段摘录';
        excerpt.addEventListener('click', () => openExcerpt(first.paragraph_id));
        margin.append(excerpt);
      }
      const lines = document.createElement('ol');
      lines.start = start + i + 1; lines.setAttribute('aria-label', source);
      for (; i < end; i++) lines.append(renderRow(rows[i], paragraph, source, start + i + 1, shared ? '' : rowContext(rows[i])));
      folio.append(margin, lines); fragment.append(folio);
    }
    return fragment;
  }

  async function loadPage(start) {
    if (!panel.open || !ledger || state.dirty || state.review !== review) return;
    const request = ++serial;
    offset = start;
    const total = ledger.ledger_stats[group] || 0;
    $('numeric-group-note').textContent = groups[group][1];
    for (const button of $('numeric-groups').children) button.setAttribute('aria-pressed', String(button.dataset.numericGroup === group));
    $('numeric-rows').replaceChildren();
    $('numeric-pages').hidden = true;
    $('numeric-retry').hidden = true;
    if (!total) { $('numeric-status').textContent = '本版没有这一类数值。'; return; }
    $('numeric-status').textContent = '正在本机读取数值底稿…';
    try {
      const page = await api('/api/numeric-evidence', {review, group, offset:start});
      if (request !== serial || !panel.open || review !== state.review || state.dirty) return;
      if (page.ledger_hash !== ledger.ledger_hash || page.group !== group || page.offset !== start ||
          page.total !== total || page.page_size !== 20 || !Array.isArray(page.rows) ||
          page.rows.length !== Math.min(20, total - start)) throw new Error('返回的底稿与本版记录不一致。');
      if (page.bound_input_hash && page.bound_input_hash !== review.input_hash) {
        $('numeric-binding').hidden = false;
        $('numeric-binding').textContent = '本版沿用先前的数值检查，所列位置已与当前原稿重新核对。';
      }
      if (page.legacy_split) {
        $('numeric-binding').hidden = false;
        $('numeric-binding').textContent = '这份历史底稿保留了当时的数据划分归类。重新运行本机核查可查看当前规则的结果。';
      }
      const excerptIds = new Set(group === 'unresolved' ? Array.from($('claim-paragraph').options, opt => opt.value) : []);
      $('numeric-rows').replaceChildren(renderRows(page.rows, excerptIds, start));
      $('numeric-status').textContent = '第 ' + (start + 1) + '–' + (start + page.rows.length) + ' 处，共 ' + total + ' 处。';
      $('numeric-pages').hidden = total <= 20;
      $('numeric-prev').disabled = start === 0;
      $('numeric-next').disabled = start + page.rows.length >= total;
    } catch (error) {
      if (request !== serial || !panel.open || review !== state.review || state.dirty) return;
      $('numeric-status').textContent = error.message;
      $('numeric-retry').hidden = false;
    }
  }

  panel.addEventListener('toggle', () => { if (panel.open) loadPage(offset); else ++serial; });
  $('numeric-prev').onclick = () => loadPage(Math.max(0, offset - 20));
  $('numeric-next').onclick = () => loadPage(offset + 20);
  $('numeric-retry').onclick = () => loadPage(offset);
  window.addEventListener('lunheng:state', sync);
  sync();
})();
