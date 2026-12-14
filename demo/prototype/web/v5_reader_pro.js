'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const FIXED_SOURCE_IDS = new Set([
    'manuscript',
    'experiment.reported_accuracy',
    'experiment.train_ids',
    'experiment.test_rows',
  ]);

  /* Crisp 14x14 monochrome inline SVG icons (stroke="currentColor") */
  const ICON_TOC =
    '<svg class="v5-chrome-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M4 6h16M4 12h11M4 18h14"/></svg>';

  const ICON_SEARCH =
    '<svg class="v5-chrome-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>';

  const ICON_CITE =
    '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M10 13a5 5 0 0 0 7.07 0l2.83-2.83a5 5 0 0 0-7.07-7.07L11 4.93"/>' +
    '<path d="M14 11a5 5 0 0 0-7.07 0L4.1 13.83a5 5 0 0 0 7.07 7.07L13 19.07"/></svg>';

  const ICON_CHECK =
    '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M20 6L9 17l-5-5"/></svg>';

  const ICON_TOUR =
    '<svg class="v5-chrome-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<circle cx="12" cy="12" r="9"/><polygon points="10 8.5 16 12 10 15.5 10 8.5"/></svg>';

  const ICON_REBUTTAL =
    '<svg class="v5-chrome-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 7l8.5 6 8.5-6"/></svg>';

  const ICON_PATCH =
    '<svg class="v5-chrome-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5z"/></svg>';

  let tocOpen = false;
  let activeTocBlockId = null;
  let currentQuery = '';
  let searchHits = [];
  let currentHitIdx = -1;
  let searchDebounce = null;
  let isMutatingSource = false;
  let sourceObserver = null;
  let chromeObserver = null;

  function getState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function reducedMotion() {
    try {
      return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    } catch (_) {
      return false;
    }
  }

  function notify(msg) {
    if (typeof toast === 'function') {
      toast(msg);
      return;
    }
    const el = byId('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(notify._timer);
    notify._timer = setTimeout(() => { el.hidden = true; }, 3200);
  }

  async function copyToClipboard(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_) {
        // Fallback below
      }
    }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand('copy');
    } catch (_) {
      ok = false;
    }
    area.remove();
    return ok;
  }

  function resolveParagraphBlockId(ref) {
    if (typeof paragraphSourceId === 'function') return paragraphSourceId(ref);
    return (FIXED_SOURCE_IDS.has(ref) ? 'source-paragraph:' : 'src-') + ref;
  }

  function escapeRegex(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function stripLeadingDecorative(text) {
    return String(text || '')
      .replace(/^[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F\u200D\s]+/gu, '')
      .trim();
  }

  function normalizeSnippet(text, maxLen = 140) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    if (!clean) return '';
    return clean.length > maxLen ? clean.slice(0, maxLen - 1).trimEnd() + '…' : clean;
  }

  /* =========================================================================
   * Mount Reader Pro Controls (TOC Toggle + Live Search Bar + TOC Drawer)
   * ========================================================================= */
  function ensureReaderProUI() {
    const sourcePanel = document.querySelector('#review-tab .source-panel');
    const paneClip = sourcePanel?.querySelector('.pane-clip');
    if (!sourcePanel || !paneClip) return false;

    let bar = byId('v5-reader-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'v5-reader-bar';
      bar.className = 'v5-reader-bar';
      bar.setAttribute('role', 'region');
      bar.setAttribute('aria-label', '原稿目录大纲与实时检索');
      bar.innerHTML =
        `<button type="button" id="v5-toc-toggle" class="v5-toc-toggle" aria-expanded="false" aria-controls="v5-reader-toc" title="展开或收起原稿章节大纲">` +
          `${ICON_TOC}<span id="v5-toc-label">目录大纲 (0)</span>` +
        `</button>` +
        `<div id="v5-reader-search" class="v5-search-box" role="search" aria-label="原稿全文实时检索">` +
          `${ICON_SEARCH}` +
          `<input id="v5-reader-search-input" type="search" maxlength="200" autocomplete="off" spellcheck="false" placeholder="搜索原稿段落、数值或公式…" aria-label="在原稿中搜索">` +
          `<span id="v5-reader-search-count" class="v5-search-count" role="status" aria-live="polite"></span>` +
          `<div class="v5-search-nav">` +
            `<button type="button" id="v5-reader-search-prev" class="v5-search-nav-btn" title="上一处命中 (Shift + Enter)" aria-label="上一处命中" disabled>↑</button>` +
            `<button type="button" id="v5-reader-search-next" class="v5-search-nav-btn" title="下一处命中 (Enter)" aria-label="下一处命中" disabled>↓</button>` +
            `<button type="button" id="v5-reader-search-clear" class="v5-search-nav-btn" title="清除搜索 (Esc)" aria-label="清除搜索" hidden>×</button>` +
          `</div>` +
        `</div>`;
      sourcePanel.insertBefore(bar, paneClip);

      byId('v5-toc-toggle').addEventListener('click', () => toggleToc());

      const input = byId('v5-reader-search-input');
      input.addEventListener('input', () => {
        clearTimeout(searchDebounce);
        const val = input.value;
        searchDebounce = setTimeout(() => {
          search(val, {syncInput: false, scroll: true});
        }, 85);
      });
      input.addEventListener('keydown', ev => {
        if (ev.isComposing) return;
        if (ev.key === 'Enter') {
          ev.preventDefault();
          clearTimeout(searchDebounce);
          if (input.value.trim() !== currentQuery) {
            search(input.value, {syncInput: false, scroll: true});
          } else if (ev.shiftKey) {
            prevHit();
          } else {
            nextHit();
          }
        } else if (ev.key === 'Escape') {
          if (input.value) {
            ev.preventDefault();
            clearTimeout(searchDebounce);
            search('', {syncInput: true, scroll: false});
          } else {
            input.blur();
          }
        }
      });

      byId('v5-reader-search-prev').addEventListener('click', () => prevHit());
      byId('v5-reader-search-next').addEventListener('click', () => nextHit());
      byId('v5-reader-search-clear').addEventListener('click', () => {
        clearTimeout(searchDebounce);
        search('', {syncInput: true, scroll: false});
        byId('v5-reader-search-input')?.focus();
      });
    }

    let toc = byId('v5-reader-toc');
    if (!toc) {
      toc = document.createElement('nav');
      toc.id = 'v5-reader-toc';
      toc.className = 'v5-toc-drawer';
      toc.setAttribute('aria-label', '原稿章节大纲');
      toc.hidden = !tocOpen;
      sourcePanel.insertBefore(toc, paneClip);
    }

    // Keep ordering clean: #reader-smart-bar -> #v5-reader-bar -> #v5-reader-toc -> .pane-clip
    if (bar.nextElementSibling !== toc || toc.nextElementSibling !== paneClip) {
      sourcePanel.insertBefore(bar, paneClip);
      sourcePanel.insertBefore(toc, paneClip);
    }
    return true;
  }

  /* =========================================================================
   * Feature A: Non-Destructive In-Manuscript Live Search
   * ========================================================================= */
  function withSourceMutation(fn) {
    isMutatingSource = true;
    try {
      return fn();
    } finally {
      if (sourceObserver) sourceObserver.takeRecords();
      isMutatingSource = false;
    }
  }

  function clearSearchMarks() {
    const root = byId('source-content');
    if (!root) return;
    withSourceMutation(() => {
      const touchedParents = new Set();
      root.querySelectorAll('mark.v5-search-hit').forEach(mark => {
        const parent = mark.parentNode;
        if (!parent) return;
        parent.replaceChild(document.createTextNode(mark.textContent || ''), mark);
        touchedParents.add(parent);
      });
      touchedParents.forEach(parent => {
        try {
          parent.normalize();
        } catch (_) {
          // Ignore detached nodes
        }
      });
      root.querySelectorAll('.source-block.v5-search-reveal').forEach(block => {
        block.classList.remove('v5-search-reveal');
      });
    });
  }

  function shouldSkipTextNode(node) {
    if (!node || !node.nodeValue || !node.nodeValue.trim()) return true;
    const parent = node.parentElement;
    if (!parent) return true;
    if (parent.closest('.source-cite-bar, .copy-btn, .v5-cite-copy-btn, button, svg, script, style')) {
      return true;
    }
    return false;
  }

  function applySearchHighlights(query) {
    const root = byId('source-content');
    if (!root || !query) return [];
    const regex = new RegExp(escapeRegex(query), 'gi');
    const created = [];

    withSourceMutation(() => {
      const blocks = root.querySelectorAll('.source-block');
      blocks.forEach(block => {
        const textNodes = [];
        const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
        let node = walker.nextNode();
        while (node) {
          if (!shouldSkipTextNode(node)) textNodes.push(node);
          node = walker.nextNode();
        }

        for (const textNode of textNodes) {
          const text = textNode.nodeValue || '';
          regex.lastIndex = 0;
          let match = regex.exec(text);
          if (!match) continue;

          const frag = document.createDocumentFragment();
          let cursor = 0;
          while (match) {
            if (match.index > cursor) {
              frag.appendChild(document.createTextNode(text.slice(cursor, match.index)));
            }
            const mark = document.createElement('mark');
            mark.className = 'v5-search-hit';
            mark.dataset.v5HitIdx = String(created.length);
            mark.textContent = match[0];
            frag.appendChild(mark);
            created.push(mark);

            cursor = match.index + match[0].length;
            if (match[0].length === 0) regex.lastIndex += 1;
            match = regex.exec(text);
          }
          if (cursor < text.length) {
            frag.appendChild(document.createTextNode(text.slice(cursor)));
          }
          textNode.parentNode?.replaceChild(frag, textNode);
        }
      });
    });

    return created;
  }

  function updateSearchControls() {
    const countEl = byId('v5-reader-search-count');
    const prevBtn = byId('v5-reader-search-prev');
    const nextBtn = byId('v5-reader-search-next');
    const clearBtn = byId('v5-reader-search-clear');
    const hasQuery = currentQuery.length > 0;
    const total = searchHits.length;

    if (clearBtn) clearBtn.hidden = !hasQuery;
    if (prevBtn) prevBtn.disabled = total === 0;
    if (nextBtn) nextBtn.disabled = total === 0;

    if (!countEl) return;
    if (!hasQuery) {
      countEl.textContent = '';
      countEl.classList.remove('is-empty');
    } else if (total === 0) {
      countEl.textContent = '0 / 0';
      countEl.classList.add('is-empty');
    } else {
      countEl.textContent = `${currentHitIdx + 1} / ${total}`;
      countEl.classList.remove('is-empty');
    }
  }

  function activateHit(index, shouldScroll = true) {
    if (searchHits.some(h => !h || !h.isConnected)) {
      searchHits = searchHits.filter(h => h && h.isConnected);
    }
    if (!searchHits.length) {
      currentHitIdx = -1;
      updateSearchControls();
      return -1;
    }

    const prev = searchHits[currentHitIdx];
    if (prev) {
      prev.classList.remove('is-current');
      prev.closest('.source-block')?.classList.remove('v5-search-reveal');
    }

    const total = searchHits.length;
    currentHitIdx = ((index % total) + total) % total;
    const hit = searchHits[currentHitIdx];
    if (hit && hit.isConnected) {
      hit.classList.add('is-current');
      const block = hit.closest('.source-block');
      if (block && block.classList.contains('lh-cited-hidden')) {
        block.classList.add('v5-search-reveal');
      }
      if (shouldScroll) {
        hit.scrollIntoView({
          behavior: reducedMotion() ? 'auto' : 'smooth',
          block: 'center',
        });
      }
    }
    updateSearchControls();
    return currentHitIdx;
  }

  function search(query, options = {}) {
    ensureReaderProUI();
    const {syncInput = true, scroll = true} = options;
    const trimmed = String(query ?? '').trim();
    currentQuery = trimmed;

    const input = byId('v5-reader-search-input');
    if (syncInput && input && input.value !== trimmed) {
      input.value = trimmed;
    }

    clearSearchMarks();
    searchHits = [];
    currentHitIdx = -1;

    if (!trimmed) {
      updateSearchControls();
      return {query: '', total: 0, current: -1};
    }

    searchHits = applySearchHighlights(trimmed);
    if (searchHits.length > 0) {
      activateHit(0, scroll);
    } else {
      updateSearchControls();
    }
    return {query: trimmed, total: searchHits.length, current: currentHitIdx};
  }

  function nextHit() {
    if (!searchHits.length) {
      if (currentQuery) return search(currentQuery, {syncInput: false, scroll: true}).current;
      return -1;
    }
    return activateHit(currentHitIdx + 1, true);
  }

  function prevHit() {
    if (!searchHits.length) {
      if (currentQuery) return search(currentQuery, {syncInput: false, scroll: true}).current;
      return -1;
    }
    return activateHit(currentHitIdx - 1, true);
  }

  /* =========================================================================
   * Feature B: Collapsible Manuscript Section Outline TOC (#v5-reader-toc)
   * ========================================================================= */
  function cleanHeadingText(raw) {
    let text = String(raw || '').replace(/\s+/g, ' ').trim();
    const latex = text.match(/^\\(?:part|chapter|section|subsection|subsubsection)\*?\{(.+)\}$/);
    if (latex) text = latex[1].trim();
    const md = text.match(/^#{1,4}\s+(.+)$/);
    if (md) text = md[1].trim();
    return text;
  }

  function inferHeadingLevel(raw) {
    const t = String(raw || '').trim();
    if (/^\\subsubsection/i.test(t) || /^###+\s+/.test(t)) return 3;
    if (/^\\subsection/i.test(t) || /^##\s+/.test(t)) return 2;
    const numbered = t.match(/^(\d+(?:\.\d+){0,3})\b/);
    if (numbered) {
      const depth = numbered[1].split('.').length;
      return Math.min(3, Math.max(1, depth));
    }
    return 1;
  }

  function isHeadingParagraph(para) {
    if (!para || typeof para !== 'object') return false;
    if (para.kind === 'heading') return true;
    if (para.kind === 'table' || para.kind === 'reference' || para.kind === 'caption') return false;

    const text = String(para.text || '').trim();
    if (!text || text.length > 100 || text.includes('\n')) return false;
    if (/^\\(part|chapter|section|subsection|subsubsection)\*?\{.+\}/.test(text)) return true;
    if (/^#{1,4}\s+\S/.test(text)) return true;
    if (/[。！？.!?]$/.test(text)) return false;

    if (/^\d+(?:\.\d+){0,2}[\s.)、]+[A-Za-z\u4e00-\u9fa5].{1,78}$/.test(text)) return true;
    if (/^(Abstract|Introduction|Related Work|Background|Method|Methods|Methodology|Approach|Experiments?|Experimental Setup|Evaluation|Results?|Analysis|Discussion|Limitations?|Conclusion|Conclusions|Ethics Statement|Acknowledgments?|References|Appendix|摘要|引言|绪论|相关工作|研究背景|方法|实验|实验结果|讨论|局限性|结论|参考文献|附录)$/i.test(text)) {
      return true;
    }
    return false;
  }

  function buildFindingsByBlockId() {
    const map = new Map();
    const st = getState();
    const findings = st.review && !st.dirty && Array.isArray(st.review.findings) ? st.review.findings : [];

    for (const f of findings) {
      const seenBlocks = new Set();
      for (const anchor of (f.anchors || [])) {
        let blockId = null;
        if (typeof findingSourceTarget === 'function') {
          const el = findingSourceTarget(anchor);
          if (el?.id) blockId = el.id;
        }
        if (!blockId) {
          const pRef = typeof paragraphAnchorRef === 'function'
            ? paragraphAnchorRef(anchor)
            : (anchor.paragraph_id || (anchor.kind === 'paragraph' ? anchor.ref : null));
          if (pRef) blockId = resolveParagraphBlockId(pRef);
        }
        if (!blockId || seenBlocks.has(blockId)) continue;
        seenBlocks.add(blockId);
        if (!map.has(blockId)) map.set(blockId, []);
        map.get(blockId).push(f);
      }
    }
    return map;
  }

  function extractTocEntries() {
    const st = getState();
    const paragraphs = Array.isArray(st.input?.manuscript?.paragraphs) ? st.input.manuscript.paragraphs : [];
    const findingsByBlock = buildFindingsByBlockId();
    const entries = [];

    // 1. Collect explicit and inferred headings from manuscript paragraphs
    const headingIndices = [];
    for (let i = 0; i < paragraphs.length; i++) {
      if (isHeadingParagraph(paragraphs[i])) headingIndices.push(i);
    }

    if (headingIndices.length > 0) {
      // Include a leading anchor entry if early paragraphs before heading[0] hold findings or title
      if (headingIndices[0] > 0) {
        const preFindings = new Map();
        for (let i = 0; i < headingIndices[0]; i++) {
          const bid = resolveParagraphBlockId(paragraphs[i].id);
          for (const f of (findingsByBlock.get(bid) || [])) preFindings.set(f.id, f);
        }
        for (const f of (findingsByBlock.get('src-manuscript') || [])) preFindings.set(f.id, f);
        const firstBlockId = byId('src-manuscript') ? 'src-manuscript' : resolveParagraphBlockId(paragraphs[0].id);
        entries.push({
          blockId: firstBlockId,
          paraId: paragraphs[0]?.id || 'top',
          title: normalizeSnippet(st.input?.manuscript?.title || '文首与摘要', 54) || '文首与摘要',
          level: 1,
          page: Number.isInteger(paragraphs[0]?.page) ? paragraphs[0].page : null,
          findingCount: preFindings.size,
          hasHigh: [...preFindings.values()].some(f => f.severity === 'high' || f.status === 'confirmed'),
        });
      }

      for (let h = 0; h < headingIndices.length; h++) {
        const startIdx = headingIndices[h];
        const endIdx = h + 1 < headingIndices.length ? headingIndices[h + 1] : paragraphs.length;
        const p = paragraphs[startIdx];
        const blockId = resolveParagraphBlockId(p.id);
        const sectionFindings = new Map();

        for (let i = startIdx; i < endIdx; i++) {
          const bid = resolveParagraphBlockId(paragraphs[i].id);
          for (const f of (findingsByBlock.get(bid) || [])) sectionFindings.set(f.id, f);
        }

        entries.push({
          blockId,
          paraId: p.id,
          title: normalizeSnippet(cleanHeadingText(p.text), 62) || `§${p.id}`,
          level: inferHeadingLevel(p.text),
          page: Number.isInteger(p.page) ? p.page : null,
          findingCount: sectionFindings.size,
          hasHigh: [...sectionFindings.values()].some(f => f.severity === 'high' || f.status === 'confirmed'),
        });
      }
      return entries;
    }

    // 2. Fallback for short manuscripts without explicit section headings: inspect DOM headings & built-in blocks
    const root = byId('source-content');
    if (!root) return entries;
    root.querySelectorAll('.source-block').forEach(block => {
      if (!block.id) return;
      const heading = block.querySelector('h1, h2, h3');
      const isBuiltin = block.id === 'src-manuscript' || block.id.startsWith('src-experiment.');
      if (!heading && !isBuiltin) return;

      const label = heading
        ? heading.textContent.trim()
        : (block.querySelector('.ref')?.textContent.trim() || block.id.replace(/^src-/, ''));
      const hits = findingsByBlock.get(block.id) || [];
      entries.push({
        blockId: block.id,
        paraId: block.id.replace(/^(?:src-|source-paragraph:)/, ''),
        title: normalizeSnippet(label, 58),
        level: block.id === 'src-manuscript' ? 1 : 2,
        page: null,
        findingCount: hits.length,
        hasHigh: hits.some(f => f.severity === 'high' || f.status === 'confirmed'),
      });
    });

    return entries;
  }

  function jumpToSection(blockId) {
    const target = byId(blockId);
    if (!target) {
      notify('当前原稿中未找到对应章节区块');
      return false;
    }
    if (target.classList.contains('lh-cited-hidden')) {
      target.classList.add('v5-search-reveal');
    }
    activeTocBlockId = blockId;

    const toc = byId('v5-reader-toc');
    if (toc) {
      toc.querySelectorAll('.v5-toc-item').forEach(btn => {
        btn.classList.toggle('is-active', btn.dataset.tocTarget === blockId);
      });
    }

    target.scrollIntoView({
      behavior: reducedMotion() ? 'auto' : 'smooth',
      block: 'start',
    });
    target.classList.remove('v5-toc-jump-flash');
    void target.offsetWidth;
    target.classList.add('v5-toc-jump-flash');
    clearTimeout(target._v5JumpTimer);
    target._v5JumpTimer = setTimeout(() => target.classList.remove('v5-toc-jump-flash'), 1600);

    target.tabIndex = -1;
    target.focus({preventScroll: true});

    if (window.innerWidth <= 640 && tocOpen) {
      toggleToc(false);
    }
    return true;
  }

  function buildToc() {
    ensureReaderProUI();
    const labelEl = byId('v5-toc-label');
    const tocEl = byId('v5-reader-toc');
    const toggleBtn = byId('v5-toc-toggle');
    if (!tocEl || !toggleBtn) return;

    const entries = extractTocEntries();
    if (labelEl) labelEl.textContent = `目录大纲 (${entries.length})`;

    const sectionsWithFindings = entries.filter(e => e.findingCount > 0).length;
    if (!entries.length) {
      tocEl.innerHTML =
        `<div class="v5-toc-head"><strong>章节目录大纲</strong><button type="button" class="v5-toc-close" aria-label="收起目录大纲">收起</button></div>` +
        `<p class="v5-toc-empty">当前稿件暂无可提取的章节标题。</p>`;
    } else {
      const itemsHtml = entries.map(entry => {
        const levelClass = entry.level >= 3 ? ' v5-toc-l3' : entry.level === 2 ? ' v5-toc-l2' : '';
        const activeClass = entry.blockId === activeTocBlockId ? ' is-active' : '';
        const refText = entry.page ? `p.${entry.page}` : `§${entry.paraId}`;
        const badgeHtml = entry.findingCount > 0
          ? `<span class="v5-toc-findings${entry.hasHigh ? ' is-high' : ''}" title="本章节关联 ${entry.findingCount} 条核查工单"><i class="v5-toc-dot" aria-hidden="true"></i>${entry.findingCount}</span>`
          : '';
        return (
          `<li><button type="button" class="v5-toc-item${levelClass}${activeClass}" data-toc-target="${esc(entry.blockId)}" title="${esc(entry.title)}">` +
            `<span class="v5-toc-title">${esc(entry.title)}</span>` +
            `<span class="v5-toc-meta"><span class="v5-toc-ref">${esc(refText)}</span>${badgeHtml}</span>` +
          `</button></li>`
        );
      }).join('');

      const metaSummary = sectionsWithFindings > 0
        ? `共 ${entries.length} 节 · ${sectionsWithFindings} 节涉证`
        : `共 ${entries.length} 节`;

      tocEl.innerHTML =
        `<div class="v5-toc-head"><span><strong>章节大纲</strong> · ${esc(metaSummary)}</span><button type="button" class="v5-toc-close" aria-label="收起目录大纲">收起</button></div>` +
        `<ol class="v5-toc-list">${itemsHtml}</ol>`;
    }

    tocEl.querySelector('.v5-toc-close')?.addEventListener('click', () => toggleToc(false));
    tocEl.querySelectorAll('[data-toc-target]').forEach(btn => {
      btn.addEventListener('click', () => jumpToSection(btn.dataset.tocTarget));
    });
    tocEl.hidden = !tocOpen;
    toggleBtn.setAttribute('aria-expanded', String(tocOpen));
  }

  function toggleToc(forceOpen) {
    ensureReaderProUI();
    tocOpen = typeof forceOpen === 'boolean' ? forceOpen : !tocOpen;
    const tocEl = byId('v5-reader-toc');
    const toggleBtn = byId('v5-toc-toggle');
    if (tocEl) tocEl.hidden = !tocOpen;
    if (toggleBtn) toggleBtn.setAttribute('aria-expanded', String(tocOpen));
    if (tocOpen) buildToc();
    return tocOpen;
  }

  /* =========================================================================
   * Feature C: One-Click Verbatim Academic Cite Copy (引用坐标)
   * ========================================================================= */
  function formatParagraphLocator(para) {
    const loc = para?.locator || {};
    if (loc.source_path && Number.isInteger(loc.line_start)) {
      const lines = Number.isInteger(loc.line_end) && loc.line_end !== loc.line_start
        ? `L${loc.line_start}-${loc.line_end}`
        : `L${loc.line_start}`;
      return `${loc.source_path}:${lines}`;
    }
    if (Number.isInteger(loc.line_start)) {
      return Number.isInteger(loc.line_end) && loc.line_end !== loc.line_start
        ? `L${loc.line_start}-${loc.line_end}`
        : `L${loc.line_start}`;
    }
    if (loc.kind === 'docx-paragraph' && Number.isInteger(loc.paragraph)) {
      return `Word:P${loc.paragraph}`;
    }
    if (loc.kind === 'docx-table' && Number.isInteger(loc.table)) {
      return `Word:Table${loc.table}`;
    }
    if (Number.isInteger(para?.page)) {
      return `p.${para.page}`;
    }
    return '';
  }

  function extractBlockPlainText(block) {
    const clone = block.cloneNode(true);
    clone.querySelectorAll('.copy-btn, .v5-cite-copy-btn, .source-cite-bar, .ref').forEach(el => el.remove());
    return normalizeSnippet(clone.textContent || '', 140);
  }

  function buildCitationPointer(block) {
    const st = getState();
    const id = block.id || '';
    const para = (st.input?.manuscript?.paragraphs || []).find(
      p => p && p.id && resolveParagraphBlockId(p.id) === id
    );
    if (para) {
      const locSuffix = formatParagraphLocator(para);
      const header = `[§${para.id}${locSuffix ? ' · ' + locSuffix : ''}]`;
      const excerpt = normalizeSnippet(para.text, 140);
      return {header, full: excerpt ? `${header} "${excerpt}"` : header};
    }

    const ref = (st.input?.references || []).find(
      r => r && r.id && `source-reference:${r.id}` === id
    );
    if (ref) {
      const header = `[Ref ${ref.id}${ref.doi ? ' · ' + ref.doi : ''}]`;
      const excerpt = normalizeSnippet(ref.title || extractBlockPlainText(block), 140);
      return {header, full: excerpt ? `${header} "${excerpt}"` : header};
    }

    const refBadge = block.querySelector(':scope > .ref')?.textContent.trim();
    const shortId = id.replace(/^(?:src-|source-paragraph:|source-reference:)/, '') || 'source';
    const header = `[${refBadge || '§' + shortId}]`;
    const excerpt = extractBlockPlainText(block);
    return {header, full: excerpt ? `${header} "${excerpt}"` : header};
  }

  function injectCiteCopyButtons() {
    const root = byId('source-content');
    if (!root) return;

    withSourceMutation(() => {
      root.querySelectorAll('.source-block').forEach(block => {
        if (block.querySelector(':scope > .v5-cite-copy-btn')) return;
        if (!(block.textContent || '').trim()) return;

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'v5-cite-copy-btn';
        btn.setAttribute('aria-label', '复制此段引用坐标');
        btn.title = '复制学术引用坐标';
        btn.innerHTML = `${ICON_CITE}<span class="v5-cite-copy-label">引用坐标</span>`;

        btn.addEventListener('click', async ev => {
          ev.preventDefault();
          ev.stopPropagation();
          const {header, full} = buildCitationPointer(block);
          const ok = await copyToClipboard(full);
          if (ok) {
            btn.classList.add('is-copied');
            btn.innerHTML = `${ICON_CHECK}<span class="v5-cite-copy-label">已复制</span>`;
            notify(`已复制引用坐标：${header}`);
            clearTimeout(btn._v5CopiedTimer);
            btn._v5CopiedTimer = setTimeout(() => {
              btn.classList.remove('is-copied');
              btn.innerHTML = `${ICON_CITE}<span class="v5-cite-copy-label">引用坐标</span>`;
            }, 1500);
          } else {
            notify('复制失败：请手动选中文本后按 Ctrl + C');
          }
        });

        block.appendChild(btn);
      });
    });
  }

  /* =========================================================================
   * Feature D: Progressive Chrome Icon Polish (Monochrome 14x14 SVGs)
   * ========================================================================= */
  function polishChromeIcons() {
    // 1. #open-judge-tour: preserve .lh-tour-ico and .lh-tour-label ("评委导览")
    const tourBtn = byId('open-judge-tour');
    if (tourBtn) {
      const ico = tourBtn.querySelector('.lh-tour-ico');
      if (ico && !ico.querySelector('svg.v5-chrome-icon')) {
        ico.innerHTML = ICON_TOUR;
        tourBtn.dataset.v5IconPolished = '1';
      } else if (!ico && !tourBtn.querySelector('svg.v5-chrome-icon')) {
        const label = stripLeadingDecorative(tourBtn.textContent) || '评委导览';
        tourBtn.innerHTML = `<span class="lh-tour-ico" aria-hidden="true">${ICON_TOUR}</span><span class="lh-tour-label">${esc(label)}</span>`;
        tourBtn.dataset.v5IconPolished = '1';
      }
    }

    // 2. #open-rebuttal-studio: preserve exact Chinese text ("审稿回复信")
    const rebuttalBtn = byId('open-rebuttal-studio');
    if (rebuttalBtn && !rebuttalBtn.querySelector('svg.v5-chrome-icon')) {
      const label = stripLeadingDecorative(rebuttalBtn.textContent) || '审稿回复信';
      rebuttalBtn.innerHTML = `${ICON_REBUTTAL}<span>${esc(label)}</span>`;
      rebuttalBtn.dataset.v5IconPolished = '1';
    }

    // 3. #open-patch-workbench: preserve exact Chinese text ("沙盒试修")
    const patchBtn = byId('open-patch-workbench');
    if (patchBtn && !patchBtn.querySelector('svg.v5-chrome-icon')) {
      const label = stripLeadingDecorative(patchBtn.textContent) || '沙盒试修';
      patchBtn.innerHTML = `${ICON_PATCH}<span>${esc(label)}</span>`;
      patchBtn.dataset.v5IconPolished = '1';
    }
  }

  /* =========================================================================
   * Lifecycle, Observers & Public API
   * ========================================================================= */
  function refresh() {
    ensureReaderProUI();
    polishChromeIcons();
    buildToc();
    injectCiteCopyButtons();
    if (currentQuery) {
      search(currentQuery, {syncInput: false, scroll: false});
    }
  }

  function boot() {
    refresh();

    const sourceRoot = byId('source-content');
    if (sourceRoot && !sourceObserver) {
      sourceObserver = new MutationObserver(() => {
        if (isMutatingSource) return;
        queueMicrotask(() => {
          buildToc();
          injectCiteCopyButtons();
          if (currentQuery) {
            search(currentQuery, {syncInput: false, scroll: false});
          }
        });
      });
      sourceObserver.observe(sourceRoot, {childList: true});
    }

    if (!chromeObserver) {
      chromeObserver = new MutationObserver(() => {
        polishChromeIcons();
      });
      const actionBar = document.querySelector('#review-tab .action-bar');
      const cmdActions = document.querySelector('.command-bar .cmd-actions');
      if (actionBar) chromeObserver.observe(actionBar, {childList: true});
      if (cmdActions) chromeObserver.observe(cmdActions, {childList: true});
    }

    // One-shot late check in case sibling scripts mount controls after DOMContentLoaded
    setTimeout(polishChromeIcons, 120);
  }

  window.addEventListener('lunheng:state', () => {
    queueMicrotask(refresh);
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, {once: true});
  } else {
    boot();
  }

  window.lunhengReaderPro = {
    search,
    nextHit,
    prevHit,
    toggleToc,
    refresh,
  };
})();
