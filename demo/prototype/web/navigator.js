'use strict';
(() => {
  const trigger = $('open-palette');
  const dialog = document.createElement('dialog');
  dialog.id = 'lunheng-palette';
  dialog.setAttribute('aria-labelledby', 'navigator-title');
  dialog.innerHTML = `<header class="navigator-heading"><h2 id="navigator-title">搜索与命令</h2>
    <button type="button" id="navigator-close" aria-label="关闭搜索">Esc</button></header>
    <div class="navigator-field"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/></svg>
    <input id="palette-input" role="combobox" aria-label="搜索工作台" aria-expanded="true" aria-autocomplete="list" 
      aria-controls="palette-results" aria-describedby="palette-hint" maxlength="200" autocomplete="off" placeholder="输入工单编号、原文、稿名或操作…"></div>
    <div class="navigator-scopes" role="group" aria-label="搜索范围">
      <button type="button" data-scope="all">全部</button><button type="button" data-scope="commands">命令</button>
      <button type="button" data-scope="current">当前稿件</button><button type="button" data-scope="archive">本机档案</button></div>
    <div id="palette-results" role="listbox" aria-label="搜索结果"></div>
    <div class="navigator-controls"><button hidden type="button" id="navigator-more">显示更多结果</button>
      <button hidden type="button" id="navigator-scan"></button><span id="navigator-feedback" role="status"></span></div>
    <footer><span id="palette-hint">↑ ↓ 选择　Enter 打开　Esc 关闭</span><span id="navigator-count" role="status"></span></footer>`;
  document.body.append(dialog);
  const input = $('palette-input');
  const list = $('palette-results');
  const scan = $('navigator-scan');
  let scope = 'all';
  let index = [];
  let sessions = [];
  let shown = [];
  let active = 0;
  let limit = 40;
  let generation = 0;
  let sessionMessage = '';
  let archiveRequest = null;
  let archive = freshArchive();
  let returnFocus = null;
  let workspace = {};
  const recentKey = 'lunheng.navigator.recent.v1';

  function recentKeys() {
    try {
      const keys = JSON.parse(localStorage.getItem(recentKey) || '[]');
      return Array.isArray(keys) ? keys.filter(key => typeof key === 'string').slice(0, 8) : [];
    } catch { return []; }
  }

  function remember(key) {
    try { localStorage.setItem(recentKey, JSON.stringify([key, ...recentKeys().filter(item => item !== key)].slice(0, 8))); }
    catch { /* A disabled local store does not affect navigation. */ }
  }

  function freshArchive() {
    return {entries: [], checked: 0, unreadable: 0, before: null, done: false, error: ''};
  }

  function cleanArchive() {
    archiveRequest?.abort();
    archiveRequest = null;
    archive = freshArchive();
  }

  function selectedText(value, query) {
    const text = String(value || '');
    if (text.length <= 110) return text;
    if (!query) return text.slice(0, 110);
    const at = text.toLowerCase().indexOf(query);
    if (at < 0) return text.slice(0, 110);
    const start = Math.max(0, at - 30);
    const end = Math.min(text.length, at + query.length + 66);
    return (start ? '…' : '') + text.slice(start, end) + (end < text.length ? '…' : '');
  }

  function highlight(text, query) {
    const at = query ? text.toLowerCase().indexOf(query) : -1;
    return at < 0 ? esc(text) : esc(text.slice(0, at)) + '<mark>' + esc(text.slice(at, at + query.length))
      + '</mark>' + esc(text.slice(at + query.length));
  }

  function focusElement(tab, getTarget) {
    showTab(tab);
    const target = getTarget();
    if (!target) return false;
    target.tabIndex = -1;
    target.focus({preventScroll: true});
    target.scrollIntoView({block: 'center', behavior: 'auto'});
    return true;
  }

  // Each locator resolves against the live workspace after its saved hashes have been validated.
  function go(kind, key, query = '') {
    if (kind === 'finding') {
      // Global results open against the complete list, including tickets hidden by a local filter.
      if (!state.review || state.dirty || !state.review.findings.some(item => item.id === key)) return false;
      const filters = ['finding-severity', 'finding-role', 'finding-location'].map($);
      if (state.filter !== 'all' || $('finding-search').value || filters.some(control => control.value !== 'all')) {
        setFilter('all');
        $('finding-search').value = '';
        filters.forEach(control => { control.value = 'all'; });
        renderFindings();
      }
      return window.lunhengRevealFinding(key);
    }
    if (kind === 'paragraph') {
      const item = state.input?.manuscript?.paragraphs?.find(p => p.id === key);
      if (!item) return false;
      const at = query ? item.text.toLowerCase().indexOf(query) : -1;
      const candidate = at < 0 ? '' : item.text.slice(at, at + query.length);
      const quote = candidate.toLowerCase() === query ? candidate : '';
      const start = quote ? Array.from(item.text.slice(0, at)).length : null;
      return window.navigateEvidenceSource({paragraphId: key, quote, start,
        end: start == null ? null : start + Array.from(quote).length, origin: trigger,
        originTab: window.lunhengRoutes.find(tab => !$(tab + '-tab').hidden),
        title: '搜索命中的原稿位置', location: item.locator?.source_path, returnLabel: '返回搜索入口'});
    }
    if (kind === 'reference') return focusElement('review', () => $('source-reference:' + key));
    if (kind === 'candidate') return focusElement('evidence', () => document.querySelector('[data-candidate="' + CSS.escape(key) + '"]'));
    if (kind === 'decision') {
      const at = state.triage.slice().reverse().findIndex(e => String(e.sequence) === key);
      return focusElement('history', () => $('triage-history').children[at]);
    }
    if (kind === 'reply' || kind === 'audit') {
      const at = state.history.slice().reverse().findIndex(r => r.integrity?.chain_head === key);
      return focusElement('history', () => {
        const entry = $('history-content').children[at];
        if (kind === 'reply') return entry?.querySelector('.history-reply');
        const audit = entry?.querySelector('.history-audit');
        if (audit) { audit.open = true; audit.querySelector('.history-events').open = true; }
        return audit;
      });
    }
    return false;
  }

  function openArchive(id, kind, key) {
    const url = new URL('/', location.href);
    url.searchParams.set('session', id);
    if (kind) {
      url.searchParams.set('locate', kind);
      url.searchParams.set('item', key);
    }
    const link = document.createElement('a');
    link.href = url.href;
    link.target = '_blank';
    link.rel = 'noopener';
    link.click();
  }

  window.lunhengNavigator = {
    recordPage: tab => remember('page/' + tab),
    recordArchive: id => remember('session/' + id),
    openArchiveTarget(id) {
    const params = new URLSearchParams(location.search);
    if (params.get('session') !== id || !params.has('locate')) return;
    const epoch = workspaceEpoch;
    queueMicrotask(() => {
      if (epoch === workspaceEpoch && !go(params.get('locate'), params.get('item'))) toast('此档案未找到请求的位置。');
    });
  }};

  function makeEntry(scope, group, kind, title, detail, run, extra = '') {
    const body = [title, kind, detail, extra].join(' ').toLowerCase();
    return {scope, group, kind, title, detail: String(detail || ''), extra: String(extra || ''), body, run};
  }

  function workspaceIndex() {
    const entries = [];
    const action = (title, meta, run) => entries.push(makeEntry('commands', '可用操作', '操作', title, meta, run));
    const review = !state.dirty && state.review;
    const material = state.input?.manuscript;
    const blocked = state.locked || state.semanticBusy || state.referenceBusy || state.panelBusy;
    if (review && !blocked) {
      const high = review.findings.find(f => f.severity === 'high' && !['resolved', 'clear'].includes(f.status));
      if (high) action('定位高风险未决工单', high.title, () => go('finding', high.id));
      if (!$('step-report').disabled) action('预览作者报告', material.title + ' · v' + review.version,
        () => window.openAuthorReportPreview(trigger));
      if (!$('save-session').disabled) action('保存当前会话', '将本次核查写入本机档案', () => {
        showTab('history');
        if (!$('save-session').disabled) $('save-session').click();
      });
      action('查看完整证据链', '确定性规则、模型候选与作者记录', () => focusElement('graph', () => $('evidence-chain')));
    }
    if (material && state.dirty && !blocked)
      action('打开修订复核', '核对当前改动并填写作者回应', () => focusElement('review', () => $('response')));
    if (material && !state.review && !blocked && !$('run-review').disabled)
      action('开始本机核查', material.title || '当前稿件', () => {
        showTab('review');
        if (!$('run-review').disabled) $('run-review').click();
      });
    for (const button of document.querySelectorAll('.sidebar .nav[data-tab]')) {
      const tab = button.dataset.tab;
      entries.push({...makeEntry('commands', '工作台页面', '页面', button.textContent.trim(), button.dataset.shortcut || '',
        () => showTab(tab), button.dataset.search), recent: 'page/' + tab});
    }
    if (window.lunhengWorkspaceV3) {
      action('打开阅读器 V3（双栏同步）', '段落定位 · 选区建单 · 修订 Diff · 定向复核', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.switchTab('reader');
      });
      action('打开工单 V2 科研问题中心', '11 态严格状态机 · 聚合依赖 · 作者确认门禁', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.switchTab('tickets');
      });
      action('打开动态专家协作与独立反证工作区', '7 类专家 · 5 阶段反方审查 · 非多数投票裁决', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.switchTab('experts');
      });
      action('打开科研质量驾驶舱 V2', '5 大学科规则包 · 10 维质量评估 · 投稿就绪智能', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.switchTab('quality');
      });
      action('打开 Agent 轨迹浏览器与 12 幕真实演示', 'Kahn DAG · 专家选择理由 · 10 要素解释面板 · QASPER 公开论文演示', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.switchTab('trace');
      });
      action('打开长期科研任务中心（9 态 WAL 恢复与主动跟进）', '9 态生命周期 · WAL 零重复恢复 · 主动跟进 · 受治理经验回滚', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.switchTab('tasks');
      });
      action('一键运行 V8 Round 2 全链路质检与专家反证', '科研质量分析 → 动态专家路由 → 独立反证 → 工单 V2', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.runFullPipeline();
      });
      action('载入真实公开长论文（QASPER · CC BY 4.0）', '12 页全文长文档阅读器性能与全链路核查体验', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.loadPublicPaper('qasper');
      });
      action('新建科研问题工单 V2', '进入工单 V2 中心并打开新建表单', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.openNewTicket();
      });
      action('发起修订定向复核', '切换阅读器 V3 修订面板并运行最小必要定向复核', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.openRevisionPanel();
      });
      action('导出 V8 Markdown 科研质量报告', '导出当前稿件的十维质量与证据报告', () => {
        showTab('workspace-v3');
        window.lunhengWorkspaceV3.exportReport();
      });
      const wsState = window.lunhengWorkspaceV3.state;
      for (const tk of (wsState?.tickets || []).slice(0, 20)) {
        entries.push(makeEntry(
          'current',
          'V8 工单 V2（最近处理）',
          '工单V2',
          tk.title || tk.ticket_id,
          `${tk.ticket_id} · ${tk.status} · ${tk.risk_level} · §${tk.section || ''}${tk.paragraph_id ? ' #' + tk.paragraph_id : ''}`,
          () => {
            showTab('workspace-v3');
            window.lunhengWorkspaceV3.openTicket(tk.ticket_id);
          },
          [tk.verbatim_quote || '', ...(tk.triggered_rules || [])].join(' '),
        ));
      }
      for (const p of (wsState?.currentDoc?.manuscript?.paragraphs || []).slice(0, 40)) {
        entries.push(makeEntry(
          'current',
          'V8 阅读器 V3 章节快跳',
          '章节',
          `§${p.section || 'Body'} · #${p.id}`,
          String(p.text || '').slice(0, 120),
          () => {
            showTab('workspace-v3');
            window.lunhengWorkspaceV3.locateParagraph(p.id);
          },
          p.text || '',
        ));
      }
    }
    // The live review and manuscript use different identities after an edit.
    // Historical replies remain in history. Obsolete tickets are never current matches.
    const add = (group, kind, title, detail, run, extra) =>
      entries.push(makeEntry('current', group, kind, title, detail, run, extra));
    if (material) add('稿件', '稿件', material.title || '未命名稿件', '当前工作区',
      () => focusElement('review', () => $('src-manuscript')));
    for (const f of review?.findings || []) {
      const detail = f.status === 'resolved' ? f.resolution || f.detail : f.detail;
      const extra = [f.action, ...(f.anchors || []).map(a => [a.ref, a.label, a.quote].join(' ')),
        ...(f.evidence || []).map(e => e.label + ' ' + display(e.value))].join(' ');
      add('规则工单', '工单', f.title || f.id, [f.id, FINDING_LABELS[f.status] || f.status, detail].join(' · '),
        () => go('finding', f.id), extra);
    }
    for (const p of material?.paragraphs || []) {
      const location = [p.locator?.source_path, wordSourceLocation(p), p.page ? '第 ' + p.page + ' 页' : ''].filter(Boolean).join(' · ');
      add('原稿与来源', '原文', ['原稿 §' + p.id, location].filter(Boolean).join(' · '), p.text,
        query => go('paragraph', p.id, query));
    }
    for (const ref of state.input?.references || [])
      add('原稿与来源', '引文', ref.title || ref.id, [ref.id, ref.doi, ref.provenance, ref.access].filter(Boolean).join(' · '),
        () => go('reference', ref.id));
    if (review) {
      for (const f of [...(state.semantic?.findings || []), ...(state.semantic?.withheld_findings || [])])
        add('模型候选与弃权意见', '候选', f.title || f.id, f.id + ' · ' + (f.reason || ''), () => go('candidate', f.id));
    }
    for (const record of state.history.slice().reverse()) {
      const version = String(record.version);
      const recordId = record.integrity?.chain_head;
      if (!recordId) continue;
      if (record.rebuttal?.response) add('作者记录与审计', '回应', '作者回应 · v' + version,
        record.rebuttal.response, () => go('reply', recordId));
      const event = record.events?.at(-1);
      add('作者记录与审计', '审计', '审计记录 · v' + version,
        [event?.action, event?.timestamp, record.input_hash, event?.hash, event?.result_hash].filter(Boolean).join(' · '),
        () => go('audit', recordId));
    }
    for (const event of state.triage)
      add('作者记录与审计', '处置', '作者处置 · ' + event.candidate_id, event.note, () => go('decision', String(event.sequence)), event.hash);
    return entries;
  }

  function rebuild() {
    workspace = {epoch: workspaceEpoch, input: state.input, review: state.review};
    index = workspaceIndex();
  }

  function savedEntries(records) {
    const entries = [];
    for (const r of records) {
      const title = r.title || '未命名稿件';
      const date = new Date(r.saved_at);
      const meta = ['v' + r.version, Number.isFinite(date.getTime()) ? date.toLocaleString('zh-CN') : ''].filter(Boolean).join(' · ');
      entries.push({...makeEntry('archive', '本机档案', '稿件', title, meta + ' · 在新标签打开',
        () => openArchive(r.id), r.id), recent: 'session/' + r.id});
      entries.push(makeEntry('archive', '归档报告', '报告', title + ' · 作者报告', meta,
        () => window.openSavedReportPreview(r.id, trigger), r.id));
    }
    return entries;
  }

  function render(reset = false) {
    const query = input.value.trim().toLowerCase();
    let matches = [...index, ...archive.entries, ...sessions].filter(item =>
      (scope === 'all' || item.scope === scope) && (!query || item.body.includes(query) || item.group === '档案内容命中'));
    if (!query && scope === 'all') {
      // Keep identifiers only. Resolve each against today's actual routes and saved session list.
      const known = new Map(matches.filter(item => item.recent).map(item => [item.recent, item]));
      const recent = recentKeys().map(key => known.get(key)).filter(Boolean).slice(0, 3);
      matches = [...recent.map(item => ({...item, group: '最近访问'})), ...matches.filter(item => !recent.includes(item))];
    }
    if (query) {
      const rank = item => {
        const title = item.title.toLowerCase();
        if (title === query || item.kind === '工单' && item.detail.split(' · ', 1)[0].toLowerCase() === query) return 0;
        if (title.startsWith(query)) return 1;
        if (title.includes(query)) return 2;
        return 3;
      };
      matches.sort((a, b) => rank(a) - rank(b));
    }
    const previous = !reset && shown[active];
    shown = matches.slice(0, limit);
    active = Math.max(0, previous ? shown.findIndex(item => item === previous || item.run === previous.run) : -1);
    // Groups follow first appearance, keeping all of a group's options adjacent in keyboard order.
    const groups = new Map();
    for (const item of shown) {
      if (!groups.has(item.group)) groups.set(item.group, []);
      groups.get(item.group).push(item);
    }
    const selected = shown[active];
    shown = Array.from(groups.values()).flat();
    active = Math.max(0, shown.indexOf(selected));
    let at = 0;
    list.innerHTML = Array.from(groups, ([name, items]) => `<div role="group" aria-label="${esc(name)}">
      <h3 aria-hidden="true">${esc(name)}</h3>${items.map(item => {
        const i = at++;
        const context = query && item.extra.toLowerCase().includes(query) && !item.detail.toLowerCase().includes(query)
          ? item.extra : item.detail;
        return `<div class="palette-item" id="palette-item-${i}" data-index="${i}" role="option" aria-selected="${i === active}">
          <span class="palette-kind">${esc(item.kind)}</span><span class="navigator-result"><strong>${highlight(selectedText(item.title, query), query)}</strong>
          <small>${highlight(selectedText(context, query), query)}</small></span></div>`;
      }).join('')}</div>`).join('') || '<p class="navigator-empty">没有匹配结果。可以缩短关键词或切换搜索范围。</p>';
    if (shown.length) input.setAttribute('aria-activedescendant', 'palette-item-' + active);
    else input.removeAttribute('aria-activedescendant');
    for (const button of dialog.querySelectorAll('[data-scope]')) button.setAttribute('aria-pressed', String(button.dataset.scope === scope));
    $('navigator-count').textContent = matches.length > shown.length ? shown.length + ' / ' + matches.length + ' 项' : matches.length + ' 项';
    $('navigator-more').hidden = shown.length >= matches.length;
    scan.hidden = !query || !['all','archive'].includes(scope) || archive.done || (!sessions.length && !sessionMessage);
    scan.disabled = Boolean(archiveRequest);
    scan.textContent = archiveRequest ? '正在核验档案…' : archive.error ? '重试档案检索' : archive.checked ? '继续检索较早档案' : '检索已存档案正文';
    const checked = archive.checked ? '已检查 ' + archive.checked + ' 份档案' : '';
    const failed = archive.unreadable ? archive.unreadable + ' 份未通过读取校验' : '';
    $('navigator-feedback').textContent = [sessionMessage, archive.error, checked, failed].filter(Boolean).join(' · ');
  }

  async function scanArchives() {
    if (archiveRequest || archive.done) return;
    const controller = new AbortController();
    archiveRequest = controller;
    const query = input.value.trim();
    archive.error = '';
    render();
    const timer = setTimeout(() => controller.abort(), 45000);
    try {
      const response = await fetch('/api/archive-search', {method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({query, before: archive.before}), signal: controller.signal});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'HTTP ' + response.status);
      if (archiveRequest !== controller) return;
      for (const hit of result.matches) archive.entries.push(makeEntry('archive', '档案内容命中', '归档',
        hit.title + ' · v' + hit.version, hit.label + ' · ' + hit.excerpt, () => openArchive(hit.id, hit.kind, hit.key)));
      archive.before = result.before;
      archive.done = result.before == null;
      archive.checked += result.checked;
      archive.unreadable += result.unreadable;
      if (result.matches.length) {
        scope = 'archive';
      }
    } catch (error) {
      if (archiveRequest === controller) archive.error = '档案检索未完成 · ' + (controller.signal.aborted ? '请求超时' : error.message);
    } finally {
      clearTimeout(timer);
      if (archiveRequest === controller) {
        archiveRequest = null;
        render();
        if (scan.hidden && (document.activeElement === scan || document.activeElement === document.body)) input.focus();
      }
    }
  }

  async function open() {
    if (document.querySelector('dialog[open]')) return;
    const token = ++generation;
    returnFocus = document.activeElement;
    scope = 'all'; input.value = ''; limit = 40;
    sessions = []; cleanArchive(); rebuild();
    sessionMessage = '正在读取本机档案…';
    render(true);
    dialog.showModal(); input.focus();
    trigger.setAttribute('aria-expanded', 'true');
    try {
      const [result, projRes] = await Promise.all([
        api('/api/sessions'),
        api('/api/projects?include_archived=0').catch(() => ({projects: []})),
      ]);
      if (!dialog.open || token !== generation) return;
      const projEntries = (projRes?.projects || []).slice(0, 8).map(pr => makeEntry(
        'commands',
        '最近打开科研项目',
        '项目',
        pr.name || pr.id,
        `${pr.id} · ${pr.discipline || '综合科研'} · 切换至 V8 工作台`,
        () => {
          showTab('workspace-v3');
          window.lunhengWorkspaceV3?.switchProject?.(pr.id);
        },
        pr.description || '',
      ));
      sessions = [...projEntries, ...savedEntries(result.sessions)];
      sessionMessage = '';
    } catch (error) {
      if (!dialog.open || token !== generation) return;
      sessionMessage = '档案目录读取失败 · ' + error.message;
    }
    render();
  }

  function close() {
    dialog.close();
    if (returnFocus?.isConnected) returnFocus.focus({preventScroll: true});
  }

  function run(i) {
    const entry = shown[i];
    if (!entry) return;
    if (entry.scope !== 'archive' && (workspace.epoch !== workspaceEpoch || workspace.input !== state.input || workspace.review !== state.review)) {
      rebuild(); render(true); toast('工作区已更新，请重新选择结果。'); return;
    }
    const query = input.value.trim().toLowerCase();
    close();
    if (entry.run(query) === false) toast('当前材料中未找到这个位置。');
  }

  function select(i) {
    if (!shown.length) return;
    $('palette-item-' + active)?.setAttribute('aria-selected', 'false');
    active = Math.max(0, Math.min(i, shown.length - 1));
    const target = $('palette-item-' + active);
    target.setAttribute('aria-selected', 'true');
    input.setAttribute('aria-activedescendant', target.id);
    target.scrollIntoView({block: 'nearest', behavior: 'auto'});
  }

  trigger.setAttribute('aria-controls', dialog.id);
  trigger.setAttribute('aria-expanded', 'false');
  trigger.setAttribute('aria-keyshortcuts', 'Control+K Meta+K');
  trigger.addEventListener('click', open);
  $('navigator-close').onclick = close;
  scan.onclick = scanArchives;
  $('navigator-more').onclick = () => { limit += 40; render(); input.focus(); };
  input.oninput = () => { limit = 40; cleanArchive(); render(true); list.scrollTop = 0; };
  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    ++generation; cleanArchive(); sessions = []; index = []; shown = []; list.replaceChildren();
    trigger.setAttribute('aria-expanded', 'false');
  });
  dialog.addEventListener('click', event => {
    const btn = event.target.closest('[data-scope]');
    if (btn) {
      if (archiveRequest) { archiveRequest.abort(); archiveRequest = null; }
      scope = btn.dataset.scope; limit = 40; render(true); list.scrollTop = 0; input.focus(); return;
    }
    const item = event.target.closest('[data-index]');
    if (item) { run(Number(item.dataset.index)); return; }
    if (event.target === dialog) {
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) close();
    }
  });
  dialog.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.target !== input || event.isComposing || event.keyCode === 229) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); select(active + (event.key === 'ArrowDown' ? 1 : -1));
    } else if (event.key === 'Enter') { event.preventDefault(); run(active); }
  });
  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.repeat || event.isComposing || event.keyCode === 229 ||
        event.altKey || event.ctrlKey === event.metaKey ||
        document.querySelector('dialog[open]') || event.target.isContentEditable ||
        event.target.closest?.('input, textarea, select, [role="textbox"], [role="combobox"], [contenteditable]:not([contenteditable="false"])')) return;
    const key = event.key.toLowerCase();
    if (!event.shiftKey && key === 'k') {
      event.preventDefault();
      open();
    } else if (event.shiftKey && key === 'f') {
      event.preventDefault();
      open();
    }
  });
  window.addEventListener('lunheng:state', () => { if (dialog.open) { rebuild(); render(); } });
})();
