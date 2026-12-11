"""Real local API/browser revision acceptance, with provider access disabled."""
import copy
import hashlib
import json
import sys
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright, expect
from verify_v4_ui import launch

@contextmanager
def guarded_server(allow_workflow=False):
    forbidden=[]
    def reject(*a,**k):
        forbidden.append('forbidden_provider_entry')
        raise RuntimeError('Offline acceptance forbids any provider access')
    with ExitStack() as stack:
        stack.enter_context(patch('prototype.model_adapter.model_status',return_value={'configured':False,'model':'历史记录回放 · 本轮不联网'}))
        stack.enter_context(patch('prototype.model_adapter.key_is_configured',return_value=False))
        for name in ['prototype.key_store.get_api_key','prototype.model_adapter.get_api_key','prototype.model_adapter.Anthropic','prototype.model_adapter.DefaultHttpxClient','prototype.model_adapter.call_model','prototype.semantic_review.call_model','prototype.quality_review.call_model']:
            stack.enter_context(patch(name,side_effect=reject))
        temporary=stack.enter_context(tempfile.TemporaryDirectory(prefix='lunheng-v5-'))
        from prototype.server import create_server
        server=create_server(0,db_path=Path(temporary)/'sessions.sqlite3')
        if not allow_workflow:server.jobs.submit=reject
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:yield f'http://127.0.0.1:{server.server_port}',forbidden
        finally:server.shutdown();server.server_close()

def upload(page,audit):
    page.locator('[data-tab="history"]').click()
    page.locator('#import-audit').set_input_files({'name':'audit.json','mimeType':'application/json','buffer':json.dumps(audit,ensure_ascii=False).encode()})
    page.wait_for_function('!state.locked')
    expect(page.locator('#session-status')).to_contain_text('审计包已导入并通过校验')

def current_audit(page):
    return page.evaluate('({format:"lunheng.audit.v5",reviews:state.history,semantic:state.semantic,reference_checks:state.referenceChecks,triage:state.triage,provenance:state.provenance,revision:state.revisionTrack,counterevidence:state.counterEvidence})')

def apply_document(page,doc):
    page.locator('[data-tab="review"]').click()
    if not page.locator('#input-json').is_visible():page.locator('#show-input').click()
    page.locator('#input-json').fill(json.dumps(doc,ensure_ascii=False))
    page.locator('#apply-input').click()
    page.locator('#run-review').click()
    page.wait_for_function('state.review && !state.dirty && !state.locked')
    page.locator('[data-tab="changes"]').click()
    page.locator('#compare-revision').click()
    page.wait_for_function('state.revisionTrack?.report && !state.locked')
    return page.evaluate('state.revisionTrack.report')

