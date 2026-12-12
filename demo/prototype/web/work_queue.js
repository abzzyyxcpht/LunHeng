'use strict';
(() => {
  const root = $('work-inbox');
  if (!root) return;
  const groups = [
    ['urgent', '高优先级'], ['author', '待作者核实'], ['gaps', '待补来源'], ['closed', '已解决'],
  ];
  const batchSize = 5;
  let snapshot, insight, selected, limit, expanded = false, lastMarkup = '';

  function render(data) {
    if (data !== undefined) insight = data;
    const review = state.review;
    if (review !== snapshot) {
      snapshot = review;
      selected = null;
      expanded = false;
      limit = batchSize;
      if (data === undefined) insight = null;
    }
    const focused = root.contains(document.activeElement) ? document.activeElement.dataset : null;
    let content = '';
    if (state.dirty) {
      content = '<div class="inbox-line"><strong>修订材料等待复核</strong><button data-jump="response">填写作者回应 ↗</button></div>';
    } else if (review) {
      const findings = review.findings;
      const open = findings.filter(f => ['confirmed','unverified'].includes(f.status));
      const gapIds = new Set(insight?.source_gap_ids || []);
      const queues = {
        urgent: open.filter(f => f.severity === 'high'),
        author: open.filter(f => f.status === 'unverified'),
        gaps: open.filter(f => gapIds.has(f.id)),
        closed: findings.filter(f => f.status === 'resolved'),
      };
      // Confirmed lower-priority findings also need an entry when no urgent item exists.
      const categories = [...groups, ['open', '全部未决']];
      queues.open = open;
      if (!selected) selected = categories.find(([key]) => queues[key].length)?.[0] || 'open';
      const rows = queues[selected];
      const tabs = categories.map(([key, label]) => {
        const unknown = key === 'gaps' && !insight;
        return `<button type="button" data-queue="${key}" aria-pressed="${selected === key}" ${unknown ? 'disabled title="读取来源覆盖记录后可查看"' : ''}>${label} <b>${unknown ? '…' : queues[key].length}</b></button>`;
      }).join('');
      const visible = rows.slice(0, expanded ? limit : 1);
      const list = visible.map(f => `<button class="inbox-ticket" data-ticket="${esc(f.id)}" ${state.locked ? 'disabled' : ''}><span>${esc(f.title || f.id)}</span><small>${esc(FINDING_LABELS[f.status] || f.status)} ↗</small></button>`).join('');
      const toggle = rows.length > 1 ? `<button data-inbox-toggle aria-expanded="${expanded}">${expanded ? '收起' : '查看此组 ' + rows.length + ' 项'}</button>` : '';
      content = `<div class="inbox-line"><strong>工作队列</strong><div class="inbox-groups" role="group" aria-label="按任务查看">${tabs}</div></div><div class="inbox-entries">${list || '<span class="inbox-empty">当前分组没有工单。</span>'}${toggle}
        ${expanded && limit < rows.length ? '<button data-inbox-more>再看 5 项</button>' : ''}</div>`;
    }
    root.hidden = !content;
    if (content === lastMarkup) return;
    lastMarkup = content;
    root.innerHTML = content;
    if (focused) {
      const match = [...root.querySelectorAll('button')].find(b =>
        Object.keys(focused).some(key => focused[key] === b.dataset[key]));
      match?.focus({preventScroll: true});
    }
  }
  root.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.jump) {
      $(button.dataset.jump).focus();
    } else if (button.dataset.ticket) {
      if (!state.locked && snapshot === state.review) window.lunhengRevealFinding(button.dataset.ticket);
    } else {
      if (button.dataset.queue) {
        selected = button.dataset.queue;
        limit = batchSize;
        expanded = false;
      } else if (button.hasAttribute('data-inbox-more')) limit += batchSize;
      else expanded = !expanded;
      render();
    }
  });
  window.lunhengQueue = {render};
  window.addEventListener('lunheng:state', () => render());
  render();
})();
