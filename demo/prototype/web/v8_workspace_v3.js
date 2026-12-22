'use strict';
(() => {
  const ROOT_ID = 'workspace-v3-tab';
  const STORAGE_KEY_DRAFTS = 'lunheng.v8.workspace_v3.drafts.v1';
  const STORAGE_KEY_PROGRESS = 'lunheng.v8.workspace_v3.progress.v1';

  const API = Object.freeze({
    pipeline: '/api/v8/workspace/pipeline',
    impact: '/api/v8/workspace/impact',
    readiness: '/api/v8/workspace/readiness',
    explain: '/api/v8/workspace/explain',
    memory: '/api/v8/workspace/memory',
    publicPapers: '/api/v8/workspace/public-papers',
    tickets: '/api/v8/tickets',
    qualityAnalyze: '/api/v8/quality/analyze',
    qualityReport: '/api/v8/quality/report',
    qualityRules: '/api/v8/quality/rules',
    qualityCandidates: '/api/v8/quality/rules/candidates',
    expertsRoute: '/api/v8/experts/route',
    expertsExecute: '/api/v8/experts/execute',
    expertsCounter: '/api/v8/experts/counter-review',
    expertsTraces: '/api/v8/experts/traces',
    expertsBudget: '/api/v8/experts/budget',
    traceExplorer: '/api/v8/trace/explorer',
    judgmentPanel: '/api/v8/trace/judgment-panel',
    traceEfficiency: '/api/v8/trace/efficiency',
    demo12Act: '/api/v8/trace/demo-12act',
    demoSessions: '/api/v8/trace/demo-sessions',
    tasks: '/api/v8/tasks',
    tasksFollowups: '/api/v8/tasks/followups',
    tasksExperience: '/api/v8/tasks/experience',
    tasksExperienceRollback: '/api/v8/tasks/experience/rollback',
    modelResilience: '/api/v8/model-resilience',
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
    reader: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v18H6.5A2.5 2.5 0 0 1 4 18.5z"/><path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H12v18h5.5a2.5 2.5 0 0 0 2.5-2.5z"/></svg>',
    ticket: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M8 10h8M8 14h5"/></svg>',
    experts: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2.5"/><path d="M3 19a6 6 0 0 1 12 0M14 19a4.5 4.5 0 0 1 7 0"/></svg>',
    quality: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9.5 12l1.8 1.8L15 10"/></svg>',
    play: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
    search: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/></svg>',
    back: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>',
    fwd: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18l6-6-6-6"/></svg>',
    bell: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8"/><path d="M10.3 20a2 2 0 0 0 3.4 0"/></svg>',
    diff: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v18M4 8h5M6.5 5.5v5M15 16h5"/></svg>',
    trace: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="6" r="2.2"/><circle cx="19" cy="6" r="2.2"/><circle cx="12" cy="18" r="2.2"/><path d="M7.2 6h9.6M6.3 7.8l4.5 8.2M17.7 7.8l-4.5 8.2"/></svg>',
    tasks: '<svg class="v8w-ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 9h8M8 13h5M8 17h3"/><circle cx="17" cy="15" r="2"/></svg>',
  });

  const STATE_EXPLANATIONS_ZH = Object.freeze({
    'Detected': '引擎已识别潜在科研质量/证据疑点，待进一步分诊或由作者审阅。',
    'Needs Triage': '需结合研究设计与上下文确认优先级或分配专项专家复核。',
    'Under Investigation': '专家/规则引擎正在汇集逐字原文与跨章节证据。',
    'Counter-Review Requested': '已触发五阶段独立反证机制，正在构建反方假设与边界检验。',
    'Disputed': '存在未决专家分歧（严禁简单多数决覆盖），需作者结合原始数据裁决。',
    'Awaiting Author': '等待作者定位原文后提交实质正文修订或附证据驳回；模型永不可关闭此状态。',
    'Revision Submitted': '作者已提交修订文本与回应，等待定向确定性复核。',
    'Rechecking': '正在按 Scientific Revision Impact Graph 执行最小必要定向复核。',
    'Resolved': '终态：已通过定向证据复核并由作者本人显式确认关闭（禁止直接撤销）。',
    'Unresolved': '定向复核未通过或仅提交口头说明未改正文，问题保持未解决。',
    'Rejected with Evidence': '作者已提供可复核反证或原始记录说明驳回此提示，已记入审计链。',
    'Deferred': '作者明确延后处理（例如待外部实验补充），将继续保留在投稿就绪提示中。',
  });

  const DISCIPLINE_LABELS = Object.freeze({
    auto: '自动识别学科',
    clinical: '临床医学与公共卫生',
    biomedical: '生物医学与生命科学',
    engineering_cs: '工程与计算机科学',
    physical_chem_materials: '物理、化学与材料科学',
    social_psych: '社会科学与心理学',
  });

  const RISK_TONE = Object.freeze({
    critical: 'tone-danger',
    high: 'tone-danger',
    medium: 'tone-warning',
    low: 'tone-info',
    info: 'tone-info',
  });

  const STATUS_TONE = Object.freeze({
    'Detected': 'tone-info',
    'Needs Triage': 'tone-warning',
    'Under Investigation': 'tone-accent',
    'Counter-Review Requested': 'tone-warning',
    'Disputed': 'tone-danger',
    'Awaiting Author': 'tone-warning',
    'Revision Submitted': 'tone-info',
    'Rechecking': 'tone-accent',
    'Resolved': 'tone-success',
    'Unresolved': 'tone-danger',
    'Rejected with Evidence': 'tone-info',
    'Deferred': 'tone-info',
  });

  const TASK_STATUS_TONE = Object.freeze({
    pending: 'tone-info',
    planning: 'tone-info',
    running: 'tone-accent',
    awaiting_human: 'tone-warning',
    paused: 'tone-warning',
    recoverable: 'tone-warning',
    completed: 'tone-success',
    failed: 'tone-danger',
    cancelled: '',
  });

  /* Built-in real multi-discipline manuscript presets for instant end-to-end demonstration */
  const PRESET_DOCUMENTS = Object.freeze({
    clinical_rct_demo: {
      label: '示例 1：临床多中心试验稿（含因果越界与统计口径风险）',
      discipline: 'clinical',
      doc: {
        manuscript: {
          title: 'CardioShield-Observational Cohort and Biomarker Subgroup Evaluation',
          paragraphs: [
            {
              id: 'p1',
              section: 'Abstract',
              text: 'In this retrospective observational cohort of 120 patients (n=60 in treatment group and n=55 in control group), CardioShield definitively proves that early biomarker-guided therapy reduces 30-day mortality across all cardiovascular populations (p = 0.038).',
            },
            {
              id: 'p2',
              section: 'Methods',
              text: 'We reviewed electronic health records from two regional clinics between 2023 and 2025. Patients were stratified into 14 post-hoc subgroup analyses without multiplicity adjustment or pre-registered protocol. Missing follow-up records were excluded by complete-case deletion without sensitivity analysis.',
            },
            {
              id: 'p3',
              section: 'Results',
              text: 'The primary composite endpoint did not reach statistical significance (HR 0.89, p = 0.24), whereas one exploratory post-hoc subgroup (18/60, 35.0%) showed nominal p = 0.038 without confidence intervals or effect size reporting.',
            },
            {
              id: 'p4',
              section: 'Discussion',
              text: 'Despite the small observational sample and absence of randomization, our results clearly demonstrate causal efficacy and universally establish CardioShield as first-line standard of care.',
            },
          ],
        },
        experiment: {
          sites: ['Site-A', 'Site-B'],
          train_ids: [],
          test_rows: [],
        },
        references: [
          {id: 'R1', title: 'CONSORT 2010 Statement', doi: '10.1136/bmj.c332', year: 2010},
        ],
      },
    },
    eng_cs_demo: {
      label: '示例 2：计算机视觉评测稿（含数据泄露与消融缺口风险）',
      discipline: 'engineering_cs',
      doc: {
        manuscript: {
          title: 'HyperGraphFormer: Universal Zero-Shot Medical Segmentation',
          paragraphs: [
            {
              id: 'p1',
              section: 'Abstract',
              text: 'HyperGraphFormer achieves 96.8% Dice accuracy and conclusively proves universal generalization across all clinical imaging modalities.',
            },
            {
              id: 'p2',
              section: 'Methods',
              text: 'Feature normalization statistics and hyperparameter tuning were computed over the full combined dataset prior to train-test split. Only a single random seed was evaluated and baseline hyperparameters were kept at default values.',
            },
            {
              id: 'p3',
              section: 'Results',
              text: 'Table 1 reports 95.1% mean Dice on the test split (N=48 scans), while the abstract reports 96.8%. No confidence interval, runtime hardware specification, or ablation study was reported.',
            },
            {
              id: 'p4',
              section: 'Conclusion',
              text: 'Our architecture universally solves medical image segmentation and guarantees clinical deployment safety without further external validation.',
            },
          ],
        },
        experiment: {
          sites: ['Hospital-1'],
          train_ids: ['case_01', 'case_02', 'case_03'],
          test_rows: [{id: 'case_03', score: 0.951}],
        },
        references: [],
      },
    },
    social_psych_demo: {
      label: '示例 3：社会心理学问卷研究（含相关性写因果与构念效度缺口）',
      discipline: 'social_psych',
      doc: {
        manuscript: {
          title: 'Digital Reading Habits and Adolescent Cognitive Empathy',
          paragraphs: [
            {
              id: 'p1',
              section: 'Abstract',
              text: 'Based on a cross-sectional online survey of 42 university undergraduates, short-video usage directly causes irreversible decline in cognitive empathy across all age groups (r = -0.31, p = 0.044).',
            },
            {
              id: 'p2',
              section: 'Methods',
              text: 'Participants completed a self-designed 5-item questionnaire without psychometric reliability (Cronbach alpha) or factor validity checks. No IRB ethics approval or informed consent procedure was mentioned.',
            },
            {
              id: 'p3',
              section: 'Results',
              text: 'Among 12 exploratory correlations tested without Bonferroni or FDR correction, one correlation reached p = 0.044. Missing responses (22%) were dropped without checking missingness mechanism.',
            },
            {
              id: 'p4',
              section: 'Conclusion',
              text: 'These findings definitively prove causal neurological harm from short-video exposure and warrant immediate nationwide policy bans.',
            },
          ],
        },
        experiment: {sites: [], train_ids: [], test_rows: []},
        references: [],
      },
    },
  });

  const ws = {
    mounted: false,
    initialized: false,
    activeTab: 'reader', // reader | tickets | experts | quality | trace
    projectId: 'v8_round2_workspace_default',
    docSource: 'clinical_rct_demo', // current_workbench | clinical_rct_demo | eng_cs_demo | social_psych_demo | qasper_2021 | scifact_2020
    disciplineOverride: 'auto',
    venueTemplateId: 'generic_preprint_v1',

    // Active manuscript & original baseline for Diff / Impact / Recheck
    originalDoc: null,
    currentDoc: null,
    manuscriptKey: '',
    publicPaperAttribution: null,
    publicPaperLoading: false,

    // Pipeline & Module Data (100% live backend responses)
    pipelineBusy: false,
    pipelineError: '',
    lastPipelineStage: '',
    lastElapsedMs: null,
    qualityAnalysis: null,
    qualityReport: null,
    qualityRules: null,
    qualityCandidates: null,
    expertResult: null,
    expertRoutePreview: null,
    counterReviewDirect: null,
    budgetStatus: null,
    tickets: [],
    ticketStates: [],
    ticketLabelsZh: {},
    allowedTransitions: {},
    ticketAggregation: null,
    ticketAuditChain: null,
    explainCardsByTicket: {},
    judgmentPanelsByTicket: {},
    submissionReadiness: null,
    decisionMemory: null,
    revisionImpact: null,
    evidenceNetworkSummary: null,

    // Round 3 Agent Trace Explorer, Efficiency Audit & 12-Act Demo state
    traceExplorerData: null,
    efficiencyAuditData: null,
    demo12ActMode: 'normal_offline_deterministic',
    demo12ActResult: null,
    pipelineOrchestration: null,
    traceBusy: false,
    traceFeedback: '',
    demoMarkdownOpen: false,

    // Round 4 Long-Running Task Center, Proactive Follow-ups & Governed Experience state
    longTasks: [],
    selectedLongTaskId: '',
    taskAuditChain: null,
    proactiveFollowups: null,
    governedExperience: null,
    modelResilienceView: null,
    taskGoalInput: '执行全链路科研质量核查、多专家独立反证与工单同步（WAL 可恢复）',
    taskBusy: false,
    taskFeedback: '',

    // Reader V3 UI state
    tocCollapsed: false,
    readerRatio: 'balanced', // balanced | reading | review
    readerSearch: '',
    searchHitIndex: 0,
    diffViewMode: 'inline', // inline | split
    readerParaFilter: 'all', // all | issues | edited
    readerRightMode: 'tickets', // tickets | revision | explain
    activeParagraphId: '',
    savedScrollTop: 0,
    jumpHistory: [],
    jumpIndex: -1,
    selectionText: '',
    selectionParagraphId: '',
    revisionParaId: '',
    revisionDraftText: '',
    revisionAuthorResponse: '',
    revisionAuthorConfirmed: true,
    revisionBusy: false,
    revisionNotice: '',
    recoveredDraftBanner: false,

    // Ticket V2 UI state
    ticketFilterStatus: '',
    ticketFilterRisk: '',
    ticketFilterSection: '',
    ticketAwaitingOnly: false,
    ticketDisputeOnly: false,
    ticketSortBy: 'risk',
    selectedTicketId: '',
    ticketActionNote: '',
    ticketBusy: false,
    ticketFeedback: '',
    showCreateTicketForm: false,
    newTicketTitle: '',
    newTicketRisk: 'medium',
    newTicketSection: 'Methods',
    newTicketParagraphId: '',
    newTicketQuote: '',

    // Expert Workspace UI state
    expertQuestion: '',
    expertIssue: '',
    expertRisk: 'high',
    expertBusy: false,
    expertFeedback: '',

    // Quality Dashboard UI state
    ruleDisciplineFilter: '',
    ruleBusy: false,
    ruleFeedback: '',
    qualityReportOpen: false,

    // Unified Notification Center
    notifications: [],
    notifOpen: false,
  };

  function encodeJson(obj) {
    if (typeof lunhengJSON !== 'undefined' && lunhengJSON && typeof lunhengJSON.stringify === 'function') {
      return lunhengJSON.stringify(obj);
    }
    return JSON.stringify(obj);
  }

  function cloneDoc(doc) {
    return JSON.parse(JSON.stringify(doc));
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

  function pushNotif(level, title, detail = '') {
    ws.notifications.unshift({
      id: `n_${Date.now()}_${Math.random().toString(16).slice(2, 6)}`,
      level,
      title,
      detail,
      at: new Date().toLocaleTimeString('zh-CN', {hour12: false}),
    });
    if (ws.notifications.length > 30) ws.notifications.length = 30;
    renderStatusAndNotifs();
  }

  function getDocParagraphs(doc) {
    return Array.isArray(doc?.manuscript?.paragraphs) ? doc.manuscript.paragraphs : [];
  }

  function resolveDocumentFromSource(srcKey) {
    if (srcKey === 'current_workbench' && typeof state !== 'undefined' && state?.input?.manuscript?.paragraphs?.length) {
      return {
        doc: cloneDoc(state.input),
        discipline: 'auto',
      };
    }
    const preset = PRESET_DOCUMENTS[srcKey] || PRESET_DOCUMENTS.clinical_rct_demo;
    return {
      doc: cloneDoc(preset.doc),
      discipline: preset.discipline || 'auto',
    };
  }

  /* Auto-save & Draft Recovery (Section 5.5) */
  function saveDraftToLocal() {
    if (!ws.manuscriptKey) return;
    try {
      const map = JSON.parse(localStorage.getItem(STORAGE_KEY_DRAFTS) || '{}');
      map[ws.manuscriptKey] = {
        savedAt: new Date().toISOString(),
        revisionParaId: ws.revisionParaId,
        revisionDraftText: ws.revisionDraftText,
        revisionAuthorResponse: ws.revisionAuthorResponse,
        activeParagraphId: ws.activeParagraphId,
        editedParagraphs: getDocParagraphs(ws.currentDoc).reduce((acc, p) => {
          const orig = getDocParagraphs(ws.originalDoc).find(x => x.id === p.id);
          if (orig && orig.text !== p.text) acc[p.id] = p.text;
          return acc;
        }, {}),
      };
      localStorage.setItem(STORAGE_KEY_DRAFTS, JSON.stringify(map));
    } catch (_) {}
  }

  function loadDraftFromLocal(mkey) {
    try {
      const map = JSON.parse(localStorage.getItem(STORAGE_KEY_DRAFTS) || '{}');
      return map[mkey] || null;
    } catch (_) {
      return null;
    }
  }

  function clearDraftFromLocal(mkey) {
    try {
      const map = JSON.parse(localStorage.getItem(STORAGE_KEY_DRAFTS) || '{}');
      delete map[mkey];
      localStorage.setItem(STORAGE_KEY_DRAFTS, JSON.stringify(map));
    } catch (_) {}
  }

  function saveReadingProgress() {
    if (!ws.manuscriptKey) return;
    try {
      const map = JSON.parse(localStorage.getItem(STORAGE_KEY_PROGRESS) || '{}');
      const leftScroll = byId('v8w-left-scroll')?.scrollTop;
      if (typeof leftScroll === 'number') ws.savedScrollTop = leftScroll;
      map[ws.manuscriptKey] = {
        activeParagraphId: ws.activeParagraphId,
        activeTab: ws.activeTab,
        readerRatio: ws.readerRatio,
        scrollTop: ws.savedScrollTop || 0,
        updatedAt: new Date().toISOString(),
      };
      localStorage.setItem(STORAGE_KEY_PROGRESS, JSON.stringify(map));
    } catch (_) {}
  }

  function applyDocumentObject(srcKey, docObj, discipline, {attribution = null, checkDraft = true} = {}) {
    ws.docSource = srcKey;
    ws.originalDoc = cloneDoc(docObj);
    ws.currentDoc = cloneDoc(docObj);
    ws.publicPaperAttribution = attribution;
    ws.disciplineOverride = discipline || 'auto';
    ws.manuscriptKey = String(ws.currentDoc.manuscript?.title || srcKey).slice(0, 120);
    const paras = getDocParagraphs(ws.currentDoc);
    ws.activeParagraphId = paras[0]?.id || '';
    ws.revisionParaId = paras[0]?.id || '';
    ws.revisionDraftText = paras[0]?.text || '';
    ws.revisionAuthorResponse = '';
    ws.revisionImpact = null;
    ws.revisionNotice = '';
    ws.traceExplorerData = null;
    ws.efficiencyAuditData = null;
    ws.judgmentPanelsByTicket = {};
    ws.jumpHistory = ws.activeParagraphId ? [ws.activeParagraphId] : [];
    ws.jumpIndex = ws.activeParagraphId ? 0 : -1;
    ws.selectionText = '';
    ws.selectionParagraphId = '';
    ws.searchHitIndex = 0;
    ws.savedScrollTop = 0;
    ws.recoveredDraftBanner = false;

    if (checkDraft) {
      const saved = loadDraftFromLocal(ws.manuscriptKey);
      if (saved && (Object.keys(saved.editedParagraphs || {}).length > 0 || (saved.revisionDraftText && saved.revisionParaId))) {
        const targetPara = paras.find(p => p.id === saved.revisionParaId);
        if (targetPara && saved.revisionDraftText && saved.revisionDraftText !== targetPara.text) {
          ws.recoveredDraftBanner = true;
        }
      }
      try {
        const prog = JSON.parse(localStorage.getItem(STORAGE_KEY_PROGRESS) || '{}')[ws.manuscriptKey];
        if (prog?.activeParagraphId && paras.some(p => p.id === prog.activeParagraphId)) {
          ws.activeParagraphId = prog.activeParagraphId;
        }
        if (prog?.readerRatio && ['balanced', 'reading', 'review'].includes(prog.readerRatio)) {
          ws.readerRatio = prog.readerRatio;
        }
        if (typeof prog?.scrollTop === 'number' && prog.scrollTop > 0) {
          ws.savedScrollTop = prog.scrollTop;
        }
      } catch (_) {}
    }
  }

  function initDocument(srcKey, {checkDraft = true} = {}) {
    const resolved = resolveDocumentFromSource(srcKey);
    applyDocumentObject(srcKey, resolved.doc, resolved.discipline, {attribution: null, checkDraft});
  }

  async function loadPublicPaper(paperKey = 'qasper_2021', {autoRun = true} = {}) {
    const alias = {qasper: 'qasper_2021', scifact: 'scifact_2020'}[String(paperKey || '').toLowerCase()] || paperKey;
    ws.publicPaperLoading = true;
    ws.pipelineError = '';
    renderStatusAndNotifs();
    renderMain();
    try {
      const res = await reqJson(`${API.publicPapers}?paper_id=${encodeURIComponent(alias)}`);
      if (!res?.document?.manuscript?.paragraphs?.length) {
        throw new Error('公开论文文档结构为空');
      }
      applyDocumentObject(alias, res.document, 'engineering_cs', {
        attribution: res.attribution || null,
        checkDraft: true,
      });
      pushNotif(
        'ok',
        `已载入真实公开论文：${res.attribution?.acl_id || alias}`,
        `${res.attribution?.license || 'CC BY 4.0'} · ${res.attribution?.page_count || 0} 页 · ${res.attribution?.total_text_chars || 0} 字符 · PDF SHA-256 核验=${res.attribution?.pdf_sha256_verified ? 'PASS' : '待核验'}`
      );
      renderStatusAndNotifs();
      renderMain();
      if (autoRun) await runFullPipeline();
    } catch (err) {
      ws.pipelineError = `真实公开论文载入失败：${err.message}`;
      pushNotif('danger', '真实公开论文载入失败', err.message);
    } finally {
      ws.publicPaperLoading = false;
      updateTabBadges();
      renderStatusAndNotifs();
      renderMain();
    }
  }

  function applyRecoveredDraft() {
    const saved = loadDraftFromLocal(ws.manuscriptKey);
    if (!saved) { ws.recoveredDraftBanner = false; renderMain(); return; }
    const paras = getDocParagraphs(ws.currentDoc);
    for (const [pid, txt] of Object.entries(saved.editedParagraphs || {})) {
      const p = paras.find(x => x.id === pid);
      if (p) p.text = txt;
    }
    if (saved.revisionParaId) {
      ws.revisionParaId = saved.revisionParaId;
      ws.revisionDraftText = saved.revisionDraftText || '';
      ws.revisionAuthorResponse = saved.revisionAuthorResponse || '';
      ws.readerRightMode = 'revision';
    }
    ws.recoveredDraftBanner = false;
    pushNotif('ok', '已恢复本地自动保存草稿', `恢复段落 ${ws.revisionParaId || '已编辑内容'}（保存于 ${saved.savedAt?.slice(11, 19) || '本地'}）。`);
    renderMain();
  }

  /* =========================================================================
   * Backend API Calls (100% Real Engines, Zero Fake Data)
   * ========================================================================= */
  async function runFullPipeline() {
    if (!ws.currentDoc) initDocument(ws.docSource);
    ws.pipelineBusy = true;
    ws.pipelineError = '';
    renderStatusAndNotifs();
    renderMain();
    try {
      const disc = ws.disciplineOverride === 'auto' ? undefined : ws.disciplineOverride;
      const res = await reqJson(API.pipeline, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          stage: 'analyze',
          project_id: ws.projectId,
          manuscript_key: ws.manuscriptKey,
          document: ws.currentDoc,
          discipline: disc,
          venue_template_id: ws.venueTemplateId,
        }),
      });
      ws.lastPipelineStage = 'analyze';
      ws.lastElapsedMs = res.elapsed_ms;
      ws.pipelineOrchestration = res.orchestration || null;
      ws.qualityAnalysis = res.quality_analysis;
      ws.qualityReport = res.quality_report;
      ws.expertResult = res.expert_collaboration;
      ws.budgetStatus = res.budget_and_model_status;
      ws.tickets = Array.isArray(res.tickets) ? res.tickets : [];
      ws.ticketAggregation = res.ticket_aggregation;
      ws.ticketAuditChain = res.ticket_audit_chain;
      ws.submissionReadiness = res.submission_readiness;
      ws.evidenceNetworkSummary = res.evidence_network_summary;

      for (const card of (res.explainable_decisions || [])) {
        if (card?.item_id) ws.explainCardsByTicket[card.item_id] = card;
      }
      if (ws.tickets.length && !ws.tickets.some(t => t.ticket_id === ws.selectedTicketId)) {
        ws.selectedTicketId = ws.tickets[0].ticket_id;
        const firstPid = ws.tickets[0].paragraph_id;
        if (firstPid && getDocParagraphs(ws.currentDoc).some(p => p.id === firstPid)) {
          ws.revisionParaId = firstPid;
          ws.revisionDraftText = getDocParagraphs(ws.currentDoc).find(p => p.id === firstPid).text;
        }
      }
      await Promise.allSettled([refreshTicketsMetadata(), refreshRulesAndCandidates(), refreshDecisionMemory()]);
      pushNotif(
        'ok',
        'V8 Round 2 全链路核查完成',
        `识别学科 ${ws.qualityAnalysis?.discipline || '-'} · 生成/同步 ${ws.tickets.length} 张工单 · 耗时 ${res.elapsed_ms} ms`
      );
    } catch (err) {
      ws.pipelineError = err.message;
      pushNotif('danger', '全链路核查失败', err.message);
    } finally {
      ws.pipelineBusy = false;
      updateTabBadges();
      renderStatusAndNotifs();
      renderMain();
    }
  }

  async function refreshTicketsMetadata() {
    const qs = new URLSearchParams({project_id: ws.projectId, sort_by: ws.ticketSortBy || 'risk'});
    if (ws.manuscriptKey) qs.set('manuscript_key', ws.manuscriptKey);
    if (ws.ticketFilterStatus) qs.set('status', ws.ticketFilterStatus);
    if (ws.ticketFilterRisk) qs.set('risk_level', ws.ticketFilterRisk);
    if (ws.ticketFilterSection) qs.set('section', ws.ticketFilterSection);
    if (ws.ticketAwaitingOnly) qs.set('awaiting_author_only', '1');
    if (ws.ticketDisputeOnly) qs.set('has_expert_dispute', '1');
    const res = await reqJson(`${API.tickets}?${qs.toString()}`);
    ws.tickets = Array.isArray(res.tickets) ? res.tickets : [];
    ws.ticketStates = Array.isArray(res.states) ? res.states : [];
    ws.ticketLabelsZh = res.state_labels_zh || {};
    ws.allowedTransitions = res.allowed_transitions || {};
    ws.ticketAggregation = res.aggregation || null;
    ws.ticketAuditChain = res.audit_chain || null;
    if (ws.tickets.length && !ws.tickets.some(t => t.ticket_id === ws.selectedTicketId)) {
      ws.selectedTicketId = ws.tickets[0].ticket_id;
    }
    updateTabBadges();
  }

  async function refreshRulesAndCandidates() {
    const qs = new URLSearchParams();
    if (ws.ruleDisciplineFilter) qs.set('discipline', ws.ruleDisciplineFilter);
    const [rulesRes, candRes] = await Promise.all([
      reqJson(`${API.qualityRules}?${qs.toString()}`),
      reqJson(`${API.qualityCandidates}?${qs.toString()}`),
    ]);
    ws.qualityRules = rulesRes;
    ws.qualityCandidates = candRes;
  }

  async function refreshDecisionMemory() {
    const qs = new URLSearchParams({project_id: ws.projectId, limit: '30'});
    ws.decisionMemory = await reqJson(`${API.memory}?${qs.toString()}`);
  }

  async function refreshBudgetStatus() {
    ws.budgetStatus = await reqJson(`${API.expertsBudget}?probe_workswarm=0`);
  }

  async function loadExplainCardForTicket(ticket) {
    if (!ticket) return;
    try {
      const card = await reqJson(API.explain, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({item: ticket, source_kind: 'ticket', document: ws.currentDoc}),
      });
      ws.explainCardsByTicket[ticket.ticket_id] = card;
      renderMain();
    } catch (err) {
      pushNotif('warn', '可解释决策卡加载失败', err.message);
    }
  }

  async function loadJudgmentPanelForTicket(ticket) {
    if (!ticket) return;
    ws.traceBusy = true;
    renderMain();
    try {
      const panel = await reqJson(API.judgmentPanel, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          item: ticket,
          source_kind: 'ticket',
          document: ws.currentDoc,
          quality_result: ws.qualityAnalysis,
          expert_result: ws.expertResult,
          related_memory: ws.decisionMemory?.records || [],
        }),
      });
      ws.judgmentPanelsByTicket[ticket.ticket_id] = panel;
      pushNotif('ok', '已构建 10 要素可解释科研判断面板', `工单 ${ticket.ticket_id} · hidden_chain_of_thought_fabricated=false`);
    } catch (err) {
      pushNotif('warn', '10 要素可解释判断面板加载失败', err.message);
    } finally {
      ws.traceBusy = false;
      renderMain();
    }
  }

  async function refreshTraceExplorer() {
    ws.traceBusy = true;
    ws.traceFeedback = '';
    renderMain();
    try {
      ws.traceExplorerData = await reqJson(API.traceExplorer, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          project_id: ws.projectId,
          manuscript_key: ws.manuscriptKey,
          quality_result: ws.qualityAnalysis,
          expert_result: ws.expertResult,
          tickets: ws.tickets,
          revision_impact: ws.revisionImpact,
          readiness_result: ws.submissionReadiness,
          task_goal: `对《${ws.manuscriptKey}》执行 V8 Round 3 完整科研质检、动态专家协同与可审计轨迹追踪`,
        }),
      });
      ws.traceFeedback = `已刷新 Agent 轨迹浏览器（trace_id=${ws.traceExplorerData?.trace_id} · DAG 无环=${ws.traceExplorerData?.dag_dependencies?.cycle_free ? 'PASS' : 'CHECK'} · 模型状态=${ws.traceExplorerData?.model_telemetry?.model_call_status}）。`;
      pushNotif('ok', 'Agent 轨迹浏览器已刷新', ws.traceFeedback);
    } catch (err) {
      ws.traceFeedback = `轨迹浏览器加载失败：${err.message}`;
      pushNotif('danger', '轨迹浏览器异常', err.message);
    } finally {
      ws.traceBusy = false;
      updateTabBadges();
      renderMain();
    }
  }

  async function runEfficiencyAudit() {
    if (!ws.currentDoc) initDocument(ws.docSource);
    ws.traceBusy = true;
    ws.traceFeedback = '';
    renderMain();
    try {
      ws.efficiencyAuditData = await reqJson(API.traceEfficiency, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          project_id: ws.projectId,
          document: ws.originalDoc || ws.currentDoc,
          revised_document: ws.currentDoc,
          quality_result: ws.qualityAnalysis,
          expert_result: ws.expertResult,
        }),
      });
      const sp = ws.efficiencyAuditData?.readonly_hash_cache_audit?.speedup_factor ?? '-';
      ws.traceFeedback = `效率与只读缓存审计完成：all_invariants_passed=${String(Boolean(ws.efficiencyAuditData?.all_invariants_passed))} · 只读哈希缓存加速 ${sp}x（不绕过独立反证）。`;
      pushNotif('ok', 'Agent 效率与缓存审计完成', ws.traceFeedback);
    } catch (err) {
      ws.traceFeedback = `效率审计失败：${err.message}`;
      pushNotif('danger', '效率审计失败', err.message);
    } finally {
      ws.traceBusy = false;
      renderMain();
    }
  }

  async function run12ActDemo(modeOverride = null) {
    const mode = modeOverride || ws.demo12ActMode || 'normal_offline_deterministic';
    ws.demo12ActMode = mode;
    ws.traceBusy = true;
    ws.traceFeedback = '';
    renderMain();
    try {
      const res = await reqJson(API.demo12Act, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          mode,
          paper_id: 'qasper_2021',
          run_efficiency_audit: true,
        }),
      });
      ws.demo12ActResult = res;
      if (res.agent_trace_explorer) ws.traceExplorerData = res.agent_trace_explorer;
      if (res.runtime_efficiency_audit) ws.efficiencyAuditData = res.runtime_efficiency_audit;
      ws.traceFeedback = `12 幕真实公开论文演示完成（mode=${res.execution_mode} · ${res.passed_acts}/${res.total_acts} PASS · session=${res.session_id} · 耗时 ${res.elapsed_ms} ms · 模型状态=${res.actual_model_status}）。`;
      pushNotif('ok', '12 幕 QASPER 真实论文演示完成', ws.traceFeedback);
    } catch (err) {
      ws.traceFeedback = `12 幕演示执行失败：${err.message}`;
      pushNotif('danger', '12 幕演示执行失败', err.message);
    } finally {
      ws.traceBusy = false;
      updateTabBadges();
      renderMain();
    }
  }

  function downloadDemoMarkdown() {
    const md = ws.demo12ActResult?.final_report_markdown;
    if (!md) { pushNotif('warn', '暂无可导出的 12 幕演示报告', '请先运行 12 幕真实公开论文演示。'); return; }
    const blob = new Blob([md], {type: 'text/markdown;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `lunheng-v8-round3-12act-demo-${ws.demo12ActResult.session_id || 'report'}.md`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    pushNotif('ok', '已导出 12 幕真实演示 Markdown 报告', a.download);
  }

  async function previewRevisionImpact() {
    if (!ws.originalDoc || !ws.currentDoc) return;
    const candidateDoc = cloneDoc(ws.currentDoc);
    const target = getDocParagraphs(candidateDoc).find(p => p.id === ws.revisionParaId);
    if (target) target.text = ws.revisionDraftText;
    ws.revisionBusy = true;
    ws.revisionNotice = '';
    renderMain();
    try {
      ws.revisionImpact = await reqJson(API.impact, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          original_document: ws.originalDoc,
          revised_document: candidateDoc,
          tickets: ws.tickets,
          quality_report: ws.qualityAnalysis,
          expert_result: ws.expertResult,
        }),
      });
      const br = ws.revisionImpact?.blast_radius || ws.revisionImpact?.summary || {};
      pushNotif('info', '科学修订影响图已计算', `变更段落 ${(ws.revisionImpact?.changed_paragraphs || []).length} 处 · 受影响工单 ${(ws.revisionImpact?.affected_tickets || []).length} 项`);
    } catch (err) {
      ws.revisionNotice = `影响图计算失败：${err.message}`;
    } finally {
      ws.revisionBusy = false;
      renderMain();
    }
  }

  async function submitRevisionAndRecheck({verbalOnlyTest = false} = {}) {
    if (!ws.originalDoc || !ws.currentDoc) return;
    const revisedDoc = cloneDoc(ws.currentDoc);
    if (!verbalOnlyTest) {
      const target = getDocParagraphs(revisedDoc).find(p => p.id === ws.revisionParaId);
      if (target) target.text = ws.revisionDraftText;
    }
    const respText = ws.revisionAuthorResponse.trim() || (
      verbalOnlyTest
        ? '作者仅作口头说明：我们认为原结论已足够清晰，暂不修改正文。'
        : `作者已实质修订段落 ${ws.revisionParaId}，修正推断边界并补充样本与统计口径。`
    );
    ws.revisionBusy = true;
    ws.revisionNotice = '';
    renderMain();
    try {
      const res = await reqJson(API.pipeline, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          stage: 'revise_recheck',
          project_id: ws.projectId,
          manuscript_key: ws.manuscriptKey,
          original_document: verbalOnlyTest ? ws.currentDoc : ws.originalDoc,
          revised_document: revisedDoc,
          previous_quality_report: ws.qualityAnalysis,
          previous_expert_result: ws.expertResult,
          author_response: respText,
          author_confirmed: Boolean(ws.revisionAuthorConfirmed),
          venue_template_id: ws.venueTemplateId,
        }),
      });
      if (!verbalOnlyTest) {
        ws.currentDoc = revisedDoc;
        clearDraftFromLocal(ws.manuscriptKey);
      }
      ws.lastPipelineStage = 'revise_recheck';
      ws.lastElapsedMs = res.elapsed_ms;
      ws.pipelineOrchestration = res.orchestration || null;
      ws.revisionImpact = res.revision_impact;
      ws.qualityAnalysis = res.quality_recheck;
      ws.qualityReport = res.quality_report;
      ws.expertResult = res.expert_recheck;
      ws.tickets = Array.isArray(res.tickets) ? res.tickets : ws.tickets;
      ws.submissionReadiness = res.submission_readiness;
      ws.evidenceNetworkSummary = res.evidence_network_summary;
      ws.ticketAuditChain = res.ticket_audit_chain;
      await refreshDecisionMemory();

      const updated = res.updated_tickets || [];
      const resolvedNow = updated.filter(t => t.status === 'Resolved').length;
      const unresolvedNow = updated.filter(t => t.status === 'Unresolved').length;
      if (verbalOnlyTest) {
        ws.revisionNotice = `硬门禁已验证：仅口头回复未修改正文，${unresolvedNow} 张工单维持未解决（Resolved=${resolvedNow}）。`;
        pushNotif('warn', '硬门禁生效：口头回复不可关闭工单', ws.revisionNotice);
      } else {
        ws.revisionNotice = `定向复核完成（耗时 ${res.elapsed_ms} ms）：${resolvedNow} 张工单已闭环解决，${unresolvedNow} 张仍需进一步修订。`;
        pushNotif('ok', '修订定向复核完成', ws.revisionNotice);
      }
    } catch (err) {
      ws.revisionNotice = `定向复核失败：${err.message}`;
      pushNotif('danger', '定向复核失败', err.message);
    } finally {
      ws.revisionBusy = false;
      updateTabBadges();
      renderStatusAndNotifs();
      renderMain();
    }
  }

  async function createTicketV2(payload) {
    ws.ticketBusy = true;
    ws.ticketFeedback = '';
    renderMain();
    try {
      const res = await reqJson(API.tickets, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          action: 'create',
          project_id: ws.projectId,
          manuscript_key: ws.manuscriptKey,
          actor: 'author',
          ...payload,
        }),
      });
      ws.showCreateTicketForm = false;
      ws.newTicketTitle = '';
      ws.newTicketQuote = '';
      await refreshTicketsMetadata();
      if (res.ticket?.ticket_id) {
        ws.selectedTicketId = res.ticket.ticket_id;
        await loadExplainCardForTicket(res.ticket);
      }
      ws.ticketFeedback = `已创建工单 ${res.ticket?.ticket_id}（状态：${res.ticket?.status}）。`;
      pushNotif('ok', '已新建工单 V2', ws.ticketFeedback);
    } catch (err) {
      ws.ticketFeedback = `创建工单失败：${err.message}`;
      pushNotif('danger', '创建工单失败', err.message);
    } finally {
      ws.ticketBusy = false;
      renderMain();
    }
  }

  async function transitionTicketV2(ticketId, toStatus, actor = 'author') {
    ws.ticketBusy = true;
    ws.ticketFeedback = '';
    renderMain();
    try {
      const body = {
        action: 'transition',
        project_id: ws.projectId,
        ticket_id: ticketId,
        to_status: toStatus,
        actor,
        note: ws.ticketActionNote.trim() || `操作者 ${actor} 发起状态流转 -> ${toStatus}`,
        author_confirmed: actor === 'author',
      };
      if (toStatus === 'Rejected with Evidence') {
        body.rejection_evidence = [{source: 'author_evidence_note', summary: ws.ticketActionNote.trim() || '作者提供原始实验记录与语境依据驳回该提示'}];
      }
      const res = await reqJson(API.tickets, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson(body),
      });
      ws.ticketActionNote = '';
      await Promise.allSettled([refreshTicketsMetadata(), refreshDecisionMemory()]);
      ws.ticketFeedback = `工单 ${ticketId} 已流转至 ${res.ticket?.status}。`;
      pushNotif('ok', '工单状态流转成功', ws.ticketFeedback);
    } catch (err) {
      ws.ticketFeedback = err.status === 403
        ? `权限硬门禁拦截（HTTP 403 / ${err.code || 'epistemic_permission_denied'}）：${err.message}`
        : `流转受阻（HTTP ${err.status || 400}）：${err.message}`;
      pushNotif(err.status === 403 ? 'warn' : 'danger', '工单状态机拦截', ws.ticketFeedback);
    } finally {
      ws.ticketBusy = false;
      renderMain();
    }
  }

  async function undoTicketV2(ticketId) {
    ws.ticketBusy = true;
    ws.ticketFeedback = '';
    renderMain();
    try {
      const res = await reqJson(API.tickets, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          action: 'undo',
          project_id: ws.projectId,
          ticket_id: ticketId,
          actor: 'author',
          note: '作者请求安全撤销最近一次可逆流转',
        }),
      });
      await refreshTicketsMetadata();
      ws.ticketFeedback = `已安全撤销工单 ${ticketId}，恢复至 ${res.ticket?.status}（审计链完整）。`;
      pushNotif('ok', '工单安全撤销成功', ws.ticketFeedback);
    } catch (err) {
      ws.ticketFeedback = `安全撤销被拒绝：${err.message}`;
      pushNotif('warn', '无法安全撤销', err.message);
    } finally {
      ws.ticketBusy = false;
      renderMain();
    }
  }

  async function runExpertsAction(mode) {
    ws.expertBusy = true;
    ws.expertFeedback = '';
    renderMain();
    try {
      const disc = ws.disciplineOverride === 'auto' ? (ws.qualityAnalysis?.discipline || 'clinical') : ws.disciplineOverride;
      const issue = ws.expertIssue.trim() || '评估稿件结论推断边界、统计口径与方法局限性';
      const question = ws.expertQuestion.trim() || `针对稿件《${ws.manuscriptKey}》执行动态专家协作与独立反证核查`;
      if (mode === 'route') {
        ws.expertRoutePreview = await reqJson(API.expertsRoute, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: encodeJson({
            research_question: question,
            issue,
            document: ws.currentDoc,
            discipline: disc,
            risk_level: ws.expertRisk,
          }),
        });
        ws.expertFeedback = `动态路由完成：选中 ${(ws.expertRoutePreview?.selected_experts || []).length} 位专家，DAG 环检测=${ws.expertRoutePreview?.execution_plan?.dag_validation?.valid ? 'PASS' : 'FAIL'}。`;
      } else if (mode === 'counter') {
        ws.counterReviewDirect = await reqJson(API.expertsCounter, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: encodeJson({
            research_question: question,
            issue,
            document: ws.currentDoc,
            discipline: disc,
            risk_level: ws.expertRisk,
            initial_expert_outputs: ws.expertResult?.expert_outputs || undefined,
          }),
        });
        ws.expertFeedback = `五阶段独立反证完成：独立性状态=${ws.counterReviewDirect?.independence_audit?.independence_label_zh || ws.counterReviewDirect?.independence_label_zh || '已审计'}。`;
      } else {
        ws.expertResult = await reqJson(API.expertsExecute, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: encodeJson({
            research_question: question,
            issue,
            document: ws.currentDoc,
            discipline: disc,
            risk_level: ws.expertRisk,
            allow_live_model: false,
          }),
        });
        await refreshBudgetStatus();
        ws.expertFeedback = `专家协作完成（run_id=${ws.expertResult?.run_id}）：实际调用 ${(ws.expertResult?.expert_outputs || []).length} 位专家，多数投票=${String(ws.expertResult?.adjudication?.majority_vote_used)}。`;
      }
      pushNotif('ok', '专家协作引擎已更新', ws.expertFeedback);
    } catch (err) {
      ws.expertFeedback = `专家引擎执行失败：${err.message}`;
      pushNotif('danger', '专家引擎异常', err.message);
    } finally {
      ws.expertBusy = false;
      updateTabBadges();
      renderMain();
    }
  }

  async function toggleRuleEnabled(ruleId, nextEnabled) {
    ws.ruleBusy = true;
    ws.ruleFeedback = '';
    renderMain();
    try {
      await reqJson(API.qualityRules, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({action: 'set_enabled', rule_id: ruleId, enabled: nextEnabled, actor: 'author'}),
      });
      await refreshRulesAndCandidates();
      ws.ruleFeedback = `规则 ${ruleId} 已切换为 ${nextEnabled ? '启用' : '停用'}。`;
      pushNotif('info', '学科规则状态更新', ws.ruleFeedback);
    } catch (err) {
      ws.ruleFeedback = `规则更新失败：${err.message}`;
    } finally {
      ws.ruleBusy = false;
      renderMain();
    }
  }

  async function submitDemoCandidateRule() {
    ws.ruleBusy = true;
    ws.ruleFeedback = '';
    renderMain();
    const cidSuffix = String(Date.now()).slice(-4);
    try {
      const res = await reqJson(API.qualityCandidates, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          action: 'submit',
          origin: 'model_proposed',
          proposer: 'model',
          notes: '示例：验证模型提出的候选规则仅进入候选区、绝不自动生效',
          rule: {
            rule_id: `CAND-DEMO-${cidSuffix}`,
            discipline: ws.ruleDisciplineFilter || 'clinical',
            version: '1.0.0',
            title_zh: `候选规则示例：缺失数据敏感性分析披露 (${cidSuffix})`,
            applicable_study_types: ['rct', 'observational'],
            trigger_condition: {always_when_applicable: false, any_patterns: ['missing|缺失|dropout'], exclude_patterns: []},
            required_evidence: ['sensitivity analysis', 'multiple imputation'],
            evaluation_logic: {
              mode: 'presence_audit',
              satisfy_patterns: ['sensitivity analysis|multiple imputation|敏感性分析'],
              partial_patterns: [],
              violation_patterns: [],
              negation_patterns: [],
              absent_status: 'not_reported',
            },
            risk_level: 'medium',
            evidence_sufficiency_requirement: '仅核查文本披露，未检出记为 not_reported。',
            exceptions: [],
            source_basis: 'CONSORT / STROBE Missing Data Guideline',
            test_cases: [
              {name: 'positive', study_type: 'observational', text: 'Missing data were handled using multiple imputation and sensitivity analysis.', expected_status: 'satisfied'},
              {name: 'negative', study_type: 'observational', text: 'Missing records were excluded without explanation.', expected_status: 'not_reported'},
            ],
            updated_at: new Date().toISOString(),
            requires_human_confirmation: true,
          },
        }),
      });
      await refreshRulesAndCandidates();
      ws.ruleFeedback = `候选规则已入候选区（status=${res.candidate?.status}，enabled=false），未投入生产，需先回归测试并由作者审批。`;
      pushNotif('info', '模型候选规则已隔离入候选区', ws.ruleFeedback);
    } catch (err) {
      ws.ruleFeedback = `候选规则提交失败：${err.message}`;
    } finally {
      ws.ruleBusy = false;
      renderMain();
    }
  }

  async function candidateRuleAction(candidateId, action, reviewer = 'author') {
    ws.ruleBusy = true;
    ws.ruleFeedback = '';
    renderMain();
    try {
      const res = await reqJson(API.qualityCandidates, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({action, candidate_id: candidateId, reviewer}),
      });
      await refreshRulesAndCandidates();
      if (action === 'regress') {
        const rep = res.regression_report || {};
        ws.ruleFeedback = `候选规则回归测试完成：passed=${rep.passed}（${rep.passed_cases || 0}/${rep.total_cases || 0}）。`;
      } else if (action === 'approve') {
        ws.ruleFeedback = `作者已审批通过候选规则 ${res.rule?.rule_id} 并晋升至生产规则库。`;
      } else {
        ws.ruleFeedback = `已驳回候选规则 ${candidateId}。`;
      }
      pushNotif('ok', '候选规则治理更新', ws.ruleFeedback);
    } catch (err) {
      ws.ruleFeedback = err.status === 403
        ? `候选规则审批门禁拦截（HTTP 403）：${err.message}`
        : `候选规则操作失败：${err.message}`;
      pushNotif('warn', '候选规则治理拦截', ws.ruleFeedback);
    } finally {
      ws.ruleBusy = false;
      renderMain();
    }
  }

  /* =========================================================================
   * Reader V3 Navigation, Selection & Diff Helpers
   * ========================================================================= */
  function locateParagraph(pid, {pushHistory = true, highlight = true} = {}) {
    if (!pid) return;
    ws.activeParagraphId = pid;
    if (pushHistory && ws.jumpHistory[ws.jumpIndex] !== pid) {
      ws.jumpHistory = ws.jumpHistory.slice(0, ws.jumpIndex + 1);
      ws.jumpHistory.push(pid);
      if (ws.jumpHistory.length > 40) ws.jumpHistory.shift();
      ws.jumpIndex = ws.jumpHistory.length - 1;
    }
    saveReadingProgress();
    renderMain();
    requestAnimationFrame(() => {
      const el = byId(`v8w-para-${pid}`);
      if (el) {
        el.scrollIntoView({block: 'center', behavior: 'smooth'});
        if (highlight) {
          el.classList.add('is-highlighted');
        }
      }
    });
  }

  function jumpHistoryStep(delta) {
    const next = ws.jumpIndex + delta;
    if (next < 0 || next >= ws.jumpHistory.length) return;
    ws.jumpIndex = next;
    locateParagraph(ws.jumpHistory[next], {pushHistory: false});
  }

  function copyCitationCoord(pid, quote = '') {
    const p = getDocParagraphs(ws.currentDoc).find(x => x.id === pid);
    const sec = p?.section || 'Body';
    const snippet = (quote || p?.text || '').slice(0, 80);
    const coord = `[${ws.manuscriptKey} | §${sec} | #${pid}] "${snippet}${snippet.length >= 80 ? '…' : ''}"`;
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(coord).catch(() => {});
    }
    if (typeof toast === 'function') toast(`已复制引用坐标：§${sec} #${pid}`);
    pushNotif('info', '已复制引用坐标', coord);
  }

  function highlightMatches(text, query, counterRef = null, activeIdx = -1) {
    const q = String(query || '').trim();
    if (!q) return esc(text);
    const lower = text.toLowerCase();
    const ql = q.toLowerCase();
    let out = '';
    let idx = 0;
    while (idx < text.length) {
      const hit = lower.indexOf(ql, idx);
      if (hit < 0) {
        out += esc(text.slice(idx));
        break;
      }
      const hitNo = counterRef ? counterRef.count++ : -1;
      const cls = hitNo >= 0 && hitNo === activeIdx ? ' class="active-hit" data-v8w-hit-active="1"' : '';
      out += esc(text.slice(idx, hit)) + `<mark${cls}>` + esc(text.slice(hit, hit + q.length)) + '</mark>';
      idx = hit + q.length;
    }
    return out;
  }

  function extractStructuredMentions(text) {
    const s = String(text || '');
    const chips = [];
    const seen = new Set();
    const add = (label, tone = '') => {
      if (seen.has(label) || chips.length >= 6) return;
      seen.add(label);
      chips.push({label, tone});
    };
    const tbls = s.match(/\bTable\s+\d+[A-Za-z]?/gi) || [];
    for (const m of tbls.slice(0, 2)) add(m.replace(/\s+/g, ' '), 'tone-info');
    const figs = s.match(/\b(?:Figure|Fig\.?)\s*\d+[A-Za-z]?/gi) || [];
    for (const m of figs.slice(0, 2)) add(m.replace(/\s+/g, ' '), 'tone-accent');
    const pvals = s.match(/\bp\s*[=<>≤≥]\s*0?\.\d+/gi) || [];
    for (const m of pvals.slice(0, 2)) add(m.replace(/\s+/g, ' '), 'tone-warning');
    const metrics = s.match(/\b(?:F1|Dice|AUC|HR|OR|CI)\s*(?:=|:)?\s*\d+(?:\.\d+)?%?/g) || [];
    for (const m of metrics.slice(0, 2)) add(m.replace(/\s+/g, ' '), '');
    return chips;
  }

  function stepSearchHit(delta) {
    const root = byId(ROOT_ID);
    if (!root || !ws.readerSearch.trim()) return;
    const total = root.querySelectorAll('#v8w-left-scroll mark').length;
    if (!total) return;
    ws.searchHitIndex = (ws.searchHitIndex + delta + total) % total;
    renderMain();
    requestAnimationFrame(() => {
      const activeMark = root.querySelector('#v8w-left-scroll mark.active-hit');
      if (activeMark) activeMark.scrollIntoView({block: 'center', behavior: 'smooth'});
    });
  }

  function renderSimpleDiff(origText, revText) {
    if (String(origText || '').trim() === String(revText || '').trim()) {
      return '<div class="v8w-diff-box"><div class="v8w-diff-ctx">当前修订草稿与原文一致（无实质文本变更；若仅填写口头说明提交复核，工单将按门禁保持 Unresolved）。</div></div>';
    }
    if (ws.diffViewMode === 'split') {
      return `<div class="v8w-diff-box">
        <div class="v8w-diff-split">
          <div class="v8w-diff-del"><strong>原文基准</strong><div style="margin-top:4px;white-space:pre-wrap;">${esc(origText)}</div></div>
          <div class="v8w-diff-add"><strong>修订草稿</strong><div style="margin-top:4px;white-space:pre-wrap;">${esc(revText)}</div></div>
        </div>
      </div>`;
    }
    return `<div class="v8w-diff-box">
      <div class="v8w-diff-del">- 原文：${esc(origText)}</div>
      <div class="v8w-diff-add">+ 修订：${esc(revText)}</div>
    </div>`;
  }

  function downloadQualityMarkdown() {
    const md = ws.qualityReport?.markdown;
    if (!md) { pushNotif('warn', '暂无可导出报告', '请先运行 V8 Round 2 全链路核查。'); return; }
    const blob = new Blob([md], {type: 'text/markdown;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `lunheng-v8-quality-report-${ws.qualityAnalysis?.discipline || 'manuscript'}.md`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    pushNotif('ok', '已导出 Markdown 科研质量报告', a.download);
  }

  /* =========================================================================
   * Round 4 — Long-Running Digital Entity Task Center, Follow-ups & Governance
   * ========================================================================= */
  async function refreshLongTaskCenter() {
    ws.taskBusy = true;
    renderMain();
    try {
      const [tasksRes, mrRes] = await Promise.all([
        reqJson(`${API.tasks}?project_id=${encodeURIComponent(ws.projectId)}`),
        reqJson(API.modelResilience).catch(() => null),
      ]);
      ws.longTasks = Array.isArray(tasksRes.tasks) ? tasksRes.tasks : [];
      ws.taskAuditChain = tasksRes.audit_chain || null;
      ws.proactiveFollowups = tasksRes.followups || null;
      ws.governedExperience = tasksRes.governed_experience || null;
      if (mrRes) ws.modelResilienceView = mrRes;
      if (!ws.selectedLongTaskId || !ws.longTasks.some(t => t.task_id === ws.selectedLongTaskId)) {
        ws.selectedLongTaskId = ws.longTasks[0]?.task_id || '';
      }
    } catch (err) {
      ws.taskFeedback = `刷新长期任务中心失败：${err.message}`;
    } finally {
      ws.taskBusy = false;
      updateTabBadges();
      renderMain();
    }
  }

  async function createAndRunLongTask({simulateInterrupt = false} = {}) {
    ws.taskBusy = true;
    ws.taskFeedback = '';
    renderMain();
    try {
      const disc = ws.disciplineOverride === 'auto' ? (ws.qualityAnalysis?.discipline || 'auto') : ws.disciplineOverride;
      const body = {
        action: 'create',
        project_id: ws.projectId,
        goal: (ws.taskGoalInput || '').trim() || '端到端科研质量核查、多专家独立反证与工单同步',
        document: ws.currentDoc,
        discipline: disc,
        manuscript_key: ws.manuscriptKey,
        requires_human_confirmation: true,
        auto_execute: true,
      };
      if (simulateInterrupt) {
        body.simulate_interrupt_after_step = 'step_2_expert_collab_v2';
      }
      const res = await reqJson(API.tasks, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson(body),
      });
      const tk = res.task || {};
      ws.selectedLongTaskId = tk.task_id || '';
      ws.taskFeedback = simulateInterrupt
        ? `已创建任务 ${tk.task_id} 并模拟第 2 步中断：当前状态=${tk.status}（${tk.status_label_zh || ''}），已写入 ${tk.recovery_state?.checkpoint_seq ?? 0} 个 WAL 检查点，可零重复恢复。`
        : `已创建并运行长期任务 ${tk.task_id}：当前状态=${tk.status}（${tk.status_label_zh || ''}），已完成 ${(tk.completed_steps || []).length}/${(tk.plan_steps || []).length} 步，等待作者人工终审确认。`;
      pushNotif('ok', '长期任务已持久化至 SQLite WAL', ws.taskFeedback);
      await refreshLongTaskCenter();
    } catch (err) {
      ws.taskFeedback = `创建长期任务失败：${err.message}`;
      pushNotif('danger', '长期任务创建失败', err.message);
      ws.taskBusy = false;
      renderMain();
    }
  }

  async function runLongTaskAction(taskId, act) {
    if (!taskId) return;
    ws.taskBusy = true;
    ws.taskFeedback = '';
    renderMain();
    try {
      const payload = {project_id: ws.projectId, task_id: taskId};
      if (act === 'execute') {
        payload.action = 'execute';
        payload.actor = 'author';
      } else if (act === 'resume') {
        payload.action = 'resume';
        payload.actor = 'author';
        payload.human_approved = false;
      } else if (act === 'author_approve') {
        payload.action = 'resume';
        payload.actor = 'author';
        payload.human_approved = true;
        payload.confirmation_note = '作者已核对全部质量、反证与工单证据，显式确认完成本次长期科研任务。';
      } else if (act === 'model_approve_test') {
        payload.action = 'resume';
        payload.actor = 'model';
        payload.human_approved = true;
        payload.confirmation_note = '尝试由模型代为确认终结任务（必被 HTTP 403 拦截）';
      } else if (act === 'pause') {
        payload.action = 'pause';
        payload.actor = 'author';
        payload.reason = '作者主动暂停长期任务';
      } else if (act === 'cancel') {
        payload.action = 'cancel';
        payload.actor = 'author';
        payload.reason = '作者取消长期任务';
      }
      const res = await reqJson(API.tasks, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson(payload),
      });
      const tk = res.task || {};
      ws.selectedLongTaskId = tk.task_id || taskId;
      const dup = tk.recovery_state?.duplicate_executions ?? 0;
      const reused = (tk.recovery_state?.reused_steps || []).length;
      ws.taskFeedback = `任务 ${tk.task_id} 已执行 ${act}：当前状态=${tk.status}（${tk.status_label_zh || ''}），WAL 复用步骤=${reused}，重复执行次数=${dup}。`;
      pushNotif('ok', '长期任务状态已更新', ws.taskFeedback);
      await refreshLongTaskCenter();
    } catch (err) {
      if (act === 'model_approve_test' && err.status === 403) {
        ws.taskFeedback = `安全门禁验证通过（HTTP 403）：${err.message}`;
        pushNotif('ok', '模型越权确认已被严格拦截 (403)', err.message);
      } else {
        ws.taskFeedback = `任务操作被拒绝（HTTP ${err.status || '?'}）：${err.message}`;
        pushNotif('warn', '长期任务操作受限', err.message);
      }
      ws.taskBusy = false;
      renderMain();
    }
  }

  async function rollbackGovernedExperience(targetType, targetId, actor = 'author') {
    ws.taskBusy = true;
    ws.taskFeedback = '';
    renderMain();
    try {
      const res = await reqJson(API.tasksExperienceRollback, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: encodeJson({
          project_id: ws.projectId,
          target_type: targetType,
          target_id: targetId,
          actor,
          reason: actor === 'model' ? '尝试模型越权回滚（必返回 403）' : '作者显式回滚该条项目内经验/候选规则',
        }),
      });
      ws.taskFeedback = `已回滚 ${targetType}/${targetId}（审计链完好=${String(Boolean(res.audit_chain?.valid))}）。`;
      pushNotif('ok', '受治理经验回滚成功', ws.taskFeedback);
      await refreshLongTaskCenter();
    } catch (err) {
      if (actor === 'model' && err.status === 403) {
        ws.taskFeedback = `经验回滚权限门禁验证通过（HTTP 403）：${err.message}`;
        pushNotif('ok', '模型越权回滚已被严格拦截 (403)', err.message);
      } else {
        ws.taskFeedback = `回滚失败：${err.message}`;
      }
      ws.taskBusy = false;
      renderMain();
    }
  }

  /* =========================================================================
   * Persistent Shell Mounting (Anti-Flicker Architecture — Section 5.5)
   * ========================================================================= */
  function mountShell(root) {
    if (root.querySelector('.v8w-shell')) return;
    root.innerHTML = `
      <div class="v8w-shell" data-v8w-shell="persistent">
        <header class="v8w-topbar">
          <div class="v8w-topbar-left">
            <span class="v8w-eyebrow">${ICO.quality} LunHeng V8.0 · openJiuwen 双轨科研工作空间</span>
            <h1 class="v8w-title">可信科研核查 × 动态专家反证 × 长期任务与证据追溯</h1>
            <p class="v8w-sub">完整科研闭环：公开长论文导入 → 5 大学科质检 → 动态专家与五阶段反证 → 11 态工单 V2 → 9 态 WAL 长期任务与受治理经验沉淀。</p>
          </div>
          <div class="v8w-topbar-controls">
            <select id="v8w-doc-select" class="v8w-select" aria-label="切换工作区稿件">
              <option value="clinical_rct_demo">${esc(PRESET_DOCUMENTS.clinical_rct_demo.label)}</option>
              <option value="eng_cs_demo">${esc(PRESET_DOCUMENTS.eng_cs_demo.label)}</option>
              <option value="social_psych_demo">${esc(PRESET_DOCUMENTS.social_psych_demo.label)}</option>
              <option value="qasper_2021">真实公开长论文：QASPER (NAACL 2021 · CC BY 4.0 · 12 页全文)</option>
              <option value="scifact_2020">真实公开长论文：SciFact (EMNLP 2020 · CC BY 4.0 · 全文)</option>
              <option value="current_workbench">当前主工作台已载入稿件</option>
            </select>
            <select id="v8w-disc-select" class="v8w-select" aria-label="学科规则包">
              ${Object.entries(DISCIPLINE_LABELS).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('')}
            </select>
            <button type="button" id="v8w-run-pipeline-btn" class="v8w-btn primary">${ICO.play} 一键全链路质检与反证</button>
            <button type="button" id="v8w-notif-toggle" class="v8w-btn subtle" aria-label="打开工作空间通知中心">${ICO.bell} 通知 <span id="v8w-notif-badge" class="v8w-tab-count">0</span></button>
          </div>
        </header>

        <nav class="v8w-tabs" role="tablist" aria-label="研究工作空间 V3 视图切换">
          <button type="button" role="tab" class="v8w-tab-btn active" data-v8w-tab="reader" aria-selected="true">${ICO.reader} 阅读器 V3 <span id="v8w-badge-reader" class="v8w-tab-count">0</span></button>
          <button type="button" role="tab" class="v8w-tab-btn" data-v8w-tab="tickets" aria-selected="false">${ICO.ticket} 工单 V2 中心 <span id="v8w-badge-tickets" class="v8w-tab-count">0</span></button>
          <button type="button" role="tab" class="v8w-tab-btn" data-v8w-tab="experts" aria-selected="false">${ICO.experts} 动态专家与独立反证 <span id="v8w-badge-experts" class="v8w-tab-count">0</span></button>
          <button type="button" role="tab" class="v8w-tab-btn" data-v8w-tab="quality" aria-selected="false">${ICO.quality} 科研质量驾驶舱 <span id="v8w-badge-quality" class="v8w-tab-count">10</span></button>
          <button type="button" role="tab" class="v8w-tab-btn" data-v8w-tab="trace" aria-selected="false">${ICO.trace} Agent 轨迹与 12 幕演示 <span id="v8w-badge-trace" class="v8w-tab-count">12</span></button>
          <button type="button" role="tab" class="v8w-tab-btn" data-v8w-tab="tasks" aria-selected="false">${ICO.tasks} 长期任务中心 <span id="v8w-badge-tasks" class="v8w-tab-count">0</span></button>
        </nav>

        <div id="v8w-status-slot"></div>
        <div id="v8w-notif-slot" hidden></div>
        <div id="v8w-main-slot"></div>
      </div>
    `;
    bindDelegatedEvents(root);
  }

  function updateTabBadges() {
    const root = byId(ROOT_ID);
    if (!root) return;
    root.querySelectorAll('[data-v8w-tab]').forEach(btn => {
      const isAct = btn.dataset.v8wTab === ws.activeTab;
      btn.classList.toggle('active', isAct);
      btn.setAttribute('aria-selected', isAct ? 'true' : 'false');
    });
    const bReader = byId('v8w-badge-reader');
    const bTickets = byId('v8w-badge-tickets');
    const bExperts = byId('v8w-badge-experts');
    const bQuality = byId('v8w-badge-quality');
    const bTrace = byId('v8w-badge-trace');
    const bTasks = byId('v8w-badge-tasks');
    const bNotif = byId('v8w-notif-badge');
    if (bReader) bReader.textContent = String(getDocParagraphs(ws.currentDoc).length);
    if (bTickets) bTickets.textContent = String(ws.tickets.length);
    if (bExperts) bExperts.textContent = String((ws.expertResult?.expert_outputs || []).length);
    if (bQuality) bQuality.textContent = String((ws.qualityAnalysis?.quality_dimensions?.dimensions || []).length || 10);
    if (bTrace) bTrace.textContent = ws.demo12ActResult ? `${ws.demo12ActResult.passed_acts}/${ws.demo12ActResult.total_acts}` : String((ws.traceExplorerData?.dag_dependencies?.nodes || []).length || 12);
    if (bTasks) bTasks.textContent = String(ws.longTasks.length);
    if (bNotif) bNotif.textContent = String(ws.notifications.length);
    const docSel = byId('v8w-doc-select');
    if (docSel && docSel.value !== ws.docSource) docSel.value = ws.docSource;
    const discSel = byId('v8w-disc-select');
    if (discSel && discSel.value !== ws.disciplineOverride) discSel.value = ws.disciplineOverride;
    const runBtn = byId('v8w-run-pipeline-btn');
    if (runBtn) runBtn.disabled = ws.pipelineBusy || ws.publicPaperLoading;
  }

  function renderStatusAndNotifs() {
    const statusSlot = byId('v8w-status-slot');
    if (statusSlot) {
      const openTickets = ws.tickets.filter(t => !['Resolved', 'Rejected with Evidence'].includes(t.status)).length;
      const chainOk = ws.ticketAuditChain ? (ws.ticketAuditChain.valid ? 'SHA-256 审计链完好' : '审计链异常') : '待运行';
      const orch = ws.pipelineOrchestration;
      const orchPill = orch ? `<span class="v8w-pill tone-success v8w-orch-pill" title="Workflow: ${esc(orch.workflow_id || '')} · Session: ${esc(orch.session_id || '')}">openJiuwen Workflow · ${esc(orch.node_count || 0)} 节点 · ${esc(orch.model_calls ?? 0)} 模型调用</span>` : '';
      const discText = ws.qualityAnalysis?.discipline || ws.disciplineOverride || 'auto';
      const indepLabel = ws.expertResult?.independence_label_zh || '待执行专家核查';
      statusSlot.innerHTML = `
        <div class="v8w-status-strip">
          <div class="v8w-status-strip-left">
            <span class="v8w-pill tone-accent">项目：${esc(ws.projectId)}</span>
            <span class="v8w-pill">学科：${esc(discText)}</span>
            <span class="v8w-pill ${openTickets ? 'tone-warning' : 'tone-success'}">待处理工单：${openTickets}/${ws.tickets.length}</span>
            <span class="v8w-pill ${indepLabel.includes('未充分确认') ? 'tone-warning' : 'tone-info'}">专家独立性：${esc(indepLabel)}</span>
            <span class="v8w-pill ${ws.ticketAuditChain?.valid ? 'tone-success' : ''}">${esc(chainOk)}</span>
            ${orchPill}
          </div>
          <div class="v8w-status-strip-right">
            <span>快捷键：<span class="v8w-mono">Ctrl+F</span> 稿内搜索 · <span class="v8w-mono">Ctrl+K / Ctrl+Shift+F</span> 全局检索 · <span class="v8w-mono">Alt+←/→</span> 跳转历史 · <span class="v8w-mono">Esc</span> 关闭浮层</span>
            ${ws.pipelineBusy ? '<span class="v8w-pill tone-accent">正在执行真实后端引擎…</span>' : (ws.lastElapsedMs != null ? `<span class="v8w-pill">最近耗时 ${esc(ws.lastElapsedMs)} ms</span>` : '')}
          </div>
        </div>
        ${ws.pipelineError ? `<div class="v8w-notice danger" style="margin-top:8px;">${esc(ws.pipelineError)}</div>` : ''}
      `;
    }

    const notifSlot = byId('v8w-notif-slot');
    if (notifSlot) {
      notifSlot.hidden = !ws.notifOpen;
      if (ws.notifOpen) {
        notifSlot.innerHTML = `
          <div class="v8w-card">
            <div class="v8w-card-head">
              <div><h3>统一工作空间通知中心</h3><p>记录每次真实引擎分析、工单门禁拦截、修订复核与本地草稿恢复事件。</p></div>
              <div style="display:flex;gap:8px;">
                <button type="button" id="v8w-notif-clear" class="v8w-btn sm subtle">清空通知</button>
                <button type="button" id="v8w-notif-close" class="v8w-btn sm">关闭 Esc</button>
              </div>
            </div>
            <div class="v8w-card-body">
              ${ws.notifications.length ? `<div class="v8w-notif-list">${ws.notifications.map(n => `
                <div class="v8w-notif-item">
                  <div><strong>${esc(n.title)}</strong>${n.detail ? `<div style="margin-top:2px;color:var(--text-secondary)">${esc(n.detail)}</div>` : ''}</div>
                  <span class="v8w-pill tone-${esc(n.level === 'ok' ? 'success' : (n.level === 'warn' ? 'warning' : (n.level === 'danger' ? 'danger' : 'info')))}">${esc(n.at)}</span>
                </div>`).join('')}</div>` : '<div class="v8w-empty">暂无通知事件。</div>'}
            </div>
          </div>
        `;
      }
    }
    updateTabBadges();
  }

  /* =========================================================================
   * Tab 1: Reader V3 — Dual-Pane Synchronized Scientific Reader (Section 5.1)
   * ========================================================================= */
  function renderReaderV3() {
    const paras = getDocParagraphs(ws.currentDoc);
    const origParas = getDocParagraphs(ws.originalDoc);
    const origMap = new Map(origParas.map(p => [p.id, p.text]));

    const ticketsByPara = new Map();
    for (const t of ws.tickets) {
      const pid = t.paragraph_id || '';
      if (!pid) continue;
      if (!ticketsByPara.has(pid)) ticketsByPara.set(pid, []);
      ticketsByPara.get(pid).push(t);
    }

    const q = ws.readerSearch.trim().toLowerCase();
    const filteredParas = paras.filter(p => {
      const pTickets = ticketsByPara.get(p.id) || [];
      if (ws.readerParaFilter === 'issues' && pTickets.length === 0) return false;
      if (ws.readerParaFilter === 'edited' && origMap.get(p.id) === p.text) return false;
      if (q && !`${p.id} ${p.section || ''} ${p.text || ''}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const revPara = paras.find(p => p.id === ws.revisionParaId) || paras[0] || null;
    const revOrigText = revPara ? (origMap.get(revPara.id) ?? revPara.text) : '';
    const activeTicket = ws.tickets.find(t => t.ticket_id === ws.selectedTicketId) || ws.tickets[0] || null;
    const activeExplain = activeTicket ? ws.explainCardsByTicket[activeTicket.ticket_id] : null;
    const hitCounter = {count: 0};
    let totalHits = 0;
    if (q) {
      for (const p of filteredParas) {
        const lower = String(p.text || '').toLowerCase();
        let pos = 0;
        while ((pos = lower.indexOf(q, pos)) >= 0) { totalHits++; pos += q.length; }
      }
      if (ws.searchHitIndex >= totalHits) ws.searchHitIndex = 0;
    }
    const ratioClass = ws.readerRatio === 'reading' ? 'ratio-reading' : (ws.readerRatio === 'review' ? 'ratio-review' : '');
    const attr = ws.publicPaperAttribution;

    return `
      ${attr ? `
        <div class="v8w-notice ok" style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;">
          <span><strong>真实公开长论文：</strong>${esc(attr.acl_id)} · ${esc(attr.license)} · DOI <span class="v8w-mono">${esc(attr.doi)}</span> · ${esc(attr.page_count)} 页 / ${esc(attr.total_text_chars)} 字符 · PDF SHA-256 核验=${attr.pdf_sha256_verified ? 'PASS' : '待核验'}</span>
          <span class="v8w-pill tone-success">original_pdf_unmodified=true</span>
        </div>` : ''}

      ${ws.recoveredDraftBanner ? `
        <div class="v8w-notice info" style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px;">
          <span>检测到本稿件存在上次自动保存的本地修订草稿，是否立即恢复？</span>
          <div style="display:flex;gap:8px;">
            <button type="button" id="v8w-recover-draft-btn" class="v8w-btn sm primary">恢复本地草稿</button>
            <button type="button" id="v8w-discard-draft-btn" class="v8w-btn sm subtle">丢弃草稿</button>
          </div>
        </div>` : ''}

      <div class="v8w-reader-toolbar">
        <button type="button" id="v8w-toc-toggle" class="v8w-btn sm subtle">${ws.tocCollapsed ? '展开目录' : '折叠目录'}</button>
        <button type="button" id="v8w-jump-back" class="v8w-btn sm subtle" ${ws.jumpIndex <= 0 ? 'disabled' : ''} title="Alt+Left">${ICO.back} 后退</button>
        <button type="button" id="v8w-jump-fwd" class="v8w-btn sm subtle" ${ws.jumpIndex >= ws.jumpHistory.length - 1 ? 'disabled' : ''} title="Alt+Right">前进 ${ICO.fwd}</button>
        <div style="display:inline-flex;align-items:center;gap:6px;flex:1 1 210px;min-width:160px;">
          ${ICO.search}
          <input id="v8w-reader-search" class="v8w-input v8w-grow" type="search" value="${esc(ws.readerSearch)}" placeholder="全文即时搜索段落、数值或术语（Ctrl+F）…" aria-label="阅读器内全文搜索">
          ${q ? `
            <button type="button" id="v8w-search-prev" class="v8w-btn sm subtle" ${totalHits ? '' : 'disabled'} title="上一个命中">↑</button>
            <button type="button" id="v8w-search-next" class="v8w-btn sm subtle" ${totalHits ? '' : 'disabled'} title="下一个命中">↓</button>
            <span class="v8w-pill tone-accent" id="v8w-search-hit-count">${totalHits ? `${ws.searchHitIndex + 1}/${totalHits}` : '0 命中'}</span>` : ''}
        </div>
        <select id="v8w-para-filter" class="v8w-select" aria-label="段落筛选">
          <option value="all" ${ws.readerParaFilter === 'all' ? 'selected' : ''}>全部段落 (${paras.length})</option>
          <option value="issues" ${ws.readerParaFilter === 'issues' ? 'selected' : ''}>仅含问题段落</option>
          <option value="edited" ${ws.readerParaFilter === 'edited' ? 'selected' : ''}>仅已修订段落</option>
        </select>
        <select id="v8w-reader-ratio" class="v8w-select" aria-label="双栏宽比">
          <option value="balanced" ${ws.readerRatio === 'balanced' ? 'selected' : ''}>宽比：平衡 (1:1)</option>
          <option value="reading" ${ws.readerRatio === 'reading' ? 'selected' : ''}>宽比：阅读优先 (1.6:1)</option>
          <option value="review" ${ws.readerRatio === 'review' ? 'selected' : ''}>宽比：审阅优先 (1:1.5)</option>
        </select>
        <span class="v8w-pill">命中 ${filteredParas.length}/${paras.length} 段</span>
      </div>

      ${ws.selectionText ? `
        <div class="v8w-selection-bar" id="v8w-selection-bar" style="margin-top:10px;">
          <span>已选中文本（#${esc(ws.selectionParagraphId || 'body')}）：“${esc(ws.selectionText.slice(0, 88))}${ws.selectionText.length > 88 ? '…' : ''}”</span>
          <div style="display:flex;flex-wrap:wrap;gap:6px;">
            <button type="button" id="v8w-sel-ticket-btn" class="v8w-btn sm primary">基于选区创建工单 V2</button>
            <button type="button" id="v8w-sel-counter-btn" class="v8w-btn sm">针对选区发起独立反证</button>
            <button type="button" id="v8w-sel-copy-btn" class="v8w-btn sm subtle">复制引用坐标</button>
            <button type="button" id="v8w-sel-clear-btn" class="v8w-btn sm subtle">取消 Esc</button>
          </div>
        </div>` : ''}

      <div class="v8w-reader-grid ${ws.tocCollapsed ? 'toc-collapsed' : ''} ${ratioClass}" style="margin-top:12px;">
        ${ws.tocCollapsed ? '' : `
          <aside class="v8w-pane v8w-reader-toc" aria-label="章节大纲目录">
            <div class="v8w-pane-head"><strong>章节目录</strong><span class="v8w-pill">${paras.length} 段</span></div>
            <div class="v8w-pane-scroll">
              ${paras.map(p => {
                const cnt = (ticketsByPara.get(p.id) || []).length;
                const active = p.id === ws.activeParagraphId;
                return `<button type="button" class="v8w-toc-item ${active ? 'active' : ''}" data-v8w-locate="${esc(p.id)}">
                  <span>§${esc(p.section || 'Body')} · #${esc(p.id)}${p.page ? ` (P${esc(p.page)})` : ''}</span>
                  ${cnt ? `<span class="v8w-pill tone-warning">${cnt}</span>` : ''}
                </button>`;
              }).join('')}
            </div>
          </aside>`}

        <section class="v8w-pane" aria-label="左侧论文原文阅读栏">
          <div class="v8w-pane-head">
            <strong>论文原文：${esc(ws.currentDoc?.manuscript?.title || '未命名稿件')}</strong>
            <span class="v8w-pill">独立滚动 · 划词建单 · 进度自动保存</span>
          </div>
          <div class="v8w-pane-scroll" id="v8w-left-scroll">
            ${filteredParas.length ? filteredParas.map(p => {
              const pTickets = ticketsByPara.get(p.id) || [];
              const hasHigh = pTickets.some(t => ['high', 'critical'].includes(t.risk_level));
              const isEdited = origMap.get(p.id) !== p.text;
              const isActive = p.id === ws.activeParagraphId;
              const mentions = extractStructuredMentions(p.text || '');
              return `
                <article id="v8w-para-${esc(p.id)}" data-v8w-para-id="${esc(p.id)}" class="v8w-para ${pTickets.length ? 'has-issue' : ''} ${hasHigh ? 'has-high' : ''} ${isActive ? 'is-highlighted' : ''}">
                  <div class="v8w-para-meta">
                    <span><strong>#${esc(p.id)}</strong> · §${esc(p.section || 'Body')}${p.page ? ` · 第 ${esc(p.page)} 页` : ''}</span>
                    <div style="display:flex;flex-wrap:wrap;gap:5px;">
                      ${isEdited ? '<span class="v8w-pill tone-success">已修订</span>' : ''}
                      ${mentions.map(m => `<span class="v8w-pill ${m.tone}">${esc(m.label)}</span>`).join('')}
                      ${pTickets.length ? `<span class="v8w-pill ${hasHigh ? 'tone-danger' : 'tone-warning'}">${pTickets.length} 项关联工单</span>` : '<span class="v8w-pill">无阻塞标记</span>'}
                    </div>
                  </div>
                  <p class="v8w-para-text">${highlightMatches(p.text || '', ws.readerSearch, hitCounter, ws.searchHitIndex)}</p>
                  <div class="v8w-para-actions">
                    <button type="button" class="v8w-btn sm subtle" data-v8w-edit-para="${esc(p.id)}">${ICO.diff} 在右侧修订此段</button>
                    <button type="button" class="v8w-btn sm subtle" data-v8w-copy-coord="${esc(p.id)}">复制引用坐标</button>
                    <button type="button" class="v8w-btn sm subtle" data-v8w-para-ticket="${esc(p.id)}">基于此段建单</button>
                  </div>
                </article>`;
            }).join('') : '<div class="v8w-empty">当前筛选条件下无匹配段落。</div>'}
          </div>
        </section>

        <section class="v8w-pane" aria-label="右侧同步问题、证据与修订联动栏">
          <div class="v8w-pane-head">
            <div style="display:flex;flex-wrap:wrap;gap:6px;">
              <button type="button" class="v8w-chip ${ws.readerRightMode === 'tickets' ? 'active' : ''}" data-v8w-right-mode="tickets">同步工单 (${ws.tickets.length})</button>
              <button type="button" class="v8w-chip ${ws.readerRightMode === 'revision' ? 'active' : ''}" data-v8w-right-mode="revision">修订 Diff 与影响图</button>
              <button type="button" class="v8w-chip ${ws.readerRightMode === 'explain' ? 'active' : ''}" data-v8w-right-mode="explain">可解释研究决策</button>
            </div>
          </div>
          <div class="v8w-pane-scroll" id="v8w-right-scroll">
            ${ws.readerRightMode === 'tickets' ? renderReaderRightTickets() :
              ws.readerRightMode === 'revision' ? renderReaderRightRevision(paras, revPara, revOrigText) :
              renderReaderRightExplain(activeTicket, activeExplain)}
          </div>
        </section>
      </div>
    `;
  }

  function renderReaderRightTickets() {
    if (!ws.tickets.length) {
      return '<div class="v8w-empty">尚未生成问题工单。请点击顶部「一键全链路质检与反证」触发真实质量与专家引擎。</div>';
    }
    return `<div class="v8w-list">
      ${ws.tickets.map(t => `
        <div class="v8w-item ${t.ticket_id === ws.selectedTicketId ? 'selected' : ''}">
          <div class="v8w-item-head">
            <span class="v8w-item-title">${esc(t.title)}</span>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              <span class="v8w-pill ${RISK_TONE[t.risk_level] || ''}">${esc(t.risk_level)}</span>
              <span class="v8w-pill ${STATUS_TONE[t.status] || ''}">${esc(ws.ticketLabelsZh[t.status] || t.status)}</span>
            </div>
          </div>
          <div style="font-size:12px;color:var(--text-muted)">
            <span class="v8w-mono">${esc(t.ticket_id)}</span> · §${esc(t.section)} ${t.paragraph_id ? `· #${esc(t.paragraph_id)}` : ''}
            ${(t.triggered_rules || []).length ? ` · 规则：${esc(t.triggered_rules.join(', '))}` : ''}
          </div>
          ${t.verbatim_quote ? `<blockquote class="v8w-quote">${esc(t.verbatim_quote.slice(0, 180))}</blockquote>` : ''}
          ${t.revision_suggestion ? `<div style="font-size:12.5px;color:var(--text-secondary)">建议：${esc(t.revision_suggestion)}</div>` : ''}
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:2px;">
            ${t.paragraph_id ? `<button type="button" class="v8w-btn sm primary" data-v8w-locate-ticket="${esc(t.ticket_id)}" data-v8w-locate="${esc(t.paragraph_id)}">定位原文 #${esc(t.paragraph_id)}</button>` : ''}
            ${t.paragraph_id ? `<button type="button" class="v8w-btn sm" data-v8w-edit-para="${esc(t.paragraph_id)}">去修订复核</button>` : ''}
            <button type="button" class="v8w-btn sm subtle" data-v8w-open-ticket="${esc(t.ticket_id)}">工单详情</button>
          </div>
        </div>
      `).join('')}
    </div>`;
  }

  function renderReaderRightRevision(paras, revPara, revOrigText) {
    if (!revPara) return '<div class="v8w-empty">当前稿件无段落可编辑。</div>';
    const impact = ws.revisionImpact;
    const minPlan = impact?.minimal_recheck_plan || {};
    return `
      <div style="display:flex;flex-direction:column;gap:10px;">
        <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">
          <label for="v8w-rev-para-sel" style="font-size:12.5px;font-weight:600;">选择修订段落：</label>
          <select id="v8w-rev-para-sel" class="v8w-select v8w-grow">
            ${paras.map(p => `<option value="${esc(p.id)}" ${p.id === revPara.id ? 'selected' : ''}>#${esc(p.id)} · §${esc(p.section || 'Body')}</option>`).join('')}
          </select>
        </div>
        <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;">
          <label style="font-size:12.5px;font-weight:600;" for="v8w-rev-textarea">修订正文（自动实时保存本地草稿，绝不替作者自动改写）：</label>
          <button type="button" id="v8w-diff-mode-toggle" class="v8w-btn sm subtle">${ws.diffViewMode === 'split' ? '切换行内 Diff' : '切换双栏并排 Diff'}</button>
        </div>
        <textarea id="v8w-rev-textarea" class="v8w-textarea" rows="5">${esc(ws.revisionDraftText)}</textarea>
        ${renderSimpleDiff(revOrigText, ws.revisionDraftText)}

        <label style="font-size:12.5px;font-weight:600;" for="v8w-rev-response">作者回应与修订依据说明：</label>
        <input id="v8w-rev-response" class="v8w-input" value="${esc(ws.revisionAuthorResponse)}" placeholder="例如：已降调因果措辞为观察性关联，并补充样本量与 CI 口径…">
        <label style="display:flex;align-items:center;gap:7px;font-size:12.5px;">
          <input type="checkbox" id="v8w-rev-confirm" ${ws.revisionAuthorConfirmed ? 'checked' : ''}>
          <span>作者显式确认：上述修订已与原始实验记录核对一致（作者确认门禁）</span>
        </label>

        <div style="display:flex;flex-wrap:wrap;gap:8px;">
          <button type="button" id="v8w-impact-btn" class="v8w-btn sm" ${ws.revisionBusy ? 'disabled' : ''}>计算科学修订影响图</button>
          <button type="button" id="v8w-submit-recheck-btn" class="v8w-btn sm primary" ${ws.revisionBusy ? 'disabled' : ''}>提交实质修订并定向复核</button>
          <button type="button" id="v8w-verbal-only-btn" class="v8w-btn sm subtle" ${ws.revisionBusy ? 'disabled' : ''}>测试：仅口头回复（验证硬门禁）</button>
        </div>

        ${ws.revisionNotice ? `<div id="v8w-revision-notice" class="v8w-notice ${ws.revisionNotice.includes('失败') ? 'danger' : (ws.revisionNotice.includes('口头') ? 'warn' : 'ok')}">${esc(ws.revisionNotice)}</div>` : ''}

        ${impact ? `
          <div class="v8w-card">
            <div class="v8w-card-head"><h3>Scientific Revision Impact Graph（修订影响传播图）</h3><span class="v8w-pill tone-accent">最小必要定向复核</span></div>
            <div class="v8w-card-body">
              <div class="v8w-kpi-grid">
                <div class="v8w-kpi"><span class="v8w-kpi-label">变更段落</span><span class="v8w-kpi-value">${(impact.changed_paragraphs || []).length}</span></div>
                <div class="v8w-kpi"><span class="v8w-kpi-label">受影响主张</span><span class="v8w-kpi-value">${(impact.affected_claims || []).length}</span></div>
                <div class="v8w-kpi"><span class="v8w-kpi-label">受影响工单</span><span class="v8w-kpi-value">${(impact.affected_tickets || []).length}</span></div>
                <div class="v8w-kpi"><span class="v8w-kpi-label">需重跑规则</span><span class="v8w-kpi-value">${(minPlan.rules_to_rerun || []).length}</span></div>
              </div>
              <div class="v8w-notice">
                跳过未触及章节：${esc((minPlan.skipped_untouched_sections || []).join('、') || '无')} ·
                推荐复核专家：${esc((minPlan.experts_to_rerun || []).join('、') || '按需最小集')}
              </div>
            </div>
          </div>` : ''}
      </div>
    `;
  }

  function renderReaderRightExplain(ticket, card) {
    if (!ticket) return '<div class="v8w-empty">请先在同步工单栏选择一条工单以查看七要素可解释决策卡。</div>';
    if (!card) {
      return `<div class="v8w-empty">正在为工单 ${esc(ticket.ticket_id)} 构建可解释研究决策卡… <button type="button" class="v8w-btn sm" data-v8w-load-explain="${esc(ticket.ticket_id)}">立即加载</button></div>`;
    }
    return renderExplainableCardHtml(card);
  }

  function renderExplainableCardHtml(card) {
    return `
      <div class="v8w-card">
        <div class="v8w-card-head">
          <div><h3>七要素可解释研究决策卡</h3><p>${esc(card.title)} · <span class="v8w-mono">${esc(card.card_id)}</span></p></div>
          <span class="v8w-pill tone-accent">auto_rewrite=false · 禁止自动关闭</span>
        </div>
        <div class="v8w-card-body">
          <div class="v8w-explain-grid">
            <div class="v8w-explain-cell"><b>1. 触发原因 (why_triggered)</b>${esc(card.why_triggered?.summary || JSON.stringify(card.why_triggered || ''))}</div>
            <div class="v8w-explain-cell"><b>2. 支撑证据 (supporting_evidence)</b>${esc((card.supporting_evidence || []).map(e => e.quote || e.summary || e.paragraph_id).filter(Boolean).join('；') || '见关联段落定位')}</div>
            <div class="v8w-explain-cell"><b>3. 适用规则 (rules_applied)</b>${esc((card.rules_applied || []).map(r => `${r.rule_id} (${r.version})`).join(', '))}</div>
            <div class="v8w-explain-cell"><b>4. 当前未知信息 (unknown_information)</b>${esc((card.unknown_information || []).join('；'))}</div>
            <div class="v8w-explain-cell"><b>5. 反方/替代解释 (counter_evidence)</b>${esc((card.counter_evidence || []).map(c => c.summary).join('；') || '暂未检出额外反证，建议结合原始记录核对')}</div>
            <div class="v8w-explain-cell"><b>6. 修订理由与验证路径 (revision_rationale)</b>${esc(card.revision_rationale?.suggestion || '')}</div>
          </div>
          <div class="v8w-notice warn">
            <strong>7. 需作者确认事项 (author_confirmation_needed)：</strong>${esc(card.author_confirmation_needed?.reason || '')}
          </div>
        </div>
      </div>
    `;
  }

  /* =========================================================================
   * Tab 2: Ticket V2 Hub — 11-State Lifecycle & Hard Gates (Section 5.2)
   * ========================================================================= */
  function renderTicketV2Hub() {
    const selected = ws.tickets.find(t => t.ticket_id === ws.selectedTicketId) || ws.tickets[0] || null;
    const explainCard = selected ? ws.explainCardsByTicket[selected.ticket_id] : null;
    const judgmentPanel = selected ? ws.judgmentPanelsByTicket[selected.ticket_id] : null;
    const nextStates = selected ? (ws.allowedTransitions[selected.status] || []) : [];
    const agg = ws.ticketAggregation || {};
    const clusters = agg.clusters || [];
    const statesList = ws.ticketStates.length ? ws.ticketStates : Object.keys(STATUS_TONE);

    return `
      <div class="v8w-card">
        <div class="v8w-card-head">
          <div>
            <h2>工单 V2 科研问题处理中心（11 态严格状态机）</h2>
            <p>支持按状态/风险/章节/待作者确认/专家分歧筛选与聚合；模型永不可关闭工单，仅口头回复不可关闭需证据核验工单。</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;">
            <span class="v8w-pill ${ws.ticketAuditChain?.valid ? 'tone-success' : ''}">SHA-256 审计日志：${ws.ticketAuditChain ? `${ws.ticketAuditChain.checked_entries || ws.ticketAuditChain.checked || 0} 条 · ${ws.ticketAuditChain.valid ? '有效' : '异常'}` : '待核验'}</span>
            <button type="button" id="v8w-toggle-new-ticket" class="v8w-btn sm primary">+ 新建科研问题工单</button>
            <button type="button" id="v8w-refresh-tickets" class="v8w-btn sm subtle">刷新列表</button>
          </div>
        </div>
        <div class="v8w-card-body">
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <select id="v8w-tk-filter-status" class="v8w-select" aria-label="按状态筛选">
              <option value="">全部 11 种状态</option>
              ${statesList.map(s => `<option value="${esc(s)}" ${ws.ticketFilterStatus === s ? 'selected' : ''}>${esc(ws.ticketLabelsZh[s] || s)} (${esc(s)})</option>`).join('')}
            </select>
            <select id="v8w-tk-filter-risk" class="v8w-select" aria-label="按风险等级筛选">
              <option value="">全部风险</option>
              ${['critical', 'high', 'medium', 'low'].map(r => `<option value="${r}" ${ws.ticketFilterRisk === r ? 'selected' : ''}>${r}</option>`).join('')}
            </select>
            <select id="v8w-tk-sort" class="v8w-select" aria-label="排序方式">
              <option value="risk" ${ws.ticketSortBy === 'risk' ? 'selected' : ''}>按风险优先级排序</option>
              <option value="section" ${ws.ticketSortBy === 'section' ? 'selected' : ''}>按论文章节排序</option>
              <option value="status" ${ws.ticketSortBy === 'status' ? 'selected' : ''}>按工单状态排序</option>
              <option value="updated_at" ${ws.ticketSortBy === 'updated_at' ? 'selected' : ''}>按更新时间排序</option>
            </select>
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:12.5px;">
              <input type="checkbox" id="v8w-tk-awaiting" ${ws.ticketAwaitingOnly ? 'checked' : ''}> 仅待作者确认
            </label>
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:12.5px;">
              <input type="checkbox" id="v8w-tk-dispute" ${ws.ticketDisputeOnly ? 'checked' : ''}> 仅含专家分歧
            </label>
          </div>

          ${ws.showCreateTicketForm ? `
            <div class="v8w-item" style="background:var(--surface-subtle)">
              <strong>手动新建科研问题工单</strong>
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px;">
                <input id="v8w-new-tk-title" class="v8w-input" value="${esc(ws.newTicketTitle)}" placeholder="工单标题（例如：方法段落缺失随机化细节）">
                <select id="v8w-new-tk-risk" class="v8w-select">
                  <option value="high" ${ws.newTicketRisk === 'high' ? 'selected' : ''}>高风险 (high)</option>
                  <option value="medium" ${ws.newTicketRisk === 'medium' ? 'selected' : ''}>中风险 (medium)</option>
                  <option value="low" ${ws.newTicketRisk === 'low' ? 'selected' : ''}>低风险 (low)</option>
                </select>
                <input id="v8w-new-tk-section" class="v8w-input" value="${esc(ws.newTicketSection)}" placeholder="章节（如 Methods）">
                <input id="v8w-new-tk-pid" class="v8w-input" value="${esc(ws.newTicketParagraphId)}" placeholder="段落 ID（如 p2）">
              </div>
              <textarea id="v8w-new-tk-quote" class="v8w-textarea" rows="2" placeholder="逐字原文证据摘录…">${esc(ws.newTicketQuote)}</textarea>
              <div style="display:flex;gap:8px;">
                <button type="button" id="v8w-new-tk-submit" class="v8w-btn sm primary" ${ws.ticketBusy ? 'disabled' : ''}>确认创建</button>
                <button type="button" id="v8w-new-tk-cancel" class="v8w-btn sm subtle">取消</button>
              </div>
            </div>` : ''}

          ${ws.ticketFeedback ? `<div class="v8w-notice ${ws.ticketFeedback.includes('拦截') || ws.ticketFeedback.includes('拒绝') ? 'warn' : (ws.ticketFeedback.includes('失败') ? 'danger' : 'ok')}">${esc(ws.ticketFeedback)}</div>` : ''}

          ${clusters.length ? `
            <div class="v8w-notice info">
              <strong>问题聚合与依赖摘要：</strong>已聚合为 ${clusters.length} 个主题簇（去重后共 ${ws.tickets.length} 张工单），
              簇主题：${esc(clusters.slice(0, 4).map(c => `${c.cluster_label || c.section || c.cluster_id}(${(c.ticket_ids || []).length})`).join(' · '))}
            </div>` : ''}
        </div>
      </div>

      <div class="v8w-split">
        <div class="v8w-card">
          <div class="v8w-card-head"><h3>工单列表 (${ws.tickets.length})</h3></div>
          <div class="v8w-card-body">
            ${ws.tickets.length ? `<div class="v8w-list">
              ${ws.tickets.map(t => `
                <div class="v8w-item ${selected && t.ticket_id === selected.ticket_id ? 'selected' : ''}" style="cursor:pointer;" data-v8w-select-ticket="${esc(t.ticket_id)}">
                  <div class="v8w-item-head">
                    <span class="v8w-item-title">${esc(t.title)}</span>
                    <div style="display:flex;gap:5px;flex-wrap:wrap;">
                      <span class="v8w-pill ${RISK_TONE[t.risk_level] || ''}">${esc(t.risk_level)}</span>
                      <span class="v8w-pill ${STATUS_TONE[t.status] || ''}">${esc(ws.ticketLabelsZh[t.status] || t.status)}</span>
                    </div>
                  </div>
                  <div style="font-size:12px;color:var(--text-muted)">
                    <span class="v8w-mono">${esc(t.ticket_id)}</span> · §${esc(t.section)} ${t.paragraph_id ? `· #${esc(t.paragraph_id)}` : ''}
                    ${(t.dependencies || []).length ? ` · 依赖 ${t.dependencies.length} 项` : ''}
                  </div>
                </div>
              `).join('')}
            </div>` : '<div class="v8w-empty">暂无工单。请运行「一键全链路质检与反证」或手动新建。</div>'}
          </div>
        </div>

        <div class="v8w-card">
          <div class="v8w-card-head"><h3>工单详查、状态流转与硬门禁</h3></div>
          <div class="v8w-card-body">
            ${selected ? `
              <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
                <span class="v8w-pill tone-accent">${esc(selected.ticket_id)}</span>
                <span class="v8w-pill ${STATUS_TONE[selected.status] || ''}">当前状态：${esc(ws.ticketLabelsZh[selected.status] || selected.status)}</span>
                <span class="v8w-pill ${RISK_TONE[selected.risk_level] || ''}">风险：${esc(selected.risk_level)}</span>
                ${selected.paragraph_id ? `<button type="button" class="v8w-btn sm subtle" data-v8w-jump-reader="${esc(selected.paragraph_id)}">跳转阅读器 #${esc(selected.paragraph_id)}</button>` : ''}
              </div>
              <h4 style="margin:4px 0 0;font-size:14.5px;">${esc(selected.title)}</h4>
              <div class="v8w-notice info" style="font-size:12.5px;">
                <strong>状态释义（${esc(ws.ticketLabelsZh[selected.status] || selected.status)}）：</strong>${esc(STATE_EXPLANATIONS_ZH[selected.status] || '遵循 11 态严格状态机与 SHA-256 不可篡改审计链。')}
              </div>
              ${selected.verbatim_quote ? `<blockquote class="v8w-quote">${esc(selected.verbatim_quote)}</blockquote>` : ''}
              <div class="v8w-q8-grid" aria-label="工单 V2 八问题一屏速览">
                <div class="v8w-q8-cell"><b>1. 什么问题</b>${esc(selected.title)}（风险：${esc(selected.risk_level)}）</div>
                <div class="v8w-q8-cell"><b>2. 位于哪里</b>§${esc(selected.section || 'Body')}${selected.paragraph_id ? ` · #${esc(selected.paragraph_id)}` : ''}</div>
                <div class="v8w-q8-cell"><b>3. 依据什么规则或证据</b>${esc((selected.triggered_rules || []).join(', ') || '人工建单 / 逐字原文')}（证据 ${(selected.supporting_evidence || []).length || 1} 项）</div>
                <div class="v8w-q8-cell"><b>4. 是否存在反方意见</b>${selected.has_expert_dispute || (selected.counter_evidence || []).length ? '存在反证或专家分歧，已完整保留供作者审阅' : '暂未检出额外反证，建议结合原始记录核对'}</div>
                <div class="v8w-q8-cell"><b>5. 不确定性是什么</b>${esc(selected.uncertainty || '未访问原始实验数据（raw_data_verified=false），需作者核实')}</div>
                <div class="v8w-q8-cell"><b>6. 为什么需要修订</b>${esc(selected.revision_suggestion || '请核对原文证据边界或补充必要披露')}</div>
                <div class="v8w-q8-cell"><b>7. 修订后如何复核</b>提交实质正文修订后按最小影响图执行定向确定性复核；仅口头说明不可关闭。</div>
                <div class="v8w-q8-cell"><b>8. 是否需要作者确认</b>必须由作者本人显式确认关闭；模型/系统永不可关闭工单。</div>
              </div>

              <input id="v8w-tk-note" class="v8w-input" value="${esc(ws.ticketActionNote)}" placeholder="输入本次状态流转备注或驳回证据说明…">
              <div style="display:flex;flex-wrap:wrap;gap:6px;">
                ${nextStates.map(ns => `<button type="button" class="v8w-btn sm ${ns === 'Resolved' ? 'primary' : ''}" data-v8w-tx-id="${esc(selected.ticket_id)}" data-v8w-tx-to="${esc(ns)}" ${ws.ticketBusy ? 'disabled' : ''}>流转 → ${esc(ws.ticketLabelsZh[ns] || ns)}</button>`).join('')}
                <button type="button" class="v8w-btn sm subtle" data-v8w-undo-id="${esc(selected.ticket_id)}" ${ws.ticketBusy ? 'disabled' : ''}>安全撤销上一步</button>
                <button type="button" class="v8w-btn sm danger" data-v8w-test-model-close="${esc(selected.ticket_id)}" ${ws.ticketBusy ? 'disabled' : ''}>验证硬门禁：模拟模型越权关闭</button>
                <button type="button" class="v8w-btn sm" data-v8w-load-judgment="${esc(selected.ticket_id)}" ${ws.traceBusy ? 'disabled' : ''}>${judgmentPanel ? '刷新 10 要素判断面板' : '查看 10 要素可解释判断面板'}</button>
              </div>

              ${judgmentPanel ? renderJudgmentPanelHtml(judgmentPanel) : ''}
              ${explainCard ? renderExplainableCardHtml(explainCard) : `<button type="button" class="v8w-btn sm subtle" data-v8w-load-explain="${esc(selected.ticket_id)}">加载七要素可解释决策卡</button>`}
            ` : '<div class="v8w-empty">请从左侧选择一张工单进行详查。</div>'}
          </div>
        </div>
      </div>
    `;
  }

  /* =========================================================================
   * Tab 3: Dynamic Expert Collaboration & Independent Counter-Review (5.3)
   * ========================================================================= */
  function renderExpertWorkspace() {
    const res = ws.expertResult;
    const routing = res?.routing || ws.expertRoutePreview;
    const outputs = res?.expert_outputs || [];
    const unselected = routing?.unselected_experts || [];
    const cr = ws.counterReviewDirect || res?.counter_review || null;
    const indep = res?.independence_audit || cr?.independence_audit || null;
    const indepLabel = res?.independence_label_zh || indep?.independence_label_zh || '待执行';
    const adj = res?.adjudication || null;
    const tel = res?.telemetry || null;
    const budgetInfo = ws.budgetStatus;

    return `
      <div class="v8w-card">
        <div class="v8w-card-head">
          <div>
            <h2>动态专家协作与独立反证工作区（7 类专家 · Kahn DAG · 非多数投票裁决）</h2>
            <p>按问题与证据动态路由专家，未调用专家显式标注 not_executed；同源/同模型意见一律标记「独立性未充分确认」。</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;">
            <button type="button" id="v8w-exp-route-btn" class="v8w-btn sm" ${ws.expertBusy ? 'disabled' : ''}>动态路由预览</button>
            <button type="button" id="v8w-exp-exec-btn" class="v8w-btn sm primary" ${ws.expertBusy ? 'disabled' : ''}>执行多专家协作</button>
            <button type="button" id="v8w-exp-cr-btn" class="v8w-btn sm" ${ws.expertBusy ? 'disabled' : ''}>独立五阶段反证</button>
          </div>
        </div>
        <div class="v8w-card-body">
          <div style="display:grid;grid-template-columns:2fr 1fr;gap:8px;">
            <input id="v8w-exp-issue" class="v8w-input" value="${esc(ws.expertIssue)}" placeholder="核查议题（例如：核查临床终点、样本量总和与因果推断边界）">
            <select id="v8w-exp-risk" class="v8w-select" aria-label="专家路由风险等级">
              <option value="high" ${ws.expertRisk === 'high' ? 'selected' : ''}>高风险（自动触发独立反证）</option>
              <option value="critical" ${ws.expertRisk === 'critical' ? 'selected' : ''}>极高风险（全链路升级）</option>
              <option value="medium" ${ws.expertRisk === 'medium' ? 'selected' : ''}>中风险</option>
              <option value="low" ${ws.expertRisk === 'low' ? 'selected' : ''}>低风险（单专家轻量路由）</option>
            </select>
          </div>
          ${ws.expertFeedback ? `<div class="v8w-notice info">${esc(ws.expertFeedback)}</div>` : ''}

          <div class="v8w-kpi-grid">
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">运行模式</span>
              <span class="v8w-kpi-value" style="font-size:15px;">${esc(tel?.execution_mode || 'offline_deterministic')}</span>
              <span class="v8w-kpi-sub">绝不伪造线上大模型调用</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">实际执行 / 未调用专家</span>
              <span class="v8w-kpi-value">${outputs.length} / ${unselected.length}</span>
              <span class="v8w-kpi-sub">DAG 无环：${routing?.execution_plan?.dag_validation?.valid ? 'PASS' : '—'}</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">实测模型调用 / Token / 费用</span>
              <span class="v8w-kpi-value" style="font-size:15px;">${tel ? `${tel.actual_model_calls ?? 0} 次 · null / null` : '0 次 · null / null'}</span>
              <span class="v8w-kpi-sub">离线模式 Token 与费用恒为 null</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">裁决机制</span>
              <span class="v8w-kpi-value" style="font-size:15px;">${adj ? (adj.status || adj.adjudication_status || '已裁决') : '待执行'}</span>
              <span class="v8w-kpi-sub">多数投票：${adj ? String(Boolean(adj.majority_vote_used)) : 'false'}</span>
            </div>
          </div>

          ${indep ? `
            <div class="v8w-notice ${indep.independence_verified ? 'ok' : 'warn'}">
              <strong>独立性审计结论：${esc(indepLabel)}</strong>
              — ${esc((indep.reasons || indep.downgrade_reasons || []).join('；') || '已按模型后端、证据源与规则独立性完成审计。')}
            </div>` : ''}

          ${budgetInfo?.model_status ? `
            <div class="v8w-notice">
              <strong>真实外部模型状态（诚实遥测）：</strong>
              提供方 ${esc(budgetInfo.model_status.provider || '未配置')}（${esc(budgetInfo.model_status.model || '-')} · ${esc(budgetInfo.model_status.key_mask || '无密钥')}）—
              ${esc(budgetInfo.model_status.live_note || budgetInfo.model_status.live_readiness || '默认 offline_deterministic')}
            </div>` : ''}
        </div>
      </div>

      ${cr?.stages?.length ? `
        <div class="v8w-card">
          <div class="v8w-card-head"><h3>五阶段独立反证机制 (Independent Counter-Review)</h3><span class="v8w-pill tone-warning">盲态独立构建反方假设</span></div>
          <div class="v8w-card-body">
            <div class="v8w-stage-grid">
              ${cr.stages.map((st, idx) => `
                <div class="v8w-stage-card">
                  <strong>阶段 ${idx + 1} · ${esc(st.stage_name || st.name || st.stage_id)}</strong>
                  <small>${esc(st.summary || st.finding || st.description || JSON.stringify(st).slice(0, 110))}</small>
                </div>`).join('')}
            </div>
          </div>
        </div>` : ''}

      <div class="v8w-split">
        <div class="v8w-card">
          <div class="v8w-card-head"><h3>已执行专家意见（13 字段逐字证据契约）</h3><span class="v8w-pill tone-accent">${outputs.length} 位</span></div>
          <div class="v8w-card-body">
            ${outputs.length ? `<div class="v8w-list">
              ${outputs.map(o => `
                <div class="v8w-item">
                  <div class="v8w-item-head">
                    <span class="v8w-item-title">${esc(o.expert_role)} (<span class="v8w-mono">${esc(o.expert_id)}</span>)</span>
                    <span class="v8w-pill tone-info">置信度 ${typeof o.confidence === 'number' ? o.confidence.toFixed(2) : esc(o.confidence)}</span>
                  </div>
                  <div style="font-size:12.5px;"><strong>支持论据：</strong>${esc((o.supporting_arguments || []).join('；') || '无')}</div>
                  <div style="font-size:12.5px;color:var(--warning)"><strong>反方质疑：</strong>${esc((o.counterarguments || []).join('；') || '无')}</div>
                  ${(o.direct_quotes || []).length ? `<blockquote class="v8w-quote">${esc(o.direct_quotes[0].quote || o.direct_quotes[0].text || '')}</blockquote>` : ''}
                  <div style="font-size:12px;color:var(--text-muted)">
                    不确定性：${esc(o.uncertainty)} · 建议行动：${esc(o.recommended_action)}
                  </div>
                </div>
              `).join('')}
            </div>` : '<div class="v8w-empty">尚未执行专家协作。请点击「执行多专家协作」或「一键全链路质检与反证」。</div>'}
          </div>
        </div>

        <div class="v8w-card">
          <div class="v8w-card-head"><h3>冲突裁决（保留未决分歧）与未调用专家清单</h3></div>
          <div class="v8w-card-body">
            ${adj ? `
              <div class="v8w-item">
                <div class="v8w-item-head">
                  <span class="v8w-item-title">非多数投票冲突裁决器</span>
                  <span class="v8w-pill ${adj.status === 'disputed_preserved' ? 'tone-danger' : 'tone-accent'}">${esc(adj.status || adj.adjudication_status)}</span>
                </div>
                <div style="font-size:12.5px;">多数投票：<strong>${String(Boolean(adj.majority_vote_used))}</strong> · 需人工复核：<strong>${String(Boolean(adj.requires_human_review))}</strong></div>
                <div style="font-size:12.5px;color:var(--text-secondary)">${esc(adj.rationale || adj.summary || '依据证据质量、原文定位、适用条件与反证强度综合裁决，绝不因人多压倒人少。')}</div>
                ${(adj.preserved_disputes || adj.unresolved_disputes || []).length ? `
                  <div class="v8w-notice danger">保留未决分歧 (${(adj.preserved_disputes || adj.unresolved_disputes).length} 项)：${esc((adj.preserved_disputes || adj.unresolved_disputes).map(d => d.topic || d.summary || JSON.stringify(d)).join('；'))}</div>` : ''}
              </div>` : ''}

            <h4 style="margin:6px 0 0;font-size:13.5px;">未调用专家（诚实标注 not_executed，绝不伪装已运行）</h4>
            ${unselected.length ? `<div class="v8w-list">
              ${unselected.map(u => `
                <div class="v8w-item" style="background:var(--surface-subtle)">
                  <div class="v8w-item-head">
                    <span class="v8w-item-title">${esc(u.role_name_zh || u.expert_id)}</span>
                    <span class="v8w-pill">not_executed</span>
                  </div>
                  <div style="font-size:12px;color:var(--text-secondary)">原因：${esc(u.reason)}</div>
                </div>`).join('')}
            </div>` : '<div class="v8w-empty">当前路由暂无跳过专家。</div>'}
          </div>
        </div>
      </div>
    `;
  }

  /* =========================================================================
   * Tab 4: Scientific Quality Dashboard V2 & Governance (Section 5.4 + 10)
   * ========================================================================= */
  function renderQualityDashboard() {
    const qa = ws.qualityAnalysis;
    const dims = qa?.quality_dimensions?.dimensions || [];
    const designAspects = qa?.research_design?.aspects || [];
    const statChecks = qa?.statistics?.detailed_checks || [];
    const claimsList = qa?.claims?.claims || [];
    const readiness = ws.submissionReadiness;
    const mem = ws.decisionMemory;
    const rulesData = ws.qualityRules;
    const candData = ws.qualityCandidates;

    return `
      <div class="v8w-card">
        <div class="v8w-card-head">
          <div>
            <h2>科研质量驾驶舱 V2（十维独立评估 · 五大学科规则包 · 投稿就绪智能）</h2>
            <p>不以单一跨学科机械总分掩盖分项缺陷；明确区分 A 数学确定性 / B 上下文方法疑点 / C 专业人工判断；绝不预测录用概率。</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;">
            <button type="button" id="v8w-export-md-btn" class="v8w-btn sm" ${ws.qualityReport?.markdown ? '' : 'disabled'}>导出 Markdown 报告</button>
            <button type="button" id="v8w-toggle-md-btn" class="v8w-btn sm subtle" ${ws.qualityReport?.markdown ? '' : 'disabled'}>${ws.qualityReportOpen ? '收起报告预览' : '预览质量报告'}</button>
          </div>
        </div>
        <div class="v8w-card-body">
          ${qa ? `
            <div class="v8w-kpi-grid">
              <div class="v8w-kpi"><span class="v8w-kpi-label">识别学科 / 研究类型</span><span class="v8w-kpi-value" style="font-size:15px;">${esc(qa.discipline)} / ${esc(qa.study_type)}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">触发风险规则 / 未报告</span><span class="v8w-kpi-value">${qa.rule_summary?.risk_detected_count ?? 0} / ${qa.rule_summary?.not_reported_count ?? 0}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">A 类数学冲突 / B 类统计疑点</span><span class="v8w-kpi-value">${qa.statistics?.summary?.deterministic_math_conflict_count ?? 0} / ${qa.statistics?.summary?.context_method_concern_count ?? 0}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">过度断言主张</span><span class="v8w-kpi-value">${qa.claims?.summary?.overstated_count ?? 0}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">不确定性等级</span><span class="v8w-kpi-value" style="font-size:15px;">${esc(qa.uncertainty_profile?.uncertainty_tier || 'medium')}</span><span class="v8w-kpi-sub">原始数据核验：false</span></div>
            </div>

            ${ws.qualityReportOpen && ws.qualityReport?.markdown ? `
              <pre class="v8w-diff-box" style="padding:12px;max-height:320px;overflow:auto;white-space:pre-wrap;">${esc(ws.qualityReport.markdown)}</pre>` : ''}

            <h3 style="margin:6px 0 0;font-size:14.5px;">一、十维科研质量独立评估矩阵（不折叠为单一总分）</h3>
            <div class="v8w-dim-grid">
              ${dims.map(d => {
                const tone = d.assessment === 'strong' || d.assessment === 'adequate' ? 'tone-success'
                  : (d.assessment === 'high_risk' || d.assessment === 'critical_risk' ? 'tone-danger' : 'tone-warning');
                return `
                  <div class="v8w-dim-card">
                    <div class="v8w-item-head">
                      <strong>${esc(d.label_zh)}</strong>
                      <span class="v8w-pill ${tone}">${esc(d.assessment)}</span>
                    </div>
                    <div style="font-size:12px;color:var(--text-secondary)">
                      证据 ${d.evidence_count} · 风险 ${(d.risks || []).length} · 未知 ${(d.unknowns || []).length} · 置信度 ${Number(d.confidence || 0).toFixed(2)}
                    </div>
                    ${(d.risks || []).length ? `<div style="font-size:12px;color:var(--danger)">${esc(d.risks.slice(0, 2).join('；'))}</div>` : ''}
                    ${(d.unknowns || []).length ? `<div style="font-size:12px;color:var(--text-muted)">未知：${esc(d.unknowns.slice(0, 1).join('；'))}</div>` : ''}
                  </div>`;
              }).join('')}
            </div>

            <div class="v8w-split" style="margin-top:8px;">
              <div>
                <h3 style="margin:0 0 8px;font-size:14px;">二、研究设计审查（11 项，按研究类型豁免不适用条款）</h3>
                <div class="v8w-table-wrap">
                  <table class="v8w-table">
                    <thead><tr><th>审查项</th><th>状态</th><th>说明</th></tr></thead>
                    <tbody>
                      ${designAspects.map(a => `
                        <tr>
                          <td><strong>${esc(a.label_zh)}</strong></td>
                          <td><span class="v8w-pill ${a.status === 'adequate' ? 'tone-success' : (a.status === 'high_risk' ? 'tone-danger' : 'tone-warning')}">${esc(a.status)}</span></td>
                          <td>${esc(a.summary)}</td>
                        </tr>`).join('')}
                    </tbody>
                  </table>
                </div>
              </div>
              <div>
                <h3 style="margin:0 0 8px;font-size:14px;">三、统计方法审查（严格区分 A/B/C 认识论类别）与主张边界</h3>
                <div class="v8w-table-wrap">
                  <table class="v8w-table">
                    <thead><tr><th>核查项</th><th>类别</th><th>状态</th><th>定位</th></tr></thead>
                    <tbody>
                      ${statChecks.slice(0, 10).map(c => `
                        <tr>
                          <td>${esc(c.check_type)}</td>
                          <td><span class="v8w-mono">${esc(String(c.epistemic_class || '').slice(0, 18))}</span></td>
                          <td><span class="v8w-pill ${c.status === 'conflict' ? 'tone-danger' : (c.status === 'needs_review' ? 'tone-warning' : 'tone-info')}">${esc(c.status)}</span></td>
                          <td>${esc(c.locator || '—')}</td>
                        </tr>`).join('')}
                    </tbody>
                  </table>
                </div>
                ${claimsList.length ? `<div class="v8w-list" style="margin-top:8px;">
                  ${claimsList.slice(0, 5).map(cl => `
                    <div class="v8w-item">
                      <div class="v8w-item-head">
                        <span class="v8w-mono">${esc(cl.claim_id)} · #${esc(cl.paragraph_id)}</span>
                        <span class="v8w-pill ${cl.strength_level === 'Potentially Overstated' ? 'tone-danger' : 'tone-warning'}">${esc(cl.strength_level)}</span>
                      </div>
                      <div style="font-size:12px;">${esc((cl.verbatim_quote || '').slice(0, 140))}</div>
                    </div>`).join('')}
                </div>` : ''}
              </div>
            </div>
          ` : '<div class="v8w-empty">请点击顶部「一键全链路质检与反证」运行深层科研质量引擎 V2。</div>'}
        </div>
      </div>

      ${readiness ? `
        <div class="v8w-card">
          <div class="v8w-card-head">
            <div><h3>投稿就绪智能（Submission Readiness Intelligence）</h3><p>${esc(readiness.honesty_notice || '绝不预测期刊录用概率，仅输出证据充分性与待修订清单。')}</p></div>
            <span class="v8w-pill tone-info">predicts_acceptance: ${String(Boolean(readiness.predicts_acceptance))} · acceptance_probability: null</span>
          </div>
          <div class="v8w-card-body">
            <div class="v8w-kpi-grid">
              <div class="v8w-kpi"><span class="v8w-kpi-label">必须解决 (Blockers)</span><span class="v8w-kpi-value">${(readiness.blockers || []).length}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">建议修订</span><span class="v8w-kpi-value">${(readiness.recommended_before_submit || []).length}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">未知待作者确认</span><span class="v8w-kpi-value">${(readiness.unknowns_requiring_author_check || []).length}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">已确认就绪</span><span class="v8w-kpi-value">${(readiness.verified_ready || []).length}</span></div>
            </div>
          </div>
        </div>` : ''}

      <div class="v8w-split">
        <div class="v8w-card">
          <div class="v8w-card-head">
            <div><h3>五大学科版本化规则包与候选规则审签</h3><p>共 ${rulesData?.total_rules ?? 0} 条生产规则 · ${rulesData?.conflicts?.length ?? 0} 项冲突 · ${candData?.total_candidates ?? 0} 条候选规则</p></div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <select id="v8w-rule-disc-filter" class="v8w-select">
                <option value="">全部 5 大学科</option>
                ${Object.entries(DISCIPLINE_LABELS).filter(([k]) => k !== 'auto').map(([k, v]) => `<option value="${k}" ${ws.ruleDisciplineFilter === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}
              </select>
              <button type="button" id="v8w-submit-cand-btn" class="v8w-btn sm" ${ws.ruleBusy ? 'disabled' : ''}>模拟模型提交候选规则</button>
            </div>
          </div>
          <div class="v8w-card-body">
            ${ws.ruleFeedback ? `<div class="v8w-notice info">${esc(ws.ruleFeedback)}</div>` : ''}
            ${(candData?.candidates || []).length ? `
              <div class="v8w-list">
                ${candData.candidates.slice(0, 5).map(c => `
                  <div class="v8w-item" style="background:var(--surface-subtle)">
                    <div class="v8w-item-head">
                      <span class="v8w-item-title">[候选区] ${esc(c.rule_id)} · ${esc(c.rule_payload?.title_zh || '')}</span>
                      <span class="v8w-pill tone-warning">${esc(c.status)} · reg=${String(Boolean(c.regression_passed))}</span>
                    </div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;">
                      <button type="button" class="v8w-btn sm" data-v8w-cand-id="${esc(c.candidate_id)}" data-v8w-cand-act="regress" ${ws.ruleBusy ? 'disabled' : ''}>运行回归测试</button>
                      <button type="button" class="v8w-btn sm primary" data-v8w-cand-id="${esc(c.candidate_id)}" data-v8w-cand-act="approve" ${ws.ruleBusy ? 'disabled' : ''}>作者审批晋升</button>
                      <button type="button" class="v8w-btn sm danger" data-v8w-cand-id="${esc(c.candidate_id)}" data-v8w-cand-act="approve_model" ${ws.ruleBusy ? 'disabled' : ''}>验证：模型越权审批→403</button>
                    </div>
                  </div>`).join('')}
              </div>` : ''}
            <div class="v8w-table-wrap">
              <table class="v8w-table">
                <thead><tr><th>规则 ID</th><th>学科</th><th>版本</th><th>状态</th><th>操作</th></tr></thead>
                <tbody>
                  ${(rulesData?.rules || []).slice(0, 12).map(r => `
                    <tr>
                      <td class="v8w-mono">${esc(r.rule_id)}</td>
                      <td>${esc(r.discipline)}</td>
                      <td>${esc(r.version)}</td>
                      <td><span class="v8w-pill ${r.enabled ? 'tone-success' : 'tone-warning'}">${r.enabled ? '已启用' : '已停用'}</span></td>
                      <td><button type="button" class="v8w-btn sm subtle" data-v8w-toggle-rule="${esc(r.rule_id)}" data-v8w-rule-next="${r.enabled ? '0' : '1'}" ${ws.ruleBusy ? 'disabled' : ''}>${r.enabled ? '停用' : '启用'}</button></td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div class="v8w-card">
          <div class="v8w-card-head">
            <div><h3>项目级研究决策记忆 (Research Decision Memory)</h3><p>严格项目隔离：external_training_allowed=false · cross_project_sharing_allowed=false</p></div>
            <span class="v8w-pill tone-accent">${(mem?.records || []).length} 条记录</span>
          </div>
          <div class="v8w-card-body">
            ${(mem?.records || []).length ? `<div class="v8w-list">
              ${mem.records.slice(0, 8).map(r => `
                <div class="v8w-item">
                  <div class="v8w-item-head">
                    <span class="v8w-mono">${esc(r.memory_id)} · ${esc(r.ticket_id || 'project')}</span>
                    <span class="v8w-pill tone-info">${esc(r.author_action)}</span>
                  </div>
                  <div style="font-size:12.5px;">规则有效性：${esc(r.rule_effectiveness)} · ${esc(r.rationale)}</div>
                </div>`).join('')}
            </div>` : '<div class="v8w-empty">作者在阅读器或工单中心完成修订复核/采纳/驳回后，决策记忆将自动沉淀于本项目隔离库。</div>'}
          </div>
        </div>
      </div>
    `;
  }

  /* =========================================================================
   * Tab 5 (V8 Round 3): Agent Trace Explorer, 10-Element Panel & 12-Act Demo
   * ========================================================================= */
  function renderJudgmentPanelHtml(panel) {
    if (!panel) return '';
    const oc = panel.original_claim || {};
    const rules = Array.isArray(panel.triggered_rules) ? panel.triggered_rules : [];
    const quotes = Array.isArray(panel.verbatim_text_evidence) ? panel.verbatim_text_evidence : [];
    const supp = Array.isArray(panel.supporting_evidence) ? panel.supporting_evidence : [];
    const cnt = Array.isArray(panel.counter_evidence) ? panel.counter_evidence : [];
    const ops = Array.isArray(panel.expert_opinions) ? panel.expert_opinions : [];
    const ind = panel.expert_independence || {};
    const unc = panel.uncertainty || {};
    const basis = panel.judgment_basis || {};
    const hc = panel.human_confirmation_required || {};
    const indVerified = Boolean(ind.independence_verified);

    return `
      <div class="v8w-card" data-v8w-judgment-panel="1">
        <div class="v8w-card-head">
          <div>
            <h3>科研判断 10 要素可解释面板（可审计证据，绝不伪造隐藏思维链）</h3>
            <p><span class="v8w-mono">${esc(panel.panel_id || '')}</span> · 来源：${esc(panel.source_kind || 'ticket')}</p>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <span class="v8w-pill tone-success">hidden_chain_of_thought_fabricated: ${String(Boolean(panel.hidden_chain_of_thought_fabricated))}</span>
            <span class="v8w-pill tone-accent">auditable_evidence_only: ${String(Boolean(panel.auditable_evidence_only))}</span>
          </div>
        </div>
        <div class="v8w-card-body">
          <div class="v8w-explain-grid">
            <div class="v8w-explain-cell"><b>1. 原始论断 (original_claim)</b>${esc(oc.text || oc.claim_text || oc.summary || '—')} <span class="v8w-mono">${oc.paragraph_id ? `(#${esc(oc.paragraph_id)})` : ''}</span></div>
            <div class="v8w-explain-cell"><b>2. 触发规则 (triggered_rules)</b>${rules.length ? esc(rules.map(r => `${r.rule_id}@${r.version || '1.0'} (${r.status || 'triggered'})`).join('；')) : '无'}</div>
            <div class="v8w-explain-cell"><b>3. 逐字原文证据 (verbatim_text_evidence)</b>${quotes.length ? quotes.slice(0, 2).map(q => `<div>[${q.verified_verbatim ? '逐字已验' : '未验证隔离'}] ${esc((q.quote || '').slice(0, 120))}</div>`).join('') : '无'}</div>
            <div class="v8w-explain-cell"><b>4. 支持证据 (supporting_evidence)</b>${esc(supp.slice(0, 2).map(s => s.summary || s.source).join('；') || '—')}</div>
            <div class="v8w-explain-cell"><b>5. 反方/替代证据 (counter_evidence)</b>${esc(cnt.slice(0, 2).map(c => c.summary || c.source).join('；') || '—')}</div>
            <div class="v8w-explain-cell"><b>6. 专家意见 (expert_opinions)</b>${esc(ops.slice(0, 3).map(o => `${o.role || o.expert_id}[${o.stance}, conf=${o.confidence}]`).join('；') || '—')}</div>
            <div class="v8w-explain-cell"><b>7. 专家独立性审计 (expert_independence)</b><span class="v8w-pill ${indVerified ? 'tone-success' : 'tone-warning'}">${esc(ind.independence_label_zh || '独立性未充分确认')}</span> ${esc((ind.reasons || []).slice(0, 2).join('；'))}</div>
            <div class="v8w-explain-cell"><b>8. 不确定性边界 (uncertainty)</b>raw_data_verified=${String(Boolean(unc.raw_data_verified))} · ${esc(unc.summary || (unc.unknowns || []).slice(0, 2).join('；') || '未访问原始实验数据')}</div>
            <div class="v8w-explain-cell"><b>9. 裁决与证据依据 (judgment_basis)</b>${esc(basis.summary || basis.epistemic_class || '—')}（majority_vote_used=${String(Boolean(basis.majority_vote_used))}）</div>
            <div class="v8w-explain-cell"><b>10. 需作者人工确认 (human_confirmation_required)</b>required=${String(Boolean(hc.required !== false))} · model_can_close=${String(Boolean(hc.model_can_close))} · ${esc(hc.reason || '须由作者核对原始记录后显式确认')}</div>
          </div>
        </div>
      </div>
    `;
  }

  function renderTraceAndDemoTab() {
    const tr = ws.traceExplorerData;
    const eff = ws.efficiencyAuditData;
    const demo = ws.demo12ActResult;
    const dag = tr?.dag_dependencies || {};
    const routing = tr?.dynamic_routing || {};
    const execOrder = tr?.execution_order || {};
    const tools = tr?.tool_calls?.invocations || [];
    const cr = tr?.counter_review_stages || {};
    const adj = tr?.conflict_adjudication || {};
    const fail = tr?.failures_and_retries || {};
    const mt = tr?.model_telemetry || {};
    const demoPanel = demo?.judgment_panel || null;
    const activeTicket = ws.tickets.find(t => t.ticket_id === ws.selectedTicketId) || ws.tickets[0] || null;
    const activePanel = (activeTicket && ws.judgmentPanelsByTicket[activeTicket.ticket_id]) || demoPanel || null;

    const orch = ws.pipelineOrchestration;
    const orchCard = orch ? `
      <div class="v8w-card" id="v8w-openjiuwen-orchestration-card">
        <div class="v8w-card-head">
          <div>
            <h2>openJiuwen Workflow 真实编排回执（默认主链路）</h2>
            <p>由 <span class="v8w-mono">openjiuwen.core.workflow.Workflow.invoke</span> 执行确定性阶段图；离线零密钥也走框架节点，0 次模型调用。</p>
          </div>
          <span class="v8w-pill tone-success">${esc(orch.engine)}</span>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px;margin-bottom:10px;">
          <div><b>Workflow ID</b><div class="v8w-mono">${esc(orch.workflow_id)}</div></div>
          <div><b>Session ID</b><div class="v8w-mono">${esc(orch.session_id || '—')}</div></div>
          <div><b>模型调用 / Token</b><div class="v8w-mono">${esc(orch.model_calls)} / 0（确定性节点）</div></div>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;">
          ${(orch.node_trace || []).map(n => `<div class="v8w-pill" title="SHA-256: ${esc(n.output_sha256)}">#${esc(n.index)} ${esc(n.node)} · ${esc(n.duration_ms)} ms · ${esc(String(n.output_sha256 || '').slice(0, 10))}…</div>`).join('')}
        </div>
      </div>` : '';
    return `${orchCard}
      <div class="v8w-card">
        <div class="v8w-card-head">
          <div>
            <h2>Agent 轨迹浏览器 × 效率与只读缓存审计 × 12 幕真实公开论文演示</h2>
            <p>100% 真实引擎执行与可审计证据；绝不伪造隐藏思维链、绝不伪造线上模型调用/Token/费用；支持 4 种真实容灾降级路径。</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <button type="button" id="v8w-trace-refresh-btn" class="v8w-btn sm" ${ws.traceBusy ? 'disabled' : ''}>刷新当前稿件轨迹</button>
            <button type="button" id="v8w-trace-eff-btn" class="v8w-btn sm" ${ws.traceBusy ? 'disabled' : ''}>运行效率与缓存审计</button>
            <select id="v8w-demo-mode-select" class="v8w-select" aria-label="12 幕演示运行模式">
              <option value="normal_offline_deterministic" ${ws.demo12ActMode === 'normal_offline_deterministic' ? 'selected' : ''}>模式 1：标准离线确定性全链路</option>
              <option value="network_degraded" ${ws.demo12ActMode === 'network_degraded' ? 'selected' : ''}>模式 2：断网/外部超时容灾降级</option>
              <option value="model_unavailable_402" ${ws.demo12ActMode === 'model_unavailable_402' ? 'selected' : ''}>模式 3：模型余额不足 HTTP 402 降级</option>
              <option value="fault_recovery_wal" ${ws.demo12ActMode === 'fault_recovery_wal' ? 'selected' : ''}>模式 4：任务中断 SQLite WAL 幂等恢复</option>
            </select>
            <button type="button" id="v8w-demo-run-btn" class="v8w-btn sm primary" ${ws.traceBusy ? 'disabled' : ''}>${ICO.play} 运行 12 幕 QASPER 真实论文演示</button>
          </div>
        </div>
        <div class="v8w-card-body">
          ${ws.traceFeedback ? `<div id="v8w-trace-feedback" class="v8w-notice ${ws.traceFeedback.includes('失败') ? 'danger' : 'ok'}">${esc(ws.traceFeedback)}</div>` : ''}

          ${tr ? `
            <div class="v8w-kpi-grid">
              <div class="v8w-kpi">
                <span class="v8w-kpi-label">Kahn DAG 与并行波次</span>
                <span class="v8w-kpi-value" style="font-size:15px;">cycle_free=${String(Boolean(dag.cycle_free))} · ${(execOrder.waves || []).length} 波次</span>
                <span class="v8w-kpi-sub">节点 ${(dag.nodes || []).length} · 边 ${(dag.edges || []).length}</span>
              </div>
              <div class="v8w-kpi">
                <span class="v8w-kpi-label">动态专家选中 / 未调用</span>
                <span class="v8w-kpi-value">${routing.selected_count ?? 0} / ${routing.unselected_count ?? 0}</span>
                <span class="v8w-kpi-sub">未调用显式标注 not_executed</span>
              </div>
              <div class="v8w-kpi">
                <span class="v8w-kpi-label">真实工具调用 / 独立反证</span>
                <span class="v8w-kpi-value">${tools.length} 次 · ${(cr.stages_completed || []).length}/5 阶段</span>
                <span class="v8w-kpi-sub">独立性：${esc(cr.independence_audit?.independence_label_zh || '独立性未充分确认')}</span>
              </div>
              <div class="v8w-kpi">
                <span class="v8w-kpi-label">诚实模型遥测 (绝不造假)</span>
                <span class="v8w-kpi-value" style="font-size:14px;">${esc(mt.model_call_status || 'not_called_offline')}</span>
                <span class="v8w-kpi-sub">succeeded=${String(Boolean(mt.model_succeeded))} · tokens=${esc(mt.actual_tokens === null || mt.actual_tokens === undefined ? 'null' : mt.actual_tokens)} · cost=${esc(mt.actual_cost_usd === null || mt.actual_cost_usd === undefined ? 'null' : mt.actual_cost_usd)}</span>
              </div>
              <div class="v8w-kpi">
                <span class="v8w-kpi-label">冲突裁决 / WAL 恢复</span>
                <span class="v8w-kpi-value" style="font-size:14px;">${esc(adj.status || 'not_executed')}</span>
                <span class="v8w-kpi-sub">majority_vote=${String(Boolean(adj.majority_vote_used))} · WAL=${String(Boolean(fail.wal_recovery?.resumed_from_wal))}</span>
              </div>
            </div>

            <div class="v8w-notice info">
              <strong>任务目标：</strong>${esc(tr.task_goal || '')} · <span class="v8w-mono">${esc(tr.trace_id || '')}</span>
            </div>

            <div class="v8w-split">
              <div class="v8w-card">
                <div class="v8w-card-head"><h3>一、任务拆解与 Kahn DAG 并行执行波次</h3><span class="v8w-pill tone-accent">耗时 ${esc(execOrder.total_elapsed_ms ?? 0)} ms</span></div>
                <div class="v8w-card-body">
                  <div class="v8w-list">
                    ${(tr.task_decomposition || []).map(st => `
                      <div class="v8w-item">
                        <div class="v8w-item-head">
                          <span class="v8w-item-title">${esc(st.title)}</span>
                          <span class="v8w-pill ${st.status === 'completed' ? 'tone-success' : (st.status === 'not_executed' ? '' : 'tone-warning')}">${esc(st.status)} · ${esc(st.elapsed_ms)} ms</span>
                        </div>
                        <div style="font-size:12px;color:var(--text-secondary)">${esc(st.summary)}</div>
                      </div>`).join('')}
                  </div>
                  ${(execOrder.waves || []).length ? `
                    <h4 style="margin:6px 0 0;font-size:13.5px;">并行执行波次 (Execution Waves)</h4>
                    <div class="v8w-wave-row">
                      ${execOrder.waves.map(w => `
                        <div class="v8w-wave-card">
                          <div class="v8w-item-head"><strong>Wave ${esc(w.wave_index)}</strong><span class="v8w-pill ${w.parallel ? 'tone-accent' : ''}">${w.parallel ? '并行' : '串行'} · ${esc(w.elapsed_ms)} ms</span></div>
                          <div style="font-size:12px;color:var(--text-secondary);margin-top:4px;">${esc((w.experts || []).join(' · '))}</div>
                        </div>`).join('')}
                    </div>` : ''}
                </div>
              </div>

              <div class="v8w-card">
                <div class="v8w-card-head"><h3>二、专家路由理由、未调用清单与工具调用轨迹</h3><span class="v8w-pill">${tools.length} 次工具调用</span></div>
                <div class="v8w-card-body">
                  <div class="v8w-list">
                    ${(routing.selected_experts || []).map(se => `
                      <div class="v8w-item">
                        <div class="v8w-item-head">
                          <span class="v8w-item-title">${esc(se.role_name_zh)} (<span class="v8w-mono">${esc(se.expert_id)}</span>)</span>
                          <span class="v8w-pill ${se.executed ? 'tone-success' : 'tone-warning'}">${se.executed ? 'executed' : 'not_executed'}</span>
                        </div>
                        <div style="font-size:12px;color:var(--text-secondary)">选中理由：${esc(se.reason)}</div>
                      </div>`).join('')}
                    ${(routing.unselected_experts || []).map(ue => `
                      <div class="v8w-item" style="background:var(--surface-subtle)">
                        <div class="v8w-item-head">
                          <span class="v8w-item-title">${esc(ue.role_name_zh)} (<span class="v8w-mono">${esc(ue.expert_id)}</span>)</span>
                          <span class="v8w-pill">not_executed</span>
                        </div>
                        <div style="font-size:12px;color:var(--text-muted)">跳过原因：${esc(ue.reason)}</div>
                      </div>`).join('')}
                  </div>
                  ${tools.length ? `
                    <div class="v8w-table-wrap">
                      <table class="v8w-table">
                        <thead><tr><th>工具名称</th><th>调用方</th><th>状态</th><th>输出摘要</th></tr></thead>
                        <tbody>
                          ${tools.slice(0, 10).map(t => `
                            <tr>
                              <td class="v8w-mono">${esc(t.tool_name)}</td>
                              <td>${esc(t.caller)}</td>
                              <td><span class="v8w-pill tone-success">${esc(t.status)}</span></td>
                              <td>${esc((t.outputs_summary || '').slice(0, 90))}</td>
                            </tr>`).join('')}
                        </tbody>
                      </table>
                    </div>` : ''}
                </div>
              </div>
            </div>
          ` : '<div class="v8w-empty">点击「刷新当前稿件轨迹」查看当前稿件完整 Agent 执行轨迹，或直接运行「12 幕 QASPER 真实论文演示」。</div>'}
        </div>
      </div>

      ${activePanel ? renderJudgmentPanelHtml(activePanel) : ''}

      ${eff ? `
        <div class="v8w-card">
          <div class="v8w-card-head">
            <div><h3>Agent 运行效率、增量复核与只读文档哈希缓存审计</h3><p>绝不牺牲证据完整性，绝不绕过独立反证，绝不缓存可变工单状态。</p></div>
            <span class="v8w-pill ${eff.all_invariants_passed ? 'tone-success' : 'tone-danger'}">all_invariants_passed: ${String(Boolean(eff.all_invariants_passed))}</span>
          </div>
          <div class="v8w-card-body">
            <div class="v8w-kpi-grid">
              <div class="v8w-kpi"><span class="v8w-kpi-label">重复专家调用</span><span class="v8w-kpi-value">${eff.duplicate_invocation_audit?.duplicate_invocation_count ?? 0}</span><span class="v8w-kpi-sub">zero_duplicate=${String(Boolean(eff.duplicate_invocation_audit?.zero_duplicate_invocations))}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">只读哈希缓存加速</span><span class="v8w-kpi-value">${esc(eff.readonly_hash_cache_audit?.speedup_factor ?? '-')}x</span><span class="v8w-kpi-sub">冷 ${esc(eff.readonly_hash_cache_audit?.cold_ms ?? '-')} ms → 热 ${esc(eff.readonly_hash_cache_audit?.warm_ms ?? '-')} ms</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">增量复核规则跳过率</span><span class="v8w-kpi-value">${Math.round((eff.incremental_recheck_audit?.followup_untouched_section_edit?.rule_skip_ratio || 0) * 100)}%</span><span class="v8w-kpi-sub">证据一致性 100%：${String(Boolean(eff.incremental_recheck_audit?.evidence_completeness_verified))}</span></div>
              <div class="v8w-kpi"><span class="v8w-kpi-label">认识论安全护栏</span><span class="v8w-kpi-value" style="font-size:14px;">read_only=${String(Boolean(eff.readonly_hash_cache_audit?.read_only_mutation_safe))}</span><span class="v8w-kpi-sub">counter_review_bypassed=${String(Boolean(eff.epistemic_safeguards?.counter_review_bypassed))}</span></div>
            </div>
          </div>
        </div>` : ''}

      ${demo ? `
        <div class="v8w-card" data-v8w-demo12-result="1">
          <div class="v8w-card-head">
            <div>
              <h3>12 幕真实公开论文全流程演示结果（${esc(demo.paper_attribution?.acl_id || 'QASPER')} · ${esc(demo.paper_attribution?.license || 'CC BY 4.0')}）</h3>
              <p>Session <span class="v8w-mono">${esc(demo.session_id)}</span> · 模式 ${esc(demo.execution_mode)} · 耗时 ${esc(demo.elapsed_ms)} ms · WAL 演示账本有效=${String(Boolean(demo.demo_ledger_chain?.valid))}</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <span class="v8w-pill ${demo.all_acts_passed ? 'tone-success' : 'tone-danger'}">${esc(demo.passed_acts)}/${esc(demo.total_acts)} 幕 PASS</span>
              <button type="button" id="v8w-demo-md-toggle" class="v8w-btn sm subtle">${ws.demoMarkdownOpen ? '收起演示报告' : '预览演示报告'}</button>
              <button type="button" id="v8w-demo-md-download" class="v8w-btn sm">导出演示 Markdown</button>
            </div>
          </div>
          <div class="v8w-card-body">
            <div class="v8w-notice info">
              真实工具调用：<strong>${(demo.actual_tools || []).length}</strong> 项 · 外网调用：<strong>${esc(demo.external_network_calls ?? 0)}</strong> ·
              模型状态：<strong>${esc(demo.actual_model_status)}</strong> · Tokens：<strong>${esc(demo.actual_tokens === null ? 'null' : demo.actual_tokens)}</strong> ·
              费用：<strong>${esc(demo.actual_cost_usd === null ? 'null' : demo.actual_cost_usd)}</strong> ·
              PDF SHA-256：<span class="v8w-mono">${esc((demo.paper_attribution?.source_pdf_sha256 || '').slice(0, 16))}…</span>
            </div>
            ${ws.demoMarkdownOpen && demo.final_report_markdown ? `<pre class="v8w-diff-box" style="padding:12px;max-height:320px;overflow:auto;white-space:pre-wrap;">${esc(demo.final_report_markdown)}</pre>` : ''}
            <div class="v8w-act-grid">
              ${(demo.acts || []).map(a => `
                <div class="v8w-act-card">
                  <div class="v8w-item-head">
                    <strong>第 ${esc(a.act)} 幕 · ${esc(a.name)}</strong>
                    <span class="v8w-pill ${a.status === 'PASS' ? 'tone-success' : 'tone-danger'}">${esc(a.status)} · ${esc(a.elapsed_ms)} ms</span>
                  </div>
                  <div style="font-size:12px;color:var(--text-secondary)">${esc(a.summary)}</div>
                </div>`).join('')}
            </div>
          </div>
        </div>` : ''}
    `;
  }

  function renderLongTaskCenterTab() {
    const tasks = Array.isArray(ws.longTasks) ? ws.longTasks : [];
    const selected = tasks.find(t => t.task_id === ws.selectedLongTaskId) || tasks[0] || null;
    const chain = ws.taskAuditChain;
    const fup = ws.proactiveFollowups;
    const fupItems = Array.isArray(fup?.followups) ? fup.followups : [];
    const exp = ws.governedExperience;
    const expRecords = Array.isArray(exp?.records) ? exp.records : [];
    const mr = ws.modelResilienceView?.live_readiness || null;
    const awaitingCnt = tasks.filter(t => t.status === 'awaiting_human').length;
    const recovCnt = tasks.filter(t => t.status === 'recoverable' || t.status === 'paused').length;
    const doneCnt = tasks.filter(t => t.status === 'completed').length;

    return `
      <div class="v8w-card">
        <div class="v8w-card-head">
          <div>
            <h2>长期科研任务中心 · openJiuwen HyperAgent / AgentOS 落地</h2>
            <p>严格 9 态生命周期 · SQLite WAL 步骤级断点零重复恢复 · 真实状态驱动主动跟进 · 受治理项目内经验沉淀与作者可审计回滚。</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <button type="button" id="v8w-task-refresh-btn" class="v8w-btn sm" ${ws.taskBusy ? 'disabled' : ''}>刷新任务与跟进</button>
            <button type="button" id="v8w-task-interrupt-btn" class="v8w-btn sm subtle" ${ws.taskBusy ? 'disabled' : ''}>模拟中断（WAL 断点）</button>
            <button type="button" id="v8w-task-create-run-btn" class="v8w-btn sm primary" ${ws.taskBusy ? 'disabled' : ''}>${ICO.play} 创建并运行至人工确认</button>
          </div>
        </div>
        <div class="v8w-card-body">
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <label for="v8w-task-goal-input" style="font-size:13px;font-weight:600;color:var(--text-secondary);">长期任务目标：</label>
            <input id="v8w-task-goal-input" type="text" class="v8w-input" style="flex:1 1 320px;" value="${esc(ws.taskGoalInput)}" placeholder="输入科研任务目标（将按 5 步 Kahn DAG 持久化执行）">
          </div>

          ${ws.taskFeedback ? `<div id="v8w-task-feedback" class="v8w-notice ${ws.taskFeedback.includes('失败') ? 'danger' : (ws.taskFeedback.includes('403') ? 'ok' : 'info')}">${esc(ws.taskFeedback)}</div>` : ''}

          <div class="v8w-kpi-grid">
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">持久化长期任务数</span>
              <span class="v8w-kpi-value">${tasks.length}</span>
              <span class="v8w-kpi-sub">待确认 ${awaitingCnt} · 可恢复 ${recovCnt} · 已完成 ${doneCnt}</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">SQLite WAL SHA-256 审计链</span>
              <span class="v8w-kpi-value" style="font-size:15px;">${chain ? (chain.valid ? '链式完好 (valid=true)' : '异常') : '待加载'}</span>
              <span class="v8w-kpi-sub">审计条目 ${chain?.checked ?? 0} · 仅追加防篡改</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">状态驱动主动跟进</span>
              <span class="v8w-kpi-value">${fupItems.length}</span>
              <span class="v8w-kpi-sub">0 虚假后台任务 · 0 未授权外发消息</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">受治理经验 / 候选规则</span>
              <span class="v8w-kpi-value">${exp?.decision_memory_count ?? 0} / ${exp?.candidate_rule_count ?? 0}</span>
              <span class="v8w-kpi-sub">external_training=false · 严禁跨项目共享</span>
            </div>
            <div class="v8w-kpi">
              <span class="v8w-kpi-label">异构模型当前机器配置（实时脱敏探测）</span>
              <span class="v8w-kpi-value" style="font-size:13px;">${esc(mr?.online_comparative_eval_status || 'Pending External API Credentials')}</span>
              <span class="v8w-kpi-sub">本机已配置 ${mr?.distinct_configured_providers_count ?? 0} / 需 ≥2 · 仅探测存在性未联网</span>
            </div>
          </div>

          <div class="v8w-split">
            <div class="v8w-card">
              <div class="v8w-card-head">
                <h3>一、9 态长期任务列表与 WAL 断点恢复</h3>
                <span class="v8w-pill tone-accent">项目：${esc(ws.projectId)}</span>
              </div>
              <div class="v8w-card-body">
                ${tasks.length ? `
                  <div class="v8w-list">
                    ${tasks.map(t => {
                      const isSel = selected && selected.task_id === t.task_id;
                      const stTone = TASK_STATUS_TONE[t.status] || '';
                      const doneSteps = (t.completed_steps || []).length;
                      const totalSteps = (t.plan_steps || []).length || 5;
                      const dup = t.recovery_state?.duplicate_executions ?? 0;
                      return `
                        <div class="v8w-item ${isSel ? 'selected' : ''}" data-v8w-select-task="${esc(t.task_id)}" style="cursor:pointer;">
                          <div class="v8w-item-head">
                            <span class="v8w-item-title">${esc(t.goal || t.task_id)}</span>
                            <span class="v8w-pill ${stTone}">${esc(t.status_label_zh || t.status)} (${esc(t.status)})</span>
                          </div>
                          <div style="font-size:12px;color:var(--text-secondary);display:flex;flex-wrap:wrap;gap:8px;">
                            <span class="v8w-mono">${esc(t.task_id)}</span>
                            <span>进度 ${doneSteps}/${totalSteps}</span>
                            <span>重复执行=${dup}</span>
                            <span>学科=${esc(t.discipline || 'auto')}</span>
                          </div>
                        </div>`;
                    }).join('')}
                  </div>
                ` : '<div class="v8w-empty">当前项目尚无长期任务。点击上方「创建并运行至人工确认」或「模拟中断（WAL 断点）」立即体验 9 态持久化与零重复恢复。</div>'}

                ${selected ? (() => {
                  const st = selected.status;
                  const steps = Array.isArray(selected.plan_steps) ? selected.plan_steps : [];
                  const rec = selected.recovery_state || {};
                  const ru = selected.risks_and_uncertainty || {};
                  const exps = selected.experts_involved?.selected || [];
                  const isTerm = st === 'completed' || st === 'cancelled';
                  return `
                    <div class="v8w-card" style="margin-top:10px;" data-v8w-task-detail="${esc(selected.task_id)}">
                      <div class="v8w-card-head">
                        <div>
                          <h4>任务详情：<span class="v8w-mono">${esc(selected.task_id)}</span></h4>
                          <p>当前状态：<strong>${esc(selected.status_label_zh || st)} (${esc(st)})</strong> · WAL 模式=${esc(rec.wal_journal_mode || 'wal')} · 检查点=${rec.checkpoint_seq ?? 0} · 复用步骤=${(rec.reused_steps || []).length} · 重复执行=${rec.duplicate_executions ?? 0}</p>
                        </div>
                      </div>
                      <div class="v8w-card-body">
                        <div style="display:flex;flex-wrap:wrap;gap:8px;">
                          ${(st === 'recoverable' || st === 'paused' || st === 'failed') ? `<button type="button" class="v8w-btn sm primary" data-v8w-task-act="resume" data-v8w-task-id="${esc(selected.task_id)}" ${ws.taskBusy ? 'disabled' : ''}>从 WAL 断点恢复（零重复执行）</button>` : ''}
                          ${st === 'awaiting_human' ? `
                            <button type="button" class="v8w-btn sm primary" data-v8w-task-act="author_approve" data-v8w-task-id="${esc(selected.task_id)}" ${ws.taskBusy ? 'disabled' : ''}>作者确认完成（人工终审）</button>
                            <button type="button" class="v8w-btn sm subtle" data-v8w-task-act="model_approve_test" data-v8w-task-id="${esc(selected.task_id)}" ${ws.taskBusy ? 'disabled' : ''}>测试模型越权确认（必返回 403）</button>
                          ` : ''}
                          ${(st === 'pending' || st === 'planning') ? `<button type="button" class="v8w-btn sm primary" data-v8w-task-act="execute" data-v8w-task-id="${esc(selected.task_id)}" ${ws.taskBusy ? 'disabled' : ''}>执行任务 DAG</button>` : ''}
                          ${!isTerm && st !== 'paused' ? `<button type="button" class="v8w-btn sm subtle" data-v8w-task-act="pause" data-v8w-task-id="${esc(selected.task_id)}" ${ws.taskBusy ? 'disabled' : ''}>暂停</button>` : ''}
                          ${!isTerm ? `<button type="button" class="v8w-btn sm subtle" data-v8w-task-act="cancel" data-v8w-task-id="${esc(selected.task_id)}" ${ws.taskBusy ? 'disabled' : ''}>取消任务</button>` : ''}
                        </div>

                        <div class="v8w-table-wrap">
                          <table class="v8w-table">
                            <thead><tr><th>DAG 步骤</th><th>执行引擎</th><th>状态</th><th>执行次数</th><th>耗时</th></tr></thead>
                            <tbody>
                              ${steps.map(s => `
                                <tr>
                                  <td><strong>${esc(s.step_id)}</strong><div style="font-size:12px;color:var(--text-secondary);">${esc(s.title)}</div></td>
                                  <td class="v8w-mono" style="font-size:12px;">${esc(s.engine)}</td>
                                  <td><span class="v8w-pill ${s.status === 'completed' ? 'tone-success' : (s.status === 'awaiting_human' ? 'tone-warning' : '')}">${esc(s.status)}</span></td>
                                  <td>${esc(s.execution_count ?? 0)}</td>
                                  <td>${s.elapsed_ms != null ? `${esc(s.elapsed_ms)} ms` : '—'}</td>
                                </tr>`).join('')}
                            </tbody>
                          </table>
                        </div>

                        <div class="v8w-notice info">
                          <strong>参与专家（${exps.length}）：</strong>${esc(exps.map(e => e.expert_id).join('、') || '按需路由')} ·
                          <strong>高风险项：</strong>${ru.high_risk_count ?? 0} ·
                          <strong>原始数据未访问：</strong>raw_data_verified=${String(Boolean(ru.raw_data_verified))} ·
                          <strong>不预测录用概率：</strong>predicts_acceptance=${String(Boolean(ru.predicts_acceptance))}
                        </div>
                      </div>
                    </div>`;
                })() : ''}
              </div>
            </div>

            <div class="v8w-card">
              <div class="v8w-card-head">
                <h3>二、状态驱动主动跟进 & 受治理经验沉淀</h3>
                <span class="v8w-pill tone-success">零伪造 · 零跨项目泄漏</span>
              </div>
              <div class="v8w-card-body">
                <h4 style="margin:0;font-size:14px;">状态驱动主动跟进（仅来源于持久化数据库状态）</h4>
                ${fupItems.length ? `
                  <div class="v8w-list">
                    ${fupItems.map(f => `
                      <div class="v8w-item" data-v8w-followup-item="1">
                        <div class="v8w-item-head">
                          <span class="v8w-item-title">${esc(f.title)}</span>
                          <span class="v8w-pill ${RISK_TONE[f.priority] || 'tone-warning'}">${esc(f.category)} · ${esc(f.priority)}</span>
                        </div>
                        <div style="font-size:12px;color:var(--text-secondary);">${esc(f.reason)}</div>
                      </div>`).join('')}
                  </div>
                ` : '<div class="v8w-empty">当前无待跟进提醒（系统绝不制造虚假定时/后台提醒）。</div>'}

                <h4 style="margin:12px 0 0;font-size:14px;">受治理经验沉淀与可审计回滚（项目内隔离）</h4>
                <div style="display:flex;flex-wrap:wrap;gap:6px;">
                  <span class="v8w-pill tone-success">external_training_allowed: ${String(Boolean(exp?.decision_memory_summary?.external_training_allowed))}</span>
                  <span class="v8w-pill tone-success">cross_project_sharing_allowed: ${String(Boolean(exp?.decision_memory_summary?.cross_project_sharing_allowed))}</span>
                  <span class="v8w-pill tone-accent">unapproved_in_production: ${exp?.unapproved_in_production_count ?? 0}</span>
                </div>
                ${expRecords.length ? `
                  <div class="v8w-list">
                    ${expRecords.slice(0, 8).map(r => `
                      <div class="v8w-item">
                        <div class="v8w-item-head">
                          <span class="v8w-item-title">${esc(r.title || r.rule_id || r.record_id)}</span>
                          <span class="v8w-pill ${r.rolled_back ? '' : (r.approval_status === 'approved' ? 'tone-success' : 'tone-warning')}">${esc(r.record_type)} · ${r.rolled_back ? '已回滚' : esc(r.approval_status || r.status || 'active')}</span>
                        </div>
                        <div style="font-size:12px;color:var(--text-secondary);">来源：${esc(r.provenance || r.origin || 'project_local')} · 适用范围：${esc(r.applicability_scope || ws.projectId)}</div>
                        ${!r.rolled_back ? `
                          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">
                            <button type="button" class="v8w-btn sm subtle" data-v8w-exp-rb-type="${esc(r.record_type)}" data-v8w-exp-rb-id="${esc(r.record_id)}" data-v8w-exp-rb-actor="author" ${ws.taskBusy ? 'disabled' : ''}>作者回滚</button>
                            <button type="button" class="v8w-btn sm subtle" data-v8w-exp-rb-type="${esc(r.record_type)}" data-v8w-exp-rb-id="${esc(r.record_id)}" data-v8w-exp-rb-actor="model" ${ws.taskBusy ? 'disabled' : ''}>测试模型回滚 (403)</button>
                          </div>` : ''}
                      </div>`).join('')}
                  </div>
                ` : '<div class="v8w-empty">当前项目暂无已沉淀经验或候选规则；在阅读器提交修订或质量驾驶舱提交候选规则后将在此统一受治理展示。</div>'}
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  /* =========================================================================
   * Localized Render (Preserves Shell, Focus & Independent Scroll Positions)
   * ========================================================================= */
  function renderMain() {
    const root = byId(ROOT_ID);
    if (!root) return;
    mountShell(root);
    updateTabBadges();

    const slot = byId('v8w-main-slot');
    if (!slot) return;

    const prevLeft = byId('v8w-left-scroll');
    const leftScrollTop = prevLeft ? prevLeft.scrollTop : (ws.savedScrollTop || 0);
    const rightScrollTop = byId('v8w-right-scroll')?.scrollTop || 0;
    const activeEl = document.activeElement;
    const focusedId = activeEl && slot.contains(activeEl) ? activeEl.id : '';
    const selStart = activeEl && typeof activeEl.selectionStart === 'number' ? activeEl.selectionStart : null;
    const selEnd = activeEl && typeof activeEl.selectionEnd === 'number' ? activeEl.selectionEnd : null;

    if (ws.activeTab === 'reader') slot.innerHTML = renderReaderV3();
    else if (ws.activeTab === 'tickets') slot.innerHTML = renderTicketV2Hub();
    else if (ws.activeTab === 'experts') slot.innerHTML = renderExpertWorkspace();
    else if (ws.activeTab === 'trace') slot.innerHTML = renderTraceAndDemoTab();
    else if (ws.activeTab === 'tasks') slot.innerHTML = renderLongTaskCenterTab();
    else slot.innerHTML = renderQualityDashboard();

    const newLeft = byId('v8w-left-scroll');
    const newRight = byId('v8w-right-scroll');
    if (newLeft) {
      newLeft.scrollTop = leftScrollTop;
      newLeft.addEventListener('scroll', () => {
        ws.savedScrollTop = newLeft.scrollTop;
        saveReadingProgress();
      }, {passive: true});
    }
    if (newRight) newRight.scrollTop = rightScrollTop;

    if (focusedId) {
      const el = byId(focusedId);
      if (el && typeof el.focus === 'function') {
        try {
          el.focus({preventScroll: true});
          if (selStart !== null && typeof el.setSelectionRange === 'function') {
            el.setSelectionRange(selStart, selEnd ?? selStart);
          }
        } catch (_) {}
      }
    }
  }

  /* =========================================================================
   * Single Delegated Event Listener & Safe Keyboard Shortcuts
   * ========================================================================= */
  function bindDelegatedEvents(root) {
    if (root.dataset.v8wDelegated === '1') return;
    root.dataset.v8wDelegated = '1';

    root.addEventListener('click', ev => {
      const tabBtn = ev.target.closest('[data-v8w-tab]');
      if (tabBtn) {
        const next = tabBtn.dataset.v8wTab;
        if (next && next !== ws.activeTab) {
          ws.activeTab = next;
          saveReadingProgress();
          if (next === 'quality' && !ws.qualityRules) refreshRulesAndCandidates().then(() => renderMain());
          if (next === 'experts' && !ws.budgetStatus) refreshBudgetStatus().then(() => renderMain());
          if (next === 'trace' && !ws.traceExplorerData && (ws.qualityAnalysis || ws.expertResult)) refreshTraceExplorer();
          if (next === 'tasks') refreshLongTaskCenter();
          renderMain();
        }
        return;
      }

      const locBtn = ev.target.closest('[data-v8w-locate]');
      if (locBtn) {
        if (locBtn.dataset.v8wLocateTicket) {
          ws.selectedTicketId = locBtn.dataset.v8wLocateTicket;
        }
        locateParagraph(locBtn.dataset.v8wLocate);
        return;
      }

      const editBtn = ev.target.closest('[data-v8w-edit-para]');
      if (editBtn) {
        const pid = editBtn.dataset.v8wEditPara;
        const p = getDocParagraphs(ws.currentDoc).find(x => x.id === pid);
        if (p) {
          ws.revisionParaId = pid;
          ws.revisionDraftText = p.text;
          ws.readerRightMode = 'revision';
          locateParagraph(pid);
        }
        return;
      }

      const copyBtn = ev.target.closest('[data-v8w-copy-coord]');
      if (copyBtn) { copyCitationCoord(copyBtn.dataset.v8wCopyCoord); return; }

      const paraTkBtn = ev.target.closest('[data-v8w-para-ticket]');
      if (paraTkBtn) {
        const pid = paraTkBtn.dataset.v8wParaTicket;
        const p = getDocParagraphs(ws.currentDoc).find(x => x.id === pid);
        ws.activeTab = 'tickets';
        ws.showCreateTicketForm = true;
        ws.newTicketParagraphId = pid;
        ws.newTicketSection = p?.section || 'Body';
        ws.newTicketQuote = (p?.text || '').slice(0, 220);
        ws.newTicketTitle = `段落 #${pid}（§${p?.section || 'Body'}）科研核查问题`;
        renderMain();
        return;
      }

      const rmBtn = ev.target.closest('[data-v8w-right-mode]');
      if (rmBtn) {
        ws.readerRightMode = rmBtn.dataset.v8wRightMode;
        if (ws.readerRightMode === 'explain') {
          const t = ws.tickets.find(x => x.ticket_id === ws.selectedTicketId) || ws.tickets[0];
          if (t && !ws.explainCardsByTicket[t.ticket_id]) loadExplainCardForTicket(t);
        }
        renderMain();
        return;
      }

      const openTkBtn = ev.target.closest('[data-v8w-open-ticket]');
      if (openTkBtn) {
        ws.selectedTicketId = openTkBtn.dataset.v8wOpenTicket;
        ws.activeTab = 'tickets';
        const t = ws.tickets.find(x => x.ticket_id === ws.selectedTicketId);
        if (t && !ws.explainCardsByTicket[t.ticket_id]) loadExplainCardForTicket(t);
        renderMain();
        return;
      }

      const selTk = ev.target.closest('[data-v8w-select-ticket]');
      if (selTk) {
        ws.selectedTicketId = selTk.dataset.v8wSelectTicket;
        const t = ws.tickets.find(x => x.ticket_id === ws.selectedTicketId);
        if (t && !ws.explainCardsByTicket[t.ticket_id]) loadExplainCardForTicket(t);
        renderMain();
        return;
      }

      const jumpReader = ev.target.closest('[data-v8w-jump-reader]');
      if (jumpReader) {
        ws.activeTab = 'reader';
        locateParagraph(jumpReader.dataset.v8wJumpReader);
        return;
      }

      const txBtn = ev.target.closest('[data-v8w-tx-id]');
      if (txBtn) { transitionTicketV2(txBtn.dataset.v8wTxId, txBtn.dataset.v8wTxTo, 'author'); return; }

      const undoBtn = ev.target.closest('[data-v8w-undo-id]');
      if (undoBtn) { undoTicketV2(undoBtn.dataset.v8wUndoId); return; }

      const modelCloseBtn = ev.target.closest('[data-v8w-test-model-close]');
      if (modelCloseBtn) { transitionTicketV2(modelCloseBtn.dataset.v8wTestModelClose, 'Resolved', 'model'); return; }

      const loadExpBtn = ev.target.closest('[data-v8w-load-explain]');
      if (loadExpBtn) {
        const t = ws.tickets.find(x => x.ticket_id === loadExpBtn.dataset.v8wLoadExplain);
        if (t) loadExplainCardForTicket(t);
        return;
      }

      const loadJpBtn = ev.target.closest('[data-v8w-load-judgment]');
      if (loadJpBtn) {
        const t = ws.tickets.find(x => x.ticket_id === loadJpBtn.dataset.v8wLoadJudgment);
        if (t) loadJudgmentPanelForTicket(t);
        return;
      }

      const ruleBtn = ev.target.closest('[data-v8w-toggle-rule]');
      if (ruleBtn) { toggleRuleEnabled(ruleBtn.dataset.v8wToggleRule, ruleBtn.dataset.v8wRuleNext === '1'); return; }

      const candBtn = ev.target.closest('[data-v8w-cand-id]');
      if (candBtn) {
        const act = candBtn.dataset.v8wCandAct;
        if (act === 'approve_model') candidateRuleAction(candBtn.dataset.v8wCandId, 'approve', 'model');
        else candidateRuleAction(candBtn.dataset.v8wCandId, act, 'author');
        return;
      }

      const selTask = ev.target.closest('[data-v8w-select-task]');
      if (selTask) {
        ws.selectedLongTaskId = selTask.dataset.v8wSelectTask;
        renderMain();
        return;
      }

      const taskActBtn = ev.target.closest('[data-v8w-task-act]');
      if (taskActBtn) {
        runLongTaskAction(taskActBtn.dataset.v8wTaskId, taskActBtn.dataset.v8wTaskAct);
        return;
      }

      const expRbBtn = ev.target.closest('[data-v8w-exp-rb-id]');
      if (expRbBtn) {
        rollbackGovernedExperience(expRbBtn.dataset.v8wExpRbType, expRbBtn.dataset.v8wExpRbId, expRbBtn.dataset.v8wExpRbActor || 'author');
        return;
      }

      const btn = ev.target.closest('button');
      if (!btn) return;
      if (btn.id === 'v8w-run-pipeline-btn') { runFullPipeline(); return; }
      if (btn.id === 'v8w-notif-toggle') { ws.notifOpen = !ws.notifOpen; renderStatusAndNotifs(); return; }
      if (btn.id === 'v8w-notif-close') { ws.notifOpen = false; renderStatusAndNotifs(); return; }
      if (btn.id === 'v8w-notif-clear') { ws.notifications = []; renderStatusAndNotifs(); return; }
      if (btn.id === 'v8w-toc-toggle') { ws.tocCollapsed = !ws.tocCollapsed; renderMain(); return; }
      if (btn.id === 'v8w-jump-back') { jumpHistoryStep(-1); return; }
      if (btn.id === 'v8w-jump-fwd') { jumpHistoryStep(1); return; }
      if (btn.id === 'v8w-search-prev') { stepSearchHit(-1); return; }
      if (btn.id === 'v8w-search-next') { stepSearchHit(1); return; }
      if (btn.id === 'v8w-diff-mode-toggle') { ws.diffViewMode = ws.diffViewMode === 'split' ? 'inline' : 'split'; renderMain(); return; }
      if (btn.id === 'v8w-trace-refresh-btn') { refreshTraceExplorer(); return; }
      if (btn.id === 'v8w-trace-eff-btn') { runEfficiencyAudit(); return; }
      if (btn.id === 'v8w-demo-run-btn') { run12ActDemo(); return; }
      if (btn.id === 'v8w-demo-md-toggle') { ws.demoMarkdownOpen = !ws.demoMarkdownOpen; renderMain(); return; }
      if (btn.id === 'v8w-demo-md-download') { downloadDemoMarkdown(); return; }
      if (btn.id === 'v8w-recover-draft-btn') { applyRecoveredDraft(); return; }
      if (btn.id === 'v8w-discard-draft-btn') { clearDraftFromLocal(ws.manuscriptKey); ws.recoveredDraftBanner = false; renderMain(); return; }
      if (btn.id === 'v8w-sel-clear-btn') { ws.selectionText = ''; ws.selectionParagraphId = ''; renderMain(); return; }
      if (btn.id === 'v8w-sel-copy-btn') { copyCitationCoord(ws.selectionParagraphId, ws.selectionText); return; }
      if (btn.id === 'v8w-sel-ticket-btn') {
        const p = getDocParagraphs(ws.currentDoc).find(x => x.id === ws.selectionParagraphId);
        createTicketV2({
          title: `选区问题：${ws.selectionText.slice(0, 42)}`,
          risk_level: 'high',
          section: p?.section || 'Body',
          paragraph_id: ws.selectionParagraphId || '',
          verbatim_quote: ws.selectionText,
          revision_suggestion: '请针对选中原文核对原始数据或补充适用条件限定。',
        });
        ws.selectionText = '';
        ws.selectionParagraphId = '';
        return;
      }
      if (btn.id === 'v8w-sel-counter-btn') {
        ws.expertIssue = `针对选区原文执行独立反证核查：${ws.selectionText.slice(0, 120)}`;
        ws.activeTab = 'experts';
        ws.selectionText = '';
        runExpertsAction('counter');
        return;
      }
      if (btn.id === 'v8w-impact-btn') { previewRevisionImpact(); return; }
      if (btn.id === 'v8w-submit-recheck-btn') { submitRevisionAndRecheck({verbalOnlyTest: false}); return; }
      if (btn.id === 'v8w-verbal-only-btn') { submitRevisionAndRecheck({verbalOnlyTest: true}); return; }
      if (btn.id === 'v8w-toggle-new-ticket') { ws.showCreateTicketForm = !ws.showCreateTicketForm; renderMain(); return; }
      if (btn.id === 'v8w-new-tk-cancel') { ws.showCreateTicketForm = false; renderMain(); return; }
      if (btn.id === 'v8w-new-tk-submit') {
        createTicketV2({
          title: ws.newTicketTitle.trim() || '新建科研质量问题工单',
          risk_level: ws.newTicketRisk,
          section: ws.newTicketSection.trim() || 'Body',
          paragraph_id: ws.newTicketParagraphId.trim(),
          verbatim_quote: ws.newTicketQuote.trim(),
        });
        return;
      }
      if (btn.id === 'v8w-refresh-tickets') { refreshTicketsMetadata().then(() => renderMain()); return; }
      if (btn.id === 'v8w-exp-route-btn') { runExpertsAction('route'); return; }
      if (btn.id === 'v8w-exp-exec-btn') { runExpertsAction('execute'); return; }
      if (btn.id === 'v8w-exp-cr-btn') { runExpertsAction('counter'); return; }
      if (btn.id === 'v8w-export-md-btn') { downloadQualityMarkdown(); return; }
      if (btn.id === 'v8w-toggle-md-btn') { ws.qualityReportOpen = !ws.qualityReportOpen; renderMain(); return; }
      if (btn.id === 'v8w-submit-cand-btn') { submitDemoCandidateRule(); return; }
      if (btn.id === 'v8w-task-refresh-btn') { refreshLongTaskCenter(); return; }
      if (btn.id === 'v8w-task-create-run-btn') { createAndRunLongTask({simulateInterrupt: false}); return; }
      if (btn.id === 'v8w-task-interrupt-btn') { createAndRunLongTask({simulateInterrupt: true}); return; }
    });

    /* Text selection detection in Reader V3 left pane */
    root.addEventListener('mouseup', ev => {
      if (ws.activeTab !== 'reader') return;
      const paraEl = ev.target.closest('[data-v8w-para-id]');
      if (!paraEl) return;
      const sel = window.getSelection ? String(window.getSelection()).trim() : '';
      if (sel.length >= 6) {
        ws.selectionText = sel.slice(0, 360);
        ws.selectionParagraphId = paraEl.dataset.v8wParaId || '';
        renderMain();
      }
    });

    root.addEventListener('input', ev => {
      const t = ev.target;
      if (t.id === 'v8w-reader-search') { ws.readerSearch = t.value; ws.searchHitIndex = 0; renderMain(); }
      else if (t.id === 'v8w-rev-textarea') {
        ws.revisionDraftText = t.value;
        saveDraftToLocal();
        const diffEl = root.querySelector('.v8w-diff-box');
        if (diffEl) {
          const orig = getDocParagraphs(ws.originalDoc).find(p => p.id === ws.revisionParaId)?.text || '';
          const wrap = document.createElement('div');
          wrap.innerHTML = renderSimpleDiff(orig, ws.revisionDraftText);
          diffEl.replaceWith(wrap.firstElementChild);
        }
      } else if (t.id === 'v8w-rev-response') { ws.revisionAuthorResponse = t.value; saveDraftToLocal(); }
      else if (t.id === 'v8w-tk-note') ws.ticketActionNote = t.value;
      else if (t.id === 'v8w-new-tk-title') ws.newTicketTitle = t.value;
      else if (t.id === 'v8w-new-tk-section') ws.newTicketSection = t.value;
      else if (t.id === 'v8w-new-tk-pid') ws.newTicketParagraphId = t.value;
      else if (t.id === 'v8w-new-tk-quote') ws.newTicketQuote = t.value;
      else if (t.id === 'v8w-exp-issue') ws.expertIssue = t.value;
      else if (t.id === 'v8w-task-goal-input') ws.taskGoalInput = t.value;
    });

    root.addEventListener('change', ev => {
      const t = ev.target;
      if (t.id === 'v8w-doc-select') {
        if (t.value === 'qasper_2021' || t.value === 'scifact_2020') {
          loadPublicPaper(t.value, {autoRun: true});
        } else {
          initDocument(t.value);
          runFullPipeline();
        }
      } else if (t.id === 'v8w-disc-select') {
        ws.disciplineOverride = t.value;
        runFullPipeline();
      } else if (t.id === 'v8w-para-filter') {
        ws.readerParaFilter = t.value;
        renderMain();
      } else if (t.id === 'v8w-reader-ratio') {
        ws.readerRatio = t.value;
        saveReadingProgress();
        renderMain();
      } else if (t.id === 'v8w-demo-mode-select') {
        ws.demo12ActMode = t.value;
      } else if (t.id === 'v8w-rev-para-sel') {
        ws.revisionParaId = t.value;
        const p = getDocParagraphs(ws.currentDoc).find(x => x.id === t.value);
        ws.revisionDraftText = p?.text || '';
        locateParagraph(t.value);
      } else if (t.id === 'v8w-rev-confirm') {
        ws.revisionAuthorConfirmed = t.checked;
      } else if (t.id === 'v8w-tk-filter-status') {
        ws.ticketFilterStatus = t.value;
        refreshTicketsMetadata().then(() => renderMain());
      } else if (t.id === 'v8w-tk-filter-risk') {
        ws.ticketFilterRisk = t.value;
        refreshTicketsMetadata().then(() => renderMain());
      } else if (t.id === 'v8w-tk-sort') {
        ws.ticketSortBy = t.value;
        refreshTicketsMetadata().then(() => renderMain());
      } else if (t.id === 'v8w-tk-awaiting') {
        ws.ticketAwaitingOnly = t.checked;
        refreshTicketsMetadata().then(() => renderMain());
      } else if (t.id === 'v8w-tk-dispute') {
        ws.ticketDisputeOnly = t.checked;
        refreshTicketsMetadata().then(() => renderMain());
      } else if (t.id === 'v8w-new-tk-risk') {
        ws.newTicketRisk = t.value;
      } else if (t.id === 'v8w-exp-risk') {
        ws.expertRisk = t.value;
      } else if (t.id === 'v8w-rule-disc-filter') {
        ws.ruleDisciplineFilter = t.value;
        refreshRulesAndCandidates().then(() => renderMain());
      }
    });
  }

  /* Safe keyboard shortcuts respecting native input/textarea/select/contenteditable */
  function bindGlobalShortcuts() {
    document.addEventListener('keydown', ev => {
      const root = byId(ROOT_ID);
      if (!root || root.hidden) return;
      const tag = (ev.target?.tagName || '').toLowerCase();
      const inEditable = tag === 'input' || tag === 'textarea' || tag === 'select' || ev.target?.isContentEditable;

      if (ev.key === 'Escape') {
        if (ws.notifOpen || ws.selectionText) {
          ws.notifOpen = false;
          ws.selectionText = '';
          ws.selectionParagraphId = '';
          renderStatusAndNotifs();
          renderMain();
        }
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && !ev.shiftKey && ev.key.toLowerCase() === 'f' && ws.activeTab === 'reader') {
        const searchBox = byId('v8w-reader-search');
        if (searchBox) {
          ev.preventDefault();
          searchBox.focus();
          searchBox.select();
        }
        return;
      }
      if (inEditable) return;
      if (ev.altKey && ev.key === 'ArrowLeft') {
        ev.preventDefault();
        jumpHistoryStep(-1);
      } else if (ev.altKey && ev.key === 'ArrowRight') {
        ev.preventDefault();
        jumpHistoryStep(1);
      }
    });
  }

  function ensureInitialized() {
    if (ws.initialized) return;
    ws.initialized = true;
    initDocument(ws.docSource);
    renderStatusAndNotifs();
    renderMain();
    runFullPipeline();
  }

  function init() {
    const root = byId(ROOT_ID);
    if (!root || ws.mounted) return;
    ws.mounted = true;
    mountShell(root);
    bindGlobalShortcuts();

    const observer = new MutationObserver(() => {
      if (!root.hidden) {
        ensureInitialized();
      }
    });
    observer.observe(root, {attributes: true, attributeFilter: ['hidden']});

    if (!root.hidden) {
      ensureInitialized();
    }

    window.lunhengWorkspaceV3 = {
      switchTab: tab => {
        ensureInitialized();
        if (['reader', 'tickets', 'experts', 'quality', 'trace', 'tasks'].includes(tab)) {
          ws.activeTab = tab;
          if (tab === 'trace' && !ws.traceExplorerData && (ws.qualityAnalysis || ws.expertResult)) {
            refreshTraceExplorer();
          }
          if (tab === 'tasks') {
            refreshLongTaskCenter();
          }
          renderMain();
        }
      },
      runFullPipeline: () => {
        ensureInitialized();
        return runFullPipeline();
      },
      locateParagraph: pid => {
        ensureInitialized();
        ws.activeTab = 'reader';
        locateParagraph(pid);
      },
      loadPublicPaper: (paperId = 'qasper_2021') => {
        ensureInitialized();
        ws.activeTab = 'reader';
        return loadPublicPaper(paperId, {autoRun: true});
      },
      openNewTicket: () => {
        ensureInitialized();
        ws.activeTab = 'tickets';
        ws.showCreateTicketForm = true;
        renderMain();
      },
      openRevisionPanel: () => {
        ensureInitialized();
        ws.activeTab = 'reader';
        ws.readerRightMode = 'revision';
        renderMain();
      },
      openTicket: ticketId => {
        ensureInitialized();
        ws.selectedTicketId = ticketId;
        ws.activeTab = 'tickets';
        const t = ws.tickets.find(x => x.ticket_id === ticketId);
        if (t && !ws.explainCardsByTicket[t.ticket_id]) loadExplainCardForTicket(t);
        renderMain();
      },
      exportReport: () => {
        ensureInitialized();
        downloadQualityMarkdown();
      },
      switchProject: projectId => {
        ensureInitialized();
        if (!projectId) return;
        ws.projectId = String(projectId);
        pushNotif('info', '已切换科研工作空间项目', `当前项目：${ws.projectId}`);
        runFullPipeline();
      },
      run12ActDemo: (mode = 'normal_offline_deterministic') => {
        ensureInitialized();
        ws.activeTab = 'trace';
        return run12ActDemo(mode);
      },
      refreshTraceExplorer: () => {
        ensureInitialized();
        ws.activeTab = 'trace';
        return refreshTraceExplorer();
      },
      state: ws,
    };
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
