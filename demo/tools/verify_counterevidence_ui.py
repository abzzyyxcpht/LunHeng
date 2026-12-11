"""Real PDF/API persistence checks; model outcomes are explicit offline fixtures."""
import copy
import hashlib
import json
import sys
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright,expect
from verify_v5_ui import guarded_server,launch,upload,current_audit

def main():
    from prototype.counterevidence import build_counterevidence_pack,review_counterevidence
    checks=[];errors=[];submitted=[];blocked=[]
    with guarded_server() as (url,forbidden),sync_playwright() as p:
        with patch('prototype.counterevidence.call_model',side_effect=AssertionError('No actual provider in browser acceptance')):
            browser=launch(p);context=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True)
            for target in ['**/api/semantic','**/api/counterevidence']:
                context.route(target,lambda route:(blocked.append(route.request.url),route.abort()))
            page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/model-status',lambda route:route.fulfill(json={'configured':True,'model':'OFFLINE-COUNTER-FIXTURE','provider':'offline browser fixture'}))
            result_cache={}
            def fake_model_task(route):
                data=route.request.post_data_json;assert data['consent'] is True;submitted.append(data)
                pack=build_counterevidence_pack(data['session'],data['full_source'])
                decisions=[]
                for c in pack['candidates']:
                    snippet=c['snippets'][0]
                    decisions.append({'candidate_id':c['candidate_id'],'assessment':{'answer_status':'complete','study_match':'same','consistency':'consistent','source_kind':'study_report'},'reason':'离线界面夹具，用于检查绑定与显示，不是科学判断。','evidence':[{'snippet_id':snippet['snippet_id'],'quote':snippet['text'][:60]}]})
                client=Mock(return_value={'text':json.dumps({'decisions':decisions},ensure_ascii=False),'model':'OFFLINE-COUNTER-FIXTURE','usage':{'input_tokens':1,'output_tokens':1},'elapsed_ms':1,'stop_reason':'end_turn'})
                result_cache['value']=review_counterevidence(data['session'],data['full_source'],client=client)
                assert result_cache['value']['status']=='completed',result_cache['value']
                route.fulfill(status=202,json={'job_id':'offline-counter-job','state':'queued'})
            page.route('**/api/counterevidence',fake_model_task)
            page.route('**/api/jobs/offline-counter-job',lambda route:route.fulfill(json={'state':'completed','result':result_cache['value']}))
            page.goto(url);page.wait_for_function('state.input!==null && !state.locked')
            audit=json.loads((ROOT/'prototype/data/v4_public_replay_audit.json').read_text(encoding='utf-8'))
            upload(page,audit);page.locator('[data-tab="counter"]').click()
            expect(page.locator('#prepare-counter')).to_be_disabled();checks.append('scoped_archive_requires_matching_full_original')
            page.locator('#counter-full-file').set_input_files(str(ROOT/'prototype/data/public_papers/2020.emnlp-main.609.pdf'))
            page.wait_for_function('state.counterPack!==null && !state.locked')
            assert not submitted and not forbidden;checks.append('full_pdf_import_and_retrieval_make_no_model_request')
            pack=page.evaluate('state.counterPack')
            assert pack['coverage']['indexed_pages']==list(range(1,18)) and pack['coverage']['search_pages']==list(range(11,18));checks.append('actual_public_pdf_indexes17_and_searches_only7_omitted_pages')
            assert len(pack['candidates'])==1 and len(pack['candidates'][0]['snippets'])<=4;checks.append('only_retained_material_gap_is_eligible')
            expect(page.locator('#counter-tab')).to_contain_text('不等于模型已阅读全文');checks.append('indexed_pages_not_misrepresented_as_model_read_coverage')
            before=page.evaluate('JSON.stringify({semantic:state.semantic,triage:state.triage,review:state.review})')
            page.locator('#run-counter').click();expect(page.locator('#counter-status')).to_contain_text('请先单独同意');assert not submitted;checks.append('one_extra_call_requires_separate_explicit_consent')
            page.locator('#counter-consent').check();page.locator('#run-counter').click();page.wait_for_function('state.counterEvidence!==null && !state.locked')
            assert len(submitted)==1 and not page.locator('#counter-consent').is_checked();checks.append('consent_is_consumed_by_one_submitted_job')
            assert page.evaluate('JSON.stringify({semantic:state.semantic,triage:state.triage,review:state.review})')==before;checks.append('counterverdict_does_not_mutate_or_close_original_findings')
            page.locator('[data-counter-anchor]').first.click();expect(page.locator('.counter-snippet[open]')).to_be_visible();checks.append('exact_evidence_link_opens_original_selected_fragment')
            before_source=page.evaluate('JSON.stringify(state.counterEvidence)')
            page.locator('#counter-full-file').set_input_files(str(ROOT/'prototype/data/public_papers/2021.naacl-main.365.pdf'))
            page.wait_for_function('!state.locked');expect(page.locator('#counter-status')).to_have_class('task-status error-text')
            assert page.evaluate('JSON.stringify(state.counterEvidence)')==before_source;checks.append('wrong_pdf_is_rejected_atomically')
            page.locator('[data-tab="changes"]').click();page.locator('#pin-baseline').click();page.wait_for_function('state.revisionTrack?.baseline && !state.locked')
            assert page.evaluate('state.revisionTrack.baseline.counterevidence') is not None;checks.append('fixed_revision_baseline_preserves_counterevidence_history')
            exported=current_audit(page);exported['counterevidence']=page.evaluate('state.counterEvidence')
            page.reload();page.wait_for_function('state.input!==null && !state.locked');upload(page,exported)
            assert page.evaluate('state.counterEvidence')==exported['counterevidence'];checks.append('audit_roundtrip_revalidates_fullsource_retrieval_and_model_projection')
            page.locator('#save-session').click();expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机');checks.append('combined_baseline_and_counterevidence_session_saves')
            corrupted=copy.deepcopy(exported);corrupted['counterevidence']['result']['decisions'][0]['evidence'][0]['quote']='forged unsupported counterevidence'
            stable=page.evaluate('JSON.stringify(state.counterEvidence)')
            page.locator('#import-audit').set_input_files({'name':'forged.json','mimeType':'application/json','buffer':json.dumps(corrupted).encode()})
            expect(page.locator('#session-status')).to_contain_text('失败');assert page.evaluate('JSON.stringify(state.counterEvidence)')==stable;checks.append('forged_counterquote_rejected_without_partial_restore')
            page.locator('[data-tab="counter"]').click()
            for width in [1440,390]:
                page.set_viewport_size({'width':width,'height':1000});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            checks.append('counterevidence_workbench_has_no_horizontal_overflow')
            # A delayed configuration refresh must not race an asynchronous
            # model job and invalidate its polling handle while holding busy.
            page.set_viewport_size({'width':1440,'height':1000})
            page.unroute('**/api/model-status')
            held_status=[]
            page.route('**/api/model-status',lambda route:held_status.append(route))
            previous_jobs=len(submitted)
            page.locator('[data-tab="evidence"]').click();page.locator('#refresh-model').click()
            expect(page.locator('#run-semantic')).to_be_disabled()
            page.locator('[data-tab="counter"]').click()
            expect(page.locator('#run-counter')).to_be_disabled()
            expect(page.locator('#counter-consent')).to_be_disabled()
            assert page.evaluate('state.modelStatusBusy') and len(held_status)==1
            assert len(submitted)==previous_jobs
            checks.append('pending_model_status_blocks_both_model_task_entrypoints')
            held_status[0].fulfill(json={'configured':True,'model':'OFFLINE-REFRESHED','provider':'offline browser fixture'})
            page.wait_for_function('!state.modelStatusBusy && state.model?.model==="OFFLINE-REFRESHED"')
            assert not page.evaluate('state.locked') and page.evaluate('state.counterJob') is None
            expect(page.locator('#reset')).to_be_enabled()
            assert len(submitted)==previous_jobs
            checks.append('changed_model_status_completes_without_orphan_job_or_workspace_lock')
            assert not errors and not blocked and not forbidden;checks.append('fail_closed_provider_guards_unused')
            context.close();browser.close()
    report={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'checks_passed':len(checks),'checks':checks,'provider_calls':0,'fixture_jobs':len(submitted),'browser_errors':errors,'blocked_attempts':blocked,'forbidden_entries':forbidden,'source_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'prototype/web').glob('*')) if p.is_file()}}
    (ROOT/'evidence/counterevidence_ui_validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'checks':len(checks),'provider_calls':0}))

if __name__=='__main__':main()
