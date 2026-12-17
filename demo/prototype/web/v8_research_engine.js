'use strict';
(() => {
  const ROOT_ID = 'research-v8-tab';
  const API = Object.freeze({
    provenance: '/api/v8/open-research/provenance',
    fetchRecord: '/api/v8/open-research/fetch',
    figFixtures: '/api/v8/figures/v2/fixtures',
    figAnalyze: '/api/v8/figures/v2/analyze',
    netV2: '/api/v8/evidence-network/v2',
    benchOverview: '/api/v8/benchmarks/overview',
    benchRun: '/api/v8/benchmarks/run',
  });

  const byId = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  /* Crisp monochrome inline SVG icons (zero emoji) */
  const ICO = Object.freeze({
    globe: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
    chart: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 16v-5m5 5V8m5 8v-3"/></svg>',
    network: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="7" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M8.3 6.5l7.2.4M7.2 8.2l3.8 7.6M16.9 9.2l-3.8 6.6"/></svg>',
    bench: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19h16M7 16V9m5 7V5m5 11v-6"/></svg>',
    shield: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9.5 12l1.8 1.8L15 10"/></svg>',
    play: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    refresh: '<svg class="v8-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0 2 5.3"/><path d="M20 4v7h-7"/></svg>',
  });

  const ACCESS_META = Object.freeze({
    open_fulltext: {label: '开放全文', tone: 'tone-success'},
    user_authorized_fulltext: {label: '用户授权全文', tone: 'tone-accent'},
    abstract_only: {label: '仅摘要', tone: 'tone-info'},
    metadata_only: {label: '仅元数据', tone: 'tone-warning'},
    unavailable_restricted: {label: '访问受限', tone: 'tone-danger'},
  });

  const PROVENANCE_TIER_META = Object.freeze({
    pdf_embedded_vector: {label: 'PDF 矢量结构', tone: 'tone-accent'},
    structured_extractable: {label: '结构化可提取', tone: 'tone-success'},
    ocr_extracted: {label: 'OCR 识别（非原始）', tone: 'tone-info'},
    pixel_estimated: {label: '像素反推估算（非原始）', tone: 'tone-warning'},
    model_inferred: {label: '模型辅助推断（非原始）', tone: 'tone-danger'},
  });

  const CONFLICT_TONE = Object.freeze({
    true_evidence_conflict: 'tone-danger',
    condition_difference: 'tone-info',
    population_difference: 'tone-accent',
    method_difference: 'tone-warning',
    statistical_definition_difference: 'tone-warning',
    indeterminate: 'tone-warning',
  });

  const ENTITY_COLORS = Object.freeze({
    Paper: '#0d6b5f',
    Claim: '#1d5fa7',
    Method: '#6b46c1',
    Dataset: '#0f766e',
    Result: '#1b6543',
    Figure: '#9a5b13',
    Citation: '#475569',
    Evidence: '#b4263b',
  });

  const v8State = {
    activeSubtab: 'open_research', // open_research | multimodal_v2 | evidence_network_v2 | benchmarks_v8
    mounted: false,
    initializedSubtabs: new Set(),

    // Direction A: Open Research
    orLoading: false,
    orError: '',
    orData: null,
    orProviderFilter: '',
    orAccessFilter: '',
    orSearch: '',
    orFetchId: '10.1038/nature14539',
    orFetchProvider: '',
    orAllowNetwork: false,
    orFetchBusy: false,
    orFetchResult: null,
    orFetchError: '',

    // Direction B: Multimodal V2
    mmFixturesLoading: false,
    mmFixtures: null,
    mmSelectedCaseId: 'MMV2-08',
    mmForcePortable: false,
    mmAnalyzeBusy: false,
    mmAnalyzeError: '',
    mmResult: null,

    // Direction C: Cross-Paper Evidence Network V2
    netBusy: false,
    netError: '',
    netData: null,
    netPreset: 'V8-CPN-14',
    netNodeTypes: [],
    netConflictOnly: false,
    netOffset: 0,
    netLimit: 24,
    netSelectedNodeId: '',
    netPathFrom: '',
    netPathTo: '',

    // V8 Benchmarks
    bmOverviewLoading: false,
    bmOverviewError: '',
    bmOverview: null,
    bmRunBusy: false,
    bmRunSuite: '',
    bmRunError: '',
    bmLiveRuns: {},
  };

  function encodeJson(obj) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(obj);
    }
    return JSON.stringify(obj);
  }

  async function reqJson(url, opts = {}) {
    const resp = await fetch(url, opts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = typeof data?.error === 'string' ? data.error : `请求失败（HTTP ${resp.status}）`;
      const err = new Error(msg);
      err.status = resp.status;
      err.code = data?.code || '';
      throw err;
    }
    return data;
  }

  function fmtMetric(v, isPct = true) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return '— (无分母)';
    const n = Number(v);
    return isPct ? `${(n * 100).toFixed(1)}%` : String(n);
  }

  function fmtShortHash(h) {
    const s = String(h || '');
    return s.length > 16 ? `${s.slice(0, 12)}…${s.slice(-4)}` : (s || '—');
  }

  /* =========================================================================
   * Direction A Actions
   * ========================================================================= */
  async function loadOpenResearchProvenance() {
    v8State.orLoading = true;
    v8State.orError = '';
    render();
    try {
      const qs = new URLSearchParams();
      if (v8State.orProviderFilter) qs.set('provider', v8State.orProviderFilter);
      if (v8State.orAccessFilter) qs.set('access_level', v8State.orAccessFilter);
      if (v8State.orSearch.trim()) qs.set('q', v8State.orSearch.trim());
      qs.set('audit_limit', '25');
      v8State.orData = await reqJson(`${API.provenance}?${qs.toString()}`);
    } catch (err) {
      v8State.orError = err.message;
    } finally {
      v8State.orLoading = false;
      render();
    }
  }

  async function runOpenResearchFetch() {
    const id = v8State.orFetchId.trim();
    if (!id) {
      v8State.orFetchError = '请输入 DOI、arXiv ID、PMCID、OpenAlex W-ID 或测试 URL。';
      render();
      return;
    }
    v8State.orFetchBusy = true;
    v8State.orFetchError = '';
    v8State.orFetchResult = null;
    render();
    try {
      v8State.orFetchResult = await reqJson(API.fetchRecord, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          identifier: id,
          provider: v8State.orFetchProvider || undefined,
          allow_network: Boolean(v8State.orAllowNetwork),
        }),
      });
      await loadOpenResearchProvenance();
    } catch (err) {
      v8State.orFetchError = err.status === 403
        ? `安全策略拦截（HTTP 403 / ${err.code || 'blocked'}）：${err.message}`
        : err.message;
    } finally {
      v8State.orFetchBusy = false;
      render();
    }
  }

  /* =========================================================================
   * Direction B Actions
   * ========================================================================= */
  async function loadMultimodalFixtures(autoAnalyze = false) {
    v8State.mmFixturesLoading = true;
    render();
    try {
      v8State.mmFixtures = await reqJson(API.figFixtures);
      const scenarios = v8State.mmFixtures?.scenarios || [];
      if (scenarios.length && !scenarios.some(s => s.case_id === v8State.mmSelectedCaseId)) {
        v8State.mmSelectedCaseId = scenarios[0].case_id;
      }
      if (autoAnalyze && !v8State.mmResult) {
        await runMultimodalAnalyze();
      }
    } catch (err) {
      v8State.mmAnalyzeError = err.message;
    } finally {
      v8State.mmFixturesLoading = false;
      render();
    }
  }

  async function runMultimodalAnalyze(extraPayload = null) {
    v8State.mmAnalyzeBusy = true;
    v8State.mmAnalyzeError = '';
    render();
    try {
      const body = extraPayload || {
        case_id: v8State.mmSelectedCaseId,
        force_portable_stdlib: Boolean(v8State.mmForcePortable),
      };
      v8State.mmResult = await reqJson(API.figAnalyze, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson(body),
      });
    } catch (err) {
      v8State.mmAnalyzeError = err.message;
    } finally {
      v8State.mmAnalyzeBusy = false;
      render();
    }
  }

  function handleFigureUpload(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      runMultimodalAnalyze({
        image_base64: String(reader.result || ''),
        filename: file.name,
        caption: `用户上传图表：${file.name}`,
        force_portable_stdlib: Boolean(v8State.mmForcePortable),
      });
    };
    reader.readAsDataURL(file);
  }

  /* =========================================================================
   * Direction C Actions
   * ========================================================================= */
  async function loadEvidenceNetworkV2() {
    v8State.netBusy = true;
    v8State.netError = '';
    render();
    try {
      const body = {
        case_id: v8State.netPreset,
        node_types: v8State.netNodeTypes.length ? v8State.netNodeTypes : undefined,
        conflict_only: Boolean(v8State.netConflictOnly),
        expand_node_id: v8State.netSelectedNodeId || undefined,
        path_from: v8State.netPathFrom || undefined,
        path_to: v8State.netPathTo || undefined,
        offset: v8State.netOffset,
        limit: v8State.netLimit,
      };
      v8State.netData = await reqJson(API.netV2, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson(body),
      });
    } catch (err) {
      v8State.netError = err.message;
    } finally {
      v8State.netBusy = false;
      render();
    }
  }

  /* =========================================================================
   * V8 Benchmarks Actions
   * ========================================================================= */
  async function loadBenchmarksOverview() {
    v8State.bmOverviewLoading = true;
    v8State.bmOverviewError = '';
    render();
    try {
      v8State.bmOverview = await reqJson(API.benchOverview);
    } catch (err) {
      v8State.bmOverviewError = err.message;
    } finally {
      v8State.bmOverviewLoading = false;
      render();
    }
  }

  async function runV8Benchmark(suite) {
    v8State.bmRunBusy = true;
    v8State.bmRunSuite = suite;
    v8State.bmRunError = '';
    render();
    try {
      const res = await reqJson(API.benchRun, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({suite}),
      });
      Object.entries(res.results || {}).forEach(([k, val]) => {
        v8State.bmLiveRuns[k] = {
          ...val,
          elapsed_ms: res.elapsed_ms,
          ran_live: true,
        };
      });
    } catch (err) {
      v8State.bmRunError = err.message;
    } finally {
      v8State.bmRunBusy = false;
      v8State.bmRunSuite = '';
      render();
    }
  }

  function ensureSubtabLoaded(subtab) {
    if (v8State.initializedSubtabs.has(subtab)) return;
    v8State.initializedSubtabs.add(subtab);
    if (subtab === 'open_research') loadOpenResearchProvenance();
    else if (subtab === 'multimodal_v2') loadMultimodalFixtures(true);
    else if (subtab === 'evidence_network_v2') loadEvidenceNetworkV2();
    else if (subtab === 'benchmarks_v8') loadBenchmarksOverview();
  }

  /* =========================================================================
   * Renderers
   * ========================================================================= */
  function renderOpenResearchTab() {
    const d = v8State.orData;
    const summ = d?.corpus_summary || {};
    const byAcc = summ.by_access_level || {};
    const audit = d?.audit_log || {};
    const records = d?.records || [];

    const fetchBox = (() => {
      if (v8State.orFetchError) {
        return `<div class="v8-notice danger" role="alert">${esc(v8State.orFetchError)}</div>`;
      }
      if (!v8State.orFetchResult) return '';
      const rec = v8State.orFetchResult.record || {};
      const prov = v8State.orFetchResult.provenance || {};
      const acc = ACCESS_META[prov.access_level] || {label: prov.access_level || '未知', tone: ''};
      return `
        <div class="v8-item-box" id="v8-or-fetch-result">
          <div class="v8-item-head">
            <strong>${esc(rec.title || rec.canonical_id || '检索结果')}</strong>
            <div class="v8-chips">
              <span class="v8-pill ${acc.tone}">${esc(acc.label)}</span>
              <span class="v8-pill">${esc(rec.provider || '—')} · ${esc(rec.fetch_status || '—')}</span>
              <span class="v8-pill ${prov.can_verify_fulltext ? 'tone-success' : 'tone-warning'}">${prov.can_verify_fulltext ? '可全文核验' : '禁止标为全文已验证'}</span>
            </div>
          </div>
          <div class="v8-mono">ID: ${esc(rec.canonical_id)} · 许可: ${esc(prov.license || 'unknown')} · SHA-256: ${esc(fmtShortHash(prov.content_sha256))}</div>
          ${rec.error_detail ? `<div class="v8-notice warn">${esc(rec.error_detail)}</div>` : ''}
          ${(rec.notes || []).length ? `<div class="v8-notice">${esc(rec.notes.join('；'))}</div>` : ''}
        </div>
      `;
    })();

    return `
      <div class="v8-kpi-grid">
        <div class="v8-kpi"><span class="v8-kpi-label">实采开放科研语料</span><strong class="v8-kpi-value">${esc(summ.total_records ?? '—')}</strong><span class="v8-kpi-sub">Crossref / arXiv / PMC OA / OpenAlex / Local</span></div>
        <div class="v8-kpi"><span class="v8-kpi-label">开放 / 授权全文</span><strong class="v8-kpi-value">${esc((byAcc.open_fulltext || 0) + (byAcc.user_authorized_fulltext || 0))}</strong><span class="v8-kpi-sub">允许执行全文证据比对</span></div>
        <div class="v8-kpi"><span class="v8-kpi-label">仅摘要 / 元数据 / 受限</span><strong class="v8-kpi-value">${esc((byAcc.abstract_only || 0) + (byAcc.metadata_only || 0) + (byAcc.unavailable_restricted || 0))}</strong><span class="v8-kpi-sub">严格禁止标为全文已验证</span></div>
        <div class="v8-kpi"><span class="v8-kpi-label">SQLite WAL 审计哈希链</span><strong class="v8-kpi-value">${audit.hash_chain_valid ? '校验通过' : (d ? '异常' : '—')}</strong><span class="v8-kpi-sub">${esc(audit.total_checked ?? 0)} 条追加日志 · ${esc(fmtShortHash(audit.head_hash))}</span></div>
      </div>

      <section class="v8-card">
        <div class="v8-card-head">
          <div>
            <h2>开放学术标识符核验与反 SSRF / 反绕过边界</h2>
            <p>默认离线优先（allow_network=False），仅读取本地 WAL 缓存与实采快照；不绕过付费墙、不跟随 3xx 跳转。</p>
          </div>
          <span class="v8-pill tone-accent">${ICO.shield} 白名单 HTTPS · 0 静默外联</span>
        </div>
        <div class="v8-card-body">
          <div class="v8-toolbar">
            <input id="v8-or-id-input" class="v8-input v8-input-grow" type="text" value="${esc(v8State.orFetchId)}" placeholder="输入 DOI / arXiv ID / PMCID / OpenAlex W-ID">
            <select id="v8-or-provider-sel" class="v8-select" aria-label="指定数据源">
              <option value="" ${!v8State.orFetchProvider ? 'selected' : ''}>自动路由提供方</option>
              <option value="crossref" ${v8State.orFetchProvider === 'crossref' ? 'selected' : ''}>Crossref</option>
              <option value="arxiv" ${v8State.orFetchProvider === 'arxiv' ? 'selected' : ''}>arXiv</option>
              <option value="pmc_oa" ${v8State.orFetchProvider === 'pmc_oa' ? 'selected' : ''}>PMC Open Access</option>
              <option value="openalex" ${v8State.orFetchProvider === 'openalex' ? 'selected' : ''}>OpenAlex</option>
              <option value="local_authorized" ${v8State.orFetchProvider === 'local_authorized' ? 'selected' : ''}>本地授权全文</option>
            </select>
            <label class="v8-check"><input id="v8-or-allow-net" type="checkbox" ${v8State.orAllowNetwork ? 'checked' : ''}> 允许白名单联网</label>
            <button type="button" id="v8-or-fetch-btn" class="v8-btn primary" ${v8State.orFetchBusy ? 'disabled' : ''}>${v8State.orFetchBusy ? '核验中…' : '执行溯源核验'}</button>
          </div>
          <div class="v8-chips">
            <span class="v8-kpi-label" style="margin:0;">快捷实测样例：</span>
            <button type="button" class="v8-chip" data-v8-sample-id="10.1038/nature14539">Nature DOI（仅元数据边界）</button>
            <button type="button" class="v8-chip" data-v8-sample-id="PMC13872866">PMC13872866（PLOS ONE CC BY 4.0 全文）</button>
            <button type="button" class="v8-chip" data-v8-sample-id="2004.14974v6">arXiv 2004.14974v6（SciFact 多版本）</button>
            <button type="button" class="v8-chip" data-v8-sample-id="W3161820423">OpenAlex W3161820423</button>
            <button type="button" class="v8-chip" data-v8-sample-id="http://127.0.0.1/internal">SSRF 内网地址拦截演示（403）</button>
          </div>
          ${fetchBox}
        </div>
      </section>

      <section class="v8-card">
        <div class="v8-card-head">
          <div>
            <h2>实采开放科研快照与许可溯源表（${esc(records.length)} / ${esc(summ.total_records ?? 0)} 条）</h2>
            <p>快照 SHA-256：<span class="v8-mono">${esc(fmtShortHash(d?.snapshot_sha256))}</span> · 抓取时间：${esc(d?.harvested_at_utc || '—')}</p>
          </div>
          <div class="v8-toolbar">
            <select id="v8-or-filter-prov" class="v8-select" aria-label="按提供方筛选">
              <option value="" ${!v8State.orProviderFilter ? 'selected' : ''}>全部提供方</option>
              <option value="crossref" ${v8State.orProviderFilter === 'crossref' ? 'selected' : ''}>crossref</option>
              <option value="arxiv" ${v8State.orProviderFilter === 'arxiv' ? 'selected' : ''}>arxiv</option>
              <option value="pmc_oa" ${v8State.orProviderFilter === 'pmc_oa' ? 'selected' : ''}>pmc_oa</option>
              <option value="openalex" ${v8State.orProviderFilter === 'openalex' ? 'selected' : ''}>openalex</option>
              <option value="local_authorized" ${v8State.orProviderFilter === 'local_authorized' ? 'selected' : ''}>local_authorized</option>
            </select>
            <select id="v8-or-filter-acc" class="v8-select" aria-label="按权限级别筛选">
              <option value="" ${!v8State.orAccessFilter ? 'selected' : ''}>全部权限级别</option>
              <option value="open_fulltext" ${v8State.orAccessFilter === 'open_fulltext' ? 'selected' : ''}>open_fulltext</option>
              <option value="user_authorized_fulltext" ${v8State.orAccessFilter === 'user_authorized_fulltext' ? 'selected' : ''}>user_authorized_fulltext</option>
              <option value="abstract_only" ${v8State.orAccessFilter === 'abstract_only' ? 'selected' : ''}>abstract_only</option>
              <option value="metadata_only" ${v8State.orAccessFilter === 'metadata_only' ? 'selected' : ''}>metadata_only</option>
              <option value="unavailable_restricted" ${v8State.orAccessFilter === 'unavailable_restricted' ? 'selected' : ''}>unavailable_restricted</option>
            </select>
            <button type="button" id="v8-or-refresh-btn" class="v8-btn">${ICO.refresh} 刷新</button>
          </div>
        </div>
        <div class="v8-card-body">
          ${v8State.orError ? `<div class="v8-notice danger">${esc(v8State.orError)}</div>` : ''}
          ${v8State.orLoading && !d ? '<div class="v8-notice">正在读取开放科研快照与 SQLite WAL 审计链…</div>' : `
            <div class="v8-table-wrap">
              <table class="v8-table">
                <thead>
                  <tr><th>标识符</th><th>文献标题</th><th>来源</th><th>权限分级</th><th>许可协议</th><th>可全文核验</th><th>内容 SHA-256</th></tr>
                </thead>
                <tbody>
                  ${records.map(r => {
                    const am = ACCESS_META[r.access_level] || {label: r.access_level, tone: ''};
                    return `<tr>
                      <td class="v8-mono">${esc(r.canonical_id)}</td>
                      <td><strong>${esc(r.title || '（无标题）')}</strong><div style="font-size:12px;color:var(--v7-muted);">${esc((r.authors || []).slice(0, 3).join(', '))}${r.year ? ` · ${esc(r.year)}` : ''}</div></td>
                      <td><span class="v8-pill">${esc(r.provider)}</span></td>
                      <td><span class="v8-pill ${am.tone}">${esc(am.label)}</span></td>
                      <td>${esc(r.license || 'unknown')}</td>
                      <td><span class="v8-pill ${r.can_verify_fulltext ? 'tone-success' : 'tone-warning'}">${r.can_verify_fulltext ? '是' : '否'}</span></td>
                      <td class="v8-mono">${esc(fmtShortHash(r.content_sha256))}</td>
                    </tr>`;
                  }).join('') || '<tr><td colspan="7">当前筛选条件下无记录。</td></tr>'}
                </tbody>
              </table>
            </div>
            <details>
              <summary style="cursor:pointer;font-size:13px;font-weight:550;">查看 SQLite WAL 不可变追加审计日志（最近 ${esc((audit.entries || []).length)} 条）</summary>
              <div class="v8-table-wrap" style="margin-top:8px;">
                <table class="v8-table">
                  <thead><tr><th>#</th><th>动作</th><th>提供方</th><th>标识符</th><th>状态</th><th>联网</th><th>Entry Hash</th></tr></thead>
                  <tbody>
                    ${(audit.entries || []).slice(0, 12).map(e => `<tr>
                      <td>${esc(e.id)}</td><td>${esc(e.action)}</td><td>${esc(e.provider)}</td>
                      <td class="v8-mono">${esc(e.identifier)}</td><td>${esc(e.fetch_status)}</td>
                      <td>${e.allow_network ? '是' : '否'}</td><td class="v8-mono">${esc(fmtShortHash(e.entry_hash))}</td>
                    </tr>`).join('') || '<tr><td colspan="7">尚未产生新查询日志。</td></tr>'}
                  </tbody>
                </table>
              </div>
            </details>
          `}
        </div>
      </section>
    `;
  }

  function renderMultimodalV2Tab() {
    const scenarios = v8State.mmFixtures?.scenarios || [];
    const res = v8State.mmResult;
    const fig = (res?.figures || [])[0] || null;
    const jr = res?.joint_reasoning || null;
    const audit = res?.provenance_invariant_audit || null;

    const points = fig?.data_points || [];
    const conflicts = jr?.conflicts || [];
    const stages = [
      {k: 'figure_evidence', name: '01 图表证据', desc: fig ? `${fig.chart_type} · ${points.length} 数值点` : '提取坐标与系列'},
      {k: 'manuscript_claim', name: '02 正文主张', desc: '对齐引述该图的论断'},
      {k: 'results_paragraph', name: '03 结果段落', desc: '对照正文数值与单位'},
      {k: 'methods_description', name: '04 方法描述', desc: '核对样本量 n 与检验口径'},
      {k: 'conclusion', name: '05 最终结论', desc: conflicts.length ? `检出 ${conflicts.length} 处跨模态冲突` : '未发现跨模态冲突'},
    ];

    return `
      <section class="v8-card">
        <div class="v8-card-head">
          <div>
            <h2>多模态科研图表引擎 V2 · 11 类图表结构 + 5 级数值溯源 + 5 段联合推理</h2>
            <p>支持箱线图、森林图、Kaplan-Meier 生存曲线、双坐标轴、热力图、多子图及纯标准库轻量便携 PNG 降级解析。</p>
          </div>
          <span class="v8-pill tone-accent">冷启动 &lt;20ms · 零 PIL/numpy 可独立运行</span>
        </div>
        <div class="v8-card-body">
          <div class="v8-toolbar">
            <select id="v8-mm-case-sel" class="v8-select v8-input-grow" aria-label="选择 V8 多模态测试场景">
              ${scenarios.map(s => `<option value="${esc(s.case_id)}" ${s.case_id === v8State.mmSelectedCaseId ? 'selected' : ''}>${esc(s.case_id)} · ${esc(s.title)} [${esc(s.fixture_file || '')}]</option>`).join('') || '<option value="MMV2-03">载入 V8 图表场景中…</option>'}
            </select>
            <label class="v8-check"><input id="v8-mm-portable" type="checkbox" ${v8State.mmForcePortable ? 'checked' : ''}> 强制纯标准库便携模式</label>
            <button type="button" id="v8-mm-run-btn" class="v8-btn primary" ${v8State.mmAnalyzeBusy ? 'disabled' : ''}>${ICO.play} ${v8State.mmAnalyzeBusy ? '分析中…' : '运行 V2 联合推理'}</button>
            <label class="v8-btn" style="cursor:pointer;">上传自定义图表<input id="v8-mm-upload" type="file" accept=".png,.jpg,.jpeg,.svg,.pdf,.tif,.tiff" hidden></label>
          </div>
          ${v8State.mmAnalyzeError ? `<div class="v8-notice danger">${esc(v8State.mmAnalyzeError)}</div>` : ''}
          ${res && fig ? `
            <div class="v8-kpi-grid">
              <div class="v8-kpi"><span class="v8-kpi-label">识别图表类型</span><strong class="v8-kpi-value" style="font-size:16px;">${esc(fig.chart_type)}</strong><span class="v8-kpi-sub">文件：${esc(fig.filename || fig.source_path || fig.figure_id || '—')}</span></div>
              <div class="v8-kpi"><span class="v8-kpi-label">识别可信状态</span><strong class="v8-kpi-value" style="font-size:16px;">${esc(fig.recognition_status)}</strong><span class="v8-kpi-sub">${esc(fig.honesty_message || '结构可靠，可参与核查')}</span></div>
              <div class="v8-kpi"><span class="v8-kpi-label">实际运行引擎</span><strong class="v8-kpi-value" style="font-size:16px;">${esc(fig.runtime_mode || '—')}</strong><span class="v8-kpi-sub">端到端耗时 ${esc(res.latency_ms)} ms</span></div>
              <div class="v8-kpi"><span class="v8-kpi-label">5 级溯源不变量校验</span><strong class="v8-kpi-value" style="font-size:16px;">${audit?.passed ? '0 违规通过' : `${audit?.violations_count || 0} 违规`}</strong><span class="v8-kpi-sub">反推值严禁标为原始数据</span></div>
            </div>

            <div class="v8-stage-rail">
              ${stages.map(st => `<div class="v8-stage-node"><strong>${esc(st.name)}</strong><small>${esc(st.desc)}</small></div>`).join('')}
            </div>

            <div class="v8-split">
              <div class="v8-card" style="box-shadow:none;">
                <div class="v8-card-head"><h3>5 级数值恢复与误差溯源（${esc(points.length)} 条）</h3></div>
                <div class="v8-card-body">
                  ${points.length ? `
                    <div class="v8-table-wrap">
                      <table class="v8-table">
                        <thead><tr><th>系列 / 标签</th><th>估算值</th><th>溯源层级</th><th>误差区间</th><th>原始数据标记</th></tr></thead>
                        <tbody>
                          ${points.slice(0, 14).map(pt => {
                            const tm = PROVENANCE_TIER_META[pt.provenance_tier] || {label: pt.provenance_tier || '—', tone: ''};
                            return `<tr>
                              <td>${esc(pt.series || pt.label || pt.x_label || '—')}</td>
                              <td class="v8-mono"><strong>${esc(pt.estimated_value ?? pt.value ?? '—')}</strong> ${esc(pt.unit || '')}</td>
                              <td><span class="v8-pill ${tm.tone}">${esc(tm.label)}</span></td>
                              <td class="v8-mono">${pt.error_margin !== undefined && pt.error_margin !== null ? `±${esc(pt.error_margin)}` : '—'}</td>
                              <td><span class="v8-pill ${pt.is_raw_experimental_data ? 'tone-success' : 'tone-warning'}">${pt.is_raw_experimental_data ? '结构化原始' : '非原始实验数据'}</span></td>
                            </tr>`;
                          }).join('')}
                        </tbody>
                      </table>
                    </div>
                  ` : `<div class="v8-notice warn">${esc(fig.honesty_message || '当前图表未提取数值点（如显微图像、低分辨率拒识或安全拦截）。')}</div>`}
                </div>
              </div>

              <div class="v8-card" style="box-shadow:none;">
                <div class="v8-card-head"><h3>跨模态联合推理冲突（${esc(conflicts.length)} 处）</h3></div>
                <div class="v8-card-body">
                  ${conflicts.length ? `
                    <div class="v8-item-list">
                      ${conflicts.map(c => `
                        <div class="v8-item-box">
                          <div class="v8-item-head">
                            <strong>${esc(c.conflict_label_zh || c.conflict_class)}</strong>
                            <span class="v8-pill tone-danger">${esc(c.conflict_class)}</span>
                          </div>
                          <div style="font-size:12px;color:var(--v7-muted);">定位：图表 ${esc(c.figure_id)} ${c.subfigure ? `(${esc(c.subfigure)})` : ''} ↔ ${esc(c.section || '正文')} §${esc(c.paragraph_id || '—')}</div>
                          ${c.verbatim_quote ? `<blockquote class="v8-quote">${esc(c.verbatim_quote)}</blockquote>` : ''}
                          <div style="font-size:12.5px;">${esc(c.evidence_basis || c.summary || '')}</div>
                        </div>
                      `).join('')}
                    </div>
                  ` : '<div class="v8-notice ok">当前图表与稿件上下文在 6 类跨模态核查中未检出数值、单位、样本量、趋势、显著性或引用目标冲突。</div>'}
                  <div class="v8-notice">${esc(res.epistemic_notice || '')}</div>
                </div>
              </div>
            </div>
          ` : '<div class="v8-notice">点击「运行 V2 联合推理」或上传自定义科研图表查看完整分析结果。</div>'}
        </div>
      </section>
    `;
  }

  function renderNetworkSvg(nodes, edges, pathNodeIds, selectedNodeId) {
    if (!nodes.length) {
      return '<div class="v8-notice" style="margin:14px;">当前筛选条件下暂无节点，请放宽实体类型或冲突过滤条件。</div>';
    }
    const layers = ['Paper', 'Claim', 'Method', 'Dataset', 'Result', 'Figure', 'Citation', 'Evidence'];
    const grouped = new Map();
    nodes.forEach(n => {
      const t = n.entity_type || n.type || 'Evidence';
      if (!grouped.has(t)) grouped.set(t, []);
      grouped.get(t).push(n);
    });
    const activeLayers = layers.filter(l => grouped.has(l));
    const width = Math.max(820, activeLayers.length * 165);
    const maxPerLayer = Math.max(1, ...activeLayers.map(l => grouped.get(l).length));
    const height = Math.max(360, maxPerLayer * 64 + 80);
    const pos = new Map();

    activeLayers.forEach((layer, colIdx) => {
      const list = grouped.get(layer);
      const x = 90 + colIdx * ((width - 180) / Math.max(1, activeLayers.length - 1 || 1));
      list.forEach((node, rowIdx) => {
        const nid = node.node_id || node.id;
        const y = 62 + rowIdx * ((height - 104) / Math.max(1, list.length - 1 || 1));
        pos.set(nid, {x: activeLayers.length === 1 ? width / 2 : x, y: list.length === 1 ? height / 2 : y});
      });
    });

    const pathSet = new Set(pathNodeIds || []);
    const edgeMarkup = edges.map(e => {
      const a = pos.get(e.source);
      const b = pos.get(e.target);
      if (!a || !b) return '';
      const isConflict = ['contradicted_by', 'differs_by_condition', 'differs_by_population', 'differs_by_method', 'differs_by_metric'].includes(e.edge_type);
      const onPath = pathSet.has(e.source) && pathSet.has(e.target);
      const stroke = onPath ? '#0d6b5f' : (isConflict ? '#b4263b' : '#94a3b8');
      const sw = onPath ? 2.6 : (isConflict ? 1.8 : 1.2);
      const dash = isConflict && e.edge_type !== 'contradicted_by' ? '4 3' : '';
      return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${stroke}" stroke-width="${sw}" ${dash ? `stroke-dasharray="${dash}"` : ''} opacity="0.82" />`;
    }).join('');

    const colHeaders = activeLayers.map((layer, colIdx) => {
      const x = activeLayers.length === 1 ? width / 2 : 90 + colIdx * ((width - 180) / Math.max(1, activeLayers.length - 1 || 1));
      return `<text x="${x}" y="24" text-anchor="middle" font-size="12" font-weight="600" fill="${ENTITY_COLORS[layer] || '#475569'}">${esc(layer)}</text>`;
    }).join('');

    const nodeMarkup = nodes.map(n => {
      const nid = n.node_id || n.id;
      const p = pos.get(nid);
      if (!p) return '';
      const color = ENTITY_COLORS[n.entity_type] || '#475569';
      const label = String(n.label || nid).slice(0, 18);
      const selected = nid === selectedNodeId;
      const onPath = pathSet.has(nid);
      return `
        <g class="v8-graph-node ${selected ? 'selected' : ''}" data-v8-node-id="${esc(nid)}" transform="translate(${p.x - 66}, ${p.y - 18})">
          <rect width="132" height="36" rx="6" fill="#ffffff" stroke="${onPath || selected ? '#0d6b5f' : color}" stroke-width="${onPath || selected ? 2.4 : 1.3}"></rect>
          <rect width="5" height="36" rx="2" fill="${color}"></rect>
          <text x="12" y="15" font-size="12" font-weight="600" fill="#0f172a">${esc(label)}</text>
          <text x="12" y="29" font-size="12" fill="#5b6b80">${esc(n.entity_type || '')}</text>
        </g>
      `;
    }).join('');

    return `
      <div class="v8-graph-canvas-wrap">
        <svg class="v8-graph-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="V8 八层跨论文科学证据网络">
          ${colHeaders}
          ${edgeMarkup}
          ${nodeMarkup}
        </svg>
      </div>
    `;
  }

  function renderEvidenceNetworkV2Tab() {
    const d = v8State.netData;
    const summ = d?.summary || {};
    const q = d?.query_result || {};
    const nodes = q.nodes || [];
    const edges = q.edges || [];
    const conflicts = d?.conflicts || [];
    const indep = d?.independence_analysis || {};
    const presets = d?.available_presets || [];
    const taxonomy = d?.entity_types_taxonomy || ['Paper', 'Claim', 'Method', 'Dataset', 'Result', 'Figure', 'Citation', 'Evidence'];
    const pathIds = q.shortest_path?.node_ids || [];
    const expanded = q.expanded_neighborhood || null;
    const pairs = indep.pair_audit_trail || indep.pair_assessments || [];
    const eff = indep.effective_independent_sources || {};
    const vCounts = indep.verdict_counts || {};
    const indepHeadline = vCounts.independence_unconfirmed > 0
      ? `含 ${vCounts.independence_unconfirmed} 对独立性未确认`
      : (vCounts.non_independent > 0 ? `检出 ${vCounts.non_independent} 对非独立` : (pairs.length ? '独立源验证完成' : '—'));

    return `
      <section class="v8-card">
        <div class="v8-card-head">
          <div>
            <h2>跨论文科学证据网络 V2 · 8 层实体 + 6 类非朴素冲突 + 7 信号独立性</h2>
            <p>核心科研原则：不同研究结果不等于研究错误；仅凭作者或机构重合绝不武断判为非独立，缺失数据来源须明确标注「独立性未确认」。</p>
          </div>
          <span class="v8-pill tone-accent">渐进分页 · 节点展开 · BFS 最短证据路径</span>
        </div>
        <div class="v8-card-body">
          <div class="v8-toolbar">
            <select id="v8-net-preset-sel" class="v8-select v8-input-grow" aria-label="选择跨论文证据网络场景">
              ${presets.map(p => `<option value="${esc(p.case_id)}" ${p.case_id === v8State.netPreset ? 'selected' : ''}>${esc(p.case_id)} · ${esc(p.title)}</option>`).join('') || '<option value="CPV2-14">CPV2-14 · 8 层完整证据网络</option>'}
            </select>
            <label class="v8-check"><input id="v8-net-conflict-only" type="checkbox" ${v8State.netConflictOnly ? 'checked' : ''}> 仅看分歧/冲突节点</label>
            <button type="button" id="v8-net-reload-btn" class="v8-btn primary" ${v8State.netBusy ? 'disabled' : ''}>${v8State.netBusy ? '构建中…' : '更新证据图谱'}</button>
          </div>

          <div class="v8-chips" aria-label="按 8 层实体类型筛选">
            <span class="v8-kpi-label" style="margin:0;">8 层筛选：</span>
            ${taxonomy.map(et => {
              const active = v8State.netNodeTypes.includes(et);
              return `<button type="button" class="v8-chip ${active ? 'active' : ''}" data-v8-entity-filter="${esc(et)}">${esc(et)}</button>`;
            }).join('')}
            ${v8State.netNodeTypes.length ? '<button type="button" class="v8-chip" id="v8-net-clear-filters">重置筛选</button>' : ''}
          </div>

          ${v8State.netError ? `<div class="v8-notice danger">${esc(v8State.netError)}</div>` : ''}
          ${d ? `
            <div class="v8-kpi-grid">
              <div class="v8-kpi"><span class="v8-kpi-label">网络节点（分页返回/总计）</span><strong class="v8-kpi-value">${esc(q.returned_nodes ?? nodes.length)} / ${esc(q.total_nodes ?? summ.total_nodes ?? 0)}</strong><span class="v8-kpi-sub">边数 ${esc(edges.length)} / ${esc(summ.total_edges ?? 0)}</span></div>
              <div class="v8-kpi"><span class="v8-kpi-label">6 类冲突归因条目</span><strong class="v8-kpi-value">${esc(conflicts.length)}</strong><span class="v8-kpi-sub">区分真实冲突与条件/人群/方法/口径差异</span></div>
              <div class="v8-kpi"><span class="v8-kpi-label">证据独立性结论</span><strong class="v8-kpi-value" style="font-size:15px;">${esc(indepHeadline)}</strong><span class="v8-kpi-sub">有效独立源估计：${esc(eff.display || JSON.stringify(eff) || '—')}</span></div>
              <div class="v8-kpi"><span class="v8-kpi-label">版本漂移 / 荟萃重叠</span><strong class="v8-kpi-value">${esc((d.version_shifts || []).length)} / ${esc((d.meta_analysis_overlaps || []).length)}</strong><span class="v8-kpi-sub">防 arXiv→期刊漂移与重复计数</span></div>
            </div>

            <div class="v8-toolbar">
              <select id="v8-net-path-from" class="v8-select" aria-label="路径起点">
                <option value="">路径起点节点…</option>
                ${nodes.map(n => { const nid = n.node_id || n.id; return `<option value="${esc(nid)}" ${v8State.netPathFrom === nid ? 'selected' : ''}>${esc(n.entity_type)}: ${esc(String(n.label || nid).slice(0, 24))}</option>`; }).join('')}
              </select>
              <select id="v8-net-path-to" class="v8-select" aria-label="路径终点">
                <option value="">路径终点节点…</option>
                ${nodes.map(n => { const nid = n.node_id || n.id; return `<option value="${esc(nid)}" ${v8State.netPathTo === nid ? 'selected' : ''}>${esc(n.entity_type)}: ${esc(String(n.label || nid).slice(0, 24))}</option>`; }).join('')}
              </select>
              <button type="button" id="v8-net-trace-btn" class="v8-btn">追踪最短证据路径</button>
              <div style="margin-left:auto;display:flex;gap:6px;align-items:center;">
                <button type="button" id="v8-net-prev" class="v8-btn" ${v8State.netOffset <= 0 ? 'disabled' : ''}>上一页</button>
                <span class="v8-pill">offset ${esc(v8State.netOffset)}</span>
                <button type="button" id="v8-net-next" class="v8-btn" ${!q.has_more ? 'disabled' : ''}>下一页</button>
              </div>
            </div>

            ${q.shortest_path ? `<div class="v8-notice ${q.shortest_path.found ? 'ok' : 'warn'}">${q.shortest_path.found ? `已找到最短证据路径（${esc(q.shortest_path.hop_count ?? q.shortest_path.hops ?? 0)} 跳）：${esc((q.shortest_path.node_ids || []).join(' → '))}` : '所选起止节点间在当前子图中不存在连通证据路径。'}</div>` : ''}

            ${renderNetworkSvg(nodes, edges, pathIds, v8State.netSelectedNodeId)}

            ${expanded && expanded.center_node ? `
              <div class="v8-item-box">
                <div class="v8-item-head">
                  <strong>已选中节点详情：${esc(expanded.center_node.label || expanded.center_node.node_id)}</strong>
                  <span class="v8-pill tone-accent">${esc(expanded.center_node.entity_type || '')} · 1-hop 邻域 ${esc((expanded.neighbor_nodes || []).length)} 节点</span>
                </div>
                <div class="v8-mono" style="font-size:12px;">${esc(JSON.stringify(expanded.center_node.research_context || expanded.center_node.attributes || {}, null, 0).slice(0, 340))}</div>
              </div>
            ` : ''}

            <div class="v8-split">
              <div class="v8-card" style="box-shadow:none;">
                <div class="v8-card-head"><h3>6 类非朴素冲突归因（${esc(conflicts.length)}）</h3></div>
                <div class="v8-card-body">
                  ${conflicts.length ? `<div class="v8-item-list">${conflicts.map(c => `
                    <div class="v8-item-box">
                      <div class="v8-item-head">
                        <strong>${esc(c.conflict_label_zh || c.conflict_class)}</strong>
                        <span class="v8-pill ${CONFLICT_TONE[c.conflict_class] || ''}">${esc(c.conflict_class)}</span>
                      </div>
                      <div style="font-size:12.5px;">${esc(c.explanation || c.reason || '')}</div>
                      <div style="font-size:12px;color:var(--v7-muted);">来源对：${esc(c.study_a_id || c.paper_a || '—')} ↔ ${esc(c.study_b_id || c.paper_b || '—')} · ${c.is_true_conflict === false ? '非必然研究错误' : (c.human_review_required ? '建议人工复核' : '')}</div>
                    </div>
                  `).join('')}</div>` : '<div class="v8-notice ok">当前多论文组合中未检出显著证据分歧。</div>'}
                  <div class="v8-notice">${esc(d.epistemic_notices?.different_results || '')}</div>
                </div>
              </div>

              <div class="v8-card" style="box-shadow:none;">
                <div class="v8-card-head"><h3>7 信号证据独立性与防重复计数</h3></div>
                <div class="v8-card-body">
                  ${pairs.length ? `<div class="v8-item-list">${pairs.map(p => `
                    <div class="v8-item-box">
                      <div class="v8-item-head">
                        <strong>${esc(p.paper_a_id || p.paper_a)} ↔ ${esc(p.paper_b_id || p.paper_b)}</strong>
                        <span class="v8-pill ${p.verdict === 'independent' ? 'tone-success' : (p.verdict === 'independence_unconfirmed' ? 'tone-warning' : 'tone-danger')}">${esc(p.verdict_zh || p.verdict_label_zh || p.verdict)}</span>
                      </div>
                      <div style="font-size:12.5px;">${esc(p.rationale || p.honesty_note || '')}</div>
                    </div>
                  `).join('')}</div>` : '<div class="v8-notice">当前场景无跨论文对独立性评估项。</div>'}
                  ${(d.meta_analysis_overlaps || []).map(m => `<div class="v8-notice warn">防重复计数提醒：${esc(m.explanation || JSON.stringify(m))}</div>`).join('')}
                  ${(d.version_shifts || []).map(v => `<div class="v8-notice warn">跨版本漂移：${esc(v.explanation || JSON.stringify(v))}</div>`).join('')}
                  <div class="v8-notice">${esc(d.epistemic_notices?.independence || '')}</div>
                </div>
              </div>
            </div>
          ` : '<div class="v8-notice">正在构建 8 层跨论文证据网络…</div>'}
        </div>
      </section>
    `;
  }

  function renderBenchmarksV8Tab() {
    const ov = v8State.bmOverview;
    const suites = ov?.suites || {};

    const orSuite = v8State.bmLiveRuns.open_research?.summary || suites.open_research;
    const orTasks = v8State.bmLiveRuns.open_research?.per_task_metrics || suites.open_research?.per_task_metrics || {};

    const mmSuite = v8State.bmLiveRuns.multimodal_v2?.summary || suites.multimodal_v2;
    const mmTasks = v8State.bmLiveRuns.multimodal_v2?.per_task_metrics || suites.multimodal_v2?.per_task_metrics || {};

    const cpSuite = v8State.bmLiveRuns.cross_paper_v2?.summary || suites.cross_paper_v2;
    const cpTasks = v8State.bmLiveRuns.cross_paper_v2?.per_task_metrics || suites.cross_paper_v2?.per_task_metrics || {};

    return `
      <div class="v8-notice ok">
        <strong>严格隔离承诺：</strong>${esc(ov?.epistemic_notice || 'V8 独立 44 例基准与 V7 39 例冻结基准严格分离，按子任务分层披露指标，绝不以单一总分掩盖短板。')}
      </div>

      <section class="v8-card">
        <div class="v8-card-head">
          <div>
            <h2>V8 独立分任务评测控制台（44 例全离线确定性）</h2>
            <p>0 次外网请求 · 0 次大模型调用 · 零案例 ID 硬编码 · 实时重跑验证。</p>
          </div>
          <div class="v8-toolbar">
            <button type="button" class="v8-btn" data-v8-run-suite="open_research" ${v8State.bmRunBusy ? 'disabled' : ''}>重跑开放科研 16 例</button>
            <button type="button" class="v8-btn" data-v8-run-suite="multimodal_v2" ${v8State.bmRunBusy ? 'disabled' : ''}>重跑多模态 V2 14 例</button>
            <button type="button" class="v8-btn" data-v8-run-suite="cross_paper_v2" ${v8State.bmRunBusy ? 'disabled' : ''}>重跑跨论文网络 14 例</button>
            <button type="button" class="v8-btn primary" data-v8-run-suite="all" ${v8State.bmRunBusy ? 'disabled' : ''}>${ICO.play} ${v8State.bmRunBusy ? `运行 ${esc(v8State.bmRunSuite)} 中…` : '全量重跑 V8（44 例）'}</button>
          </div>
        </div>
        <div class="v8-card-body">
          ${v8State.bmOverviewError ? `<div class="v8-notice danger">${esc(v8State.bmOverviewError)}</div>` : ''}
          ${v8State.bmRunError ? `<div class="v8-notice danger">${esc(v8State.bmRunError)}</div>` : ''}
          <div class="v8-kpi-grid">
            <div class="v8-kpi"><span class="v8-kpi-label">开放科研基准（8 任务）</span><strong class="v8-kpi-value">${esc(orSuite?.passed_cases ?? '—')} / ${esc(orSuite?.total_cases ?? 16)}</strong><span class="v8-kpi-sub">最低任务 F1：${fmtMetric(orSuite?.min_task_f1)} · 定位率 ${fmtMetric(orSuite?.evidence_localization_accuracy)}</span></div>
            <div class="v8-kpi"><span class="v8-kpi-label">多模态图表 V2（11 类图）</span><strong class="v8-kpi-value">${esc(mmSuite?.passed_cases ?? '—')} / ${esc(mmSuite?.total_cases ?? 14)}</strong><span class="v8-kpi-sub">像素估算 MAE：${esc(mmTasks.numeric_recovery_mae?.mae_pct_by_provenance_tier?.pixel_estimated ?? '—')}% · 0 溯源违规</span></div>
            <div class="v8-kpi"><span class="v8-kpi-label">跨论文网络 V2（6 类冲突）</span><strong class="v8-kpi-value">${esc(cpSuite?.passed_cases ?? '—')} / ${esc(cpSuite?.total_cases ?? 14)}</strong><span class="v8-kpi-sub">假报错率：${fmtMetric(cpTasks.non_naive_difference_separation?.false_error_rate)} · 未确认诚实率 ${fmtMetric(cpTasks.independence_analysis?.independence_unconfirmed_honesty_rate)}</span></div>
            <div class="v8-kpi"><span class="v8-kpi-label">V7 冻结基线对比</span><strong class="v8-kpi-value">39 例独立保留</strong><span class="v8-kpi-sub">V8 44 例全新编号，互不混算</span></div>
          </div>
        </div>
      </section>

      <section class="v8-card">
        <div class="v8-card-head"><h3>方向 A · 开放科研数据验证 8 类子任务分层指标</h3></div>
        <div class="v8-card-body">
          <div class="v8-table-wrap">
            <table class="v8-table">
              <thead><tr><th>子任务</th><th>通过</th><th>Precision</th><th>Recall</th><th>F1</th><th>FPR</th><th>不可核验率</th><th>人工复核率</th><th>证据定位率</th></tr></thead>
              <tbody>
                ${Object.entries(orTasks).map(([task, m]) => {
                  const passedN = m.counts?.passed_cases ?? m.passed_cases ?? '—';
                  const totalN = m.counts?.total_cases ?? m.total_cases ?? '—';
                  return `<tr>
                  <td class="v8-mono">${esc(task)}</td>
                  <td><strong>${esc(passedN)} / ${esc(totalN)}</strong></td>
                  <td>${fmtMetric(m.precision)}</td>
                  <td>${fmtMetric(m.recall)}</td>
                  <td><strong>${fmtMetric(m.f1)}</strong></td>
                  <td>${fmtMetric(m.fpr)}</td>
                  <td>${fmtMetric(m.unverifiable_rate)}</td>
                  <td>${fmtMetric(m.human_review_rate)}</td>
                  <td>${fmtMetric(m.evidence_localization_accuracy)}</td>
                </tr>`;
                }).join('') || '<tr><td colspan="9">加载中…</td></tr>'}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <div class="v8-split">
        <section class="v8-card">
          <div class="v8-card-head"><h3>方向 B · 多模态 V2 分层指标</h3></div>
          <div class="v8-card-body">
            <div class="v8-table-wrap">
              <table class="v8-table">
                <thead><tr><th>评测维度</th><th>实测表现</th></tr></thead>
                <tbody>
                  <tr><td>图表结构识别（11 类图）</td><td><strong>${esc(mmTasks.chart_structure_recognition?.passed ?? '—')} / ${esc(mmTasks.chart_structure_recognition?.total ?? 14)}</strong> (${fmtMetric(mmTasks.chart_structure_recognition?.accuracy)})</td></tr>
                  <tr><td>数值反推 MAE（按 5 级溯源）</td><td>总 MAE <strong>${esc(mmTasks.numeric_recovery_mae?.mean_abs_relative_error_pct ?? '—')}%</strong> · pixel_estimated ${esc(mmTasks.numeric_recovery_mae?.mae_pct_by_provenance_tier?.pixel_estimated ?? '—')}%</td></tr>
                  <tr><td>5 级溯源不变量合规</td><td><strong>${esc(mmTasks.provenance_invariant_compliance?.violations_count ?? '—')} 违规</strong> (${fmtMetric(mmTasks.provenance_invariant_compliance?.compliance_rate)})</td></tr>
                  <tr><td>5 段联合推理（6 类冲突）</td><td>F1 <strong>${fmtMetric(mmTasks.joint_reasoning_conflict_detection?.f1)}</strong> · FPR ${fmtMetric(mmTasks.joint_reasoning_conflict_detection?.false_positive_rate)}</td></tr>
                  <tr><td>纯标准库 Portable PNG 降级</td><td><strong>${esc(mmTasks.portable_stdlib_degradation?.passed ?? '—')} / ${esc(mmTasks.portable_stdlib_degradation?.total ?? 3)}</strong> · 均耗时 ${esc(mmTasks.portable_stdlib_degradation?.avg_latency_ms ?? '—')} ms</td></tr>
                  <tr><td>安全拦截与诚实拒识</td><td>安全拦截 ${fmtMetric(mmTasks.security_and_honesty_gates?.security_blocked_rate)} · 诚实拒识 ${fmtMetric(mmTasks.security_and_honesty_gates?.honesty_rejection_rate)}</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section class="v8-card">
          <div class="v8-card-head"><h3>方向 C · 跨论文证据网络 V2 分层指标</h3></div>
          <div class="v8-card-body">
            <div class="v8-table-wrap">
              <table class="v8-table">
                <thead><tr><th>评测维度</th><th>实测表现</th></tr></thead>
                <tbody>
                  <tr><td>6 类冲突归因准确率</td><td><strong>${esc(cpTasks.conflict_classification?.exact_matches ?? '—')} / ${esc(cpTasks.conflict_classification?.total_cases ?? '—')}</strong> · True Conflict F1 ${fmtMetric(cpTasks.conflict_classification?.true_conflict_f1)}</td></tr>
                  <tr><td>非朴素差异假报错率</td><td><strong>${fmtMetric(cpTasks.non_naive_difference_separation?.false_error_rate)}</strong>（语境分离 ${fmtMetric(cpTasks.non_naive_difference_separation?.contextual_separation_accuracy)}）</td></tr>
                  <tr><td>7 信号独立性 &amp; 未确认诚实率</td><td>配对 ${fmtMetric(cpTasks.independence_analysis?.accuracy)} · 「独立性未确认」诚实率 <strong>${fmtMetric(cpTasks.independence_analysis?.independence_unconfirmed_honesty_rate)}</strong></td></tr>
                  <tr><td>同作者误判非独立率</td><td><strong>${fmtMetric(cpTasks.independence_analysis?.same_author_false_non_independence_rate)}</strong></td></tr>
                  <tr><td>荟萃重叠 / 跨版本漂移检出</td><td>荟萃 ${fmtMetric(cpTasks.meta_analysis_double_count_detection?.detection_rate)} · 版本漂移 ${fmtMetric(cpTasks.version_shift_detection?.detection_rate)}</td></tr>
                  <tr><td>8 层交互图查询通过率</td><td><strong>${esc(cpTasks.interactive_graph_query?.checks_passed ?? '—')} / ${esc(cpTasks.interactive_graph_query?.checks_total ?? '—')}</strong>（均耗时 ${esc(cpTasks.runtime?.avg_latency_ms ?? '—')} ms）</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </div>
    `;
  }

  function mountShell(root) {
    if (root.querySelector('.v8-shell')) return;
    const tabs = [
      {id: 'open_research', label: '开放科研溯源验证', icon: ICO.globe},
      {id: 'multimodal_v2', label: '多模态图表 V2 与联合推理', icon: ICO.chart},
      {id: 'evidence_network_v2', label: '跨论文证据网络 V2 图谱', icon: ICO.network},
      {id: 'benchmarks_v8', label: 'V8 独立分任务基准', icon: ICO.bench},
    ];
    root.innerHTML = `
      <div class="v8-shell">
        <header class="v8-hero">
          <div class="v8-hero-copy">
            <div class="v8-eyebrow">${ICO.shield} LunHeng V8.0 Next Generation · 开放科研与跨论文引擎</div>
            <h1 class="v8-hero-title">可信开放科研证据与多模态跨论文研究引擎</h1>
            <p class="v8-hero-sub">在完整保护 V7.0.0 封版能力之上，提供开放学术数据许可溯源、11 类科研图表五级溯源与五段联合推理、8 层跨论文证据网络（区分真实冲突与研究语境差异）及独立分层评测基准。</p>
          </div>
          <div class="v8-hero-badges">
            <span class="v8-pill tone-success">默认纯离线 · 0 静默外联</span>
            <span class="v8-pill tone-accent">V8 独立分层评测</span>
            <span class="v8-pill">V7.0.0 封版零篡改</span>
          </div>
        </header>

        <nav class="v8-subtabs" role="tablist" aria-label="V8 科研引擎模块">
          ${tabs.map(t => `<button type="button" role="tab" aria-selected="${v8State.activeSubtab === t.id}" class="v8-subtab ${v8State.activeSubtab === t.id ? 'active' : ''}" data-v8-subtab="${esc(t.id)}">${t.icon}<span>${esc(t.label)}</span></button>`).join('')}
        </nav>

        <div class="v8-panel-slot"></div>
      </div>
    `;
    bindDelegatedEvents(root);
  }

  function render() {
    const root = byId(ROOT_ID);
    if (!root) return;
    mountShell(root);

    // Update tab bar state in-place (zero DOM node destruction / zero click flicker)
    root.querySelectorAll('[data-v8-subtab]').forEach(btn => {
      const isAct = btn.dataset.v8Subtab === v8State.activeSubtab;
      btn.classList.toggle('active', isAct);
      btn.setAttribute('aria-selected', String(isAct));
    });

    const slot = root.querySelector('.v8-panel-slot');
    if (!slot) return;

    const focusedId = document.activeElement && slot.contains(document.activeElement) ? document.activeElement.id : '';
    let body = '';
    if (v8State.activeSubtab === 'open_research') body = renderOpenResearchTab();
    else if (v8State.activeSubtab === 'multimodal_v2') body = renderMultimodalV2Tab();
    else if (v8State.activeSubtab === 'evidence_network_v2') body = renderEvidenceNetworkV2Tab();
    else body = renderBenchmarksV8Tab();

    slot.innerHTML = body;
    if (focusedId) {
      const el = byId(focusedId);
      if (el && typeof el.focus === 'function') {
        try { el.focus({preventScroll: true}); } catch (_) {}
      }
    }
  }

  function bindDelegatedEvents(root) {
    if (root.dataset.v8Delegated === '1') return;
    root.dataset.v8Delegated = '1';

    root.addEventListener('click', ev => {
      const subBtn = ev.target.closest('[data-v8-subtab]');
      if (subBtn) {
        const next = subBtn.dataset.v8Subtab;
        if (!next || next === v8State.activeSubtab) return;
        v8State.activeSubtab = next;
        ensureSubtabLoaded(next);
        render();
        return;
      }
      const sampleBtn = ev.target.closest('[data-v8-sample-id]');
      if (sampleBtn) {
        v8State.orFetchId = sampleBtn.dataset.v8SampleId || '';
        runOpenResearchFetch();
        return;
      }
      const entityBtn = ev.target.closest('[data-v8-entity-filter]');
      if (entityBtn) {
        const et = entityBtn.dataset.v8EntityFilter;
        if (!et) return;
        const idx = v8State.netNodeTypes.indexOf(et);
        if (idx >= 0) v8State.netNodeTypes.splice(idx, 1);
        else v8State.netNodeTypes.push(et);
        v8State.netOffset = 0;
        loadEvidenceNetworkV2();
        return;
      }
      const graphNode = ev.target.closest('[data-v8-node-id]');
      if (graphNode) {
        v8State.netSelectedNodeId = graphNode.dataset.v8NodeId || '';
        loadEvidenceNetworkV2();
        return;
      }
      const suiteBtn = ev.target.closest('[data-v8-run-suite]');
      if (suiteBtn) {
        runV8Benchmark(suiteBtn.dataset.v8RunSuite || 'all');
        return;
      }
      const btn = ev.target.closest('button');
      if (!btn) return;
      if (btn.id === 'v8-or-fetch-btn') { runOpenResearchFetch(); return; }
      if (btn.id === 'v8-or-refresh-btn') { loadOpenResearchProvenance(); return; }
      if (btn.id === 'v8-mm-run-btn') { runMultimodalAnalyze(); return; }
      if (btn.id === 'v8-net-reload-btn' || btn.id === 'v8-net-trace-btn') { loadEvidenceNetworkV2(); return; }
      if (btn.id === 'v8-net-clear-filters') { v8State.netNodeTypes = []; v8State.netOffset = 0; loadEvidenceNetworkV2(); return; }
      if (btn.id === 'v8-net-prev') { v8State.netOffset = Math.max(0, v8State.netOffset - v8State.netLimit); loadEvidenceNetworkV2(); return; }
      if (btn.id === 'v8-net-next') { v8State.netOffset += v8State.netLimit; loadEvidenceNetworkV2(); return; }
    });

    root.addEventListener('input', ev => {
      if (ev.target.id === 'v8-or-id-input') v8State.orFetchId = ev.target.value;
    });

    root.addEventListener('change', ev => {
      const t = ev.target;
      if (t.id === 'v8-or-provider-sel') v8State.orFetchProvider = t.value;
      else if (t.id === 'v8-or-allow-net') v8State.orAllowNetwork = t.checked;
      else if (t.id === 'v8-or-filter-prov') { v8State.orProviderFilter = t.value; loadOpenResearchProvenance(); }
      else if (t.id === 'v8-or-filter-acc') { v8State.orAccessFilter = t.value; loadOpenResearchProvenance(); }
      else if (t.id === 'v8-mm-case-sel') v8State.mmSelectedCaseId = t.value;
      else if (t.id === 'v8-mm-portable') v8State.mmForcePortable = t.checked;
      else if (t.id === 'v8-mm-upload' && t.files?.[0]) handleFigureUpload(t.files[0]);
      else if (t.id === 'v8-net-preset-sel') {
        v8State.netPreset = t.value;
        v8State.netOffset = 0;
        v8State.netSelectedNodeId = '';
        v8State.netPathFrom = '';
        v8State.netPathTo = '';
        loadEvidenceNetworkV2();
      } else if (t.id === 'v8-net-conflict-only') {
        v8State.netConflictOnly = t.checked;
        v8State.netOffset = 0;
        loadEvidenceNetworkV2();
      } else if (t.id === 'v8-net-path-from') v8State.netPathFrom = t.value;
      else if (t.id === 'v8-net-path-to') v8State.netPathTo = t.value;
    });
  }

  function init() {
    const root = byId(ROOT_ID);
    if (!root || v8State.mounted) return;
    v8State.mounted = true;
    render();

    const observer = new MutationObserver(() => {
      if (!root.hidden) {
        ensureSubtabLoaded(v8State.activeSubtab);
      }
    });
    observer.observe(root, {attributes: true, attributeFilter: ['hidden']});

    if (!root.hidden) {
      ensureSubtabLoaded(v8State.activeSubtab);
    }
    window.lunhengV8 = {
      openSubtab: subtab => {
        v8State.activeSubtab = subtab;
        ensureSubtabLoaded(subtab);
        render();
      },
      state: v8State,
    };
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
