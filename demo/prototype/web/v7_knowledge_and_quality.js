'use strict';
(() => {
  const QUALITY_PANEL_ID = 'v7-deep-quality-panel';
  const KNOWLEDGE_PANEL_ID = 'v7-project-knowledge-panel';
  const ACTIVE_PROJECT_KEY = 'lunheng.v5.active_project_id';
  const ACTIVE_TEMPLATE_PREFIX = 'lunheng.v6.project_template.';

  const API_DEEP_QUALITY = '/api/v7/deep-quality';
  const API_PROJECT_SPACE = '/api/v7/project-space';
  const API_CROSS_CHECK = '/api/v7/project-space/cross-check';
  const API_PROJECT_MEMORY = '/api/v7/project-space/memory';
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
    shield: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9.5 12l1.8 1.8L15 10"/></svg>',
    scale: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v16M5 8h14M7 8l-3 6h6L7 8zm10 0l-3 6h6l-3-6z"/></svg>',
    calc: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8M8 12h2m4 0h2M8 16h2m4 0h2"/></svg>',
    checklist: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6h11M9 12h11M9 18h11M4 6l1.5 1.5L7.5 5M4 12l1.5 1.5L7.5 11M4 18l1.5 1.5L7.5 17"/></svg>',
    folder: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg>',
    database: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><ellipse cx="12" cy="5.5" rx="7.5" ry="2.5"/><path d="M4.5 5.5v6.5c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5V5.5"/><path d="M4.5 12v6.5c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5V12"/></svg>',
    alert: '<svg class="v7-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3L2.5 20h19L12 3z"/><path d="M12 9v5m0 3.5v.5"/></svg>',
    locate: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/></svg>',
    copy: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
    refresh: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0 2 5.3"/><path d="M20 4v7h-7"/></svg>',
    lock: '<svg class="v7-ico v7-ico-sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  });

  const CLAIM_RISK_CLASSES = Object.freeze({
    correlation_as_causation: {label: '相关结果推导为因果结论', tone: 'tone-danger'},
    small_sample_overgeneralization: {label: '小样本/单中心过度外推', tone: 'tone-danger'},
    observational_causal_language: {label: '观察性研究强因果措辞', tone: 'tone-danger'},
    stat_vs_practical_significance: {label: '统计显著性与实际效应混同', tone: 'tone-warning'},
    exploratory_as_confirmatory: {label: '探索性分析表述为确证', tone: 'tone-warning'},
    limitation_conclusion_conflict: {label: '局限性与结论强断言冲突', tone: 'tone-danger'},
    causal_overclaim: {label: '因果过度推断', tone: 'tone-danger'},
    scope_overgeneralization: {label: '样本外过度泛化', tone: 'tone-danger'},
    significance_effect_conflation: {label: '显著性与实际效应混同', tone: 'tone-warning'},
    baseline_or_sota_exaggeration: {label: '单基线/SOTA 夸大', tone: 'tone-warning'},
    missing_control_or_ablation: {label: '未控混杂/缺消融支撑', tone: 'tone-warning'},
    absolute_certainty_wording: {label: '绝对化措辞风险', tone: 'tone-info'},
  });

  const STAT_BOUNDARY_META = Object.freeze({
    directly_recomputable: {label: '可直接复算', tone: 'tone-success'},
    recomputable: {label: '可直接复算', tone: 'tone-success'},
    requires_raw_data: {label: '需原始数据', tone: 'tone-warning'},
    needs_raw_data: {label: '需原始数据', tone: 'tone-warning'},
    consistency_check_only: {label: '仅一致性核查', tone: 'tone-info'},
    consistency_only: {label: '仅一致性核查', tone: 'tone-info'},
    requires_biostatistician_review: {label: '需统计专家复核', tone: 'tone-danger'},
    requires_statistician: {label: '需统计专家复核', tone: 'tone-danger'},
    needs_expert_review: {label: '需统计专家复核', tone: 'tone-danger'},
  });

  const CROSS_PAPER_DIFF_META = Object.freeze({
    true_conflict: {label: '真实冲突', tone: 'tone-danger'},
    real_conflict: {label: '真实冲突', tone: 'tone-danger'},
    different_study_phase: {label: '不同研究阶段', tone: 'tone-info'},
    different_stage: {label: '不同研究阶段', tone: 'tone-info'},
    different_research_stage: {label: '不同研究阶段', tone: 'tone-info'},
    different_cohort_or_sample: {label: '不同样本队列', tone: 'tone-warning'},
    different_cohort: {label: '不同样本队列', tone: 'tone-warning'},
    different_sample_cohort: {label: '不同样本队列', tone: 'tone-warning'},
    different_statistical_definition: {label: '不同统计口径', tone: 'tone-accent'},
    different_metric_definition: {label: '不同统计口径', tone: 'tone-accent'},
    consistent: {label: '口径一致', tone: 'tone-success'},
  });

  const kqState = {
    // Deep quality state
    qualityTab: 'claim_strength', // 'claim_strength' | 'stat_consistency' | 'reproducibility' | 'deliverables'
    qualityData: null,
    qualityLoading: false,
    qualityError: '',
    qualityLastKey: '',
    qualityInFlightKey: '',
    qualitySeq: 0,
    claimClassFilter: 'all',
    statBoundaryFilter: 'all',
    addedTodoKeys: new Set(),

    // Project Knowledge Space state
    knowledgeTab: 'assets', // 'assets' | 'cross_check' | 'memory'
    spaceData: null,
    spaceLoading: false,
    spaceError: '',
    spaceLastKey: '',
    spaceInFlightKey: '',
    spaceSeq: 0,
    crossCheckData: null,
    crossCheckLoading: false,
    crossCheckError: '',
    matrixFilter: 'all',
    memoryBusy: false,
    memoryFeedback: '',
    memoryFeedbackIsError: false,

    debounceTimer: null,
    overviewObserver: null,
  };

  function getAppState() {
    return typeof state !== 'undefined' && state ? state : {};
  }

  function activeDocument() {
    const st = getAppState();
    return st.review?.input_snapshot || st.input || null;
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

  function getActiveTemplateId() {
    const pid = getActiveProjectId();
    if (pid) {
      try {
        const stored = localStorage.getItem(ACTIVE_TEMPLATE_PREFIX + pid);
        if (stored) return stored;
      } catch (_) {
        // Ignore storage restrictions
      }
    }
    return 'generic_preprint_v1';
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

  async function copyText(text) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(text);
        notify('已复制审慎措辞参考（绝不自动改写原稿）。');
        return;
      }
    } catch (_) {
      // Fallback
    }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (_) { /* ignore */ }
    ta.remove();
    notify('已复制审慎措辞参考（绝不自动改写原稿）。');
  }

  function jumpToParagraph(paragraphId) {
    if (window.lunhengV7Multimodal && typeof window.lunhengV7Multimodal.jumpToParagraph === 'function') {
      return window.lunhengV7Multimodal.jumpToParagraph(paragraphId, {closeDrawer: true});
    }
    const pid = String(paragraphId || '').trim();
    if (!pid) return false;
    if (typeof showTab === 'function') showTab('review');
    else document.querySelector('.sidebar .nav[data-tab="review"]')?.click();

    setTimeout(() => {
      const domId = typeof paragraphSourceId === 'function'
        ? paragraphSourceId(pid)
        : (FIXED_SOURCE_IDS.has(pid) ? `source-paragraph:${pid}` : `src-${pid}`);
      const target = byId(domId) || byId(`src-${pid}`) || document.querySelector(`[data-paragraph-id="${pid.replace(/"/g, '\\"')}"]`);
      if (!target) {
        notify(`未在当前原稿中找到段落 §${pid}。`);
        return;
      }
      if (typeof focusFindingSource === 'function') focusFindingSource(target);
      else target.scrollIntoView({behavior: 'smooth', block: 'center'});
      target.classList.add('v7-jump-flash');
      setTimeout(() => target.classList.remove('v7-jump-flash'), 1800);
    }, 80);
    return true;
  }

  async function requestJson(url, options = {}) {
    const resp = await fetch(url, options);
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

  function computeQualityKey() {
    const st = getAppState();
    const doc = activeDocument();
    if (!doc) return '';
    const head = st.review?.integrity?.chain_head || st.review?.input_hash || '';
    const title = doc.manuscript?.title || '';
    const count = Array.isArray(doc.manuscript?.paragraphs) ? doc.manuscript.paragraphs.length : 0;
    const tpl = getActiveTemplateId();
    return `${head}|${title}|${count}|${tpl}|${st.dirty ? '1' : '0'}`;
  }

  /* =========================================================================
   * API Loaders (Strict Deduplication)
   * ========================================================================= */
  async function refreshQuality(force = false) {
    const doc = activeDocument();
    const st = getAppState();
    const key = computeQualityKey();
    if (!doc || !key) {
      kqState.qualityData = null;
      kqState.qualityLastKey = '';
      renderQualityPanel();
      return null;
    }
    if (!force && (key === kqState.qualityLastKey || key === kqState.qualityInFlightKey)) {
      return kqState.qualityData;
    }

    const seq = ++kqState.qualitySeq;
    kqState.qualityInFlightKey = key;
    kqState.qualityLoading = true;
    kqState.qualityError = '';
    renderQualityPanel();

    try {
      const data = await requestJson(API_DEEP_QUALITY, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          document: doc,
          review: st.review || undefined,
          template_id: getActiveTemplateId(),
        }),
      });
      if (seq !== kqState.qualitySeq) return kqState.qualityData;
      kqState.qualityData = data;
      kqState.qualityLastKey = key;
      kqState.qualityError = '';
      return data;
    } catch (err) {
      if (seq !== kqState.qualitySeq) return null;
      kqState.qualityError = err.status === 404
        ? 'V7 深度质量审查接口尚未启用（POST /api/v7/deep-quality）。'
        : `深度质量审查失败：${err.message}`;
      return null;
    } finally {
      if (seq === kqState.qualitySeq) {
        kqState.qualityLoading = false;
        kqState.qualityInFlightKey = '';
        renderQualityPanel();
      }
    }
  }

  async function refreshProjectSpace(force = false) {
    const pid = getActiveProjectId() || 'default';
    const key = `prj:${pid}`;
    if (!force && (key === kqState.spaceLastKey || key === kqState.spaceInFlightKey)) {
      return kqState.spaceData;
    }

    const seq = ++kqState.spaceSeq;
    kqState.spaceInFlightKey = key;
    kqState.spaceLoading = true;
    kqState.spaceError = '';
    renderKnowledgePanel();

    try {
      const data = await requestJson(`${API_PROJECT_SPACE}?project_id=${encodeURIComponent(pid)}`, {
        method: 'GET',
      });
      if (seq !== kqState.spaceSeq) return kqState.spaceData;
      kqState.spaceData = data;
      kqState.spaceLastKey = key;
      if (data?.cross_check || data?.consistency_matrix) {
        kqState.crossCheckData = data.cross_check || {matrix: data.consistency_matrix};
      }
      kqState.spaceError = '';
      return data;
    } catch (err) {
      if (seq !== kqState.spaceSeq) return null;
      kqState.spaceError = err.status === 404
        ? '项目级科研知识空间接口尚未启用（GET /api/v7/project-space）。'
        : `加载项目知识空间失败：${err.message}`;
      return null;
    } finally {
      if (seq === kqState.spaceSeq) {
        kqState.spaceLoading = false;
        kqState.spaceInFlightKey = '';
        renderKnowledgePanel();
      }
    }
  }

  async function runCrossCheck() {
    const pid = getActiveProjectId() || 'default';
    const doc = activeDocument();
    const st = getAppState();
    kqState.crossCheckLoading = true;
    kqState.crossCheckError = '';
    renderKnowledgePanel();

    try {
      const data = await requestJson(API_CROSS_CHECK, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          project_id: pid,
          document: doc || undefined,
          review: st.review || undefined,
        }),
      });
      kqState.crossCheckData = data;
      kqState.crossCheckError = '';
      notify('已完成项目跨论文一致性核查。');
      return data;
    } catch (err) {
      kqState.crossCheckError = err.status === 404
        ? '跨论文一致性核查接口尚未启用（POST /api/v7/project-space/cross-check）。'
        : `跨论文一致性核查失败：${err.message}`;
      return null;
    } finally {
      kqState.crossCheckLoading = false;
      renderKnowledgePanel();
    }
  }

  async function submitConfirmedFact(form) {
    const pid = getActiveProjectId() || 'default';
    const title = String(form.elements.fact_title?.value || '').trim();
    const content = String(form.elements.fact_content?.value || '').trim();
    const factType = String(form.elements.fact_type?.value || 'experimental_fact');
    const sourceRef = String(form.elements.source_ref?.value || '').trim();
    const quote = String(form.elements.evidence_quote?.value || '').trim();
    const confirmed = Boolean(form.elements.author_confirm?.checked);

    if (!content) {
      kqState.memoryFeedback = '请填写经核实的研究事实陈述。';
      kqState.memoryFeedbackIsError = true;
      renderKnowledgePanel();
      return;
    }
    if (!confirmed) {
      kqState.memoryFeedback = '必须勾选作者人工确认框，才能写入 confirmed_fact（模型推断禁止自动入库）。';
      kqState.memoryFeedbackIsError = true;
      renderKnowledgePanel();
      return;
    }

    kqState.memoryBusy = true;
    kqState.memoryFeedback = '';
    kqState.memoryFeedbackIsError = false;
    renderKnowledgePanel();

    try {
      await requestJson(API_PROJECT_MEMORY, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          project_id: pid,
          memory_type: 'confirmed_fact',
          record_kind: 'confirmed_fact',
          actor: 'author',
          source_actor: 'author',
          verification_status: 'author_confirmed',
          fact_type: factType,
          title: title || content.slice(0, 48),
          content,
          source_locator: sourceRef || 'author_manual_verification',
          source_ref: sourceRef || 'author_manual_verification',
          evidence_quote: quote,
          confirmed_by_author: true,
          author_confirmed: true,
          tags: [factType],
        }),
      });
      kqState.memoryFeedback = '已将作者确认事实写入项目可溯源研究记忆（confirmed_fact）。';
      kqState.memoryFeedbackIsError = false;
      notify('已保存作者确认事实至项目知识空间。');
      await refreshProjectSpace(true);
    } catch (err) {
      kqState.memoryFeedback = `写入项目研究记忆失败：${err.message}`;
      kqState.memoryFeedbackIsError = true;
    } finally {
      kqState.memoryBusy = false;
      renderKnowledgePanel();
    }
  }

  async function addFacetTodo(key, title, notes) {
    const pid = getActiveProjectId();
    if (!pid) {
      notify('请先选择科研项目后再添加到项目待办清单。');
      return;
    }
    try {
      await requestJson(API_CHECKLIST, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          action: 'add',
          project_id: pid,
          title: `[可复现性] ${title}`,
          category: 'reproducibility',
          priority: 'medium',
          notes,
        }),
      });
      kqState.addedTodoKeys.add(key);
      renderQualityPanel();
      notify(`已将「${title}」加入项目复核待办。`);
    } catch (err) {
      notify(`添加待办失败：${err.message}`);
    }
  }

  /* =========================================================================
   * Normalizers
   * ========================================================================= */
  function normBoundaryKey(raw) {
    const s = String(raw || '').trim().toLowerCase();
    if (s === 'directly_recomputable' || s === 'recomputable' || s === '可直接复算') return 'directly_recomputable';
    if (s === 'requires_raw_data' || s === 'needs_raw_data' || s === '需原始数据') return 'requires_raw_data';
    if (s === 'consistency_check_only' || s === 'consistency_only' || s === '仅一致性核查') return 'consistency_check_only';
    if (s === 'requires_biostatistician_review' || s === 'requires_statistician' || s === 'needs_expert_review' || s === '需统计专家复核') return 'requires_biostatistician_review';
    return 'consistency_check_only';
  }

  function normMatrixCategory(raw) {
    const s = String(raw || '').trim().toLowerCase();
    if (s === 'true_conflict' || s === 'real_conflict' || s === '真实冲突') return 'true_conflict';
    if (s === 'different_study_phase' || s === 'different_stage' || s === 'different_research_stage' || s === '不同研究阶段') return 'different_study_phase';
    if (s === 'different_cohort_or_sample' || s === 'different_cohort' || s === 'different_sample_cohort' || s === '不同样本队列') return 'different_cohort_or_sample';
    if (s === 'different_statistical_definition' || s === 'different_metric_definition' || s === '不同统计口径') return 'different_statistical_definition';
    if (s === 'consistent' || s === '口径一致' || s === '一致') return 'consistent';
    return 'different_statistical_definition';
  }

  function getClaimStrengthItems(data) {
    const node = data?.claim_strength || data?.conclusion_strength || data?.claim_evidence_match || {};
    const list = Array.isArray(node) ? node : (node.items || node.risks || node.findings || []);
    return Array.isArray(list) ? list : [];
  }

  function getStatChecks(data) {
    const node = data?.statistical_reporting || data?.statistical_consistency || data?.statistics_consistency || data?.stat_checks || {};
    const list = Array.isArray(node) ? node : (node.checks || node.items || node.results || []);
    return Array.isArray(list) ? list : [];
  }

  function getReproFacets(data) {
    const node = data?.reproducibility_gaps || data?.reproducibility || {};
    const list = Array.isArray(node) ? node : (node.gaps || node.facets || node.items || []);
    return Array.isArray(list) ? list : [];
  }

  function getDeliverables(data) {
    const node = data?.delivery_bundle || data?.submission_deliverables || data?.deliverables || data?.deliverable_checks || {};
    const list = Array.isArray(node) ? node : (node.items || node.checks || node.files || []);
    if (Array.isArray(list) && list.length) return list;
    const areas = data?.consistency_12_areas?.areas;
    return Array.isArray(areas) ? areas : [];
  }

  /* =========================================================================
   * Render: #v7-deep-quality-panel
   * ========================================================================= */
  function renderClaimStrengthTab(data) {
    const items = getClaimStrengthItems(data);
    const classesPresent = new Map();
    items.forEach(item => {
      const k = String(item.risk_type || item.risk_class || item.category || item.type || 'other');
      const label = CLAIM_RISK_CLASSES[k]?.label || item.risk_type_label || item.risk_class_label || item.category_label || k;
      classesPresent.set(k, label);
    });

    const filtered = kqState.claimClassFilter === 'all'
      ? items
      : items.filter(i => String(i.risk_type || i.risk_class || i.category || i.type || 'other') === kqState.claimClassFilter);

    return `
      <div class="v7-banner tone-accent">
        ${ICO.shield}
        <div>
          <strong>边界声明：绝不自动改写原稿</strong>
          <div>本模块识别 6 类结论强度与证据失配风险（如因果过度推断、样本外过度泛化、统计显著性混同实际效应等），仅输出逐字摘录、风险归因与审慎措辞参考，绝不自动修改或覆盖作者原稿。</div>
        </div>
      </div>

      ${classesPresent.size ? `
        <div class="v7-filter-group" role="group" aria-label="按 6 类风险筛选">
          <button type="button" class="v7-seg-btn ${kqState.claimClassFilter === 'all' ? 'is-active' : ''}" data-v7-claim-class="all">
            全部 (${items.length})
          </button>
          ${Array.from(classesPresent.entries()).map(([k, lbl]) => `
            <button type="button" class="v7-seg-btn ${kqState.claimClassFilter === k ? 'is-active' : ''}" data-v7-claim-class="${esc(k)}">
              ${esc(lbl)}
            </button>
          `).join('')}
        </div>
      ` : ''}

      ${filtered.length ? filtered.map(item => {
        const clsKey = String(item.risk_type || item.risk_class || item.category || item.type || 'other');
        const clsMeta = CLAIM_RISK_CLASSES[clsKey] || {label: item.risk_type_label || item.risk_class_label || clsKey, tone: 'tone-warning'};
        const paraId = item.locator_detail?.paragraph_id || item.paragraph_id || (typeof item.locator === 'string' ? item.locator : item.locator?.paragraph_id) || '';
        const quote = item.original_text || item.original_quote || item.quote || item.excerpt || '';
        const reason = item.risk_reason || item.reason || item.explanation || '';
        const suggestion = item.cautious_suggestion || item.cautious_wording || item.suggested_wording || '';
        const sev = String(item.risk_level || item.severity || 'medium').toLowerCase();
        const sevTone = sev === 'high' ? 'tone-danger' : (sev === 'low' ? 'tone-info' : 'tone-warning');
        const sevLabel = sev === 'high' ? '高风险' : (sev === 'low' ? '提示' : '中风险');

        return `
          <article class="v7-card">
            <div class="v7-card-head">
              <div class="v7-badge-row">
                <span class="v7-badge ${clsMeta.tone}">${esc(clsMeta.label)}</span>
                <span class="v7-badge ${sevTone}">${esc(sevLabel)}</span>
                ${paraId ? `<span class="v7-badge v7-badge-mono">§${esc(paraId)}</span>` : ''}
              </div>
              <div class="v7-actions">
                ${paraId ? `
                  <button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" data-v7-kq-jump="${esc(paraId)}">
                    ${ICO.locate} 定位正文段落
                  </button>
                ` : ''}
              </div>
            </div>

            ${quote ? `<blockquote class="v7-quote">“${esc(quote)}”</blockquote>` : ''}
            ${reason ? `<p class="v7-sub" style="color:var(--v7-ink);"><strong>风险归因：</strong>${esc(reason)}</p>` : ''}

            ${suggestion ? `
              <div class="v7-caution-box">
                <div class="v7-toolbar">
                  <strong>审慎措辞参考（仅供参考 · 绝不自动改写原稿）</strong>
                  <button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" data-v7-copy-suggestion="${esc(suggestion)}">
                    ${ICO.copy} 复制参考措辞
                  </button>
                </div>
                <div style="margin-top:4px;">${esc(suggestion)}</div>
              </div>
            ` : ''}
          </article>
        `;
      }).join('') : '<div class="v7-empty"><strong>未检出结论强度过度断言风险</strong>当前稿件未触发 6 类结论强度失配规则（仍建议作者人工复核核心结论边界）。</div>'}
    `;
  }

  function renderStatConsistencyTab(data) {
    const checks = getStatChecks(data);
    const filtered = kqState.statBoundaryFilter === 'all'
      ? checks
      : checks.filter(c => normBoundaryKey(c.verification_boundary || c.boundary_class || c.boundary || c.check_boundary) === kqState.statBoundaryFilter);

    return `
      <div class="v7-toolbar">
        <div class="v7-filter-group" role="group" aria-label="按统计复核边界筛选">
          ${[
            ['all', `全部 (${checks.length})`],
            ['directly_recomputable', '可直接复算'],
            ['requires_raw_data', '需原始数据'],
            ['consistency_check_only', '仅一致性核查'],
            ['requires_biostatistician_review', '需统计专家复核'],
          ].map(([k, lbl]) => `
            <button type="button" class="v7-seg-btn ${kqState.statBoundaryFilter === k ? 'is-active' : ''}"
                    data-v7-stat-filter="${esc(k)}">${esc(lbl)}</button>
          `).join('')}
        </div>
      </div>

      ${filtered.length ? `
        <div class="v7-table-wrap">
          <table class="v7-table">
            <thead>
              <tr>
                <th>统计项 / 位置</th>
                <th>稿件报告值</th>
                <th>复算结果 / 区间</th>
                <th>核查边界分类</th>
                <th>状态与说明</th>
              </tr>
            </thead>
            <tbody>
              ${filtered.map(item => {
                const bKey = normBoundaryKey(item.verification_boundary || item.boundary_class || item.boundary || item.check_boundary);
                const bMeta = STAT_BOUNDARY_META[bKey] || STAT_BOUNDARY_META.consistency_check_only;
                const statusRaw = String(item.status || item.verdict || 'checked').toLowerCase();
                const isIssue = statusRaw.includes('mismatch') || statusRaw.includes('conflict') || statusRaw.includes('fail') || statusRaw.includes('inconsistent');
                const isPass = statusRaw.includes('pass') || statusRaw.includes('consistent') || statusRaw.includes('ok');
                const stTone = isIssue ? 'tone-danger' : (isPass ? 'tone-success' : 'tone-warning');
                const stLabel = item.status_label || (isIssue ? '存在数值不一致' : (isPass ? '核对一致' : '需边界复核'));
                const paraId = item.paragraph_id || (typeof item.locator === 'string' ? item.locator : '') || '';
                const det = item.details || {};
                const repVal = item.reported_value ?? item.reported ?? det.reported_se ?? det.reported_ci ?? det.reported_accuracy ?? det.reported ?? '—';
                const recVal = item.recomputed_value ?? item.recomputed ?? item.expected_interval ?? det.expected_se ?? det.expected_ci ?? det.computed_accuracy ?? '需补充底稿/原数据';
                return `
                  <tr>
                    <td>
                      <div><strong>${esc(item.metric || item.statistic || item.title || item.check_type || item.check_id || '统计报告项')}</strong></div>
                      ${paraId ? `<button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" style="margin-top:4px;" data-v7-kq-jump="${esc(paraId)}">${ICO.locate} §${esc(paraId)}</button>` : ''}
                    </td>
                    <td class="v7-mono">${esc(typeof repVal === 'object' ? JSON.stringify(repVal) : repVal)}</td>
                    <td class="v7-mono">${esc(typeof recVal === 'object' ? JSON.stringify(recVal) : recVal)}</td>
                    <td><span class="v7-badge ${bMeta.tone}">${esc(bMeta.label)}</span></td>
                    <td>
                      <span class="v7-badge ${stTone}">${esc(stLabel)}</span>
                      ${item.explanation || item.message || item.reason || item.note ? `<div class="v7-sub" style="margin-top:4px;">${esc(item.explanation || item.message || item.reason || item.note)}</div>` : ''}
                    </td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      ` : '<div class="v7-empty">当前筛选条件下暂无统计报告一致性检查记录。</div>'}
    `;
  }

  function renderReproTab(data) {
    const facets = getReproFacets(data);
    if (!facets.length) {
      return '<div class="v7-empty">暂未返回 8 维可复现性缺口清单数据。</div>';
    }
    return `
      <div class="v7-facet-grid">
        ${facets.map((f, idx) => {
          const id = f.facet || f.facet_id || f.id || `facet-${idx + 1}`;
          const name = f.label || f.title || f.name || f.facet || `复现要素 ${idx + 1}`;
          const status = String(f.detected_status || f.status || 'not_detected').toLowerCase();
          const tone = (status === 'detected' || status === 'present' || status === 'satisfied' || status === 'pass')
            ? 'tone-success'
            : ((status === 'partial' || status === 'partially_present') ? 'tone-warning' : 'tone-danger');
          const statusLabel = f.status_label || (tone === 'tone-success' ? '已检出' : (tone === 'tone-warning' ? '部分覆盖' : '存在缺口'));
          const paraId = f.matched_paragraph_ids?.[0] || f.paragraph_id || f.locator?.paragraph_id || '';
          const todoKey = `repro|${id}`;
          const isAdded = kqState.addedTodoKeys.has(todoKey);
          const actionText = f.remediation_action || f.actionable_step || f.recommendation || f.action || '';
          return `
            <article class="v7-card">
              <div class="v7-card-head">
                <h3 class="v7-card-title">${esc(name)}</h3>
                <span class="v7-badge ${tone}">${esc(statusLabel)}</span>
              </div>
              <p class="v7-sub" style="color:var(--v7-ink);">${esc(f.finding || f.detail || f.gap_description || f.summary || actionText || '请核对稿件与补充材料是否完整披露该项复现细节。')}</p>
              ${actionText ? `
                <div class="v7-sub"><strong>可执行补齐建议：</strong>${esc(actionText)}</div>
              ` : ''}
              <div class="v7-actions">
                ${paraId ? `<button type="button" class="v7-btn v7-btn-sm v7-btn-subtle" data-v7-kq-jump="${esc(paraId)}">${ICO.locate} 定位 §${esc(paraId)}</button>` : ''}
                ${tone !== 'tone-success' ? `
                  <button type="button" class="v7-btn v7-btn-sm v7-btn-subtle"
                          data-v7-add-repro-todo="${esc(todoKey)}"
                          data-v7-todo-title="${esc(name)}"
                          data-v7-todo-notes="${esc(actionText || f.detail || '')}"
                          ${isAdded ? 'disabled' : ''}>
                    ${isAdded ? '已加入项目待办' : '+ 加入项目待办'}
                  </button>
                ` : ''}
              </div>
            </article>
          `;
        }).join('')}
      </div>
    `;
  }

  function renderDeliverablesTab(data) {
    const items = getDeliverables(data);
    return `
      <div class="v7-banner tone-warning">
        ${ICO.alert}
        <div>
          <strong>重要合规声明：文件存在 ≠ 内容合规</strong>
          <div>投稿交付件核查仅检测必需章节、文件声明与结构要素是否齐全，无法替代作者对内容真实性、伦理审批细节或目标期刊最终格式系统的实质核验。</div>
        </div>
      </div>

      ${items.length ? `
        <div class="v7-table-wrap">
          <table class="v7-table">
            <thead>
              <tr>
                <th>交付件 / 必需声明项</th>
                <th>结构状态</th>
                <th>核查说明与人工复核提示</th>
              </tr>
            </thead>
            <tbody>
              ${items.map(d => {
                const st = String(d.status || 'missing').toLowerCase();
                const isOk = st === 'present' || st === 'detected' || st === 'pass' || st === 'ready';
                const isPartial = st === 'partial' || st === 'needs_review' || st === 'attention' || st === 'structural_warning' || st === 'not_provided' || st === 'not_applicable';
                const tone = isOk ? 'tone-success' : (isPartial ? 'tone-warning' : 'tone-danger');
                const label = d.status_label || (isOk ? '结构已检出（仍需内容复核）' : (st === 'not_applicable' || st === 'not_provided' ? '可选/未提供' : (isPartial ? '需核对/不完整' : '未检出/冲突')));
                return `
                  <tr>
                    <td><strong>${esc(d.label || d.name || d.title || d.deliverable || d.area_id || '交付件')}</strong></td>
                    <td><span class="v7-badge ${tone}">${esc(label)}</span></td>
                    <td>
                      <div>${esc(d.detail || d.summary || d.note || d.reason || '请人工确认该交付件符合目标刊物最新投稿要求。')}</div>
                      ${d.boundary_note || d.action_hint ? `<div class="v7-sub" style="margin-top:3px;">${esc(d.boundary_note || d.action_hint)}</div>` : ''}
                    </td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      ` : '<div class="v7-empty">暂未返回投稿交付件结构核查清单。</div>'}
    `;
  }

  function ensureQualityPanelMounted() {
    const overviewTab = byId('overview-tab');
    if (!overviewTab) return null;
    let panel = byId(QUALITY_PANEL_ID);
    if (!panel) {
      panel = document.createElement('section');
      panel.id = QUALITY_PANEL_ID;
      panel.className = 'v7-panel';
      panel.setAttribute('aria-labelledby', 'v7-quality-title');
    }
    const anchor = byId('v6-venue-plan-panel') || byId('v5-readiness-panel') || byId('overview-body');
    if (anchor && anchor.parentNode === overviewTab) {
      if (anchor.nextElementSibling !== panel) {
        anchor.insertAdjacentElement('afterend', panel);
      }
    } else if (panel.parentNode !== overviewTab) {
      overviewTab.appendChild(panel);
    }
    return panel;
  }

  function renderQualityPanel() {
    const panel = ensureQualityPanelMounted();
    if (!panel) return;

    const data = kqState.qualityData;
    const claimCount = getClaimStrengthItems(data).length;
    const statCount = getStatChecks(data).length;
    const reproCount = getReproFacets(data).length;
    const delivCount = getDeliverables(data).length;

    let bodyContent = '';
    if (kqState.qualityError) {
      bodyContent = `<div class="v7-banner tone-warning" role="status">${ICO.alert}<div><strong>深度质量核查暂不可用</strong><div>${esc(kqState.qualityError)}</div></div></div>`;
    } else if (kqState.qualityLoading && !data) {
      bodyContent = '<div class="v7-empty"><strong>正在执行 V7 深度质量评估…</strong>分析结论强度匹配、统计复算边界、8 维可复现性与投稿交付件结构。</div>';
    } else if (!data) {
      bodyContent = '<div class="v7-empty"><strong>等待稿件载入或点击“运行深度质量审查”</strong>本模块纯本机确定性核查，绝不自动改写原稿。</div>';
    } else if (kqState.qualityTab === 'claim_strength') {
      bodyContent = renderClaimStrengthTab(data);
    } else if (kqState.qualityTab === 'stat_consistency') {
      bodyContent = renderStatConsistencyTab(data);
    } else if (kqState.qualityTab === 'reproducibility') {
      bodyContent = renderReproTab(data);
    } else {
      bodyContent = renderDeliverablesTab(data);
    }

    panel.innerHTML = `
      <div class="v7-head">
        <div class="v7-head-copy">
          <span class="v7-eyebrow">${ICO.scale} Flagship V7 · 深度科研质量审查</span>
          <h2 class="v7-title" id="v7-quality-title">结论强度匹配 · 统计报告复算边界 · 8 维可复现性 · 交付件结构核查</h2>
          <p class="v7-sub">以可解释证据与明确边界替代泛化打分；所有措辞建议仅供审慎参考，绝不自动改写原稿。</p>
        </div>
        <div class="v7-actions">
          <button type="button" class="v7-btn v7-btn-sm v7-btn-primary" id="v7-quality-refresh-btn" ${kqState.qualityLoading ? 'disabled' : ''}>
            ${ICO.refresh} ${kqState.qualityLoading ? '审查中…' : '运行深度质量审查'}
          </button>
        </div>
      </div>
      <div class="v7-body">
        <div class="v7-tabs" role="tablist" aria-label="V7 深度质量审查视图">
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.qualityTab === 'claim_strength'}" data-v7-qtab="claim_strength">
            结论强度与证据匹配 <span class="v7-tab-count">${claimCount}</span>
          </button>
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.qualityTab === 'stat_consistency'}" data-v7-qtab="stat_consistency">
            统计报告一致性 <span class="v7-tab-count">${statCount}</span>
          </button>
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.qualityTab === 'reproducibility'}" data-v7-qtab="reproducibility">
            可复现性缺口清单 <span class="v7-tab-count">${reproCount}</span>
          </button>
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.qualityTab === 'deliverables'}" data-v7-qtab="deliverables">
            投稿交付件结构核查 <span class="v7-tab-count">${delivCount}</span>
          </button>
        </div>
        ${bodyContent}
      </div>
    `;

    byId('v7-quality-refresh-btn')?.addEventListener('click', () => { void refreshQuality(true); });
    panel.querySelectorAll('[data-v7-qtab]').forEach(btn => {
      btn.addEventListener('click', () => {
        kqState.qualityTab = btn.dataset.v7Qtab;
        renderQualityPanel();
      });
    });
    panel.querySelectorAll('[data-v7-claim-class]').forEach(btn => {
      btn.addEventListener('click', () => {
        kqState.claimClassFilter = btn.dataset.v7ClaimClass || 'all';
        renderQualityPanel();
      });
    });
    panel.querySelectorAll('[data-v7-stat-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        kqState.statBoundaryFilter = btn.dataset.v7StatFilter || 'all';
        renderQualityPanel();
      });
    });
    panel.querySelectorAll('[data-v7-kq-jump]').forEach(btn => {
      btn.addEventListener('click', () => jumpToParagraph(btn.dataset.v7KqJump));
    });
    panel.querySelectorAll('[data-v7-copy-suggestion]').forEach(btn => {
      btn.addEventListener('click', () => { void copyText(btn.dataset.v7CopySuggestion || ''); });
    });
    panel.querySelectorAll('[data-v7-add-repro-todo]').forEach(btn => {
      btn.addEventListener('click', () => {
        void addFacetTodo(btn.dataset.v7AddReproTodo, btn.dataset.v7TodoTitle, btn.dataset.v7TodoNotes);
      });
    });
  }

  /* =========================================================================
   * Render: #v7-project-knowledge-panel
   * ========================================================================= */
  function ensureKnowledgePanelMounted() {
    let panel = byId(KNOWLEDGE_PANEL_ID);
    if (!panel) {
      panel = document.createElement('section');
      panel.id = KNOWLEDGE_PANEL_ID;
      panel.className = 'v7-panel';
      panel.setAttribute('aria-labelledby', 'v7-knowledge-title');
    }

    // Priority: #workspace-projects-hub -> #v6-workspace-hub -> graceful fallback to #overview-tab
    const primaryHost = byId('workspace-projects-hub') || byId('v6-workspace-hub');
    if (primaryHost) {
      if (panel.parentNode !== primaryHost) primaryHost.appendChild(panel);
      return panel;
    }

    const overviewTab = byId('overview-tab');
    if (!overviewTab) return null;
    const qualityPanel = byId(QUALITY_PANEL_ID);
    if (qualityPanel && qualityPanel.parentNode === overviewTab) {
      if (qualityPanel.nextElementSibling !== panel) {
        qualityPanel.insertAdjacentElement('afterend', panel);
      }
    } else if (panel.parentNode !== overviewTab) {
      overviewTab.appendChild(panel);
    }
    return panel;
  }

  function renderAssetsTab(space) {
    const assets = Array.isArray(space?.assets || space?.papers || space?.manuscripts)
      ? (space.assets || space.papers || space.manuscripts)
      : [];
    if (!assets.length) {
      return '<div class="v7-empty"><strong>当前科研项目尚未关联多篇稿件资产</strong>可在“复审记录 → 科研项目空间”关联多份修订稿、对照稿或补充材料，随后在此执行跨论文一致性核查。</div>';
    }
    return `
      <div class="v7-table-wrap">
        <table class="v7-table">
          <thead>
            <tr>
              <th>稿件 / 资产标题</th>
              <th>项目角色与版本</th>
              <th>关键指标 / 状态</th>
              <th>SHA-256 指纹</th>
            </tr>
          </thead>
          <tbody>
            ${assets.map(a => `
              <tr>
                <td>
                  <strong>${esc(a.title || a.manuscript_title || a.name || a.asset_id || '未命名资产')}</strong>
                  ${a.notes || a.summary ? `<div class="v7-sub">${esc(a.notes || a.summary)}</div>` : ''}
                </td>
                <td>
                  <span class="v7-badge tone-accent">${esc(a.role_label || a.role || '稿件')}</span>
                  ${a.version ? `<span class="v7-badge v7-badge-mono">v${esc(a.version)}</span>` : ''}
                </td>
                <td>${esc(a.audit_summary || a.status || '已纳入项目空间')}</td>
                <td class="v7-mono">${a.sha256 || a.input_hash ? esc(String(a.sha256 || a.input_hash).slice(0, 16)) + '…' : '—'}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderCrossCheckTab(space) {
    const cc = kqState.crossCheckData || space?.cross_check || {};
    const rows = Array.isArray(cc.differences || cc.matrix || cc.comparisons || cc.items || cc.findings)
      ? (cc.differences || cc.matrix || cc.comparisons || cc.items || cc.findings)
      : [];

    const filtered = kqState.matrixFilter === 'all'
      ? rows
      : rows.filter(r => normMatrixCategory(r.difference_classification || r.classification || r.category || r.conflict_type) === kqState.matrixFilter);

    return `
      <div class="v7-toolbar">
        <div class="v7-filter-group" role="group" aria-label="按跨论文差异归类筛选">
          ${[
            ['all', `全部 (${rows.length})`],
            ['true_conflict', '真实冲突'],
            ['different_study_phase', '不同研究阶段'],
            ['different_cohort_or_sample', '不同样本队列'],
            ['different_statistical_definition', '不同统计口径'],
          ].map(([k, lbl]) => `
            <button type="button" class="v7-seg-btn ${kqState.matrixFilter === k ? 'is-active' : ''}"
                    data-v7-matrix-filter="${esc(k)}">${esc(lbl)}</button>
          `).join('')}
        </div>
        <button type="button" class="v7-btn v7-btn-sm v7-btn-primary" id="v7-run-crosscheck-btn" ${kqState.crossCheckLoading ? 'disabled' : ''}>
          ${ICO.refresh} ${kqState.crossCheckLoading ? '核查中…' : '执行跨论文一致性核查'}
        </button>
      </div>

      ${kqState.crossCheckError ? `<div class="v7-banner tone-warning">${ICO.alert}<div>${esc(kqState.crossCheckError)}</div></div>` : ''}

      ${filtered.length ? `
        <div class="v7-table-wrap">
          <table class="v7-table">
            <thead>
              <tr>
                <th>对照维度 / 指标</th>
                <th>稿件 A</th>
                <th>稿件 B</th>
                <th>差异性质判定</th>
                <th>依据说明</th>
              </tr>
            </thead>
            <tbody>
              ${filtered.map(r => {
                const cKey = normMatrixCategory(r.difference_classification || r.classification || r.category || r.conflict_type);
                const cMeta = CROSS_PAPER_DIFF_META[cKey] || CROSS_PAPER_DIFF_META.different_statistical_definition;
                const ma = r.manuscript_a || {};
                const mb = r.manuscript_b || {};
                return `
                  <tr>
                    <td><strong>${esc(r.dimension || r.metric || r.topic || '指标对照')}</strong></td>
                    <td>
                      <div class="v7-sub">${esc(ma.title || r.paper_a_title || r.paper_a || '稿件 A')}${ma.locator ? ` (${esc(ma.locator)})` : ''}</div>
                      <div class="v7-mono">${esc(ma.value ?? r.value_a ?? r.claim_a ?? '—')}</div>
                    </td>
                    <td>
                      <div class="v7-sub">${esc(mb.title || r.paper_b_title || r.paper_b || '稿件 B')}${mb.locator ? ` (${esc(mb.locator)})` : ''}</div>
                      <div class="v7-mono">${esc(mb.value ?? r.value_b ?? r.claim_b ?? '—')}</div>
                    </td>
                    <td><span class="v7-badge ${cMeta.tone}">${esc(cMeta.label)}</span></td>
                    <td>
                      <div>${esc(r.explanation || r.rationale || r.reason || '已区分真实冲突与口径/阶段/队列差异。')}</div>
                      ${r.recommendation ? `<div class="v7-sub" style="margin-top:3px;">建议：${esc(r.recommendation)}</div>` : ''}
                    </td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      ` : '<div class="v7-empty"><strong>暂无跨论文一致性对照记录</strong>点击“执行跨论文一致性核查”，系统将严格区分真实冲突、不同研究阶段、不同样本队列与不同统计口径。</div>'}
    `;
  }

  function renderMemoryTab(space) {
    const rawMemories = Array.isArray(space?.memories || space?.memory_records || space?.confirmed_facts)
      ? (space.memories || space.memory_records || space.confirmed_facts)
      : [];
    const confirmedFacts = rawMemories.filter(m => {
      const mt = String(m.memory_type || m.record_kind || m.status || 'confirmed_fact').toLowerCase();
      const actor = String(m.actor || 'author').toLowerCase();
      const downgraded = Boolean(m.blocked_from_confirmed_fact || m.metadata?.gate_downgraded);
      return !downgraded && !mt.includes('blocked') && !(actor !== 'author' && mt === 'hypothesis');
    });
    const blockedItems = [
      ...(Array.isArray(space?.blocked_model_inferences) ? space.blocked_model_inferences : []),
      ...rawMemories.filter(m => {
        const mt = String(m.memory_type || m.record_kind || m.status || '').toLowerCase();
        const actor = String(m.actor || 'author').toLowerCase();
        return Boolean(m.blocked_from_confirmed_fact || m.metadata?.gate_downgraded || mt.includes('blocked') || (actor !== 'author' && mt === 'hypothesis'));
      }),
    ];

    return `
      <div class="v7-banner tone-agent">
        ${ICO.lock}
        <div>
          <strong>可溯源记忆写入闸门：模型推断严格禁止写入 <code>confirmed_fact</code></strong>
          <div>仅作者显式核实并签名确认的条目可进入项目可溯源事实库；模型生成的推测或候选结论将被自动隔离并标注 <code>model_inference_blocked</code>。</div>
        </div>
      </div>

      <form class="v7-card v7-card-subtle" id="v7-memory-form">
        <div class="v7-card-head">
          <h3 class="v7-card-title">录入作者确认事实（confirmed_fact）</h3>
          <span class="v7-badge tone-success">需作者显式确认</span>
        </div>
        <div class="v7-form-grid">
          <div class="v7-field">
            <label for="v7-mem-title">事实标题</label>
            <input id="v7-mem-title" name="fact_title" class="v7-input" type="text" maxlength="120" placeholder="例如：主队列样本量与纳入标准">
          </div>
          <div class="v7-field">
            <label for="v7-mem-type">事实类别</label>
            <select id="v7-mem-type" name="fact_type" class="v7-select">
              <option value="experimental_fact">实验设定与样本队列</option>
              <option value="metric_definition">统计口径与指标定义</option>
              <option value="revision_decision">作者修订决策</option>
              <option value="venue_requirement">期刊规范口径</option>
            </select>
          </div>
          <div class="v7-field">
            <label for="v7-mem-source">溯源位置 / 依据文件</label>
            <input id="v7-mem-source" name="source_ref" class="v7-input" type="text" maxlength="200" placeholder="例如：稿件 v2 §P4 / data/cohort_summary.csv">
          </div>
        </div>
        <div class="v7-field">
          <label for="v7-mem-content">确认事实陈述（必填）</label>
          <textarea id="v7-mem-content" name="fact_content" class="v7-textarea" maxlength="1200" required placeholder="输入经作者核对无误的研究事实，供项目内多篇论文一致引用…"></textarea>
        </div>
        <div class="v7-field">
          <label for="v7-mem-quote">逐字原文摘录（可选，用于溯源锚定）</label>
          <input id="v7-mem-quote" name="evidence_quote" class="v7-input" type="text" maxlength="400" placeholder="粘贴对应原稿逐字句段…">
        </div>
        <div class="v7-toolbar">
          <label class="v7-check-label">
            <input type="checkbox" name="author_confirm" required>
            <span>我已人工核实上述事实及其来源，同意作为 <code>confirmed_fact</code> 写入本项目记忆</span>
          </label>
          <button type="submit" class="v7-btn v7-btn-sm v7-btn-primary" ${kqState.memoryBusy ? 'disabled' : ''}>
            ${kqState.memoryBusy ? '保存中…' : '确认并写入项目记忆'}
          </button>
        </div>
        ${kqState.memoryFeedback ? `
          <div class="v7-banner ${kqState.memoryFeedbackIsError ? 'tone-danger' : 'tone-success'}" role="status">
            <div>${esc(kqState.memoryFeedback)}</div>
          </div>
        ` : ''}
      </form>

      <div class="v7-memory-list">
        <div class="v7-toolbar">
          <strong style="font-size:13.5px;">已确认项目事实 (${confirmedFacts.length})</strong>
          <span class="v7-badge tone-success">Author Confirmed Only</span>
        </div>
        ${confirmedFacts.length ? confirmedFacts.map(m => `
          <article class="v7-memory-item">
            <div class="v7-card-head">
              <strong>${esc(m.title || m.memory_type || m.fact_type || '项目确认事实')}</strong>
              <div class="v7-badge-row">
                <span class="v7-badge tone-success">${esc(m.memory_type || 'confirmed_fact')}</span>
                ${m.actor ? `<span class="v7-badge">${esc(m.actor)}</span>` : ''}
                ${m.source_locator || m.source_ref ? `<span class="v7-badge v7-badge-mono">${esc(m.source_locator || m.source_ref)}</span>` : ''}
              </div>
            </div>
            <div>${esc(m.content || m.statement || '')}</div>
            ${m.evidence_quote ? `<blockquote class="v7-quote">“${esc(m.evidence_quote)}”</blockquote>` : ''}
            ${m.sha256 ? `<span class="v7-hash-chip">SHA-256: ${esc(String(m.sha256).slice(0, 16))}…</span>` : ''}
          </article>
        `).join('') : '<div class="v7-empty">尚无作者确认的项目事实，可通过上方表单录入。</div>'}
      </div>

      ${blockedItems.length ? `
        <details class="v7-details" open>
          <summary>
            <span>已隔离的模型推断候选（${blockedItems.length} 条 · 禁止写入 confirmed_fact）</span>
            <span class="v7-badge tone-danger">模型推断已阻断</span>
          </summary>
          <div class="v7-details-body">
            ${blockedItems.map(b => `
              <article class="v7-memory-item is-blocked">
                <div class="v7-card-head">
                  <strong>${esc(b.title || '未确认模型候选')}</strong>
                  <span class="v7-badge tone-danger">blocked: model_inference</span>
                </div>
                <div class="v7-sub">${esc(b.content || b.statement || '')}</div>
                <div class="v7-sub">拦截原因：${esc(b.block_reason || '模型推断禁止自动写入 confirmed_fact，须由作者独立核实后手动确认。')}</div>
              </article>
            `).join('')}
          </div>
        </details>
      ` : ''}
    `;
  }

  function renderKnowledgePanel() {
    const panel = ensureKnowledgePanelMounted();
    if (!panel) return;

    const space = kqState.spaceData;
    const assetsCount = Array.isArray(space?.assets || space?.papers || space?.manuscripts)
      ? (space.assets || space.papers || space.manuscripts).length
      : 0;
    const cc = kqState.crossCheckData || space?.cross_check || {};
    const matrixCount = Array.isArray(cc.differences || cc.matrix || cc.comparisons || cc.items)
      ? (cc.differences || cc.matrix || cc.comparisons || cc.items).length
      : 0;
    const memCount = Array.isArray(space?.memories || space?.memory_records || space?.confirmed_facts)
      ? (space.memories || space.memory_records || space.confirmed_facts).length
      : 0;

    let bodyHtml = '';
    if (kqState.spaceError) {
      bodyHtml = `<div class="v7-banner tone-warning" role="status">${ICO.alert}<div><strong>项目知识空间提示</strong><div>${esc(kqState.spaceError)}</div></div></div>`;
    } else if (kqState.spaceLoading && !space) {
      bodyHtml = '<div class="v7-empty"><strong>正在加载项目级科研知识空间…</strong>同步多论文资产、跨论文一致性矩阵与可溯源研究记忆。</div>';
    } else if (kqState.knowledgeTab === 'assets') {
      bodyHtml = renderAssetsTab(space);
    } else if (kqState.knowledgeTab === 'cross_check') {
      bodyHtml = renderCrossCheckTab(space);
    } else {
      bodyHtml = renderMemoryTab(space);
    }

    panel.innerHTML = `
      <div class="v7-head">
        <div class="v7-head-copy">
          <span class="v7-eyebrow">${ICO.database} Flagship V7 · 项目级科研知识空间</span>
          <h2 class="v7-title" id="v7-knowledge-title">多论文资产 · 跨论文一致性矩阵 · 可溯源项目研究记忆</h2>
          <p class="v7-sub">显式区分真实冲突与不同研究阶段/样本队列/统计口径差异；模型推断严格禁止写入 <code>confirmed_fact</code>。</p>
        </div>
        <div class="v7-actions">
          <span class="v7-badge tone-accent">项目 ID: ${esc(getActiveProjectId() || 'default')}</span>
          <button type="button" class="v7-btn v7-btn-sm" id="v7-space-refresh-btn" ${kqState.spaceLoading ? 'disabled' : ''}>
            ${ICO.refresh} 刷新空间
          </button>
        </div>
      </div>
      <div class="v7-body">
        <div class="v7-tabs" role="tablist" aria-label="项目知识空间视图">
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.knowledgeTab === 'assets'}" data-v7-ktab="assets">
            ${ICO.folder} 多论文资产 <span class="v7-tab-count">${assetsCount}</span>
          </button>
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.knowledgeTab === 'cross_check'}" data-v7-ktab="cross_check">
            跨论文一致性矩阵 <span class="v7-tab-count">${matrixCount}</span>
          </button>
          <button type="button" class="v7-tab" role="tab" aria-selected="${kqState.knowledgeTab === 'memory'}" data-v7-ktab="memory">
            可溯源项目研究记忆 <span class="v7-tab-count">${memCount}</span>
          </button>
        </div>
        ${bodyHtml}
      </div>
    `;

    byId('v7-space-refresh-btn')?.addEventListener('click', () => { void refreshProjectSpace(true); });
    panel.querySelectorAll('[data-v7-ktab]').forEach(btn => {
      btn.addEventListener('click', () => {
        kqState.knowledgeTab = btn.dataset.v7Ktab;
        renderKnowledgePanel();
      });
    });
    panel.querySelectorAll('[data-v7-matrix-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        kqState.matrixFilter = btn.dataset.v7MatrixFilter || 'all';
        renderKnowledgePanel();
      });
    });
    byId('v7-run-crosscheck-btn')?.addEventListener('click', () => { void runCrossCheck(); });
    byId('v7-memory-form')?.addEventListener('submit', ev => {
      ev.preventDefault();
      void submitConfirmedFact(ev.currentTarget);
    });
  }

  /* =========================================================================
   * Lifecycle & Lazy Observers
   * ========================================================================= */
  function isKnowledgeVisible() {
    const hub = byId('workspace-projects-hub') || byId('v6-workspace-hub');
    if (hub && !hub.hidden) return true;
    const overview = byId('overview-tab');
    return Boolean(overview && !overview.hidden);
  }

  function scheduleRefresh(delayMs = 180) {
    if (kqState.debounceTimer) clearTimeout(kqState.debounceTimer);
    kqState.debounceTimer = setTimeout(() => {
      kqState.debounceTimer = null;
      const overview = byId('overview-tab');
      if (overview && !overview.hidden) {
        ensureQualityPanelMounted();
        void refreshQuality(false);
      }
      if (isKnowledgeVisible()) {
        ensureKnowledgePanelMounted();
        void refreshProjectSpace(false);
      }
    }, delayMs);
  }

  function init() {
    ensureQualityPanelMounted();
    ensureKnowledgePanelMounted();
    renderQualityPanel();
    renderKnowledgePanel();

    const overviewTab = byId('overview-tab');
    if (overviewTab && typeof MutationObserver === 'function' && !kqState.overviewObserver) {
      kqState.overviewObserver = new MutationObserver(() => {
        if (!overviewTab.hidden) {
          ensureQualityPanelMounted();
          ensureKnowledgePanelMounted();
          scheduleRefresh(140);
        }
      });
      kqState.overviewObserver.observe(overviewTab, {attributes: true, attributeFilter: ['hidden']});
    }

    if (overviewTab && !overviewTab.hidden) {
      scheduleRefresh(120);
    }

    window.addEventListener('lunheng:state', () => {
      scheduleRefresh(200);
    });
    window.addEventListener('lunheng:project-changed', () => {
      kqState.spaceLastKey = '';
      if (isKnowledgeVisible()) {
        void refreshProjectSpace(true);
      }
    });
  }

  window.lunhengV7KnowledgeQuality = {
    refreshQuality,
    refreshProjectSpace,
    runCrossCheck,
    getState: () => ({...kqState}),
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();
