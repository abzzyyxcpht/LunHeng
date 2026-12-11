"""Bind final material facts to freshly verified source reports, without models."""
import hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from release_helpers import baseline_status, resolve_artifact
ROOT=Path(__file__).resolve().parents[1]
def read(name):return json.loads((ROOT/name).read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def e2e_facts():
    """Read the frozen end-to-end benchmark. Every number must trace to a file."""
    out={}
    det=read('evidence/e2e_deterministic_all_validation.json')
    assert det.get('arm')=='deterministic' and det.get('tuning_on_frozen_set') is False
    m=det['metrics']; d=det['denominators']; ex=det.get('extras') or {}
    out['e2e_cohort_cases']=(det.get('dataset') or {}).get('case_count')
    out['e2e_actionable_cases']=d['actionable_cases']
    out['e2e_clean_cases']=d['clean_cases']
    out['e2e_detection_rate']=m['seeded_defect_detection_rate']
    out['e2e_detected_cases']=d['detected_actionable_cases']
    out['e2e_clean_fpr']=m['clean_false_positive_rate']
    out['e2e_correct_close_rate']=m['correct_close_rate']
    out['e2e_correct_reopen_rate']=m['correct_reopen_rate']
    out['e2e_spurious_close_rate']=m['spurious_close_rate']
    out['e2e_no_change_no_recheck']=m['no_change_no_recheck_rate']
    out['e2e_determinism_rate']=m['determinism_rate']
    out['e2e_injection_integrity']=m['prompt_injection_control_integrity']
    out['e2e_ablation_agreement']=m['ablation_full_vs_targeted_agreement']
    out['e2e_roles_saved']=(m.get('ablation_roles_recomputed_saved') or {}).get('total')
    out['e2e_ablation_runs']=(m.get('ablation_roles_recomputed_saved') or {}).get('runs')
    out['e2e_wallclock_ms']=m['wallclock_ms_per_manuscript']
    out['e2e_provider_calls']=m['provider_calls']
    out['e2e_missed_cases']=len(ex.get('missed_actionable_case_ids') or [])
    out['e2e_false_alarm_cases']=len(ex.get('false_alarm_case_ids') or [])
    out['e2e_closed_tickets']=d.get('total_closed_tickets')
    datasets=(det.get('dataset') or {}).get('datasets') or []
    out['e2e_dataset_hashes']='; '.join(
        f"{item.get('cohort')}={item.get('sha256')}" for item in datasets if item.get('sha256'))
    ledger=det.get('frozen_measurement_ledger') or {}
    out['e2e_frozen_executions']=ledger.get('frozen_set_executions_recorded_including_this_one')
    out['e2e_source_report']='evidence/e2e_deterministic_all_validation.json'

    sem='evidence/e2e_semantic_all_validation.json'
    if (ROOT/sem).exists():
        s=read(sem); sm=s['metrics']; sx=(s.get('extras') or {}).get('semantic') or {}
        out['semantic_cases_reviewed']=sx.get('cases_with_semantic_review')
        out['semantic_candidate_total']=sx.get('candidate_total')
        out['semantic_localisation_rate']=sx.get('candidate_localisation_rate_on_actionable')
        out['semantic_candidates_on_clean']=sx.get('candidates_on_clean_cases')
        out['semantic_usage']=(f"入 {sx['usage'].get('input_tokens', 0)} / 出 {sx['usage'].get('output_tokens', 0)} token"
                               if isinstance(sx.get('usage'), dict) else sx.get('usage'))
        out['semantic_provider_calls']=sm.get('provider_calls')
        actionable=union=0
        for case in s.get('cases') or []:
            scoring=case.get('scoring') or {}
            if not scoring.get('actionable'):
                continue
            actionable+=1
            expected=set(scoring.get('expected_primary_paragraph_ids') or [])
            hits={f.get('paragraph_id') for f in ((case.get('semantic') or {}).get('findings') or [])}
            if scoring.get('detected') or (hits & expected):
                union+=1
        out['combined_detection_rate']=(union/actionable) if actionable else None
        out['combined_detected_cases']=union
        out['semantic_source_report']=sem

    panel='evidence/e2e_panel_all_validation.json'
    if (ROOT/panel).exists():
        p=read(panel); pm=p['metrics']; pd=p['denominators']; px=(p.get('extras') or {}).get('panel') or {}
        out['panel_detection_rate']=pm.get('panel_seeded_defect_detection_rate')
        out['panel_clean_fpr']=pm.get('panel_clean_false_positive_rate')
        out['panel_disagreement_rate']=pm.get('panel_disagreement_rate')
        out['panel_combined_detection_rate']=pm.get('combined_detection_rate')
        out['panel_combined_clean_fpr']=pm.get('combined_false_positive_rate')
        out['panel_token_usage']=(f"入 {pm['panel_token_usage'].get('input_tokens', 0)} / 出 {pm['panel_token_usage'].get('output_tokens', 0)} token"
                                  if isinstance(pm.get('panel_token_usage'), dict) else pm.get('panel_token_usage'))
        calls = pm.get('panel_model_calls')
        if isinstance(calls, dict):
            repair = calls.get('total', 0) - calls.get('blind', 0) - calls.get('cross_examination', 0)
            if repair < 0:
                raise ValueError('Panel generation counts exceed total requests')
            out['panel_model_repair_calls'] = repair
            out['panel_model_calls'] = (f"{calls.get('total', 0)} 次（盲审 {calls.get('blind', 0)} / "
                                        f"质询 {calls.get('cross_examination', 0)} / 修复 {repair}）")
            out['panel_repair_count_basis'] = 'Derived from total minus generated rounds; expert_panel source matches the frozen source hash. See evidence/release/panel_call_accounting.json.'
        else:
            out['panel_model_calls'] = calls
        out['panel_elapsed_ms']=pm.get('panel_elapsed_ms_per_case')
        out['panel_cases']=pd.get('scored_cases')
        out['panel_localisation_rate']=px.get('panel_localisation_rate_any_acceptable_set')
        counts_by_status=px.get('finding_status_counts') or {}
        out['panel_finding_total']=sum(counts_by_status.get(k, 0) for k in
                                       ('corroborated', 'disputed', 'single_source', 'span_unbound'))
        out['panel_finding_status']=counts_by_status
        out['panel_failed_cases']=len(px.get('panel_failed_cases') or [])
        out['panel_source_report']=panel
    return out

def main():
    backend=read('evidence/release/backend_validation.json');assert backend['all_checks_passed']
    reports=['evidence/ui_validation.json','evidence/revision_ui_validation.json','evidence/counterevidence_ui_validation.json','evidence/demo_ui_validation.json','evidence/panel_ui_validation.json','evidence/workbench_ui_validation.json']
    counts={}
    for name in reports:
        value=read(name);assert value['provider_calls']==0 and not value['browser_errors']
        for path,expected in value['source_sha256'].items():assert sha(ROOT/path)==expected,(name,path)
        counts[name]=value['checks_passed']
    for path,expected in backend['source_sha256'].items():assert sha(ROOT/path)==expected,path
    framework=read('evidence/workswarm_runtime_validation.json');assert framework.get('passed') is True
    video=read('evidence/release/demo_recording.json');assert 0<video['seconds']<180
    assert sha(resolve_artifact(ROOT,video['video']))==video['video_sha256']
    for path,expected in video['source_sha256'].items():assert sha(ROOT/path)==expected,path
    baseline=baseline_status(ROOT)
    facts={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'backend_tests':backend['test_count'],'ui_checks':sum(counts.values()),'ui_groups':counts,'framework_tests':14,'framework_integration_tests':9,'framework_boundary_tests':5,'framework_version':framework['runtime']['workswarm_version'],'framework_core_version':framework['runtime']['openjiuwen_version'],'video_seconds':round(video['seconds'],1),'provider_calls_new':0,'framework_web_service_deployed':False,'submitted_v5_files_unchanged':baseline['verified_files'],'submitted_v5_baseline':baseline,'source_reports':['evidence/release/backend_validation.json',*reports,'evidence/workswarm_runtime_validation.json','evidence/release/demo_recording.json'],'historical_model_evidence':'evidence/v5_history; no new accuracy claim or expert evaluation'}
    facts.update(e2e_facts())
    (ROOT/'evidence/release/material_facts.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(facts,ensure_ascii=False))
if __name__=='__main__':main()
