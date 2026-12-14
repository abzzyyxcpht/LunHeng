'use strict';
(() => {
  const STYLE_ID = 'lh-patch-studio-styles';
  const MODAL_ID = 'patch-workbench-modal';
  const BACKDROP_ID = 'patch-workbench-backdrop';
  const ACTION_BTN_ID = 'open-patch-workbench';
  const API_ENDPOINT = '/api/sandbox-patch-recheck';

  const DEFAULT_HONESTY_NOTICE =
    '本结果为内存沙盒试修预演（0 模型调用），不会自动关闭正式工单；请将补丁落盘至原稿工程并上传修订版完成正式复核。';

  const OPEN_STATUSES = new Set(['confirmed', 'unverified', 'needs_verification']);
  const SEVERITY_RANK = {high: 0, medium: 1, low: 2};
  const STATUS_RANK = {confirmed: 0, unverified: 1, needs_verification: 1, resolved: 2};
  const STATUS_LABELS = {
    confirmed: '已确认',
    unverified: '待核实',
    needs_verification: '待核实',
    resolved: '已解决',
  };

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  function getState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function jsonEncode(obj) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(obj);
    }
    return JSON.stringify(obj);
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
    notify._t = setTimeout(() => { el.hidden = true; }, 3200);
  }

  function triggerDownload(content, mimeType, filename) {
    if (typeof downloadText === 'function') {
      downloadText(content, mimeType, filename);
      return;
    }
    const blob = new Blob([content], {type: mimeType || 'text/x-diff;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename || 'LunHeng-Sandbox-Patch.patch';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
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
    area.style.position = 'fixed';
    area.style.opacity = '0';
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

  /* =========================================================================
   * Scoped Token-Only Stylesheet
   * - Strictly tokens.css variables (Light & Dark, WCAG AA >= 4.5:1)
   * - Zero border-left / border-inline-start
   * - Zero font-weight > 600
   * - 320px viewport safe
   * ========================================================================= */
  function injectScopedStyles() {
    if (byId(STYLE_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = `
      #${ACTION_BTN_ID}.lh-patch-trigger {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 6px;
        min-height: 36px;
        padding: 6px 13px;
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 500 13.5px/1.35 var(--font-body);
        white-space: nowrap;
        cursor: pointer;
        transition: background var(--dur-fast) var(--ease),
                    border-color var(--dur-fast) var(--ease),
                    color var(--dur-fast) var(--ease);
      }
      #${ACTION_BTN_ID}.lh-patch-trigger:hover:not(:disabled) {
        background: var(--accent-soft);
        border-color: var(--accent);
        color: var(--accent);
      }
      #${ACTION_BTN_ID}.lh-patch-trigger.has-review {
        border-color: var(--accent);
        color: var(--accent);
        background: var(--surface);
      }
      #${ACTION_BTN_ID}.lh-patch-trigger.has-review:hover:not(:disabled) {
        background: var(--accent-soft);
      }

      .finding-patch-btn {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 3px 9px;
        font: 500 12px/1.4 var(--font-body);
        border-radius: 999px;
        border: 1px solid rgba(var(--purple-rgb), 0.34);
        background: var(--accent-soft);
        color: var(--accent);
        cursor: pointer;
        white-space: nowrap;
        transition: background var(--dur-fast) var(--ease),
                    color var(--dur-fast) var(--ease),
                    border-color var(--dur-fast) var(--ease),
                    transform var(--dur-fast) var(--ease);
      }
      .finding-patch-btn:hover {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }
      .finding-patch-btn:active {
        transform: scale(0.96);
      }

      .lh-patch-backdrop {
        position: fixed;
        inset: 0;
        z-index: 72;
        background: var(--overlay);
        opacity: 0;
        pointer-events: none;
        transition: opacity var(--dur) var(--ease);
      }
      .lh-patch-backdrop.is-open {
        opacity: 1;
        pointer-events: auto;
      }

      .lh-patch-modal, .lh-patch-modal * {
        box-sizing: border-box;
      }
      .lh-patch-modal {
        position: fixed;
        top: 12px;
        right: 12px;
        bottom: 12px;
        z-index: 78;
        width: min(760px, calc(100vw - 24px));
        max-width: calc(100vw - 16px);
        display: flex;
        flex-direction: column;
        background: var(--surface);
        color: var(--text);
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-l);
        box-shadow: var(--shadow-lift);
        overflow: hidden;
        font-family: var(--font-body);
        transform: translateX(calc(100% + 28px));
        transition: transform var(--dur-enter) var(--ease);
      }
      .lh-patch-modal.is-open {
        transform: translateX(0);
      }

      .lh-patch-head {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 12px;
        padding: 15px 18px 13px;
        background: var(--surface-subtle);
        border-bottom: 1px solid var(--border);
        min-width: 0;
      }
      .lh-patch-head-copy {
        min-width: 0;
        flex: 1 1 auto;
      }
      .lh-patch-title-row {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .lh-patch-title-row h2 {
        margin: 0;
        font: 600 17px/1.3 var(--font-display);
        color: var(--text);
      }
      .lh-patch-badge {
        display: inline-flex;
        align-items: center;
        padding: 2px 8px;
        border-radius: 999px;
        background: var(--accent-soft);
        color: var(--accent);
        font: 600 11px/1.4 var(--font-mono);
      }
      .lh-patch-sub {
        margin: 4px 0 0;
        font-size: 12.5px;
        line-height: 1.5;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .lh-patch-close {
        flex: none;
        min-height: 30px;
        padding: 4px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text-secondary);
        font: 500 12.5px/1.3 var(--font-body);
        cursor: pointer;
      }
      .lh-patch-close:hover {
        background: var(--surface-hover);
        border-color: var(--border-strong);
        color: var(--text);
      }

      .lh-patch-body {
        flex: 1 1 auto;
        overflow-y: auto;
        overflow-x: hidden;
        padding: 16px 18px 20px;
        display: flex;
        flex-direction: column;
        gap: 14px;
        min-width: 0;
      }

      .lh-patch-honesty {
        display: flex;
        flex-direction: column;
        gap: 3px;
        padding: 10px 12px;
        border: 1px solid rgba(var(--warning-rgb), 0.34);
        border-radius: var(--radius-m);
        background: var(--warning-soft);
        color: var(--warning);
        font-size: 12.5px;
        line-height: 1.5;
        overflow-wrap: anywhere;
      }
      .lh-patch-honesty strong {
        font-weight: 600;
        font-size: 12.5px;
      }

      .lh-patch-card {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 13px 14px;
        border: 1px solid var(--border);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        min-width: 0;
      }
      .lh-patch-card-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
        min-width: 0;
      }
      .lh-patch-card-title {
        margin: 0;
        font: 600 13.5px/1.35 var(--font-display);
        color: var(--text);
      }

      .lh-patch-suggestions {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }
      .lh-patch-sug-pill {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        max-width: 100%;
        padding: 5px 10px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text-secondary);
        font: 500 12px/1.35 var(--font-body);
        cursor: pointer;
        text-align: left;
        overflow-wrap: anywhere;
        transition: background var(--dur-fast) var(--ease),
                    border-color var(--dur-fast) var(--ease),
                    color var(--dur-fast) var(--ease);
      }
      .lh-patch-sug-pill:hover {
        background: var(--surface-hover);
        border-color: var(--border-strong);
        color: var(--text);
      }
      .lh-patch-sug-pill[aria-pressed="true"] {
        background: var(--accent-soft);
        border-color: var(--accent);
        color: var(--accent);
        font-weight: 600;
      }

      .lh-patch-meta-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        min-width: 0;
      }
      .lh-patch-chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 8px;
        border-radius: 999px;
        border: 1px solid var(--border);
        background: var(--surface);
        color: var(--text-secondary);
        font: 500 11.5px/1.4 var(--font-mono);
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .lh-patch-chip.is-confirmed {
        border-color: rgba(var(--mark-rgb), 0.34);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .lh-patch-chip.is-unverified {
        border-color: rgba(var(--warning-rgb), 0.34);
        background: var(--warning-soft);
        color: var(--warning);
      }
      .lh-patch-chip.is-ok {
        border-color: rgba(var(--green-rgb), 0.34);
        background: var(--success-soft);
        color: var(--success);
      }
      .lh-patch-chip.is-accent {
        border-color: rgba(var(--purple-rgb), 0.34);
        background: var(--accent-soft);
        color: var(--accent);
      }

      .lh-patch-select-row {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
        min-width: 0;
      }
      .lh-patch-select-row label {
        font: 500 12px/1.3 var(--font-body);
        color: var(--text-secondary);
        flex: none;
      }
      .lh-patch-select-row select {
        flex: 1 1 200px;
        min-width: 0;
        max-width: 100%;
        min-height: 32px;
        padding: 4px 8px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 12.5px/1.4 var(--font-body);
      }

      .lh-patch-verbatim {
        margin: 0;
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 12.5px/1.6 var(--font-mono);
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        max-height: 150px;
        overflow-y: auto;
      }
      .lh-patch-verbatim mark {
        padding: 1px 3px;
        border-radius: 3px;
        background: var(--warning-soft);
        color: var(--warning);
        font-weight: 600;
      }

      .lh-patch-fields {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
        min-width: 0;
      }
      .lh-patch-field {
        display: flex;
        flex-direction: column;
        gap: 4px;
        min-width: 0;
      }
      .lh-patch-field label {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        font: 500 12px/1.35 var(--font-body);
        color: var(--text-secondary);
      }
      .lh-patch-field input,
      .lh-patch-field textarea {
        width: 100%;
        min-width: 0;
        padding: 7px 10px;
        border: 1px solid var(--control-border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 13px/1.45 var(--font-mono);
        resize: vertical;
      }
      .lh-patch-field input:focus,
      .lh-patch-field textarea:focus {
        outline: 2px solid var(--accent);
        outline-offset: 1px;
        border-color: var(--accent);
      }

      .lh-patch-peer-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
        padding: 7px 10px;
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12px;
        color: var(--text-secondary);
      }
      .lh-patch-peer-btn {
        padding: 3px 9px;
        border: 1px solid rgba(var(--purple-rgb), 0.36);
        border-radius: var(--radius-s);
        background: var(--accent-soft);
        color: var(--accent);
        font: 500 12px/1.35 var(--font-body);
        cursor: pointer;
      }
      .lh-patch-peer-btn:hover {
        background: var(--accent);
        border-color: var(--accent);
        color: var(--on-accent);
      }

      .lh-patch-run-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        flex-wrap: wrap;
      }
      .lh-patch-match-status {
        font: 500 12px/1.4 var(--font-body);
        color: var(--text-secondary);
      }
      .lh-patch-match-status.is-hit {
        color: var(--success);
      }
      .lh-patch-match-status.is-miss {
        color: var(--danger);
      }

      .lh-patch-error {
        padding: 10px 12px;
        border: 1px solid rgba(var(--mark-rgb), 0.36);
        border-radius: var(--radius-s);
        background: var(--danger-soft);
        color: var(--danger);
        font: 500 12.5px/1.5 var(--font-body);
        overflow-wrap: anywhere;
      }

      .lh-patch-kpi-strip {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(126px, 1fr));
        gap: 8px;
        min-width: 0;
      }
      .lh-patch-kpi {
        display: flex;
        flex-direction: column;
        gap: 2px;
        padding: 10px 11px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        min-width: 0;
      }
      .lh-patch-kpi span {
        font: 500 11.5px/1.3 var(--font-body);
        color: var(--text-secondary);
      }
      .lh-patch-kpi strong {
        font: 600 16px/1.3 var(--font-mono);
        color: var(--text);
        font-variant-numeric: tabular-nums;
      }
      .lh-patch-kpi small {
        font: 500 11px/1.3 var(--font-body);
        color: var(--text-muted);
      }
      .lh-patch-kpi.is-good {
        border-color: rgba(var(--green-rgb), 0.36);
        background: var(--success-soft);
      }
      .lh-patch-kpi.is-good strong,
      .lh-patch-kpi.is-good small {
        color: var(--success);
      }
      .lh-patch-kpi.is-bad {
        border-color: rgba(var(--mark-rgb), 0.36);
        background: var(--danger-soft);
      }
      .lh-patch-kpi.is-bad strong,
      .lh-patch-kpi.is-bad small {
        color: var(--danger);
      }

      .lh-patch-delta-lists {
        display: flex;
        flex-direction: column;
        gap: 8px;
        min-width: 0;
      }
      .lh-patch-delta-group {
        padding: 9px 11px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        font-size: 12.5px;
        line-height: 1.5;
        overflow-wrap: anywhere;
      }
      .lh-patch-delta-group.is-closed {
        border-color: rgba(var(--green-rgb), 0.36);
        background: var(--success-soft);
        color: var(--success);
      }
      .lh-patch-delta-group.is-regression {
        border-color: rgba(var(--mark-rgb), 0.36);
        background: var(--danger-soft);
        color: var(--danger);
      }
      .lh-patch-delta-group ul {
        margin: 4px 0 0;
        padding-left: 18px;
      }
      .lh-patch-delta-group code {
        font-family: var(--font-mono);
        font-size: 11.5px;
      }

      .lh-patch-split {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 8px;
        min-width: 0;
      }
      .lh-patch-pane {
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        overflow: hidden;
        min-width: 0;
      }
      .lh-patch-pane-head {
        padding: 6px 10px;
        border-bottom: 1px solid var(--border);
        background: var(--surface-subtle);
        font: 600 11.5px/1.3 var(--font-body);
        color: var(--text-secondary);
      }
      .lh-patch-pane.is-before .lh-patch-pane-head {
        color: var(--danger);
        background: var(--danger-soft);
      }
      .lh-patch-pane.is-after .lh-patch-pane-head {
        color: var(--success);
        background: var(--success-soft);
      }
      .lh-patch-lines {
        margin: 0;
        padding: 6px 0;
        font: 400 12px/1.55 var(--font-mono);
        max-height: 220px;
        overflow: auto;
      }
      .lh-patch-line {
        display: flex;
        gap: 8px;
        padding: 1px 10px;
        white-space: pre-wrap;
        overflow-wrap: anywhere;
      }
      .lh-patch-line-no {
        flex: none;
        min-width: 24px;
        text-align: right;
        color: var(--text-muted);
        user-select: none;
      }
      .lh-patch-line-txt {
        flex: 1 1 auto;
        min-width: 0;
      }
      .lh-patch-line.is-del {
        background: var(--danger-soft);
        color: var(--danger);
      }
      .lh-patch-line.is-add {
        background: var(--success-soft);
        color: var(--success);
      }

      .lh-patch-unified {
        margin: 0;
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: var(--radius-s);
        background: var(--surface);
        color: var(--text);
        font: 400 12px/1.55 var(--font-mono);
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        max-height: 220px;
        overflow: auto;
      }
      .lh-patch-unified .u-hdr { color: var(--text-muted); font-weight: 500; }
      .lh-patch-unified .u-hunk { color: var(--info); font-weight: 500; }
      .lh-patch-unified .u-del { display: block; background: var(--danger-soft); color: var(--danger); }
      .lh-patch-unified .u-add { display: block; background: var(--success-soft); color: var(--success); }

      .lh-patch-foot {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        flex-wrap: wrap;
        padding: 11px 18px;
        border-top: 1px solid var(--border);
        background: var(--surface-subtle);
      }
      .lh-patch-foot-status {
        margin: 0;
        font-size: 12px;
        color: var(--text-secondary);
        overflow-wrap: anywhere;
      }
      .lh-patch-foot-actions {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }

      .lh-patch-empty {
        padding: 20px 16px;
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-m);
        background: var(--surface-subtle);
        text-align: center;
      }
      .lh-patch-empty h3 {
        margin: 0 0 6px;
        font: 600 15px/1.35 var(--font-display);
        color: var(--text);
      }
      .lh-patch-empty p {
        margin: 0 0 12px;
        font-size: 13px;
        line-height: 1.55;
        color: var(--text-secondary);
      }

      @media (max-width: 600px) {
        .lh-patch-fields,
        .lh-patch-split {
          grid-template-columns: minmax(0, 1fr);
        }
      }
      @media (max-width: 520px) {
        .lh-patch-modal {
          top: 6px;
          right: 6px;
          bottom: 6px;
          left: 6px;
          width: auto;
          max-width: none;
          border-radius: var(--radius-m);
        }
        .lh-patch-head,
        .lh-patch-body,
        .lh-patch-foot {
          padding-inline: 12px;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .lh-patch-backdrop,
        .lh-patch-modal,
        #${ACTION_BTN_ID}.lh-patch-trigger,
        .finding-patch-btn,
        .lh-patch-sug-pill {
          transition: none;
        }
      }
    `;
    document.head.appendChild(style);
  }

  /* =========================================================================
   * Verbatim Anchor & Quick Suggestion Extraction (Zero Hallucination)
   * ========================================================================= */
  function locateTableCell(para, start, end) {
    if (!para || para.kind !== 'table' || !para.table || !Array.isArray(para.table.cells)) return null;
    if (!Number.isInteger(start) || !Number.isInteger(end) || start > end) return null;
    for (let r = 0; r < para.table.cells.length; r++) {
      const row = para.table.cells[r];
      if (!Array.isArray(row)) continue;
      for (let c = 0; c < row.length; c++) {
        const bounds = row[c];
        if (Array.isArray(bounds) && bounds.length === 2 && bounds[0] <= start && end <= bounds[1]) {
          return {row: r, col: c};
        }
      }
    }
    return null;
  }

  function extractAnchorTarget(anchor, paraById) {
    if (!anchor || typeof anchor !== 'object') return null;
    const kind = String(anchor.kind || '');
    let pid = typeof anchor.paragraph_id === 'string' && paraById.has(anchor.paragraph_id) ? anchor.paragraph_id : null;
    if (!pid && typeof anchor.ref === 'string' && paraById.has(anchor.ref) && ['paragraph', 'span', 'cell'].includes(kind)) {
      pid = anchor.ref;
    }
    if (!pid) return null;

    const para = paraById.get(pid);
    const text = typeof para?.text === 'string' ? para.text : '';
    if (!text) return null;

    let quote = typeof anchor.quote === 'string' ? anchor.quote : '';
    let start = Number.isInteger(anchor.start) ? anchor.start : null;
    let end = Number.isInteger(anchor.end) ? anchor.end : null;

    if (quote && start !== null && end !== null && text.slice(start, end) === quote) {
      // Exact span verified
    } else if (quote && text.includes(quote)) {
      start = text.indexOf(quote);
      end = start + quote.length;
    } else if (kind === 'paragraph') {
      const firstLine = (text.split('\n')[0] || text).trim().slice(0, 120);
      if (!firstLine || !text.includes(firstLine)) return null;
      quote = firstLine;
      start = text.indexOf(quote);
      end = start + quote.length;
    } else {
      return null;
    }

    const isTable = para.kind === 'table' && Boolean(para.table);
    const cellPos = isTable ? locateTableCell(para, start, end) : null;
    const locator = para.locator || {};
    let sourcePath = anchor.source_path || locator.source_path || null;
    let lineStart = Number.isInteger(anchor.source_line_start) ? anchor.source_line_start
      : (Number.isInteger(locator.line_start) ? locator.line_start : null);
    let lineEnd = Number.isInteger(anchor.source_line_end) ? anchor.source_line_end
      : (Number.isInteger(locator.line_end) ? locator.line_end : null);

    if (cellPos && Array.isArray(para.table?.source_cells)) {
      const origin = para.table.source_cells[cellPos.row]?.[cellPos.col];
      if (origin && typeof origin === 'object') {
        sourcePath = origin.source_path || sourcePath;
        if (Number.isInteger(origin.line_start)) lineStart = origin.line_start;
        if (Number.isInteger(origin.line_end)) lineEnd = origin.line_end;
      }
    }

    return {
      target_type: cellPos ? 'table_cell' : 'paragraph',
      paragraph_id: pid,
      table_id: cellPos ? pid : null,
      row: cellPos ? cellPos.row : null,
      col: cellPos ? cellPos.col : null,
      is_table: isTable,
      target_quote: quote,
      start,
      end,
      paragraph_text: text,
      anchor_label: anchor.label || `§${pid}`,
      source_path: sourcePath,
      source_line_start: lineStart,
      source_line_end: lineEnd,
    };
  }

  function buildSuggestions(doc, reviewObj, focusFindingId = null) {
    const paragraphs = Array.isArray(doc?.manuscript?.paragraphs) ? doc.manuscript.paragraphs : [];
    const findings = Array.isArray(reviewObj?.findings) ? reviewObj.findings : [];
    const paraById = new Map(paragraphs.map(p => [p.id, p]));

    const openFindings = findings
      .filter(f => f && f.id && OPEN_STATUSES.has(String(f.status || '').toLowerCase()))
      .sort((a, b) => {
        if (focusFindingId) {
          if (a.id === focusFindingId && b.id !== focusFindingId) return -1;
          if (b.id === focusFindingId && a.id !== focusFindingId) return 1;
        }
        const sa = STATUS_RANK[String(a.status || '').toLowerCase()] ?? 9;
        const sb = STATUS_RANK[String(b.status || '').toLowerCase()] ?? 9;
        if (sa !== sb) return sa - sb;
        const va = SEVERITY_RANK[String(a.severity || '').toLowerCase()] ?? 9;
        const vb = SEVERITY_RANK[String(b.severity || '').toLowerCase()] ?? 9;
        if (va !== vb) return va - vb;
        return String(a.id).localeCompare(String(b.id));
      });

    const out = [];
    const seen = new Set();

    for (const f of openFindings) {
      const anchors = Array.isArray(f.anchors) ? f.anchors : [];
      const extracted = anchors.map(a => extractAnchorTarget(a, paraById)).filter(Boolean);
      if (!extracted.length) continue;

      const proseFirst = [...extracted.filter(c => !c.is_table), ...extracted.filter(c => c.is_table)];
      const picks = (focusFindingId && f.id === focusFindingId) ? proseFirst.slice(0, 2) : [proseFirst[0]];

      for (const primary of picks) {
        const key = `${f.id}|${primary.paragraph_id}|${primary.target_quote}`;
        if (seen.has(key)) continue;
        seen.add(key);

        const peer = extracted.find(c => c !== primary) || null;
        const suggested = (peer && peer.target_quote && peer.target_quote !== primary.target_quote)
          ? peer.target_quote
          : primary.target_quote;

        out.push({
          finding_id: f.id,
          finding_title: f.title || f.id,
          finding_status: String(f.status || '').toLowerCase(),
          finding_severity: f.severity || 'medium',
          ...primary,
          peer_anchor_label: peer ? peer.anchor_label : null,
          peer_quote: peer ? peer.target_quote : null,
          suggested_replacement: suggested,
        });
        if (out.length >= 4) break;
      }
      if (out.length >= 4) break;
    }

    return out;
  }

  function formatLocation(item) {
    if (!item) return '—';
    const parts = [];
    if (item.source_path) {
      const line = Number.isInteger(item.source_line_start)
        ? (Number.isInteger(item.source_line_end) && item.source_line_end !== item.source_line_start
          ? `:L${item.source_line_start}-${item.source_line_end}`
          : `:L${item.source_line_start}`)
        : '';
      parts.push(`${item.source_path}${line}`);
    } else {
      parts.push(`§${item.paragraph_id || '—'}`);
    }
    if (item.target_type === 'table_cell' && Number.isInteger(item.row) && Number.isInteger(item.col)) {
      parts.push(`单元格 R${item.row}C${item.col}`);
    }
    return parts.join(' · ');
  }

  /* =========================================================================
   * Workbench Modal State
   * ========================================================================= */
  let modalOpen = false;
  let lastOpener = null;
  let suggestions = [];
  let activeSuggestionIdx = 0;
  let activeTarget = null;
  let lastResult = null;
  let isRunning = false;
  let boundInputRef = null;
  let isInjectingFindings = false;

  /* =========================================================================
   * Entry Point Injections (Action Bar & Finding Cards)
   * ========================================================================= */
  function ensureActionBarTrigger() {
    const existing = byId(ACTION_BTN_ID);
    const actionBar = document.querySelector('#review-tab .action-bar');
    if (!actionBar) return existing || null;

    let btn = existing;
    if (!btn) {
      btn = document.createElement('button');
      btn.type = 'button';
      btn.id = ACTION_BTN_ID;
      btn.className = 'btn lh-patch-trigger';
      btn.setAttribute('aria-haspopup', 'dialog');
      btn.setAttribute('aria-controls', MODAL_ID);
      btn.title = '在内存沙盒中试修段落或表格并即时复算规则工单（0 模型调用，不修改原稿）';
      btn.textContent = '✏️ 沙盒试修';
      btn.addEventListener('click', () => openPatchStudio(null, btn));
    }

    const rebuttalBtn = byId('open-rebuttal-studio');
    const runBtn = byId('run-review');
    if (rebuttalBtn && rebuttalBtn.parentElement === actionBar) {
      if (btn.previousElementSibling !== rebuttalBtn) {
        rebuttalBtn.insertAdjacentElement('afterend', btn);
      }
    } else if (runBtn && runBtn.parentElement === actionBar) {
      if (btn.parentElement !== actionBar) {
        runBtn.insertAdjacentElement('afterend', btn);
      }
    } else if (btn.parentElement !== actionBar) {
      actionBar.appendChild(btn);
    }

    const st = getState();
    btn.classList.toggle('has-review', Boolean(st.review && !st.dirty));
    return btn;
  }

  function injectFindingCardButtons() {
    const container = byId('findings');
    if (!container || isInjectingFindings) return;
    isInjectingFindings = true;
    try {
      const st = getState();
      const byFindingId = new Map(
        (Array.isArray(st.review?.findings) ? st.review.findings : []).map(f => [f.id, f])
      );

      container.querySelectorAll('article.finding[data-finding]').forEach(card => {
        const fid = card.dataset.finding;
        if (!fid) return;
        const finding = byFindingId.get(fid);
        const isResolved = finding
          ? String(finding.status || '').toLowerCase() === 'resolved'
          : Boolean(card.querySelector('.pill.resolved'));
        if (isResolved) return;

        const actions = card.querySelector('.finding-quick-actions');
        if (!actions || actions.querySelector('[data-open-patch-workbench]')) return;

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'finding-patch-btn';
        btn.dataset.openPatchWorkbench = fid;
        btn.title = '打开内存沙盒试修工作台，试改此工单锚点并即时复算规则结果（不改原稿）';
        btn.textContent = '✏️ 试修复算';
        btn.addEventListener('click', ev => {
          ev.stopPropagation();
          openPatchStudio(fid, btn);
        });

        const expBtn = actions.querySelector('.finding-exp-btn');
        if (expBtn) {
          expBtn.insertAdjacentElement('beforebegin', btn);
        } else {
          actions.appendChild(btn);
        }
      });
    } finally {
      isInjectingFindings = false;
    }
  }

  /* =========================================================================
   * Modal Construction & Rendering
   * ========================================================================= */
  function ensureModal() {
    if (byId(MODAL_ID)) return byId(MODAL_ID);

    const backdrop = document.createElement('div');
    backdrop.id = BACKDROP_ID;
    backdrop.className = 'lh-patch-backdrop';
    backdrop.hidden = true;
    backdrop.addEventListener('click', closePatchStudio);

    const dialog = document.createElement('section');
    dialog.id = MODAL_ID;
    dialog.className = 'lh-patch-modal';
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'patch-workbench-title');
    dialog.hidden = true;
    dialog.innerHTML = `
      <div class="lh-patch-head">
        <div class="lh-patch-head-copy">
          <div class="lh-patch-title-row">
            <h2 id="patch-workbench-title" tabindex="-1">✏️ 沙盒试修工作台</h2>
            <span class="lh-patch-badge">0 模型调用 · 内存沙盒</span>
          </div>
          <p class="lh-patch-sub">在内存副本中逐字试改原稿段落或表格单元格，立即运行确定性规则内核预演工单消除与回归风险。</p>
        </div>
        <button type="button" class="lh-patch-close" id="close-patch-workbench" aria-label="关闭沙盒试修工作台">关闭 Esc</button>
      </div>
      <div class="lh-patch-body" id="patch-workbench-body"></div>
      <div class="lh-patch-foot">
        <p class="lh-patch-foot-status" id="patch-workbench-status" role="status" aria-live="polite">内存沙盒就绪 · 不会修改当前工作区原稿</p>
        <div class="lh-patch-foot-actions">
          <button type="button" class="btn small" id="patch-copy-btn" disabled>📋 复制 .patch</button>
          <button type="button" class="btn small" id="patch-export-btn" disabled>⬇️ 导出补丁 (.patch)</button>
        </div>
      </div>
    `;

    document.body.appendChild(backdrop);
    document.body.appendChild(dialog);

    byId('close-patch-workbench').addEventListener('click', closePatchStudio);
    byId('patch-copy-btn').addEventListener('click', copyUnifiedPatch);
    byId('patch-export-btn').addEventListener('click', exportUnifiedPatch);
    return dialog;
  }

  function highlightVerbatimHtml(fullText, needle) {
    if (!needle) return esc(fullText);
    const idx = fullText.indexOf(needle);
    if (idx < 0) return esc(fullText);
    return (
      esc(fullText.slice(0, idx)) +
      '<mark>' + esc(fullText.slice(idx, idx + needle.length)) + '</mark>' +
      esc(fullText.slice(idx + needle.length))
    );
  }

  function renderUnifiedPatchHtml(patchText) {
    if (!patchText) {
      return '<span class="u-hdr">（本次试修未产生文本差异）</span>';
    }
    return patchText.split('\n').map(line => {
      if (line.startsWith('--- ') || line.startsWith('+++ ')) {
        return `<span class="u-hdr">${esc(line)}</span>`;
      }
      if (line.startsWith('@@ ')) {
        return `<span class="u-hunk">${esc(line)}</span>`;
      }
      if (line.startsWith('-')) {
        return `<span class="u-del">${esc(line)}</span>`;
      }
      if (line.startsWith('+')) {
        return `<span class="u-add">${esc(line)}</span>`;
      }
      return esc(line);
    }).join('\n');
  }

  function syncVerbatimPreview() {
    const preview = byId('patch-original-preview');
    const matchStatus = byId('patch-match-status');
    const quoteInput = byId('patch-target-quote');
    if (!preview || !matchStatus || !activeTarget) return;

    const fullText = activeTarget.paragraph_text || '';
    const needle = quoteInput ? quoteInput.value : (activeTarget.target_quote || '');

    if (activeTarget.target_type === 'table_cell' && !needle) {
      preview.innerHTML = highlightVerbatimHtml(fullText, activeTarget.target_quote || '');
      matchStatus.className = 'lh-patch-match-status is-hit';
      matchStatus.textContent = `✓ 将整格替换表单元格 R${activeTarget.row}C${activeTarget.col}`;
      return;
    }

    if (!needle) {
      preview.textContent = fullText;
      matchStatus.className = 'lh-patch-match-status is-miss';
      matchStatus.textContent = '请输入待替换的原文逐字片段';
      return;
    }

    const idx = fullText.indexOf(needle);
    preview.innerHTML = highlightVerbatimHtml(fullText, needle);
    if (idx >= 0) {
      matchStatus.className = 'lh-patch-match-status is-hit';
      matchStatus.textContent = `✓ 原文逐字命中（字符区间 ${idx}–${idx + needle.length}）`;
    } else {
      matchStatus.className = 'lh-patch-match-status is-miss';
      matchStatus.textContent = '✕ 未在当前段落中找到该逐字片段，复算将被安全拒绝';
    }
  }

  function renderResultHtml(res) {
    const before = res.counts_before || {};
    const after = res.counts_after || {};
    const closed = Array.isArray(res.closed_findings) ? res.closed_findings : [];
    const newlyAdded = Array.isArray(res.new_findings) ? res.new_findings : [];
    const persisted = Array.isArray(res.persisted_findings) ? res.persisted_findings : [];
    const blocks = Array.isArray(res.diff_blocks) ? res.diff_blocks : [];

    const confBefore = before.confirmed ?? 0;
    const confAfter = after.confirmed ?? 0;
    const confClass = confAfter < confBefore ? 'is-good' : (confAfter > confBefore ? 'is-bad' : '');
    const confDelta = confAfter - confBefore;

    const unvBefore = before.needs_verification ?? before.unverified ?? 0;
    const unvAfter = after.needs_verification ?? after.unverified ?? 0;
    const unvClass = unvAfter < unvBefore ? 'is-good' : (unvAfter > unvBefore ? 'is-bad' : '');

    const closedClass = closed.length > 0 ? 'is-good' : '';
    const regClass = newlyAdded.length > 0 ? 'is-bad' : 'is-good';

    const closedHtml = closed.length ? `
      <div class="lh-patch-delta-group is-closed">
        <strong>✓ 沙盒预演已消除（${closed.length} 项）</strong>
        <ul>${closed.map(f => `<li><code>${esc(f.id)}</code> — ${esc(f.title || f.id)}</li>`).join('')}</ul>
      </div>` : '';

    const regHtml = newlyAdded.length ? `
      <div class="lh-patch-delta-group is-regression">
        <strong>⚠ 回归告警：沙盒试修引入新工单（${newlyAdded.length} 项）</strong>
        <ul>${newlyAdded.map(f => `<li><code>${esc(f.id)}</code> — ${esc(f.title || f.id)}</li>`).join('')}</ul>
      </div>` : '';

    const unchangedNote = (!closed.length && !newlyAdded.length) ? `
      <div class="lh-patch-delta-group">
        本次沙盒试修后未消除现有工单，也未引入新增回归（仍保留 ${persisted.length} 项未决工单）。
      </div>` : '';

    const splitHtml = blocks.map(block => {
      const rows = Array.isArray(block.split_rows) ? block.split_rows : [];
      const beforeRows = rows.map(r => {
        const cls = (r.type === 'del' || r.type === 'replace') ? ' is-del' : '';
        const no = r.before_line != null ? String(r.before_line) : '';
        return `<div class="lh-patch-line${cls}"><span class="lh-patch-line-no">${esc(no)}</span><span class="lh-patch-line-txt">${esc(r.before_text)}</span></div>`;
      }).join('');
      const afterRows = rows.map(r => {
        const cls = (r.type === 'add' || r.type === 'replace') ? ' is-add' : '';
        const no = r.after_line != null ? String(r.after_line) : '';
        return `<div class="lh-patch-line${cls}"><span class="lh-patch-line-no">${esc(no)}</span><span class="lh-patch-line-txt">${esc(r.after_text)}</span></div>`;
      }).join('');
      return `
        <div class="lh-patch-card">
          <div class="lh-patch-card-head">
            <h3 class="lh-patch-card-title">对照差异 · ${esc(block.display_location || block.paragraph_id)}</h3>
            <span class="lh-patch-chip">SHA256 ${esc(String(res.sha256_before || '').slice(0, 8))} → ${esc(String(res.sha256_after || '').slice(0, 8))}</span>
          </div>
          <div class="lh-patch-split">
            <div class="lh-patch-pane is-before">
              <div class="lh-patch-pane-head">− 原稿（未修改）</div>
              <div class="lh-patch-lines">${beforeRows}</div>
            </div>
            <div class="lh-patch-pane is-after">
              <div class="lh-patch-pane-head">+ 沙盒试修预览</div>
              <div class="lh-patch-lines">${afterRows}</div>
            </div>
          </div>
        </div>`;
    }).join('');

    return `
      <div class="lh-patch-card" aria-label="沙盒复算前后对照指标">
        <div class="lh-patch-card-head">
          <h3 class="lh-patch-card-title">Before → After 确定性复算结果</h3>
          <span class="lh-patch-chip is-accent">offline-rules · 0 LLM</span>
        </div>
        <div class="lh-patch-kpi-strip">
          <div class="lh-patch-kpi ${confClass}">
            <span>已确认问题</span>
            <strong>${esc(confBefore)} → ${esc(confAfter)}</strong>
            <small>${confDelta === 0 ? '无变化' : (confDelta < 0 ? `减少 ${Math.abs(confDelta)} 项` : `增加 ${confDelta} 项`)}</small>
          </div>
          <div class="lh-patch-kpi ${unvClass}">
            <span>待核实事项</span>
            <strong>${esc(unvBefore)} → ${esc(unvAfter)}</strong>
            <small>仍需人工核验</small>
          </div>
          <div class="lh-patch-kpi ${closedClass}">
            <span>消除冲突</span>
            <strong>+${esc(closed.length)}</strong>
            <small>${closed.length ? '沙盒复算通过' : '尚未消除'}</small>
          </div>
          <div class="lh-patch-kpi ${regClass}">
            <span>新增回归</span>
            <strong>${esc(newlyAdded.length)}</strong>
            <small>${newlyAdded.length ? '发现新冲突' : '0 回归'}</small>
          </div>
        </div>
        <div class="lh-patch-delta-lists">
          ${closedHtml}
          ${regHtml}
          ${unchangedNote}
        </div>
      </div>
      ${splitHtml}
      <div class="lh-patch-card">
        <div class="lh-patch-card-head">
          <h3 class="lh-patch-card-title">Unified Diff (.patch)</h3>
          <span class="lh-patch-chip">${esc(res.patch_filename || 'sandbox.patch')}</span>
        </div>
        <pre class="lh-patch-unified">${renderUnifiedPatchHtml(res.unified_patch || '')}</pre>
      </div>
      <div class="lh-patch-honesty" role="note">
        <strong>沙盒试修预演 · 不自动关闭正式工单</strong>
        <span>${esc(res.honesty_notice || DEFAULT_HONESTY_NOTICE)}</span>
      </div>
    `;
  }

  function renderModalBody() {
    const body = byId('patch-workbench-body');
    const copyBtn = byId('patch-copy-btn');
    const exportBtn = byId('patch-export-btn');
    const statusEl = byId('patch-workbench-status');
    if (!body) return;

    const st = getState();
    const doc = st.input;
    const paragraphs = Array.isArray(doc?.manuscript?.paragraphs) ? doc.manuscript.paragraphs : [];

    if (!doc || !paragraphs.length) {
      if (copyBtn) copyBtn.disabled = true;
      if (exportBtn) exportBtn.disabled = true;
      if (statusEl) statusEl.textContent = '请先载入稿件后再开启沙盒试修。';
      body.innerHTML = `
        <div class="lh-patch-empty">
          <h3>尚未载入可编辑稿件</h3>
          <p>请先在「证据预审」工作区导入稿件或载入内置实稿，并执行一次本机核查。</p>
        </div>`;
      return;
    }

    if (!activeTarget) {
      const firstPara = paragraphs[0];
      const locator = firstPara.locator || {};
      const snippet = String(firstPara.text || '').split('\n')[0].trim().slice(0, 80);
      activeTarget = {
        finding_id: null,
        finding_title: null,
        finding_status: null,
        target_type: 'paragraph',
        paragraph_id: firstPara.id,
        table_id: null,
        row: null,
        col: null,
        is_table: firstPara.kind === 'table',
        target_quote: snippet,
        suggested_replacement: snippet,
        paragraph_text: firstPara.text || '',
        source_path: locator.source_path || null,
        source_line_start: Number.isInteger(locator.line_start) ? locator.line_start : null,
        source_line_end: Number.isInteger(locator.line_end) ? locator.line_end : null,
        peer_anchor_label: null,
        peer_quote: null,
      };
    }

    const sugHtml = suggestions.length ? `
      <div class="lh-patch-card">
        <div class="lh-patch-card-head">
          <h3 class="lh-patch-card-title">工单逐字锚点速选</h3>
          <span class="lh-patch-chip">${suggestions.length} 个可试修锚点</span>
        </div>
        <div class="lh-patch-suggestions" role="group" aria-label="可试修工单锚点">
          ${suggestions.map((s, idx) => `
            <button type="button" class="lh-patch-sug-pill" data-patch-sug="${idx}" aria-pressed="${String(idx === activeSuggestionIdx)}">
              <span>${s.finding_status === 'confirmed' ? '●' : '○'}</span>
              <span>${esc(s.paragraph_id)} · “${esc(s.target_quote.slice(0, 22))}${s.target_quote.length > 22 ? '…' : ''}”</span>
            </button>`).join('')}
        </div>
      </div>` : '';

    const findingBadge = activeTarget.finding_id
      ? `<span class="lh-patch-chip ${activeTarget.finding_status === 'confirmed' ? 'is-confirmed' : 'is-unverified'}">${esc(activeTarget.finding_id)} · ${esc(STATUS_LABELS[activeTarget.finding_status] || activeTarget.finding_status || '未决')}</span>`
      : '';

    const peerHintHtml = (activeTarget.peer_quote && activeTarget.peer_quote !== activeTarget.target_quote) ? `
      <div class="lh-patch-peer-bar">
        <span>同工单另一处锚点（${esc(activeTarget.peer_anchor_label || '对照锚点')}）写作 <code>${esc(activeTarget.peer_quote)}</code>（不代表真值）</span>
        <button type="button" class="lh-patch-peer-btn" id="patch-apply-peer">填入对照值 ${esc(activeTarget.peer_quote)}</button>
      </div>` : '';

    const paraOptions = paragraphs.map(p => {
      const loc = p.locator?.source_path ? ` (${p.locator.source_path})` : '';
      const previewTxt = String(p.text || '').replace(/\s+/g, ' ').slice(0, 44);
      return `<option value="${esc(p.id)}" ${p.id === activeTarget.paragraph_id ? 'selected' : ''}>${esc(p.id)}${esc(loc)} — ${esc(previewTxt)}</option>`;
    }).join('');

    const hasPatch = Boolean(lastResult && lastResult.unified_patch);
    if (copyBtn) copyBtn.disabled = !hasPatch;
    if (exportBtn) exportBtn.disabled = !hasPatch;

    body.innerHTML = `
      <div class="lh-patch-honesty" role="note">
        <strong>沙盒试修预演 · 不自动关闭正式工单</strong>
        <span>${esc(DEFAULT_HONESTY_NOTICE)}</span>
      </div>
      ${sugHtml}
      <div class="lh-patch-card">
        <div class="lh-patch-card-head">
          <h3 class="lh-patch-card-title">试修目标与逐字原文</h3>
          <span class="lh-patch-chip is-accent">${activeTarget.target_type === 'table_cell' ? '表格单元格模式' : '段落逐字模式'}</span>
        </div>
        <div class="lh-patch-meta-row">
          <span class="lh-patch-chip">段落 §${esc(activeTarget.paragraph_id)}</span>
          <span class="lh-patch-chip">${esc(formatLocation(activeTarget))}</span>
          ${findingBadge}
        </div>
        <div class="lh-patch-select-row">
          <label for="patch-para-select">切换目标段落</label>
          <select id="patch-para-select">${paraOptions}</select>
        </div>
        <pre class="lh-patch-verbatim" id="patch-original-preview"></pre>
        ${peerHintHtml}
        <div class="lh-patch-fields">
          <div class="lh-patch-field">
            <label for="patch-target-quote">待替换原文片段（逐字匹配）</label>
            <input id="patch-target-quote" type="text" autocomplete="off" spellcheck="false" value="${esc(activeTarget.target_quote || '')}" placeholder="输入段落中逐字出现的文本">
          </div>
          <div class="lh-patch-field">
            <label for="patch-replacement-text">试修替换为</label>
            <input id="patch-replacement-text" type="text" autocomplete="off" spellcheck="false" value="${esc(activeTarget.suggested_replacement ?? activeTarget.target_quote ?? '')}" placeholder="输入拟修订后的文本">
          </div>
        </div>
        <div class="lh-patch-run-row">
          <span class="lh-patch-match-status" id="patch-match-status" role="status"></span>
          <button type="button" class="btn primary small" id="patch-run-recheck" ${isRunning ? 'disabled' : ''}>${isRunning ? '正在沙盒复算…' : '⚡ 运行沙盒即时复算'}</button>
        </div>
        <div id="patch-error-slot"></div>
      </div>
      <div id="patch-result-area">${lastResult ? renderResultHtml(lastResult) : ''}</div>
    `;

    // Wire events
    body.querySelectorAll('[data-patch-sug]').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.patchSug);
        if (!Number.isInteger(idx) || !suggestions[idx]) return;
        activeSuggestionIdx = idx;
        activeTarget = {...suggestions[idx]};
        lastResult = null;
        renderModalBody();
      });
    });

    const paraSelect = byId('patch-para-select');
    if (paraSelect) {
      paraSelect.addEventListener('change', () => {
        const nextPara = paragraphs.find(p => p.id === paraSelect.value);
        if (!nextPara) return;
        const loc = nextPara.locator || {};
        const firstLine = String(nextPara.text || '').split('\n')[0].trim().slice(0, 80);
        activeSuggestionIdx = -1;
        activeTarget = {
          finding_id: null,
          finding_title: null,
          finding_status: null,
          target_type: 'paragraph',
          paragraph_id: nextPara.id,
          table_id: null,
          row: null,
          col: null,
          is_table: nextPara.kind === 'table',
          target_quote: firstLine,
          suggested_replacement: firstLine,
          paragraph_text: nextPara.text || '',
          source_path: loc.source_path || null,
          source_line_start: Number.isInteger(loc.line_start) ? loc.line_start : null,
          source_line_end: Number.isInteger(loc.line_end) ? loc.line_end : null,
          peer_anchor_label: null,
          peer_quote: null,
        };
        lastResult = null;
        renderModalBody();
      });
    }

    const quoteInput = byId('patch-target-quote');
    const replInput = byId('patch-replacement-text');
    if (quoteInput) {
      quoteInput.addEventListener('input', () => {
        activeTarget.target_quote = quoteInput.value;
        syncVerbatimPreview();
      });
    }
    if (replInput) {
      replInput.addEventListener('input', () => {
        activeTarget.suggested_replacement = replInput.value;
      });
      replInput.addEventListener('keydown', ev => {
        if (ev.key === 'Enter' && !ev.isComposing) {
          ev.preventDefault();
          void runSandboxRecheck();
        }
      });
    }

    byId('patch-apply-peer')?.addEventListener('click', () => {
      if (!activeTarget?.peer_quote || !replInput) return;
      replInput.value = activeTarget.peer_quote;
      activeTarget.suggested_replacement = activeTarget.peer_quote;
      replInput.focus();
    });

    byId('patch-run-recheck')?.addEventListener('click', () => {
      void runSandboxRecheck();
    });

    syncVerbatimPreview();
  }

  /* =========================================================================
   * Sandbox Recheck API Execution
   * ========================================================================= */
  async function runSandboxRecheck() {
    if (isRunning || !activeTarget) return;
    const st = getState();
    if (!st.input) {
      notify('尚未载入稿件，无法运行沙盒复算');
      return;
    }

    const quoteVal = byId('patch-target-quote')?.value ?? activeTarget.target_quote ?? '';
    const replVal = byId('patch-replacement-text')?.value ?? activeTarget.suggested_replacement ?? '';
    const errSlot = byId('patch-error-slot');
    const runBtn = byId('patch-run-recheck');
    const statusEl = byId('patch-workbench-status');
    const resultArea = byId('patch-result-area');

    if (errSlot) errSlot.innerHTML = '';

    const editObj = activeTarget.target_type === 'table_cell'
      ? {
          target_type: 'table_cell',
          table_id: activeTarget.table_id || activeTarget.paragraph_id,
          row: activeTarget.row,
          col: activeTarget.col,
          target_quote: quoteVal || undefined,
          replacement_text: replVal,
        }
      : {
          target_type: 'paragraph',
          paragraph_id: activeTarget.paragraph_id,
          target_quote: quoteVal,
          replacement_text: replVal,
        };

    isRunning = true;
    if (runBtn) {
      runBtn.disabled = true;
      runBtn.textContent = '正在沙盒复算…';
    }
    if (statusEl) statusEl.textContent = '正在内存沙盒中重新运行确定性规则引擎…';

    try {
      const resp = await fetch(API_ENDPOINT, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          document: st.input,
          edits: [editObj],
          baseline_review: st.review && !st.dirty ? st.review : null,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || data.ok === false) {
        throw new Error(data?.error || `沙盒复算失败（HTTP ${resp.status}）`);
      }

      lastResult = data;
      if (resultArea) resultArea.innerHTML = renderResultHtml(data);
      const copyBtn = byId('patch-copy-btn');
      const exportBtn = byId('patch-export-btn');
      const hasPatch = Boolean(data.unified_patch);
      if (copyBtn) {
        copyBtn.disabled = !hasPatch;
        copyBtn.textContent = '📋 复制 .patch';
      }
      if (exportBtn) exportBtn.disabled = !hasPatch;

      const closedN = (data.closed_findings || []).length;
      const newN = (data.new_findings || []).length;
      if (statusEl) {
        statusEl.textContent = `沙盒复算完成：消除 ${closedN} 项冲突，新增回归 ${newN} 项（原稿未修改）`;
      }
      notify(`沙盒复算完成：消除 ${closedN} 项 · 回归 ${newN} 项`);
    } catch (err) {
      const msg = err?.message || '未知错误';
      if (errSlot) {
        errSlot.innerHTML = `<div class="lh-patch-error" role="alert">无法完成沙盒复算：${esc(msg)}</div>`;
      }
      if (statusEl) statusEl.textContent = '沙盒试修未执行：' + msg;
    } finally {
      isRunning = false;
      const latestRunBtn = byId('patch-run-recheck');
      if (latestRunBtn) {
        latestRunBtn.disabled = false;
        latestRunBtn.textContent = '⚡ 运行沙盒即时复算';
      }
    }
  }

  async function copyUnifiedPatch() {
    if (!lastResult?.unified_patch) return;
    const ok = await copyToClipboard(lastResult.unified_patch);
    const btn = byId('patch-copy-btn');
    if (ok) {
      if (btn) {
        btn.textContent = '✓ 已复制 .patch';
        clearTimeout(btn._resetTimer);
        btn._resetTimer = setTimeout(() => { btn.textContent = '📋 复制 .patch'; }, 1800);
      }
      notify('已复制 Unified Patch 到剪贴板');
    } else {
      notify('复制失败，请手动选中补丁区域复制');
    }
  }

  function exportUnifiedPatch() {
    if (!lastResult?.unified_patch) return;
    const filename = lastResult.patch_filename || 'LunHeng-Sandbox-Patch.patch';
    triggerDownload(lastResult.unified_patch, 'text/x-diff;charset=utf-8', filename);
    notify('已导出补丁文件：' + filename);
  }

  /* =========================================================================
   * Open / Close Lifecycle
   * ========================================================================= */
  function openPatchStudio(findingId = null, opener = null) {
    injectScopedStyles();
    const dialog = ensureModal();
    const backdrop = byId(BACKDROP_ID);
    const st = getState();

    lastOpener = opener || document.activeElement;
    boundInputRef = st.input || null;
    lastResult = null;
    suggestions = buildSuggestions(st.input, st.review, findingId);
    activeSuggestionIdx = suggestions.length ? 0 : -1;
    activeTarget = suggestions.length ? {...suggestions[0]} : null;

    renderModalBody();

    modalOpen = true;
    backdrop.hidden = false;
    dialog.hidden = false;
    requestAnimationFrame(() => {
      backdrop.classList.add('is-open');
      dialog.classList.add('is-open');
    });
    byId('patch-workbench-title')?.focus({preventScroll: true});
  }

  function closePatchStudio() {
    if (!modalOpen) return;
    modalOpen = false;
    const dialog = byId(MODAL_ID);
    const backdrop = byId(BACKDROP_ID);
    dialog?.classList.remove('is-open');
    backdrop?.classList.remove('is-open');
    setTimeout(() => {
      if (!modalOpen) {
        if (dialog) dialog.hidden = true;
        if (backdrop) backdrop.hidden = true;
      }
    }, 210);
    if (lastOpener && lastOpener.isConnected && typeof lastOpener.focus === 'function') {
      lastOpener.focus({preventScroll: true});
    }
  }

  /* =========================================================================
   * Boot & Observers
   * ========================================================================= */
  function boot() {
    injectScopedStyles();
    ensureActionBarTrigger();
    injectFindingCardButtons();

    const findingsEl = byId('findings');
    if (findingsEl && typeof MutationObserver !== 'undefined') {
      const observer = new MutationObserver(() => {
        injectFindingCardButtons();
      });
      observer.observe(findingsEl, {childList: true, subtree: true});
    }
  }

  window.addEventListener('lunheng:state', () => {
    queueMicrotask(() => {
      ensureActionBarTrigger();
      injectFindingCardButtons();
      const st = getState();
      if (modalOpen && st.input !== boundInputRef) {
        boundInputRef = st.input || null;
        lastResult = null;
        suggestions = buildSuggestions(st.input, st.review, null);
        activeSuggestionIdx = suggestions.length ? 0 : -1;
        activeTarget = suggestions.length ? {...suggestions[0]} : null;
        renderModalBody();
      }
    });
  });

  document.addEventListener('keydown', ev => {
    if (ev.key === 'Escape' && modalOpen) {
      ev.preventDefault();
      closePatchStudio();
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, {once: true});
  } else {
    boot();
  }

  window.lunhengPatchStudio = {
    open(findingId = null) {
      openPatchStudio(findingId, document.activeElement);
    },
    close: closePatchStudio,
    getState: () => ({
      open: modalOpen,
      activeTarget: activeTarget ? {...activeTarget} : null,
      lastResult,
    }),
  };
})();
