(() => {
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const rippleTargets = '.btn, .nav, .journey-steps button, .filter, .text-btn, .file-label, .manuscript-picker';
  const shortcutTabs = ['review', 'evidence', 'counter', 'changes', 'workflow', 'history', 'about', 'graph', 'overview'];
  const keycaps = [...document.querySelectorAll('kbd[data-key]')];

  const navButtons = [...document.querySelectorAll('.sidebar .nav[data-tab]')];
  navButtons.forEach((button, index) => {
    const shortcut = `Alt+${index + 1}`;
    button.dataset.shortcut = `Alt ${index + 1}`;
    button.setAttribute('aria-keyshortcuts', shortcut);
    button.title = `切换到${button.textContent.trim()}（${shortcut.replace('+', ' + ')}）`;
  });

  function addRipple(target, clientX, clientY) {
    if (reduceMotion.matches || target.disabled || target.getAttribute('aria-disabled') === 'true') return;
    const rect = target.getBoundingClientRect();
    const ripple = document.createElement('span');
    ripple.className = 'ink-ripple';
    ripple.setAttribute('aria-hidden', 'true');
    ripple.style.left = `${clientX == null ? rect.width / 2 : clientX - rect.left}px`;
    ripple.style.top = `${clientY == null ? rect.height / 2 : clientY - rect.top}px`;
    target.append(ripple);
    ripple.addEventListener('animationend', () => ripple.remove(), {once: true});
  }

  document.addEventListener('pointerdown', event => {
    const target = event.target.closest?.(rippleTargets);
    if (target) addRipple(target, event.clientX, event.clientY);
  }, {passive: true});

  document.addEventListener('click', event => {
    if (event.detail !== 0) return;
    const target = event.target.closest?.(rippleTargets);
    if (target) addRipple(target, null, null);
  });

  function pressKeycap(key) {
    keycaps.filter(cap => cap.dataset.key === key).forEach(cap => cap.classList.add('is-pressed'));
  }

  function releaseKeycap(key) {
    keycaps.filter(cap => cap.dataset.key === key).forEach(cap => cap.classList.remove('is-pressed'));
  }

  document.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if (event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey && /^[1-9]$/.test(event.key)
        && !document.querySelector('dialog[open]')
        && !event.target.closest?.('input, textarea, select, [contenteditable="true"]')) {
      const tab = shortcutTabs[Number(event.key) - 1];
      const button = navButtons.find(item => item.dataset.tab === tab);
      if (button) {
        event.preventDefault();
        button.click();
        return;
      }
    }
    const key = event.key.toLowerCase();
    if (['j', 'k', 'l', 'enter'].includes(key)) pressKeycap(key);
  });

  document.addEventListener('keyup', event => releaseKeycap(event.key.toLowerCase()));
  window.addEventListener('blur', () => keycaps.forEach(cap => cap.classList.remove('is-pressed')));

  // ---------- Round 2: copy, palette, dialog focus ----------
  const COPY_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/></svg>';

  function say(message) {
    try { toast(message); } catch (error) { /* toast is optional during early boot */ }
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise((resolve, reject) => {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
      document.body.append(area);
      area.select();
      try { document.execCommand('copy') ? resolve() : reject(new Error('copy')); } catch (error) { reject(error); }
      area.remove();
    });
  }

  function addCopyButtons(root = document) {
    root.querySelectorAll('.source-block, pre, .hash').forEach(host => {
      if (host.closest('.palette') || host.querySelector(':scope > .copy-btn')) return;
      if (host.tagName === 'CODE' && host.closest('pre')) return;
      if (!(host.textContent || '').trim()) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'copy-btn';
      button.setAttribute('aria-label', '复制此段文字');
      button.title = '复制';
      button.innerHTML = COPY_ICON;
      button.addEventListener('click', async event => {
        event.preventDefault();
        event.stopPropagation();
        const clone = host.cloneNode(true);
        clone.querySelectorAll('.copy-btn').forEach(node => node.remove());
        try {
          await copyText((clone.innerText || clone.textContent || '').trim());
          button.classList.add('copied');
          say('已复制到剪贴板');
          setTimeout(() => button.classList.remove('copied'), 1400);
        } catch (error) {
          say('复制失败：请手动选中文本后按 Ctrl + C');
        }
      });
      host.append(button);
    });
    // A DOI or a path copies on click; running prose inside <code> stays inert.
    root.querySelectorAll('code').forEach(code => {
      if (code.closest('pre, .palette') || code.dataset.copyable) return;
      const text = (code.textContent || '').trim();
      if (text.length < 6 || /\s/.test(text)) return;
      code.dataset.copyable = 'true';
      code.tabIndex = 0;
      code.title = '点击复制';
      code.setAttribute('aria-label', '复制：' + text);
    });
  }

  document.addEventListener('click', async event => {
    const code = event.target.closest?.('code[data-copyable]');
    if (!code) return;
    event.preventDefault();
    try {
      await copyText((code.textContent || '').trim());
      say('已复制：' + (code.textContent || '').trim());
    } catch (error) {
      say('复制失败：请手动选中后按 Ctrl + C');
    }
  });
  document.addEventListener('keydown', async event => {
    const code = event.target.closest?.('code[data-copyable]');
    if (!code || (event.key !== 'Enter' && event.key !== ' ')) return;
    event.preventDefault();
    try {
      await copyText((code.textContent || '').trim());
      say('已复制：' + (code.textContent || '').trim());
    } catch (error) {
      say('复制失败：请手动选中后按 Ctrl + C');
    }
  });

  const copyObserver = new MutationObserver(() => requestAnimationFrame(() => addCopyButtons()));
  copyObserver.observe(document.body, {childList: true, subtree: true});
  addCopyButtons();

  // Native dialogs return focus to the control that opened them.
  let dialogTrigger = null;
  document.addEventListener('click', event => {
    const trigger = event.target.closest?.('[aria-haspopup="dialog"]');
    if (trigger) dialogTrigger = trigger;
  }, true);
  document.addEventListener('close', event => {
    const dialog = event.target;
    if (!(dialog instanceof HTMLDialogElement) || !dialogTrigger || !dialogTrigger.isConnected) return;
    dialogTrigger.focus({preventScroll: true});
  }, true);

  // Quick search: pages, current tickets and saved sessions.
  const TAB_LABELS = {
    review: '证据预审', evidence: '联网与模型', counter: '全文反证', changes: '修订对照',
    workflow: '作者复核任务', history: '复审记录', about: '使用说明', graph: '证据图谱', overview: '质量总览',
  };
  const palette = document.createElement('div');
  palette.className = 'palette';
  palette.id = 'lunheng-palette';
  palette.hidden = true;
  palette.innerHTML = `<div class="palette-panel" role="dialog" aria-modal="true" aria-label="快速搜索">
      <input id="palette-input" type="search" placeholder="搜索页面、工单或会话…" autocomplete="off"
             aria-controls="palette-results" aria-describedby="palette-hint">
      <ul class="palette-list" id="palette-results" role="listbox" aria-label="搜索结果"></ul>
      <p class="palette-hint" id="palette-hint">↑ ↓ 选择 · Enter 打开 · Esc 关闭</p>
    </div>`;
  document.body.append(palette);
  const paletteInput = palette.querySelector('#palette-input');
  const paletteList = palette.querySelector('#palette-results');
  const paletteHint = palette.querySelector('#palette-hint');
  const paletteTrigger = document.querySelector('#open-palette');
  const escapeHtml = value => String(value).replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
  let paletteItems = [];
  let paletteIndex = 0;
  let paletteReturnFocus = null;
  let sessionIndex = {at: 0, items: []};

  async function loadSessionIndex() {
    if (Date.now() - sessionIndex.at < 60000 && sessionIndex.items.length) return sessionIndex.items;
    try {
      const result = await api('/api/sessions');
      sessionIndex = {at: Date.now(), items: Array.isArray(result.sessions) ? result.sessions : []};
    } catch (error) { /* keep the last index; the palette still lists pages and tickets */ }
    return sessionIndex.items;
  }

  function paletteEntries() {
    const entries = Object.entries(TAB_LABELS).map(([tab, label], index) => ({
      kind: '页面', label, meta: 'Alt+' + (index + 1),
      run: () => showTab(tab),
    }));
    const findings = (typeof state !== 'undefined' && state.review && !state.dirty) ? state.review.findings : [];
    if (findings.length) {
      const high = findings.find(finding => finding.severity === 'high' && !['resolved', 'clear'].includes(finding.status));
      if (high) entries.push({kind: '操作', label: '定位高风险未决工单', meta: high.id, run: () => jumpToFinding(high.id)});
      entries.push({kind: '操作', label: '预览作者报告', meta: '同一已验证会话', run: () => window.openAuthorReportPreview($('author-report'))});
      entries.push({kind: '操作', label: '保存当前会话', meta: '写入本机档案', run: () => {
        showTab('history');
        if (!$('save-session').disabled) $('save-session').click();
      }});
      entries.push({kind: '操作', label: '查看完整证据链', meta: '规则 / 模型 / 作者', run: () => showTab('graph')});
    }
    findings.forEach(finding => entries.push({
      kind: '工单', label: finding.title || finding.id,
      meta: `${finding.id} · ${(typeof FINDING_LABELS !== 'undefined' ? FINDING_LABELS[finding.status] : '') || finding.status}`,
      run: () => jumpToFinding(finding.id),
    }));
    sessionIndex.items.forEach(session => entries.push({
      kind: '会话', label: session.title || '未命名稿件', meta: `第 ${session.version} 版`,
      run: () => filterSessions(session.title || ''),
    }));
    return entries;
  }

  function jumpToFinding(id) {
    if (typeof setFilter === 'function') setFilter('all');
    else if (typeof state !== 'undefined') state.filter = 'all';
    const search = $('finding-search');
    if (search) { search.value = ''; search.dispatchEvent(new Event('input', {bubbles: true})); }
    showTab('review');
    if (typeof renderFindings === 'function') renderFindings();
    requestAnimationFrame(() => {
      const card = document.querySelector(`.finding[data-finding="${CSS.escape(id)}"]`);
      if (!card) { say('未找到该工单，可能已随材料更新'); return; }
      const details = card.querySelector('details');
      if (details) details.open = true;
      card.setAttribute('tabindex', '-1');
      card.scrollIntoView({block: 'center', behavior: reduceMotion.matches ? 'auto' : 'smooth'});
      card.focus({preventScroll: true});
    });
  }

  function filterSessions(title) {
    showTab('history');
    const search = $('session-search');
    if (!search) return;
    search.value = title;
    search.dispatchEvent(new Event('input', {bubbles: true}));
    search.focus();
    say('已按标题筛选复审记录');
  }

  function renderPalette() {
    const query = paletteInput.value.trim().toLocaleLowerCase();
    paletteItems = paletteEntries()
      .filter(entry => !query || `${entry.kind} ${entry.label} ${entry.meta}`.toLocaleLowerCase().includes(query))
      .slice(0, 40);
    paletteIndex = Math.min(paletteIndex, Math.max(0, paletteItems.length - 1));
    paletteList.innerHTML = paletteItems.length ? paletteItems.map((entry, index) => `
      <li class="palette-item" role="option" id="palette-item-${index}" aria-selected="${index === paletteIndex}">
        <span class="palette-kind">${entry.kind}</span><span>${escapeHtml(entry.label)}</span>
        <small>${escapeHtml(entry.meta || '')}</small></li>`).join('')
      : '<li class="palette-empty" role="option" aria-disabled="true">没有匹配结果。试试“工单”“页面”，或先保存一个会话。</li>';
    paletteList.querySelectorAll('.palette-item').forEach((item, index) => {
      item.addEventListener('mousedown', event => { event.preventDefault(); runPaletteEntry(index); });
    });
    paletteInput.setAttribute('aria-activedescendant', paletteItems.length ? `palette-item-${paletteIndex}` : '');
    paletteHint.textContent = paletteItems.length
      ? `↑ ↓ 选择 · Enter 打开 · Esc 关闭 · 共 ${paletteItems.length} 项`
      : 'Esc 关闭';
  }

  function runPaletteEntry(index) {
    const entry = paletteItems[index];
    if (!entry) return;
    closePalette();
    entry.run();
  }

  async function openPalette() {
    if (document.querySelector('dialog[open]')) return;
    paletteReturnFocus = document.activeElement;
    palette.hidden = false;
    paletteInput.value = '';
    paletteIndex = 0;
    renderPalette();
    const gap = window.innerWidth - document.documentElement.clientWidth;
    if (gap > 0) document.body.style.paddingRight = gap + 'px';
    document.body.style.overflow = 'hidden';
    paletteInput.focus();
    paletteTrigger?.setAttribute('aria-expanded', 'true');
    await loadSessionIndex();
    if (!palette.hidden) renderPalette();
  }

  function closePalette() {
    if (palette.hidden) return;
    palette.hidden = true;
    document.body.style.overflow = '';
    document.body.style.paddingRight = '';
    paletteTrigger?.setAttribute('aria-expanded', 'false');
    if (paletteReturnFocus && paletteReturnFocus.isConnected) paletteReturnFocus.focus({preventScroll: true});
  }

  palette.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); closePalette(); }
    else if (event.key === 'Tab') { event.preventDefault(); }
    else if (event.key === 'ArrowDown') { event.preventDefault(); paletteIndex = Math.min(paletteIndex + 1, paletteItems.length - 1); renderPalette(); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); paletteIndex = Math.max(paletteIndex - 1, 0); renderPalette(); }
    else if (event.key === 'Enter') { event.preventDefault(); runPaletteEntry(paletteIndex); }
  });
  paletteInput.addEventListener('input', () => { paletteIndex = 0; renderPalette(); });
  palette.addEventListener('click', event => { if (event.target === palette) closePalette(); });
  paletteTrigger?.addEventListener('click', openPalette);
  paletteTrigger?.setAttribute('aria-expanded', 'false');

  document.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      event.stopPropagation();
      palette.hidden ? openPalette() : closePalette();
    }
  }, true);

})();
