# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Physical, Chemical & Materials Sciences quality rule pack (GUM / IUPAC / ACS / Nature Materials)."""
from __future__ import annotations

from typing import Any

DISCIPLINE_META: dict[str, Any] = {
    'discipline_id': 'physical_chem_materials',
    'label_zh': '物理、化学与材料科学',
    'label_en': 'Physical, Chemical & Materials Sciences',
    'description': (
        '覆盖物理、化学与材料科学核心质量规范：仪器校准与标准参考物、测量不确定度与误差传递（GUM）、'
        'SI 国际单位与量纲一致性、结构与成分表征完整性（XRD/SEM/TEM/XPS/NMR/光谱）、'
        '合成工艺参数可重复性、空白/基准对照及工作边界与循环稳定性披露。'
    ),
    'is_builtin': True,
}

RULES: list[dict[str, Any]] = [
    {
        'rule_id': 'PCM-CAL-001',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': '仪器校准、标准参考物与基线漂移核验',
        'title_en': 'Instrument Calibration, Reference Standards & Drift Verification',
        'applicable_study_types': ['materials_synthesis', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于依赖精密物理化学仪器测量的实验与材料研究。',
        },
        'required_evidence': [
            '仪器型号与校准程序（如 NIST 标准品、RHE/Ag/AgCl 参比电极校准、Si 标样校正、基线扣除）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:calibrat(?:ed|ion)|NIST\s+standard|reference\s+standard|internal\s+standard|Si\s+standard|RHE\s+calibrat|baseline\s+correct(?:ed|ion)|instrument\s+calibration)\b',
                r'仪器校准|标准样品|标样校正|参比电极校准|NIST\s*标准|基线校正',
            ],
            'partial_patterns': [
                r'\b(?:potentiostat|spectrometer|diffractometer|calorimeter|microscope|Bruker|Rigaku|Thermo|Agilent)\b|测试仪器|衍射仪|光谱仪',
            ],
            'violation_patterns': [
                r'\b(?:uncalibrated\s+instrument|without\s+calibration)\b|未经校准|未进行仪器校准',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查实验是否披露关键测试仪器的校准状态与标准参考物。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '报告校准方法或标准参考物视为 satisfied；仅列仪器型号未提校准记为 partial；未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'survey_psych', 'meta_analysis'], 'reason': '非物理化学仪器测试不适用。'},
        ],
        'source_basis': 'ISO/IEC Guide 98-3 (GUM) & Nature Chemistry / ACS Measurement Reporting Checklist',
        'test_cases': [
            {
                'name': 'nist_calibration_reported',
                'study_type': 'materials_synthesis',
                'text': 'XRD patterns were collected on a Bruker D8 Advance calibrated against a NIST Si reference standard.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'no_calibration_reported',
                'study_type': 'materials_synthesis',
                'text': 'Samples were heated at 600 K and conductivity was recorded.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '在实验方法节补充关键仪器的校准方式、标准参考物（如 NIST/Si/参比电极）及基线漂移校正细节。',
    },
    {
        'rule_id': 'PCM-UNC-002',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': '测量不确定度、误差棒定义与误差传递',
        'title_en': 'Measurement Uncertainty, Error Bars & Error Propagation (GUM)',
        'applicable_study_types': ['materials_synthesis', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查定量物理/化学测量值是否报告不确定度（± / SD / expanded uncertainty / 误差传递）。',
        },
        'required_evidence': [
            '定量测量值附带不确定度/误差棒定义（标准不确定度、扩展不确定度 k=2 或独立重复 SD）',
            '导出物理量说明误差传递或仪器分辨率限制',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'(?:\b(?:measurement\s+uncertainty|expanded\s+uncertainty|standard\s+uncertainty|error\s+propagation|propagated\s+uncertainty|error\s+bars?\s+represent)\b|测量不确定度|误差传递|误差棒表示).{0,160}(?:±|\+/-|\bSD\b|\bSE\b|\bCI\b|标准差|不确定度)?',
                r'(?:±|\+/-)\s*\d+(?:\.\d+)?\s*(?:%|mV|V|mA|A|K|°C|nm|eV|cm|MPa|GPa|kJ|J|mg|g|mol|s|h).{0,120}(?:\b(?:SD|uncertainty|independent\s+batches?|triplicate|replicates?)\b|标准差|不确定度|独立批次)',
            ],
            'partial_patterns': [
                r'(?:±|\+/-)\s*\d+(?:\.\d+)?|\b(?:error\s+bars?|uncertainty|standard\s+deviation)\b|误差棒|不确定度',
            ],
            'violation_patterns': [
                r'\b(?:error\s+bars?\s+were\s+omitted|single\s+measurement\s+without\s+uncertainty)\b|省略误差棒|单次测量无误差评估',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查定量测量是否报告测量不确定度、误差棒含义与误差传递。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '明确定义不确定度或独立重复 ± 误差来源视为 satisfied；仅有 ± 未定义来源记为 partial；缺失记为 not_reported。',
        'exceptions': [
            {'study_types': ['survey_psych', 'meta_analysis'], 'reason': '面向物理/化学/材料实验测量误差传播。'},
        ],
        'source_basis': 'JCGM 100:2008 Guide to the Expression of Uncertainty in Measurement (GUM)',
        'test_cases': [
            {
                'name': 'uncertainty_and_propagation_reported',
                'study_type': 'materials_synthesis',
                'text': 'Overpotential was 248 ± 6 mV (SD across 3 independent batches), with propagated measurement uncertainty of ± 4 mV.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'bare_numbers_without_uncertainty',
                'study_type': 'materials_synthesis',
                'text': 'The catalyst delivered an overpotential of 240 mV and a Tafel slope of 45 mV/dec.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['statistical_reporting_completeness', 'data_figure_transparency', 'result_interpretability'],
        'remediation_hint': '为关键物理化学测量值补充不确定度（± 值及来源定义：仪器分辨率 vs 独立批次 SD）并说明导出量误差传递方法。',
    },
    {
        'rule_id': 'PCM-UNIT-003',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': 'SI 国际单位制与量纲一致性核查',
        'title_en': 'SI Units & Dimensional Consistency Check',
        'applicable_study_types': ['materials_synthesis', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查物理量（温度、压强、浓度、电导率、能量等）是否标注清晰 SI 单位且避免量纲混用或缺失。',
        },
        'required_evidence': [
            '关键物理量均附带一致的 SI 或学科标准单位（K / °C、Pa / MPa、mol/L / M、eV / kJ·mol⁻¹、mA·cm⁻² 等）',
            '无缺失单位的裸定量值或同一变量混用未换算单位（如无换算说明地混用 K 与 °C）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b\d+(?:\.\d+)?\s*(?:K|°C|℃|mV|V|mA\s*cm-?2|mA/cm2|S/cm|S\s*m-?1|eV|kJ/mol|kJ\s*mol-?1|MPa|GPa|Pa|nm|µm|μm|mm|mol/L|mM|M|mg/mL|wt%|at%|m2/g|m²/g)\b',
            ],
            'partial_patterns': [
                r'\b(?:SI\s+units?|temperature|pressure|concentration|voltage|current)\b|单位|温度|压强',
            ],
            'violation_patterns': [
                r'\b(?:units?\s+(?:omitted|not\s+specified|missing)|mixed\s+K\s+and\s+°C\s+without\s+conversion|conductivity\s+(?:of|was|=)\s+\d+(?:\.\d+)?\s*(?:\.|,|;|\band\b)|temperature\s+(?:of|was|=)\s+\d+(?:\.\d+)?\s*(?:\.|,|;|\band\b))\b',
                r'(?:电导率|温度|带隙|比表面积)\s*(?:为|=)\s*\d+(?:\.\d+)?\s*(?:。|，|；)',
                r'(?:\b\d{2,4}\s*K\b.{0,80}\b\d{2,4}\s*°C\b|\b\d{2,4}\s*°C\b.{0,80}\b\d{2,4}\s*K\b)(?!.{0,80}(?:convert|equivalent|i\.e\.|即|换算))',
            ],
            'negation_patterns': [
                r'\b(?:converted\s+to\s+SI|equivalent|all\s+values\s+in\s+SI\s+units)\b|\(\s*\d+(?:\.\d+)?\s*(?:°C|℃|K)[^)]{0,20}\)|均换算为\s*SI\s*单位|相当于',
            ],
            'absent_status': 'not_reported',
            'description': '检测物理量单位缺失或同一段落混用未换算温标/量纲的问题。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '检测到明确缺失单位或混用 K/°C 无换算说明时标记 risk_detected；具备规范单位记为 satisfied。',
        'exceptions': [
            {'study_types': ['survey_psych', 'ml_benchmark'], 'reason': '非物理化学量纲实验不适用。'},
        ],
        'source_basis': 'IUPAC Green Book & BIPM SI Brochure (9th Edition)',
        'test_cases': [
            {
                'name': 'consistent_si_units',
                'study_type': 'materials_synthesis',
                'text': 'Annealing was performed at 873 K (600 °C equivalent) under Ar flow, yielding a conductivity of 14.2 S/cm and overpotential of 245 mV.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'missing_unit_on_conductivity_and_mixed_temp',
                'study_type': 'experimental_bench',
                'text': 'The sample was heated at 500 K and measured at 300 °C, giving a conductivity of 12.5.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['evidence_consistency', 'data_figure_transparency'],
        'remediation_hint': '请统一采用 SI 单位并确保每个物理数值均带清晰量纲（若并列 K 与 °C，请显式写明换算关系）。',
    },
    {
        'rule_id': 'PCM-CHAR-004',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': '材料结构、形貌与化学组分表征完整性',
        'title_en': 'Structural & Chemical Characterization Completeness (XRD/SEM/TEM/XPS/NMR)',
        'applicable_study_types': ['materials_synthesis'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '适用于新材料合成、催化剂、器件活性层及分子化合物表征研究。',
        },
        'required_evidence': [
            '晶体结构/相纯度表征（XRD / SAED / 单晶衍射 / NMR / HRMS）',
            '微观形貌与表面化学态表征（SEM / TEM / HRTEM / AFM / XPS / FTIR / Raman / BET）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:XRD|X-?ray\s+diffraction|NMR|HRMS|single[- ]?crystal)\b.{0,240}\b(?:SEM|TEM|HRTEM|XPS|FTIR|Raman|BET|EDS|EDX|AFM|TGA)\b',
                r'\b(?:SEM|TEM|HRTEM|XPS|FTIR|Raman|BET)\b.{0,240}\b(?:XRD|X-?ray\s+diffraction|NMR|HRMS|SAED)\b',
                r'(?:XRD|X射线衍射|核磁共振).{0,100}(?:SEM|TEM|XPS|拉曼|红外|比表面积)',
            ],
            'partial_patterns': [
                r'\b(?:XRD|SEM|TEM|XPS|NMR|FTIR|Raman|BET|AFM|UV-?Vis|TGA)\b|衍射|电镜|光谱|核磁',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查材料合成稿件是否提供相结构与形貌/化学态互补表征证据。',
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': '同时报告结构/相纯度与形貌/表面化学态多手段表征视为 satisfied；仅单一手段记为 partial；均未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'observational', 'survey_psych', 'rct'], 'reason': '仅适用于材料与化学合成类研究。'},
        ],
        'source_basis': 'Nature Materials / JACS / Advanced Materials Characterization Standards',
        'test_cases': [
            {
                'name': 'multi_modal_characterization_complete',
                'study_type': 'materials_synthesis',
                'text': 'Phase purity was confirmed by XRD, while morphology and valence states were characterized by SEM, HRTEM, and XPS.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'synthesis_no_characterization',
                'study_type': 'materials_synthesis',
                'text': 'We synthesized a new cobalt oxide catalyst and tested its oxygen evolution activity.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'evidence_consistency', 'data_figure_transparency'],
        'remediation_hint': '补充相结构（如 XRD/NMR）与微观形貌/化学态（如 SEM/TEM/XPS/Raman）多维表征数据以支撑结构-性能归因。',
    },
    {
        'rule_id': 'PCM-SYN-005',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': '合成工艺关键参数可重复性披露',
        'title_en': 'Synthesis Protocol Reproducibility Parameters',
        'applicable_study_types': ['materials_synthesis'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查材料/化学合成是否交代前驱体纯度、化学计量比、升温速率、反应时间及气氛条件。',
        },
        'required_evidence': [
            '前驱体纯度/供应商与计量比（stoichiometry / molar ratio）',
            '温度程序（heating rate / annealing / calcination temperature）、时长与气氛（Ar / N2 / H2 / air）',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:precursor|purity|99\.\d+%|molar\s+ratio|stoichiometr|mmol|Sigma[- ]?Aldrich|Alfa\s+Aesar)\b.{0,240}\b(?:heating\s+rate|ramp\s+rate|anneal(?:ed|ing)|calcin(?:ed|ation)|atmosphere|Ar\s+flow|N2\s+flow|hydrothermal|°C\s+for\s+\d+\s*h|K\s+for\s+\d+\s*h)\b',
                r'(?:前驱体|纯度|摩尔比|化学计量).{0,100}(?:升温速率|退火|煅烧|气氛|氩气|氮气|水热)',
            ],
            'partial_patterns': [
                r'\b(?:synthesized|annealed|calcined|hydrothermal|precursor|molar|stirred)\b|合成|退火|煅烧|前驱体',
            ],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查合成方法是否披露完整的前驱体计量与热/气氛工艺参数。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '同时披露前驱体/计量比与热/气氛工艺参数视为 satisfied；仅概述合成流程记为 partial；缺失记为 not_reported。',
        'exceptions': [
            {'study_types': ['ml_benchmark', 'survey_psych', 'observational'], 'reason': '非合成制备类研究不适用。'},
        ],
        'source_basis': 'ACS Experimental Data Standards & Nature Portfolio Materials Synthesis Checklist',
        'test_cases': [
            {
                'name': 'synthesis_protocol_reproducible',
                'study_type': 'materials_synthesis',
                'text': 'Precursors (99.9% purity, molar ratio 1:2, 5 mmol) were annealed at 873 K for 4 h (heating rate 5 K/min) under Ar flow.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'synthesis_vague',
                'study_type': 'materials_synthesis',
                'text': 'The material was prepared by a facile method and dried before testing.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
        'remediation_hint': '补充前驱体纯度/厂家、精确摩尔计量比、升温速率、保温时间、气氛流速与后处理洗涤条件。',
    },
    {
        'rule_id': 'PCM-CTRL-006',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': '空白/基准对照与独立批次重复性验证',
        'title_en': 'Blank / Benchmark Controls & Batch-to-Batch Repeatability',
        'applicable_study_types': ['materials_synthesis', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查是否设置空白基底/商业基准对照（如 Pt/C、RuO2、空基底）并验证多批次独立制备重复性。',
        },
        'required_evidence': [
            '空白基底/商业标杆对照样品测试',
            '至少多个独立合成批次（batch-to-batch repeatability）的重复测量报告',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:blank\s+control|bare\s+substrate|commercial\s+(?:Pt/C|RuO2|IrO2|benchmark)|reference\s+catalyst|control\s+sample)\b.{0,220}\b(?:independent\s+(?:synthesis\s+)?batches?|batch[- ]?to[- ]?batch|reproducib(?:le|ility)\s+across\s+\d+|repeatability)\b',
                r'\b(?:independent\s+(?:synthesis\s+)?batches?|batch[- ]?to[- ]?batch)\b.{0,220}\b(?:blank\s+control|commercial\s+(?:Pt/C|RuO2|benchmark)|control\s+sample)\b',
                r'(?:空白对照|商业基准|对照样品).{0,100}(?:独立批次|批次重复性)',
            ],
            'partial_patterns': [
                r'\b(?:blank\s+control|commercial\s+Pt/C|control\s+sample|independent\s+batches?|batch[- ]?to[- ]?batch)\b|空白对照|商业基准|独立批次',
            ],
            'violation_patterns': [
                r'\b(?:without\s+(?:a\s+)?blank\s+control|no\s+control\s+sample|single\s+batch\s+only|only\s+2\s+lab\s+cells)\b|无空白对照|未设对照样品|仅单批次制备',
            ],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '核查空白/标杆对照与多批次重复制备验证是否完整。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '同时具备对照与独立批次重复验证视为 satisfied；仅提一项记为 partial；未报告记为 not_reported。',
        'exceptions': [
            {'study_types': ['meta_analysis', 'survey_psych'], 'reason': '非物理化学实验不适用。'},
        ],
        'source_basis': 'Nature Catalysis / Joule / ACS Energy Letters Benchmarking & Reproducibility Guidelines',
        'test_cases': [
            {
                'name': 'control_and_batch_repeatability',
                'study_type': 'materials_synthesis',
                'text': 'Performance was benchmarked against a bare substrate blank control and commercial Pt/C across 3 independent synthesis batches.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'missing_blank_control_violation',
                'study_type': 'materials_synthesis',
                'text': 'Testing was performed on only 2 lab cells without a blank control.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['research_design_quality', 'reproducibility_information'],
        'remediation_hint': '补充同条件空白基底与商业基准对照数据，并报告至少 3 个独立合成批次的均值与离散度。',
    },
    {
        'rule_id': 'PCM-SAFE-007',
        'discipline': 'physical_chem_materials',
        'version': '1.0.0',
        'title_zh': '工作边界条件与长期稳定性/工况局限披露',
        'title_en': 'Operating Boundary Conditions & Stability Durability Disclosure',
        'applicable_study_types': ['materials_synthesis', 'experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': True,
            'any_patterns': [],
            'exclude_patterns': [],
            'description': '核查材料/器件性能宣称是否匹配测试时长、温度/湿度/电流密度等工况边界与衰减披露。',
        },
        'required_evidence': [
            '明确测试工况（温度、湿度、电解液、载荷/电流密度）与稳定性/循环测试时长',
            '如实披露长期耐久性或实际工况放大局限',
        ],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [
                r'\b(?:stability\s+(?:test|for\s+\d+\s*h)|chronopotentiometry|cycling\s+stability|durability\s+over\s+\d+|operating\s+(?:temperature|conditions?|boundary|window))\b',
                r'稳定性测试|循环稳定性|耐久性|工作边界|工况条件',
            ],
            'partial_patterns': [
                r'\b(?:ambient\s+conditions?|room\s+temperature|dark\s+storage|cycles?)\b|室温|循环',
            ],
            'violation_patterns': [
                r'\b(?:universal\s+long[- ]?term\s+commercial\s+durability|indefinite\s+stability\s+in\s+all\s+environments)\b|适用于所有商业工况的永久稳定性',
            ],
            'negation_patterns': [
                r'\b(?:long[- ]?term\s+industrial\s+durability\s+remains\s+to\s+be\s+tested|limited\s+to\s+laboratory)\b|尚需长期工业工况验证',
            ],
            'absent_status': 'not_reported',
            'description': '核查稳定性测试与工况适用边界的透明披露。',
        },
        'risk_level': 'medium',
        'evidence_sufficiency_requirement': '明确给出工况与稳定性测试边界视为 satisfied；过度宣称商业永久耐用记为 risk_detected；未提及记为 not_reported。',
        'exceptions': [
            {'study_types': ['survey_psych', 'meta_analysis'], 'reason': '非物理化学材料器件研究不适用。'},
        ],
        'source_basis': 'ISOS Consensus Stability Protocols (Khenkin et al., 2020, Nature Energy)',
        'test_cases': [
            {
                'name': 'stability_and_boundary_reported',
                'study_type': 'materials_synthesis',
                'text': 'Chronopotentiometry confirmed cycling stability for 100 h at 10 mA/cm2 under ambient operating conditions; industrial-scale durability remains to be tested.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'overclaimed_commercial_durability',
                'study_type': 'materials_synthesis',
                'text': 'These results demonstrate universal long-term commercial durability after 12 hours of dark storage.',
                'expected_status': 'risk_detected',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': True,
        'status': 'active',
        'quality_dimensions': ['conclusion_boundary_reasonableness', 'limitations_disclosure'],
        'remediation_hint': '明确界定测试温度、湿度、电流/光照条件与稳定性测试时长，避免由短时实验室测试外推商业长期耐久性。',
    },
]
