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

  const PENDING_TAG = '[待作者补证 / Pending Author Verification]';

  function getState() {
    return typeof state !== 'undefined' && state ? state : {};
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

  function switchTab(tabName) {
    if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
      window.lunhengApp.showTab(tabName);
      return true;
    }
    const navBtn = document.querySelector(`.nav[data-tab="${tabName}"]`);
    if (navBtn) {
      navBtn.click();
      return true;
    }
    return false;
  }

  function jsonEncode(obj) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(obj);
    }
    return JSON.stringify(obj);
  }

  function pulseElement(el) {
    if (!el) return;
    el.classList.remove('lh-tour-spotlight');
    void el.offsetWidth;
    el.classList.add('lh-tour-spotlight');
    clearTimeout(el._lhSpotlightTimer);
    el._lhSpotlightTimer = setTimeout(() => el.classList.remove('lh-tour-spotlight'), 2600);
  }

  function triggerDownload(content, mimeType, filename) {
    if (typeof downloadText === 'function') {
      downloadText(content, mimeType, filename);
      return;
    }
    const blob = new Blob([content], {type: mimeType || 'text/plain;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename || 'rebuttal-letter.md';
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
        // Fall through to execCommand fallback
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
   * Feature A: Interactive Point-by-Point Rebuttal & Diff Studio Modal
   * ========================================================================= */
  const STYLE_META = [
    {id: 'academic_zh', label: '中文学术回复', ext: '.md'},
    {id: 'academic_en', label: 'English Response', ext: '.md'},
    {id: 'latex', label: 'LaTeX 模板', ext: '.tex'},
  ];

  let modalOpen = false;
  let activeStyle = 'academic_zh';
  let lastDraft = null;
  let lastOpener = null;
  let fetchSeq = 0;

  function ensureRebuttalTrigger() {
    if (byId('open-rebuttal-studio')) return byId('open-rebuttal-studio');
    const actionBar = document.querySelector('#review-tab .action-bar');
    if (!actionBar) return null;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'open-rebuttal-studio';
    btn.className = 'btn lh-rebuttal-trigger';
    btn.setAttribute('aria-haspopup', 'dialog');
    btn.setAttribute('aria-controls', 'rebuttal-studio-modal');
    btn.title = '生成带逐字原文锚点与修订对照的审稿回复信（0 模型调用）';
    btn.textContent = '✉️ 审稿回复信';
    btn.addEventListener('click', () => openRebuttalStudio(btn));

    const runBtn = byId('run-review');
    if (runBtn && runBtn.parentElement === actionBar) {
      runBtn.insertAdjacentElement('afterend', btn);
    } else {
      actionBar.appendChild(btn);
    }
    return btn;
  }

  function syncTriggerState() {
    const btn = ensureRebuttalTrigger();
    if (!btn) return;
    const st = getState();
    const ready = Boolean(st.review && !st.dirty);
    btn.classList.toggle('has-review', ready);
  }

  function ensureRebuttalModal() {
    if (byId('rebuttal-studio-modal')) return byId('rebuttal-studio-modal');

    const backdrop = document.createElement('div');
    backdrop.id = 'rebuttal-studio-backdrop';
    backdrop.className = 'lh-modal-backdrop';
    backdrop.hidden = true;
    backdrop.addEventListener('click', closeRebuttalStudio);

    const dialog = document.createElement('section');
    dialog.id = 'rebuttal-studio-modal';
    dialog.className = 'lh-rebuttal-modal';
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'rebuttal-studio-title');
    dialog.hidden = true;
    dialog.innerHTML = `
      <div class="lh-rebuttal-head">
        <div class="lh-rebuttal-head-copy">
          <div class="lh-rebuttal-title-row">
            <h2 id="rebuttal-studio-title" tabindex="-1">✉️ 审稿回复信工作室</h2>
            <span class="lh-rebuttal-badge" id="rebuttal-studio-engine">0 模型调用 · 确定性锚点</span>
          </div>
          <p class="lh-rebuttal-sub" id="rebuttal-studio-sub">基于真实规则工单、逐字原文锚点与修订对照生成可追溯回复信。</p>
        </div>
        <button type="button" class="lh-modal-close" id="close-rebuttal-studio" aria-label="关闭审稿回复信">关闭 Esc</button>
      </div>
      <div class="lh-rebuttal-toolbar">
        <div class="lh-style-pills" role="group" aria-label="回复信格式模板">
          ${STYLE_META.map(s => `
            <button type="button" class="lh-style-pill" data-rebuttal-style="${esc(s.id)}" aria-pressed="${String(s.id === activeStyle)}">${esc(s.label)}</button>
          `).join('')}
        </div>
        <div class="lh-kpi-pills" id="rebuttal-kpi-pills" aria-live="polite">
          <span class="lh-kpi-pill is-resolved">已解决 <b>—</b></span>
          <span class="lh-kpi-pill is-open">待修订 <b>—</b></span>
          <span class="lh-kpi-pill is-anchors">锚点引用 <b>—</b></span>
        </div>
      </div>
      <div class="lh-rebuttal-body" id="rebuttal-studio-body"></div>
      <div class="lh-rebuttal-foot">
        <p class="lh-rebuttal-status" id="rebuttal-studio-status" role="status" aria-live="polite">等待读取核查记录</p>
        <div class="lh-rebuttal-actions">
          <button type="button" class="btn small" id="rebuttal-copy-btn" disabled>📋 复制全文</button>
          <button type="button" class="btn primary small" id="rebuttal-export-btn" disabled>⬇️ 导出 (.md)</button>
        </div>
      </div>
    `;

    document.body.appendChild(backdrop);
    document.body.appendChild(dialog);

    byId('close-rebuttal-studio').addEventListener('click', closeRebuttalStudio);
    dialog.querySelectorAll('[data-rebuttal-style]').forEach(btn => {
      btn.addEventListener('click', () => setRebuttalStyle(btn.dataset.rebuttalStyle));
    });
    byId('rebuttal-copy-btn').addEventListener('click', copyRebuttalContent);
    byId('rebuttal-export-btn').addEventListener('click', exportRebuttalFile);
    return dialog;
  }

  function buildRevisionContext(st) {
    const history = Array.isArray(st.history) ? st.history : [];
    const report = st.revisionTrack?.report || null;
    if (history.length >= 2) {
      const ctx = {
        history: history.slice(0, -1),
        previous_review: history[history.length - 2],
      };
      if (report && Array.isArray(report.items)) {
        ctx.items = report.items;
      }
      return ctx;
    }
    if (report) return report;
    return null;
  }

  function composeClientFallback(review, doc, authorNote, style) {
    const findings = Array.isArray(review?.findings) ? review.findings : [];
    const paras = new Map(((doc?.manuscript?.paragraphs) || []).map(p => [p.id, p]));
    const title = doc?.manuscript?.title || review?.title || 'Untitled Manuscript';
    const version = review?.version || 1;
    const anchors = [];
    const seen = new Map();
    const items = [];
    let resolved = 0;
    let confirmed = 0;
    let needsVerification = 0;

    for (const f of findings) {
      const rawSt = String(f.status || '').toLowerCase();
      const bucket = rawSt === 'resolved' ? 'resolved'
        : rawSt === 'confirmed' ? 'confirmed'
        : (rawSt === 'unverified' || rawSt === 'needs_verification') ? 'needs_verification'
        : 'other';
      if (bucket === 'resolved') resolved++;
      else if (bucket === 'confirmed') confirmed++;
      else if (bucket === 'needs_verification') needsVerification++;

      const cits = [];
      for (const a of (f.anchors || [])) {
        const pid = a.paragraph_id || (['paragraph', 'span', 'cell'].includes(a.kind) ? a.ref : null);
        const p = pid ? paras.get(pid) : null;
        const quote = a.quote || (p ? String(p.text || '').slice(0, 180) : '');
        const key = `${pid || ''}|${quote}|${a.ref || ''}`;
        let entry = seen.get(key);
        if (!entry) {
          entry = {
            id: `E${anchors.length + 1}`,
            ref: a.ref || pid || '',
            kind: a.kind || 'paragraph',
            label: a.label || (pid ? `§${pid}` : (a.ref || 'Anchor')),
            paragraph_id: pid,
            quote,
            start: Number.isInteger(a.start) ? a.start : null,
            end: Number.isInteger(a.end) ? a.end : null,
            source_path: a.source_path || p?.locator?.source_path || null,
            source_lines: a.source_line_start != null
              ? (a.source_line_end && a.source_line_end !== a.source_line_start ? `${a.source_line_start}-${a.source_line_end}` : String(a.source_line_start))
              : (p?.locator?.line_start != null ? String(p.locator.line_start) : null),
          };
          anchors.push(entry);
          seen.set(key, entry);
        }
        cits.push(entry);
      }
      items.push({
        finding_id: f.id || 'finding',
        status_bucket: bucket,
        title: f.title || f.id || 'Finding',
        detail: f.detail || '',
        action: f.action || '',
        resolution: bucket === 'resolved' ? (f.resolution || '') : '',
        verification_label: bucket === 'resolved' ? '' : PENDING_TAG,
        citation_ids: cits.map(c => c.id),
        citations: cits,
      });
    }

    const honesty = style === 'academic_en'
      ? `Client fallback preview (0 LLM calls). Unresolved items remain tagged ${PENDING_TAG}; passing checks does not guarantee acceptance.`
      : `本机前端回退预览（0 模型调用）。所有未闭环事项均标注 ${PENDING_TAG}，不代表录用或外部实证保证。`;

    const lines = style === 'latex'
      ? [
          `% LunHeng Rebuttal Draft (v${version})`,
          `\\section*{Point-by-Point Response: ${title}}`,
          `\\paragraph*{Epistemic Honesty Notice} ${honesty}`,
          '',
          ...items.flatMap(it => [
            `\\subsection*{${it.finding_id}: ${it.title}${it.verification_label ? ' ' + it.verification_label : ''}}`,
            '\\begin{quote}',
            it.detail || it.title,
            '\\end{quote}',
            `Anchors: ${it.citation_ids.map(c => `\\textbf{[${c}]}`).join(', ') || 'None'}`,
            '',
          ]),
        ]
      : [
          style === 'academic_en' ? `# Point-by-Point Response — ${title}` : `# 审稿意见逐条回复信（草稿）— 《${title}》`,
          '',
          `> ${honesty}`,
          '',
          ...(authorNote ? [style === 'academic_en' ? '## Author Note' : '## 作者说明', '', `> ${authorNote}`, ''] : []),
          ...items.flatMap(it => [
            `### \`${it.finding_id}\` — ${it.title}${it.verification_label ? ' ' + it.verification_label : ''}`,
            `- ${it.detail || it.title}`,
            `- Anchors: ${it.citation_ids.map(c => `\`[${c}]\``).join(' ') || '—'}`,
            '',
          ]),
        ];

    const safe = String(title).replace(/[^a-zA-Z0-9\u4e00-\u9fa5_-]+/g, '_').slice(0, 36) || 'manuscript';
    return {
      ok: true,
      style,
      filename: style === 'latex' ? `LunHeng-Rebuttal-${safe}-v${version}.tex` : `LunHeng-Rebuttal-${safe}-v${version}-${style === 'academic_en' ? 'en' : 'zh'}.md`,
      mime_type: style === 'latex' ? 'application/x-tex; charset=utf-8' : 'text/markdown; charset=utf-8',
      summary: {
        total: items.length,
        resolved,
        confirmed,
        needs_verification: needsVerification,
        anchors_count: anchors.length,
      },
      content: lines.join('\n'),
      items,
      anchors,
      diff_items: [],
      honesty_notice: honesty,
      _fallback: true,
    };
  }

  function updateStyleButtons() {
    document.querySelectorAll('#rebuttal-studio-modal [data-rebuttal-style]').forEach(btn => {
      const isCurrent = btn.dataset.rebuttalStyle === activeStyle;
      btn.setAttribute('aria-pressed', String(isCurrent));
    });
    const exportBtn = byId('rebuttal-export-btn');
    if (exportBtn) {
      const ext = activeStyle === 'latex' ? '.tex' : '.md';
      exportBtn.textContent = `⬇️ 导出 (${ext})`;
    }
  }

  function updateKpiPills(summary) {
    const kpi = byId('rebuttal-kpi-pills');
    if (!kpi) return;
    if (!summary) {
      kpi.innerHTML = `
        <span class="lh-kpi-pill is-resolved">已解决 <b>—</b></span>
        <span class="lh-kpi-pill is-open">待修订 <b>—</b></span>
        <span class="lh-kpi-pill is-anchors">锚点引用 <b>—</b></span>`;
      return;
    }
    const openCount = Number(summary.confirmed || 0) + Number(summary.needs_verification || 0);
    const openTitle = `已确认 ${summary.confirmed ?? 0} · 待核实 ${summary.needs_verification ?? 0}`;
    kpi.innerHTML = `
      <span class="lh-kpi-pill is-resolved" title="已通过定向复核的规则工单">已解决 <b>${esc(summary.resolved ?? 0)}</b></span>
      <span class="lh-kpi-pill is-open" title="${esc(openTitle)}">待修订 <b>${esc(openCount)}</b></span>
      <span class="lh-kpi-pill is-anchors" title="已抽取的逐字原文/表格锚点数">锚点引用 <b>${esc(summary.anchors_count ?? 0)}</b></span>`;
  }

  function collectAnchors(draft) {
    if (Array.isArray(draft?.anchors) && draft.anchors.length) return draft.anchors;
    const seen = new Set();
    const out = [];
    for (const item of (draft?.items || [])) {
      for (const cit of (item.citations || [])) {
        if (!cit || seen.has(cit.id)) continue;
        seen.add(cit.id);
        out.push(cit);
      }
    }
    return out;
  }

  function jumpToCitation(cit) {
    if (!cit) return;
    closeRebuttalStudio();
    switchTab('review');

    const opener = byId('open-rebuttal-studio') || document.body;
    const locLabel = [
      cit.source_path ? `${cit.source_path}${cit.source_lines ? ':L' + cit.source_lines : ''}` : null,
      cit.table_id || null,
      cit.cell || null,
    ].filter(Boolean).join(' · ') || '审稿回复信引用';

    let jumped = false;
    if (cit.paragraph_id && typeof window.navigateEvidenceSource === 'function') {
      jumped = Boolean(window.navigateEvidenceSource({
        paragraphId: cit.paragraph_id,
        quote: cit.quote || undefined,
        start: Number.isInteger(cit.start) ? cit.start : undefined,
        end: Number.isInteger(cit.end) ? cit.end : undefined,
        origin: opener,
        originTab: 'review',
        title: `[${cit.id}] 审稿回复信锚点`,
        location: locLabel,
        returnLabel: '返回审稿回复信入口 →',
      }));
    }

    if (!jumped && typeof findingSourceTarget === 'function') {
      const target = findingSourceTarget({
        kind: cit.kind || (cit.paragraph_id ? 'paragraph' : 'table'),
        ref: cit.ref || cit.paragraph_id || '',
        paragraph_id: cit.paragraph_id || undefined,
      });
      if (target) {
        if (typeof focusFindingSource === 'function') {
          focusFindingSource(target, target.querySelector('.ref') || target);
        } else {
          target.scrollIntoView({behavior: 'smooth', block: 'center'});
        }
        jumped = true;
      }
    }

    if (!jumped && cit.paragraph_id && typeof paragraphSourceTarget === 'function') {
      const block = paragraphSourceTarget(cit.paragraph_id);
      if (block) {
        if (typeof emphasizeSourceBlock === 'function') emphasizeSourceBlock(block);
        block.scrollIntoView({behavior: 'smooth', block: 'center'});
        jumped = true;
      }
    }

    if (jumped) {
      markTourStepDone('locate');
      notify(`已跳转到回复信锚点 [${cit.id}]${cit.paragraph_id ? ' · §' + cit.paragraph_id : ''}`);
    } else {
      notify(`未在当前原稿栏找到锚点 [${cit.id}]（${cit.ref || cit.paragraph_id || '未知位置'}）`);
    }
  }

  function renderNoReviewState(isDirty) {
    lastDraft = null;
    updateKpiPills(null);
    byId('rebuttal-copy-btn').disabled = true;
    byId('rebuttal-export-btn').disabled = true;
    byId('rebuttal-studio-status').textContent = isDirty ? '材料已修改，请先重新核查后再生成回复信。' : '尚未执行证据预审。';
    const body = byId('rebuttal-studio-body');
    body.innerHTML = `
      <div class="lh-rebuttal-empty">
        <h3>${isDirty ? '材料已更新，等待重新核查' : '请先完成一次本机证据预审'}</h3>
        <p>${isDirty
          ? '当前稿件与上次审查快照不一致。为确保回复信中的每一处 [E#] 引文与前后对照严格真实，请先重新发起确定性核查。'
          : '审稿回复信生成器采用 100% 确定性编排（0 模型调用），严格引用当前核查工单与逐字原文锚点，绝不编造未核查的修订声明。'}</p>
        <div class="lh-empty-actions">
          <button type="button" class="btn primary small" id="rebuttal-run-now">⚡ 立即发起本机预审</button>
          <button type="button" class="btn small" id="rebuttal-load-qasper">📄 一键载入 QASPER 实稿冲突</button>
        </div>
      </div>`;

    byId('rebuttal-run-now')?.addEventListener('click', () => {
      closeRebuttalStudio();
      switchTab('review');
      byId('run-review')?.click();
    });
    byId('rebuttal-load-qasper')?.addEventListener('click', () => {
      closeRebuttalStudio();
      triggerQasperFixture();
    });
  }

  function renderDraft(draft) {
    lastDraft = draft;
    updateKpiPills(draft.summary);
    const copyBtn = byId('rebuttal-copy-btn');
    const exportBtn = byId('rebuttal-export-btn');
    copyBtn.disabled = !draft.content;
    exportBtn.disabled = !draft.content;
    copyBtn.textContent = '📋 复制全文';

    const anchors = collectAnchors(draft);
    const diffs = Array.isArray(draft.diff_items) ? draft.diff_items : [];
    const linesCount = String(draft.content || '').split('\n').length;

    const diffsHtml = diffs.length ? `
      <section class="lh-section-block" aria-label="修订前后对照">
        <div class="lh-section-head">
          <h3>Before → After 修订对照</h3>
          <span class="lh-section-meta">${diffs.length} 处真实变更</span>
        </div>
        <div class="lh-diff-list">
          ${diffs.map(d => `
            <article class="lh-diff-card">
              <div class="lh-diff-head">
                <span class="lh-diff-id">${esc(d.finding_id)}</span>
                <span class="lh-diff-transition">${esc(d.status_transition || 'updated')}</span>
              </div>
              ${d.location ? `<div class="lh-diff-loc">定位：${esc(d.location)}</div>` : ''}
              <div class="lh-diff-grid">
                <div class="lh-diff-side is-before">
                  <span class="lh-diff-side-label">- BEFORE 修改前</span>
                  <p>${esc(d.before_excerpt || '—')}</p>
                </div>
                <div class="lh-diff-side is-after">
                  <span class="lh-diff-side-label">+ AFTER 修改后</span>
                  <p>${esc(d.after_excerpt || '—')}</p>
                </div>
              </div>
            </article>
          `).join('')}
        </div>
      </section>` : '';

    const anchorsHtml = anchors.length ? `
      <section class="lh-section-block" aria-label="逐字原文锚点索引">
        <div class="lh-section-head">
          <h3>可点击 [E#] 逐字证据锚点</h3>
          <span class="lh-section-meta">点击直达原稿段落</span>
        </div>
        <div class="lh-anchor-chips">
          ${anchors.map((cit, idx) => {
            const loc = [
              cit.paragraph_id ? `§${cit.paragraph_id}` : (cit.ref || ''),
              cit.source_path ? `${cit.source_path}${cit.source_lines ? ':L' + cit.source_lines : ''}` : (cit.source_lines ? `L${cit.source_lines}` : ''),
              cit.cell || '',
            ].filter(Boolean).join(' · ');
            const quotePreview = cit.quote ? `“${cit.quote.slice(0, 26)}${cit.quote.length > 26 ? '…' : ''}”` : '';
            return `<button type="button" class="lh-anchor-chip" data-rebuttal-anchor="${idx}" title="${esc([loc, cit.quote].filter(Boolean).join(' — '))}">
              <span class="lh-anchor-eid">[${esc(cit.id)}]</span>
              <span class="lh-anchor-text">${esc([loc, quotePreview].filter(Boolean).join(' · '))}</span>
            </button>`;
          }).join('')}
        </div>
      </section>` : '';

    const body = byId('rebuttal-studio-body');
    body.innerHTML = `
      <div class="lh-honesty-banner" role="note">
        <strong>学术诚实边界：</strong>${esc(draft.honesty_notice || '')}
      </div>
      ${diffsHtml}
      ${anchorsHtml}
      <section class="lh-section-block" aria-label="审稿回复信全文预览">
        <div class="lh-section-head">
          <h3>回复信全文预览</h3>
          <span class="lh-section-meta">${esc(draft.filename || '')} · ${linesCount} 行</span>
        </div>
        <div class="lh-preview-wrap">
          <div class="lh-preview-bar">
            <span>${esc(draft.mime_type || 'text/markdown')}</span>
            <span>${esc(String((draft.content || '').length))} 字符</span>
          </div>
          <pre class="lh-preview-code" id="rebuttal-preview-code">${esc(draft.content || '')}</pre>
        </div>
      </section>`;

    body.querySelectorAll('[data-rebuttal-anchor]').forEach(chip => {
      chip.addEventListener('click', () => {
        const idx = Number(chip.dataset.rebuttalAnchor);
        jumpToCitation(anchors[idx]);
      });
    });

    byId('rebuttal-studio-status').textContent = draft._fallback
      ? '已由本地前端回退模式生成（0 模型调用 · 严格诚实标注）。'
      : `已由服务端确定性引擎生成（${draft.summary?.total ?? 0} 项工单 · ${draft.summary?.anchors_count ?? 0} 处逐字锚点）。`;
  }

  async function refreshRebuttalDraft() {
    ensureRebuttalModal();
    updateStyleButtons();
    const st = getState();
    const title = st.input?.manuscript?.title || '当前稿件';
    const ver = st.review?.version ? `v${st.review.version}` : '未核查';
    byId('rebuttal-studio-sub').textContent = `${title} · ${ver} · 自动纳入作者回应与修订前后对照`;

    if (!st.review || st.dirty) {
      renderNoReviewState(Boolean(st.dirty));
      return;
    }

    const seq = ++fetchSeq;
    const statusEl = byId('rebuttal-studio-status');
    const bodyEl = byId('rebuttal-studio-body');
    statusEl.textContent = '正在按逐字原文锚点编排审稿回复信…';
    bodyEl.innerHTML = `<div class="lh-rebuttal-empty"><p>正在抽取逐字原文锚点、修订前后对照与诚实边界声明…</p></div>`;
    byId('rebuttal-copy-btn').disabled = true;
    byId('rebuttal-export-btn').disabled = true;

    const payload = {
      review: st.review,
      document: st.input,
      author_note: byId('response')?.value || '',
      style: activeStyle,
    };
    const revCtx = buildRevisionContext(st);
    if (revCtx) payload.revision = revCtx;

    try {
      const resp = await fetch('/api/rebuttal-draft', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(payload),
      });
      if (seq !== fetchSeq) return;
      if (resp.status === 404) {
        renderDraft(composeClientFallback(st.review, st.input, payload.author_note, activeStyle));
        return;
      }
      const data = await resp.json();
      if (seq !== fetchSeq) return;
      if (!resp.ok || !data?.ok) {
        throw new Error(data?.error || `生成失败（HTTP ${resp.status}）`);
      }
      renderDraft(data);
    } catch (err) {
      if (seq !== fetchSeq) return;
      if (err instanceof TypeError) {
        renderDraft(composeClientFallback(st.review, st.input, payload.author_note, activeStyle));
        return;
      }
      statusEl.textContent = '生成失败：' + (err?.message || '未知错误');
      bodyEl.innerHTML = `
        <div class="lh-rebuttal-empty">
          <h3>未能生成审稿回复信</h3>
          <p>${esc(err?.message || '请检查本地服务状态后重试。')}</p>
          <div class="lh-empty-actions">
            <button type="button" class="btn small" id="rebuttal-retry-btn">重新生成</button>
          </div>
        </div>`;
      byId('rebuttal-retry-btn')?.addEventListener('click', refreshRebuttalDraft);
    }
  }

  function openRebuttalStudio(opener = null) {
    const dialog = ensureRebuttalModal();
    const backdrop = byId('rebuttal-studio-backdrop');
    lastOpener = opener || document.activeElement;
    modalOpen = true;
    backdrop.hidden = false;
    dialog.hidden = false;
    requestAnimationFrame(() => {
      backdrop.classList.add('is-open');
      dialog.classList.add('is-open');
    });
    byId('rebuttal-studio-title')?.focus({preventScroll: true});
    markTourStepDone('rebuttal');
    void refreshRebuttalDraft();
  }

  function closeRebuttalStudio() {
    if (!modalOpen) return;
    modalOpen = false;
    const dialog = byId('rebuttal-studio-modal');
    const backdrop = byId('rebuttal-studio-backdrop');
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

  function setRebuttalStyle(style) {
    if (!STYLE_META.some(s => s.id === style)) return;
    activeStyle = style;
    updateStyleButtons();
    if (modalOpen) void refreshRebuttalDraft();
  }

  async function copyRebuttalContent() {
    if (!lastDraft?.content) return;
    const ok = await copyToClipboard(lastDraft.content);
    const btn = byId('rebuttal-copy-btn');
    if (ok) {
      if (btn) {
        btn.textContent = '✓ 已复制全文';
        clearTimeout(btn._resetTimer);
        btn._resetTimer = setTimeout(() => { btn.textContent = '📋 复制全文'; }, 1800);
      }
      notify('已复制审稿回复信全文到剪贴板');
    } else {
      notify('复制失败，请手动选中预览区域复制');
    }
  }

  function exportRebuttalFile() {
    if (!lastDraft?.content) return;
    const ext = activeStyle === 'latex' ? '.tex' : '.md';
    const filename = lastDraft.filename || `LunHeng-Rebuttal${ext}`;
    const mime = lastDraft.mime_type || (activeStyle === 'latex' ? 'application/x-tex; charset=utf-8' : 'text/markdown; charset=utf-8');
    triggerDownload(lastDraft.content, mime, filename);
    notify('已导出审稿回复信：' + filename);
  }

  /* =========================================================================
   * Feature B: 90-Second Interactive Judge Guided Tour (🎯 评委导览)
   * ========================================================================= */
  const TOUR_STEPS = [
    {
      id: 'qasper',
      num: '01',
      title: '01 一键载入 QASPER 实稿冲突',
      desc: '零密钥秒级载入多文件 LaTeX 论文并自动完成确定性预审',
    },
    {
      id: 'locate',
      num: '02',
      title: '02 定位原稿源码行与证据批注',
      desc: '点击工单逐字锚点，在原稿中聚光灯高亮精确源码行与单元格',
    },
    {
      id: 'ecosystem',
      num: '03',
      title: '03 零密钥攻防 openJiuwen 护栏与连接器',
      desc: '实测 VerbatimEvidenceRail 实时拦截幻觉引文与越权工具调用',
    },
    {
      id: 'workflow',
      num: '04',
      title: '04 体验 WorkSwarm 双轨拓扑与 WAL 恢复',
      desc: '查看双轨蜂群阶段拓扑、预算守卫与 WAL 人工关口暂停/恢复',
    },
    {
      id: 'rebuttal',
      num: '05',
      title: '05 一键生成带锚点审稿回复信',
      desc: '导出中/英/LaTeX 逐条回复信，带 [E#] 原文锚点与诚实边界',
    },
  ];

  let tourOpen = false;
  let activeTourStep = 'qasper';
  const completedSteps = new Set();

  function triggerQasperFixture() {
    switchTab('review');
    const card = document.querySelector(
      '#fixture-deck [data-fixture="qasper_mutated"], #scenario-deck [data-fixture="qasper_mutated"]'
    );
    if (card && !card.disabled) {
      card.scrollIntoView({behavior: 'smooth', block: 'center'});
      pulseElement(card);
      card.click();
      return true;
    }
    if (window.lunhengInnovations && typeof window.lunhengInnovations.loadScenarioFixture === 'function') {
      void window.lunhengInnovations.loadScenarioFixture('qasper_mutated');
      return true;
    }
    const reviewTab = byId('review-tab');
    if (reviewTab) pulseElement(reviewTab);
    return false;
  }

  function ensureTourTrigger() {
    if (byId('open-judge-tour')) return byId('open-judge-tour');
    const host =
      document.querySelector('.topbar-actions') ||
      document.querySelector('.cmd-actions') ||
      byId('quick-theme-toggle')?.parentElement;
    if (!host) return null;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'open-judge-tour';
    btn.className = host.classList.contains('cmd-actions') ? 'cmd-chip lh-tour-trigger' : 'lh-tour-trigger';
    btn.setAttribute('aria-expanded', 'false');
    btn.setAttribute('aria-controls', 'judge-tour-card');
    btn.title = '打开 90 秒评委交互导览（5 步完整体验论衡核心能力）';
    btn.innerHTML = '<span class="lh-tour-ico" aria-hidden="true">🎯</span><span class="lh-tour-label">评委导览</span>';
    btn.addEventListener('click', toggleJudgeTour);

    const assistantBtn = byId('open-workspace-assistant');
    if (assistantBtn && assistantBtn.parentElement === host) {
      assistantBtn.insertAdjacentElement('afterend', btn);
    } else {
      host.appendChild(btn);
    }
    return btn;
  }

  function ensureTourCard() {
    if (byId('judge-tour-card')) return byId('judge-tour-card');
    const card = document.createElement('aside');
    card.id = 'judge-tour-card';
    card.className = 'lh-tour-card';
    card.setAttribute('role', 'region');
    card.setAttribute('aria-label', '90 秒评委交互导览');
    card.hidden = true; // Strictly collapsed on initial load!
    card.innerHTML = `
      <div class="lh-tour-head">
        <div class="lh-tour-head-copy">
          <h2>🎯 90 秒评委导览</h2>
          <p id="judge-tour-progress-text">0 / 5 步已体验 · 点击任意步骤直达</p>
        </div>
        <button type="button" class="lh-modal-close" id="close-judge-tour" aria-label="收起评委导览">✕</button>
      </div>
      <div class="lh-tour-progress-track" aria-hidden="true"><div class="lh-tour-progress-fill" id="judge-tour-progress-fill"></div></div>
      <ol class="lh-tour-steps" id="judge-tour-steps"></ol>
      <div class="lh-tour-foot">
        <button type="button" class="text-btn" id="judge-tour-reset">重置进度</button>
        <button type="button" class="btn primary small" id="judge-tour-next">下一步 →</button>
      </div>
    `;
    document.body.appendChild(card);

    byId('close-judge-tour').addEventListener('click', closeJudgeTour);
    byId('judge-tour-reset').addEventListener('click', () => {
      completedSteps.clear();
      activeTourStep = TOUR_STEPS[0].id;
      renderTourSteps();
      notify('已重置评委导览进度');
    });
    byId('judge-tour-next').addEventListener('click', () => {
      const next = TOUR_STEPS.find(s => !completedSteps.has(s.id)) || TOUR_STEPS[0];
      runTourStep(next.id);
    });

    renderTourSteps();
    return card;
  }

  function renderTourSteps() {
    const list = byId('judge-tour-steps');
    if (!list) return;
    list.innerHTML = TOUR_STEPS.map(step => {
      const done = completedSteps.has(step.id);
      const isActive = activeTourStep === step.id;
      return `<li>
        <button type="button" class="lh-tour-step-btn${done ? ' is-done' : ''}${isActive ? ' is-active' : ''}" data-tour-step="${esc(step.id)}">
          <span class="lh-tour-check" aria-hidden="true">${done ? '✓' : esc(step.num)}</span>
          <span class="lh-tour-step-copy">
            <span class="lh-tour-step-title">${esc(step.title)}</span>
            <span class="lh-tour-step-desc">${esc(step.desc)}</span>
          </span>
          <span class="lh-tour-arrow" aria-hidden="true">${done ? '重看' : '↗'}</span>
        </button>
      </li>`;
    }).join('');

    list.querySelectorAll('[data-tour-step]').forEach(btn => {
      btn.addEventListener('click', () => runTourStep(btn.dataset.tourStep));
    });

    const doneCount = completedSteps.size;
    const total = TOUR_STEPS.length;
    const pct = Math.round((doneCount / total) * 100);
    const fill = byId('judge-tour-progress-fill');
    if (fill) fill.style.width = `${pct}%`;
    const text = byId('judge-tour-progress-text');
    if (text) {
      text.textContent = doneCount === total
        ? `${doneCount} / ${total} 步全部完成 · 感谢评委检阅`
        : `${doneCount} / ${total} 步已体验 · 点击任意步骤直达`;
    }
    const nextBtn = byId('judge-tour-next');
    if (nextBtn) {
      nextBtn.textContent = doneCount === total ? '重新导览 ↺' : '下一步 →';
    }
  }

  function markTourStepDone(stepId) {
    if (!TOUR_STEPS.some(s => s.id === stepId)) return;
    if (!completedSteps.has(stepId)) {
      completedSteps.add(stepId);
      renderTourSteps();
    }
  }

  function syncTourProgressFromState() {
    const st = getState();
    const title = String(st.input?.manuscript?.title || '').toLowerCase();
    const srcName = String(st.provenance?.filename || '').toLowerCase();
    if (st.review && !st.dirty && (title.includes('qasper') || srcName.includes('qasper') || srcName.includes('2105'))) {
      completedSteps.add('qasper');
    }
    const ecoTab = byId('ecosystem-tab');
    if (ecoTab && !ecoTab.hidden) completedSteps.add('ecosystem');
    const wfTab = byId('workflow-tab');
    if (wfTab && !wfTab.hidden) completedSteps.add('workflow');
    if (modalOpen) completedSteps.add('rebuttal');
    renderTourSteps();
  }

  function runTourStep(stepId) {
    activeTourStep = stepId;
    if (stepId === 'qasper') {
      const triggered = triggerQasperFixture();
      if (triggered) markTourStepDone('qasper');
    } else if (stepId === 'locate') {
      switchTab('review');
      const findingsEl = byId('findings');
      const sourceEl = byId('source-content');
      const firstAnchor = findingsEl?.querySelector('.finding .anchor');
      if (firstAnchor) {
        const det = firstAnchor.closest('details');
        if (det) det.open = true;
        firstAnchor.click();
        pulseElement(sourceEl);
        pulseElement(findingsEl);
        markTourStepDone('locate');
      } else {
        if (findingsEl) {
          findingsEl.scrollIntoView({behavior: 'smooth', block: 'center'});
          pulseElement(findingsEl);
        }
        if (sourceEl) pulseElement(sourceEl);
        notify('提示：先完成步骤 01 载入实稿后，即可点击任意工单锚点定位原稿源码行');
      }
    } else if (stepId === 'ecosystem') {
      switchTab('ecosystem');
      markTourStepDone('ecosystem');
      setTimeout(() => {
        const sandbox = document.querySelector('#ecosystem-tab .eco-sandbox-panel') || byId('ecosystem-tab');
        if (sandbox) {
          sandbox.scrollIntoView({behavior: 'smooth', block: 'start'});
          pulseElement(sandbox);
        }
      }, 120);
    } else if (stepId === 'workflow') {
      switchTab('workflow');
      markTourStepDone('workflow');
      setTimeout(() => {
        const arena = byId('swarm-arena-panel') || byId('workflow-tab');
        if (arena) {
          arena.scrollIntoView({behavior: 'smooth', block: 'start'});
          pulseElement(arena);
        }
      }, 100);
    } else if (stepId === 'rebuttal') {
      openRebuttalStudio(byId('open-judge-tour'));
      markTourStepDone('rebuttal');
    }
    renderTourSteps();
  }

  function openJudgeTour() {
    const card = ensureTourCard();
    tourOpen = true;
    card.hidden = false;
    const trigger = byId('open-judge-tour');
    if (trigger) trigger.setAttribute('aria-expanded', 'true');
    syncTourProgressFromState();
  }

  function closeJudgeTour() {
    if (!tourOpen) return;
    tourOpen = false;
    const card = byId('judge-tour-card');
    if (card) card.hidden = true;
    const trigger = byId('open-judge-tour');
    if (trigger) {
      trigger.setAttribute('aria-expanded', 'false');
      trigger.focus({preventScroll: true});
    }
  }

  function toggleJudgeTour() {
    if (tourOpen) closeJudgeTour();
    else openJudgeTour();
  }

  /* =========================================================================
   * Lifecycle & Event Listeners
   * ========================================================================= */
  function boot() {
    ensureRebuttalTrigger();
    ensureTourTrigger();
    ensureTourCard(); // Created with hidden=true (strictly collapsed on initial load)
    syncTriggerState();
    syncTourProgressFromState();

    // Observe tab visibility changes for automatic tour progress checkmarks
    const tabObserver = new MutationObserver(() => {
      syncTourProgressFromState();
    });
    for (const tid of ['ecosystem-tab', 'workflow-tab', 'review-tab']) {
      const el = byId(tid);
      if (el) tabObserver.observe(el, {attributes: true, attributeFilter: ['hidden']});
    }

    document.addEventListener('click', ev => {
      if (ev.target?.closest?.('#rail-sb-run')) markTourStepDone('ecosystem');
      if (ev.target?.closest?.('#swarm-arena-start-mock, #swarm-arena-start-live, #workflow-start')) markTourStepDone('workflow');
    }, {passive: true});
  }

  window.addEventListener('lunheng:state', () => {
    queueMicrotask(() => {
      syncTriggerState();
      syncTourProgressFromState();
      if (modalOpen) void refreshRebuttalDraft();
    });
  });

  window.addEventListener('lunheng:source', () => {
    markTourStepDone('locate');
  });

  document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape') return;
    if (modalOpen) {
      ev.preventDefault();
      closeRebuttalStudio();
      return;
    }
    if (tourOpen) {
      ev.preventDefault();
      closeJudgeTour();
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, {once: true});
  } else {
    boot();
  }

  window.lunhengRebuttalStudio = {
    open: openRebuttalStudio,
    close: closeRebuttalStudio,
    refresh: refreshRebuttalDraft,
    setStyle: setRebuttalStyle,
    copy: copyRebuttalContent,
    exportFile: exportRebuttalFile,
    getState: () => ({open: modalOpen, style: activeStyle, draft: lastDraft}),
  };

  window.lunhengJudgeTour = {
    open: openJudgeTour,
    close: closeJudgeTour,
    toggle: toggleJudgeTour,
    runStep: runTourStep,
    refreshProgress: syncTourProgressFromState,
    getState: () => ({open: tourOpen, activeStep: activeTourStep, completed: [...completedSteps]}),
  };
})();
