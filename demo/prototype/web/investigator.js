'use strict';
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const drawer = $('investigator-drawer');
  const backdrop = $('investigator-backdrop');
  const stream = $('inv-stream');
  const input = $('inv-input');
  const sendBtn = $('inv-send');
  const allowBox = $('inv-allow-model');
  let activeFindingId = null;
  let lastRailAudit = null;
  let owner = state.input, ownerReview = state.review, ownerEpoch = workspaceEpoch;
  let request = null;
  const initialMarkup = stream.innerHTML;
  const budgetLabel = $('inv-budget-text')?.textContent;
  function syncOwner() {
    if (owner === state.input && ownerReview === state.review && ownerEpoch === workspaceEpoch) return;
    owner = state.input; ownerReview = state.review; ownerEpoch = workspaceEpoch;
    request?.abort(); request = null; lastRailAudit = null; activeFindingId = null;
    allowBox.checked = false; sendBtn.disabled = false; input.value = '';
    stream.innerHTML = initialMarkup;
    if ($('inv-budget-text')) $('inv-budget-text').textContent = budgetLabel;
    if ($('inv-budget-fill')) $('inv-budget-fill').style.width = '0%';
    if (drawer.classList.contains('open')) close();
  }
  window.addEventListener('lunheng:state', syncOwner);

  function open(finding = null) {
    if (!drawer || !backdrop) return;
    syncOwner();
    allowBox.checked = false;
    activeFindingId = finding ? finding.id : null;
    const label = $('inv-target-label');
    if (label) {
      label.textContent = finding
        ? `聚焦工单：${finding.title || finding.id}（${finding.id}）`
        : '范围：当前稿件全部已核查记录';
    }
    backdrop.hidden = false;
    requestAnimationFrame(() => {
      backdrop.classList.add('open');
      drawer.classList.add('open');
      drawer.setAttribute('aria-hidden', 'false');
    });
    input?.focus();
    if (finding) {
      const q = `请调用工具深入核查工单 ${finding.id}（${finding.title || ''}）：检查目标段落原文与上下文、复算相关事实，判断是实锤矛盾还是语境限定，并给出精确逐字修订建议。`;
      if (input) input.value = q;
    }
  }

  function close() {
    if (!drawer || !backdrop) return;
    drawer.classList.remove('open');
    backdrop.classList.remove('open');
    drawer.setAttribute('aria-hidden', 'true');
    allowBox.checked = false;
    setTimeout(() => { if (!drawer.classList.contains('open')) backdrop.hidden = true; }, 220);
  }

  function updateBudget(budget) {
    if (!budget) return;
    const used = Number(budget.used_tokens || 0);
    const max = Math.max(1, Number(budget.max_tokens || 16000));
    const pct = Math.min(100, Math.round((used / max) * 100));
    if ($('inv-budget-text')) $('inv-budget-text').textContent = `Context ${used}/${Math.round(max / 1000)}k`;
    if ($('inv-budget-fill')) $('inv-budget-fill').style.width = pct + '%';
  }

  function locateParagraph(citation) {
    const pid = citation.paragraph_id;
    close();
    const located = window.navigateEvidenceSource({paragraphId: pid, quote: citation.quote, start: citation.start,
      end: citation.end, origin: $('open-investigator'), originTab: window.lunhengRoutes.find(tab => !$(tab + '-tab').hidden),
      title: '调查引文', returnLabel: '返回调查入口'});
    if (!located) {
      toast(`未在当前原稿栏找到段落 ${pid}`);
    }
  }

  function appendUser(text) {
    const empty = stream.querySelector('.inv-empty');
    if (empty) empty.remove();
    const div = document.createElement('div');
    div.className = 'inv-turn-user';
    div.textContent = text;
    stream.append(div);
    stream.scrollTop = stream.scrollHeight;
  }

  function appendLoading() {
    const el = document.createElement('article');
    el.className = 'inv-turn-agent';
    el.innerHTML = `<div class="inv-rail-strip"><span class="inv-badge">openJiuwen ReActAgent 正在规划与调用工具…</span></div><p class="muted" style="margin:0;">正在读取原稿片段、复算事实并由 VerbatimEvidenceRail 校验逐字证据…</p>`;
    stream.append(el);
    stream.scrollTop = stream.scrollHeight;
    return el;
  }

  function renderTurn(el, data, findingId) {
    lastRailAudit = data.investigation_id || null;
    updateBudget(data.context_budget);
    const audit = data.rail_audit || {};
    const okRail = (audit.citations_rejected || 0) === 0 && (audit.authority_violations || 0) === 0;
    const modeLabel = data.mode === 'openjiuwen-react-agent'
      ? `openJiuwen ReActAgent · ${data.model || ''}`
      : '本地零密钥确定性模式';

    const traceHtml = (data.trace || []).length ? `
      <div class="inv-trace"><details open>
        <summary>执行轨迹与工具调用（${data.trace.length} 步 · 工具调用 ${audit.tool_calls || 0} 次）</summary>
        <ol class="inv-trace-list">${data.trace.map(step => `
          <li class="inv-trace-item is-${esc(step.status || 'ok')}">
            <span class="inv-trace-kind">${esc(step.kind || 'step')}</span>
            <span><b>${esc(step.name)}</b> — ${esc(step.summary)}</span>
            <span class="inv-trace-ms">${step.elapsed_ms != null ? step.elapsed_ms + 'ms' : ''}</span>
          </li>`).join('')}</ol>
      </details></div>` : '';

    const citationsHtml = (data.citations || []).length ? `
      <div class="inv-citations">${data.citations.map((cit, i) => `
        <button type="button" class="inv-cit-chip" data-inv-loc="${i}" title="${esc(cit.quote)}">
          ✓ ${esc(cit.paragraph_id)}${cit.source_lines ? ' · L' + esc(String(cit.source_lines)) : ''} · “${esc(cit.quote.slice(0, 26))}${cit.quote.length > 26 ? '…' : ''}”
        </button>`).join('')}</div>` : '';

    const rejectedHtml = (data.rejected_citations || []).length
      ? `<p class="muted" style="margin:0;font-size:12px;color:var(--danger);">VerbatimEvidenceRail 已自动拦截 ${data.rejected_citations.length} 条未逐字命中原稿的候选引文（span_unbound），绝不展示为已验证证据。</p>`
      : '';

    const patchesHtml = (data.patches || []).map((patch, idx) => `
      <div class="inv-patch">
        <div class="inv-patch-head">
          <span>逐字修订建议 #${idx + 1} · ${esc(patch.paragraph_id)}${patch.source_path ? ' · ' + esc(patch.source_path) : ''}</span>
          <span>✓ 原文逐字校验通过</span>
        </div>
        <pre class="inv-diff-del">- ${esc(patch.target_quote)}</pre>
        <pre class="inv-diff-add">+ ${esc(patch.replacement_text)}</pre>
        <div class="inv-patch-foot">
          <span>理由：${esc(patch.rationale)}</span>
          <div class="button-row">
            <button type="button" class="text-btn" data-inv-loc="${esc(patch.paragraph_id)}">聚光灯定位</button>
            <button type="button" class="text-btn" data-inv-copy="${idx}">复制改稿</button>
            <button type="button" class="btn small" data-inv-fill="${idx}">填入作者回应</button>
          </div>
        </div>
      </div>`).join('');

    const usageText = data.usage && (data.usage.input_tokens || data.usage.output_tokens)
      ? `Tokens: ${data.usage.input_tokens || 0} in / ${data.usage.output_tokens || 0} out`
      : data.mode === 'openjiuwen-react-agent' || data.error ? '模型用量未返回' : '本机处理 · 模型调用 0';

    el.innerHTML = `
      <div class="inv-rail-strip">
        <span class="inv-badge">${esc(modeLabel)}</span>
        <span class="inv-rail-pill ${okRail ? 'ok' : 'warn'}">
          ${okRail ? '✓' : '⚠'} VerbatimRail：命中 ${audit.citations_verified || 0}/${audit.citations_checked || 0} · 越权 ${audit.authority_violations || 0}
        </span>
      </div>
      <p class="inv-answer">${esc(data.answer || '')}</p>
      ${citationsHtml}
      ${rejectedHtml}
      ${patchesHtml}
      ${traceHtml}
      <div class="inv-rail-strip" style="color:var(--text-muted);font-size:11.5px;">
        <span>${esc(usageText)} · 演进版本 v${esc(data.evolution?.evolution_version ?? 0)}</span>
        <div style="display:inline-flex;align-items:center;gap:8px;">
          <button type="button" class="text-btn inv-save-exp-btn" style="font-size:11.5px;padding:2px 6px;">★ 沉淀为审稿经验</button>
          <span>模型意见不自动关闭规则工单</span>
        </div>
      </div>`;

    const saveExpBtn = el.querySelector('.inv-save-exp-btn');
    if (saveExpBtn) {
      saveExpBtn.onclick = () => {
        const cit = (data.citations || [])[0];
        const title = findingId ? `工单 ${findingId} 语境核查口径` : '自主调查核查口径';
        const pattern = cit ? cit.quote.slice(0, 140) : (data.answer || '').slice(0, 100);
        if (window.lunhengExperience && typeof window.lunhengExperience.prefillFromFinding === 'function') {
          close();
          window.lunhengExperience.prefillFromFinding({
            id: findingId || '',
            title,
            detail: pattern,
          });
        }
      };
    }

    el.querySelectorAll('[data-inv-loc]').forEach(btn => {
      btn.onclick = () => locateParagraph(data.citations[Number(btn.dataset.invLoc)]);
    });
    el.querySelectorAll('[data-inv-copy]').forEach(btn => {
      btn.onclick = async () => {
        const patch = (data.patches || [])[Number(btn.dataset.invCopy)];
        if (!patch) return;
        try {
          await navigator.clipboard.writeText(patch.replacement_text);
          toast('已复制修订后文本');
        } catch (_) {
          toast('复制失败，请手动选取 Diff 文本');
        }
      };
    });
    el.querySelectorAll('[data-inv-fill]').forEach(btn => {
      btn.onclick = () => {
        const patch = (data.patches || [])[Number(btn.dataset.invFill)];
        if (!patch) return;
        const box = $('response');
        if (box) {
          const line = `【针对 ${patch.paragraph_id}】拟将「${patch.target_quote.slice(0, 60)}」修改为「${patch.replacement_text.slice(0, 120)}」（依据：${patch.rationale}）`;
          box.value = box.value ? `${box.value}\n${line}` : line;
          close();
          showTab('review');
          box.scrollIntoView({behavior: 'smooth', block: 'center'});
          box.focus();
          toast('已带入作者回应栏（提交修订材料后将由规则内核复核）');
        }
      };
    });
    stream.scrollTop = stream.scrollHeight;
  }

  async function submit(text) {
    const q = String(text || '').trim();
    syncOwner();
    if (!q || sendBtn.disabled || state.locked) return;
    if (!state.review || state.dirty) {
      toast('请先完成当前材料的本机核查，再调查已绑定的工单。'); return;
    }
    const epoch = workspaceEpoch, inputAtStart = state.input, reviewAtStart = state.review;
    const controller = new AbortController();
    request = controller;
    const current = () => request === controller && epoch === workspaceEpoch && state.input === inputAtStart && state.review === reviewAtStart;
    const allowModel = allowBox.checked;
    allowBox.checked = false;
    appendUser(q);
    input.value = '';
    sendBtn.disabled = true;
    const card = appendLoading();
    const invBadge = $('inv-engine-badge');
    if (invBadge) invBadge.textContent = allowModel ? '在线 ReAct 调查中…' : '本地确定性调查中…';
    if (allowModel) window.lunhengSetModelActivity?.(true, 'ReAct 调查员');
    try {
      const payload = {
        session: state.review ? authorSessionPayload() : {},
        prompt: q,
        finding_id: activeFindingId,
        allow_model: allowModel,
      };
      const timer = setTimeout(() => controller.abort(), 110000);
      let resp;
      try {
        resp = await fetch('/api/agent/investigate', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: lunhengJSON.stringify(payload),
          signal: controller.signal,
        });
      } finally {
        clearTimeout(timer);
      }
      const data = await resp.json();
      if (!current()) return;
      if (!resp.ok) throw new Error(data?.error || ('HTTP ' + resp.status));
      renderTurn(card, data, payload.finding_id);
      if (invBadge) invBadge.textContent = data.mode === 'openjiuwen-react-agent'
        ? `${data.model || '模型'} · 在线已调用`
        : '本地确定性降级 · 模型未调用';
    } catch (err) {
      if (!current()) return;
      card.innerHTML = `<p class="error-text" style="margin:0;">调查未完成：${esc(err.message)}。当前工作区与工单未被修改。</p>`;
    } finally {
      if (allowModel) window.lunhengSetModelActivity?.(false);
      if (current()) {
        request = null; sendBtn.disabled = false;
        if (drawer.classList.contains('open')) input.focus();
      }
    }
  }

  if ($('open-investigator')) $('open-investigator').onclick = () => open(null);
  if ($('close-investigator')) $('close-investigator').onclick = close;
  if (backdrop) backdrop.onclick = close;
  if ($('inv-form')) {
    $('inv-form').onsubmit = e => { e.preventDefault(); submit(input.value); };
  }
  if (input) {
    input.onkeydown = e => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        submit(input.value);
      }
    };
  }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && drawer && drawer.classList.contains('open')) close();
  });
  drawer.addEventListener('click', event => {
    const btn = event.target.closest('[data-inv-prompt]');
    if (btn) submit(btn.dataset.invPrompt);
  });

  window.lunhengInvestigator = {
    open,
    close,
    investigateFinding(finding) {
      open(finding);
      if (finding) submit($('inv-input').value);
    },
    lastInvestigationId: () => lastRailAudit,
  };
})();
