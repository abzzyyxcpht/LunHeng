# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Social Sciences & Psychology quality rule pack (APA JARS-Quant / OSF / TOP Guidelines)."""
from __future__ import annotations

from typing import Any

DISCIPLINE_META: dict[str, Any] = {
    'discipline_id': 'social_psych',
    'label_zh': '社会科学与心理学',
    'label_en': 'Social Sciences & Psychology',
    'description': (
        '覆盖 APA JARS-Quant、TOP Guidelines 与心理学/社会科学方法论规范：'
        '预注册与探索性/确证性分析分离、统计效能与样本代表性（WEIRD 外推边界）、'
        '心理测量信度与构念效度（Cronbach α / CFA）、多重比较与 p-hacking 控制、'
        '需求特征与社会期许偏差及效应量/置信区间规范报告。'
    ),
    'is_builtin': True,
}

RULES: list[dict[str, Any]] = [
    {
        'rule_id': 'SOC-PREREG-001',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '研究预注册与确证性/探索性分析清晰边界',
        'title_en': 'Preregistration & Confirmatory vs. Exploratory Analysis Separation',
        'applicable_study_types': ['survey_psych', 'experimental_bench', 'observational'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于心理学、行为实验与社会科学实证调查研究。',
        },
        'required_evidence': [
            '预注册平台与编号（OSF / AsPredicted / AEA RCT Registry）或明确声明未预注册',
            '清晰区分预先假设的确证性分析（confirmatory）与事后探索性分析（exploratory）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:preregister(?:ed|ing)|pre-?registration|OSF|AsPredicted|AEA\s+Registry)\b.{0,180}\b(?:confirmatory|exploratory|hypothesis|protocol)\b',
                r'\b(?:not\s+preregistered|unregistered)\b.{0,120}\b(?:exploratory|interpreted\s+cautiously)\b',
                r'预注册.{0,80}(?:确证性|探索性|OSF|AsPredicted)|(?:明确区分|分离)确证性.{0,20}探索性',
            ],
            'partial_patterns': [
                r'\b(?:preregister(?:ed|ing)|pre-?registration|OSF|AsPredicted|exploratory\s+analysis|confirmatory\s+analysis)\b|预注册|探索性分析|确证性分析',
            ],
            'violation_patterns': [
                r'\b(?:post[- ]?hoc\s+(?:subgroup\s+)?(?:analysis|finding).{0,120}(?:definitively\s+proves?|confirms?\s+beyond\s+doubt|confirmatory\s+proof))\b',
                r'(?:事后分析|探索性亚组).{0,60}(?:确证性证明|决定性证明|充分确证)',
            ],
            'negation_patterns': [
                r'\b(?:hypothesis[- ]?generating\s+only|requires?\s+preregistered\s+replication|interpreted\s+as\s+exploratory)\b|仅作探索性参考|尚需预注册重复验证',
            ],
            'absent_status': 'not_reported',
            'description': '核查是否披露预注册状态及确证性/探索性边界，防范 HARKing 与事后确证化。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '明确披露预注册与确证/探索划分视为 satisfied；事后分析宣称确证证明记为 risk_detected；未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['materials_synthesis'], 'reason': '非行为/社会科学研究不适用。'},
        ],
        'source_basis': 'APA JARS-Quant (Appelbaum et al., 2018) & TOP Guidelines Standard 6 (Preregistration)',
        'test_cases': [
            {
                'name': 'osf_preregistered_split_clear',
                'study_type': 'survey_psych',
                'text': 'Hypotheses and analysis plan were preregistered on OSF (osf.io/abcd1), strictly separating confirmatory and exploratory analyses.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'post_hoc_claimed_definitive',
                'study_type': 'survey_psych',
                'text': 'Our post-hoc subgroup analysis definitively proves the policy intervention across schools.',
                'expected_status': 'risk_detected',
            },
            {
                'name': 'preregistration_not_mentioned',
                'study_type': 'survey_psych',
                'text': 'We surveyed 150 participants using an online questionnaire about workplace stress.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency', 'conclusion_boundary_reasonableness'],
        'remediation_hint': '明确声明研究是否预注册（附 OSF/AsPredicted 链接），并严格区分预先设定的确证性检验与事后探索性分析。',
    },
    {
        'rule_id': 'SOC-POW-002',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '统计效能依据与样本代表性（WEIRD 外推边界）',
        'title_en': 'Statistical Power Justification & Sample Representativeness (WEIRD Boundary)',
        'applicable_study_types': ['survey_psych', 'observational', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查样本量先验效能分析与抽样框代表性/跨文化外推边界说明。',
        },
        'required_evidence': [
            '先验样本量/统计效能依据（如 G*Power、1-β=0.80/0.90、最小兴趣效应量）',
            '抽样框与人口学特征描述及对便利样本/大学生样本（WEIRD）的外推边界限定',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:G\*?Power|a\s+priori\s+power\s+analysis|power\s+calculation|statistical\s+power\s+(?:of\s+)?0?\.[89]|sensitivity\s+power\s+analysis)\b.{0,220}\b(?:representativeness|WEIRD|generaliz(?:ability|ation)\s+(?:is\s+)?limited|sampling\s+frame|demographic|stratified\s+sample)\b',
                r'(?:先验效能分析|G\*?Power|样本量计算).{0,100}(?:代表性|抽样框|外推边界|人口学特征|WEIRD)',
            ],
            'satisfy_all_groups': [
                [
                    r'\b(?:G\*?Power|a\s+priori\s+power\s+analysis|power\s+calculation|statistical\s+power\s+(?:of\s+)?0?\.[89]|sensitivity\s+power\s+analysis)\b',
                    r'先验效能分析|G\*?Power|样本量计算',
                ],
                [
                    r'\b(?:representativeness|WEIRD|limits?\s+generalizability|generaliz(?:ability|ation)\s+(?:is\s+)?limited|sampling\s+frame|stratified\s+sample)\b',
                    r'代表性|抽样框|外推边界|外推性受限|WEIRD',
                ],
            ],
            'partial_patterns': [
                r'\b(?:G\*?Power|power\s+analysis|power\s+calculation|convenience\s+sample|WEIRD|sampling\s+frame|undergraduate)\b|效能分析|样本量计算|便利样本|大学生样本',
            ],
            'violation_patterns': [
                r'\b(?:(?:undergraduate|college\s+student|convenience|online\s+MTurk)\s+sample.{0,140}(?:all\s+human\s+populations?|universally\s+applicable|generalizes?\s+to\s+all\s+humans?))\b',
                r'(?:便利样本|大学生样本).{0,80}(?:所有人群|全人类普遍适用|普遍适用)',
            ],
            'negation_patterns': [
                r'\b(?:may\s+not\s+generalize|limits?\s+generalizability|WEIRD\s+sample\s+limitation)\b|外推性受限|不可推广至所有人群',
            ],
            'absent_status': 'not_reported',
            'description': '核查先验统计效能计算与抽样代表性外推限定。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '同时具备效能依据与抽样/外推边界讨论视为 satisfied；便利样本宣称全人类普适记为 risk_detected；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['materials_synthesis', 'ml_benchmark'], 'reason': '面向人类行为与社会科学抽样设计。'},
        ],
        'source_basis': 'Henrich, Heine & Norenzayan (2010) BBS (WEIRD) & Simons, Shoda & Lindsay (2017) Constraints on Generality (COG)',
        'test_cases': [
            {
                'name': 'power_and_weird_boundary_reported',
                'study_type': 'survey_psych',
                'text': 'An a priori power analysis (G*Power, power = 0.90) targeted N = 420; we note our WEIRD sampling frame limits generalizability beyond educated urban adults.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'undergraduate_sample_universal_overclaim',
                'study_type': 'survey_psych',
                'text': 'In an online undergraduate sample (N = 28), this trait generalizes to all human populations universally.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'limitations_disclosure', 'conclusion_boundary_reasonableness'],
        'remediation_hint': '补充先验统计效能计算依据（G*Power/预期效应量），并在讨论中明确写出样本外推约束（Constraints on Generality）。',
    },
    {
        'rule_id': 'SOC-PSYCH-003',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '量表心理测量信度与构念效度报告',
        'title_en': 'Psychometric Reliability & Construct Validity Reporting',
        'applicable_study_types': ['survey_psych'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [
                r'\b(?:scale|questionnaire|survey|Likert|inventory|subscale|construct|measure|psychometric|self[- ]?report)\b',
                r'量表|问卷|李克特|调查|构念|自评|测验',
            ],
            'exclude_patterns': [],
            'description': '适用于采用量表、问卷或心理测验构念测量的社会科学与心理学研究。',
        },
        'required_evidence': [
            '内部一致性信度（Cronbach\'s α / McDonald\'s ω / ICC / 重测信度）',
            '结构或构念效度检验（CFA / EFA / CFI / RMSEA / AVE）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:Cronbach\'?s?\s*(?:alpha|α)|McDonald\'?s?\s*(?:omega|ω)|composite\s+reliability|ICC|test[- ]?retest\s+reliability)\b.{0,220}\b(?:CFA|confirmatory\s+factor|EFA|factor\s+analysis|CFI|RMSEA|construct\s+validity|convergent\s+validity|AVE)\b',
                r'\b(?:CFA|confirmatory\s+factor|construct\s+validity)\b.{0,220}\b(?:Cronbach\'?s?\s*(?:alpha|α)|McDonald\'?s?\s*(?:omega|ω)|reliability)\b',
                r'(?:Cronbach|克朗巴赫|内部一致性信度|重测信度).{0,100}(?:验证性因子分析|CFA|结构效度|构念效度|RMSEA)',
            ],
            'partial_patterns': [
                r'\b(?:Cronbach\'?s?\s*(?:alpha|α)|McDonald\'?s?\s*(?:omega|ω)|CFA|EFA|reliability|validity)\b|信度|效度|因子分析',
            ],
            'violation_patterns': [
                r'\b(?:unvalidated\s+(?:ad[- ]?hoc|single[- ]?item)\s+scale\s+without\s+reliability|Cronbach\'?s?\s*(?:alpha|α)\s*=\s*0\.[1-4]\d)\b',
                r'未经信效度检验的自编量表',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查量表研究是否报告当前样本的信度与效度指标。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '同时报告当前样本信度（α/ω）与效度（CFA/EFA）视为 satisfied；仅报其一记为 partial；缺失记为 not_reported。',
        'exceptions': [
            {'study_types': ['materials_synthesis', 'ml_benchmark', 'meta_analysis'], 'reason': '非量表/问卷构念研究不适用。'},
        ],
        'source_basis': 'APA JARS-Quant Measurement Psychometrics & Flake & Fried (2020) "Measurement Schmeasurement"',
        'test_cases': [
            {
                'name': 'cronbach_and_cfa_reported',
                'study_type': 'survey_psych',
                'text': 'The anxiety questionnaire showed strong reliability (Cronbach\'s alpha = 0.87) and good construct validity in CFA (CFI = 0.96, RMSEA = 0.04).',
                'expected_status': 'satisfied',
            },
            {
                'name': 'survey_missing_psychometrics',
                'study_type': 'survey_psych',
                'text': 'Participants completed a 10-item Likert survey rating daily stress and sleep.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'statistical_reporting_completeness', 'evidence_consistency'],
        'remediation_hint': '在方法节补充当前样本的量表信度（Cronbach\'s α / McDonald\'s ω）及结构效度（CFA/EFA 拟合指数）。',
    },
    {
        'rule_id': 'SOC-MULT-004',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '多重比较校正与 p-hacking / 研究者自由度防线',
        'title_en': 'Multiple Comparisons Control & Researcher Degrees of Freedom',
        'applicable_study_types': ['survey_psych', 'observational', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:multiple[- ]?(?:comparisons?|tests?|testing|outcomes?|hypotheses|regressions?|correlations?)|\d{2,}\s+(?:[a-z-]+\s+)?(?:outcomes?|tests?|comparisons?|hypotheses|variables?|items?)|subgroup|post[- ]?hoc|Bonferroni|FDR|Benjamini[- ]?Hochberg|Holm)\b',
                r'多重比较|多重检验|两两比较|\d{2,}\s*(?:项|个)[\u4e00-\u9fff]{0,4}(?:指标|检验|结局|假设|测验)|亚组|Bonferroni|FDR',
            ],
            'exclude_patterns': [],
            'description': '当研究执行多项假设检验、多结局回归或多组两两比较时触发。',
        },
        'required_evidence': [
            '多重检验校正方法（Bonferroni / Holm / Benjamini-Hochberg FDR / 多层部分池化）',
            '说明排除异常值、停止收集样本与变量筛选规则未依赖检验显著性',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:Bonferroni|Benjamini[- ]?Hochberg|\bFDR\b|false\s+discovery\s+rate|Holm[- ]?Bonferroni|Tukey|Šidák|Sidak|family[- ]?wise\s+error)\b',
                r'Bonferroni|FDR\s*校正|Benjamini[- ]?Hochberg|Holm\s*校正|多重检验校正',
            ],
            'partial_patterns': [
                r'\b(?:adjusted\s+p[- ]?values?|alpha\s+adjusted)\b|校正后\s*p\s*值',
            ],
            'violation_patterns': [
                r'\b(?:without\s+(?:any\s+)?multiple[- ]?(?:comparison|testing)\s+correction|unadjusted\s+across\s+\d+\s+(?:tests?|outcomes?)|stopped\s+data\s+collection\s+once\s+p\s*<|optional\s+stopping)\b',
                r'未进行多重(?:检验|比较)校正|显著后即停止收集样本',
            ],
            'negation_patterns': [
                r'\b(?:applied\s+(?:Bonferroni|FDR|Benjamini[- ]?Hochberg|Holm))\b|采用.{0,12}(?:Bonferroni|FDR)校正',
            ],
            'absent_status': 'not_reported',
            'description': '核查多项检验是否说明多重比较校正策略并防范未校正的多重检验假阳性膨胀。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '多项检验且明确报告校正方法记为 satisfied；明确未校正记为 risk_detected；未交代校正情况记为 not_reported。',
        'exceptions': [
            {'study_types': ['materials_synthesis'], 'reason': '非多假设社科检验场景不适用。'},
        ],
        'source_basis': 'Simmons, Nelson & Simonsohn (2011) Psychological Science "False-Positive Psychology" & APA JARS',
        'test_cases': [
            {
                'name': 'fdr_correction_applied',
                'study_type': 'survey_psych',
                'text': 'Across 12 outcome tests, we applied Benjamini-Hochberg FDR correction to control false discoveries.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'multiple_tests_uncorrected_violation',
                'study_type': 'survey_psych',
                'text': 'We ran 15 bivariate tests across outcomes without multiple-comparison correction and highlighted p = 0.04.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['statistical_reporting_completeness', 'evidence_consistency'],
        'remediation_hint': '在执行多项检验或亚组比较时报告经 Bonferroni/Holm/BH-FDR 校正后的 p 值，或将未校正结果明确标注为探索性。',
    },
    {
        'rule_id': 'SOC-CONF-005',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '需求特征、社会期许偏差与注意力质控检查',
        'title_en': 'Demand Characteristics, Social Desirability & Attention Checks',
        'applicable_study_types': ['survey_psych', 'observational'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于问卷调查与人类行为观察研究的数据质量与偏差控制审查。',
        },
        'required_evidence': [
            '线上/问卷数据质量控制（attention checks / 答题时长阈值 / 重复 IP 过滤）',
            '对社会期许偏差（social desirability）、需求特征（demand characteristics）或共同方法偏差（common method bias）的应对或讨论',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:attention\s+checks?|manipulation\s+check|social\s+desirability|demand\s+characteristics?|common\s+method\s+bias|Harman\'?s?\s+single[- ]?factor|anonymized\s+responses?|counterbalanc(?:ed|ing))\b',
                r'注意力检测|操纵检验|社会期许偏差|需求特征|共同方法偏差|平衡顺序',
            ],
            'partial_patterns': [
                r'\b(?:covariates?\s+controlled|confound(?:er|ing)|excluded\s+incomplete)\b|协变量控制|剔除无效问卷',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查调查/行为研究是否报告注意力质控、操纵检验或社会期许/需求特征防偏倚控制。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '披露注意力质控、操纵检验或偏倚控制手段记为 satisfied；未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'materials_synthesis'], 'reason': '非人类问卷/行为实验不适用。'},
        ],
        'source_basis': 'APA JARS-Quant & Peer et al. (2022) Behavior Research Methods Data Quality Guidelines',
        'test_cases': [
            {
                'name': 'attention_checks_and_bias_discussed',
                'study_type': 'survey_psych',
                'text': 'Two embedded attention checks filtered inattentive respondents, and anonymity mitigated social desirability bias.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'no_data_quality_check',
                'study_type': 'survey_psych',
                'text': 'Participants answered an online survey and scores were correlated.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency', 'limitations_disclosure'],
        'remediation_hint': '在方法节说明问卷质控规则（注意力检验项、作答时长筛选）与缓解社会期许/共同方法偏差的设计措施。',
    },
    {
        'rule_id': 'SOC-ETH-006',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '人类受试者伦理审批、知情同意与事后说明',
        'title_en': 'Human Subjects IRB Approval, Consent & Debriefing',
        'applicable_study_types': ['survey_psych', 'observational', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于所有涉及人类受试者的心理学与社会科学实证研究。',
        },
        'required_evidence': [
            '机构伦理审查委员会（IRB / Ethics Committee）审批说明与知情同意',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:IRB|Institutional\s+Review\s+Board|Ethics\s+Committee|ethical\s+approval)\b.{0,180}\b(?:informed\s+consent|consent|debrief(?:ed|ing))\b',
                r'(?:伦理委员会|伦理审批|IRB).{0,80}(?:知情同意|自愿参与)',
            ],
            'partial_patterns': [
                r'\b(?:IRB|Ethics\s+Committee|informed\s+consent|debriefing)\b|伦理审批|知情同意',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查人类受试者伦理审批与知情同意披露。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '缺失伦理披露仅标记 not_reported，绝不推定研究未获伦理审批。',
        'exceptions': [
            {'study_types': ['meta_analysis', 'ml_benchmark'], 'reason': '非直接人类受试者采集研究不适用。'},
        ],
        'source_basis': 'APA Ethical Principles of Psychologists (Standard 8) & Belmont Report',
        'test_cases': [
            {
                'name': 'irb_consent_present',
                'study_type': 'survey_psych',
                'text': 'The study received IRB approval (IRB-SOC-2025-19) and all participants provided written informed consent.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'irb_not_reported',
                'study_type': 'observational',
                'text': '我们对 300 名中学学生开展了纵向问卷追踪。',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency'],
        'remediation_hint': '在方法或伦理声明中补充机构伦理审批编号、知情同意取得流程及被试报酬/事后解释（如涉及）情况。',
    },
    {
        'rule_id': 'SOC-EFFECT-007',
        'discipline': 'social_psych',
        'version': '1.0.0',
        'title_zh': '效应量、置信区间与实质意义解释规范（APA）',
        'title_en': 'Effect Size, Confidence Interval & Substantive Significance Reporting',
        'applicable_study_types': ['survey_psych', 'observational', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\bp\s*[<≤=]\s*0?\.\d+|\bstatistically\s+significant\b|统计(?:学)?显著|显著差异',
            ],
            'exclude_patterns': [],
            'description': '当稿件报告假设检验 p 值或统计学显著性结论时触发。',
        },
        'required_evidence': [
            '标准化效应量（Cohen\'s d / Pearson r / β / η² / OR）与 95% 置信区间',
            '区分统计学显著性与实际/政策实质意义，避免仅凭 p < 0.05 定性',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r"(?:\b(?:Cohen'?s?\s*d|(?<![A-Za-z])d\s*=|(?<![A-Za-z])r\s*=|eta\^?2|η²|partial\s+eta|beta\s*=|β\s*=|odds\s+ratio|OR\s*=)\b|效应量).{0,180}(?:\b95\s*[%％]\s*CI\b|95\s*[%％]\s*置信区间)",
                r"(?:\b95\s*[%％]\s*CI\b|95\s*[%％]\s*置信区间).{0,180}(?:\b(?:Cohen'?s?\s*d|(?<![A-Za-z])d\s*=|(?<![A-Za-z])r\s*=|eta\^?2|η²|β\s*=)\b|效应量)",
            ],
            'partial_patterns': [
                r"\b(?:Cohen'?s?\s*d|(?<![A-Za-z])d\s*=|(?<![A-Za-z])r\s*=|eta\^?2|η²|95\s*[%％]\s*CI)\b|效应量|置信区间",
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查显著性结论是否同时报告效应量与置信区间。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '同时报告效应量与 95% CI 视为 satisfied；仅报告其一记为 partial；仅报 p 值无效应量与 CI 记为 not_reported。',
        'exceptions': [
            {'study_types': ['materials_synthesis'], 'reason': '面向社会科学与心理学统计报告规范。'},
        ],
        'source_basis': 'APA Publication Manual (7th Ed.) & ASA Statement on Statistical Significance and P-Values (Wasserstein & Lazar, 2016)',
        'test_cases': [
            {
                'name': 'effect_size_and_ci_both_reported',
                'study_type': 'survey_psych',
                'text': 'Intervention improved scores with Cohen\'s d = 0.42, 95% CI [0.23, 0.61], p < 0.001.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'p_value_only_missing_effect_and_ci',
                'study_type': 'observational',
                'text': '两组在 12 项测验上均达到统计显著（p < 0.05），证明改革有效。',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['statistical_reporting_completeness', 'result_interpretability'],
        'remediation_hint': '请按 APA 规范补充精确 p 值、标准化效应量（d / r / η² / β）及对应 95% 置信区间，并讨论实质意义。',
    },
]
