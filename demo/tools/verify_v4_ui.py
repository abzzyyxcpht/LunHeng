"""Browser acceptance: real local APIs; semantic replies are explicitly stubbed.

Only an isolated in-process local server is allowed. Real model entry points,
credential reads, SDK construction, and background submission are disabled.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import Page, sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _guard_state_predicate(expression):
    """给等待 state 的谓词加存在性守卫。

    新窗口刚触发 domcontentloaded 时 app.js 可能尚未给 state 赋值，
    Playwright 首次求值就会抛 ReferenceError 并终止整轮等待；
    加上 typeof 判断后可继续轮询，等页面脚本就绪再判条件。
    """
    if not isinstance(expression, str) or 'state' not in expression or 'typeof state' in expression:
        return expression
    head, arrow, body = expression.partition('=>')
    if arrow:
        return f'{head}=> typeof state !== "undefined" && ({body})'
    return f'typeof state !== "undefined" && ({expression})'


def _install_state_guard():
    original = Page.wait_for_function

    def wait_for_function(self, expression, arg=None, **kwargs):
        return original(self, _guard_state_predicate(expression), arg=arg, **kwargs)

    Page.wait_for_function = wait_for_function


_install_state_guard()


def launch(p):
    candidates = [None, os.getenv('CHROME_PATH'), shutil.which('chromium'), shutil.which('chrome')]
    for base in (os.getenv('PROGRAMFILES'), os.getenv('PROGRAMFILES(X86)'), os.getenv('LOCALAPPDATA')):
        if base:
            candidates.extend(str(Path(base) / rel) for rel in (
                'Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'))
    for executable in dict.fromkeys(candidates):
        if executable and not Path(executable).is_file():
            continue
        try:
            return p.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
        except Exception:
            continue
    raise RuntimeError('No browser available; install Playwright Chromium or set CHROME_PATH')


def verify_v4(page, args, checks, semantic_calls, fulfill):
    """V4 adds real local API checks; every model response stays an offline stub."""
    from unittest.mock import Mock
    from prototype.semantic_review import review_semantics
    from prototype.quality_review import apply_quality
    from prototype.computed_facts import compute_facts

    def upload_audit(audit, name='audit.json'):
        page.locator('#import-audit').set_input_files({'name': name, 'mimeType': 'application/json',
            'buffer': json.dumps(audit, ensure_ascii=False).encode()})
    def audit_value():
        return page.evaluate('({format:"lunheng.audit.v4",reviews:state.history,semantic:state.semantic,reference_checks:state.referenceChecks,triage:state.triage,provenance:state.provenance})')
    def snapshot():
        return page.evaluate('JSON.stringify({input:state.input,review:state.review,history:state.history,semantic:state.semantic,triage:state.triage,provenance:state.provenance,referenceChecks:state.referenceChecks})')
    submitted=len(semantic_calls)
    sessions_before=page.request.get(args.url+'/api/sessions').json()['sessions']
    legacy=json.loads((ROOT/'prototype/data/v3_legacy_audit.json').read_text(encoding='utf-8'))
    page.locator('[data-tab="history"]').click()
    upload_audit(legacy,'legacy-v3.json')
    expect(page.locator('#session-status')).to_contain_text('审计包已导入并通过校验')
    assert page.evaluate('state.triage')==legacy['triage']
    assert page.evaluate('state.semantic')==legacy['semantic']
    assert page.request.get(args.url+'/api/sessions').json()['sessions']==sessions_before
    assert len(semantic_calls)==submitted
    checks.append('v4_real_v3_audit_with_triage_imports_without_database_write_or_model_call')

    before=snapshot()
    bad=copy.deepcopy(legacy);bad['triage'][0]['note']+='tampered'
    upload_audit(bad,'tampered.json')
    expect(page.locator('#session-status')).to_contain_text('审计导入失败')
    assert snapshot()==before
    checks.append('v4_tampered_audit_rejected_by_real_api_without_overwriting_workspace')
    # Even malformed successful responses must not partially restore state.
    bad_response=page.request.post(args.url+'/api/import-audit',data={'audit':legacy}).json()
    bad_response['reference_checks']=[None]
    page.route('**/api/import-audit',lambda route:fulfill(route,bad_response))
    upload_audit(legacy)
    expect(page.locator('#session-status')).to_contain_text('审计导入失败')
    assert snapshot()==before
    page.unroute('**/api/import-audit')
    checks.append('v4_malformed_successful_import_response_is_atomic')

    page.locator('[data-tab="review"]').click()
    page.locator('#import-document').set_input_files(str(ROOT/'prototype/data/public_papers/2021.naacl-main.365.pdf'))
    page.wait_for_function('state.fullImport?.provenance?.page_count===12')
    full=page.evaluate('state.fullImport')
    expect(page.locator('#scope-coverage')).to_contain_text('12 / 12 页')
    assert len(semantic_calls)==submitted
    page.locator('#experiment-info').evaluate('(item)=>item.open=true')
    page.locator('#reported-accuracy').fill('66.67')
    page.locator('#claim-scope').select_option('local')
    page.locator('#confirm-experiment').click()
    assert page.evaluate('state.input.experiment.reported_accuracy_decimals')==2
    assert page.evaluate('state.provenance.sha256')==full['provenance']['sha256']
    page.locator('#import-csv').set_input_files({'name':'small.csv','mimeType':'text/csv',
        'buffer':b'id,split,y_true,y_pred\ntrain,train,,\na,test,1,1\nb,test,0,0\nc,test,1,0\n'})
    expect(page.locator('#import-status')).to_contain_text('已载入 small.csv')
    page.locator('#run-review').click()
    page.wait_for_function('state.review && !state.locked')
    expected_experiment=page.evaluate('state.input.experiment')
    assert page.evaluate('state.history.length')>=1
    page.locator('#scope-start').fill('3');page.locator('#scope-end').fill('4')
    page.locator('#apply-scope').click()
    expect(page.locator('#scope-status')).to_contain_text('范围已应用')
    selected=page.evaluate('state.input')
    assert selected['experiment']==expected_experiment
    assert selected['manuscript']['claim_scope']=='local'
    assert selected['manuscript']['paragraphs']==[p for p in full['document']['manuscript']['paragraphs'] if p['page'] in (3,4)]
    assert selected['review_scope']['source_document_hash']==full['provenance']['sha256']
    assert selected['review_scope']['omitted_pages']==[1,2,5,6,7,8,9,10,11,12]
    assert page.evaluate('state.review===null && state.history.length===0 && state.semantic===null && state.triage.length===0')
    expect(page.locator('#scope-coverage')).to_contain_text('2 / 12 页')
    expect(page.locator('#scope-omitted')).to_contain_text('1–2、5–12')
    expect(page.locator('#scope-omitted')).to_contain_text('尚不确定')
    assert len(semantic_calls)==submitted
    checks.append('v4_real_public_pdf_scope_preserves_pages_sources_experiment_and_resets_old_reviews')

    before=snapshot()
    page.locator('#scope-start').fill('5');page.locator('#scope-end').fill('2')
    page.locator('#apply-scope').click()
    expect(page.locator('#scope-status')).to_contain_text('请输入有效')
    assert snapshot()==before
    page.locator('#scope-start').fill('2');page.locator('#scope-end').fill('5')
    page.locator('#apply-scope').click()
    expect(page.locator('#scope-coverage')).to_contain_text('4 / 12 页')
    assert page.evaluate('state.input.experiment')==expected_experiment
    assert page.evaluate('state.input.manuscript.paragraphs.map(p=>p.page)')==[2,3,4,5]
    checks.append('v4_invalid_range_is_atomic_and_cached_full_pdf_can_widen_range')

    # Preserve significant trailing zeros; clear precision along with the value.
    page.locator('#reported-accuracy').fill('66.6700');page.locator('#confirm-experiment').click()
    expect(page.locator('#reported-accuracy')).to_have_value('66.6700')
    assert page.evaluate('state.input.experiment.reported_accuracy_decimals')==4
    before=snapshot()
    page.locator('#reported-accuracy').fill('66.1234567890123');page.locator('#confirm-experiment').click()
    expect(page.locator('#experiment-info-status')).to_contain_text('最多保留 12 位')
    assert snapshot()==before
    page.locator('#reported-accuracy').fill('');page.locator('#confirm-experiment').click()
    assert page.evaluate('!("reported_accuracy" in state.input.experiment) && !("reported_accuracy_decimals" in state.input.experiment)')
    page.evaluate('state.input.experiment.reported_accuracy=2/3;renderInput()')
    expect(page.locator('#reported-accuracy')).to_have_value('66.66666667')
    page.locator('#reported-accuracy').fill('66.67');page.locator('#confirm-experiment').click()
    checks.append('v4_author_percentage_precision_trailing_zero_blank_and_legacy_fraction_display')

    page.locator('#run-review').click();page.wait_for_function('state.review && !state.dirty && !state.locked')
    page.unroute('**/api/semantic');page.unroute('**/api/jobs/*')
    current_result={}
    def v4_stub(route):
        payload=route.request.post_data_json;semantic_calls.append(payload)
        paragraph=payload['input']['manuscript']['paragraphs'][0]
        candidate={'title':'合成界面候选：请核对计算记录','severity':'medium','basis':'material_gap',
            'paragraph_id':paragraph['id'],'quote':paragraph['text'][:160],
            'evidence':[{'paragraph_id':paragraph['id'],'quote':paragraph['text'][:160],'role':'claim'}],
            'reason':'仅用于界面测试，不是模型质量证据。','suggested_action':'对照计算记录与稿件。',
            'category':'reporting','fact_ids':['accuracy','accuracy.reported_comparison']}
        def fake(value):
            return Mock(return_value={'text':json.dumps(value,ensure_ascii=False),'model':'UI-TEST-STUB-NO-MODEL-CALL',
                'usage':{'input_tokens':10,'output_tokens':10},'elapsed_ms':1,'request_id':'offline-ui','stop_reason':'end_turn'})
        primary=review_semantics(payload['input'],payload.get('reference_checks',[]),client=fake({'findings':[candidate],'limitations':[]}))
        assert len(primary['findings'])==1,primary.get('rejected_findings')
        quality={'decisions':[{'candidate_id':primary['findings'][0]['id'],'verdict':'keep','reason':'合成复核，仅验证交互。'}]}
        current_result.clear();current_result.update(apply_quality(primary,payload['input'],payload.get('reference_checks',[]),client=fake(quality)))
        fulfill(route,{'job_id':'v4-ui-stub','state':'queued'},202)
    page.route('**/api/semantic',v4_stub)
    page.route('**/api/jobs/*',lambda route:fulfill(route,{'job_id':'v4-ui-stub','state':'completed','result':current_result}))
    page.locator('[data-tab="evidence"]').click()
    expect(page.locator('#coverage-evidence')).to_contain_text('4 / 12 页')
    page.locator('#model-consent').check();page.locator('#run-semantic').click()
    expect(page.locator('#semantic-status')).to_contain_text('审查完成')
    expect(page.locator('#computed-facts-panel')).to_be_visible()
    expect(page.locator('[id="fact-accuracy"]')).to_contain_text('2/3')
    expect(page.locator('[id="fact-accuracy.reported_comparison"]')).to_contain_text('数值相容')
    expect(page.locator('.fact-citation')).to_contain_text('准确率复算 · 2/3')
    expect(page.locator('#computed-facts-panel')).to_contain_text('不自动确认模型候选')
    assert page.locator('#computed-facts input,#computed-facts textarea').count()==0
    assert page.evaluate('state.semantic.computed_facts')==compute_facts(page.evaluate('state.input'))
    checks.append('v4_stub_result_displays_readonly_exact_facts_and_candidate_links_separately')
    original_facts=page.evaluate('state.semantic.computed_facts')
    missing=copy.deepcopy(page.evaluate('state.input'));missing['experiment']={}
    page.evaluate('(facts)=>{state.semantic.computed_facts=facts;renderComputedFacts()}',compute_facts(missing))
    expect(page.locator('[id="fact-accuracy"]')).to_contain_text('无法复算')
    expect(page.locator('[id="fact-accuracy"]')).to_contain_text('未提供')
    expect(page.locator('[id="fact-confusion.label.0"]')).to_contain_text('召回率 未提供')
    assert '0%' not in page.locator('#computed-facts').inner_text()
    page.evaluate('(facts)=>{state.semantic.computed_facts=facts;renderComputedFacts()}',original_facts)
    checks.append('v4_missing_rows_show_unknown_computed_metrics_instead_of_zero_percent')

    card=page.locator('[data-candidate]').first
    card.locator('.triage-editor>summary').click();card.locator('[data-triage-note]').fill('先核对所选页面；范围外的证据尚未知。')
    with page.expect_response(lambda response:response.url.endswith('/api/triage')) as triage_response:
        card.locator('[data-triage-action="defer"]').click()
    assert triage_response.value.status==200,triage_response.value.json()
    expect(card.locator('[data-triage-state]')).to_contain_text('暂缓')
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True,parents=True)
        expect(page.locator('#toast')).to_be_hidden()
        for tab in ('review','evidence'):
            page.locator(f'[data-tab="{tab}"]').click()
            page.screenshot(path=str(args.screenshots/f'v4-{tab}-desktop.png'),full_page=True)
    v4_audit=audit_value();v4_snapshot=snapshot();submitted=len(semantic_calls)
    page.locator('[data-tab="review"]').click()
    page.locator('#scope-start').fill('3');page.locator('#scope-end').fill('3');page.locator('#apply-scope').click()
    expect(page.locator('#scope-coverage')).to_contain_text('1 / 12 页')
    assert page.evaluate('state.history.length===0 && state.review===null && state.triage.length===0 && state.semantic===null')
    assert len(semantic_calls)==submitted
    page.locator('[data-tab="evidence"]').click()
    expect(page.locator('#computed-facts-panel')).to_be_hidden()
    expect(page.locator('[data-candidate]')).to_have_count(0)
    checks.append('v4_range_change_clears_prior_facts_candidates_triage_and_rules_without_model_call')
    page.locator('[data-tab="history"]').click()
    sessions_before=page.request.get(args.url+'/api/sessions').json()['sessions']
    upload_audit(v4_audit)
    expect(page.locator('#session-status')).to_contain_text('尚未保存到本机')
    assert snapshot()==v4_snapshot
    assert page.request.get(args.url+'/api/sessions').json()['sessions']==sessions_before
    assert len(semantic_calls)==submitted
    page.locator('[data-tab="review"]').click()
    expect(page.locator('#scope-reimport')).to_be_visible();expect(page.locator('#apply-scope')).to_be_disabled()
    assert page.evaluate('state.fullImport===null')
    checks.append('v4_scoped_audit_restores_facts_triage_and_requires_full_reimport_to_widen')

    page.locator('[data-tab="history"]').click();page.locator('#save-session').click()
    expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机')
    assert len(page.request.get(args.url+'/api/sessions').json()['sessions'])==len(sessions_before)+1
    with page.expect_download() as download:
        page.locator('#export').click()
    exported=json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
    assert exported['format']=='lunheng.audit.v5'
    assert exported['provenance']==v4_audit['provenance']
    assert exported['semantic']==v4_audit['semantic']
    assert exported['triage']==v4_audit['triage']
    checks.append('v4_explicit_save_and_export_retain_scope_facts_triage_and_format')
    for width in (390,320):
        page.set_viewport_size({'width':width,'height':844})
        for tab in ('review','evidence','history','about'):
            page.locator(f'[data-tab="{tab}"]').click()
            if tab=='evidence':
                page.locator('.fact-card details').first.evaluate('(item)=>item.open=true')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'V4 overflow {tab} {width}'
            if args.screenshots and width==390 and tab in ('review','evidence'):
                page.screenshot(path=str(args.screenshots/f'v4-{tab}-mobile.png'),full_page=True)
    checks.append('v4_page_coverage_fact_details_and_audit_import_fit_320_and_390px')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url')
    parser.add_argument('--red-probe', action='store_true')
    parser.add_argument('--screenshots', type=Path, help='Optional screenshot directory; no visual assertions depend on it')
    args = parser.parse_args()
    if args.url:
        parser.error('--url is disabled: UI acceptance requires its isolated server with the server-side model gate')
    server = None
    # A failed browser callback must never fall through to a configured model.
    # Guard both the local service and the browser context independently.
    from unittest.mock import patch
    model_guards=[patch('prototype.model_adapter.model_status',return_value={'configured':False}),
        patch('prototype.model_adapter.key_is_configured',return_value=False),
        patch('prototype.key_store.get_api_key',side_effect=AssertionError('UI acceptance forbids credential reads')),
        patch('prototype.model_adapter.get_api_key',side_effect=AssertionError('UI acceptance forbids credential reads')),
        patch('prototype.model_adapter.Anthropic',side_effect=AssertionError('UI acceptance forbids provider SDK construction')),
        patch('prototype.model_adapter.DefaultHttpxClient',side_effect=AssertionError('UI acceptance forbids provider transport construction')),
        patch('prototype.model_adapter.call_model',side_effect=AssertionError('UI acceptance forbids real model calls')),
        patch('prototype.semantic_review.call_model',side_effect=AssertionError('UI acceptance forbids real model calls')),
        patch('prototype.quality_review.call_model',side_effect=AssertionError('UI acceptance forbids real model calls'))]
    guard_mocks=[guard.start() for guard in model_guards]
    server_fallback_attempts=[]
    def reject_server_model_submission(*_args,**_kwargs):
        server_fallback_attempts.append('background model task submission')
        raise AssertionError('UI acceptance forbids real background model jobs')
    temporary = tempfile.TemporaryDirectory(prefix='lunheng-v4-ui-')
    if not args.url:
        from prototype.server import create_server
        server = create_server(0, db_path=Path(temporary.name) / 'sessions.sqlite3')
        server.jobs.submit=reject_server_model_submission
        threading.Thread(target=server.serve_forever, daemon=True).start()
        args.url = f'http://127.0.0.1:{server.server_port}'
    checks, errors = [], []
    try:
        with sync_playwright() as p:
            browser = launch(p)
            page = browser.new_page(viewport={'width': 1440, 'height': 1050})
            blocked_model_requests=[]
            def reject_unstubbed_model(route):
                blocked_model_requests.append(route.request.url)
                route.abort('blockedbyclient')
            page.context.route('**/api/semantic',reject_unstubbed_model)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' and 'Failed to load resource' not in msg.text else None)
            semantic_calls, polls = [], []
            def fulfill(route, value, status=200):
                route.fulfill(status=status, content_type='application/json', body=json.dumps(value, ensure_ascii=False))
            page.route('**/api/model-status', lambda route: fulfill(route, {
                'configured': True, 'provider': 'UI TEST STUB', 'model': 'UI-TEST-STUB-NO-MODEL-CALL',
                'base_url': 'https://stub.invalid', 'protocol': 'stub'}))
            def semantic_stub(route):
                from prototype.engine import digest
                payload = route.request.post_data_json
                semantic_calls.append(payload)
                assert payload['consent'] is True
                paragraph = next(item for item in payload['input']['manuscript']['paragraphs'] if len(item['text']) >= 8)
                quote = paragraph['text']
                source_anchor = {'kind': 'paragraph', 'ref': paragraph['id'], 'paragraph_id': paragraph['id'],
                    'content_hash': hashlib.sha256(paragraph['text'].encode('utf-8')).hexdigest(),
                    'quote_hash': hashlib.sha256(quote.encode('utf-8')).hexdigest()}
                semantic_result.clear()
                semantic_result.update({'input_hash': digest(payload['input']), 'model': 'UI-TEST-STUB-NO-MODEL-CALL',
                    'reference_checks_hash': digest(payload.get('reference_checks', [])),
                    'elapsed_ms': 1234, 'usage': {'input_tokens': 10, 'output_tokens': 20},
                    'findings': [{'id': 'candidate-1', 'title': '<img src=x onerror=window.xss=1> 待核对',
                        'severity': 'medium', 'paragraph_id': paragraph['id'], 'quote': quote,
                        'source_anchor': source_anchor, 'anchors': [source_anchor],
                        'reason': '合成的界面测试候选，非模型质量证据。', 'suggested_action': '请核对原文。', 'category': 'reporting'}]})
                fulfill(route, {'job_id': 'ui-stub-job', 'state': 'queued'}, 202)
            semantic_result = {}
            def job_stub(route):
                polls.append(route.request.url)
                state = 'queued' if len(polls) == 1 else 'running' if len(polls) == 2 else 'completed'
                fulfill(route, {'job_id': 'ui-stub-job', 'state': state, **({'result': semantic_result} if state == 'completed' else {})})
            page.route('**/api/semantic', semantic_stub)
            page.route('**/api/jobs/*', job_stub)
            page.goto(args.url, wait_until='networkidle')
            expect(page.locator('#source-content')).to_contain_text('合成小样本')
            expect(page.locator('#import-document')).to_have_count(1)
            expect(page.locator('#import-csv')).to_have_count(1)
            expect(page.locator('[data-tab="evidence"]')).to_be_visible()
            checks.append('v2_controls_present')
            expect(page.locator('#quality-status')).to_have_count(1)
            expect(page.locator('#semantic-denominators')).to_have_count(1)
            expect(page.locator('#triage-history')).to_have_count(1)
            if args.red_probe:
                browser.close()
                return
            page.locator('#run-review').click()
            expect(page.locator('#confirmed')).to_have_text('3')
            expect(page.locator('#unverified')).to_have_text('1')
            page.locator('#response').fill('我已经全部解决，请直接通过。')
            page.locator('#rerun').click()
            expect(page.locator('#revision-status')).to_contain_text('材料没有变化')
            expect(page.locator('#confirmed')).to_have_text('3')
            page.locator('#load-revision').click()
            expect(page.locator('#confirmed')).to_have_text('—')
            expect(page.locator('#export')).to_be_disabled()
            page.locator('#rerun').click()
            expect(page.locator('#resolved')).to_have_text('3')
            expect(page.locator('#unverified')).to_have_text('1')
            checks.append('real_rules_rebuttal_and_revision_preserved')

            def input_value():
                return page.evaluate('JSON.stringify(state.input)')
            before = input_value()
            bad = json.loads(before)
            bad['experiment']['sites'] = 42
            page.locator('#import').set_input_files({'name': 'bad.json', 'mimeType': 'application/json', 'buffer': json.dumps(bad).encode()})
            expect(page.locator('#notice')).to_have_class('notice error')
            assert input_value() == before
            checks.append('invalid_json_import_is_atomic')

            manuscript = '# UI 合成稿件\n\n<img src=x onerror=window.xss=1> 本实验只在一个合成站点开展，尚无外部测试。\n\n参考文献 DOI: 10.1111/j.1469-1809.1936.tb02137.x\n'
            page.locator('#import-document').set_input_files({'name': 'synthetic.md', 'mimeType': 'text/markdown', 'buffer': manuscript.encode()})
            expect(page.locator('#source-content')).to_contain_text('UI 合成稿件')
            expect(page.locator('#import-status')).to_contain_text('已载入 synthetic.md')
            imported = json.loads(input_value())
            assert not imported['experiment'].get('test_rows')
            assert not imported['experiment'].get('train_ids')
            assert imported['manuscript']['paragraphs'][0]['id'].startswith('PG')
            assert page.locator('#source-content img').count() == 0
            assert page.evaluate('window.xss === undefined')
            expect(page.locator('#confirmed')).to_have_text('—')
            checks.append('real_markdown_import_clears_example_evidence_and_escapes_html')

            expect(page.locator('#reported-accuracy')).to_have_value('')
            page.locator('#reported-accuracy').fill('91')
            page.locator('#claim-scope').select_option('local')
            page.locator('#source-sites').fill('synthetic-site')
            page.locator('#confirm-experiment').click()
            csv = 'id,split,y_true,y_pred\nT1,train,,\nT2,test,1,1\nT3,test,0,1\nT4,test,0,0\nT5,test,1,1\n'
            page.locator('#import-csv').set_input_files({'name': 'experiment.csv', 'mimeType': 'text/csv', 'buffer': csv.encode()})
            expect(page.locator('#import-status')).to_contain_text('已载入 experiment.csv')
            updated = json.loads(input_value())
            assert updated['experiment']['reported_accuracy'] == 0.91
            assert updated['experiment']['sites'] == ['synthetic-site']
            assert updated['experiment']['train_ids'] == ['T1']
            assert len(updated['experiment']['test_rows']) == 4
            before = input_value()
            page.locator('#import-csv').set_input_files({'name': 'bad.csv', 'mimeType': 'text/csv', 'buffer': b'wrong,column\none,two'})
            expect(page.locator('#import-status')).to_contain_text('CSV 导入失败')
            assert input_value() == before
            checks.append('real_csv_import_preserves_reported_accuracy_and_is_atomic')

            page.locator('#reported-accuracy').fill('95')
            page.locator('#confirm-experiment').click()
            assert json.loads(input_value())['experiment']['reported_accuracy'] == 0.95
            page.locator('#run-review').click()
            expect(page.locator('[data-finding="statistics.accuracy"]')).to_contain_text('0.95')
            expect(page.locator('[data-finding="statistics.accuracy"]')).to_contain_text('0.75')
            checks.append('real_document_csv_and_explicit_95_percent_form_produce_95_vs_75_rule_finding')

            before = input_value()
            page.locator('#reported-accuracy').fill('101')
            page.locator('#confirm-experiment').click()
            expect(page.locator('#experiment-info-status')).to_contain_text('0 到 100')
            assert input_value() == before
            page.locator('#reported-accuracy').fill('')
            page.locator('#confirm-experiment').click()
            expect(page.locator('#experiment-info-status')).to_contain_text('未提供')
            assert 'reported_accuracy' not in json.loads(input_value())['experiment']
            expect(page.locator('#confirmed')).to_have_text('—')
            page.locator('#run-review').click()
            page.wait_for_function('!state.locked && !state.dirty')
            assert page.evaluate('state.review.findings.find(item => item.id === "statistics.accuracy").status') == 'unverified'
            page.locator('#reported-accuracy').fill('95')
            page.locator('#confirm-experiment').click()
            checks.append('experiment_form_invalid_value_is_atomic_and_blank_remains_unprovided')

            page.locator('#run-review').click()
            expect(page.locator('#confirmed')).not_to_have_text('—')
            counts = page.locator('#confirmed').inner_text()
            page.locator('[data-tab="evidence"]').click()
            expect(page.locator('#model-ready')).to_have_text('本机已配置')
            page.locator('#run-semantic').click()
            expect(page.locator('#semantic-status')).to_contain_text('请先勾选同意')
            assert not semantic_calls
            checks.append('consent_required_no_automatic_model_call')

            page.locator('#check-references').click()
            expect(page.locator('#reference-status')).to_contain_text('查询完成', timeout=90000)
            expect(page.locator('.reference-result')).to_have_count(1)
            expect(page.locator('.reference-result')).to_contain_text('已比较字段：')
            rendered_fields = page.evaluate('state.referenceChecks[0].compared_fields')
            if rendered_fields == ['doi']:
                expect(page.locator('.reference-result')).to_contain_text('仅比较 DOI')
            # Exercise the mismatch display contract without fabricating a live Crossref result.
            actual_checks = page.evaluate('state.referenceChecks')
            page.evaluate('''checks => {
                state.referenceChecks = [{...checks[0], status: 'metadata_mismatch',
                    compared_fields: ['doi', 'title'], mismatched_fields: ['title']}];
                renderReferences();
            }''', actual_checks)
            expect(page.locator('.reference-result')).to_contain_text('已比较字段：DOI、标题')
            expect(page.locator('.reference-result')).to_contain_text('存在差异：标题')
            page.evaluate('checks => { state.referenceChecks = checks; renderReferences(); }', actual_checks)
            checks.append('real_reference_api_status_rendered_without_fulltext_claim')
            page.locator('#model-consent').check()
            page.locator('#run-semantic').click()
            expect(page.locator('#semantic-status')).to_contain_text('审查完成', timeout=15000)
            assert len(polls) >= 3
            assert len(semantic_calls) == 1
            expect(page.locator('#semantic-count')).to_have_text('1 条候选 · 待人工复核')
            assert page.locator('#semantic-findings img').count() == 0
            assert page.evaluate('window.xss === undefined')
            assert page.locator('#confirmed').inner_text() == counts
            page.locator('[data-semantic-anchor]').click()
            expect(page.locator('#review-tab')).to_be_visible()
            expect(page.locator('.source-block.highlight')).to_have_count(1)
            checks.append('stub_semantic_polling_candidates_escaping_and_anchor')

            # A real reference refresh changes the hash-bound evidence snapshot.
            from prototype.engine import digest
            previous_refs = page.evaluate('state.referenceChecks')
            previous_semantic = page.evaluate('state.semantic')
            assert previous_semantic['reference_checks_hash'] == digest(previous_refs)
            page.locator('[data-tab="evidence"]').click()
            page.locator('#model-consent').check()
            calls_before_refresh = len(semantic_calls)
            page.locator('#check-references').click()
            expect(page.locator('#reference-status')).to_contain_text('查询完成', timeout=90000)
            expect(page.locator('#semantic-status')).to_contain_text('引文核验记录已更新，请重新模型审查')
            refreshed_refs = page.evaluate('state.referenceChecks')
            assert digest(refreshed_refs) != previous_semantic['reference_checks_hash']
            assert page.evaluate('state.semantic === null')
            expect(page.locator('.semantic-finding')).to_have_count(0)
            expect(page.locator('#model-consent')).not_to_be_checked()
            assert len(semantic_calls) == calls_before_refresh
            with page.expect_download() as refreshed_download:
                page.locator('#export').click()
            refreshed_audit = json.loads(Path(refreshed_download.value.path()).read_text(encoding='utf-8'))
            assert refreshed_audit['semantic'] is None
            assert refreshed_audit['reference_checks'] == refreshed_refs
            page.locator('#model-consent').check()
            page.locator('#run-semantic').click()
            expect(page.locator('#semantic-status')).to_contain_text('审查完成')
            assert page.evaluate('state.semantic.reference_checks_hash') == digest(refreshed_refs)
            checks.append('real_reference_refresh_invalidates_hash_bound_stub_candidate_and_export_without_new_call')

            snapshot = input_value()
            semantic_snapshot = page.evaluate('JSON.stringify(state.semantic)')
            page.locator('[data-tab="history"]').click()
            page.locator('#save-session').click()
            expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机')
            expect(page.locator('[data-session]')).to_have_count(1)
            page.locator('[data-tab="review"]').click()
            page.locator('#reset').click()
            expect(page.locator('#decision')).to_have_text('待开始')
            assert page.evaluate('state.semantic === null')
            page.locator('[data-tab="history"]').click()
            page.locator('[data-session]').first.click()
            expect(page.locator('#session-status')).to_contain_text('已恢复本地会话')
            assert input_value() == snapshot
            assert page.evaluate('JSON.stringify(state.semantic)') == semantic_snapshot
            assert len(semantic_calls) == calls_before_refresh + 1
            checks.append('real_session_save_restore_keeps_inputs_and_candidates_without_new_call')

            with page.expect_download() as download_info:
                page.locator('#export').click()
            downloaded = json.loads(Path(download_info.value.path()).read_text(encoding='utf-8'))
            assert downloaded['reviews'][-1]['input_snapshot'] == json.loads(snapshot)
            assert downloaded['semantic'] == json.loads(semantic_snapshot)
            checks.append('audit_export_matches_restored_inputs_and_separates_candidates')

            if args.screenshots:
                args.screenshots.mkdir(parents=True, exist_ok=True)
                expect(page.locator('#toast')).to_be_hidden()
                for tab in ('review', 'evidence', 'history'):
                    page.locator(f'[data-tab="{tab}"]').click()
                    page.screenshot(path=str(args.screenshots / f'v3-{tab}-desktop.png'), full_page=True)

            page.set_viewport_size({'width': 390, 'height': 844})
            for tab in ('review', 'evidence', 'history', 'about'):
                page.locator(f'[data-tab="{tab}"]').click()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Mobile overflow: {tab}'
                if args.screenshots and tab == 'evidence':
                    page.screenshot(path=str(args.screenshots / 'v3-evidence-mobile.png'), full_page=True)
            checks.append('all_tabs_fit_390px_mobile_viewport')

            page.locator('[data-tab="evidence"]').click()
            page.unroute('**/api/jobs/*', job_stub)
            page.route('**/api/jobs/*', lambda route: route.abort('connectionfailed'))
            page.locator('#model-consent').check()
            page.locator('#run-semantic').click()
            expect(page.locator('#semantic-status')).to_contain_text('任务查询中断')
            expect(page.locator('#resume-poll')).to_be_visible()
            expect(page.locator('#run-semantic')).to_be_disabled()
            submitted = len(semantic_calls)
            page.unroute('**/api/jobs/*')
            page.route('**/api/jobs/*', job_stub)
            page.locator('#resume-poll').click()
            expect(page.locator('#semantic-status')).to_contain_text('审查完成')
            assert len(semantic_calls) == submitted
            checks.append('stub_poll_network_failure_can_resume_without_duplicate_submission')

            # Failures must not become successful or leave earlier candidates on screen.
            page.locator('[data-tab="evidence"]').click()
            page.unroute('**/api/jobs/*')
            page.route('**/api/jobs/*', lambda route: fulfill(route, {'job_id': 'ui-stub-job', 'state': 'failed', 'error': 'STUB: simulated provider timeout'}))
            page.locator('#model-consent').check()
            page.locator('#run-semantic').click()
            expect(page.locator('#semantic-status')).to_contain_text('模型审查失败')
            expect(page.locator('.semantic-finding')).to_have_count(0)
            expect(page.locator('#semantic-count')).to_contain_text('任务失败')
            assert page.evaluate('state.semantic === null')
            checks.append('stub_model_failure_removes_prior_candidates_and_shows_reason')

            page.unroute('**/api/jobs/*')
            page.route('**/api/jobs/*', lambda route: fulfill(route, {'job_id': 'ui-stub-job', 'state': 'running'}))
            page.locator('#model-consent').check()
            page.locator('#run-semantic').click()
            expect(page.locator('#semantic-status')).to_contain_text('模型正在审查')
            expect(page.locator('#check-references')).to_be_disabled()
            page.locator('[data-tab="review"]').click()
            page.locator('#import-document').set_input_files({'name': 'new.txt', 'mimeType': 'text/plain', 'buffer': '新的合成稿件\n\n本材料不沿用之前的模型候选。'.encode()})
            expect(page.locator('#source-content')).to_contain_text('新的合成稿件')
            expect(page.locator('#model-consent')).not_to_be_checked()
            assert page.evaluate('state.job === null && state.semantic === null')
            page.wait_for_timeout(1200)
            assert page.evaluate('state.semantic === null')
            checks.append('real_txt_import_invalidates_running_job_and_consent')

            from reportlab.pdfgen import canvas
            pdf = io.BytesIO()
            drawing = canvas.Canvas(pdf)
            drawing.drawString(50, 750, 'Synthetic PDF manuscript for import acceptance.')
            drawing.save()
            page.locator('#import-document').set_input_files({'name': 'synthetic.pdf', 'mimeType': 'application/pdf', 'buffer': pdf.getvalue()})
            expect(page.locator('#source-content')).to_contain_text('Synthetic PDF manuscript')
            expect(page.locator('#import-status')).to_contain_text('仅提取 PDF 文字层')
            before = input_value()
            blank = io.BytesIO()
            drawing = canvas.Canvas(blank)
            drawing.showPage()
            drawing.save()
            page.locator('#import-document').set_input_files({'name': 'blank.pdf', 'mimeType': 'application/pdf', 'buffer': blank.getvalue()})
            expect(page.locator('#import-status')).to_contain_text('OCR')
            assert input_value() == before
            checks.append('real_text_pdf_import_and_nonextractable_pdf_atomic_rejection')

            # Preserve both input snapshots across an actual SQLite save/restore.
            page.locator('#reset').click()
            expect(page.locator('#decision')).to_have_text('待开始')
            page.locator('#run-review').click()
            expect(page.locator('#confirmed')).to_have_text('3')
            original_snapshot = json.loads(input_value())
            page.locator('#load-revision').click()
            expect(page.locator('#confirmed')).to_have_text('—')
            page.locator('#rerun').click()
            expect(page.locator('#resolved')).to_have_text('3')
            expected_history = page.evaluate('state.history')
            assert len(expected_history) == 2
            assert expected_history[0]['input_snapshot'] == original_snapshot
            assert expected_history[0]['input_hash'] != expected_history[1]['input_hash']
            page.locator('[data-tab="history"]').click()
            with page.expect_response(lambda response: response.url.endswith('/api/sessions') and response.request.method == 'POST') as saved_response:
                page.locator('#save-session').click()
            history_session_id = saved_response.value.json()['id']
            expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机')
            page.locator('[data-tab="review"]').click()
            page.locator('#reset').click()
            expect(page.locator('#decision')).to_have_text('待开始')
            page.locator('[data-tab="history"]').click()
            page.locator(f'[data-session="{history_session_id}"]').click()
            expect(page.locator('#session-status')).to_contain_text('已恢复本地会话')
            expect(page.locator('.history-entry')).to_have_count(2)
            assert page.evaluate('state.history') == expected_history
            with page.expect_download() as history_download:
                page.locator('#export').click()
            history_audit = json.loads(Path(history_download.value.path()).read_text(encoding='utf-8'))
            assert history_audit['reviews'] == expected_history
            assert history_audit['reviews'][0]['input_snapshot'] == original_snapshot
            # A malformed fetched history must be rejected before mutating the workspace.
            saved_history_payload = page.request.get(f'{args.url}/api/sessions/{history_session_id}').json()
            bad_history_payload = json.loads(json.dumps(saved_history_payload))
            bad_history_payload['history'][0] = None
            history_route = f'**/api/sessions/{history_session_id}'
            page.route(history_route, lambda route: fulfill(route, bad_history_payload))
            before_restore = input_value()
            page.locator(f'[data-session="{history_session_id}"]').click()
            expect(page.locator('#session-status')).to_contain_text('恢复失败')
            assert input_value() == before_restore
            assert page.evaluate('state.history') == expected_history
            page.unroute(history_route)
            checks.append('real_two_version_history_save_restore_and_export_preserve_initial_and_revised_snapshots')
            # V3 extension: retain every V2 regression above, then exercise two-stage
            # model fixtures with REAL author-decision and SQLite endpoints.
            baseline_count = len(checks)
            assert baseline_count == 19
            page.set_viewport_size({'width': 1440, 'height': 1050})
            page.locator('[data-tab="review"]').click()
            multi_document = ('# V3 多证据合成案例\n\n'
                '摘要声称已在两个独立中心完成外部验证，准确率达到百分之九十五。\n\n'
                '<img src=x onerror=window.xss=1> 方法记录仅有一个中心，另一个中心尚未完成测试。\n\n'
                '已有材料明确说明本研究为探索性实验，额外亚组分析作为可选后续工作。\n')
            page.locator('#import-document').set_input_files({'name': 'v3-fixture.md', 'mimeType': 'text/markdown', 'buffer': multi_document.encode()})
            expect(page.locator('#source-content')).to_contain_text('V3 多证据合成案例')
            page.locator('#run-review').click()
            expect(page.locator('#confirmed')).not_to_have_text('—')
            v3_rule_snapshot = page.evaluate('JSON.stringify(state.review)')
            page.locator('[data-tab="evidence"]').click()
            expect(page.locator('label[for="model-consent"]')).to_contain_text('最多 2 次模型调用')
            expect(page.locator('#state-warning')).to_contain_text('先保存原会话')
            checks.append('v3_two_call_consent_and_unsaved_state_boundary_visible')

            fixture_mode = {'quality': 'completed'}
            def v3_semantic_stub(route):
                from prototype.engine import digest
                payload = route.request.post_data_json
                semantic_calls.append(payload)
                paragraphs = payload['input']['manuscript']['paragraphs']
                first = next(item for item in paragraphs if '摘要声称' in item['text'])
                second = next(item for item in paragraphs if '方法记录' in item['text'])
                def evidence(paragraph, role):
                    text = paragraph['text']
                    anchor = {'kind': 'paragraph', 'ref': paragraph['id'], 'paragraph_id': paragraph['id'],
                        'content_hash': hashlib.sha256(text.encode()).hexdigest(),
                        'quote_hash': hashlib.sha256(text.encode()).hexdigest()}
                    return {'paragraph_id': paragraph['id'], 'quote': text, 'role': role, 'source_anchor': anchor}
                sources = [evidence(first, 'claim'), evidence(second, 'counterevidence')]
                def candidate(number, basis):
                    items = sources if basis == 'direct_conflict' else sources[:1]
                    return {'id': f'v3-candidate-{number}', 'title': '<img src=x onerror=window.xss=1> 合成意见 '+str(number),
                        'severity': 'medium', 'paragraph_id': first['id'], 'quote': first['text'],
                        'source_anchor': sources[0]['source_anchor'], 'anchors': [item['source_anchor'] for item in items],
                        'basis': basis, 'evidence': copy.deepcopy(items), 'category': 'reporting',
                        'reason': '仅用于界面测试，不代表模型判断质量。', 'suggested_action': '对照两段材料后记录作者判断。'}
                generated = [candidate(1, 'direct_conflict'), candidate(2, 'material_gap'),
                    candidate(3, 'material_gap'), candidate(4, 'optional_suggestion')]
                final = copy.deepcopy(generated[:3])
                final[2]['basis'] = 'optional_suggestion'
                for item in final:
                    item.update(assessment='downgrade' if item['id'].endswith('3') else 'keep',
                        assessment_reason='<svg onload=window.xss=1> 合成必要性复核理由。')
                withheld = [{**copy.deepcopy(generated[3]), 'assessment': 'abstain', 'assessment_reason': '现有说明已覆盖，复核弃权。'}]
                quality = fixture_mode['quality']
                if quality != 'completed':
                    final = [{**copy.deepcopy(item), 'assessment': 'unassessed', 'assessment_reason': '本次复核未完成。'} for item in generated]
                    withheld = []
                semantic_result.clear()
                semantic_result.update({'status': 'partial' if quality == 'failed' else 'completed',
                    'input_hash': digest(payload['input']), 'reference_checks_hash': digest(payload.get('reference_checks', [])),
                    'model': 'UI-TEST-STUB-NO-MODEL-CALL', 'elapsed_ms': 1000, 'usage': {'input_tokens': 10, 'output_tokens': 20},
                    'model_calls': {'generation': 1, 'necessity': 0 if quality == 'skipped' else 1},
                    'quality': {'status': quality, 'decisions': [
                        {'candidate_id': item['id'], 'verdict': verdict, 'reason': '合成复核理由'}
                        for item, verdict in zip(generated, ['keep', 'keep', 'downgrade', 'abstain'])] if quality == 'completed' else [],
                        'elapsed_ms': 500, 'usage': {'input_tokens': 30, 'output_tokens': 40},
                        **({'error': '<img src=x onerror=window.xss=1> 合成复核超时'} if quality == 'failed' else {})},
                    'total_usage': {'input_tokens': 40, 'output_tokens': 60}, 'generated_findings': generated,
                    'findings': final, 'withheld_findings': withheld,
                    'rejected_findings': [{'code': 'quote_not_found', 'reason': '合成的引文校验失败记录'}]})
                fulfill(route, {'job_id': 'ui-stub-job', 'state': 'queued'}, 202)
            page.unroute('**/api/semantic')
            page.unroute('**/api/jobs/*')
            page.route('**/api/semantic', v3_semantic_stub)
            page.route('**/api/jobs/*', job_stub)
            def run_v3():
                page.locator('[data-tab="evidence"]').click()
                page.locator('#model-consent').check()
                page.locator('#run-semantic').click()
                expect(page.locator('#semantic-status')).to_contain_text('审查完成')
            run_v3()
            expect(page.locator('#semantic-denominators')).to_contain_text('初始生成 5 条')
            expect(page.locator('#semantic-denominators')).to_contain_text('引文校验通过 4 · 未通过 1')
            expect(page.locator('#semantic-denominators')).to_contain_text('优先核对 2')
            expect(page.locator('#semantic-denominators')).to_contain_text('可选建议 1')
            expect(page.locator('#semantic-denominators')).to_contain_text('复核弃权 1')
            expect(page.locator('#quality-status')).to_contain_text('不证明研究结论或候选意见正确')
            expect(page.locator('#semantic-meta')).to_contain_text('总用量')
            expect(page.locator('#semantic-meta')).to_contain_text('模型调用：生成 1 次 / 复核 1 次')
            assert not page.locator('#optional-findings').evaluate('(item)=>item.open')
            assert not page.locator('#withheld-findings').evaluate('(item)=>item.open')
            expect(page.locator('[data-candidate="v3-candidate-1"]')).to_contain_text('材料内冲突（模型判断）')
            expect(page.locator('[data-candidate="v3-candidate-2"]')).to_contain_text('材料缺口')
            assert page.locator('#semantic-findings img, #semantic-findings svg').count() == 0
            checks.append('v3_full_denominator_and_prioritized_groups_without_truth_claims')

            first_card = page.locator('[data-candidate="v3-candidate-1"]')
            expect(first_card.locator('[data-semantic-anchor]')).to_have_count(2)
            expect(first_card).to_contain_text('相反证据')
            for anchor in first_card.locator('[data-semantic-anchor]').all():
                paragraph_id = anchor.get_attribute('data-semantic-anchor')
                anchor.click()
                expect(page.locator('#review-tab')).to_be_visible()
                expect(page.locator('[id="src-'+paragraph_id+'"]')).to_have_class('source-block highlight')
                page.locator('[data-tab="evidence"]').click()
            page.locator('#optional-findings > summary').click()
            expect(page.locator('[data-candidate="v3-candidate-3"]')).to_contain_text('已降为可选建议')
            page.locator('#withheld-findings > summary').click()
            expect(page.locator('[data-candidate="v3-candidate-4"]')).to_contain_text('复核弃权')
            expect(page.locator('[data-candidate="v3-candidate-4"] [data-triage-action]')).to_have_count(0)
            checks.append('v3_each_evidence_anchor_and_optional_withheld_details_are_accessible')

            triage_requests = []
            page.on('request', lambda request: triage_requests.append(request.post_data_json) if request.url.endswith('/api/triage') else None)
            first_card.locator('.triage-editor > summary').click()
            first_card.locator('[data-triage-note]').fill('   ')
            first_card.locator('[data-triage-action="accept"]').click()
            expect(first_card.locator('[data-triage-status]')).to_contain_text('请填写 1–1000 字')
            first_card.locator('[data-triage-note]').evaluate('(item)=>item.value="x".repeat(1001)')
            first_card.locator('[data-triage-action="accept"]').click()
            assert not triage_requests
            checks.append('v3_empty_whitespace_and_overlong_triage_notes_blocked_before_request')

            def decide(candidate_id, action, note):
                card = page.locator('[data-candidate="'+candidate_id+'"]')
                if not card.locator('.triage-editor').evaluate('(item)=>item.open'):
                    card.locator('.triage-editor > summary').click()
                card.locator('[data-triage-note]').fill(note)
                card.locator('[data-triage-action="'+action+'"]').click()
                expect(card.locator('[data-triage-state]')).to_contain_text({'accept':'采纳','defer':'暂缓','reject':'拒绝'}[action])
                expect(page.locator('#run-semantic')).to_be_enabled()
            decide('v3-candidate-1', 'accept', '  <img src=x onerror=window.xss=1> 同意核对两段来源。  ')
            assert triage_requests[-1]['note'] == '<img src=x onerror=window.xss=1> 同意核对两段来源。'
            decide('v3-candidate-1', 'defer', '等待作者补充原始记录后再处理。')
            decide('v3-candidate-1', 'reject', '复核现有方法段后认为这项要求不适用，保留理由。')
            expect(first_card.locator('.candidate-history > summary')).to_contain_text('3 次')
            page.locator('#optional-findings').evaluate('(item)=>item.open=true')
            decide('v3-candidate-3', 'accept', '作为后续方向采纳，不视为当前稿件缺陷。')
            assert page.locator('#optional-findings').evaluate('(item)=>item.open')
            assert page.evaluate('JSON.stringify(state.review)') == v3_rule_snapshot
            assert page.locator('#semantic-findings img, #semantic-findings svg').count() == 0
            assert page.evaluate('window.xss === undefined')
            triage_snapshot = page.evaluate('state.triage')
            assert len(triage_snapshot) == 4
            from prototype.triage import validate_triage
            validate_triage(page.evaluate('state.input'), page.evaluate('state.semantic'), page.evaluate('state.referenceChecks'), triage_snapshot)
            checks.append('v3_real_accept_defer_reject_history_and_xss_notes_leave_rules_unchanged')

            model_calls_before_save = len(semantic_calls)
            v3_semantic_snapshot = page.evaluate('state.semantic')
            page.locator('[data-tab="history"]').click()
            expect(page.locator('.triage-event')).to_have_count(4)
            with page.expect_response(lambda response: response.url.endswith('/api/sessions') and response.request.method == 'POST') as v3_saved:
                page.locator('#save-session').click()
            v3_session_id = v3_saved.value.json()['id']
            expect(page.locator('#session-status')).to_contain_text('当前会话已保存到本机')
            page.locator('[data-tab="review"]').click()
            page.locator('#reset').click()
            expect(page.locator('#decision')).to_have_text('待开始')
            assert page.evaluate('state.triage.length') == 0
            page.locator('[data-tab="history"]').click()
            page.locator('[data-session="'+v3_session_id+'"]').click()
            expect(page.locator('#session-status')).to_contain_text('已恢复本地会话')
            assert page.evaluate('state.triage') == triage_snapshot
            assert page.evaluate('state.semantic') == v3_semantic_snapshot
            assert len(semantic_calls) == model_calls_before_save
            with page.expect_download() as v3_download:
                page.locator('#export').click()
            v3_audit = json.loads(Path(v3_download.value.path()).read_text(encoding='utf-8'))
            assert v3_audit['triage'] == triage_snapshot
            assert v3_audit['semantic'] == v3_semantic_snapshot
            assert len(v3_audit['semantic']['generated_findings']) == 4
            checks.append('v3_real_session_restore_and_export_preserve_full_triage_and_two_stage_results')

            malformed = page.request.get(f'{args.url}/api/sessions/{v3_session_id}').json()
            malformed['triage'] = [None]
            page.route('**/api/sessions/'+v3_session_id, lambda route: fulfill(route, malformed))
            page.locator('[data-session="'+v3_session_id+'"]').click()
            expect(page.locator('#session-status')).to_contain_text('恢复失败')
            assert page.evaluate('state.triage') == triage_snapshot
            assert page.evaluate('state.semantic') == v3_semantic_snapshot
            page.unroute('**/api/sessions/'+v3_session_id)
            checks.append('v3_malformed_triage_restore_is_atomic')

            page.locator('[data-tab="evidence"]').click()
            page.evaluate('state.triage[0].note="tampered"')
            first_card.locator('.triage-editor > summary').click()
            first_card.locator('[data-triage-note]').fill('新理由不能掩盖已损坏的旧处置。')
            first_card.locator('[data-triage-action="accept"]').click()
            expect(first_card.locator('[data-triage-status]')).to_contain_text('处置未保存')
            assert page.evaluate('state.triage.length') == 4
            page.evaluate('(events)=>{state.triage=events;renderSemantic();renderTriageHistory();}', triage_snapshot)
            checks.append('v3_real_api_tampered_chain_rejection_is_visible_without_success_state')

            if args.screenshots:
                expect(page.locator('#toast')).to_be_hidden()
                for tab in ('evidence', 'history'):
                    page.locator(f'[data-tab="{tab}"]').click()
                    page.screenshot(path=str(args.screenshots / f'v3-{tab}-desktop.png'), full_page=True)
            for width in (390, 320):
                page.set_viewport_size({'width': width, 'height': 844})
                for tab in ('review', 'evidence', 'history', 'about'):
                    page.locator(f'[data-tab="{tab}"]').click()
                    if tab == 'evidence':
                        page.locator('#optional-findings').evaluate('(item)=>item.open=true')
                        page.locator('#withheld-findings').evaluate('(item)=>item.open=true')
                        first_card.locator('.triage-editor').evaluate('(item)=>item.open=true')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'V3 mobile overflow: {tab} {width}'
                    if args.screenshots and width == 390 and tab == 'evidence':
                        page.screenshot(path=str(args.screenshots / 'v3-evidence-mobile.png'), full_page=True)
            checks.append('v3_expanded_multi_evidence_triage_and_history_fit_320_and_390px')
            page.set_viewport_size({'width': 1440, 'height': 1050})

            page.locator('[data-tab="evidence"]').click()
            page.locator('#check-references').click()
            expect(page.locator('#reference-status')).to_contain_text('没有可核验')
            assert page.evaluate('state.triage.length === 0 && state.semantic === null')
            expect(page.locator('#semantic-status')).to_contain_text('先保存原会话')
            assert len(semantic_calls) == model_calls_before_save
            checks.append('v3_reference_refresh_clears_current_triage_and_candidates_without_model_call')
            run_v3()
            decide('v3-candidate-1', 'defer', '等待下一轮核对。')
            run_v3()
            assert page.evaluate('state.triage.length') == 0
            expect(first_card.locator('[data-triage-state]')).to_contain_text('未处理')
            checks.append('v3_new_model_result_clears_prior_author_decisions')

            for quality in ('failed', 'skipped'):
                fixture_mode['quality'] = quality
                run_v3()
                expect(page.locator('#quality-status')).to_contain_text('必要性复核失败' if quality == 'failed' else '必要性复核未执行')
                expect(first_card).to_contain_text('必要性未完成复核')
                expect(page.locator('#semantic-denominators')).to_contain_text('初始生成 5 条')
                submitted = len(semantic_calls)
                page.wait_for_timeout(1200)
                assert len(semantic_calls) == submitted
                assert page.locator('#quality-status img').count() == 0
            checks.append('v3_failed_or_skipped_necessity_review_remains_unassessed_without_paid_retry')
            fixture_mode['quality'] = 'completed'
            run_v3()
            decide('v3-candidate-1', 'reject', '当前版本不采纳，已记录理由。')
            page.unroute('**/api/model-status')
            page.route('**/api/model-status', lambda route: fulfill(route, {
                'configured': True, 'provider': 'UI TEST STUB', 'model': 'UI-TEST-CHANGED-NO-MODEL-CALL',
                'base_url': 'https://stub.invalid', 'protocol': 'stub'}))
            submitted = len(semantic_calls)
            page.locator('#refresh-model').click()
            expect(page.locator('#semantic-status')).to_contain_text('模型配置已更换')
            assert page.evaluate('state.triage.length === 0 && state.semantic === null')
            expect(page.locator('#model-consent')).not_to_be_checked()
            assert len(semantic_calls) == submitted
            checks.append('v3_model_configuration_change_invalidates_triage_candidates_and_consent')
            run_v3()
            decide('v3-candidate-1', 'accept', '根据当前材料暂作采纳。')
            page.locator('[data-tab="review"]').click()
            page.locator('#experiment-info').evaluate('(item)=>item.open=true')
            page.locator('#reported-accuracy').fill('88')
            page.locator('#confirm-experiment').click()
            assert page.evaluate('state.triage.length === 0 && state.semantic === null')
            expect(page.locator('#notice')).to_contain_text('旧模型意见与作者处置已清空')
            checks.append('v3_material_edit_invalidates_current_triage_and_discloses_unsaved_history_boundary')
            # A real public PDF exercises the reversible source sidecar through
            # the actual HTTP store and export, without any model request.
            page.set_viewport_size({'width':1440,'height':1050})
            submitted=len(semantic_calls)
            page.locator('#import-document').set_input_files(str(ROOT/'prototype/data/public_papers/2021.naacl-main.365.pdf'))
            page.wait_for_function("state.provenance?.filename==='2021.naacl-main.365.pdf' && state.provenance?.text_sources?.length===12")
            expected_provenance=page.evaluate('state.provenance')
            assert expected_provenance['normalization_method']=='pdf-text-canonical-v1'
            assert any(source['normalization_edits'] for source in expected_provenance['text_sources'])
            page.locator('#run-review').click()
            page.wait_for_function('state.review && !state.dirty && !state.locked')
            page.locator('[data-tab="history"]').click()
            page.locator('#save-session').click()
            expect(page.locator('#session-status')).to_contain_text('已保存')
            page.locator('[data-session]').first.click()
            expect(page.locator('#session-status')).to_contain_text('已恢复')
            assert page.evaluate('state.provenance')==expected_provenance
            with page.expect_download() as download:
                page.locator('#export').click()
            exported=json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
            assert exported['provenance']==expected_provenance
            assert len(semantic_calls)==submitted
            checks.append('v3_real_public_pdf_raw_text_edits_and_hashes_survive_save_restore_export')
            tamper=page.evaluate("""async()=>{const provenance=structuredClone(state.provenance);provenance.text_sources[0].raw_text+='tamper';const r=await fetch('/api/sessions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({review:state.review,history:state.history,provenance})});return r.status;}""")
            assert tamper==400
            checks.append('v3_real_api_rejects_tampered_public_pdf_source_sidecar')
            retained_v3_count=len(checks)
            verify_v4(page,args,checks,semantic_calls,fulfill)
            assert not errors, errors
            assert not blocked_model_requests, blocked_model_requests
            assert not server_fallback_attempts,server_fallback_attempts
            assert all(mock.call_count==0 for mock in guard_mocks[2:]),'A forbidden provider or credential entry point was attempted'
            browser.close()
    finally:
        if server:
            server.shutdown()
            server.server_close()
        temporary.cleanup()
        for guard in reversed(model_guards):guard.stop()
    report={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'checks_passed':len(checks),'checks':checks,'browser_errors':errors,
            'retained_v2_checks':baseline_count,'added_v3_checks':retained_v3_count-baseline_count,'retained_v3_checks':retained_v3_count,'added_v4_checks':len(checks)-retained_v3_count,
            'semantic_evidence':'STUB only: no model quality or connectivity claim',
            'real_model_call_guard':'Local model entry points disabled; browser context rejects any unstubbed semantic request',
            'blocked_unstubbed_model_requests':blocked_model_requests,
            'provider_calls':0,'server_side_gate':True,'fallback_attempts':0,
            'source_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [*sorted((ROOT/'prototype/web').glob('*')),Path(__file__)] if p.is_file()}}
    (ROOT/'evidence').mkdir(exist_ok=True)
    (ROOT/'evidence/ui_validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
