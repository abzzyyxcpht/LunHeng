(() => {
  const shortcutTabs = ['review', 'evidence', 'counter', 'changes', 'workflow', 'history', 'about', 'graph', 'overview'];
  const keycaps = [...document.querySelectorAll('kbd[data-key]')];

  const navButtons = [...document.querySelectorAll('.sidebar .nav[data-tab]')];
  navButtons.forEach(button => {
    const index = shortcutTabs.indexOf(button.dataset.tab);
    if (index === -1) return;
    const shortcut = `Alt+${index + 1}`;
    button.dataset.shortcut = `Alt ${index + 1}`;
    button.setAttribute('aria-keyshortcuts', shortcut);
    button.title = `切换到${button.textContent.trim()}（${shortcut.replace('+', ' + ')}）`;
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
        clone.querySelectorAll('.copy-btn, .source-cite-bar').forEach(node => node.remove());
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

})();
