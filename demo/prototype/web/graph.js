'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const STATUS = {confirmed: '已确认', unverified: '待核实', resolved: '已解决', clear: '通过'};
  const SEVERITY = {high: '高', medium: '中', low: '低'};
  const S = {filter: 'all', selected: null, onlyAnchored: false, zoom: 1};

  const truncate = (text, max) => {
    const value = String(text ?? '').replace(/\s+/g, ' ').trim();
    return value.length > max ? value.slice(0, max - 1) + '…' : value;
  };
  const basename = path => String(path ?? '').split(/[\\/]/).filter(Boolean).pop() || '当前材料';

  function paragraphs() {
    const doc = state.review?.input_snapshot || state.input;
    return Array.isArray(doc?.manuscript?.paragraphs) ? doc.manuscript.paragraphs : [];
  }

  function sourceOf(paragraph, anchor) {
    const range = paragraph?.source_ranges?.[0];
    const path = anchor.source_path || paragraph?.source_path || range?.source_path;
    if (path) {
      const start = anchor.source_line_start ?? (range?.source_path === path ? range.line_start : null);
      const end = anchor.source_line_end ?? (range?.source_path === path ? range.line_end : null);
      return {key: 'file:' + path, label: basename(path), sub: start ? `行 ${start}${end && end !== start ? '–' + end : ''}` : '来源文件'};
    }
    if (paragraph && paragraph.page) {
      const file = state.provenance?.filename || '当前材料';
      return {key: 'page:' + file + ':' + paragraph.page, label: basename(file), sub: `第 ${paragraph.page} 页`};
    }
    return null;
  }

  function build() {
    const review = state.review;
    if (!review) return null;
    const byId = new Map(paragraphs().map(p => [p.id, p]));
    const findings = (review.findings || []).map(f => {
      const anchors = Array.isArray(f.anchors) ? f.anchors : [];
      const links = [];
      for (const [index, anchor] of anchors.entries()) {
        const ref = paragraphAnchorRef(anchor);
        const paragraph = byId.get(ref);
        // Group by typed location so a reference ID cannot impersonate a paragraph.
        const location = findingSourceTarget(anchor);
        if (!location) continue;
        const pid = ref !== null ? 'paragraph:' + ref : anchor.kind + ':' + anchor.ref;
        const source = sourceOf(paragraph, anchor);
        links.push({pid, targetId: location.id, anchor, index, paragraph, source});
      }
      return {finding: f, links, anchored: links.length > 0};
    });
    const selected = S.filter === 'high'
      ? findings.filter(x => x.finding.severity === 'high')
      : S.filter === 'open'
        ? findings.filter(x => !['resolved', 'clear'].includes(x.finding.status))
        : findings;
    const visible = S.onlyAnchored ? selected.filter(x => x.anchored) : selected;
    return {review, findings: visible, all: findings};
  }

  function layout(data) {
    const paragraphMap = new Map();
    const sourceMap = new Map();
    for (const item of data.findings) {
      for (const link of item.links) {
        if (!paragraphMap.has(link.pid)) paragraphMap.set(link.pid, {id: link.pid, targetId: link.targetId,
          ref: link.anchor.ref, label: link.anchor.label, paragraph: link.paragraph, links: []});
        paragraphMap.get(link.pid).links.push(item);
        if (link.source) {
          if (!sourceMap.has(link.source.key)) sourceMap.set(link.source.key, {...link.source, paragraphs: []});
          const source = sourceMap.get(link.source.key);
          if (!source.paragraphs.includes(link.pid)) source.paragraphs.push(link.pid);
        }
      }
    }
    return {
      findings: data.findings,
      paragraphs: [...paragraphMap.values()],
      sources: [...sourceMap.values()],
    };
  }

  function node(x, y, w, h, tone, title, sub, attrs, fullTitle) {
    const extra = attrs || '';
    const tip = fullTitle || title;
    return `<g class="g-node ${tone}" ${extra} tabindex="0" role="button" aria-label="${esc(tip + '，' + sub)}">
      <title>${esc(tip)} — ${esc(sub)}</title>
      <rect x="${x - w / 2}" y="${y - h / 2}" width="${w}" height="${h}" rx="9"></rect>
      <text class="g-title" x="${x - w / 2 + 12}" y="${y - 3}">${esc(title)}</text>
      <text class="g-sub" x="${x - w / 2 + 12}" y="${y + 12}">${esc(sub)}</text>
    </g>`;
  }

  function curve(x1, y1, x2, y2, cls, from, to) {
    const mid = (x1 + x2) / 2;
    return `<path class="g-link ${cls}" d="M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}" data-from="${esc(from)}" data-to="${esc(to)}"></path>`;
  }

  function renderDetail(data) {
    const panel = $('graph-detail');
    if (!panel) return;
    if (!data) {
      panel.innerHTML = '<div class="graph-detail-empty"><span class="eyebrow">证据详情</span><p>选择左侧工单，查看它的锚点、来源与关联工单。</p></div>';
      return;
    }
    const {finding, links} = data;
    const locations = new Set(links.map(link => link.pid));
    const related = (state.review?.findings || []).filter(other => other.id !== finding.id &&
      (other.anchors || []).some(a => locations.has(paragraphAnchorRef(a) !== null ?
        'paragraph:' + paragraphAnchorRef(a) : a.kind + ':' + a.ref)));
    panel.innerHTML = `
      <div class="graph-detail-head">
        <span class="sev sev-${esc(finding.severity || 'low')}">${esc(SEVERITY[finding.severity] || '—')}</span>
        <span class="pill ${esc(finding.status || 'neutral')}">${esc(STATUS[finding.status] || finding.status || '')}</span>
        <span class="muted">${esc(finding.role || '')}</span>
      </div>
      <h3>${esc(finding.title || finding.id)}</h3>
      <p class="graph-detail-text">${esc(finding.detail || '')}</p>
      ${links.length ? `<h4>证据锚点 · ${links.length}</h4><ol class="anchor-list">${links.map(link => `
        <li><button type="button" class="anchor-jump" data-graph-anchor="${link.index}">
          <b>${esc(link.anchor.ref)}</b><span>${esc(truncate(link.anchor.quote || link.anchor.label || link.paragraph?.text || '定位到原稿', 72))}</span>
          <em>${esc(link.source?.label || '当前材料')}${link.source?.sub ? ' · ' + esc(link.source.sub) : ''}</em>
        </button></li>`).join('')}</ol>`
        : '<p class="graph-warning">这张工单没有可解析锚点，无法从图谱定位原文。</p>'}
      ${related.length ? `<h4>同一位置的关联工单 · ${related.length}</h4><ul class="related-list">${related.map(item => `
        <li><button type="button" class="text-btn" data-select-finding="${esc(item.id)}">${esc(item.title || item.id)}</button></li>`).join('')}</ul>` : ''}
      <div class="graph-detail-actions">
        ${links.length ? `<button type="button" class="btn primary" data-graph-anchor="${links[0].index}">回到原稿定位 ↗</button>` : ''}
        <button type="button" class="text-btn" data-open-ticket>在全部工单中查看</button>
      </div>`;
    panel.querySelector('[data-open-ticket]').onclick = () => window.lunhengRevealFinding(finding.id);
    panel.querySelectorAll('[data-graph-anchor]').forEach(button => button.onclick = () => {
      if (state.dirty || state.locked) return;
      const index = Number(button.dataset.graphAnchor);
      showTab('review');
      window.dispatchEvent(new CustomEvent('lunheng:source', {detail: {
        findingId: finding.id, ref: finding.anchors[index].ref, anchorIndex: index,
      }}));
    });
    panel.querySelectorAll('[data-select-finding]').forEach(button => button.onclick = () => focus(button.dataset.selectFinding));
  }

  function locate(locationId) {
    if (state.dirty || state.locked) { toast('请先复核当前材料，再定位本版证据。'); return; }
    const target = $(locationId);
    if (!target) { toast('当前稿件缺少这处来源。'); return; }
    window.lunhengApp?.showTab('review');
    if (target) {
      (typeof focusFindingSource === 'function' ? focusFindingSource : (el => el.scrollIntoView()))(target);
    }
  }

  function selectedData(data) {
    if (!data || !S.selected) return null;
    return data.findings.find(item => item.finding.id === S.selected)
      || data.all.find(item => item.finding.id === S.selected) || null;
  }

  const chainState = {key: '', ticket: 0};
  const chainKinds = new Set(['finding', 'model_candidate', 'panel_finding', 'counterevidence', 'author_decision']);
  const originLabels = {deterministic: '确定性规则', model: '模型辅助', author: '作者决定'};

  function evidenceChainKey() {
    if (!state.review) return '';
    const serialize = value => value == null ? '' : lunhengJSON.stringify(value);
    return [state.review.integrity?.chain_head || state.review.input_hash,
      state.history.at(-1)?.integrity?.chain_head || '', serialize(state.semantic),
      state.panel?.panel_hash || serialize(state.panel), state.counterEvidence?.result?.result_hash || serialize(state.counterEvidence),
      state.triage.at(-1)?.hash || '', state.revisionTrack?.report?.report_hash || ''].join('|');
  }

  function renderEvidenceChain(data) {
    $('chain-counts').textContent = `${data.counts.deterministic} 规则 · ${data.counts.model} 模型 · ${data.counts.author} 作者 · ${data.counts.unbound} 证据不足`;
    const roles = new Map((state.review?.roles || []).map(role => [role.id, role.name || role.id]));
    const recheck = data.recheck;
    $('chain-recheck').hidden = !recheck.performed;
    if (recheck.performed) {
      $('chain-recheck').innerHTML = `<b>本次定向复核</b><div><span>实际重算</span><strong>${esc(recheck.changed_roles.map(role => roles.get(role) || role).join('、') || '未记录')}</strong></div><div><span>沿用原角色结果（未重算）</span><strong>${esc(recheck.retained_roles.map(role => roles.get(role) || role).join('、') || '无')}</strong></div><p>原未决 ${recheck.denominator} 张 · 本轮关闭 ${recheck.closed_ids.length} 张 · 仍需处理 ${recheck.unresolved_after.length} 张。保留范围来自 rebuttal.changed_roles，不是前端推测。</p>`;
    }
    const primary = data.nodes.filter(node => chainKinds.has(node.kind));
    $('chain-nodes').innerHTML = primary.map(node => `<article class="chain-node" data-origin="${esc(node.origin)}"><div class="chain-node-head"><span class="chain-origin">${esc(originLabels[node.origin] || node.origin)}</span><span class="pill ${esc(node.status || 'neutral')}">${esc(node.status || '未记录')}</span>${node.evidence_status === 'unbound' ? '<span class="chain-unbound">证据不足</span>' : ''}</div><h3>${esc(node.title)}</h3><p>${esc(node.detail || '未提供文字说明。')}</p>${node.quote ? `<blockquote>${esc(node.quote)}</blockquote>` : ''}<small>${esc(node.boundary || '')}</small><div class="chain-actions">${node.paragraph_id && node.evidence_status === 'bound' ? `<button class="text-btn" data-chain-locate="${esc(node.paragraph_id)}">定位记录段落 ↗</button>` : ''}<button class="text-btn" data-chain-open="${esc(node.id)}" data-chain-kind="${esc(node.kind)}">打开工作记录</button></div></article>`).join('') || '<p class="muted">当前没有可显示的证据节点。</p>';
    const nodeById = new Map(data.nodes.map(node => [node.id, node]));
    const outgoing = new Map();
    for (const edge of data.edges) {
      if (!outgoing.has(edge.from)) outgoing.set(edge.from, []);
      outgoing.get(edge.from).push(edge);
    }
    const edgeLabels = {locates:'定位原稿', derived_from:'文件来源', decides:'作者处置对应候选', reviews:'反证对应候选'};
    for (const card of $('chain-nodes').querySelectorAll('.chain-node')) {
      const owner = card.querySelector('[data-chain-open]').dataset.chainOpen;
      const edges = outgoing.get(owner) || [];
      if (!edges.length) continue;
      const paths = document.createElement('details');
      paths.className = 'chain-paths';
      paths.innerHTML = `<summary>追溯依据 · ${edges.length} 条直接关系</summary><ul></ul>`;
      paths.addEventListener('toggle', () => {
        if (!paths.open || paths.querySelector('li')) return;
        paths.querySelector('ul').innerHTML = edges.map(edge => {
          const target = nodeById.get(edge.to);
          if (!target) return '';
          const files = (outgoing.get(target.id) || []).filter(e => e.kind === 'derived_from')
            .map(e => nodeById.get(e.to)).filter(Boolean);
          const sources = files.map(f => f.source_path + (f.page ? ' · 第 ' + f.page + ' 页' : ''));
          const follow = target.kind === 'paragraph'
            ? `<button class="text-btn" data-path-paragraph="${esc(target.paragraph_id)}">打开段落 ↗</button>` : '';
          return `<li><b>${esc(edgeLabels[edge.kind] || edge.kind)}</b> · ${esc(target.title)} ${follow}
            ${target.kind === 'paragraph' ? `<small>${esc(sources.join(' · ') || '当前段落缺少来源文件映射')}</small>` : ''}</li>`;
        }).join('');
        paths.querySelectorAll('[data-path-paragraph]').forEach(button => {
          button.onclick = () => {
            if (state.dirty) { toast('当前稿件已修改，请先完成复核。'); return; }
            window.navigateEvidenceSource({paragraphId:button.dataset.pathParagraph, origin:button, originTab:'graph',
              title:nodeById.get(owner).title, location:'证据关系', returnLabel:'返回证据关系 →'});
          };
        });
      });
      card.querySelector('.chain-actions').before(paths);
    }
    $('chain-timeline').innerHTML = data.timeline.map(item => `<li class="chain-timeline-item"><span>${item.kind === 'review' ? '审查' : '作者'}</span><button class="text-btn" data-chain-open="${esc(item.node_id)}" data-chain-kind="${item.kind === 'review' ? 'review_version' : 'author_decision'}">${esc(item.title)}</button>${localTimeMarkup(item.timestamp)}${item.changed_roles ? `<small>重算 ${item.changed_roles.length} 类 · 关闭 ${item.closed_ids.length} 张</small>` : `<small>${esc(item.status || '')}</small>`}</li>`).join('');
    $('chain-nodes').querySelectorAll('[data-chain-locate]').forEach(button => button.onclick = () => locate(paragraphSourceId(button.dataset.chainLocate)));
    document.querySelectorAll('#evidence-chain [data-chain-open]').forEach(button => button.onclick = () => {
      const ident = button.dataset.chainOpen;
      if (button.dataset.chainKind === 'finding') window.lunhengRevealFinding(ident.replace(/^finding:/, ''));
      else if (button.dataset.chainKind === 'model_candidate') {
        showTab('evidence');
        const card = document.querySelector(`[data-candidate="${CSS.escape(ident.replace(/^candidate:/, ''))}"]`);
        if (card) { card.tabIndex = -1; card.scrollIntoView({block: 'center'}); card.focus({preventScroll: true}); }
      } else if (button.dataset.chainKind === 'counterevidence') showTab('counter');
      else if (button.dataset.chainKind === 'panel_finding') {
        showTab('evidence');
        $('expert-panel-panel')?.scrollIntoView({block:'start'});
      } else if (button.dataset.chainKind === 'author_decision') {
        showTab('evidence');
        $('triage-history')?.scrollIntoView({block:'center'});
      } else {
        showTab('history');
        const chainHead = nodeById.get(ident)?.chain_head;
        if (chainHead) document.querySelector(`[data-history-head="${CSS.escape(chainHead)}"]`)?.scrollIntoView({block:'center'});
      }
    });
  }

  async function loadEvidenceChain() {
    const key = evidenceChainKey();
    if (key === chainState.key) return;
    chainState.key = key;
    const ticket = ++chainState.ticket;
    if (!state.review) {
      $('chain-counts').textContent = '等待审查';
      $('chain-nodes').innerHTML = '<p class="muted">完成审查后读取真实证据关系。</p>';
      $('chain-timeline').innerHTML = '';
      $('chain-recheck').hidden = true;
      return;
    }
    $('chain-nodes').innerHTML = '<p class="muted">正在核对当前会话的证据关系…</p>';
    try {
      const data = await api('/api/evidence-chain', {session: authorSessionPayload()});
      if (ticket !== chainState.ticket || key !== evidenceChainKey()) return;
      renderEvidenceChain(data);
    } catch (error) {
      if (ticket !== chainState.ticket) return;
      $('chain-nodes').innerHTML = `<p class="error-text">证据链暂不可用：${esc(error.message)}</p>`;
    }
  }

  function render() {
    loadEvidenceChain();
    const root = $('graph-canvas');
    if (!root) return;
    const data = build();
    if (!data) {
      root.innerHTML = `<div class="empty-state"><span class="empty-mark">衡</span><h3>还没有可绘制的证据链</h3>
        <p>完成一次证据预审后，工单、锚点与来源会在这里形成关系图。</p>
        <button type="button" class="btn primary" id="graph-start">回到证据预审 ↗</button></div>`;
      $('graph-start').onclick = () => window.lunhengApp?.showTab('review');
      renderDetail(null);
      return;
    }
    const counts = $('graph-counts');
    if (counts) counts.textContent = `${data.findings.length} / ${data.all.length} 张工单 · ${data.findings.filter(x => x.anchored).length} 张有锚点`;
    const stale = $('graph-stale');
    if (stale) stale.hidden = !state.dirty;
    if (!data.findings.length) {
      root.innerHTML = '<div class="empty-state compact"><h3>当前筛选没有工单</h3><p>切换到“全部”或关闭“仅有锚点”。</p></div>';
      renderDetail(null);
      return;
    }
    const L = layout(data);
    const order = {high: 0, medium: 1, low: 2};
    L.findings.sort((a, b) => (order[a.finding.severity] ?? 3) - (order[b.finding.severity] ?? 3));
    const W = 1120, row = 66, top = 56;
    const rows = Math.max(L.findings.length, L.paragraphs.length, L.sources.length, 1);
    const H = Math.max(440, top + rows * row + 24);
    const cols = {f: W * 0.18, p: W * 0.5, s: W * 0.82};
    const yOf = (index, count) => top + (count === 1 ? row / 2 : index * ((H - top - 24) / Math.max(count - 1, 1)));
    const fPos = new Map(L.findings.map((item, i) => [item.finding.id, yOf(i, L.findings.length)]));
    const pPos = new Map(L.paragraphs.map((p, i) => [p.id, yOf(i, L.paragraphs.length)]));
    const sPos = new Map(L.sources.map((s, i) => [s.key, yOf(i, L.sources.length)]));

    const links = [];
    for (const item of L.findings) {
      for (const link of item.links) {
        if (!pPos.has(link.pid)) continue;
        links.push(curve(cols.f + 100, fPos.get(item.finding.id), cols.p - 105, pPos.get(link.pid),
          'g-link-finding', item.finding.id, link.pid));
        if (link.source && sPos.has(link.source.key)) {
          links.push(curve(cols.p + 105, pPos.get(link.pid), cols.s - 105, sPos.get(link.source.key),
            'g-link-source', link.pid, link.source.key));
        }
      }
    }

    const findingsSvg = L.findings.map(item => {
      const finding = item.finding;
      return node(cols.f, fPos.get(finding.id), 202, 46,
        `g-finding sev-${esc(finding.severity || 'low')} ${S.selected === finding.id ? 'is-selected' : ''}`,
        truncate(finding.title || finding.id, 15),
        `${SEVERITY[finding.severity] || '—'} · ${STATUS[finding.status] || finding.status || ''} · ${finding.id}`,
        `data-select-finding="${esc(finding.id)}" data-node-id="${esc(finding.id)}"`,
        finding.title || finding.id);
    }).join('');
    const paragraphsSvg = L.paragraphs.map(item => {
      const p = item.paragraph;
      return node(cols.p, pPos.get(item.id), 214, 46, 'g-paragraph',
        truncate(p?.text || item.label || item.ref, 16),
        `${item.ref}${p?.page ? ' · 第 ' + p.page + ' 页' : ''}${p?.kind === 'table' ? ' · 表' : ''}`,
        `data-locate="${esc(item.targetId)}" data-node-id="${esc(item.id)}"`,
        p?.text ? p.text.slice(0, 120) : (item.label || item.ref));
    }).join('');
    const sourcesSvg = L.sources.map(item => node(cols.s, sPos.get(item.key), 196, 46, 'g-source',
      truncate(item.label, 16), item.sub || '来源',
      `data-source="${esc(item.key)}" data-node-id="${esc(item.key)}"`,
      item.label)).join('');

    root.innerHTML = `<div class="graph-zoom-bar" role="group" aria-label="图谱缩放">
      <button type="button" data-graph-zoom="out" title="缩小">−</button>
      <button type="button" data-graph-zoom="reset" title="重置缩放">${Math.round(S.zoom * 100)}%</button>
      <button type="button" data-graph-zoom="in" title="放大">+</button>
    </div><div class="graph-scroll"><svg class="graph-svg" viewBox="0 0 ${W} ${H}" style="width:${Math.round(S.zoom * 100)}%;min-width:100%" role="group" aria-label="工单、锚点与来源的三层证据关系图">
      <g class="g-column-heads">
        <text x="${cols.f}" y="24">工单 · ${L.findings.length}</text>
        <text x="${cols.p}" y="24">稿件位置 · ${L.paragraphs.length}</text>
        <text x="${cols.s}" y="24">来源 · ${L.sources.length}</text>
      </g>
      <g class="g-links">${links.join('')}</g>
      <g class="g-nodes">${findingsSvg}${paragraphsSvg}${sourcesSvg}</g>
    </svg></div>`;

    root.querySelectorAll('[data-graph-zoom]').forEach(btn => {
      btn.onclick = () => {
        const mode = btn.dataset.graphZoom;
        if (mode === 'in') S.zoom = Math.min(1.6, +(S.zoom + 0.15).toFixed(2));
        else if (mode === 'out') S.zoom = Math.max(0.85, +(S.zoom - 0.15).toFixed(2));
        else S.zoom = 1;
        const svgEl = root.querySelector('.graph-svg');
        if (svgEl) svgEl.style.width = Math.round(S.zoom * 100) + '%';
        const resetBtn = root.querySelector('[data-graph-zoom="reset"]');
        if (resetBtn) resetBtn.textContent = Math.round(S.zoom * 100) + '%';
      };
    });

    const svgEl = root.querySelector('.graph-svg');
    if (svgEl) {
      const linkEls = [...svgEl.querySelectorAll('.g-link')];
      const nodeEls = [...svgEl.querySelectorAll('.g-node[data-node-id]')];
      const setHover = nodeId => {
        if (!nodeId) {
          svgEl.classList.remove('has-hover');
          nodeEls.forEach(n => n.classList.remove('is-hover-focus'));
          linkEls.forEach(l => l.classList.remove('is-hover-focus'));
          return;
        }
        const related = new Set([nodeId]);
        // Two-hop walk so hovering any finding highlights its paragraph AND source, and vice versa
        for (let hop = 0; hop < 2; hop++) {
          linkEls.forEach(l => {
            if (related.has(l.dataset.from) || related.has(l.dataset.to)) {
              related.add(l.dataset.from);
              related.add(l.dataset.to);
            }
          });
        }
        svgEl.classList.add('has-hover');
        nodeEls.forEach(n => n.classList.toggle('is-hover-focus', related.has(n.dataset.nodeId)));
        linkEls.forEach(l => l.classList.toggle('is-hover-focus', related.has(l.dataset.from) && related.has(l.dataset.to)));
      };
      nodeEls.forEach(n => {
        n.addEventListener('mouseenter', () => setHover(n.dataset.nodeId));
        n.addEventListener('mouseleave', () => setHover(null));
      });
    }

    root.querySelectorAll('[data-select-finding]').forEach(el => {
      const pick = () => focus(el.dataset.selectFinding);
      el.addEventListener('click', pick);
      el.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); pick(); } });
    });
    const activate = (el, action) => {
      el.addEventListener('click', action);
      el.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); action(); }
      });
    };
    root.querySelectorAll('[data-locate]').forEach(el => activate(el, () => locate(el.dataset.locate)));
    root.querySelectorAll('[data-source]').forEach(el => activate(el, () => {
      const paragraphsOfSource = L.sources.find(s => s.key === el.dataset.source)?.paragraphs || [];
      const first = L.paragraphs.find(p => p.id === paragraphsOfSource[0]);
      if (first) locate(first.targetId);
    }));
    renderDetail(selectedData(data));
    highlightLinks();
  }

  function highlightLinks() {
    const svg = document.querySelector('#graph-canvas .graph-svg');
    if (!svg) return;
    svg.querySelectorAll('.g-link').forEach(path => path.classList.toggle('is-active',
      Boolean(S.selected) && (path.dataset.from === S.selected || path.dataset.to === S.selected)));
  }

  function focus(id, locateFirst = false) {
    S.selected = id;
    render();
    if (locateFirst) {
      const data = build();
      const item = data?.all.find(entry => entry.finding.id === id);
      if (item?.links[0]) locate(item.links[0].targetId);
    }
  }

  function setFilter(filter) {
    S.filter = filter;
    document.querySelectorAll('[data-graph-filter]').forEach(button => {
      button.classList.toggle('active', button.dataset.graphFilter === filter);
      button.setAttribute('aria-pressed', String(button.dataset.graphFilter === filter));
    });
    render();
  }

  function bind() {
    document.querySelectorAll('[data-graph-filter]').forEach(button => button.onclick = () => setFilter(button.dataset.graphFilter));
    const toggle = $('graph-only-anchored');
    if (toggle) toggle.onchange = () => { S.onlyAnchored = toggle.checked; render(); };
  }

  window.lunhengGraph = {render, focus, setFilter};
  bind();
})();
