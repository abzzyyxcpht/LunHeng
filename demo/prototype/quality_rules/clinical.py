# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Clinical Medicine & Public Health quality rule pack (CONSORT / STROBE / PRISMA)."""
from __future__ import annotations

from typing import Any

DISCIPLINE_META: dict[str, Any] = {
    'discipline_id': 'clinical',
    'label_zh': '临床医学与公共卫生',
    'label_en': 'Clinical Medicine & Public Health',
    'description': (
        '覆盖 CONSORT 2010、STROBE、PRISMA 规范：伦理/IRB、前瞻性试验注册、'
        'RCT 随机化与分配隐藏（严禁对观察性研究强加 RCT 随机要求）、ITT vs PP、'
        '主要/次要终点一致性、混杂控制与因果表述边界。'
    ),
    'is_builtin': True,
}

RULES: list[dict[str, Any]] = [
    {
        'rule_id': 'CLIN-ETH-001',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': '临床伦理审批（IRB）与知情同意声明',
        'title_en': 'IRB / Ethics Approval & Informed Consent Disclosure',
        'applicable_study_types': ['rct', 'observational', 'survey_psych'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于涉及人类受试者或临床病历数据的 RCT、队列与横断面研究。',
        },
        'required_evidence': [
            '伦理委员会（IRB / Ethics Committee）审批机构与批号',
            '知情同意取得情况或豁免依据（如回顾性去标识化数据豁免知情同意）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:IRB|Institutional\s+Review\s+Board|Ethics\s+Committee|Declaration\s+of\s+Helsinki|ethical\s+approval)\b.{0,180}\b(?:informed\s+consent|waiv(?:ed|er)\s+(?:of\s+)?(?:informed\s+)?consent|written\s+consent)\b',
                r'\b(?:informed\s+consent|waiv(?:ed|er)\s+(?:of\s+)?consent)\b.{0,180}\b(?:IRB|Institutional\s+Review\s+Board|Ethics\s+Committee|ethical\s+approval)\b',
                r'(?:伦理委员会|医学伦理|IRB).{0,80}(?:知情同意|豁免知情同意)|(?:知情同意|豁免知情同意).{0,80}(?:伦理委员会|医学伦理|IRB)',
            ],
            'partial_patterns': [
                r'\b(?:IRB|Institutional\s+Review\s+Board|Ethics\s+Committee|ethical\s+approval|informed\s+consent)\b|伦理审批|伦理委员会|知情同意',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查临床研究是否报告 IRB 审批及知情同意（或豁免）声明。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '仅核查文本披露；缺少描述记为 not_reported，绝不推定研究未经伦理审批。',
        'exceptions': [
            {'study_types': ['meta_analysis'], 'reason': '仅基于已发表汇总数据的系统综述/荟萃分析通常豁免独立受试者 IRB。'},
        ],
        'source_basis': 'Declaration of Helsinki & ICMJE Recommendations (Protection of Research Participants)',
        'test_cases': [
            {
                'name': 'irb_and_consent_reported',
                'study_type': 'observational',
                'text': 'This study was approved by the Institutional Review Board (IRB-2025-88) with a waiver of informed consent for de-identified EHR data.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'ethics_not_reported',
                'study_type': 'observational',
                'text': 'We analyzed hospital discharge records from 450 adult patients admitted between 2021 and 2023.',
                'expected_status': 'not_reported',
            },
            {
                'name': 'meta_analysis_exempt',
                'study_type': 'meta_analysis',
                'text': 'We pooled summary hazard ratios from 12 published cohorts.',
                'expected_status': 'not_applicable',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '在方法节补充伦理审查委员会名称、审批批件编号及知情同意书签署或豁免说明。',
    },
    {
        'rule_id': 'CLIN-REG-002',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': '临床试验前瞻性注册号披露（仅限干预性 RCT）',
        'title_en': 'Prospective Clinical Trial Registration (RCT Only)',
        'applicable_study_types': ['rct'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '仅适用于随机对照试验（RCT）；观察性研究不强加临床试验注册号要求。',
        },
        'required_evidence': [
            '公共临床试验注册平台及注册号（如 ClinicalTrials.gov NCTxxxxxxxx、ChiCTR、ISRCTN、EudraCT）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:NCT\d{8}|ChiCTR\d+|ISRCTN\d+|ACTRN\d+|EudraCT|UMIN\d+|ClinicalTrials\.gov|trial\s+registration\s*(?:number|no\.?|:))\b',
                r'临床试验注册号|中国临床试验注册中心|ChiCTR|NCT\d{8}',
            ],
            'partial_patterns': [
                r'\b(?:registered\s+trial|prospectively\s+registered)\b|已前瞻性注册',
            ],
            'violation_patterns': [
                r'\b(?:trial\s+was\s+not\s+registered|unregistered\s+clinical\s+trial)\b|未进行临床试验注册',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查 RCT 是否报告公共临床试验注册号。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '仅核查 RCT 稿件中是否披露注册编号；观察性研究自动标记为 not_applicable。',
        'exceptions': [
            {'study_types': ['observational', 'meta_analysis', 'survey_psych'], 'reason': '观察性/非干预研究不适用 RCT 强制注册条款。'},
        ],
        'source_basis': 'CONSORT 2010 Item 23 (Registration) & ICMJE Trial Registration Policy',
        'test_cases': [
            {
                'name': 'rct_with_nct_number',
                'study_type': 'rct',
                'text': 'This double-blind randomized controlled trial was prospectively registered at ClinicalTrials.gov (NCT05123456).',
                'expected_status': 'satisfied',
            },
            {
                'name': 'rct_missing_registration',
                'study_type': 'rct',
                'text': 'Patients were randomly allocated to receive drug A or placebo for 12 weeks.',
                'expected_status': 'not_reported',
            },
            {
                'name': 'observational_not_applicable',
                'study_type': 'observational',
                'text': 'This retrospective observational cohort study evaluated 3,000 patients from EHR records.',
                'expected_status': 'not_applicable',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency'],
        'remediation_hint': '在摘要与方法节补充 ClinicalTrials.gov / ChiCTR / ISRCTN 等前瞻性注册编号与注册日期。',
    },
    {
        'rule_id': 'CLIN-RAND-003',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': 'RCT 随机序列生成、分配隐藏与盲法实施（严禁误用于观察性研究）',
        'title_en': 'RCT Randomization, Allocation Concealment & Blinding (Strict Non-RCT Guard)',
        'applicable_study_types': ['rct'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '严格仅适用于 RCT；观察性/横断面/病例对照研究必须判为 not_applicable，严禁误罚！',
        },
        'required_evidence': [
            '随机序列生成方法（计算机随机/分层区组随机）',
            '分配隐藏机制（中央网络随机/密封不透明信封/药房盲装）及设盲对象（受试者/研究者/结局评估者）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:allocation\s+concealment|concealed\s+allocation|central\s+(?:web-?based\s+)?randomization|interactive\s+web\s+response|IWRS|sealed\s+opaque\s+envelopes?)\b.{0,220}\b(?:double[- ]?blind|triple[- ]?blind|blind(?:ed|ing)|masked|open[- ]?label\s+with\s+blinded\s+outcome)\b',
                r'\b(?:double[- ]?blind|triple[- ]?blind|blind(?:ed|ing)|masked)\b.{0,220}\b(?:allocation\s+concealment|concealed\s+allocation|central\s+randomization|IWRS|sealed\s+opaque|computer[- ]?generated\s+random)\b',
                r'(?:分配隐藏|中央随机|信封隐藏|计算机随机序列).{0,100}(?:双盲|单盲|设盲|盲法评估)',
            ],
            'partial_patterns': [
                r'\b(?:random(?:ly|ized|ised)\s+(?:assigned|allocated)|double[- ]?blind|single[- ]?blind|open[- ]?label)\b|随机分组|双盲|单盲',
            ],
            'violation_patterns': [
                r'\b(?:allocated\s+by\s+(?:birth\s+date|alternation|hospital\s+number)|quasi[- ]?randomized\s+claimed\s+as\s+RCT)\b',
                r'按住院号(?:奇偶)?分组|交替分组',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查 RCT 是否完整披露随机序列生成、分配隐藏与盲法；观察性研究自动返回 not_applicable。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': (
            '严格按研究类型触发：仅当 study_type=rct 时检查；观察性/横断面研究恒返 not_applicable；RCT 缺失细节记为 not_reported。'
        ),
        'exceptions': [
            {
                'study_types': ['observational', 'meta_analysis', 'survey_psych', 'ml_benchmark', 'materials_synthesis'],
                'reason': '观察性/非干预研究本质上不进行干预随机分配，绝不强制要求 RCT 随机化或分配隐藏。',
            },
        ],
        'source_basis': 'CONSORT 2010 Items 8a–11b (Randomisation, Allocation Concealment, Blinding)',
        'test_cases': [
            {
                'name': 'rct_full_consort_randomization_blinding',
                'study_type': 'rct',
                'text': 'Participants were randomized 1:1 via central IWRS with allocation concealment, and both patients and outcome assessors were double-blinded.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'rct_missing_allocation_concealment_partial',
                'study_type': 'rct',
                'text': 'Eligible patients were randomly assigned to two groups and followed for 6 months.',
                'expected_status': 'partial',
            },
            {
                'name': 'observational_study_strictly_not_applicable',
                'study_type': 'observational',
                'text': 'We conducted a retrospective observational cohort study of 2,500 hypertensive patients.',
                'expected_status': 'not_applicable',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency'],
        'remediation_hint': '请按 CONSORT 2010 条目 8–11 补充随机序列生成、分配隐藏机制及受试者/研究者/结局评价者设盲细节。',
    },
    {
        'rule_id': 'CLIN-ITT-004',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': 'RCT 意向性分析（ITT）与失访/脱落流图披露',
        'title_en': 'Intention-to-Treat (ITT) vs. Per-Protocol & Attrition Reporting',
        'applicable_study_types': ['rct'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于干预性 RCT，审查主要分析是否遵循 ITT 原则及脱落披露。',
        },
        'required_evidence': [
            '意向性分析（Intention-to-treat / mITT）作为主要分析人群，或明确同时报告 ITT 与符合方案集（PP）',
            '各组入组、脱落、失访人数及原因（CONSORT 流程图）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:intention[- ]?to[- ]?treat|\bITT\b|\bmITT\b|modified\s+intention[- ]?to[- ]?treat)\b',
                r'意向性分析|意向治疗分析|\bITT\b',
            ],
            'partial_patterns': [
                r'\b(?:lost\s+to\s+follow[- ]?up|attrition|dropout|CONSORT\s+flow)\b|失访|脱落|CONSORT\s*流程图',
            ],
            'violation_patterns': [
                r'\b(?:per[- ]?protocol\s+(?:analysis\s+)?only|only\s+per[- ]?protocol|excluded\s+non[- ]?adherent\s+patients?\s+from\s+the\s+primary\s+analysis)\b',
                r'仅进行符合方案集分析|仅采用\s*PP\s*分析',
            ],
            'negation_patterns': [
                r'\b(?:intention[- ]?to[- ]?treat|\bITT\b|\bmITT\b)\b|意向性分析',
            ],
            'absent_status': 'not_reported',
            'description': '核查 RCT 是否报告 ITT 分析原则或存在仅做 PP 分析且排除失访/不依从受试者的偏倚风险。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '仅适用于 RCT；报告 ITT/mITT 视为 satisfied；仅做 PP 分析触发 risk_detected；未说明记为 not_reported。',
        'exceptions': [
            {'study_types': ['observational', 'meta_analysis', 'survey_psych'], 'reason': '非随机干预试验不适用 ITT/PP 规则。'},
        ],
        'source_basis': 'CONSORT 2010 Items 13 & 16 (Participant Flow & Numbers Analysed / ITT)',
        'test_cases': [
            {
                'name': 'rct_itt_reported',
                'study_type': 'rct',
                'text': 'Primary efficacy was analyzed in the intention-to-treat (ITT) population with sensitivity per-protocol analysis.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'rct_per_protocol_only_risk',
                'study_type': 'rct',
                'text': 'Because 24% dropped out, we performed per-protocol analysis only and excluded non-adherent patients from the primary analysis.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'statistical_reporting_completeness', 'evidence_consistency'],
        'remediation_hint': '主要疗效分析应报告全部随机化受试者的意向性分析（ITT）结果，并以 CONSORT 流程图说明各组脱落及原因。',
    },
    {
        'rule_id': 'CLIN-ENDP-005',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': '主要终点与次要终点清晰界定与前后一致',
        'title_en': 'Primary & Secondary Endpoint Specification and Alignment',
        'applicable_study_types': ['rct', 'observational'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于临床试验与临床队列研究。',
        },
        'required_evidence': [
            '预先明确的主要终点（primary outcome/endpoint）与时间窗定义',
            '区分次要/探索性终点，避免在主要终点阴性时以次要终点夸大结论',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:primary\s+(?:outcome|endpoint)|prespecified\s+primary)\b',
                r'主要终点|主要结局指标|预设主要终点',
            ],
            'partial_patterns': [
                r'\b(?:outcome\s+measure|endpoints?|follow[- ]?up\s+outcomes?)\b|结局指标|终点指标',
            ],
            'violation_patterns': [
                r'\b(?:primary\s+(?:outcome|endpoint)\s+was\s+not\s+(?:statistically\s+)?significant.{0,120}(?:proves?\s+efficacy|confirms?\s+clinical\s+benefit|effective\s+treatment))\b',
                r'主要终点无统计学差异.{0,60}(?:证明(?:了)?疗效|确证有效)',
            ],
            'negation_patterns': [
                r'\b(?:secondary\s+endpoints?\s+(?:are|should\s+be\s+considered)\s+exploratory|did\s+not\s+meet\s+its\s+primary\s+endpoint)\b',
                r'未达到主要终点|次要终点仅作探索性解读',
            ],
            'absent_status': 'not_reported',
            'description': '核查临床稿件是否明确界定主要终点，并监测主要终点阴性却强行宣称疗效的 spin 风险。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '明确界定主要终点视为 satisfied；发现主要终点阴性但以强疗效定论则触发 risk_detected；未说明记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'materials_synthesis'], 'reason': '非临床结局研究不适用。'},
        ],
        'source_basis': 'CONSORT 2010 Item 6a & STROBE Item 7 (Outcomes)',
        'test_cases': [
            {
                'name': 'primary_endpoint_defined',
                'study_type': 'observational',
                'text': 'The primary outcome was 30-day all-cause mortality, and secondary outcomes included ICU readmission.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'primary_negative_spin_risk',
                'study_type': 'rct',
                'text': 'Although the primary endpoint was not statistically significant (p = 0.24), our regimen confirms clinical benefit across patients.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'conclusion_boundary_reasonableness', 'evidence_consistency'],
        'remediation_hint': '在方法节清晰定义主要与次要终点及评估时间窗，结论必须与主要终点统计结果保持严格一致。',
    },
    {
        'rule_id': 'CLIN-STROBE-006',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': '观察性研究混杂因素识别与统计校正（STROBE）',
        'title_en': 'Observational Study Confounder Identification & Adjustment (STROBE)',
        'applicable_study_types': ['observational'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '专为观察性/回顾性/横断面/病例对照临床研究设计（替代 RCT 随机化检查）。',
        },
        'required_evidence': [
            '识别潜在混杂变量（年龄、性别、合并症、基线严重度等）',
            '说明混杂校正方法（多因素回归、倾向性评分匹配/IPTW、分层分析或工具变量）及残余混杂讨论',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:multivariable|multivariate|adjusted\s+(?:for|odds\s+ratio|hazard\s+ratio|model)|propensity\s+score|IPTW|inverse\s+probability|confound(?:er|ing|ers)\s+(?:adjusted|controlled|accounted)|stratified\s+analysis|instrumental\s+variable)\b',
                r'多因素(?:回归|校正|调整)|倾向性评分|混杂(?:因素|变量)?(?:校正|控制|调整)|逆概率加权|分层分析',
            ],
            'partial_patterns': [
                r'\b(?:confound(?:er|ing)|baseline\s+characteristics|covariates?)\b|混杂因素|协变量|基线特征',
            ],
            'violation_patterns': [
                r'\b(?:no\s+confounder\s+adjustment\s+was\s+performed|unadjusted\s+comparison\s+only)\b|未校正任何混杂因素|仅做单因素未校正比较',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查观察性研究是否报告混杂因素控制与多因素/倾向性评分校正。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '报告具体混杂校正策略视为 satisfied；仅提及混杂未交代校正记为 partial；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['rct', 'meta_analysis', 'ml_benchmark'], 'reason': '面向观察性临床研究的 STROBE 专项规范。'},
        ],
        'source_basis': 'STROBE Statement Items 7, 12a & 16a (Confounders & Statistical Control)',
        'test_cases': [
            {
                'name': 'strobe_propensity_and_multivariable_adjusted',
                'study_type': 'observational',
                'text': 'We adjusted for age, sex, and comorbidities using multivariable Cox regression and propensity score matching, while noting potential residual confounding.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'observational_no_confounder_mention',
                'study_type': 'observational',
                'text': 'In this retrospective cohort of 500 patients, group A had lower readmission than group B (p = 0.03).',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'statistical_reporting_completeness', 'limitations_disclosure'],
        'remediation_hint': '按 STROBE 条目 12 列出潜在混杂变量及多因素校正/倾向性评分方法，并在局限性中讨论未测量残余混杂。',
    },
    {
        'rule_id': 'CLIN-CAUS-007',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': '观察性研究因果疗效过度推断防线',
        'title_en': 'Observational Study Causal Overclaiming Guard',
        'applicable_study_types': ['observational'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '针对观察性/回顾性/横断面研究的结论措辞边界检查。',
        },
        'required_evidence': [
            '使用关联性而非干预性因果表述（如 associated with / linked to）',
            '未在无随机对照或准实验识别前提下宣称“证明疗效/直接预防死亡/治愈”',
        ],
        'evaluation_logic': {
            'mode': 'prohibition_guard',
            'satisfy_patterns': [
                r'\b(?:associated\s+with|association\s+between|correlat(?:ed|es)|cannot\s+(?:establish|prove)\s+causality|precludes?\s+causal\s+inference)\b',
                r'与.{0,12}相关|关联性|无法确立因果|不能证明因果',
            ],
            'partial_patterns': [],
            'violation_patterns': [
                r'\b(?:prevents?\s+(?:death|mortality|stroke|disease|recurrence)|cures?|proves?\s+(?:treatment\s+)?efficacy|definitively\s+reduces?\s+mortality|confirms?\s+(?:a\s+)?causal\s+(?:effect|benefit)|treatment\s+causes?|drug\s+causes?)\b',
                r'证明了?(?:干预|治疗)?疗效|直接降低死亡率|有效预防并治愈|确证因果效应|治疗导致.{0,8}康复',
            ],
            'negation_patterns': [
                r'\b(?:does\s+not\s+prove|cannot\s+establish\s+causality|not\s+causal|precludes?\s+causal|associational\s+rather\s+than\s+causal)\b',
                r'不能证明因果|无法确立因果|并非因果|仅表明相关',
            ],
            'absent_status': 'not_reported',
            'description': '检测观察性研究是否误用强干预因果疗效表述；若使用克制关联表述则判为 satisfied。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '依据逐字措辞与否定护栏进行判定，仅提示语言边界越界，绝不指控学术不端。',
        'exceptions': [
            {'study_types': ['rct'], 'reason': '随机对照试验可在符合设计前提下讨论干预因果效应。'},
        ],
        'source_basis': 'STROBE Interpretation Guidelines & JAMA / NEJM Reporting Guidance on Observational Studies',
        'test_cases': [
            {
                'name': 'observational_claims_prevents_mortality',
                'study_type': 'observational',
                'text': 'In this retrospective EHR cohort, statin use prevents mortality and proves treatment efficacy.',
                'expected_status': 'risk_detected',
            },
            {
                'name': 'observational_cautious_association',
                'study_type': 'observational',
                'text': 'In this retrospective cohort, statin exposure was associated with lower 30-day mortality, though residual confounding precludes causal inference.',
                'expected_status': 'satisfied',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['conclusion_boundary_reasonableness', 'research_design_quality'],
        'remediation_hint': '将干预性因果动词替换为关联性表述（如 "was associated with"），并明确指出尚需前瞻性随机对照试验验证因果疗效。',
    },
    {
        'rule_id': 'CLIN-PRISMA-008',
        'discipline': 'clinical',
        'version': '1.0.0',
        'title_zh': '系统综述与荟萃分析 PRISMA 核心透明度',
        'title_en': 'PRISMA Systematic Review & Meta-Analysis Completeness',
        'applicable_study_types': ['meta_analysis'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '仅适用于系统综述与荟萃分析（meta_analysis）。',
        },
        'required_evidence': [
            'PRISMA 规范与检索数据库/策略、PROSPERO 注册号',
            '纳入研究偏倚风险评估（RoB 2 / NOS / ROBINS-I）及异质性指标（I² / Q 检验）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:PRISMA|PROSPERO)\b.{0,240}\b(?:I\^?2|I²|heterogeneity|risk\s+of\s+bias|RoB\s*2|Newcastle[- ]?Ottawa|ROBINS-I)\b',
                r'\b(?:I\^?2|I²|heterogeneity)\b.{0,240}\b(?:risk\s+of\s+bias|RoB\s*2|Newcastle[- ]?Ottawa|PRISMA)\b',
                r'PRISMA.{0,120}(?:异质性|偏倚风险|PROSPERO)|(?:异质性|偏倚风险).{0,120}PRISMA',
            ],
            'partial_patterns': [
                r'\b(?:PRISMA|PROSPERO|PubMed|Embase|I\^?2|I²|heterogeneity|random[- ]?effects|funnel\s+plot)\b|系统综述|荟萃分析|异质性|发表偏倚',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查荟萃分析是否报告 PRISMA 流程、偏倚风险评估与异质性统计量。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '报告 PRISMA/PROSPERO、偏倚风险工具与异质性评估视为 satisfied；缺失记为 not_reported。',
        'exceptions': [
            {'study_types': ['rct', 'observational', 'experimental_bench'], 'reason': '仅适用于系统综述与荟萃分析。'},
        ],
        'source_basis': 'PRISMA 2020 Statement (Page et al., 2021, BMJ)',
        'test_cases': [
            {
                'name': 'prisma_complete',
                'study_type': 'meta_analysis',
                'text': 'Following PRISMA 2020 (PROSPERO CRD42025001234), we assessed risk of bias with RoB 2 and quantified heterogeneity using I2 = 34%.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'meta_analysis_missing_prisma_and_bias',
                'study_type': 'meta_analysis',
                'text': 'We pooled 10 studies and obtained a combined odds ratio of 0.72.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency', 'statistical_reporting_completeness'],
        'remediation_hint': '补充 PROSPERO 注册号、完整检索式、筛选流程图、纳入研究偏倚风险评分及异质性（I²）与发表偏倚分析。',
    },
]
