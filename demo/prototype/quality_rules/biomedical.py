# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Biomedical & Life Sciences quality rule pack (ARRIVE 2.0 / MIQE / ICLAC)."""
from __future__ import annotations

from typing import Any

DISCIPLINE_META: dict[str, Any] = {
    'discipline_id': 'biomedical',
    'label_zh': '生物医学与生命科学',
    'label_en': 'Biomedical & Life Sciences',
    'description': (
        '覆盖动物实验 ARRIVE 2.0、qPCR MIQE、生物重复与技术重复区分、细胞系 STR 鉴定、'
        '抗体特异性验证、试剂/实验协议可重复性及伪重复风险审查。'
    ),
    'is_builtin': True,
}

RULES: list[dict[str, Any]] = [
    {
        'rule_id': 'BIO-REP-001',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '生物学重复与技术重复明确区分',
        'title_en': 'Biological vs. Technical Replicates Distinction',
        'applicable_study_types': ['experimental_bench', 'unknown'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [
                r'\b(?:replicates?|triplicate|duplicate|in\s+vitro|in\s+vivo|assay|cells?|mice|rats?|western\s+blot|qPCR|ELISA|flow\s+cytometry)\b',
                r'重复|三复孔|生物学重复|技术重复|细胞|小鼠|大鼠|体外|体内|检测',
            ],
            'exclude_patterns': [],
            'description': '适用于包含细胞、动物或分子生物学实验测定的生命科学稿件。',
        },
        'required_evidence': [
            '明确区分生物学重复（独立动物/独立细胞批次/独立培养）与技术重复（复孔/同一样本多次测定）',
            '说明用于统计检验与误差棒计算的独立样本量 n 定义',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:biological\s+replicates?|independent\s+(?:biological\s+)?experiments?|independent\s+(?:mice|animals|donors|cultures|batches))\b.{0,120}\b(?:technical\s+replicates?|triplicate|duplicate|wells?)\b',
                r'\b(?:technical\s+replicates?|triplicate|wells?)\b.{0,120}\b(?:biological\s+replicates?|independent\s+(?:mice|animals|experiments?))\b',
                r'生物学重复.{0,60}技术重复|技术重复.{0,60}生物学重复|独立生物学重复',
            ],
            'partial_patterns': [
                r'\b(?:biological\s+replicates?|independent\s+experiments?|triplicate|replicates?)\b|复孔|重复实验',
            ],
            'violation_patterns': [
                r'\b(?:technical\s+replicates?\s+were\s+treated\s+as\s+independent|triplicate\s+wells?\s+were\s+analyzed\s+as\s+independent\s+samples?)\b',
                r'将技术重复(?:作为|视为)独立样本',
            ],
            'negation_patterns': [
                r'\b(?:not\s+treated\s+as\s+independent|averaged\s+per\s+biological\s+replicate|nested\s+within\s+animal)\b',
                r'未将技术重复视为独立样本|按生物学重复取均值',
            ],
            'absent_status': 'not_reported',
            'description': '核查文本是否明确区分生物学重复与技术重复，或存在将技术重复混为独立样本的伪重复表述。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': (
            '须在方法或图注中同时交代生物学重复定义与技术重复处理方式；未提及时仅标记 not_reported，不得断言作者未做重复。'
        ),
        'exceptions': [
            {'study_types': ['meta_analysis', 'ml_benchmark'], 'reason': '非湿实验研究不适用细胞/动物重复规范。'},
        ],
        'source_basis': 'ARRIVE 2.0 Essential 10 (Percie du Sert et al., 2020, PLOS Biology) & Nature Portfolio Life Sciences Reporting Summary',
        'test_cases': [
            {
                'name': 'biological_and_technical_clearly_separated',
                'study_type': 'experimental_bench',
                'text': 'All assays included n = 6 biological replicates (independent mice) measured in technical triplicate wells.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'missing_replicate_distinction_honest_not_reported',
                'study_type': 'experimental_bench',
                'text': 'Cell viability was measured after 24 h of compound exposure using an absorbance reader.',
                'expected_status': 'not_reported',
            },
            {
                'name': 'technical_replicates_treated_as_independent',
                'study_type': 'experimental_bench',
                'text': 'In this cell assay, technical replicates were treated as independent samples in the two-sample t-test.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency', 'reproducibility_information'],
        'remediation_hint': '在方法节与图注中明确区分独立生物学重复数（如独立动物或独立培养批次）与技术复孔数，并说明统计检验基于生物学重复单元。',
    },
    {
        'rule_id': 'BIO-ANI-002',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '动物实验分组随机化与结局评估盲法',
        'title_en': 'Animal Cohort Randomization & Outcome Assessment Blinding',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:mice|mouse|murine|rats?|rodents?|zebrafish|rabbits?|porcine|primate|xenograft|in\s+vivo\s+(?:model|experiment|study)|animal\s+(?:model|cohort|experiment))\b',
                r'小鼠|大鼠|实验动物|裸鼠|荷瘤|动物模型|体内实验',
            ],
            'exclude_patterns': [],
            'description': '仅当稿件明确涉及活体动物实验模型时触发。',
        },
        'required_evidence': [
            '动物分组随机化方法（如随机数字表/区组随机）',
            '结局指标测量、病理评分或行为学评价是否对分组设盲',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:random(?:ly|ized|ised|ization|isation)\s+(?:assigned|allocated|divided|grouped)|block\s+randomization)\b.{0,180}\b(?:blind(?:ed|ing)|masked)\b',
                r'\b(?:blind(?:ed|ing)|masked)\b.{0,180}\b(?:random(?:ly|ized|ised|ization|isation))\b',
                r'随机分组.{0,80}(?:盲法|设盲|单盲|双盲)|(?:盲法|设盲|单盲|双盲).{0,80}随机分组',
            ],
            'partial_patterns': [
                r'\b(?:random(?:ly|ized|ised|ization|isation)|blind(?:ed|ing)|masked)\b|随机分组|盲法|设盲',
            ],
            'violation_patterns': [
                r'\b(?:animals?\s+were\s+not\s+randomized|no\s+randomization\s+or\s+blinding\s+was\s+performed|unblinded\s+subjective\s+scoring)\b',
                r'动物未随机分组|未采用随机化与盲法',
            ],
            'negation_patterns': [
                r'\b(?:randomization\s+was\s+not\s+feasible\s+because|blinding\s+was\s+not\s+possible\s+due\s+to)\b|因.{0,16}无法设盲',
            ],
            'absent_status': 'not_reported',
            'description': '核查动物实验是否报告随机化分配与盲法评估；未报告时输出 not_reported。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': (
            '需在方法节同时报告动物随机分组方式与盲法状态（若无法设盲应说明原因）；缺失描述仅记为 not_reported。'
        ),
        'exceptions': [
            {'study_types': ['observational', 'ml_benchmark', 'materials_synthesis', 'meta_analysis'], 'reason': '非活体动物实验不适用。'},
        ],
        'source_basis': 'ARRIVE 2.0 Essential 10 Items 4 & 5 (Randomisation & Blinding)',
        'test_cases': [
            {
                'name': 'animal_randomization_and_blinding_present',
                'study_type': 'experimental_bench',
                'text': 'C57BL/6 mice (n = 10 per group) were randomly assigned to treatment or vehicle, and histology scoring was blinded to group allocation.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'animal_study_no_randomization_reported',
                'study_type': 'experimental_bench',
                'text': 'Male BALB/c mice received daily compound injections for 14 days and tumor volume was recorded.',
                'expected_status': 'not_reported',
            },
            {
                'name': 'non_animal_in_vitro_not_triggered',
                'study_type': 'experimental_bench',
                'text': 'Purified recombinant enzyme activity was assayed in buffer at 37 C.',
                'expected_status': 'not_triggered',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'method_transparency'],
        'remediation_hint': '按 ARRIVE 2.0 补充动物随机分组策略、分组隐藏及结局评估设盲情况（若客观上无法设盲请说明理由及防偏倚措施）。',
    },
    {
        'rule_id': 'BIO-ETH-003',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '动物福利伦理审批与批件编号',
        'title_en': 'Animal Welfare / IACUC Ethics Approval',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:mice|mouse|murine|rats?|rodents?|zebrafish|rabbits?|porcine|primate|xenograft|in\s+vivo|animal\s+experiment)\b',
                r'小鼠|大鼠|实验动物|裸鼠|荷瘤|动物模型|体内实验',
            ],
            'exclude_patterns': [],
            'description': '涉及活体动物实验时触发动物伦理审查信息核查。',
        },
        'required_evidence': [
            '动物伦理委员会（IACUC / 动物福利委员会）审批机构名称及伦理批号',
            '遵循的动物福利指南（如 ARRIVE / NIH Guide）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:IACUC|Institutional\s+Animal\s+Care|Animal\s+Ethics\s+Committee|Animal\s+Welfare|ARRIVE\s+guidelines|protocol\s+(?:number|no\.?|ID)\s*[:#]?\s*[A-Z0-9-]+)\b',
                r'动物伦理(?:委员会|审批|批号)|实验动物福利|IACUC',
            ],
            'partial_patterns': [
                r'\b(?:ethics?\s+approval|approved\s+by\s+the\s+institutional)\b|伦理审批',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查动物实验是否披露 IACUC 或动物伦理审批声明。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '仅核查文中是否出现动物伦理审批声明，不替代官方批件真实性核验；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'materials_synthesis'], 'reason': '无活体动物研究不适用。'},
        ],
        'source_basis': 'ARRIVE 2.0 Recommended Set Item 14 (Ethical Statement) & ICMJE Animal Welfare Policy',
        'test_cases': [
            {
                'name': 'iacuc_approval_reported',
                'study_type': 'experimental_bench',
                'text': 'All mice procedures were approved by the Institutional Animal Care and Use Committee (IACUC protocol #2025-114).',
                'expected_status': 'satisfied',
            },
            {
                'name': 'animal_ethics_missing',
                'study_type': 'experimental_bench',
                'text': 'Sixteen C57BL/6 mice underwent liver resection and tissues were harvested at 48 h.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '补充动物伦理委员会名称、审批编号及所遵循的动物福利与安乐死规范。',
    },
    {
        'rule_id': 'BIO-AUTH-004',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '细胞系 STR 身份鉴定与支原体污染检测',
        'title_en': 'Cell Line Authentication (STR) & Mycoplasma Testing',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:cell\s+lines?|HeLa|HEK293T?|MCF-?7|A549|HepG2|U2OS|Jurkat|NIH[- ]?3T3|CHO\s+cells?|PC12|SH-SY5Y|MDA-MB-231)\b',
                r'细胞系|细胞株',
            ],
            'exclude_patterns': [],
            'description': '涉及永生化或商品化细胞系实验时触发。',
        },
        'required_evidence': [
            '细胞系来源（如 ATCC / DSMZ / 细胞库货号）与 STR 谱图鉴定',
            '支原体污染检测（mycoplasma-free / mycoplasma testing）说明',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:STR\s+(?:profiling|authentication|verified|authenticated)|short\s+tandem\s+repeat|authenticated\s+by\s+STR)\b.{0,180}\b(?:mycoplasma)\b',
                r'\b(?:mycoplasma)\b.{0,180}\b(?:STR\s+(?:profiling|authentication)|authenticated)\b',
                r'STR\s*(?:鉴定|分型).{0,80}支原体|支原体.{0,80}STR\s*(?:鉴定|分型)',
            ],
            'partial_patterns': [
                r'\b(?:ATCC|DSMZ|STR\s+profiling|authenticated|mycoplasma[- ]?free|mycoplasma\s+test(?:ing|ed)?)\b|支原体检测|STR\s*鉴定|购自\s*ATCC',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查细胞系是否报告 STR 鉴定及支原体检测状态。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '同时提及 STR 鉴定与支原体检测视为 satisfied；仅提及其一视为 partial；均未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['clinical', 'ml_benchmark', 'materials_synthesis'], 'reason': '无细胞系实验不适用。'},
        ],
        'source_basis': 'ICLAC Cell Line Authentication Guidelines & Nature Portfolio Life Sciences Reporting Summary',
        'test_cases': [
            {
                'name': 'str_and_mycoplasma_reported',
                'study_type': 'experimental_bench',
                'text': 'HeLa and HEK293T cell lines were obtained from ATCC, authenticated by STR profiling, and confirmed mycoplasma-free by PCR.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'cell_line_no_auth_reported',
                'study_type': 'experimental_bench',
                'text': 'HeLa cell lines were cultured in DMEM supplemented with 10% FBS at 37 C.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '在细胞培养方法中补充细胞系来源库/货号、STR 身份鉴定及支原体阴性检测记录。',
    },
    {
        'rule_id': 'BIO-AB-005',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '抗体货号、稀释比与特异性验证（RRID）',
        'title_en': 'Antibody Validation, Catalog Number, Dilution & RRID',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:antibod(?:y|ies)|western\s+blot|immunoblot|immunohistochemistry|\bIHC\b|immunofluorescence|\bIF\b|ChIP|flow\s+cytometry|\bFACS\b|ELISA)\b',
                r'抗体|蛋白免疫印迹|免疫组化|免疫荧光|流式细胞术',
            ],
            'exclude_patterns': [],
            'description': '涉及抗体免疫检测方法时触发。',
        },
        'required_evidence': [
            '抗体供应商、货号（Catalog #）或克隆号 / RRID',
            '工作稀释比例（如 1:1000）及特异性/同型对照验证信息',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'(?:\b(?:RRID|cat(?:alog)?\.?\s*(?:no\.?|#)?|clone\s+[A-Z0-9-]+)\b|货号|克隆号).{0,160}(?:\b1\s*:\s*\d{2,5}\b|\b(?:dilution|isotype\s+control|knockout\s+validated|validated)\b|稀释|同型对照)',
                r'(?:\b1\s*:\s*\d{2,5}\b|\b(?:dilution|isotype\s+control)\b|稀释).{0,160}(?:\b(?:RRID|cat(?:alog)?\.?\s*(?:no\.?|#)?|clone)\b|货号)',
            ],
            'partial_patterns': [
                r'\b(?:RRID|cat(?:alog)?\.?\s*(?:no\.?|#)|Abcam|Cell\s+Signaling|Santa\s+Cruz|Thermo\s+Fisher|1\s*:\s*\d{2,5}|isotype\s+control)\b|货号|稀释比例',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查抗体实验是否交代货号/RRID 与工作稀释比或对照验证。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '需同时报告抗体标识符（货号/克隆号/RRID）与工作稀释比或特异性验证；缺失则记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'survey_psych'], 'reason': '非免疫学检测研究不适用。'},
        ],
        'source_basis': 'MDAR Framework & Nature Portfolio Antibody Reporting Standards (RRID)',
        'test_cases': [
            {
                'name': 'antibody_rrid_and_dilution_reported',
                'study_type': 'experimental_bench',
                'text': 'Western blot used anti-p53 antibody (Cell Signaling, Cat# 2524, RRID:AB_331743, dilution 1:1000) with knockout validation.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'antibody_unreferenced',
                'study_type': 'experimental_bench',
                'text': 'Protein expression was analyzed by Western blot using anti-p53 antibody overnight.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '在方法节或补充表格中列出全部一抗/二抗的厂商、货号、RRID、工作稀释比例及特异性验证依据。',
    },
    {
        'rule_id': 'BIO-MIQE-006',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': 'qPCR / RT-qPCR MIQE 核心参数披露',
        'title_en': 'qPCR / RT-qPCR MIQE Reporting Compliance',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:RT-?qPCR|qRT-?PCR|qPCR|real[- ]?time\s+PCR|SYBR\s+Green|TaqMan|2\^?-?ΔΔCt|ddCt)\b',
                r'实时荧光定量\s*PCR|荧光定量\s*PCR|qPCR',
            ],
            'exclude_patterns': [],
            'description': '涉及定量 PCR 实验时触发 MIQE 规范核查。',
        },
        'required_evidence': [
            '引物序列或探针编号（Primer sequences / Table）',
            '内参基因（Reference/housekeeping gene）及其稳定性或扩增效率（Amplification efficiency / melt curve）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:primer\s+sequences?|primers?\s+listed|Supplementary\s+Table)\b.{0,180}\b(?:reference\s+gene|housekeeping|GAPDH|ACTB|18S|amplification\s+efficiency|melt\s+curve|MIQE)\b',
                r'\b(?:reference\s+gene|GAPDH|ACTB|MIQE)\b.{0,180}\b(?:primer\s+sequences?|amplification\s+efficiency|melt\s+curve)\b',
                r'引物序列.{0,80}(?:内参基因|扩增效率|溶解曲线)|内参基因.{0,80}(?:引物序列|扩增效率)',
            ],
            'partial_patterns': [
                r'\b(?:GAPDH|ACTB|reference\s+gene|primer\s+sequences?|melt\s+curve|amplification\s+efficiency)\b|引物序列|内参基因',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查 RT-qPCR 是否报告引物序列、内参基因与扩增效率/溶解曲线。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '依据 MIQE 指南至少报告引物序列、内参基因与扩增效率或溶解曲线；未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'materials_synthesis'], 'reason': '非核酸扩增实验不适用。'},
        ],
        'source_basis': 'MIQE Guidelines (Bustin et al., 2009, Clinical Chemistry)',
        'test_cases': [
            {
                'name': 'miqe_details_complete',
                'study_type': 'experimental_bench',
                'text': 'RT-qPCR was performed following MIQE guidelines with primer sequences listed in Table S1, normalized to GAPDH reference gene, with amplification efficiency 96-102% and single-peak melt curve.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'qpcr_missing_miqe',
                'study_type': 'experimental_bench',
                'text': 'Gene expression was quantified using SYBR Green RT-qPCR and fold changes were plotted.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '按照 MIQE 指南补充引物序列、扩增效率、溶解曲线及内参基因稳定性验证信息。',
    },
    {
        'rule_id': 'BIO-REAG-007',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '关键试剂来源、实验条件与阴阳性对照',
        'title_en': 'Reagent Provenance, Protocol Parameters & Controls',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于全部湿实验生物医学研究。',
        },
        'required_evidence': [
            '阴性/阳性/溶剂对照设置（vehicle/mock/positive/negative control）',
            '关键试剂浓度、孵育时间、温度与来源说明',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:vehicle\s+control|negative\s+control|positive\s+control|sham\s+control|mock[- ]?treated|wild[- ]?type\s+control|untreated\s+control)\b',
                r'阴性对照|阳性对照|溶剂对照|空白对照|假手术对照|野生型对照',
            ],
            'partial_patterns': [
                r'\b(?:control\s+group|controls?)\b|对照组',
            ],
            'violation_patterns': [
                r'\b(?:no\s+control\s+group|without\s+any\s+control|lacked\s+a\s+vehicle\s+control)\b|缺少对照组|无对照组',
            ],
            'negation_patterns': [
                r'\b(?:control\s+group\s+was\s+included)\b',
            ],
            'absent_status': 'not_reported',
            'description': '核查实验是否交代阴性/阳性/溶剂对照与关键协议参数。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '明确交代具体对照类型（阴性/阳性/溶剂/假手术）视为 satisfied；仅泛提对照组记为 partial；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['meta_analysis', 'ml_benchmark'], 'reason': '非湿实验不适用。'},
        ],
        'source_basis': 'MDAR Checklist & NIH Rigor and Reproducibility Guidelines',
        'test_cases': [
            {
                'name': 'vehicle_and_positive_controls_present',
                'study_type': 'experimental_bench',
                'text': 'Cells were treated with 10 uM inhibitor for 24 h alongside DMSO vehicle control and doxorubicin positive control.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'no_control_described',
                'study_type': 'experimental_bench',
                'text': 'Cells were incubated with the extract for 24 h and fluorescence intensity was recorded.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'reproducibility_information'],
        'remediation_hint': '在方法节清晰报告溶剂/阴性/阳性对照设置及关键试剂货号、浓度与反应条件。',
    },
    {
        'rule_id': 'BIO-STAT-008',
        'discipline': 'biomedical',
        'version': '1.0.0',
        'title_zh': '实验单元与伪重复（Pseudoreplication）风险防范',
        'title_en': 'Experimental Unit & Pseudoreplication Guard',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:cells?\s+from\s+\d+\s+(?:mice|animals|rats?|donors)|sections?\s+from\s+\d+\s+(?:mice|animals)|fields?\s+from\s+\d+|neurons?\s+from\s+\d+|pseudoreplication|technical\s+replicates?)\b',
                r'来自\s*\d+\s*只(?:小鼠|大鼠|动物)的\s*\d+\s*个?(?:细胞|切片|视野)|伪重复|技术重复',
            ],
            'exclude_patterns': [],
            'description': '当稿件出现多层嵌套测量（同一动物的多个细胞/视野/切片）或技术重复统计表述时触发。',
        },
        'required_evidence': [
            '说明使用分层/混合效应模型（hierarchical/nested/linear mixed model）或按动物/独立实验单元汇总后再做检验',
        ],
        'evaluation_logic': {
            'mode': 'prohibition_guard',
            'satisfy_patterns': [
                r'\b(?:linear\s+mixed[- ]?effects?|nested\s+(?:ANOVA|model|t-?test)|hierarchical\s+model|animal\s+was\s+the\s+experimental\s+unit|averaged\s+per\s+(?:mouse|animal|donor))\b',
                r'混合效应模型|嵌套方差分析|以动物为独立实验单元|按每只动物取均值',
            ],
            'partial_patterns': [],
            'violation_patterns': [
                r'\b(?:(?:cells?|neurons?|sections?|fields?)\s+from\s+\d+\s+(?:mice|rats?|animals)\s+were\s+(?:pooled|treated\s+as\s+independent|analyzed\s+with\s+(?:an?\s+)?(?:unpaired|independent)\s+t-?test)|technical\s+replicates?\s+were\s+(?:pooled|treated\s+as\s+independent)|n\s*=\s*\d{2,4}\s+(?:cells?|fields?|sections?)\s+from\s+[1-5]\s+(?:mice|rats?|animals))\b',
                r'来自\s*[1-5]\s*只(?:小鼠|大鼠)的\s*\d{2,4}\s*个?(?:细胞|视野|切片).{0,40}(?:作为独立样本|独立样本\s*t\s*检验|n\s*=\s*\d{2,4})',
            ],
            'negation_patterns': [
                r'\b(?:nested\s+within\s+(?:mouse|animal)|mixed[- ]?effects?\s+model|random\s+effect\s+for\s+(?:mouse|animal)|averaged\s+per\s+animal|avoid\s+pseudoreplication)\b',
                r'以动物作为随机效应|混合效应模型|避免伪重复',
            ],
            'absent_status': 'not_reported',
            'description': '检出将来自极少数动物的大量细胞/视野直接视作独立样本进行普通 t 检验/ANOVA 的伪重复风险。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '仅在文本明确体现嵌套样本被直接当作独立样本统计且未采用混合效应/动物级汇总时触发 risk_detected。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'materials_synthesis'], 'reason': '非生物多层实验单元设计不适用。'},
        ],
        'source_basis': 'Lazic et al. (2018) PLOS Biology "What exactly is N in cell culture and animal experiments?"',
        'test_cases': [
            {
                'name': 'pseudoreplication_cells_from_3_mice',
                'study_type': 'experimental_bench',
                'text': 'We analyzed n = 180 cells from 3 mice per group using an unpaired t-test assuming independent observations.',
                'expected_status': 'risk_detected',
            },
            {
                'name': 'nested_mixed_model_handles_cells_from_mice',
                'study_type': 'experimental_bench',
                'text': 'We analyzed 180 cells from 3 mice per group using a linear mixed-effects model with mouse as a random effect to avoid pseudoreplication.',
                'expected_status': 'satisfied',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'statistical_reporting_completeness', 'evidence_consistency'],
        'remediation_hint': '请以独立动物/独立实验作为统计单元，或改用含随机截距的分层线性混合效应模型（LMM）以防止伪重复导致假阳性。',
    },
]
