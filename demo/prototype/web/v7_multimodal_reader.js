'use strict';
(() => {
  const PANEL_ID = 'v7-multimodal-evidence-panel';
  const DOCK_BAR_ID = 'v7-reader-dock-bar';
  const DRAWER_ID = 'v7-multimodal-drawer';
  const BACKDROP_ID = 'v7-multimodal-backdrop';
  const ACTIVE_PROJECT_KEY = 'lunheng.v5.active_project_id';

  const API_FIGURES = '/api/v7/figures/analyze';
  const API_CROSS_PAPER = '/api/v7/cross-paper/verify';
  const API_ANNOTATIONS = '/api/v6/annotations';
  const API_CHECKLIST = '/api/projects/checklist';

  const FIXED_SOURCE_IDS = new Set([
    'manuscript',
    'experiment.reported_accuracy',
    'experiment.train_ids',
    'experiment.test_rows',
  ]);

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
    figure: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 15l3.5-4 3 3 2.5-3 3 4"/><circle cx="8.5" cy="8.5" r="1.3"/></svg>',
    layers: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l9 4.5-9 4.5-9-4.5L12 3z"/><path d="M3 12.5l9 4.5 9-4.5"/><path d="M3 17l9 4.5 9-4.5"/></svg>',
    upload: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V4m0 0l-4 4m4-4l4 4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>',
    alert: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3L2.5 20h19L12 3z"/><path d="M12 9v5m0 3.5v.5"/></svg>',
    locate: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/></svg>',
    ticket: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
    book: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 0 4 22V5.5z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20"/></svg>',
    close: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    refresh: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0 2 5.3"/><path d="M20 4v7h-7"/></svg>',
    hash: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9h14M5 15h14M10 4L8 20M16 4l-2 16"/></svg>',
  });

  const CONSISTENCY_META = Object.freeze({
    explicitly_consistent: {label: '明确一致', tone: 'tone-success'},
    consistent: {label: '明确一致', tone: 'tone-success'},
    likely_consistent: {label: '可能一致', tone: 'tone-info'},
    possibly_consistent: {label: '可能一致', tone: 'tone-info'},
    potential_conflict: {label: '存在潜在冲突', tone: 'tone-danger'},
    conflict: {label: '存在潜在冲突', tone: 'tone-danger'},
    insufficient_figure_info: {label: '图表信息不足', tone: 'tone-warning'},
    insufficient_info: {label: '图表信息不足', tone: 'tone-warning'},
    unreliable: {label: '无法可靠识别', tone: 'tone-warning'},
    unreliable_recognition: {label: '无法可靠识别', tone: 'tone-warning'},
  });

  const ACCESS_TIER_META = Object.freeze({
    open_fulltext: {label: '开放全文', tone: 'tone-success'},
    open_full_text: {label: '开放全文', tone: 'tone-success'},
    open_access_fulltext: {label: '开放全文', tone: 'tone-success'},
    user_authorized_fulltext: {label: '用户授权全文', tone: 'tone-accent'},
    user_authorized_full_text: {label: '用户授权全文', tone: 'tone-accent'},
    authorized_fulltext: {label: '用户授权全文', tone: 'tone-accent'},
    abstract_only: {label: '仅摘要', tone: 'tone-info'},
    metadata_only: {label: '仅元数据', tone: 'tone-warning'},
    restricted_access: {label: '访问受限', tone: 'tone-danger'},
    restricted: {label: '访问受限', tone: 'tone-danger'},
    access_restricted: {label: '访问受限', tone: 'tone-danger'},
  });

  const SUPPORT_VERDICT_META = Object.freeze({
    directly_supported: {label: '直接支持', tone: 'tone-success'},
    direct_support: {label: '直接支持', tone: 'tone-success'},
    partially_supported: {label: '部分支持', tone: 'tone-info'},
    partial_support: {label: '部分支持', tone: 'tone-info'},
    contextually_supported: {label: '条件支持', tone: 'tone-accent'},
    conditionally_supported: {label: '条件支持', tone: 'tone-accent'},
    conditional_support: {label: '条件支持', tone: 'tone-accent'},
    contradicted: {label: '存在冲突', tone: 'tone-danger'},
    conflicting: {label: '存在冲突', tone: 'tone-danger'},
    conflict: {label: '存在冲突', tone: 'tone-danger'},
    unverifiable: {label: '无法验证', tone: 'tone-warning'},
    cannot_verify: {label: '无法验证', tone: 'tone-warning'},
  });

  const CHART_TYPE_LABELS = Object.freeze({
    line_chart: '折线图',
    line: '折线图',
    bar_chart: '柱状图',
    bar: '柱状图',
    grouped_bar_chart: '分组柱状图',
    grouped_bar: '分组柱状图',
    scatter_plot: '散点图',
    scatter: '散点图',
    heatmap: '热力图',
    box_plot: '箱线图',
    boxplot: '箱线图',
    error_bar_chart: '误差棒图',
    roc: 'ROC / 曲线图',
    confusion_matrix: '混淆矩阵图',
    table_image: '表格图像',
    diagram: '结构示意图',
    multi_panel_chart: '多子图复合图',
    multi_panel: '多子图复合图',
    pie_chart: '饼图',
    unknown: '未知图表类型',
  });

  const mmState = {
    activeTab: 'figures', // 'figures' | 'cross_paper'
    drawerOpen: false,
    drawerTab: 'figures',

    // Figures state + request deduplication
    figuresData: null,
    figuresLoading: false,
    figuresError: '',
    figuresLastKey: '',
    figuresInFlightKey: '',
    figuresSeq: 0,
    selectedFixtureId: '',
    consistencyFilter: 'all',
    uploadedNotice: '',

    // Cross-paper state + request deduplication
    crossData: null,
    crossLoading: false,
    crossError: '',
    crossLastKey: '',
    crossInFlightKey: '',
    crossSeq: 0,
    allowNetwork: false,
    verdictFilter: 'all',
    accessFilter: 'all',

    // Created tickets tracking
    ticketedKeys: new Set(),
    debounceTimer: null,
    graphObserver: null,
  };

  function getAppState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function activeDocument() {
    const st = getAppState();
    return st.review?.input_snapshot || st.input || null;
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
    notify._t = setTimeout(() => { el.hidden = true; }, 3400);
  }

  function getActiveProjectId() {
    if (window.lunhengV6Workspace && typeof window.lunhengV6Workspace.getActiveProjectId === 'function') {
      const pid = window.lunhengV6Workspace.getActiveProjectId();
      if (pid) return pid;
    }
    if (window.lunhengProjectsHub && typeof window.lunhengProjectsHub.getActiveProject === 'function') {
      const proj = window.lunhengProjectsHub.getActiveProject();
      if (proj?.id) return proj.id;
    }
    try {
      return localStorage.getItem(ACTIVE_PROJECT_KEY) || '';
    } catch (_) {
      return '';
    }
  }

  function currentManuscriptKey() {
    const doc = activeDocument();
    if (!doc || !doc.manuscript) return '';
    const title = String(doc.manuscript.title || 'untitled').trim().slice(0, 120);
    const count = Array.isArray(doc.manuscript.paragraphs) ? doc.manuscript.paragraphs.length : 0;
    return `${title}#${count}`;
  }

  function computeDocKey() {
    const st = getAppState();
    const doc = activeDocument();
    if (!doc) return '';
    const head = st.review?.integrity?.chain_head || st.review?.input_hash || '';
    const title = doc.manuscript?.title || '';
    const pCount = Array.isArray(doc.manuscript?.paragraphs) ? doc.manuscript.paragraphs.length : 0;
    const rCount = Array.isArray(doc.references) ? doc.references.length : 0;
    return `${head}|${title}|${pCount}|${rCount}|${st.dirty ? '1' : '0'}`;
  }

  function safeImageDataUrl(url) {
    const raw = String(url || '').trim();
    if (!raw) return '';
    if (/^data:image\/(png|jpeg|jpg|webp|gif|svg\+xml)(;charset=[^;,]+)?(;base64)?,/i.test(raw)) {
      return raw;
    }
    return '';
  }

  function safeHttpsUrl(raw) {
    try {
      const u = new URL(String(raw || ''));
      return u.protocol === 'https:' ? u.href : '';
    } catch (_) {
      return '';
    }
  }

  function normalizeConsistencyKey(raw) {
    const s = String(raw || '').trim();
    if (CONSISTENCY_META[s]) return s;
    if (s === '明确一致') return 'explicitly_consistent';
    if (s === '可能一致') return 'likely_consistent';
    if (s === '存在潜在冲突') return 'potential_conflict';
    if (s === '图表信息不足') return 'insufficient_figure_info';
    if (s === '无法可靠识别') return 'unreliable';
    return 'insufficient_figure_info';
  }

  function normalizeAccessKey(raw) {
    const s = String(raw || '').trim().toLowerCase();
    if (s === 'open_fulltext' || s === 'open_full_text' || s === 'open_access_fulltext' || s === '开放全文') return 'open_fulltext';
    if (s === 'user_authorized_fulltext' || s === 'user_authorized_full_text' || s === 'authorized_fulltext' || s === '用户授权全文') return 'user_authorized_fulltext';
    if (s === 'abstract_only' || s === '仅摘要') return 'abstract_only';
    if (s === 'metadata_only' || s === '仅元数据') return 'metadata_only';
    if (s === 'restricted_access' || s === 'restricted' || s === 'access_restricted' || s === '访问受限') return 'restricted_access';
    return 'metadata_only';
  }

  function normalizeVerdictKey(raw) {
    const s = String(raw || '').trim().toLowerCase();
    if (s === 'directly_supported' || s === 'direct_support' || s === '直接支持') return 'directly_supported';
    if (s === 'partially_supported' || s === 'partial_support' || s === '部分支持') return 'partially_supported';
    if (s === 'contextually_supported' || s === 'conditionally_supported' || s === 'conditional_support' || s === '条件支持') return 'contextually_supported';
    if (s === 'contradicted' || s === 'conflicting' || s === 'conflict' || s === '存在冲突') return 'contradicted';
    if (s === 'unverifiable' || s === 'cannot_verify' || s === '无法验证') return 'unverifiable';
    return 'unverifiable';
  }

  function reducedMotion() {
    try {
      return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    } catch (_) {
      return false;
    }
  }

  async function postJson(url, payload) {
    const resp = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(payload),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = typeof data?.error === 'string'
        ? data.error
        : (typeof data?.detail === 'string' ? data.detail : `请求失败（HTTP ${resp.status}）`);
      const err = new Error(msg);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  /* =========================================================================
   * Bidirectional Navigation: Paragraph Jump & Conflict-to-Ticket Creation
   * ========================================================================= */
  function resolveParagraphTarget(paragraphId) {
    const pid = String(paragraphId || '').trim();
    if (!pid) return null;
    // 1. Honor explicit [data-paragraph-id] hook if present in source reading pane
    const attrSelector = `[data-paragraph-id="${CSS.escape ? CSS.escape(pid) : pid.replace(/"/g, '\\"')}"]`;
    const attrTarget = document.querySelector(`#source-content ${attrSelector}`)
      || document.querySelector(`#source-tab ${attrSelector}`)
      || document.querySelector(attrSelector);
    if (attrTarget && !attrTarget.closest(`#${PANEL_ID}, #${DRAWER_ID}`)) {
      return attrTarget;
    }
    // 2. Standard LunHeng source-block IDs
    const domId = typeof paragraphSourceId === 'function'
      ? paragraphSourceId(pid)
      : (FIXED_SOURCE_IDS.has(pid) ? `source-paragraph:${pid}` : `src-${pid}`);
    return byId(domId) || byId(`src-${pid}`) || byId(`source-paragraph:${pid}`) || byId(`source-reference:${pid}`);
  }

  function jumpToParagraph(paragraphId, opts = {}) {
    const pid = String(paragraphId || '').trim();
    if (!pid) {
      notify('未提供可定位的正文段落编号。');
      return false;
    }

    if (opts.closeDrawer !== false && mmState.drawerOpen) {
      setDrawerOpen(false);
    }

    // Ensure review/source tab is visible before locating
    const reviewTab = byId('review-tab');
    if (reviewTab && reviewTab.hidden) {
      if (typeof showTab === 'function') {
        showTab('review');
      } else if (window.lunhengApp && typeof window.lunhengApp.showTab === 'function') {
        window.lunhengApp.showTab('review');
      } else {
        document.querySelector('.sidebar .nav[data-tab="review"]')?.click();
      }
    }

    const doLocate = () => {
      const target = resolveParagraphTarget(pid);
      if (!target) {
        notify(`未在当前原稿中找到段落 §${pid}。`);
        return false;
      }
      // If target itself is a clickable [data-paragraph-id] trigger inside source, click it safely
      if (target.matches && target.matches('[data-paragraph-id]') && target.tagName === 'BUTTON') {
        target.click();
      }
      if (typeof focusFindingSource === 'function') {
        focusFindingSource(target);
      } else {
        target.scrollIntoView({behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center'});
        target.tabIndex = -1;
        target.focus({preventScroll: true});
      }
      target.classList.remove('v7-jump-flash');
      void target.offsetWidth;
      target.classList.add('v7-jump-flash');
      setTimeout(() => target.classList.remove('v7-jump-flash'), 1800);
      notify(`已定位至正文段落 §${pid}`);
      return true;
    };

    if (reviewTab && reviewTab.hidden) {
      setTimeout(doLocate, 80);
      return true;
    }
    return doLocate();
  }

  async function createConflictTicket(opts) {
    const key = String(opts.key || `${opts.paragraphId || 'P'}|${opts.title || ''}`);
    if (mmState.ticketedKeys.has(key)) {
      notify('该冲突已创建复核工单/批注，无需重复创建。');
      return;
    }
    const projectId = getActiveProjectId() || 'default';
    const paragraphId = String(opts.paragraphId || 'P1');
    const title = String(opts.title || 'V7 证据冲突待复核').slice(0, 140);
    const quoteText = String(opts.quote || '').slice(0, 320);
    const noteText = String(opts.note || title).slice(0, 1200);

    let createdVia = '';
    try {
      await postJson(API_ANNOTATIONS, {
        project_id: projectId,
        manuscript_key: currentManuscriptKey() || 'current_manuscript',
        paragraph_id: paragraphId,
        quote_text: quoteText,
        note_text: `[V7 冲突工单] ${title} — ${noteText}`,
        tag: 'doubt',
      });
      createdVia = '项目批注';
      window.lunhengV6ReaderMax?.refreshAnnotations?.(true);
    } catch (_) {
      // Fall through to checklist endpoint
    }

    if (projectId && projectId !== 'default') {
      try {
        await postJson(API_CHECKLIST, {
          action: 'add',
          project_id: projectId,
          title: `[V7] ${title}`,
          category: 'general',
          priority: 'high',
          notes: `定位：§${paragraphId}\n${noteText}`,
        });
        createdVia = createdVia ? `${createdVia} + 项目待办工单` : '项目待办工单';
      } catch (_) {
        // Ignore if checklist service unavailable
      }
    }

    if (!createdVia) {
      // Fallback: open inline annotation composer if available or record local session ticket state
      if (window.lunhengV6ReaderMax && typeof window.lunhengV6ReaderMax.openAnnotationComposer === 'function') {
        const target = resolveParagraphTarget(paragraphId);
        if (target?.id) {
          jumpToParagraph(paragraphId, {closeDrawer: true});
          window.lunhengV6ReaderMax.openAnnotationComposer(target.id, {quote: quoteText});
          notify(`已定位 §${paragraphId} 并打开批注工单编辑器。`);
          return;
        }
      }
      mmState.ticketedKeys.add(key);
      renderAll();
      notify(`已登记冲突工单草稿（§${paragraphId}）；选择科研项目后可持久化至项目空间。`);
      return;
    }

    mmState.ticketedKeys.add(key);
    renderAll();
    notify(`已从冲突创建工单（${createdVia} · §${paragraphId}）。`);
  }

  /* =========================================================================
   * API Requests with Strict Deduplication (inFlightKey / lastKey)
   * ========================================================================= */
  async function analyzeFigures(options = {}) {
    const {force = false, fixtureId = mmState.selectedFixtureId, uploadedFigure = null} = options;
    const doc = activeDocument();
    const st = getAppState();
    const docKey = computeDocKey();
    const reqKey = uploadedFigure
      ? `upload|${uploadedFigure.filename}|${Date.now()}`
      : `${docKey}|fx:${fixtureId || ''}`;

    if (!doc && !fixtureId && !uploadedFigure) {
      mmState.figuresData = null;
      mmState.figuresError = '';
      renderAll();
      return null;
    }

    if (!force && !uploadedFigure && (reqKey === mmState.figuresLastKey || reqKey === mmState.figuresInFlightKey)) {
      return mmState.figuresData;
    }

    const seq = ++mmState.figuresSeq;
    mmState.figuresInFlightKey = reqKey;
    mmState.figuresLoading = true;
    mmState.figuresError = '';
    renderAll();

    const payload = {
      document: doc || undefined,
      review: st.review || undefined,
    };
    if (fixtureId) payload.fixture_id = fixtureId;
    if (uploadedFigure) {
      payload.uploaded_figure = uploadedFigure;
      payload.uploaded_figures = [uploadedFigure];
      payload.image_data_url = uploadedFigure.data_url;
      payload.image_base64 = uploadedFigure.base64;
      payload.filename = uploadedFigure.filename;
      payload.media_type = uploadedFigure.media_type;
    }

    try {
      const data = await postJson(API_FIGURES, payload);
      if (seq !== mmState.figuresSeq) return mmState.figuresData;
      mmState.figuresData = data;
      mmState.figuresLastKey = reqKey;
      mmState.figuresError = '';
      if (uploadedFigure) {
        mmState.uploadedNotice = `已分析自定义上传图表：${uploadedFigure.filename}`;
        notify(`已完成自定义图表解析：${uploadedFigure.filename}`);
      }
      return data;
    } catch (err) {
      if (seq !== mmState.figuresSeq) return null;
      mmState.figuresError = err.status === 404
        ? '多模态图表分析接口尚未启用（POST /api/v7/figures/analyze）。'
        : `图表分析失败：${err.message}`;
      return null;
    } finally {
      if (seq === mmState.figuresSeq) {
        mmState.figuresLoading = false;
        mmState.figuresInFlightKey = '';
        renderAll();
      }
    }
  }

  async function verifyCrossPaper(options = {}) {
    const {force = false} = options;
    const doc = activeDocument();
    const docKey = computeDocKey();
    const reqKey = `${docKey}|net:${mmState.allowNetwork ? '1' : '0'}`;

    if (!doc) {
      mmState.crossData = null;
      mmState.crossError = '';
      renderAll();
      return null;
    }

    if (!force && (reqKey === mmState.crossLastKey || reqKey === mmState.crossInFlightKey)) {
      return mmState.crossData;
    }

    const seq = ++mmState.crossSeq;
    mmState.crossInFlightKey = reqKey;
    mmState.crossLoading = true;
    mmState.crossError = '';
    renderAll();

    try {
      const data = await postJson(API_CROSS_PAPER, {
        document: doc,
        allow_network: Boolean(mmState.allowNetwork),
      });
      if (seq !== mmState.crossSeq) return mmState.crossData;
      mmState.crossData = data;
      mmState.crossLastKey = reqKey;
      mmState.crossError = '';
      return data;
    } catch (err) {
      if (seq !== mmState.crossSeq) return null;
      mmState.crossError = err.status === 404
        ? '跨论文全文核验接口尚未启用（POST /api/v7/cross-paper/verify）。'
        : `跨论文核验失败：${err.message}`;
      return null;
    } finally {
      if (seq === mmState.crossSeq) {
        mmState.crossLoading = false;
        mmState.crossInFlightKey = '';
        renderAll();
      }
    }
  }

  function handleFigureUpload(file) {
    if (!file) return;
    const validMime = /^image\/(png|jpeg|jpg|svg\+xml)$/i.test(file.type)
      || /\.(png|jpe?g|svg)$/i.test(file.name);
    if (!validMime) {
      notify('仅支持上传 PNG、JPG 或 SVG 格式图表文件。');
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      notify('上传图表文件过大（上限 8 MiB）。');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || '');
      if (!safeImageDataUrl(dataUrl)) {
        notify('图表文件编码格式无效，已中止解析。');
        return;
      }
      const commaIdx = dataUrl.indexOf(',');
      const base64 = commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : '';
      void analyzeFigures({
        force: true,
        uploadedFigure: {
          filename: file.name,
          media_type: file.type || (file.name.toLowerCase().endsWith('.svg') ? 'image/svg+xml' : 'image/png'),
          size_bytes: file.size,
          data_url: dataUrl,
          base64,
        },
      });
    };
    reader.onerror = () => notify('读取本地图表文件失败，请重试。');
    reader.readAsDataURL(file);
  }

  /* =========================================================================
   * Normalizers (Resilient to Parallel Backend Field Variants)
   * ========================================================================= */
  function extractFiguresList(data) {
    if (!data || typeof data !== 'object') return [];
    const list = data.figures || data.analyzed_figures || data.items || [];
    return Array.isArray(list) ? list : [];
  }

  function extractConsistencyList(data) {
    if (!data || typeof data !== 'object') return [];
    const list = data.consistency_checks || data.figure_claim_consistency || data.claim_checks || data.consistency || [];
    return Array.isArray(list) ? list : [];
  }

  function extractCrossPaperClaims(data) {
    if (!data || typeof data !== 'object') return [];
    const list = data.verifications || data.citation_claims || data.claims || data.results || [];
    return Array.isArray(list) ? list : [];
  }

  function extractClusterAlerts(data) {
    if (!data || typeof data !== 'object') return [];
    const clusters = [];
    const rawDisagree = data.literature_disagreements?.unresolved_disagreements
      || data.disagreements
      || data.multi_paper_disagreements
      || [];
    if (Array.isArray(rawDisagree)) {
      rawDisagree.forEach(item => {
        const refIds = [
          ...(item.supporting_sources || []).map(s => `${s.reference_id}(支持)`),
          ...(item.contradicting_sources || []).map(s => `${s.reference_id}(反驳)`),
          ...(item.conditional_sources || []).map(s => `${s.reference_id}(条件支持)`),
        ];
        clusters.push({
          kind: 'disagreement',
          title: item.topic_label ? `多文献分歧：${item.topic_label}` : (item.title || '多篇被引文献结论存在分歧'),
          reason: item.epistemic_notice || item.reason || item.summary || '',
          papers: refIds.length ? refIds : (item.paper_ids || item.references || item.papers || []),
        });
      });
    }
    const rawDeriv = data.independent_source_analysis?.non_independent_clusters
      || data.non_independent_clusters
      || data.same_team_clusters
      || data.derivative_clusters
      || data.cluster_alerts
      || [];
    if (Array.isArray(rawDeriv)) {
      rawDeriv.forEach(item => {
        const refIds = item.reference_ids || item.paper_ids || item.references || item.papers || [];
        clusters.push({
          kind: item.kind || 'same_team_derivative',
          title: item.title || `非独立同团队衍生文献簇 (${refIds.length || item.member_count || 2} 篇)`,
          reason: item.reason || item.warning || item.summary || item.detail || '',
          papers: refIds,
        });
      });
    }
    return clusters;
  }

  /* =========================================================================
   * Render Helpers: Multimodal Figures View
   * ========================================================================= */
  function normalizeFigureAxis(fig, axisKey) {
    const direct = axisKey === 'x' ? (fig.x_axis || fig.xAxis) : (fig.y_axis || fig.yAxis);
    const axes = fig.axes && typeof fig.axes === 'object' ? fig.axes : {};
    const nestedRaw = axes[axisKey] || axes[`${axisKey}_axis`] || {};
    const nested = nestedRaw && typeof nestedRaw === 'object' ? nestedRaw : {};
    const calibratedRaw = axisKey === 'x'
      ? (fig.x_axis_calibrated ?? axes.x_calibrated)
      : (fig.y_axis_calibrated ?? axes.y_calibrated);
    if (typeof direct === 'string') {
      return {label: direct, unit: '', ticks: [], calibrated: null};
    }
    if (direct && typeof direct === 'object') {
      return {
        label: direct.label || direct.title || '',
        unit: direct.unit || '',
        ticks: Array.isArray(direct.ticks) ? direct.ticks : [],
        calibrated: calibratedRaw === undefined ? null : Boolean(calibratedRaw),
      };
    }
    return {
      label: axes[`${axisKey}_label`] || axes[`${axisKey}_title`] || nested.label || nested.title || '',
      unit: axes[`${axisKey}_unit`] || nested.unit || '',
      ticks: Array.isArray(axes[`${axisKey}_ticks`])
        ? axes[`${axisKey}_ticks`]
        : (Array.isArray(nested.ticks) ? nested.ticks : []),
      calibrated: calibratedRaw === undefined ? null : Boolean(calibratedRaw),
    };
  }

  function formatFigureAxis(axis) {
    if (!axis) return '';
    if (typeof axis === 'string') return axis;
    const label = axis.label || axis.title || '';
    const unit = axis.unit ? `(${axis.unit})` : '';
    return [label, unit].filter(Boolean).join(' ');
  }

  function extractFigureLegends(fig) {
    const raw = fig.legend_series || fig.legends || fig.legend || fig.series || [];
    if (!Array.isArray(raw)) return [];
    return raw.filter(Boolean).map(item => (
      typeof item === 'string' ? {label: item} : item
    ));
  }

  function extractFigureRows(fig) {
    const direct = fig.extracted_values ?? fig.data_points ?? fig.series_values;
    if (Array.isArray(direct) && direct.length) return direct;
    const seriesList = Array.isArray(fig.data_series)
      ? fig.data_series
      : (Array.isArray(fig.series) ? fig.series : []);
    const rows = [];
    seriesList.forEach((series, seriesIndex) => {
      if (!series || typeof series !== 'object') return;
      const seriesName = series.series_name || series.name || series.label || series.series_id || `Series ${seriesIndex + 1}`;
      const points = Array.isArray(series.points)
        ? series.points
        : (Array.isArray(series.values) ? series.values : (Array.isArray(series.data) ? series.data : []));
      points.forEach((point, pointIndex) => {
        if (typeof point === 'number') {
          rows.push({
            series: seriesName,
            x_label: `#${pointIndex + 1}`,
            value: point,
            unit: series.unit || '',
            provenance: series.value_provenance || fig.value_provenance || 'image_estimated_value',
            error_band: series.estimation_error_bound ?? fig.default_error_band ?? '',
          });
          return;
        }
        if (!point || typeof point !== 'object') return;
        rows.push({
          series: seriesName,
          x_label: point.x_label ?? point.x_value ?? point.x ?? `#${pointIndex + 1}`,
          value: point.y_value ?? point.value ?? point.y ?? point.reported_value,
          unit: point.unit || series.unit || '',
          provenance: point.value_provenance || series.value_provenance || fig.value_provenance || 'image_estimated_value',
          error_band: point.estimation_error_bound ?? point.error_band ?? point.uncertainty ?? point.tolerance ?? series.estimation_error_bound ?? fig.default_error_band ?? '',
        });
      });
    });
    return rows;
  }

  function isRawProvenance(value) {
    const raw = String(value || '').toLowerCase();
    return raw.includes('raw') || raw.includes('csv') || raw.includes('table') || raw === '原始数据';
  }

  function figureHasRawData(fig, rows = extractFigureRows(fig)) {
    return rows.some(pt => isRawProvenance(pt.provenance || pt.source_type || pt.data_source || pt.value_provenance));
  }

  function renderExtractedValues(fig) {
    const rows = extractFigureRows(fig);
    if (!Array.isArray(rows) || !rows.length) {
      return '<p class="v7-sub">当前图表未提取到结构化数值点。</p>';
    }
    const uncalibratedY = (fig.axes && fig.axes.y_calibrated === false) || fig.y_axis_calibrated === false;
    return `
      <div class="v7-table-wrap">
        <table class="v7-table">
          <thead>
            <tr>
              <th>系列 / X 位置</th>
              <th>提取数值</th>
              <th>来源与误差边界</th>
            </tr>
          </thead>
          <tbody>
            ${rows.slice(0, 24).map(pt => {
              const seriesLabel = pt.series || pt.label || pt.name || '数据点';
              const xLabel = pt.x_label ?? pt.x_value ?? pt.x ?? '';
              const rawValue = pt.value ?? pt.y ?? pt.y_value ?? pt.reported_value;
              const numericValue = typeof rawValue === 'number' && Number.isFinite(rawValue)
                ? rawValue.toFixed(4)
                : rawValue;
              const approxPrefix = uncalibratedY && typeof rawValue === 'number' ? '≈ ' : '';
              const val = rawValue === undefined || rawValue === null || rawValue === '' ? '—' : `${approxPrefix}${numericValue}`;
              const unit = pt.unit ? ` ${pt.unit}` : '';
              const prov = pt.provenance || pt.source_type || pt.data_source || pt.value_provenance || fig.value_provenance || 'image_estimated_value';
              const isRaw = isRawProvenance(prov);
              const errBand = pt.error_band ?? pt.uncertainty ?? pt.tolerance ?? pt.estimation_error_bound ?? fig.default_error_band ?? '';
              const errText = errBand !== '' && errBand !== null && errBand !== undefined ? ` ± ${errBand}` : '';
              const provBadge = isRaw
                ? '<span class="v7-badge tone-success">原始数据</span>'
                : `<span class="v7-badge tone-warning">图像估算值${esc(errText)}${uncalibratedY ? ' · 归一化未校准' : ''}</span>`;
              return `
                <tr>
                  <td>
                    <strong>${esc(seriesLabel)}</strong>
                    ${xLabel !== '' && xLabel !== null && xLabel !== undefined ? `<div class="v7-sub">X：${esc(xLabel)}</div>` : ''}
                  </td>
                  <td class="v7-mono">${esc(val)}${esc(unit)}</td>
                  <td>${provBadge}</td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderFigureCard(fig, idx) {
    const figId = fig.figure_id || fig.id || `FIG-${idx + 1}`;
    const title = fig.caption || fig.title || fig.label || `图表 ${figId}`;
    const status = String(fig.recognition_status || fig.status || (fig.reliable === false ? 'unreliable' : 'reliable')).toLowerCase();
    const isUnreliable = status === 'unreliable' || status === 'failed' || fig.reliable === false;
    const chartType = String(fig.chart_type || fig.type || 'unknown').toLowerCase();
    const chartLabel = CHART_TYPE_LABELS[chartType] || fig.chart_type_label || fig.chart_type || '未分类图表';
    const previewUrl = safeImageDataUrl(fig.preview_data_url || fig.data_url || fig.thumbnail_data_url);
    const xAxis = normalizeFigureAxis(fig, 'x');
    const yAxis = normalizeFigureAxis(fig, 'y');
    const xLabel = formatFigureAxis(xAxis);
    const yLabel = formatFigureAxis(yAxis);
    const legends = extractFigureLegends(fig);
    const rows = extractFigureRows(fig);
    const seriesCount = Array.isArray(fig.data_series) ? fig.data_series.length : legends.length;
    const hasRawData = figureHasRawData(fig, rows);
    const uncalibratedY = yAxis.calibrated === false || fig.axes?.y_calibrated === false;
    const calibrationNotice = !isUnreliable && uncalibratedY && rows.length
      ? `<div class="v7-banner tone-warning" role="note">
          ${ICO.alert}
          <div>
            <strong>纵轴刻度尚未校准</strong>
            <div>当前仅按像素几何识别图表结构与相对趋势；提取值标记为归一化相对位置，不代表论文原始量纲值，请对照原图或原始数据复核。</div>
          </div>
        </div>`
      : '';
    const reasons = Array.isArray(fig.unreliable_reasons || fig.warnings) ? (fig.unreliable_reasons || fig.warnings) : [];
    const paraRef = fig.paragraph_id || fig.caption_paragraph_id || '';

    return `
      <article class="v7-card" data-v7-fig-id="${esc(figId)}">
        <div class="v7-card-head">
          <div>
            <h3 class="v7-card-title">${esc(figId)} · ${esc(title)}</h3>
          </div>
          <div class="v7-badge-row">
            <span class="v7-badge tone-agent">${esc(chartLabel)}</span>
            <span class="v7-badge ${isUnreliable ? 'tone-danger' : 'tone-success'}">
              ${isUnreliable ? '无法可靠识别' : '结构已识别'}
            </span>
          </div>
        </div>

        ${previewUrl ? `
          <div class="v7-fig-thumb-wrap">
            <img class="v7-fig-thumb" src="${esc(previewUrl)}" alt="${esc(title)} 缩略图预览" loading="lazy">
          </div>
        ` : ''}

        ${isUnreliable ? `
          <div class="v7-banner tone-danger" role="alert">
            ${ICO.alert}
            <div>
              <strong>图表结构无法可靠识别，需要人工检查</strong>
              <div>${esc(fig.unreliable_reason || reasons.join('；') || '当前图表存在分辨率不足、复合多面板或视觉遮挡，提取数值不作为自动判定依据，请对照原稿图表人工核验。')}</div>
            </div>
          </div>
        ` : ''}

        ${calibrationNotice}

        <div class="v7-meta-kv">
          <div class="v7-meta-item">
            <span>横轴与单位 (X)</span>
            <strong>${esc(xLabel || '未检出')}</strong>
          </div>
          <div class="v7-meta-item">
            <span>纵轴与单位 (Y)</span>
            <strong>${esc(yLabel || '未检出')}</strong>
          </div>
          <div class="v7-meta-item">
            <span>图例系列 (${legends.length})</span>
            <strong>${legends.length ? esc(legends.map(l => (typeof l === 'string' ? l : (l.name || l.label || l.title || ''))).filter(Boolean).join(' / ') || '已识别图例') : '无显式图例'}</strong>
          </div>
        </div>

        <details class="v7-details" ${isUnreliable ? '' : 'open'}>
          <summary>
            <span>提取数值与来源标识（${rows.length} 项${seriesCount ? ` · ${seriesCount} 条系列` : ''}）</span>
            <span class="v7-badge ${hasRawData ? 'tone-success' : 'tone-warning'}">
              ${hasRawData ? '含原始数据' : '图像估算值 ± 误差带'}
            </span>
          </summary>
          <div class="v7-details-body">
            ${renderExtractedValues(fig)}
          </div>
        </details>

        ${paraRef ? `
          <div class="v7-actions">
            <button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" data-v7-jump-para="${esc(paraRef)}">
              ${ICO.locate} 定位正文段落 §${esc(paraRef)}
            </button>
          </div>
        ` : ''}
      </article>
    `;
  }

  function renderFiguresSection(compact = false) {
    const data = mmState.figuresData;
    const figures = extractFiguresList(data);
    const checks = extractConsistencyList(data);
    const fixtures = Array.isArray(data?.available_fixtures) ? data.available_fixtures : [];

    const unreliableCount = figures.filter(f => {
      const st = String(f.recognition_status || f.status || '').toLowerCase();
      return st === 'unreliable' || st === 'failed' || f.reliable === false;
    }).length;
    const conflictCount = checks.filter(c => normalizeConsistencyKey(c.verdict || c.status) === 'potential_conflict').length;

    const filteredChecks = mmState.consistencyFilter === 'all'
      ? checks
      : checks.filter(c => normalizeConsistencyKey(c.verdict || c.status) === mmState.consistencyFilter);

    const filterDefs = [
      {key: 'all', label: `全部 (${checks.length})`},
      {key: 'explicitly_consistent', label: '明确一致'},
      {key: 'likely_consistent', label: '可能一致'},
      {key: 'potential_conflict', label: '存在潜在冲突'},
      {key: 'insufficient_figure_info', label: '图表信息不足'},
      {key: 'unreliable', label: '无法可靠识别'},
    ];

    const controlsHtml = `
      <div class="v7-toolbar">
        <div class="v7-filter-group">
          <label class="v7-btn v7-btn-sm v7-file-btn">
            ${ICO.upload} 上传自定义图表 (PNG/JPG/SVG)
            <input type="file" accept="image/png,image/jpeg,image/svg+xml,.png,.jpg,.jpeg,.svg" data-v7-upload-figure>
          </label>
          ${fixtures.length ? `
            <select class="v7-select" style="width:auto;min-height:28px;" aria-label="选择图表评测样例" data-v7-fixture-select>
              <option value="">当前稿件图表</option>
              ${fixtures.map(fx => {
                const id = typeof fx === 'string' ? fx : fx.id;
                const label = typeof fx === 'string' ? fx : (fx.name || fx.title || fx.id);
                return `<option value="${esc(id)}" ${mmState.selectedFixtureId === id ? 'selected' : ''}>${esc(label)}</option>`;
              }).join('')}
            </select>
          ` : ''}
        </div>
        <div class="v7-actions">
          <button type="button" class="v7-btn v7-btn-sm" data-v7-run-figures ${mmState.figuresLoading ? 'disabled' : ''}>
            ${ICO.refresh} ${mmState.figuresLoading ? '解析中…' : '分析当前稿件图表'}
          </button>
        </div>
      </div>
    `;

    if (mmState.figuresError) {
      return `
        ${controlsHtml}
        <div class="v7-banner tone-warning" role="status">
          ${ICO.alert}
          <div><strong>图表解析提示</strong><div>${esc(mmState.figuresError)}</div></div>
        </div>
      `;
    }

    if (mmState.figuresLoading && !data) {
      return `${controlsHtml}<div class="v7-empty"><strong>正在执行多模态图表结构解析与正文一致核查…</strong>请稍候，图像提取数值将自动标注误差带来源。</div>`;
    }

    if (!data) {
      return `${controlsHtml}<div class="v7-empty"><strong>尚未执行多模态图表核查</strong>点击“分析当前稿件图表”或上传自定义 PNG/JPG/SVG 图表，自动提取坐标轴、图例与数值并核对正文主张。</div>`;
    }

    return `
      ${controlsHtml}
      ${mmState.uploadedNotice ? `<div class="v7-banner tone-accent">${ICO.figure}<div>${esc(mmState.uploadedNotice)}</div></div>` : ''}
      <div class="v7-kpi-grid">
        <div class="v7-kpi">
          <span class="v7-kpi-label">解析图表数</span>
          <span class="v7-kpi-val">${figures.length}</span>
          <span class="v7-kpi-note">可靠结构 ${Math.max(0, figures.length - unreliableCount)} 幅</span>
        </div>
        <div class="v7-kpi ${unreliableCount ? 'tone-warning' : ''}">
          <span class="v7-kpi-label">无法可靠识别</span>
          <span class="v7-kpi-val">${unreliableCount}</span>
          <span class="v7-kpi-note">强制人工检查警告</span>
        </div>
        <div class="v7-kpi">
          <span class="v7-kpi-label">图表-主张核对</span>
          <span class="v7-kpi-val">${checks.length}</span>
          <span class="v7-kpi-note">双向段落锚定</span>
        </div>
        <div class="v7-kpi ${conflictCount ? 'tone-danger' : 'tone-success'}">
          <span class="v7-kpi-label">存在潜在冲突</span>
          <span class="v7-kpi-val">${conflictCount}</span>
          <span class="v7-kpi-note">支持一键建工单</span>
        </div>
      </div>

      ${figures.length
        ? `<div class="${compact ? 'v7-memory-list' : 'v7-fig-grid'}">${figures.map((f, i) => renderFigureCard(f, i)).join('')}</div>`
        : '<div class="v7-empty"><strong>当前稿件未检出可解析图表</strong>可点击上方“上传自定义图表”直接测试 PNG/JPG/SVG 识别与误差带核查。</div>'}

      <div class="v7-card">
        <div class="v7-card-head">
          <div>
            <h3 class="v7-card-title">图表-正文主张一致性核查表</h3>
            <p class="v7-sub">区分明确一致、可能一致、存在潜在冲突、图表信息不足与无法可靠识别五类结论。</p>
          </div>
          <div class="v7-filter-group" role="group" aria-label="按图表一致性结论筛选">
            ${filterDefs.map(f => `
              <button type="button" class="v7-seg-btn ${mmState.consistencyFilter === f.key ? 'is-active' : ''}"
                      data-v7-consistency-filter="${esc(f.key)}">${esc(f.label)}</button>
            `).join('')}
          </div>
        </div>
        ${filteredChecks.length ? `
          <div class="v7-table-wrap">
            <table class="v7-table">
              <thead>
                <tr>
                  <th>图表 / 段落</th>
                  <th>正文主张与图值对照</th>
                  <th>核查结论</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                ${filteredChecks.map((item, idx) => {
                  const vKey = normalizeConsistencyKey(item.verdict || item.status);
                  const meta = CONSISTENCY_META[vKey] || CONSISTENCY_META.insufficient_figure_info;
                  const paraId = item.paragraph_id || item.claim_paragraph_id || '';
                  const figId = item.figure_id || item.figure_ref || '图表';
                  const tKey = `fig|${figId}|${paraId}|${idx}`;
                  const isTicketed = mmState.ticketedKeys.has(tKey);
                  const isConflict = vKey === 'potential_conflict' || vKey === 'unreliable';
                  return `
                    <tr>
                      <td>
                        <div class="v7-mono"><strong>${esc(figId)}</strong></div>
                        ${paraId ? `<div class="v7-sub">§${esc(paraId)}</div>` : ''}
                      </td>
                      <td>
                        <div>${esc(item.claim_text || item.claim || item.summary || '未提供正文主张摘录')}</div>
                        ${item.figure_evidence || item.explanation || item.reason ? `
                          <div class="v7-sub" style="margin-top:4px;">依据：${esc(item.figure_evidence || item.explanation || item.reason)}</div>
                        ` : ''}
                      </td>
                      <td>
                        <span class="v7-badge ${meta.tone}">${esc(meta.label)}</span>
                        ${item.value_provenance ? `<div class="v7-sub" style="margin-top:4px;">${esc(item.value_provenance === 'raw_data' ? '原始数据' : '图像估算值 ± 误差带')}</div>` : ''}
                      </td>
                      <td>
                        <div class="v7-actions">
                          ${paraId ? `
                            <button type="button" class="v7-btn v7-btn-sm v7-btn-subtle"
                                    data-v7-jump-para="${esc(paraId)}">
                              ${ICO.locate} 定位正文段落
                            </button>
                          ` : ''}
                          <button type="button" class="v7-btn v7-btn-sm ${isConflict ? 'v7-btn-primary' : 'v7-btn-subtle'}"
                                  data-v7-create-ticket="${esc(tKey)}"
                                  data-v7-ticket-para="${esc(paraId || 'P1')}"
                                  data-v7-ticket-title="${esc(`图表 ${figId} 与正文主张：${meta.label}`)}"
                                  data-v7-ticket-quote="${esc(item.claim_text || item.claim || '')}"
                                  data-v7-ticket-note="${esc(item.explanation || item.reason || item.figure_evidence || meta.label)}"
                                  ${isTicketed ? 'disabled' : ''}>
                            ${ICO.ticket} ${isTicketed ? '已建工单' : '从冲突建工单'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  `;
                }).join('')}
              </tbody>
            </table>
          </div>
        ` : '<div class="v7-empty">当前筛选条件下暂无图表-主张核对记录。</div>'}
      </div>
    `;
  }

  /* =========================================================================
   * Render Helpers: Cross-Paper Evidence Investigation View
   * ========================================================================= */
  function renderStudyDiff(item) {
    const scc = item.study_condition_comparison || null;
    if (scc && (scc.claim_conditions || scc.cited_conditions || scc.scope_notice)) {
      const claimC = scc.claim_conditions || {};
      const citedC = scc.cited_conditions || {};
      const misSet = new Set(Array.isArray(scc.mismatched_dimensions) ? scc.mismatched_dimensions : []);
      const dimRows = [
        {key: 'study_population', label: '研究对象'},
        {key: 'sample_size', label: '样本量'},
        {key: 'experimental_condition', label: '实验条件'},
        {key: 'methodology', label: '方法'},
      ];
      const fmtCond = v => (Array.isArray(v) ? v.join('、') : (v !== null && v !== undefined && v !== '' ? String(v) : '—'));
      return `
        ${scc.scope_overgeneralization || scc.scope_notice ? `
          <div class="v7-banner tone-danger">
            ${ICO.alert}
            <div>
              <strong>范围扩大警示</strong>
              <div>${esc(scc.scope_notice || '原文证据仅支持特定研究条件，当前表述可能存在适用范围扩大。')}</div>
            </div>
          </div>
        ` : ''}
        <div class="v7-table-wrap">
          <table class="v7-table">
            <thead>
              <tr>
                <th>对照维度</th>
                <th>本文主张条件</th>
                <th>被引文献条件</th>
                <th>差异与边界评估</th>
              </tr>
            </thead>
            <tbody>
              ${dimRows.map(r => {
                const isMis = misSet.has(r.key);
                const cVal = fmtCond(claimC[r.key]);
                const sVal = fmtCond(citedC[r.key]);
                return `
                  <tr>
                    <td><strong>${esc(r.label)}</strong></td>
                    <td>${esc(cVal)}</td>
                    <td>${esc(sVal)}</td>
                    <td><span class="v7-badge ${isMis ? 'tone-danger' : 'tone-success'}">${isMis ? '存在条件差异' : (cVal === '—' && sVal === '—' ? '未显式提及' : '条件匹配')}</span></td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      `;
    }

    const diff = item.study_condition_diff || item.condition_comparison || item.study_diff || {};
    const rows = [
      {label: '研究对象', key: 'subjects', alt: ['population', 'study_object', 'target', 'domain']},
      {label: '样本量', key: 'sample_size', alt: ['n', 'samples', 'cohort_size']},
      {label: '实验条件', key: 'experimental_conditions', alt: ['conditions', 'setting', 'protocol']},
      {label: '方法', key: 'methods', alt: ['method', 'methodology', 'design']},
      {label: '范围扩大警示', key: 'scope_expansion_warning', alt: ['scope_warning', 'overgeneralization', 'scope_diff']},
    ];
    const hasAny = rows.some(r => {
      if (diff[r.key]) return true;
      return r.alt.some(k => diff[k]);
    }) || item.scope_expansion_warning;

    if (!hasAny) {
      return '<p class="v7-sub">当前引文访问层级下暂未提取到完整研究条件对比字段。</p>';
    }

    return `
      <div class="v7-table-wrap">
        <table class="v7-table">
          <thead>
            <tr>
              <th>对照维度</th>
              <th>本文主张语境</th>
              <th>被引文献研究条件</th>
              <th>差异与边界评估</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map(r => {
              let entry = diff[r.key];
              if (entry === undefined) {
                for (const altKey of r.alt) {
                  if (diff[altKey] !== undefined) {
                    entry = diff[altKey];
                    break;
                  }
                }
              }
              if (entry === undefined && r.key === 'scope_expansion_warning' && item.scope_expansion_warning) {
                entry = item.scope_expansion_warning;
              }
              if (entry === undefined || entry === null || entry === '') {
                return `<tr><td><strong>${esc(r.label)}</strong></td><td class="v7-sub">—</td><td class="v7-sub">—</td><td class="v7-sub">未检出显式记录</td></tr>`;
              }
              if (typeof entry === 'string') {
                const isWarn = r.key === 'scope_expansion_warning';
                return `
                  <tr>
                    <td><strong>${esc(r.label)}</strong></td>
                    <td colspan="2">${esc(entry)}</td>
                    <td>${isWarn ? '<span class="v7-badge tone-danger">范围扩大警示</span>' : '<span class="v7-badge">已比对</span>'}</td>
                  </tr>
                `;
              }
              const citing = entry.citing || entry.manuscript || entry.current || '—';
              const cited = entry.cited || entry.source || entry.reference || '—';
              const statusText = entry.note || entry.diff || entry.warning || entry.status || (entry.mismatch ? '存在条件差异' : '基本一致');
              const tone = (r.key === 'scope_expansion_warning' || entry.mismatch || entry.warning) ? 'tone-danger' : 'tone-success';
              return `
                <tr>
                  <td><strong>${esc(r.label)}</strong></td>
                  <td>${esc(citing)}</td>
                  <td>${esc(cited)}</td>
                  <td><span class="v7-badge ${tone}">${esc(statusText)}</span></td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderCrossPaperSection() {
    const data = mmState.crossData;
    const claims = extractCrossPaperClaims(data);
    const clusters = extractClusterAlerts(data);

    const toolbarHtml = `
      <div class="v7-toolbar">
        <label class="v7-check-label">
          <input type="checkbox" data-v7-allow-network ${mmState.allowNetwork ? 'checked' : ''}>
          <span>允许访问开放获取全文 (PMC/arXiv)</span>
        </label>
        <div class="v7-actions">
          <span class="v7-badge ${mmState.allowNetwork ? 'tone-agent' : 'tone-accent'}">
            ${mmState.allowNetwork ? '已授权开放获取查询 (PMC/arXiv)' : '离线本地核验模式'}
          </span>
          <button type="button" class="v7-btn v7-btn-sm v7-btn-primary" data-v7-run-xpaper ${mmState.crossLoading ? 'disabled' : ''}>
            ${ICO.refresh} ${mmState.crossLoading ? '核验中…' : '运行跨论文引文核验'}
          </button>
        </div>
      </div>
    `;

    if (mmState.crossError) {
      return `
        ${toolbarHtml}
        <div class="v7-banner tone-warning" role="status">
          ${ICO.alert}
          <div><strong>跨论文核验提示</strong><div>${esc(mmState.crossError)}</div></div>
        </div>
      `;
    }

    if (mmState.crossLoading && !data) {
      return `${toolbarHtml}<div class="v7-empty"><strong>正在比对本文引文主张与被引文献证据层级…</strong>将明确区分开放全文、用户授权全文、仅摘要、仅元数据与访问受限边界。</div>`;
    }

    if (!data) {
      return `${toolbarHtml}<div class="v7-empty"><strong>尚未执行跨论文全文证据核验</strong>默认严格离线运行（allow_network: false）；勾选开放获取授权后可进一步拉取 PMC/arXiv 公开全文段落。</div>`;
    }

    const conflictCount = claims.filter(c => normalizeVerdictKey(c.support_verdict || c.verdict) === 'contradicted').length;
    const fulltextCount = claims.filter(c => {
      const ak = normalizeAccessKey(c.access_tier || c.access_level || c.access_status);
      return ak === 'open_fulltext' || ak === 'user_authorized_fulltext';
    }).length;
    const unverifiableCount = claims.filter(c => normalizeVerdictKey(c.support_verdict || c.verdict) === 'unverifiable').length;

    const filteredClaims = claims.filter(c => {
      const vk = normalizeVerdictKey(c.support_verdict || c.verdict);
      const ak = normalizeAccessKey(c.access_tier || c.access_level || c.access_status);
      if (mmState.verdictFilter !== 'all' && vk !== mmState.verdictFilter) return false;
      if (mmState.accessFilter !== 'all' && ak !== mmState.accessFilter) return false;
      return true;
    });

    const clusterHtml = clusters.length ? `
      <div id="v7-xpaper-clusters" class="v7-card v7-card-subtle">
        <div class="v7-card-head">
          <h3 class="v7-card-title">多文献分歧与非独立同团队衍生簇警示</h3>
          <span class="v7-badge tone-danger">${clusters.length} 项结构风险</span>
        </div>
        ${clusters.map(cl => {
          const isDisagree = cl.kind === 'disagreement' || cl.type === 'multi_paper_disagreement';
          const title = cl.title || (isDisagree ? '多篇被引文献结论存在分歧' : '非独立同团队衍生文献簇警示');
          const papers = Array.isArray(cl.paper_ids || cl.references || cl.papers) ? (cl.paper_ids || cl.references || cl.papers) : [];
          return `
            <div class="v7-banner ${isDisagree ? 'tone-danger' : 'tone-warning'}">
              ${ICO.alert}
              <div>
                <strong>${esc(title)}</strong>
                <div>${esc(cl.reason || cl.summary || cl.detail || (isDisagree
                  ? '所引文献在同一问题上报告了相互冲突的结果，正文中单向引用可能造成选择性偏倚。'
                  : '多篇被引文献存在共同作者/同实验室衍生关系，不可视为多项独立重复验证。'))}</div>
                ${papers.length ? `<div class="v7-sub" style="margin-top:4px;">涉及文献：${esc(papers.join('、'))}</div>` : ''}
              </div>
            </div>
          `;
        }).join('')}
      </div>
    ` : '';

    return `
      ${toolbarHtml}
      <div class="v7-kpi-grid">
        <div class="v7-kpi">
          <span class="v7-kpi-label">核验引文主张</span>
          <span class="v7-kpi-val">${claims.length}</span>
          <span class="v7-kpi-note">5 级支持度评估</span>
        </div>
        <div class="v7-kpi tone-accent">
          <span class="v7-kpi-label">全文级覆盖</span>
          <span class="v7-kpi-val">${fulltextCount}</span>
          <span class="v7-kpi-note">开放全文 / 用户授权全文</span>
        </div>
        <div class="v7-kpi ${conflictCount ? 'tone-danger' : 'tone-success'}">
          <span class="v7-kpi-label">存在冲突</span>
          <span class="v7-kpi-val">${conflictCount}</span>
          <span class="v7-kpi-note">含范围扩大与结论背离</span>
        </div>
        <div class="v7-kpi ${unverifiableCount ? 'tone-warning' : ''}">
          <span class="v7-kpi-label">无法验证</span>
          <span class="v7-kpi-val">${unverifiableCount}</span>
          <span class="v7-kpi-note">受限访问不推定支持</span>
        </div>
      </div>

      ${clusterHtml}

      <div class="v7-toolbar">
        <div class="v7-filter-group" role="group" aria-label="按支持结论筛选">
          ${[
            ['all', `全部 (${claims.length})`],
            ['directly_supported', '直接支持'],
            ['partially_supported', '部分支持'],
            ['contextually_supported', '条件支持'],
            ['contradicted', '存在冲突'],
            ['unverifiable', '无法验证'],
          ].map(([k, lbl]) => `
            <button type="button" class="v7-seg-btn ${mmState.verdictFilter === k ? 'is-active' : ''}"
                    data-v7-verdict-filter="${esc(k)}">${esc(lbl)}</button>
          `).join('')}
        </div>
        <select class="v7-select" style="width:auto;min-height:28px;" aria-label="按访问层级筛选" data-v7-access-filter>
          <option value="all" ${mmState.accessFilter === 'all' ? 'selected' : ''}>全部访问层级</option>
          <option value="open_fulltext" ${mmState.accessFilter === 'open_fulltext' ? 'selected' : ''}>开放全文</option>
          <option value="user_authorized_fulltext" ${mmState.accessFilter === 'user_authorized_fulltext' ? 'selected' : ''}>用户授权全文</option>
          <option value="abstract_only" ${mmState.accessFilter === 'abstract_only' ? 'selected' : ''}>仅摘要</option>
          <option value="metadata_only" ${mmState.accessFilter === 'metadata_only' ? 'selected' : ''}>仅元数据</option>
          <option value="restricted_access" ${mmState.accessFilter === 'restricted_access' ? 'selected' : ''}>访问受限</option>
        </select>
      </div>

      ${filteredClaims.length ? filteredClaims.map((item, idx) => {
        const ak = normalizeAccessKey(item.access_tier || item.access_level || item.access_status);
        const vk = normalizeVerdictKey(item.support_verdict || item.verdict);
        const aMeta = ACCESS_TIER_META[ak] || ACCESS_TIER_META.metadata_only;
        const vMeta = SUPPORT_VERDICT_META[vk] || SUPPORT_VERDICT_META.unverifiable;
        const refId = item.reference_id || item.citation_id || item.ref_id || `REF-${idx + 1}`;
        const refTitle = item.cited_title || item.reference_title || item.title || refId;
        const paraId = item.paragraph_id || item.citing_paragraph_id || '';
        const citingClaim = item.citing_claim || item.claim_text || item.manuscript_quote || '未提供本文引用句';
        const citedPassage = item.verbatim_snippet || item.cited_passage || item.source_passage || item.verbatim_passage || '';
        const sha = item.source_sha256 || item.content_sha256 || item.passage_sha256 || item.provenance_sha256 || item.provenance?.sha256 || '';
        const srcUrl = safeHttpsUrl(item.source_url || item.url || item.provenance?.url);
        const tKey = `xpaper|${refId}|${paraId}|${idx}`;
        const isTicketed = mmState.ticketedKeys.has(tKey);
        const isRisk = vk === 'contradicted'
          || Boolean(item.scope_expansion_warning || item.study_condition_comparison?.scope_overgeneralization || item.study_condition_diff?.scope_expansion_warning);

        return `
          <article class="v7-card">
            <div class="v7-card-head">
              <div>
                <h3 class="v7-card-title">${esc(refId)} · ${esc(refTitle)}</h3>
                ${item.doi || item.arxiv_id || item.pmc_id ? `
                  <div class="v7-sub v7-mono">${esc([item.doi, item.arxiv_id, item.pmc_id].filter(Boolean).join(' · '))}</div>
                ` : ''}
              </div>
              <div class="v7-badge-row">
                <span class="v7-badge ${aMeta.tone}">${esc(aMeta.label)}</span>
                <span class="v7-badge ${vMeta.tone}">${esc(vMeta.label)}</span>
                ${item.non_independent_team ? '<span class="v7-badge tone-warning">非独立同团队文献</span>' : ''}
              </div>
            </div>

            ${item.rationale || item.verdict_reason || item.explanation ? `
              <p class="v7-sub" style="color:var(--v7-ink);">${esc(item.rationale || item.verdict_reason || item.explanation)}</p>
            ` : ''}

            <div class="v7-snippet-compare">
              <div class="v7-snippet-box">
                <div class="v7-snippet-label">
                  <span>本文引文主张${paraId ? ` (§${esc(paraId)})` : ''}</span>
                  ${paraId ? `<button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" data-v7-jump-para="${esc(paraId)}">${ICO.locate} 定位正文段落</button>` : ''}
                </div>
                <blockquote class="v7-quote">${esc(citingClaim)}</blockquote>
              </div>
              <div class="v7-snippet-box">
                <div class="v7-snippet-label">
                  <span>被引文献逐字原文片段</span>
                  ${srcUrl ? `<a class="v7-badge tone-agent" href="${esc(srcUrl)}" target="_blank" rel="noopener noreferrer">来源 ↗</a>` : ''}
                </div>
                <blockquote class="v7-quote">${citedPassage ? esc(citedPassage) : '当前访问层级未获取到逐字支撑段落（不视为支持本文主张）。'}</blockquote>
                ${sha ? `<span class="v7-hash-chip" title="被引原文片段 SHA-256 溯源校验">${ICO.hash} SHA-256: ${esc(sha.slice(0, 16))}…</span>` : ''}
              </div>
            </div>

            <details class="v7-details">
              <summary>
                <span>展开研究条件对比 Diff（研究对象 / 样本量 / 实验条件 / 方法 / 范围扩大警示）</span>
                ${isRisk ? '<span class="v7-badge tone-danger">含范围/冲突警示</span>' : '<span class="v7-badge">条件对照</span>'}
              </summary>
              <div class="v7-details-body">
                ${renderStudyDiff(item)}
              </div>
            </details>

            ${isRisk || vk === 'unverifiable' ? `
              <div class="v7-actions">
                <button type="button" class="v7-btn v7-btn-sm ${vk === 'contradicted' ? 'v7-btn-primary' : 'v7-btn-subtle'}"
                        data-v7-create-ticket="${esc(tKey)}"
                        data-v7-ticket-para="${esc(paraId || 'P1')}"
                        data-v7-ticket-title="${esc(`跨论文引文核验 ${refId}：${vMeta.label}`)}"
                        data-v7-ticket-quote="${esc(citingClaim)}"
                        data-v7-ticket-note="${esc(item.rationale || item.verdict_reason || vMeta.label)}"
                        ${isTicketed ? 'disabled' : ''}>
                  ${ICO.ticket} ${isTicketed ? '已建工单' : '从冲突建工单'}
                </button>
              </div>
            ` : ''}
          </article>
        `;
      }).join('') : '<div class="v7-empty">当前筛选条件下暂无跨论文引文核验卡片。</div>'}
    `;
  }

  /* =========================================================================
   * Mount & Render: Reader Pro Max Dock/Drawer + #graph-tab Panel
   * ========================================================================= */
  function setDrawerOpen(open, tabName) {
    mmState.drawerOpen = Boolean(open);
    if (tabName) mmState.drawerTab = tabName;
    const drawer = byId(DRAWER_ID);
    const backdrop = byId(BACKDROP_ID);
    if (drawer) {
      drawer.hidden = !mmState.drawerOpen;
      drawer.setAttribute('aria-hidden', String(!mmState.drawerOpen));
    }
    if (backdrop) backdrop.hidden = !mmState.drawerOpen;
    if (mmState.drawerOpen) {
      if (mmState.drawerTab === 'figures' && !mmState.figuresData && !mmState.figuresLoading) {
        void analyzeFigures({force: false});
      } else if (mmState.drawerTab === 'cross_paper' && !mmState.crossData && !mmState.crossLoading) {
        void verifyCrossPaper({force: false});
      }
      renderDrawer();
    }
    renderDockBar();
  }

  function ensureDockAndDrawerMounted() {
    // 1. Mount collapsible V7 Dock Bar in #source-tab OR #review-tab .source-panel .pane-clip
    const sourceTab = byId('source-tab');
    const paneClip = document.querySelector('#review-tab .source-panel .pane-clip');
    const sourceRoot = byId('source-content');
    const host = sourceTab || paneClip;
    if (host && !byId(DOCK_BAR_ID)) {
      const dock = document.createElement('div');
      dock.id = DOCK_BAR_ID;
      dock.className = 'v7-dock-bar';
      dock.setAttribute('role', 'region');
      dock.setAttribute('aria-label', 'V7 多模态图表与跨论文调查侧边抽屉入口');
      if (sourceTab) {
        sourceTab.prepend(dock);
      } else if (sourceRoot && sourceRoot.parentNode === paneClip) {
        paneClip.insertBefore(dock, sourceRoot);
      } else {
        host.prepend(dock);
      }
    }

    // 2. Mount fixed overlay drawer + backdrop (NEVER squeezes the reading column)
    if (!byId(BACKDROP_ID)) {
      const backdrop = document.createElement('div');
      backdrop.id = BACKDROP_ID;
      backdrop.className = 'v7-drawer-backdrop';
      backdrop.hidden = true;
      backdrop.addEventListener('click', () => setDrawerOpen(false));
      document.body.appendChild(backdrop);
    }

    if (!byId(DRAWER_ID)) {
      const drawer = document.createElement('aside');
      drawer.id = DRAWER_ID;
      drawer.className = 'v7-side-drawer';
      drawer.hidden = true;
      drawer.setAttribute('aria-label', 'V7 多模态图表与跨论文证据抽屉');
      drawer.setAttribute('aria-hidden', 'true');
      document.body.appendChild(drawer);
    }
  }

  function ensureGraphPanelMounted() {
    const graphTab = byId('graph-tab');
    if (!graphTab) return null;
    let panel = byId(PANEL_ID);
    if (!panel) {
      panel = document.createElement('section');
      panel.id = PANEL_ID;
      panel.className = 'v7-panel';
      panel.setAttribute('aria-labelledby', 'v7-mm-panel-title');
    }
    const anchor = byId('v6-evidence-intel-panel')
      || byId('v5-consistency-panel')
      || byId('evidence-chain');
    if (anchor && anchor.parentNode === graphTab) {
      if (anchor.nextElementSibling !== panel) {
        anchor.insertAdjacentElement('afterend', panel);
      }
    } else if (panel.parentNode !== graphTab) {
      graphTab.appendChild(panel);
    }
    return panel;
  }

  function bindInteractiveEvents(root, isDrawer) {
    if (!root) return;
    root.querySelectorAll('[data-v7-mm-tab]').forEach(btn => {
      btn.addEventListener('click', () => {
        const tab = btn.dataset.v7MmTab;
        if (isDrawer) {
          mmState.drawerTab = tab;
        } else {
          mmState.activeTab = tab;
        }
        if (tab === 'figures' && !mmState.figuresData && !mmState.figuresLoading) {
          void analyzeFigures({force: false});
        } else if (tab === 'cross_paper' && !mmState.crossData && !mmState.crossLoading) {
          void verifyCrossPaper({force: false});
        }
        renderAll();
      });
    });

    root.querySelectorAll('[data-v7-run-figures]').forEach(btn => {
      btn.addEventListener('click', () => { void analyzeFigures({force: true}); });
    });

    root.querySelectorAll('[data-v7-upload-figure]').forEach(input => {
      input.addEventListener('change', () => {
        const file = input.files?.[0];
        input.value = '';
        if (file) handleFigureUpload(file);
      });
    });

    root.querySelectorAll('[data-v7-fixture-select]').forEach(sel => {
      sel.addEventListener('change', () => {
        mmState.selectedFixtureId = sel.value || '';
        void analyzeFigures({force: true, fixtureId: mmState.selectedFixtureId});
      });
    });

    root.querySelectorAll('[data-v7-consistency-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        mmState.consistencyFilter = btn.dataset.v7ConsistencyFilter || 'all';
        renderAll();
      });
    });

    root.querySelectorAll('[data-v7-allow-network]').forEach(cb => {
      cb.addEventListener('change', () => {
        mmState.allowNetwork = Boolean(cb.checked);
        renderAll();
      });
    });

    root.querySelectorAll('[data-v7-run-xpaper]').forEach(btn => {
      btn.addEventListener('click', () => { void verifyCrossPaper({force: true}); });
    });

    root.querySelectorAll('[data-v7-verdict-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        mmState.verdictFilter = btn.dataset.v7VerdictFilter || 'all';
        renderAll();
      });
    });

    root.querySelectorAll('[data-v7-access-filter]').forEach(sel => {
      sel.addEventListener('change', () => {
        mmState.accessFilter = sel.value || 'all';
        renderAll();
      });
    });

    root.querySelectorAll('[data-v7-jump-para]').forEach(btn => {
      btn.addEventListener('click', () => {
        jumpToParagraph(btn.dataset.v7JumpPara, {closeDrawer: isDrawer});
      });
    });

    root.querySelectorAll('[data-v7-create-ticket]').forEach(btn => {
      btn.addEventListener('click', () => {
        void createConflictTicket({
          key: btn.dataset.v7CreateTicket,
          paragraphId: btn.dataset.v7TicketPara,
          title: btn.dataset.v7TicketTitle,
          quote: btn.dataset.v7TicketQuote,
          note: btn.dataset.v7TicketNote,
        });
      });
    });

    root.querySelector('[data-v7-close-drawer]')?.addEventListener('click', () => {
      setDrawerOpen(false);
    });
  }

  function renderDockBar() {
    const dock = byId(DOCK_BAR_ID);
    if (!dock) return;
    const figCount = extractFiguresList(mmState.figuresData).length;
    const xCount = extractCrossPaperClaims(mmState.crossData).length;
    dock.innerHTML = `
      <div class="v7-dock-meta">
        <span class="v7-dock-title">${ICO.layers} V7 多模态与跨论文工作舱</span>
        <span class="v7-badge">图表 ${figCount}</span>
        <span class="v7-badge">引文核验 ${xCount}</span>
      </div>
      <div class="v7-dock-actions">
        <button type="button" class="v7-btn v7-btn-sm ${mmState.drawerOpen && mmState.drawerTab === 'figures' ? 'v7-btn-primary' : 'v7-btn-subtle'}"
                data-v7-open-drawer="figures">
          ${ICO.figure} 图表核查抽屉
        </button>
        <button type="button" class="v7-btn v7-btn-sm ${mmState.drawerOpen && mmState.drawerTab === 'cross_paper' ? 'v7-btn-primary' : 'v7-btn-subtle'}"
                data-v7-open-drawer="cross_paper">
          ${ICO.book} 跨论文核验抽屉
        </button>
      </div>
    `;
    dock.querySelectorAll('[data-v7-open-drawer]').forEach(btn => {
      btn.addEventListener('click', () => {
        const targetTab = btn.dataset.v7OpenDrawer;
        if (mmState.drawerOpen && mmState.drawerTab === targetTab) {
          setDrawerOpen(false);
        } else {
          setDrawerOpen(true, targetTab);
        }
      });
    });
  }

  function renderDrawer() {
    const drawer = byId(DRAWER_ID);
    if (!drawer || drawer.hidden) return;
    const figsCount = extractFiguresList(mmState.figuresData).length;
    const claimsCount = extractCrossPaperClaims(mmState.crossData).length;
    drawer.innerHTML = `
      <div class="v7-drawer-head">
        <div>
          <h2>V7 多模态图表与跨论文证据侧边抽屉</h2>
          <p>覆盖层抽屉不挤压阅读栏宽度 · 支持双向段落跳转与冲突建工单</p>
        </div>
        <button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" data-v7-close-drawer aria-label="关闭 V7 侧边抽屉">
          ${ICO.close} 关闭
        </button>
      </div>
      <div class="v7-drawer-scroll">
        <div class="v7-tabs" role="tablist" aria-label="V7 侧边抽屉视图切换">
          <button type="button" class="v7-tab" role="tab" aria-selected="${mmState.drawerTab === 'figures'}" data-v7-mm-tab="figures">
            ${ICO.figure} 多模态图表 <span class="v7-tab-count">${figsCount}</span>
          </button>
          <button type="button" class="v7-tab" role="tab" aria-selected="${mmState.drawerTab === 'cross_paper'}" data-v7-mm-tab="cross_paper">
            ${ICO.book} 跨论文全文 <span class="v7-tab-count">${claimsCount}</span>
          </button>
        </div>
        ${mmState.drawerTab === 'figures' ? renderFiguresSection(true) : renderCrossPaperSection()}
      </div>
    `;
    bindInteractiveEvents(drawer, true);
  }

  function renderGraphPanel() {
    const panel = ensureGraphPanelMounted();
    if (!panel) return;
    const figsCount = extractFiguresList(mmState.figuresData).length;
    const claimsCount = extractCrossPaperClaims(mmState.crossData).length;

    panel.innerHTML = `
      <div class="v7-head">
        <div class="v7-head-copy">
          <span class="v7-eyebrow">${ICO.layers} Flagship V7 · 多模态图表与跨论文证据调查</span>
          <h2 class="v7-title" id="v7-mm-panel-title">图表数值误差带核验 · 引文 5 级全文支持度 · 同团队衍生簇监测</h2>
          <p class="v7-sub">显式区分图像估算值与原始数据；不可靠图表强制触发人工检查警示；跨论文默认离线运行，仅在用户显式勾选后查询开放获取全文。</p>
        </div>
        <div class="v7-actions">
          <div class="v7-tabs" role="tablist" aria-label="V7 证据调查子视图">
            <button type="button" class="v7-tab" role="tab" aria-selected="${mmState.activeTab === 'figures'}" data-v7-mm-tab="figures">
              ${ICO.figure} 多模态图表 <span class="v7-tab-count">${figsCount}</span>
            </button>
            <button type="button" class="v7-tab" role="tab" aria-selected="${mmState.activeTab === 'cross_paper'}" data-v7-mm-tab="cross_paper">
              ${ICO.book} 跨论文核验 <span class="v7-tab-count">${claimsCount}</span>
            </button>
          </div>
        </div>
      </div>
      <div class="v7-body">
        ${mmState.activeTab === 'figures' ? renderFiguresSection(false) : renderCrossPaperSection()}
      </div>
    `;
    bindInteractiveEvents(panel, false);
  }

  function renderAll() {
    renderDockBar();
    renderDrawer();
    renderGraphPanel();
  }

  /* =========================================================================
   * Lifecycle, Lazy Tab Visibility & Zero-Loop Observers
   * ========================================================================= */
  function scheduleLazyRefresh(delayMs = 180) {
    if (mmState.debounceTimer) clearTimeout(mmState.debounceTimer);
    mmState.debounceTimer = setTimeout(() => {
      mmState.debounceTimer = null;
      const graphTab = byId('graph-tab');
      const isVisible = (graphTab && !graphTab.hidden) || mmState.drawerOpen;
      if (!isVisible) return;
      const docKey = computeDocKey();
      if (!docKey) return;
      if (mmState.activeTab === 'figures' || (mmState.drawerOpen && mmState.drawerTab === 'figures')) {
        void analyzeFigures({force: false});
      }
      if (mmState.activeTab === 'cross_paper' || (mmState.drawerOpen && mmState.drawerTab === 'cross_paper')) {
        void verifyCrossPaper({force: false});
      }
    }, delayMs);
  }

  function init() {
    ensureDockAndDrawerMounted();
    ensureGraphPanelMounted();
    renderAll();

    const graphTab = byId('graph-tab');
    if (graphTab && typeof MutationObserver === 'function' && !mmState.graphObserver) {
      mmState.graphObserver = new MutationObserver(() => {
        if (!graphTab.hidden) {
          ensureGraphPanelMounted();
          scheduleLazyRefresh(140);
        }
      });
      mmState.graphObserver.observe(graphTab, {attributes: true, attributeFilter: ['hidden']});
    }

    document.addEventListener('keydown', ev => {
      if (ev.key === 'Escape' && mmState.drawerOpen) {
        setDrawerOpen(false);
      }
    });

    window.addEventListener('lunheng:state', () => {
      queueMicrotask(() => {
        ensureDockAndDrawerMounted();
        ensureGraphPanelMounted();
        const key = computeDocKey();
        if (!key) {
          mmState.figuresData = null;
          mmState.crossData = null;
          mmState.figuresLastKey = '';
          mmState.crossLastKey = '';
          renderAll();
          return;
        }
        scheduleLazyRefresh(180);
      });
    });
  }

  window.lunhengV7Multimodal = {
    openDrawer: tab => setDrawerOpen(true, tab || 'figures'),
    closeDrawer: () => setDrawerOpen(false),
    analyzeFigures,
    verifyCrossPaper,
    jumpToParagraph,
    getState: () => ({...mmState, ticketedKeys: Array.from(mmState.ticketedKeys)}),
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
