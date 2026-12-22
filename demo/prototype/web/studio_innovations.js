'use strict';
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

  const ROLE_ID_BY_LABEL = {
    '数据完整性': 'data',
    '数据一致性': 'data',
    '统计复核': 'statistics',
    '数值与统计': 'statistics',
    '主张边界': 'scope',
    '论证与证据': 'scope',
    '引文证据': 'references',
    '引用与来源': 'references',
    '数值一致性': 'ledger',
  };

  let activeFixtureId = null;
  let onlyCitedMode = false;
  let scenarioFixtures = [];
  let enhancingRoles = false;

  /* ---------- 1. Instant Real-Source Scenario Deck on Hero Cover ---------- */
  function ensureScenarioDeck() {
    const coverMain = document.querySelector('#review-tab .cover-main');
    if (!coverMain || $('scenario-deck')) return;
    const deck = document.createElement('div');
    deck.id = 'scenario-deck';
    deck.className = 'scenario-deck';
    deck.setAttribute('role', 'region');
    deck.setAttribute('aria-label', '一键实稿演示场景');
    deck.innerHTML = `
      <div class="scenario-deck-head">
        <span class="scenario-eyebrow">⚡ 一键实稿快启</span>
        <span class="scenario-hint">真实公开论文 / 逐行实验记录 · 0 密钥本地秒级核查</span>
      </div>
      <div class="scenario-cards" id="scenario-cards">
        <button type="button" class="scenario-card" data-fixture="qasper_mutated" title="载入开放许可 QASPER 多文件 LaTeX 论文并自动发起本机预审">
          <span class="scenario-badge">多文件 LaTeX</span>
          <strong>QASPER 实稿冲突</strong>
          <small>摘要 92.4% vs 表 91.4% 探针冲突</small>
        </button>
        <button type="button" class="scenario-card" data-fixture="casimir_original" title="载入未修改 arXiv CASIMIR 原稿，演示 large/small 限定词边界与 AI 调查">
          <span class="scenario-badge">arXiv 真稿</span>
          <strong>CASIMIR 限定词</strong>
          <small>3,733 large vs 1,062 small 边界</small>
        </button>
        <button type="button" class="scenario-card" data-fixture="synthetic_benchmark" title="载入合成实验基准与逐行 CSV，演示数据泄漏与有理数准确率复算">
          <span class="scenario-badge">数值复算</span>
          <strong>合成实验 CSV</strong>
          <small>训练测试泄漏 + 混淆矩阵复算</small>
        </button>
        <button type="button" class="scenario-card scenario-card-repair" id="scenario-qasper-repair" data-fixture="qasper_repaired" hidden title="将 QASPER 修复副本作为修订材料载入，验证定向复核闭环">
          <span class="scenario-badge">修订闭环</span>
          <strong>载入 QASPER 修复稿</strong>
          <small>定向复核 · 自动关闭冲突工单</small>
        </button>
      </div>`;
    coverMain.appendChild(deck);

    deck.querySelectorAll('[data-fixture]').forEach(btn => {
      btn.addEventListener('click', () => loadScenarioFixture(btn.dataset.fixture));
    });

    // Fetch live availability from /api/fixtures silently
    fetch('/api/fixtures', {cache: 'no-store'})
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (!data || !Array.isArray(data.fixtures)) return;
        scenarioFixtures = data.fixtures;
        const avail = new Map(data.fixtures.map(f => [f.id, Boolean(f.available)]));
        deck.querySelectorAll('[data-fixture]').forEach(btn => {
          const fid = btn.dataset.fixture;
          if (avail.has(fid) && !avail.get(fid)) {
            btn.disabled = true;
            btn.title = '当前环境缺少该实稿夹具文件';
          }
        });
      })
      .catch(() => {});
  }

  function updateScenarioActiveState() {
    const deck = $('scenario-deck');
    if (!deck) return;
    deck.querySelectorAll('.scenario-card[data-fixture]').forEach(btn => {
      btn.classList.toggle('is-active', btn.dataset.fixture === activeFixtureId);
      btn.setAttribute('aria-pressed', String(btn.dataset.fixture === activeFixtureId));
    });
    const repairBtn = $('scenario-qasper-repair');
    if (repairBtn) {
      const showRepair = activeFixtureId === 'qasper_mutated' && Boolean(state.review);
      repairBtn.hidden = !showRepair;
    }
  }

  async function loadScenarioFixture(fixtureId) {
    if (state.locked) {
      toast('正在处理上一份材料，请稍候…');
      return;
    }
    const isPairedRevision = fixtureId === 'qasper_repaired' && activeFixtureId === 'qasper_mutated' && Boolean(state.review);
    const epoch = nextWorkspaceEpoch();
    busy(true);
    try {
      const data = await api('/api/load-fixture', {fixture_id: fixtureId});
      if (epoch !== workspaceEpoch) return;
      validateDisplayInput(data.document);

      if (isPairedRevision) {
        commitInput(data.document);
        state.provenance = data.provenance || null;
        state.fullImport = null;
        state.revision = true;
        activeFixtureId = 'qasper_repaired';
        renderScope();
        status('import-status', '已载入修订副本：' + (data.label || fixtureId) + '。请在下方填写作者修订说明并提交复审。');
        status('revision-status', '已载入 QASPER 修复副本（探针已修正），请填写修订说明后点击「提交回应并复审」验证定向闭环。');
        updateScenarioActiveState();
        const respBox = $('response');
        if (respBox) {
          respBox.placeholder = '例如：已按表 1 更正摘要中的 AuditProbe 准确率表述，核对原稿其余段落未变动。';
          respBox.scrollIntoView({behavior: 'smooth', block: 'center'});
          respBox.focus();
        }
        toast('QASPER 修复副本已就绪 · 请填写回应后提交复审');
        return;
      }

      // Fresh scenario load: clean slate + immediate deterministic review
      invalidateEvidence();
      state.provenance = data.provenance || null;
      state.fullImport = null;
      state.input = data.document;
      state.review = null;
      state.reviewedInput = null;
      state.history = [];
      state.revision = false;
      state.dirty = false;
      activeFixtureId = fixtureId;
      onlyCitedMode = false;
      if ($('finding-search')) {
        $('finding-search').value = '';
        $('finding-search-status').textContent = '';
        $('clear-finding-search').hidden = true;
      }
      if ($('response')) $('response').value = '';
      setFilter('all');
      renderInput();
      renderMaterialIdentity();
      renderScope();
      status('import-status', '已通过一键场景载入：' + (data.label || fixtureId) + '（' + manuscriptCounts(data.document.manuscript) + '）。正在发起本机确定性核查…');
      updateScenarioActiveState();

      // Immediately execute deterministic review for instant gratification
      const result = await api('/api/review', state.input);
      if (epoch !== workspaceEpoch) return;
      acceptReview(result);
      updateScenarioActiveState();
      status('import-status', '已完成一键实稿预审：' + (data.label || fixtureId) + ' · 共生成 ' + (result.findings || []).length + ' 张可追溯工单。');
      toast('已载入「' + (data.label || fixtureId) + '」并完成核查');
    } catch (err) {
      if (epoch === workspaceEpoch) showError(err);
    } finally {
      if (epoch === workspaceEpoch) busy(false);
    }
  }

  /* ---------- 2. Interactive 5-Role Filter Bar (#roles) ---------- */
  function enhanceRoleBar() {
    const rolesEl = $('roles');
    if (!rolesEl || enhancingRoles) return;
    enhancingRoles = true;
    try {
      const currentReview = state.review && !state.dirty ? state.review : null;
      const allFindings = currentReview ? (currentReview.findings || []) : [];
      const activeRole = $('finding-role')?.value || 'all';
      const counts = Object.create(null);
      for (const f of allFindings) {
        const rid = typeof findingRole === 'function' ? findingRole(f) : (f.role || String(f.id || '').split('.')[0]);
        counts[rid] = (counts[rid] || 0) + 1;
      }

      const roleList = currentReview && Array.isArray(currentReview.roles) && currentReview.roles.length
        ? currentReview.roles.map(r => ({id: r.id, name: r.name || r.id}))
        : [
            {id: 'data', name: '数据完整性'},
            {id: 'statistics', name: '统计复核'},
            {id: 'scope', name: '主张边界'},
            {id: 'references', name: '引文证据'},
            {id: 'ledger', name: '数值一致性'},
          ];

      const pills = roleList.map(r => {
        const rid = ROLE_ID_BY_LABEL[r.name] || r.id;
        const count = counts[rid] || 0;
        const isActive = activeRole === rid;
        return `<button type="button" class="role-filter-pill${isActive ? ' is-active' : ''}${count ? ' has-hits' : ''}" data-role-filter="${esc(rid)}" aria-pressed="${isActive}" ${!currentReview ? 'disabled' : ''}><span>${esc(r.name)}</span>${currentReview ? `<b>${count}</b>` : ''}</button>`;
      });

      const allActive = activeRole === 'all';
      pills.push(`<button type="button" class="role-filter-pill role-filter-all${allActive ? ' is-active' : ''}" data-role-filter="all" aria-pressed="${allActive}" ${!currentReview ? 'disabled' : ''}><span>协调归并</span>${currentReview ? `<b>${allFindings.length}</b>` : ''}</button>`);

      rolesEl.innerHTML = pills.join('');
      rolesEl.querySelectorAll('[data-role-filter]').forEach(btn => {
        btn.addEventListener('click', () => {
          const targetRole = btn.dataset.roleFilter;
          const sel = $('finding-role');
          if (!sel || !state.review || state.dirty) return;
          sel.value = sel.value === targetRole ? 'all' : targetRole;
          renderFindings();
          enhanceRoleBar();
        });
      });
    } finally {
      enhancingRoles = false;
    }
  }

  /* ---------- 3. Smart Manuscript Reader Toolbar + Inline Citation Badges + Annotated Markdown Export ---------- */
  function buildCitedIndex() {
    const map = new Map();
    const findings = state.review && !state.dirty ? (state.review.findings || []) : [];
    for (const f of findings) {
      const seenTargets = new Set();
      for (const anchor of (f.anchors || [])) {
        const el = typeof findingSourceTarget === 'function' ? findingSourceTarget(anchor) : null;
        if (!el || !el.id || seenTargets.has(el.id)) continue;
        seenTargets.add(el.id);
        if (!map.has(el.id)) map.set(el.id, []);
        map.get(el.id).push(f);
      }
    }
    return map;
  }

  function ensureReaderToolbar() {
    const sourcePanel = document.querySelector('#review-tab .source-panel');
    const paneClip = sourcePanel?.querySelector('.pane-clip');
    if (!sourcePanel || !paneClip || $('reader-smart-bar')) return;
    const bar = document.createElement('div');
    bar.id = 'reader-smart-bar';
    bar.className = 'reader-smart-bar';
    bar.innerHTML = `
      <div class="reader-smart-meta" id="reader-smart-meta">等待载入稿件</div>
      <div class="reader-smart-actions">
        <button type="button" class="reader-chip" id="toggle-cited-only" aria-pressed="false" disabled>📌 仅看涉证段落</button>
        <button type="button" class="reader-chip" id="export-annotated-md" disabled>📝 导出证据批注稿 (.md)</button>
      </div>`;
    sourcePanel.insertBefore(bar, paneClip);

    $('toggle-cited-only').addEventListener('click', () => {
      onlyCitedMode = !onlyCitedMode;
      syncSmartReader();
    });
    $('export-annotated-md').addEventListener('click', exportAnnotatedMarkdown);
  }

  function syncSmartReader() {
    ensureReaderToolbar();
    const root = $('source-content');
    const meta = $('reader-smart-meta');
    const citedBtn = $('toggle-cited-only');
    const exportBtn = $('export-annotated-md');
    if (!root || !meta || !citedBtn || !exportBtn) return;

    // Clear old inline citation bars cleanly
    root.querySelectorAll('.source-cite-bar').forEach(el => el.remove());
    root.querySelectorAll('.source-block').forEach(el => {
      el.classList.remove('is-cited-block', 'lh-cited-hidden');
    });

    const totalParas = (state.input?.manuscript?.paragraphs || []).length;
    const hasReview = Boolean(state.review && !state.dirty);
    const citedMap = buildCitedIndex();
    const citedCount = citedMap.size;

    if (!totalParas) {
      meta.textContent = '等待载入稿件';
    } else if (!hasReview) {
      meta.textContent = `原文 ${totalParas} 段 · 尚未核查`;
    } else {
      meta.innerHTML = `原文 <b>${totalParas}</b> 段 · 涉证锚定 <b>${citedCount}</b> 处${onlyCitedMode ? ' · <i>已折叠无关段落</i>' : ''}`;
    }

    citedBtn.disabled = !hasReview || citedCount === 0;
    if (citedBtn.disabled) onlyCitedMode = false;
    citedBtn.classList.toggle('is-active', onlyCitedMode);
    citedBtn.setAttribute('aria-pressed', String(onlyCitedMode));
    citedBtn.textContent = hasReview ? `📌 仅看涉证段落 (${citedCount})` : '📌 仅看涉证段落';
    exportBtn.disabled = !hasReview;

    if (hasReview && citedCount > 0) {
      citedMap.forEach((findings, blockId) => {
        const block = $(blockId);
        if (!block) return;
        block.classList.add('is-cited-block');
        const primary = findings[0];
        const sevLabel = ({high: '高危', medium: '中危', low: '低危'})[primary.severity] || '核查';
        const strip = document.createElement('div');
        strip.className = 'source-cite-bar';
        strip.innerHTML = `
          <button type="button" class="source-cite-pill sev-${esc(primary.severity || 'medium')}" data-jump-finding="${esc(primary.id)}" title="跳转到右侧工单：${esc(primary.title)}">
            <span>📌 关联 ${findings.length} 条工单 · ${esc(sevLabel)}</span>
            <em>${esc(primary.id)}</em>
          </button>
          <button type="button" class="source-cite-ai" data-ai-finding="${esc(primary.id)}" title="让 openJiuwen ReAct 调查员深挖此段落证据">⚡ AI 调查</button>`;
        strip.querySelector('[data-jump-finding]').addEventListener('click', ev => {
          ev.stopPropagation();
          const fid = ev.currentTarget.dataset.jumpFinding;
          if (typeof window.lunhengRevealFinding === 'function') {
            window.lunhengRevealFinding(fid);
          } else {
            const card = document.querySelector(`[data-finding="${CSS.escape(fid)}"]`);
            if (card) {
              card.scrollIntoView({behavior: 'smooth', block: 'center'});
              const det = card.querySelector('details');
              if (det) det.open = true;
            }
          }
        });
        strip.querySelector('[data-ai-finding]').addEventListener('click', ev => {
          ev.stopPropagation();
          const fid = ev.currentTarget.dataset.aiFinding;
          const finding = (state.review?.findings || []).find(item => item.id === fid);
          if (finding && window.lunhengInvestigator) window.lunhengInvestigator.investigateFinding(finding);
        });
        block.appendChild(strip);
      });

      if (onlyCitedMode) {
        root.querySelectorAll('.source-block').forEach(block => {
          if (block.id === 'src-manuscript') return;
          if (!citedMap.has(block.id)) block.classList.add('lh-cited-hidden');
        });
      }
    }
  }

  function exportAnnotatedMarkdown() {
    if (!state.input || !state.review || state.dirty) return;
    const m = state.input.manuscript || {};
    const r = state.review;
    const s = r.summary || {};
    const statusMap = {confirmed: '已确认', unverified: '待核实', resolved: '已解决', clear: '通过'};
    const sevMap = {high: '高优先级', medium: '中优先级', low: '低优先级'};

    // Group findings by paragraph id
    const byPara = new Map();
    const globalFindings = [];
    for (const f of (r.findings || [])) {
      const pids = [...new Set((f.anchors || []).map(a => typeof paragraphAnchorRef === 'function' ? paragraphAnchorRef(a) : (a.paragraph_id || null)).filter(Boolean))];
      if (!pids.length) {
        globalFindings.push(f);
      } else {
        for (const pid of pids) {
          if (!byPara.has(pid)) byPara.set(pid, []);
          byPara.get(pid).push(f);
        }
      }
    }

    const lines = [
      `# ${m.title || '未命名稿件'} — 论衡 LunHeng 证据批注稿`,
      '',
      `> **审查版本**：v${r.version} ｜ **结论建议**：${s.decision || '—'} ｜ **已确认**：${s.confirmed ?? 0} ｜ **待核实**：${s.unverified ?? 0} ｜ **已解决**：${s.resolved ?? 0}`,
      `> **材料 SHA-256**：\`${r.input_hash || '—'}\` ｜ **审计链头**：\`${r.integrity?.chain_head || '—'}\``,
      `> **说明**：本文件将确定性规则工单直接内嵌在涉证段落下方，供作者逐处修订；规则结论不替代同行评审，也不预测录用。`,
      '',
      '---',
      '',
    ];

    if (globalFindings.length) {
      lines.push('## 全局与实验记录批注', '');
      for (const f of globalFindings) {
        lines.push(
          `> **[${statusMap[f.status] || f.status} · ${sevMap[f.severity] || '—'} · \`${f.id}\`] ${f.title}**`,
          `> ${f.detail || ''}`,
          `> - **建议动作**：${f.action || '请核对原始实验材料。'}`,
          '',
        );
      }
      lines.push('---', '');
    }

    lines.push('## 稿件正文与行内证据批注', '');
    for (const p of (m.paragraphs || [])) {
      if (p.kind === 'heading') {
        lines.push(`### [§${p.id}] ${p.text}`, '');
      } else if (p.kind === 'table') {
        lines.push(`#### [表格 §${p.id}]`, '', '```text', p.text, '```', '');
      } else {
        lines.push(`**[§${p.id}]** ${p.text}`, '');
      }
      const hits = byPara.get(p.id) || [];
      for (const f of hits) {
        lines.push(
          `> **[${statusMap[f.status] || f.status} · ${sevMap[f.severity] || '—'} · \`${f.id}\`] ${f.title}**`,
          `> ${f.detail || ''}`,
          `> - **建议动作**：${f.action || '请核对原文与表格。'}`,
          '',
        );
      }
    }

    const safeTitle = String(m.title || 'manuscript').replace(/[^a-zA-Z0-9\u4e00-\u9fa5_-]+/g, '_').slice(0, 42);
    const filename = `LunHeng-Annotated-${safeTitle}-v${r.version}.md`;
    const content = lines.join('\n');
    if (typeof downloadText === 'function') {
      downloadText(content, 'text/markdown;charset=utf-8', filename);
    } else {
      const blob = new Blob([content], {type: 'text/markdown;charset=utf-8'});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    toast('已导出行内证据批注稿：' + filename);
  }

  /* ---------- 4. Embedded Desktop Studio Bridge (?embed=1) ---------- */
  function initEmbeddedMode() {
    const params = new URLSearchParams(location.search);
    if (params.get('embed') === '1') {
      document.body.classList.add('sidebar-collapsed', 'is-embedded-studio');
      const toggle = $('toggle-sidebar');
      if (toggle) toggle.setAttribute('aria-pressed', 'true');
      const reqTheme = params.get('theme');
      if (reqTheme === 'dark' || reqTheme === 'light') {
        document.documentElement.dataset.theme = reqTheme;
      }
      const reqTab = params.get('tab');
      if (reqTab && window.lunhengApp?.showTab) {
        queueMicrotask(() => {
          const h = location.hash.slice(1);
          const target = (window.lunhengRoutes || []).includes(h) ? h : reqTab;
          window.lunhengApp.showTab(target, {history: false});
        });
      }
    }
  }

  window.lunhengEmbedded = {
    setTheme(mode) {
      if (mode !== 'light' && mode !== 'dark' && mode !== 'system') return;
      const radio = document.querySelector(`input[name="theme"][value="${mode}"]`);
      if (radio) {
        radio.checked = true;
        radio.dispatchEvent(new Event('change', {bubbles: true}));
      } else {
        document.documentElement.dataset.theme = mode === 'dark' ? 'dark' : 'light';
      }
    },
    openTab(tab) {
      if (window.lunhengApp?.showTab) window.lunhengApp.showTab(tab);
    },
    openRebuttalStudio() {
      if (window.lunhengApp?.showTab) window.lunhengApp.showTab('review');
      if (window.lunhengRebuttalStudio?.open) window.lunhengRebuttalStudio.open();
    },
    openPatchWorkbench(findingId) {
      if (window.lunhengApp?.showTab) window.lunhengApp.showTab('review');
      if (window.lunhengPatchStudio?.open) window.lunhengPatchStudio.open(findingId);
    },
    openJudgeTour() {
      if (window.lunhengJudgeTour?.open) window.lunhengJudgeTour.open();
    },
  };

  /* ---------- Lifecycle Wiring ---------- */
  function refreshAll() {
    ensureScenarioDeck();
    ensureReaderToolbar();
    enhanceRoleBar();
    syncSmartReader();
    updateScenarioActiveState();
  }

  initEmbeddedMode();

  // If user jumps to a hidden paragraph from findings, reveal it seamlessly
  window.addEventListener('lunheng:source', () => {
    if (onlyCitedMode) {
      const highlighted = document.querySelector('#source-content .source-block.lh-cited-hidden.highlight');
      if (highlighted) highlighted.classList.remove('lh-cited-hidden');
    }
  });

  window.addEventListener('lunheng:state', () => {
    // Wait a microtask so app.js renderInput / renderReview finishes first
    queueMicrotask(refreshAll);
  });

  // Also observe #roles & #findings mutations for immediate sync after renderReview / filter changes
  function bootObservers() {
    refreshAll();
    const rolesEl = $('roles');
    if (rolesEl) {
      new MutationObserver(() => {
        if (!enhancingRoles && !rolesEl.querySelector('.role-filter-pill')) {
          enhanceRoleBar();
        }
      }).observe(rolesEl, {childList: true});
    }
    const roleSelect = $('finding-role');
    if (roleSelect) {
      roleSelect.addEventListener('change', enhanceRoleBar);
    }
    const findingsEl = $('findings');
    if (findingsEl) {
      new MutationObserver(() => {
        queueMicrotask(() => {
          syncSmartReader();
          updateScenarioActiveState();
        });
      }).observe(findingsEl, {childList: true});
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootObservers, {once: true});
  } else {
    bootObservers();
  }

  window.lunhengInnovations = {loadScenarioFixture, syncSmartReader, enhanceRoleBar, exportAnnotatedMarkdown};
})();
