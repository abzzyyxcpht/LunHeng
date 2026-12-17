# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Engineering & Computer Science quality rule pack (NeurIPS / ICML / ACL / IEEE)."""
from __future__ import annotations

from typing import Any

DISCIPLINE_META: dict[str, Any] = {
    'discipline_id': 'engineering_cs',
    'label_zh': '工程与计算机科学',
    'label_en': 'Engineering & Computer Science',
    'description': (
        '覆盖机器学习/系统工程/算法评测规范：训练验证测试集划分与数据泄漏防线、'
        '多种子方差与统计显著性检验、公平算力/超参基线对比、消融实验完整性、'
        '基准数据污染排查及代码与计算环境可复现性。'
    ),
    'is_builtin': True,
}

RULES: list[dict[str, Any]] = [
    {
        'rule_id': 'ECS-LEAK-001',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '训练/验证/测试集隔离与数据泄漏防线',
        'title_en': 'Train / Validation / Test Isolation & Data Leakage Guard',
        'applicable_study_types': ['ml_benchmark', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查结构化 train_ids ∩ test_rows 重合以及文本中的预处理/选参/测试集泄漏迹象。',
        },
        'required_evidence': [
            '严格隔离的训练/验证/测试划分（如按受试者/时间/实体分组防跨切分泄漏）',
            '无训练样本 ID 混入测试集，且归一化/特征选择/超参调优仅在训练集或验证集上完成',
        ],
        'evaluation_logic': {
            'mode': 'leakage_check',
            'satisfy_patterns': [
                r'\b(?:patient[- ]?level\s+split|subject[- ]?disjoint|group[- ]?disjoint|zero\s+overlap|no\s+overlap\s+between\s+train(?:ing)?\s+and\s+test|prevent\s+data\s+leakage|fitted\s+only\s+on\s+the\s+training\s+set|train\s*/\s*val(?:idation)?\s*/\s*test\s+split)\b',
                r'按(?:患者|受试者|时间)严格划分|零重叠|无数据泄漏|仅在训练集上拟合|训练\s*/\s*验证\s*/\s*测试',
            ],
            'partial_patterns': [
                r'\b(?:train(?:ing)?\s+and\s+test\s+sets?|cross[- ]?validation|k[- ]?fold)\b|训练集与测试集|交叉验证',
            ],
            'violation_patterns': [
                r'\b(?:normalized\s+(?:on\s+)?the\s+(?:entire|full|whole)\s+dataset\s+before\s+splitting|feature\s+selection\s+(?:was\s+)?performed\s+on\s+the\s+(?:entire|full|all)\s+data|hyperparameters?\s+(?:were\s+)?tuned\s+on\s+the\s+test\s+set|selected\s+(?:the\s+)?best\s+checkpoint\s+on\s+the\s+test\s+set|test\s+samples?\s+appeared\s+in\s+training|overlap\s+between\s+training\s+and\s+test)\b',
                r'在划分前对全部数据进行(?:归一化|标准化|特征选择)|在测试集上调参|测试集样本出现在训练集|训练集与测试集存在重叠',
            ],
            'negation_patterns': [
                r'\b(?:no\s+overlap|zero\s+overlap|without\s+(?:any\s+)?data\s+leakage|never\s+tuned\s+on\s+the\s+test\s+set)\b',
                r'无重叠|零重叠|避免数据泄漏|未在测试集上调参',
            ],
            'absent_status': 'not_reported',
            'description': '确定性核查结构化 train_ids ∩ test_rows 重合以及文本中的数据泄漏线索。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': (
            '若提交了 experiment.train_ids 与 test_rows 且存在交集，则确定性判定数据泄漏（A_deterministic_math）；'
            '否则依据正文切分与防泄漏描述评估，缺失说明记为 not_reported。'
        ),
        'exceptions': [
            {'study_types': ['meta_analysis', 'survey_psych'], 'reason': '非机器学习/预测建模任务不适用。'},
        ],
        'source_basis': 'Kapoor & Narayanan (2023) Patterns "Leakage and the Reproducibility Crisis in ML-based Science" & NeurIPS Checklist',
        'test_cases': [
            {
                'name': 'prose_normalization_leakage_detected',
                'study_type': 'ml_benchmark',
                'text': 'All features were z-score normalized on the entire dataset before splitting, and hyperparameters were tuned on the test set.',
                'expected_status': 'risk_detected',
            },
            {
                'name': 'strict_disjoint_split_satisfied',
                'study_type': 'ml_benchmark',
                'text': 'We enforced a patient-level train/val/test split with zero overlap between training and test sets, with scalers fitted only on the training set.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'structured_train_test_id_overlap',
                'study_type': 'ml_benchmark',
                'text': 'Model accuracy was evaluated on the held-out split.',
                'experiment': {'train_ids': ['S1', 'S2'], 'test_rows': [{'id': 'S2', 'y_true': 1, 'y_pred': 1}]},
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': False,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'evidence_consistency', 'reproducibility_information'],
        'remediation_hint': '严格隔离训练、验证与测试样本（按实体/时间/中心分组），确保归一化、特征选择与早停调参绝不触碰测试集。',
    },
    {
        'rule_id': 'ECS-SEED-002',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '多种子方差与跨运行统计显著性检验',
        'title_en': 'Multi-Seed Variance & Statistical Significance Testing',
        'applicable_study_types': ['ml_benchmark'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于随机初始化/随机梯度优化类机器学习基准评测。',
        },
        'required_evidence': [
            '多次独立随机种子（如 3–5 个 seed）下的均值 ± 标准差或置信区间',
            '模型间比较采用配对检验（paired bootstrap / Wilcoxon / McNemar / permutation test）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:\d+\s+(?:random\s+)?seeds?|multiple\s+(?:random\s+)?seeds?|across\s+\d+\s+runs?|mean\s*(?:±|\+/-)\s*(?:SD|std))\b.{0,180}\b(?:bootstrap|significance\s+test|paired\s+t-?test|Wilcoxon|McNemar|permutation\s+test|95%\s*CI|p\s*[<≤=])\b',
                r'\b(?:paired\s+bootstrap|McNemar|permutation\s+test|Wilcoxon)\b.{0,180}\b(?:seeds?|runs?|±)\b',
                r'(?:多种子|\d+\s*个随机种子|多次独立运行).{0,80}(?:均值\s*±\s*标准差|显著性检验|配对检验|bootstrap|置信区间)',
            ],
            'partial_patterns': [
                r'\b(?:\d+\s+(?:random\s+)?seeds?|random\s+seed\s*=|±\s*\d|std|standard\s+deviation)\b|随机种子|标准差',
            ],
            'violation_patterns': [
                r'\b(?:single\s+(?:random\s+)?seed\s+only|best\s+of\s+\d+\s+runs?\s+without\s+variance|cherry[- ]?picked\s+seed)\b',
                r'仅报告单次运行最高值|仅使用单一种子且无方差',
            ],
            'negation_patterns': [
                r'\b(?:all\s+\d+\s+seeds?\s+reported|mean\s*(?:±|\+/-)\s*SD\s+across)\b',
            ],
            'absent_status': 'not_reported',
            'description': '核查机器学习对比实验是否报告多种子均值与方差及配对统计检验。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '同时报告多种子分散度与统计检验视为 satisfied；仅报告单个种子或仅有方差记为 partial；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['observational', 'materials_synthesis'], 'reason': '非随机深度学习基准不适用。'},
        ],
        'source_basis': 'NeurIPS / ICML / ACL ARR Reproducibility Checklist & Dror et al. (2018) ACL "Hitchhiker\'s Guide to Testing Statistical Significance in NLP"',
        'test_cases': [
            {
                'name': 'multi_seed_with_paired_bootstrap',
                'study_type': 'ml_benchmark',
                'text': 'We report mean ± SD over 5 random seeds and verify improvements with a paired bootstrap significance test (p = 0.004).',
                'expected_status': 'satisfied',
            },
            {
                'name': 'single_seed_only_violation',
                'study_type': 'ml_benchmark',
                'text': 'We ran a single random seed only and reported the top accuracy.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['statistical_reporting_completeness', 'result_interpretability', 'reproducibility_information'],
        'remediation_hint': '请报告至少 3–5 个独立随机种子的均值 ± 标准差，并对关键基线增益执行配对统计检验（如 paired bootstrap / McNemar）。',
    },
    {
        'rule_id': 'ECS-BASE-003',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '基线模型算力与超参数调优公平性',
        'title_en': 'Fair Baseline Compute & Hyperparameter Budget Parity',
        'applicable_study_types': ['ml_benchmark'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查对比实验是否保证新方法与基线在算力、数据切分与超参数搜索上的公平对等。',
        },
        'required_evidence': [
            '说明基线与所提方法采用相同数据集划分、相同评价指标与对等超参/算力预算',
            '未将精调的所提方法与未调参/过时/不同数据切分的弱基线做不公平对比',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:same\s+(?:compute|hyperparameter|tuning)\s+budget|matched\s+(?:compute|parameter|hyperparameter)\s+budget|identical\s+(?:data\s+)?splits?|fair\s+comparison|all\s+baselines?\s+were\s+(?:re-?implemented|tuned)\s+under\s+the\s+same)\b',
                r'相同(?:算力|超参数|调优)预算|统一数据划分|公平对比|所有基线均在相同条件下调优',
            ],
            'partial_patterns': [
                r'\b(?:baselines?|SOTA|compared\s+against|hyperparameter\s+search)\b|基线模型|对比实验',
            ],
            'violation_patterns': [
                r'\b(?:baselines?\s+used\s+default\s+hyperparameters?\s+while\s+(?:our|the\s+proposed)\s+method\s+was\s+(?:extensively\s+)?tuned|copied\s+baseline\s+numbers?\s+from\s+different\s+splits?)\b',
                r'基线仅使用默认参数而本文方法进行了广泛调优|直接引用不同划分下的基线数值',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查基线对比的算力、切分与超参调优对等性。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '明确声明统一数据划分与对等调优/算力预算视为 satisfied；未说明记为 not_reported。',
        'exceptions': [
            {'study_types': ['observational', 'survey_psych'], 'reason': '非算法基线评测不适用。'},
        ],
        'source_basis': 'Sculley et al. (2018) "Winner\'s Curse? On Pace, Progress, and Empirical Rigor" & ICLR/ICML Guidelines',
        'test_cases': [
            {
                'name': 'matched_budget_fair_baselines',
                'study_type': 'ml_benchmark',
                'text': 'All baselines were tuned under the same hyperparameter budget and evaluated on identical data splits.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'unfair_baseline_tuning',
                'study_type': 'ml_benchmark',
                'text': 'All baselines used default hyperparameters while our method was extensively tuned via grid search.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'evidence_consistency'],
        'remediation_hint': '明确说明各基线与所提方法采用一致的数据切分、参数规模/算力约束及对等超参数搜索预算。',
    },
    {
        'rule_id': 'ECS-ABL-004',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '多模块架构消融实验完整性',
        'title_en': 'Ablation Study Completeness for Multi-Component Systems',
        'applicable_study_types': ['ml_benchmark', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:architecture|framework|pipeline|modules?|components?|loss\s+functions?|attention\s+mechanism|multi[- ]?stage|our\s+(?:proposed\s+)?(?:model|method|system))\b',
                r'架构|框架|模块|组件|损失函数|注意力机制|本文提出',
            ],
            'exclude_patterns': [],
            'description': '当稿件提出包含多个模块、损失项或阶段的新方法/系统时触发消融实验检查。',
        },
        'required_evidence': [
            '逐项移除或替换关键模块的消融实验（ablation study / w/o module X）及其定量对比',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:ablation\s+(?:stud(?:y|ies)|analysis|experiments?|table|results?)|w/o\s+[A-Za-z]|removing\s+(?:the\s+)?[a-z]+\s+module)\b',
                r'消融实验|消融分析|去除.{0,12}模块',
            ],
            'partial_patterns': [
                r'\b(?:sensitivity\s+analysis|component\s+analysis)\b|敏感性分析',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查多组件方法是否报告定量消融实验以归因各模块贡献。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '文本报告明确消融分析视为 satisfied；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['observational', 'meta_analysis', 'survey_psych'], 'reason': '非多组件系统设计不适用。'},
        ],
        'source_basis': 'Lipton & Steinhardt (2018) "Troubling Trends in Machine Learning Scholarship" & NeurIPS Review Guidelines',
        'test_cases': [
            {
                'name': 'ablation_reported',
                'study_type': 'ml_benchmark',
                'text': 'Our proposed framework combines three modules. Table 3 presents a complete ablation study removing each module.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'multi_module_no_ablation',
                'study_type': 'ml_benchmark',
                'text': 'Our proposed framework combines three novel modules and two auxiliary loss functions to achieve 88.2% accuracy.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'result_interpretability'],
        'remediation_hint': '补充逐模块移除/替换的消融实验表格，量化每个新增组件对最终指标的独立贡献与开销。',
    },
    {
        'rule_id': 'ECS-CONTAM-005',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '公开基准版本披露与预训练数据污染排查',
        'title_en': 'Benchmark Versioning & Data Contamination Disclosure',
        'applicable_study_types': ['ml_benchmark'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:LLM|large\s+language\s+model|foundation\s+model|pre-?trained|benchmark|MMLU|GSM8K|HumanEval|ImageNet|COCO|GLUE|SQuAD|fine-?tun(?:ed|ing))\b',
                r'大模型|大语言模型|基础模型|预训练|公开基准|微调',
            ],
            'exclude_patterns': [],
            'description': '涉及预训练/基础模型或公开评测基准时触发数据版本与污染检查。',
        },
        'required_evidence': [
            '基准数据集版本号/切分来源与去重（deduplication）/污染（contamination）核查说明',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:data\s+contamination|decontaminat(?:ed|ion)|n-?gram\s+overlap|deduplicat(?:ed|ion)|benchmark\s+version|dataset\s+version|cutoff\s+date)\b',
                r'数据污染|去污染|去重|基准版本|知识截止日期',
            ],
            'partial_patterns': [
                r'\b(?:public\s+benchmark|standard\s+split|official\s+test\s+set)\b|标准划分|官方测试集',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查预训练模型评测是否说明数据版本与潜在测试集污染风险。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '明确披露去污染/去重检测或基准版本边界视为 satisfied；未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['rct', 'materials_synthesis'], 'reason': '非预训练基准评测不适用。'},
        ],
        'source_basis': 'ACL ARR Responsible NLP Checklist & Sainz et al. (2023) NLP Contamination Guidelines',
        'test_cases': [
            {
                'name': 'contamination_check_present',
                'study_type': 'ml_benchmark',
                'text': 'We evaluated the pretrained foundation model on MMLU after 13-gram overlap decontamination against the pretraining corpus.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'llm_benchmark_no_contamination_note',
                'study_type': 'ml_benchmark',
                'text': 'The pretrained large language model achieved 86.4% on GSM8K and 81.2% on MMLU.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'limitations_disclosure', 'data_figure_transparency'],
        'remediation_hint': '说明基准数据集版本、官方切分与预训练语料去重/污染核查结果，或在局限性中诚实标注潜在污染风险。',
    },
    {
        'rule_id': 'ECS-REPRO-006',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '代码仓库、软硬件版本与超参数可复现包披露',
        'title_en': 'Code, Environment Versions, Hardware & Hyperparameter Disclosure',
        'applicable_study_types': ['ml_benchmark', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于工程与计算机科学实证稿件。',
        },
        'required_evidence': [
            '软件框架与精确版本号（如 PyTorch 2.x / Python 3.x / CUDA）、硬件配置与超参数',
            '代码与数据访问链接（如 GitHub / Zenodo / Hugging Face）或明确可用性说明',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'(?:\b(?:PyTorch|TensorFlow|JAX|scikit-?learn|Python|CUDA)\s*\d+\.\d+|github\.com|gitlab\.com|zenodo\.org|huggingface\.co)\b.{0,240}(?:\b(?:learning\s+rate|batch\s+size|epochs?|GPU|A100|H100|RTX|hyperparameters?)\b|学习率|批大小|显卡)',
                r'(?:\b(?:learning\s+rate|batch\s+size|GPU|A100|H100)\b|学习率|批大小).{0,240}(?:\b(?:PyTorch|Python|CUDA)\s*\d+\.\d+|github\.com|zenodo\.org)\b',
            ],
            'partial_patterns': [
                r'\b(?:PyTorch|TensorFlow|Python|learning\s+rate|batch\s+size|GPU|github\.com|code\s+is\s+available)\b|代码公开|开源代码|学习率|批大小',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查代码链接、依赖精确版本、硬件环境与关键超参数披露。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '同时披露精确框架/代码链接与关键超参/硬件视为 satisfied；仅具部分信息记为 partial；缺失记为 not_reported。',
        'exceptions': [
            {'study_types': ['survey_psych'], 'reason': '非计算工程实验不适用硬件/框架版本强制条款。'},
        ],
        'source_basis': 'NeurIPS Paper Checklist Item 5 (Open Access to Data and Code) & ACM Artifact Review Badging',
        'test_cases': [
            {
                'name': 'full_ml_repro_disclosed',
                'study_type': 'ml_benchmark',
                'text': 'Trained with PyTorch 2.3.1 on NVIDIA A100 GPUs (learning rate 1e-4, batch size 32); code is available at https://github.com/org/proj.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'no_repro_details',
                'study_type': 'ml_benchmark',
                'text': 'Our classifier outperforms prior approaches across all datasets.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['reproducibility_information', 'method_transparency'],
        'remediation_hint': '补充精确软件版本号（Python/PyTorch/CUDA）、硬件型号、完整超参数配置表及开源代码/脚本访问地址。',
    },
    {
        'rule_id': 'ECS-METRIC-007',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '评测指标定义完整性与类别不平衡适配',
        'title_en': 'Evaluation Metric Definition & Class-Imbalance Adequacy',
        'applicable_study_types': ['ml_benchmark'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [
                r'\b(?:imbalanced|class\s+imbalance|rare\s+class|positive\s+rate\s*(?:<|of\s+0?\.\d+%)|accuracy|F1|AUROC|AUPRC|precision|recall)\b',
                r'类别不平衡|样本不均衡|准确率|F1|精确率|召回率',
            ],
            'exclude_patterns': [],
            'description': '当稿件报告分类/检测指标或涉及类别不平衡数据时触发。',
        },
        'required_evidence': [
            '明确指标口径（macro-F1 vs micro-F1、AUROC / AUPRC / calibration）',
            '在类别不平衡场景下不仅依赖单一 accuracy',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:macro[- ]?F1|micro[- ]?F1|weighted[- ]?F1|AUPRC|PR[- ]?AUC|balanced\s+accuracy|Matthews\s+correlation|MCC|precision\s+and\s+recall|AUROC\s+and\s+(?:AUPRC|F1))\b',
                r'宏平均\s*F1|微平均\s*F1|AUPRC|平衡准确率|精确率与召回率',
            ],
            'partial_patterns': [
                r'\b(?:F1[- ]?score|AUROC|AUC|accuracy)\b|准确率|F1',
            ],
            'violation_patterns': [
                r'\b(?:(?:highly|severely|class)\s+imbalanced.{0,120}(?:evaluated\s+only\s+by\s+accuracy|accuracy\s+only))\b',
                r'严重类别不平衡.{0,60}仅(?:采用|报告)准确率',
            ],
            'negation_patterns': [
                r'\b(?:AUPRC|macro[- ]?F1|balanced\s+accuracy|PR[- ]?AUC)\b|宏平均\s*F1|AUPRC',
            ],
            'absent_status': 'not_reported',
            'description': '核查分类评测指标口径是否清晰及类别不平衡场景是否避免唯准确率论。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '明确定义宏/微 F1、AUPRC 或平衡指标视为 satisfied；仅泛提准确率记为 partial。',
        'exceptions': [
            {'study_types': ['materials_synthesis', 'survey_psych'], 'reason': '非分类评测任务不适用。'},
        ],
        'source_basis': 'Saito & Rehmsmeier (2015) PLOS ONE & TRIPOD+AI Metric Reporting Standards',
        'test_cases': [
            {
                'name': 'macro_f1_and_auprc_reported',
                'study_type': 'ml_benchmark',
                'text': 'Because the dataset is class imbalanced, we report macro-F1, AUROC, and AUPRC.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'imbalanced_accuracy_only_risk',
                'study_type': 'ml_benchmark',
                'text': 'On this severely imbalanced benchmark (1% positives), models were evaluated only by accuracy.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['statistical_reporting_completeness', 'result_interpretability'],
        'remediation_hint': '明确指标计算口径（如 macro vs micro F1），在类别不平衡任务中补充 AUPRC、平衡准确率或混淆矩阵。',
    },
    {
        'rule_id': 'ECS-ERR-008',
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'title_zh': '错误分析、失效边界与计算开销权衡披露',
        'title_en': 'Error Analysis, Failure Modes & Compute/Latency Trade-Off',
        'applicable_study_types': ['ml_benchmark', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查工程/CS 论文是否交代典型失败案例、运行耗时/显存开销与适用边界。',
        },
        'required_evidence': [
            '错误分析 / 失败案例剖析（error analysis / failure modes）',
            '计算复杂度、训练/推理延迟、显存或能耗权衡说明',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:error\s+analysis|failure\s+(?:modes?|cases?))\b.{0,220}\b(?:latency|runtime|FLOPs|memory|inference\s+time|GPU\s+hours?|computational\s+cost)\b',
                r'\b(?:latency|runtime|FLOPs|memory|GPU\s+hours?|computational\s+cost)\b.{0,220}\b(?:error\s+analysis|failure\s+(?:modes?|cases?)|limitations?)\b',
                r'(?:错误分析|失败案例).{0,100}(?:推理延迟|计算开销|显存|耗时)|(?:计算开销|推理延迟|耗时).{0,100}(?:错误分析|失败案例|局限性)',
            ],
            'partial_patterns': [
                r'\b(?:error\s+analysis|failure\s+cases?|latency|runtime|FLOPs|GPU\s+hours?|computational\s+cost)\b|错误分析|推理延迟|计算开销',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查是否披露错误分析与计算开销边界。',
        },
        'risk_level': 'low',
        'evidence_sufficiency_requirement': '同时披露错误/失效分析与计算开销视为 satisfied；仅报告一项记为 partial；均未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['meta_analysis'], 'reason': '非系统/模型实证稿件不适用。'},
        ],
        'source_basis': 'NeurIPS / ACL ARR Guidelines on Error Analysis & Compute Efficiency',
        'test_cases': [
            {
                'name': 'error_analysis_and_latency_reported',
                'study_type': 'ml_benchmark',
                'text': 'Section 5 provides an error analysis of failure modes alongside inference latency (12.4 ms) and GPU hours cost.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'neither_reported',
                'study_type': 'ml_benchmark',
                'text': 'Our network achieves 91.2% F1 on the test split.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['result_interpretability', 'limitations_disclosure'],
        'remediation_hint': '补充典型失败案例的定性/定量错误分析，并报告训练与推理时间、显存或算力开销权衡。',
    },
]
