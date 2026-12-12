'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const pct = value => value == null ? '—' : Math.round(value * 100) + '%';
  const state = {items: [], loading: false, error: '', query: ''};

  function when(value) {
    if (!value) return '';
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return '';
    return date.toLocaleString('zh-CN', {year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit'});
  }

  function card(item) {
    const open = `/?session=${encodeURIComponent(item.id)}`;
    const flags = [
      item.has_revision ? '修订基线' : '',
      item.has_counterevidence ? '反证' : '',
      item.has_panel ? '评审团' : '',
    ].filter(Boolean);
    return `<article class="dossier-card ${item.readable ? '' : 'is-broken'}">
      <header>
        <div><h3 title="${esc(item.material_title || item.title)}">${esc(item.material_title || item.title)}</h3>
          <p>${esc(item.title)}</p></div>
        <span class="dossier-version">v${esc(item.version ?? '—')}</span>
      </header>
      <p class="dossier-time">${esc(when(item.saved_at))}${item.pages ? ' · ' + esc(item.pages) + ' 页' : ''}${item.source_documents ? ' · ' + esc(item.source_documents) + ' 个来源' : ''}</p>
      ${item.readable ? `
        <div class="dossier-stats">
          <span><b>${item.findings_total}</b>工单</span>
          <span class="${item.high_open ? 'risk' : ''}"><b>${item.high_open}</b>高风险</span>
          <span><b>${item.resolved}</b>已解决</span>
          <span><b>${item.history_reviews}</b>版本</span>
        </div>
        <div class="dossier-meters">
          <div><span>锚点覆盖</span><i><b style="width:${Math.round((item.anchored_coverage ?? 0) * 100)}%"></b></i><em>${pct(item.anchored_coverage)}</em></div>
          <div><span>解决率</span><i><b style="width:${Math.round((item.resolution_rate ?? 0) * 100)}%"></b></i><em>${pct(item.resolution_rate)}</em></div>
        </div>
        ${flags.length ? `<p class="dossier-flags">${flags.map(flag => `<span>${esc(flag)}</span>`).join('')}</p>` : ''}
        <footer>
          <a class="btn small" href="${open}" target="_blank" rel="noopener">打开 ↗</a>
          <button class="text-btn" type="button" data-dossier-report="${esc(item.id)}">预览此版报告</button>
          <a class="text-btn" href="/api/sessions/${encodeURIComponent(item.id)}/audit">审计 JSON</a>
          <code title="记录链头">${esc((item.chain_head || '').slice(0, 10))}</code>
        </footer>`
        : '<p class="dossier-broken">这份会话未通过读取校验，未生成指标。</p>'}
    </article>`;
  }

  function render() {
    const board = $('dossier-board');
    if (!board) return;
    if (state.loading && !state.items.length) {
      board.innerHTML = '<p class="muted">正在读取本机档案…</p>';
      return;
    }
    if (state.error) {
      board.innerHTML = `<p class="muted">档案读取失败：${esc(state.error)} <button type="button" class="text-btn" id="dossier-retry">重试</button></p>`;
      $('dossier-retry').onclick = load;
      return;
    }
    const query = state.query.trim().toLowerCase();
    const items = state.items.filter(item => !query
      || (item.material_title || '').toLowerCase().includes(query)
      || (item.title || '').toLowerCase().includes(query));
    const readable = state.items.filter(item => item.readable);
    const totals = readable.reduce((sum, item) => ({
      findings: sum.findings + item.findings_total,
      high: sum.high + item.high_open,
      resolved: sum.resolved + item.resolved,
    }), {findings: 0, high: 0, resolved: 0});
    $('dossier-summary').innerHTML = state.items.length
      ? `<span><b>${state.items.length}</b> 份档案</span><span><b>${totals.findings}</b> 张工单</span><span class="${totals.high ? 'risk' : ''}"><b>${totals.high}</b> 高风险未决</span><span><b>${totals.resolved}</b> 已解决</span>`
      : '<span>本机尚无档案</span>';
    board.innerHTML = items.length
      ? `<div class="dossier-grid">${items.map(card).join('')}</div>`
      : `<div class="empty-state compact"><h3>${state.items.length ? '没有匹配的档案' : '第一份档案会在保存会话后出现'}</h3>
          <p>${state.items.length ? '换个关键词试试。' : '完成一次预审，点击“保存当前会话”，材料标题、工单与版本会自动归档。'}</p></div>`;
  }

  async function load() {
    if (state.loading) return;
    state.loading = true;
    state.error = '';
    render();
    try {
      const response = await fetch('/api/dossier', {method: 'GET'});
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const data = await response.json();
      state.items = Array.isArray(data.sessions) ? data.sessions : [];
    } catch (error) {
      state.error = error.message || '未知错误';
      state.items = [];
    } finally {
      state.loading = false;
      render();
    }
  }

  function bind() {
    $('dossier-board')?.addEventListener('click', event => {
      const button = event.target.closest('[data-dossier-report]');
      if (button) window.openSavedReportPreview(button.dataset.dossierReport, button);
    });
    const search = $('dossier-search');
    if (search) search.addEventListener('input', () => { state.query = search.value; render(); });
    const refresh = $('dossier-refresh');
    if (refresh) refresh.addEventListener('click', load);
  }

  window.lunhengDossier = {load, render};
  bind();
})();