def main():
    checks=[];errors=[];out=ROOT/'evidence';out.mkdir(exist_ok=True)
    baseline=json.loads((ROOT/'prototype/data/v4_replay_audit.json').read_text(encoding='utf-8'))
    with guarded_server() as (url,forbidden),sync_playwright() as p:
        browser=launch(p);context=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True)
        blocked=[]
        context.route('**/api/semantic',lambda route:(blocked.append(route.request.url),route.abort()))
        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url);page.wait_for_function('state.input!==null && !state.locked')
        upload(page,baseline)
        page.locator('[data-tab="changes"]').click();page.locator('#pin-baseline').click()
        page.wait_for_function('state.revisionTrack?.baseline && !state.locked')
        pinned=page.evaluate('state.revisionTrack.baseline')
        assert pinned['triage']==baseline['triage'];checks.append('pin_preserves_actual_historical_model_and_author_decision')
        page.locator('#compare-revision').click();page.wait_for_function('state.revisionTrack?.report && !state.locked')
        assert not page.evaluate('state.revisionTrack.report.items[0].requires_recheck');checks.append('identity_comparison_keeps_binding_without_claiming_resolution')
        old=baseline['reviews'][-1]['input_snapshot']; moved=copy.deepcopy(old)
        for index,paragraph in enumerate(moved['manuscript']['paragraphs']):paragraph['id']=f'NEW-{index+1}'
        report=apply_document(page,moved)
        assert all(e['status']=='relocated' for e in report['items'][0]['evidence']);checks.append('renumbered_complete_evidence_is_relocated')
        assert report['items'][0]['requires_recheck'] and page.evaluate('state.semantic') is None;checks.append('old_semantic_is_not_promoted_to_current_revision')
        assert page.evaluate('state.revisionTrack.baseline.triage')==baseline['triage'];checks.append('author_decision_survives_source_edit_as_history')
        page.locator('[data-revision-anchor]').first.click()
        expect(page.locator('#src-NEW-3')).to_have_class('source-block highlight');checks.append('revision_evidence_link_locates_current_paragraph')
        changed=copy.deepcopy(moved);changed['manuscript']['paragraphs'][3]['text']+=' 这一句仅为上下文变更测试。'
        report=apply_document(page,changed)
        assert any(e['status']=='context_changed' for e in report['items'][0]['evidence']);checks.append('unchanged_quote_with_changed_paragraph_requires_recheck')
        duplicate=copy.deepcopy(moved);duplicate['manuscript']['paragraphs'].append({**duplicate['manuscript']['paragraphs'][2],'id':'DUPLICATE'})
        report=apply_document(page,duplicate)
        assert report['items'][0]['evidence'][0]['status']=='ambiguous';checks.append('duplicate_quote_is_not_arbitrarily_mapped')
        deleted=copy.deepcopy(moved);deleted['manuscript']['paragraphs']=[x for x in deleted['manuscript']['paragraphs'] if x['id']!='NEW-3']
        report=apply_document(page,deleted)
        assert report['items'][0]['evidence'][0]['status']=='missing' and report['items'][0]['requires_recheck'];checks.append('deleted_claim_does_not_close_historical_issue')
        expect(page.locator('#revision-items')).to_contain_text('不能据此关闭意见')
        saved=current_audit(page)
        with page.expect_download() as event:page.locator('#export').click()
        download=event.value
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'export.json';download.save_as(dest);exported=json.loads(dest.read_text(encoding='utf-8'))
        assert exported['revision']==saved['revision'];checks.append('browser_export_preserves_baseline_and_report')
        page.reload();page.wait_for_function('state.input!==null && !state.locked');upload(page,exported)
        assert current_audit(page)['revision']==saved['revision'];checks.append('audit_restore_recomputes_and_preserves_revision_report')
        page.locator('#save-session').click();expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机')
        page.locator('[data-session]').first.click();expect(page.locator('#session-status')).to_contain_text('已恢复本地会话')
        assert current_audit(page)['revision']==saved['revision'];checks.append('sqlite_roundtrip_preserves_revision_evidence')
        tamper=copy.deepcopy(exported);tamper['revision']['report']['items'][0]['requires_recheck']=False
        before=page.evaluate('JSON.stringify(state.revisionTrack)')
        page.locator('#import-audit').set_input_files({'name':'bad.json','mimeType':'application/json','buffer':json.dumps(tamper).encode()})
        expect(page.locator('#session-status')).to_contain_text('失败')
        assert page.evaluate('JSON.stringify(state.revisionTrack)')==before;checks.append('tampered_report_rejected_without_partial_workspace_changes')
        page.locator('[data-tab="changes"]').click()
        for width in [1440,390]:
            page.set_viewport_size({'width':width,'height':1000})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        checks.append('revision_workbench_fits_desktop_and_mobile')
        page.locator('#clear-baseline').click();assert page.evaluate('state.revisionTrack') is None;checks.append('explicit_clear_removes_only_current_baseline')
        # Identical document JSON can still have a different source filename or
        # file hash. Such an import must invalidate the report independently.
        page.set_viewport_size({'width':1440,'height':1000})
        page.locator('[data-tab="review"]').click()
        same_text=b'# Provenance-only change\n\nThis stable paragraph is used to check an unchanged document with a new source filename.'
        page.locator('#import-document').set_input_files({'name':'before.md','mimeType':'text/markdown','buffer':same_text})
        page.wait_for_function('state.provenance?.filename==="before.md" && !state.locked')
        page.locator('#run-review').click();page.wait_for_function('state.review && !state.dirty && !state.locked')
        page.locator('[data-tab="changes"]').click();page.locator('#pin-baseline').click()
        page.wait_for_function('state.revisionTrack?.baseline && !state.locked')
        page.locator('#compare-revision').click();page.wait_for_function('state.revisionTrack?.report && !state.locked')
        source_input=page.evaluate('JSON.stringify(state.input)')
        page.locator('[data-tab="review"]').click()
        page.locator('#import-document').set_input_files({'name':'after.md','mimeType':'text/markdown','buffer':same_text})
        page.wait_for_function('state.provenance?.filename==="after.md" && !state.locked')
        assert page.evaluate('JSON.stringify(state.input)')==source_input
        assert page.evaluate('state.revisionTrack.report') is None
        assert page.evaluate('state.revisionTrack.baseline.provenance.filename')=='before.md'
        checks.append('same_content_new_filename_invalidates_report_and_preserves_baseline')
        page.locator('[data-tab="changes"]').click();page.locator('#compare-revision').click()
        page.wait_for_function('state.revisionTrack?.report && !state.locked')
        assert page.evaluate('state.revisionTrack.report.dependencies_changed.provenance') is True
        assert page.evaluate('state.revisionTrack.report.dependencies_changed.input') is False
        page.locator('[data-tab="history"]').click()
        page.locator('#save-session').click();expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机')
        checks.append('provenance_only_recomparison_can_be_saved')
        assert not forbidden and not blocked and not errors
        checks.append('all_browser_and_backend_provider_entrypoints_remained_unused')
        context.close();browser.close()
    record={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'checks_passed':len(checks),'checks':checks,'browser_errors':errors,'provider_calls':0,'blocked_attempts':blocked,'forbidden_entries':forbidden,'source_sha256':{x.relative_to(ROOT).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted((ROOT/'prototype/web').glob('*')) if x.is_file()}}
    (out/'revision_ui_validation.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':len(checks),'provider_calls':0}))

if __name__=='__main__':main()
