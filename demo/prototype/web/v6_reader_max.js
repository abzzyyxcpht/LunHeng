'use strict';
(() => {
  const STYLE_ID = 'lh-v6-reader-max-styles';
  const PROGRESS_ID = 'v6-reader-progress';
  const BAR_ID = 'v6-reader-max-bar';
  const POPOVER_ID = 'v6-selection-popover';
  const ACTIVE_PROJECT_KEY = 'lunheng.v5.active_project_id';

  const API_ANNOTATIONS = '/api/v6/annotations';
  const API_TIMELINE = '/api/v6/project-timeline';
  const API_CHECKLIST = '/api/projects/checklist';

  const FIXED_SOURCE_IDS = new Set([
    'manuscript',
    'experiment.reported_accuracy',
    'experiment.train_ids',
    'experiment.test_rows',
  ]);

  const TAG_LABELS = Object.freeze({
    general: '批注',
    doubt: '核查疑点',
    todo: '修改待办',
    evidence: '证据确认',
    rebuttal: '审稿回应',
    compliance: '合规备注',
  });

  const TAG_TONES = Object.freeze({
    general: 'neutral',
    doubt: 'danger',
    todo: 'warning',
    evidence: 'success',
    rebuttal: 'agent',
    compliance: 'accent',
  });

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  const rmState = {
    keywords: [],
    keywordHits: new Map(), // termIndex -> HTMLElement[]
    keywordCursor: new Map(), // termIndex -> int
    focusMode: false,
    jumpHistory: [], // [{blockId, paraId, label}] max 6
    annotations: [], // active project annotations for current manuscript
    annotationsProjectId: '',
    annotationsKey: '',
    annotationsInFlightKey: '',
    annotationsSeq: 0,
    activeSelection: null, // {blockId, paraId, paraObj, quote, locatorText, rect}
    isMutating: false,
    sourceObserver: null,
    searchDebounce: 0,
    selectionDebounce: 0,
  };

  function getAppState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function getActiveProjectId() {
    if (window.lunhengV6Workspace && typeof window.lunhengV6Workspace.getActiveProjectId === 'function') {
      const fromV6 = window.lunhengV6Workspace.getActiveProjectId();
      if (fromV6) return fromV6;
    }
    if (window.lunhengProjectsHub && typeof window.lunhengProjectsHub.getActiveProject === 'function') {
      const active = window.lunhengProjectsHub.getActiveProject();
      if (active?.id) return active.id;
    }
    try {
      return localStorage.getItem(ACTIVE_PROJECT_KEY) || '';
    } catch (_) {
      return '';
    }
  }

  function currentManuscriptKey() {
    const st = getAppState();
    const doc = st.review?.input_snapshot || st.input;
    if (!doc || !doc.manuscript) return '';
    const title = String(doc.manuscript.title || 'untitled').trim().slice(0, 120);
    const count = Array.isArray(doc.manuscript.paragraphs) ? doc.manuscript.paragraphs.length : 0;
    return `${title}#${count}`;
  }

  function jsonStringify(value) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(value);
    }
    return JSON.stringify(value);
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
    clearTimeout(notify._t);
    notify._t = setTimeout(() => { el.hidden = true; }, 3400);
  }

  function reducedMotion() {
    try {
      return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    } catch (_) {
      return false;
    }
  }

  function escapeRegex(str) {
    return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function normalizeSnippet(text, maxLen = 160) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    return clean.length > maxLen ? clean.slice(0, maxLen - 1).trimEnd() + '…' : clean;
  }

  function formatTime(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (!Number.isFinite(d.getTime())) return '';
    return d.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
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
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand('copy');
    } catch (_) {
      ok = false;
    }
    ta.remove();
    return ok;
  }

  async function requestJson(url, options = {}) {
    const resp = await fetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = typeof data?.error === 'string'
        ? data.error
        : `请求失败（HTTP ${resp.status}）`;
      const err = new Error(msg);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function resolveParagraphBlockId(ref) {
    if (typeof paragraphSourceId === 'function') return paragraphSourceId(ref);
    return (FIXED_SOURCE_IDS.has(ref) ? 'source-paragraph:' : 'src-') + ref;
  }

  function findParagraphByBlock(block) {
    if (!block || !block.id) return null;
    const st = getAppState();
    const paras = Array.isArray(st.input?.manuscript?.paragraphs) ? st.input.manuscript.paragraphs : [];
    return paras.find(p => p && p.id && resolveParagraphBlockId(p.id) === block.id) || null;
  }

  function extractParaIdFromBlock(block) {
    const para = findParagraphByBlock(block);
    if (para?.id) return String(para.id);
    const raw = String(block?.id || '');
    return raw.replace(/^(?:src-|source-paragraph:|source-reference:)/, '') || '';
  }

  function formatLocatorTag(para, fallbackId) {
    const pid = para?.id || fallbackId || 'P?';
    const range = Array.isArray(para?.source_ranges) ? para.source_ranges[0] : null;
    const srcPath = para?.source_path || range?.source_path || '';
    const lineStart = range?.line_start;
    if (srcPath) {
      const lineSuffix = Number.isInteger(lineStart) ? `:L${lineStart}` : '';
      return `${pid} · ${srcPath}${lineSuffix}`;
    }
    if (Number.isInteger(para?.page)) {
      return `${pid} · 第 ${para.page} 页`;
    }
    return String(pid);
  }

  /* =========================================================================
   * Token-Only Scoped Styles
   * Invariants: ONLY tokens.css / v5_modern.css vars, zero border-left,
   * zero font-weight > 600, zero negative letter-spacing, zero overflow >= 390px.
   * ========================================================================= */
  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${BAR_ID}, #${BAR_ID} *,
      #${POPOVER_ID}, #${POPOVER_ID} *,
      .v6-para-notes, .v6-para-notes *,
      .v6-note-composer, .v6-note-composer * {
        box-sizing: border-box;
      }

      /* Thin 2px reading progress bar pinned at top of .pane-clip */
      #${PROGRESS_ID} {
        flex: none;
        width: 100%;
        height: 2px;
        background: var(--border);
        overflow: hidden;
      }

      #${PROGRESS_ID}-fill {
        width: 0%;
        height: 100%;
        background: var(--accent);
        transition: width var(--dur-fast) var(--ease);
      }

      /* Reader Max compact strip inside .pane-clip above #source-content */
      #${BAR_ID} {
        flex: none;
        display: flex;
        flex-direction: column;
        gap: 6px;
        padding: 7px 12px;
        background: var(--surface-subtle);
        border-bottom: 1px solid var(--border);
        font-family: var(--font-body);
        font-weight: 400;
        letter-spacing: 0;
        color: var(--text);
        min-width: 0;
        max-width: 100%;
      }

      .v6-rm-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
        min-width: 0;
      }

      .v6-multi-box {
        display: flex;
        align-items: center;
        gap: 6px;
        flex: 1 1 200px;
        min-width: 0;
        padding: 2px 8px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
      }

      .v6-multi-box:focus-within {
        border-color: var(--accent);
      }

      .v6-multi-box input {
        flex: 1 1 100px;
        min-width: 0;
        width: 100%;
        border: 0;
        background: transparent;
        color: var(--text);
        font: 400 12px/1.4 var(--font-body);
        padding: 2px 0;
        outline: none;
      }

      .v6-rm-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 4px;
        min-height: 26px;
        padding: 2px 8px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        color: var(--text-secondary);
        font: 500 11.5px/1.3 var(--font-body);
        cursor: pointer;
        white-space: nowrap;
        max-width: 100%;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
      }

      .v6-rm-btn:hover:not(:disabled) {
        background: var(--surface-hover);
        border-color: var(--border-strong);
        color: var(--text);
      }

      .v6-rm-btn.is-active {
        background: var(--accent-soft);
        border-color: rgba(var(--purple-rgb), 0.36);
        color: var(--accent);
        font-weight: 600;
      }

      .v6-rm-btn-primary {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
        font-weight: 600;
      }

      .v6-rm-btn-primary:hover:not(:disabled) {
        background: var(--accent-hover);
        border-color: var(--accent-hover);
        color: var(--on-accent);
      }

      .v6-kw-pills,
      .v6-jump-pills {
        display: flex;
        align-items: center;
        gap: 5px;
        flex-wrap: wrap;
        min-width: 0;
      }

      .v6-jump-label {
        font-size: 11px;
        color: var(--text-muted);
        white-space: nowrap;
      }

      .v6-kw-pill {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 1px 7px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        font: 500 11.5px/1.35 var(--font-body);
        cursor: pointer;
        max-width: 100%;
      }

      .v6-kw-pill.v6-term-0, mark.v6-multi-hit.v6-term-0 {
        background: var(--accent-soft);
        color: var(--accent);
        border-color: rgba(var(--purple-rgb), 0.34);
      }
      .v6-kw-pill.v6-term-1, mark.v6-multi-hit.v6-term-1 {
        background: var(--agent-soft);
        color: var(--agent);
        border-color: rgba(var(--agent-rgb), 0.34);
      }
      .v6-kw-pill.v6-term-2, mark.v6-multi-hit.v6-term-2 {
        background: var(--success-soft);
        color: var(--success);
        border-color: rgba(var(--green-rgb), 0.34);
      }
      .v6-kw-pill.v6-term-3, mark.v6-multi-hit.v6-term-3 {
        background: var(--warning-soft);
        color: var(--warning);
        border-color: rgba(var(--warning-rgb), 0.36);
      }
      .v6-kw-pill.v6-term-4, mark.v6-multi-hit.v6-term-4 {
        background: var(--danger-soft);
        color: var(--danger);
        border-color: rgba(var(--mark-rgb), 0.34);
      }

      mark.v6-multi-hit {
        border-radius: 3px;
        padding: 0 2px;
        border: 1px solid transparent;
      }

      mark.v6-multi-hit.is-active {
        box-shadow: 0 0 0 2px var(--accent);
      }

      /* Focus Reading Mode */
      #review-tab .work-grid.v6-focus-reading {
        grid-template-columns: minmax(0, 1fr);
      }

      #review-tab .work-grid.v6-focus-reading > .splitter,
      #review-tab .work-grid.v6-focus-reading > .review-panel {
        display: none;
      }

      #review-tab .work-grid.v6-focus-reading .source-panel .pane-clip {
        height: clamp(500px, 76vh, 980px);
      }

      /* Paragraph-level inline annotation cards */
      .v6-para-notes {
        margin-top: 8px;
        padding-top: 8px;
        border-top: 1px dashed var(--border);
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 0;
      }

      .v6-note-card {
        padding: 7px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        display: flex;
        flex-direction: column;
        gap: 4px;
        font-size: 12px;
        line-height: 1.5;
        color: var(--text);
        min-width: 0;
      }

      .v6-note-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        flex-wrap: wrap;
      }

      .v6-note-tag {
        display: inline-flex;
        align-items: center;
        padding: 1px 6px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        font-size: 11px;
        font-weight: 500;
      }

      .v6-note-tag.tone-danger { background: var(--danger-soft); color: var(--danger); border-color: rgba(var(--mark-rgb), 0.3); }
      .v6-note-tag.tone-warning { background: var(--warning-soft); color: var(--warning); border-color: rgba(var(--warning-rgb), 0.34); }
      .v6-note-tag.tone-success { background: var(--success-soft); color: var(--success); border-color: rgba(var(--green-rgb), 0.3); }
      .v6-note-tag.tone-agent { background: var(--agent-soft); color: var(--agent); border-color: rgba(var(--agent-rgb), 0.3); }
      .v6-note-tag.tone-accent { background: var(--accent-soft); color: var(--accent); border-color: rgba(var(--purple-rgb), 0.3); }
      .v6-note-tag.tone-neutral { background: var(--surface); color: var(--text-secondary); }

      .v6-note-quote {
        margin: 0;
        padding: 4px 8px;
        border-radius: var(--radius-s);
        border: 1px solid var(--border);
        background: var(--surface);
        color: var(--text-secondary);
        font-size: 11.5px;
        overflow-wrap: anywhere;
      }

      .v6-note-text {
        margin: 0;
        color: var(--text);
        overflow-wrap: anywhere;
      }

      .v6-note-time {
        font-size: 11px;
        color: var(--text-muted);
      }

      .v6-note-composer {
        margin-top: 8px;
        padding: 9px 10px;
        border: 1px solid var(--accent);
        border-radius: var(--radius-s);
        background: var(--surface);
        display: flex;
        flex-direction: column;
        gap: 6px;
        min-width: 0;
      }

      .v6-note-composer textarea,
      .v6-note-composer input,
      .v6-note-composer select {
        width: 100%;
        max-width: 100%;
        padding: 5px 8px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface-subtle);
        color: var(--text);
        font: 400 12px/1.45 var(--font-body);
      }

      /* Floating Text-Selection Quick Action Popover */
      #${POPOVER_ID} {
        position: fixed;
        z-index: 900;
        display: flex;
        align-items: center;
        gap: 4px;
        flex-wrap: wrap;
        max-width: min(560px, calc(100vw - 16px));
        padding: 5px 6px;
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-m);
        background: var(--surface-elevated);
        box-shadow: var(--shadow-lift);
        color: var(--text);
        font-family: var(--font-body);
        letter-spacing: 0;
      }

      #${POPOVER_ID}[hidden] {
        display: none;
      }

      #${POPOVER_ID} .v6-pop-btn {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        min-height: 28px;
        padding: 3px 8px;
        border: 1px solid transparent;
        border-radius: var(--radius-s);
        background: transparent;
        color: var(--text);
        font: 500 12px/1.25 var(--font-body);
        cursor: pointer;
        white-space: nowrap;
      }

      #${POPOVER_ID} .v6-pop-btn:hover {
        background: var(--surface-hover);
        border-color: var(--border);
      }

      #${POPOVER_ID} .v6-pop-btn.is-accent {
        color: var(--accent);
        background: var(--accent-soft);
      }

      #${POPOVER_ID} .v6-pop-btn.is-agent {
        color: var(--agent);
        background: var(--agent-soft);
      }

      @media (max-width: 480px) {
        #${BAR_ID} {
          padding: 6px 8px;
        }
        #${POPOVER_ID} {
          max-width: calc(100vw - 12px);
          padding: 4px;
        }
        #${POPOVER_ID} .v6-pop-btn {
          font-size: 11.5px;
          padding: 3px 6px;
        }
      }

      @media (prefers-reduced-motion: reduce) {
        #${PROGRESS_ID}-fill,
        .v6-rm-btn {
          transition: none;
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Mount Reader Max Chrome (Progress Bar + Multi-Search + Jump History + Focus)
   * ========================================================================= */
  function ensureReaderMaxChrome() {
    const paneClip = document.querySelector('#review-tab .source-panel .pane-clip');
    const sourceRoot = byId('source-content');
    if (!paneClip || !sourceRoot) return false;

    injectScopedStyles();

    let progress = byId(PROGRESS_ID);
    if (!progress) {
      progress = document.createElement('div');
      progress.id = PROGRESS_ID;
      progress.setAttribute('role', 'progressbar');
      progress.setAttribute('aria-label', '原稿阅读进度');
      progress.setAttribute('aria-valuemin', '0');
      progress.setAttribute('aria-valuemax', '100');
      progress.setAttribute('aria-valuenow', '0');
      progress.innerHTML = `<div id="${PROGRESS_ID}-fill"></div>`;
      paneClip.insertBefore(progress, sourceRoot);
    }

    let bar = byId(BAR_ID);
    if (!bar) {
      bar = document.createElement('div');
      bar.id = BAR_ID;
      bar.setAttribute('role', 'region');
      bar.setAttribute('aria-label', 'V6 多关键词高亮、阅读跳转历史与专注阅读');
      bar.innerHTML = `
        <div class="v6-rm-row">
          <div class="v6-multi-box" role="search" aria-label="多关键词分组高亮检索">
            <input id="v6-multi-search-input" type="search" maxlength="240" autocomplete="off" spellcheck="false"
                   placeholder="多关键词高亮（空格或逗号分隔，如：accuracy, 92.4%）" aria-label="多关键词高亮输入">
            <button type="button" id="v6-multi-search-clear" class="v6-rm-btn" hidden>清除</button>
          </div>
          <span id="v6-rm-ann-badge" class="v6-rm-btn" aria-live="polite" title="当前项目本稿批注数">批注 0</span>
          <button type="button" id="v6-focus-mode-btn" class="v6-rm-btn" aria-pressed="false" title="展开专注阅读模式，隐藏右侧工单栏">专注阅读</button>
        </div>
        <div id="v6-kw-pills" class="v6-kw-pills" hidden></div>
        <div id="v6-jump-history" class="v6-jump-pills" hidden></div>
      `;
      paneClip.insertBefore(bar, sourceRoot);

      const multiInput = byId('v6-multi-search-input');
      multiInput?.addEventListener('input', () => {
        clearTimeout(rmState.searchDebounce);
        const val = multiInput.value;
        rmState.searchDebounce = setTimeout(() => setKeywords(val, {syncInput: false}), 90);
      });
      multiInput?.addEventListener('keydown', ev => {
        if (ev.key === 'Escape' && multiInput.value) {
          ev.preventDefault();
          clearKeywords();
        }
      });

      byId('v6-multi-search-clear')?.addEventListener('click', () => {
        clearKeywords();
        byId('v6-multi-search-input')?.focus();
      });

      byId('v6-focus-mode-btn')?.addEventListener('click', () => {
        toggleFocusMode();
      });

      sourceRoot.addEventListener('scroll', updateReadingProgress, {passive: true});
      sourceRoot.addEventListener('click', ev => {
        const block = ev.target?.closest?.('.source-block');
        if (block && block.id && !ev.target.closest('.v6-para-notes, .v6-note-composer')) {
          recordJump(block);
        }
      });
    }

    ensureSelectionPopover();
    return true;
  }

  function ensureSelectionPopover() {
    let pop = byId(POPOVER_ID);
    if (pop) return pop;
    pop = document.createElement('div');
    pop.id = POPOVER_ID;
    pop.hidden = true;
    pop.setAttribute('role', 'toolbar');
    pop.setAttribute('aria-label', '原稿划词快捷操作');
    pop.innerHTML = `
      <button type="button" class="v6-pop-btn" data-v6-pop="ticket">创建问题工单</button>
      <button type="button" class="v6-pop-btn" data-v6-pop="evidence">查询关联证据</button>
      <button type="button" class="v6-pop-btn is-agent" data-v6-pop="verify">发起一致性核查</button>
      <button type="button" class="v6-pop-btn is-accent" data-v6-pop="annotate">添加批注</button>
      <button type="button" class="v6-pop-btn" data-v6-pop="cite">复制带坐标引文</button>
    `;
    document.body.appendChild(pop);

    pop.addEventListener('mousedown', ev => {
      // Keep text selection alive while clicking toolbar button
      ev.preventDefault();
    });
    pop.addEventListener('click', ev => {
      const btn = ev.target?.closest?.('[data-v6-pop]');
      if (!btn || !rmState.activeSelection) return;
      const action = btn.dataset.v6Pop;
      const selInfo = {...rmState.activeSelection};
      hideSelectionPopover();
      if (action === 'ticket') {
        openInlineTicketComposer(selInfo);
      } else if (action === 'evidence') {
        queryRelatedEvidence(selInfo);
      } else if (action === 'verify') {
        dispatchConsistencyVerification(selInfo);
      } else if (action === 'annotate') {
        openAnnotationComposer(selInfo.blockId, {quote: selInfo.quote});
      } else if (action === 'cite') {
        void copySelectionCitation(selInfo);
      }
    });
    return pop;
  }

  /* =========================================================================
   * Feature 1: Multi-Keyword Highlight Search
   * ========================================================================= */
  function withMutationGuard(fn) {
    rmState.isMutating = true;
    try {
      return fn();
    } finally {
      if (rmState.sourceObserver) rmState.sourceObserver.takeRecords();
      rmState.isMutating = false;
    }
  }

  function parseKeywords(raw) {
    const parts = String(raw || '')
      .split(/[\s,，;；]+/)
      .map(s => s.trim())
      .filter(s => s.length >= 1);
    const seen = new Set();
    const out = [];
    for (const part of parts) {
      const key = part.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(part);
      if (out.length >= 5) break;
    }
    return out;
  }

  function clearMultiMarks() {
    const root = byId('source-content');
    if (!root) return;
    withMutationGuard(() => {
      const touched = new Set();
      root.querySelectorAll('mark.v6-multi-hit').forEach(mark => {
        const parent = mark.parentNode;
        if (!parent) return;
        parent.replaceChild(document.createTextNode(mark.textContent || ''), mark);
        touched.add(parent);
      });
      touched.forEach(parent => {
        try {
          parent.normalize();
        } catch (_) {
          // Ignore detached
        }
      });
    });
  }

  function shouldSkipTextNode(node) {
    if (!node || !node.nodeValue || !node.nodeValue.trim()) return true;
    const parent = node.parentElement;
    if (!parent) return true;
    return Boolean(parent.closest(
      '.source-cite-bar, .copy-btn, .v5-cite-copy-btn, .v6-para-notes, .v6-note-composer, mark.v5-search-hit, button, input, textarea, select, svg, script, style'
    ));
  }

  function applyMultiHighlights() {
    clearMultiMarks();
    rmState.keywordHits.clear();
    rmState.keywordCursor.clear();

    const terms = rmState.keywords;
    const root = byId('source-content');
    if (!root || !terms.length) {
      renderKeywordPills();
      return;
    }

    const sorted = terms.map((t, idx) => ({term: t, idx})).sort((a, b) => b.term.length - a.term.length);
    const combined = new RegExp(sorted.map(x => escapeRegex(x.term)).join('|'), 'gi');
    const lowerToIdx = new Map(terms.map((t, idx) => [t.toLowerCase(), idx]));
    terms.forEach((_, idx) => {
      rmState.keywordHits.set(idx, []);
      rmState.keywordCursor.set(idx, -1);
    });

    withMutationGuard(() => {
      root.querySelectorAll('.source-block').forEach(block => {
        const textNodes = [];
        const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
        let node = walker.nextNode();
        while (node) {
          if (!shouldSkipTextNode(node)) textNodes.push(node);
          node = walker.nextNode();
        }
        for (const textNode of textNodes) {
          const text = textNode.nodeValue || '';
          combined.lastIndex = 0;
          let m = combined.exec(text);
          if (!m) continue;
          const frag = document.createDocumentFragment();
          let cursor = 0;
          while (m) {
            if (m.index > cursor) {
              frag.appendChild(document.createTextNode(text.slice(cursor, m.index)));
            }
            const termIdx = lowerToIdx.get(m[0].toLowerCase()) ?? 0;
            const mark = document.createElement('mark');
            mark.className = `v6-multi-hit v6-term-${termIdx % 5}`;
            mark.dataset.v6TermIdx = String(termIdx);
            mark.textContent = m[0];
            frag.appendChild(mark);
            rmState.keywordHits.get(termIdx)?.push(mark);

            cursor = m.index + m[0].length;
            if (m[0].length === 0) combined.lastIndex += 1;
            m = combined.exec(text);
          }
          if (cursor < text.length) {
            frag.appendChild(document.createTextNode(text.slice(cursor)));
          }
          textNode.parentNode?.replaceChild(frag, textNode);
        }
      });
    });

    renderKeywordPills();
  }

  function jumpToNextTermHit(termIdx) {
    const list = (rmState.keywordHits.get(termIdx) || []).filter(el => el && el.isConnected);
    if (!list.length) return;
    byId('source-content')?.querySelectorAll('mark.v6-multi-hit.is-active').forEach(el => {
      el.classList.remove('is-active');
    });
    const nextIdx = ((rmState.keywordCursor.get(termIdx) ?? -1) + 1) % list.length;
    rmState.keywordCursor.set(termIdx, nextIdx);
    const target = list[nextIdx];
    target.classList.add('is-active');
    target.scrollIntoView({behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center'});
    const block = target.closest('.source-block');
    if (block) recordJump(block);
  }

  function renderKeywordPills() {
    const wrap = byId('v6-kw-pills');
    const clearBtn = byId('v6-multi-search-clear');
    if (clearBtn) clearBtn.hidden = rmState.keywords.length === 0;
    if (!wrap) return;
    if (!rmState.keywords.length) {
      wrap.hidden = true;
      wrap.innerHTML = '';
      return;
    }
    let total = 0;
    const pillsHtml = rmState.keywords.map((term, idx) => {
      const count = (rmState.keywordHits.get(idx) || []).length;
      total += count;
      return `
        <button type="button" class="v6-kw-pill v6-term-${idx % 5}" data-v6-jump-term="${idx}"
                title="点击跳转到「${esc(term)}」下一处命中">
          <span>${esc(term)}</span>
          <span>(${esc(count)})</span>
        </button>
      `;
    }).join('');
    wrap.hidden = false;
    wrap.innerHTML = `<span class="v6-jump-label">命中 ${esc(total)} 处：</span>${pillsHtml}`;
    wrap.querySelectorAll('[data-v6-jump-term]').forEach(btn => {
      btn.addEventListener('click', () => jumpToNextTermHit(Number(btn.dataset.v6JumpTerm)));
    });
  }

  function setKeywords(raw, options = {}) {
    ensureReaderMaxChrome();
    const {syncInput = true} = options;
    const input = byId('v6-multi-search-input');
    if (syncInput && input) input.value = String(raw || '');
    rmState.keywords = parseKeywords(raw);
    applyMultiHighlights();
    return {terms: [...rmState.keywords]};
  }

  function clearKeywords() {
    setKeywords('', {syncInput: true});
  }

  /* =========================================================================
   * Feature 2: Reading Progress Bar & Recent Jump History (last 6 paragraphs)
   * ========================================================================= */
  function updateReadingProgress() {
    const root = byId('source-content');
    const fill = byId(`${PROGRESS_ID}-fill`);
    const bar = byId(PROGRESS_ID);
    if (!root || !fill || !bar) return;
    const maxScroll = Math.max(0, root.scrollHeight - root.clientHeight);
    const pct = maxScroll > 0 ? Math.min(100, Math.max(0, Math.round((root.scrollTop / maxScroll) * 100))) : 0;
    fill.style.width = `${pct}%`;
    bar.setAttribute('aria-valuenow', String(pct));
  }

  function recordJump(block) {
    if (!block || !block.id) return;
    const paraId = extractParaIdFromBlock(block);
    if (!paraId) return;
    const label = `§${paraId}`;
    rmState.jumpHistory = [
      {blockId: block.id, paraId, label},
      ...rmState.jumpHistory.filter(item => item.blockId !== block.id),
    ].slice(0, 6);
    renderJumpHistory();
  }

  function renderJumpHistory() {
    const wrap = byId('v6-jump-history');
    if (!wrap) return;
    if (!rmState.jumpHistory.length) {
      wrap.hidden = true;
      wrap.innerHTML = '';
      return;
    }
    wrap.hidden = false;
    wrap.innerHTML = `<span class="v6-jump-label">最近跳转：</span>` + rmState.jumpHistory.map(item => `
      <button type="button" class="v6-rm-btn" data-v6-backjump="${esc(item.blockId)}" title="回到段落 ${esc(item.label)}">
        ${esc(item.label)}
      </button>
    `).join('');
    wrap.querySelectorAll('[data-v6-backjump]').forEach(btn => {
      btn.addEventListener('click', () => {
        const target = byId(btn.dataset.v6Backjump);
        if (!target) {
          notify('当前原稿中未找到该段落。');
          return;
        }
        target.scrollIntoView({behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center'});
        target.tabIndex = -1;
        target.focus({preventScroll: true});
      });
    });
  }

  /* =========================================================================
   * Feature 3: Focus Reading Mode Toggle
   * ========================================================================= */
  function toggleFocusMode(forceState) {
    ensureReaderMaxChrome();
    rmState.focusMode = typeof forceState === 'boolean' ? forceState : !rmState.focusMode;
    const grid = document.querySelector('#review-tab .work-grid');
    if (grid) {
      grid.classList.toggle('v6-focus-reading', rmState.focusMode);
    }
    const btn = byId('v6-focus-mode-btn');
    if (btn) {
      btn.classList.toggle('is-active', rmState.focusMode);
      btn.setAttribute('aria-pressed', rmState.focusMode ? 'true' : 'false');
      btn.textContent = rmState.focusMode ? '退出专注阅读' : '专注阅读';
    }
    requestAnimationFrame(updateReadingProgress);
    return rmState.focusMode;
  }

  /* =========================================================================
   * Feature 4: Project-Scoped Paragraph Annotations
   * ========================================================================= */
  function updateAnnotationBadge() {
    const badge = byId('v6-rm-ann-badge');
    if (badge) {
      badge.textContent = `批注 ${rmState.annotations.length}`;
    }
  }

  async function refreshAnnotations(force = false) {
    const pid = getActiveProjectId();
    const mkey = currentManuscriptKey();
    const cacheKey = `${pid}|${mkey}`;

    // Immediately clear stale annotations from previous project (strict zero-leakage UI)
    if (pid !== rmState.annotationsProjectId) {
      rmState.annotations = [];
      rmState.annotationsProjectId = pid;
      rmState.annotationsKey = '';
      rmState.annotationsInFlightKey = '';
      renderInlineAnnotations();
    }

    if (!pid) {
      rmState.annotations = [];
      rmState.annotationsKey = '';
      rmState.annotationsInFlightKey = '';
      renderInlineAnnotations();
      return [];
    }

    if (!force && (cacheKey === rmState.annotationsKey || cacheKey === rmState.annotationsInFlightKey)) {
      renderInlineAnnotations();
      return rmState.annotations;
    }

    const seq = ++rmState.annotationsSeq;
    rmState.annotationsInFlightKey = cacheKey;

    try {
      const qs = new URLSearchParams({project_id: pid});
      if (mkey) qs.set('manuscript_key', mkey);
      const data = await requestJson(`${API_ANNOTATIONS}?${qs.toString()}`);
      if (seq !== rmState.annotationsSeq) return rmState.annotations;
      rmState.annotations = Array.isArray(data?.annotations)
        ? data.annotations
        : (Array.isArray(data) ? data : []);
      rmState.annotationsProjectId = pid;
      rmState.annotationsKey = cacheKey;
      renderInlineAnnotations();
      return rmState.annotations;
    } catch (_) {
      renderInlineAnnotations();
      return rmState.annotations;
    } finally {
      if (seq === rmState.annotationsSeq) {
        rmState.annotationsInFlightKey = '';
      }
    }
  }

  function renderInlineAnnotations() {
    updateAnnotationBadge();
    const root = byId('source-content');
    if (!root) return;

    const byPara = new Map();
    for (const ann of rmState.annotations) {
      const key = String(ann.paragraph_id || '');
      if (!key) continue;
      if (!byPara.has(key)) byPara.set(key, []);
      byPara.get(key).push(ann);
    }

    withMutationGuard(() => {
      root.querySelectorAll('.source-block').forEach(block => {
        const existing = block.querySelector(':scope > .v6-para-notes');
        const pid = extractParaIdFromBlock(block);
        const notes = byPara.get(pid) || [];
        if (!notes.length) {
          if (existing) existing.remove();
          return;
        }
        const host = existing || document.createElement('div');
        host.className = 'v6-para-notes';
        host.setAttribute('aria-label', `段落 ${pid} 的项目批注`);
        host.innerHTML = notes.map(n => {
          const tone = TAG_TONES[n.tag] || 'neutral';
          const label = TAG_LABELS[n.tag] || n.tag || '批注';
          return `
            <article class="v6-note-card" data-v6-ann-id="${esc(n.annotation_id)}">
              <div class="v6-note-head">
                <div class="v6-rm-row">
                  <span class="v6-note-tag tone-${esc(tone)}">${esc(label)}</span>
                  <span class="v6-note-time">${esc(formatTime(n.updated_at || n.created_at))}</span>
                </div>
                <button type="button" class="v6-rm-btn" data-v6-del-ann="${esc(n.annotation_id)}">删除</button>
              </div>
              ${n.quote_text ? `<blockquote class="v6-note-quote">“${esc(normalizeSnippet(n.quote_text, 180))}”</blockquote>` : ''}
              <p class="v6-note-text">${esc(n.note_text)}</p>
            </article>
          `;
        }).join('');

        host.querySelectorAll('[data-v6-del-ann]').forEach(btn => {
          btn.addEventListener('click', ev => {
            ev.stopPropagation();
            void deleteAnnotationById(btn.dataset.v6DelAnn);
          });
        });

        if (!existing) {
          block.appendChild(host);
        }
      });
    });
  }

  async function deleteAnnotationById(annotationId) {
    const pid = getActiveProjectId();
    if (!pid || !annotationId) return;
    try {
      const qs = new URLSearchParams({project_id: pid, annotation_id: annotationId});
      await requestJson(`${API_ANNOTATIONS}?${qs.toString()}`, {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({project_id: pid, annotation_id: annotationId}),
      });
      rmState.annotations = rmState.annotations.filter(a => a.annotation_id !== annotationId);
      renderInlineAnnotations();
      notify('已删除该条项目批注。');
    } catch (err) {
      notify(`删除批注失败：${err.message}`);
    }
  }

  function openAnnotationComposer(blockId, options = {}) {
    const block = byId(blockId);
    if (!block) return;
    const pid = getActiveProjectId();
    if (!pid) {
      notify('请先在“质量总览”或“复审记录”选择一个科研项目后再添加批注。');
      return;
    }
    const paraId = extractParaIdFromBlock(block);
    const quote = String(options.quote || '').trim();

    withMutationGuard(() => {
      byId('source-content')?.querySelectorAll('.v6-note-composer').forEach(el => el.remove());
      const form = document.createElement('form');
      form.className = 'v6-note-composer';
      form.innerHTML = `
        <div class="v6-rm-row">
          <strong>添加项目批注 · §${esc(paraId)}</strong>
          <select aria-label="批注分类" name="tag" style="width:auto;">
            ${Object.entries(TAG_LABELS).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('')}
          </select>
        </div>
        ${quote ? `<blockquote class="v6-note-quote">“${esc(normalizeSnippet(quote, 180))}”</blockquote>` : ''}
        <textarea name="note" rows="2" maxlength="4000" required placeholder="记录本段核查笔记、待修改点或证据备忘（仅保存在当前项目空间）…"></textarea>
        <div class="v6-rm-row">
          <button type="submit" class="v6-rm-btn v6-rm-btn-primary">保存批注</button>
          <button type="button" class="v6-rm-btn" data-v6-cancel-composer>取消</button>
        </div>
      `;
      form.querySelector('[data-v6-cancel-composer]')?.addEventListener('click', () => form.remove());
      form.addEventListener('submit', async ev => {
        ev.preventDefault();
        const noteText = String(form.elements.note?.value || '').trim();
        const tag = String(form.elements.tag?.value || 'general');
        if (!noteText) return;
        try {
          const saved = await requestJson(API_ANNOTATIONS, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: jsonStringify({
              project_id: pid,
              manuscript_key: currentManuscriptKey(),
              paragraph_id: paraId,
              quote_text: quote,
              note_text: noteText,
              tag,
            }),
          });
          const item = saved?.annotation || saved;
          if (item && item.annotation_id) {
            rmState.annotations = [item, ...rmState.annotations];
          } else {
            await refreshAnnotations();
          }
          form.remove();
          renderInlineAnnotations();
          void logReaderTimeline('annotation_added', `在 §${paraId} 添加项目批注`, {paragraph_id: paraId, tag});
          notify(`已在 §${paraId} 保存项目批注。`);
        } catch (err) {
          notify(`保存批注失败：${err.message}`);
        }
      });
      block.appendChild(form);
      form.querySelector('textarea')?.focus();
    });
  }

  /* =========================================================================
   * Feature 5: Text-Selection Floating Quick Action Bar
   * ========================================================================= */
  function hideSelectionPopover() {
    const pop = byId(POPOVER_ID);
    if (pop) pop.hidden = true;
    rmState.activeSelection = null;
  }

  function inspectSelection() {
    const root = byId('source-content');
    const pop = ensureSelectionPopover();
    if (!root || !pop) return;

    const sel = window.getSelection ? window.getSelection() : null;
    if (!sel || sel.isCollapsed || sel.rangeCount === 0) {
      hideSelectionPopover();
      return;
    }

    const rawText = String(sel.toString() || '').replace(/\s+/g, ' ').trim();
    if (rawText.length < 2) {
      hideSelectionPopover();
      return;
    }

    const range = sel.getRangeAt(0);
    const common = range.commonAncestorContainer;
    const el = common.nodeType === Node.ELEMENT_NODE ? common : common.parentElement;
    if (!el || !root.contains(el)) {
      hideSelectionPopover();
      return;
    }
    if (el.closest('.v6-para-notes, .v6-note-composer, .v5-cite-copy-btn, button, input, textarea')) {
      hideSelectionPopover();
      return;
    }

    const block = el.closest('.source-block');
    if (!block || !block.id) {
      hideSelectionPopover();
      return;
    }

    const rect = range.getBoundingClientRect();
    if (!rect || (rect.width === 0 && rect.height === 0)) {
      hideSelectionPopover();
      return;
    }

    const paraObj = findParagraphByBlock(block);
    const paraId = extractParaIdFromBlock(block);
    const locatorText = formatLocatorTag(paraObj, paraId);

    rmState.activeSelection = {
      blockId: block.id,
      paraId,
      paraObj,
      quote: rawText.slice(0, 600),
      locatorText,
      rect,
    };

    pop.hidden = false;
    const popRect = pop.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth || 1024;
    const vh = window.innerHeight || document.documentElement.clientHeight || 768;

    let top = rect.top - popRect.height - 8;
    if (top < 8) {
      top = Math.min(vh - popRect.height - 8, rect.bottom + 8);
    }
    let left = rect.left + (rect.width / 2) - (popRect.width / 2);
    left = Math.max(8, Math.min(vw - popRect.width - 8, left));

    pop.style.top = `${Math.round(top)}px`;
    pop.style.left = `${Math.round(left)}px`;
  }

  async function logReaderTimeline(eventType, title, detail = {}) {
    if (window.lunhengV6Workspace && typeof window.lunhengV6Workspace.recordTimelineEvent === 'function') {
      return window.lunhengV6Workspace.recordTimelineEvent(eventType, 'reader', 'author', title, detail);
    }
    const pid = getActiveProjectId();
    if (!pid) return null;
    try {
      return await requestJson(API_TIMELINE, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonStringify({
          project_id: pid,
          event_type: eventType,
          module: 'reader',
          actor: 'author',
          title,
          detail,
          manuscript_title: String(getAppState().input?.manuscript?.title || ''),
        }),
      });
    } catch (_) {
      return null;
    }
  }

  function openInlineTicketComposer(selInfo) {
    const block = byId(selInfo.blockId);
    if (!block) return;
    const pid = getActiveProjectId();
    if (!pid) {
      notify('请先选择一个科研项目后再创建问题工单。');
      return;
    }
    const defaultTitle = `[§${selInfo.paraId}] 核查：${normalizeSnippet(selInfo.quote, 80)}`;
    withMutationGuard(() => {
      byId('source-content')?.querySelectorAll('.v6-note-composer').forEach(el => el.remove());
      const form = document.createElement('form');
      form.className = 'v6-note-composer';
      form.innerHTML = `
        <div class="v6-rm-row">
          <strong>创建问题工单 · [${esc(selInfo.locatorText)}]</strong>
          <select name="category" aria-label="工单分类" style="width:auto;">
            <option value="reproducibility">数据与统计核对</option>
            <option value="compliance">伦理与合规声明</option>
            <option value="formatting">结构与格式修订</option>
            <option value="rebuttal">审稿回复补证</option>
            <option value="general">通用问题工单</option>
          </select>
        </div>
        <blockquote class="v6-note-quote">“${esc(normalizeSnippet(selInfo.quote, 180))}”</blockquote>
        <input name="title" type="text" maxlength="220" required value="${esc(defaultTitle)}">
        <div class="v6-rm-row">
          <button type="submit" class="v6-rm-btn v6-rm-btn-primary">提交为项目工单</button>
          <button type="button" class="v6-rm-btn" data-v6-cancel-composer>取消</button>
        </div>
      `;
      form.querySelector('[data-v6-cancel-composer]')?.addEventListener('click', () => form.remove());
      form.addEventListener('submit', async ev => {
        ev.preventDefault();
        const title = String(form.elements.title?.value || '').trim();
        const category = String(form.elements.category?.value || 'general');
        if (!title) return;
        try {
          await requestJson(API_CHECKLIST, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: jsonStringify({
              action: 'add',
              project_id: pid,
              title,
              category,
              due_date: '',
            }),
          });
          await logReaderTimeline('issue_ticket_created', `从原稿划词创建问题工单：${title}`, {
            paragraph_id: selInfo.paraId,
            locator: selInfo.locatorText,
            quote: normalizeSnippet(selInfo.quote, 160),
          });
          form.remove();
          notify(`已创建项目问题工单：§${selInfo.paraId}`);
        } catch (err) {
          notify(`创建工单失败：${err.message}`);
        }
      });
      block.appendChild(form);
      form.querySelector('input[name="title"]')?.focus();
    });
  }

  function queryRelatedEvidence(selInfo) {
    const st = getAppState();
    const findings = Array.isArray(st.review?.findings) ? st.review.findings : [];
    const matchedFinding = findings.find(f => (f.anchors || []).some(a => {
      const ref = a?.paragraph_id || (a?.kind === 'paragraph' ? a?.ref : '');
      return String(ref) === String(selInfo.paraId);
    }));

    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('graph');
    } else if (typeof showTab === 'function') {
      showTab('graph');
    }

    setTimeout(() => {
      if (matchedFinding && window.lunhengConsistencyView && typeof window.lunhengConsistencyView.selectFindingImpact === 'function') {
        window.lunhengConsistencyView.selectFindingImpact(matchedFinding.id);
        notify(`已在证据图谱聚焦关联工单：${matchedFinding.title || matchedFinding.id}`);
        return;
      }
      // Switch V5 Consistency panel to Claim Matrix & filter by paragraph/excerpt
      const panel = byId('v5-consistency-panel');
      if (panel) {
        const claimsTabBtn = panel.querySelector('[data-cn-tab="claims"]');
        if (claimsTabBtn) claimsTabBtn.click();
        setTimeout(() => {
          const searchInput = panel.querySelector('input[type="search"], input[data-cn-claim-search]');
          if (searchInput) {
            searchInput.value = selInfo.paraId || selInfo.quote.slice(0, 32);
            searchInput.dispatchEvent(new Event('input', {bubbles: true}));
          }
          panel.scrollIntoView({behavior: reducedMotion() ? 'auto' : 'smooth', block: 'start'});
        }, 120);
      }
      notify(`已切换至证据图谱并检索 §${selInfo.paraId} 关联主张与证据。`);
    }, 120);
  }

  function dispatchConsistencyVerification(selInfo) {
    const quoteShort = normalizeSnippet(selInfo.quote, 140);
    const goal = `针对原稿 [${selInfo.locatorText}] 摘录「${quoteShort}」执行专项一致性核查（统计复算、数值账本对照与跨段落证据核验）`;
    const detail = {
      goal,
      projectId: getActiveProjectId(),
      paragraphId: selInfo.paraId,
      locator: selInfo.locatorText,
      quote: selInfo.quote,
      source: 'v6_reader_selection',
    };

    void logReaderTimeline('selection_consistency_check', `划词发起一致性核查：§${selInfo.paraId}`, {
      paragraph_id: selInfo.paraId,
      locator: selInfo.locatorText,
      quote: quoteShort,
    });

    const ctrl = window.lunhengV6AgentControl;
    if (ctrl && typeof ctrl === 'object') {
      const fn = ctrl.startGoal || ctrl.launchGoal || ctrl.runGoal || ctrl.submitGoal || ctrl.startTask || ctrl.openWithGoal;
      if (typeof fn === 'function') {
        if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
          window.lunhengApp.showTab('workflow');
        }
        try {
          fn.call(ctrl, goal, {project_id: getActiveProjectId(), allow_model: false, ...detail});
          notify(`已切换至 V6 智能体控制中心并针对 §${selInfo.paraId} 摘录发起一致性核查。`);
          return;
        } catch (_) {
          // Fall through
        }
      }
    }

    window.dispatchEvent(new CustomEvent('lunheng:v6-agent-launch', {detail}));

    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab('workflow');
    }
    if (window.lunhengPlannerStudio && typeof window.lunhengPlannerStudio.planAndRun === 'function') {
      window.lunhengPlannerStudio.planAndRun(goal, {allowModel: false});
      notify(`已启动 §${selInfo.paraId} 专项一致性核查任务。`);
      return;
    }
    notify(`已派发 §${selInfo.paraId} 一致性核查请求。`);
  }

  async function copySelectionCitation(selInfo) {
    const formatted = `[${selInfo.locatorText}] "${selInfo.quote}"`;
    const ok = await copyToClipboard(formatted);
    if (ok) {
      notify(`已复制带坐标引文：[${selInfo.locatorText}]`);
    } else {
      notify('复制失败，请手动按 Ctrl + C 复制所选文本。');
    }
  }

  /* =========================================================================
   * Lifecycle, Observers & Public API
   * ========================================================================= */
  function refresh() {
    ensureReaderMaxChrome();
    updateReadingProgress();
    if (rmState.keywords.length) {
      applyMultiHighlights();
    }
    void refreshAnnotations();
  }

  function boot() {
    refresh();

    const sourceRoot = byId('source-content');
    if (sourceRoot && !rmState.sourceObserver) {
      rmState.sourceObserver = new MutationObserver(() => {
        if (rmState.isMutating) return;
        queueMicrotask(() => {
          updateReadingProgress();
          if (rmState.keywords.length) applyMultiHighlights();
          renderInlineAnnotations();
        });
      });
      rmState.sourceObserver.observe(sourceRoot, {childList: true});
    }

    document.addEventListener('mouseup', () => {
      clearTimeout(rmState.selectionDebounce);
      rmState.selectionDebounce = setTimeout(inspectSelection, 30);
    });
    document.addEventListener('keyup', ev => {
      if (ev.key === 'Escape') {
        if (byId(POPOVER_ID) && !byId(POPOVER_ID).hidden) {
          hideSelectionPopover();
        } else if (rmState.focusMode) {
          toggleFocusMode(false);
        }
        return;
      }
      if (ev.shiftKey) {
        clearTimeout(rmState.selectionDebounce);
        rmState.selectionDebounce = setTimeout(inspectSelection, 40);
      }
    });
    document.addEventListener('mousedown', ev => {
      const pop = byId(POPOVER_ID);
      if (pop && !pop.hidden && !pop.contains(ev.target)) {
        hideSelectionPopover();
      }
    });

    window.addEventListener('lunheng:source', ev => {
      const ref = ev?.detail?.ref;
      if (!ref) return;
      const block = byId(resolveParagraphBlockId(ref));
      if (block) recordJump(block);
    });

    window.addEventListener('lunheng:state', () => {
      queueMicrotask(() => {
        hideSelectionPopover();
        rmState.jumpHistory = [];
        renderJumpHistory();
        refresh();
      });
    });

    window.addEventListener('lunheng:project-changed', () => {
      hideSelectionPopover();
      void refreshAnnotations();
    });
  }

  window.lunhengV6ReaderMax = {
    setKeywords,
    clearKeywords,
    toggleFocusMode,
    refreshAnnotations,
    openAnnotationComposer,
    getJumpHistory: () => [...rmState.jumpHistory],
    refresh,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, {once: true});
  } else {
    boot();
  }
})();
