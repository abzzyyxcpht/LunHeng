"""Browser acceptance of the four-role expert panel surface, with no provider call.

The panel never runs a model here: the provider entry is blocked, the consent
gate is exercised, and the rendering is checked against a fixed fixture whose
structure matches ``lunheng.expert-panel.v1``.
"""
import argparse
import copy
import hashlib
import json
import re
import sys
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve[1] if False else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from verify_v4_ui import launch

FIXTURE = {
    'schema_version': 'lunheng.expert-panel.v1',
    'status': 'completed',
    'roles': [
        {'id': 'methodology', 'name': '方法学与实验设计审查员'},
        {'id': 'statistics', 'name': '统计推断审查员'},
        {'id': 'domain_scope', 'name': '领域合理性与主张边界审查员'},
        {'id': 'reporting', 'name': '表述与可复现性审查员'},
    ],
    'findings': [
        {'id': 'panel.1', 'title': '消融实验缺失', 'severity': 'high', 'status': 'corroborated',
         'paragraph_id': 'P2', 'quote': 'The evaluation table lists twelve rows.',
         'reason': '正文未给出消融对照。', 'suggested_action': '补充消融实验。',
         'supporting_roles': ['methodology', 'statistics'], 'objecting_roles': []},
        {'id': 'panel.2', 'title': '结论范围偏宽', 'severity': 'medium', 'status': 'disputed',
         'paragraph_id': 'P4', 'quote': 'The discussion is restricted to that source.',
         'reason': '角色对范围声明的解读不同。', 'suggested_action': '作者判断。',
         'supporting_roles': ['domain_scope'], 'objecting_roles': ['methodology', 'statistics']},
    ],
    'disagreements': [
        {'finding_id': 'panel.2', 'title': '结论范围偏宽', 'paragraph_id': 'P4',
         'quote': 'The discussion is restricted to that source.',
         'supporting_roles': ['domain_scope'], 'objecting_roles': ['methodology'],
         'arguments': [{'side': 'support', 'role': 'domain_scope', 'verdict': 'agree', 'reason': '原文已限定范围。'},
                       {'side': 'oppose', 'role': 'methodology', 'verdict': 'dispute', 'reason': '摘要段仍作普遍表述。'}],
         'note': '分歧被原样保留；未做多数决合并。'},
    ],
    'rejected': [
        {'role': 'reporting', 'index': 0, 'code': 'span_unbound', 'reason': '引文不在原文中。'},
    ],
}


@contextmanager
def panel_server(configured):
    forbidden = []

    def reject(*a, **k):
        forbidden.append('forbidden_provider_entry')
        raise RuntimeError('Offline acceptance forbids any provider access')

    with ExitStack() as stack:
        status = {'configured': configured, 'model': '离线验收 · 不联网',
                  'provider': 'offline', 'base_url': '', 'protocol': 'anthropic'}
        stack.enter_context(patch('prototype.model_adapter.model_status', return_value=status))
        stack.enter_context(patch('prototype.model_adapter.key_is_configured', return_value=configured))
        for name in ['prototype.key_store.get_api_key', 'prototype.model_adapter.get_api_key',
                     'prototype.model_adapter.Anthropic', 'prototype.model_adapter.DefaultHttpxClient',
                     'prototype.model_adapter.call_model', 'prototype.semantic_review.call_model',
                     'prototype.quality_review.call_model']:
            stack.enter_context(patch(name, side_effect=reject))
        temporary = stack.enter_context(tempfile.TemporaryDirectory(prefix='lunheng-panel-'))
        from prototype.server import create_server
        server = create_server(0, db_path=Path(temporary) / 'sessions.sqlite3')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f'http://127.0.0.1:{server.server_port}', forbidden
        finally:
            server.shutdown()
            server.server_close()


def verify_panel_proposals(page, checks):
    fixture = copy.deepcopy(FIXTURE)
    fixture['roles'][1]['name'] = '统计角色 <img src=x onerror="window.proposalInjected=true">'
    fixture['findings'][0]['proposals'] = [
        {'role': 'methodology', 'title': '第一条独立建议', 'reason': '需要检查实验对照。',
         'suggested_action': '列出各组对照设置。'},
        {'role': 'statistics', 'title': '第二条建议 <b>不可作为HTML</b>',
         'reason': '<svg onload="window.proposalInjected=true">第二条理由</svg>',
         'suggested_action': '<script>window.proposalInjected=true</script>补充区间 & "误差"'},
    ]
    page.route('**/api/expert-panel', lambda route: route.fulfill(json={'job_id': 'proposal-regression'}))
    page.route('**/api/jobs/proposal-regression', lambda route: route.fulfill(
        json={'state': 'completed', 'result': fixture}))
    try:
        page.locator('[data-tab="evidence"]').click()
        page.wait_for_function('state.model?.configured === true && !state.modelStatusBusy')
        page.locator('#panel-consent').check()
        page.locator('#run-panel').click()
        page.wait_for_function('state.panel?.findings?.[0]?.proposals?.length === 2 && !state.panelBusy')
        cards = page.locator('#panel-findings > .finding')
        expect(cards).to_have_count(2)
        details = cards.nth(0).locator('details').filter(has_text='各角色原始建议')
        expect(details).to_have_count(1)
        details.locator('summary').click()
        expect(details).to_contain_text('共享证据组状态不等于每条建议独立获得支持')
        names = {role['id']: role['name'] for role in fixture['roles']}
        for proposal in fixture['findings'][0]['proposals']:
            expect(details).to_contain_text(names[proposal['role']])
            for key in ['title', 'reason', 'suggested_action']:
                expect(details).to_contain_text(proposal[key])
        # Legacy aggregated fields and group-level counts remain unchanged.
        for index, finding in enumerate(fixture['findings']):
            for key in ['title', 'reason', 'suggested_action', 'quote']:
                expect(cards.nth(index)).to_contain_text(finding[key])
        expect(cards.nth(1).locator('details')).to_have_count(0)
        expect(page.locator('#panel-count')).to_have_text('2 条意见 · 多角色一致 1 · 分歧 1 · 拒收 1')
        checks.append('panel_shows_all_role_proposals_with_group_scope_and_legacy_fields')
        expect(details.locator('img, svg, script')).to_have_count(0)
        assert page.evaluate('window.proposalInjected === undefined')
        assert page.evaluate('state.panel') == fixture
        checks.append('panel_proposal_role_title_reason_and_action_are_escaped_without_mutation')
    finally:
        page.unroute('**/api/expert-panel')
        page.unroute('**/api/jobs/proposal-regression')


def proposals_main(report_path):
    checks, errors = [], []
    with panel_server(True) as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        page = browser.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(url)
        page.wait_for_function('state.input && !state.locked && !state.modelStatusBusy')
        verify_panel_proposals(page, checks)
        assert not errors and not forbidden, (errors, forbidden)
        browser.close()
    write_report(checks, errors, report_path)


def verify_claim_extraction(page, url, checks):
    """Exercise the real intake, job, binding, persistence and report paths with an offline provider."""
    page.locator('[data-tab="review"]').click()
    page.locator('#reset').click()
    page.wait_for_function('state.input?.synthetic && !state.locked')
    page.locator('#show-input').click()
    document = json.loads(page.locator('#input-json').input_value())
    sentence = '🧪 本次实验的准确率为 95%，观察样本为 20 个。'
    next(p for p in document['manuscript']['paragraphs'] if p['id'] == 'P3')['text'] = sentence
    page.locator('#input-json').fill(json.dumps(document, ensure_ascii=False))
    page.locator('#apply-input').click()
    page.locator('#run-review').click()
    page.wait_for_function('state.review && !state.locked')
    seal = page.evaluate('state.review.integrity.chain_head')
    page.locator('[data-tab="evidence"]').click()
    select, consent = page.locator('#claim-paragraph'), page.locator('#claim-consent')
    run = page.locator('#run-claim-extraction')
    select.select_option('P3')
    expect(page.locator('#claim-preview')).to_contain_text(sentence)
    expect(consent).not_to_be_checked()
    reply = {'text': json.dumps({'claims': [
        {'quote': sentence, 'value_text': '95%'}, {'quote': sentence, 'value_text': '98%'},
    ]}, ensure_ascii=False), 'model': 'offline-claim-fixture', 'stop_reason': 'end_turn'}
    with patch('prototype.claim_extraction.call_model', return_value=reply) as fake:
        refused = page.request.post(url + '/api/claim-extraction', data={
            'input': document, 'paragraph_id': 'P3', 'consent': False})
        assert refused.status == 400 and not fake.called
        consent.check()
        run.click()
        page.wait_for_function('state.claimExtractions?.length === 1')
        result = page.evaluate('state.claimExtractions[0]')
        assert fake.call_count == 1 and json.loads(fake.call_args.args[1]) == {'paragraph_id': 'P3', 'text': sentence}
        assert len(result['claims']) == 1 and result['rejected_count'] == 1
        assert page.evaluate('state.review.integrity.chain_head') == seal
        page.locator('#claim-results summary').click()
        expect(page.locator('#claim-results li')).to_contain_text('98%')
        checks.append('claim_job_sends_only_the_selected_paragraph_after_consent_and_rejects_an_invented_number')

        for width in (390, 1440):
            page.set_viewport_size({'width': width, 'height': 900})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.locator('[data-claim-anchor]').first.click()
            expect(page.locator('#source-content mark.evidence-span')).to_have_text('95%')
            page.locator('[data-tab="evidence"]').click()
        checks.append('claim_anchor_returns_to_the_exact_number_after_a_non_bmp_character_on_mobile_and_desktop')

        fake.return_value = {**reply, 'text': 'incomplete JSON'}
        consent.check()
        run.click()
        expect(page.locator('#claim-status')).to_contain_text(re.compile('失败|格式|未完成'))
        assert fake.call_count == 2 and page.evaluate('state.claimExtractions') == [result]
        checks.append('failed_claim_retry_keeps_the_prior_verified_excerpt')

        page.locator('[data-tab="history"]').click()
        page.locator('#save-session').click()
        expect(page.locator('#session-status')).to_contain_text('已保存到本机')
        with page.expect_download() as exported:
            page.locator('#export').click()
        audit = json.loads(Path(exported.value.path()).read_text(encoding='utf-8'))
        assert audit['claim_extractions'] == [result]
        bad = copy.deepcopy(audit)
        bad['claim_extractions'][0]['claims'][0]['value_start'] += 1
        assert page.request.post(url + '/api/import-audit', data={'audit': bad}).status == 400
        page.reload()
        page.wait_for_function('state.input && !state.locked')
        with page.expect_response('**/api/import-audit') as imported:
            page.locator('#import-audit').set_input_files({'name': 'claims.json', 'mimeType': 'application/json',
                                                         'buffer': json.dumps(audit, ensure_ascii=False).encode()})
        assert imported.value.ok
        page.wait_for_function('state.claimExtractions?.length === 1 && !state.locked')
        assert page.evaluate('state.claimExtractions[0]') == result and fake.call_count == 2
        with page.expect_download() as report:
            page.locator('#author-report').click()
        assert 'offline-claim-fixture' in Path(report.value.path()).read_text(encoding='utf-8')
        checks.append('claim_audit_round_trip_revalidates_original_spans_and_exports_the_author_report_offline')


def main(report_path=ROOT / 'evidence/panel_ui_validation.json'):
    checks = []
    errors = []
    requests = []
    with panel_server(False) as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('request', lambda r: requests.append(r.url) if '/api/expert-panel' in r.url else None)
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('[data-tab="evidence"]').click()
        expect(page.locator('#expert-panel-panel')).to_be_visible()
        checks.append('panel_surface_is_visible_on_the_model_tab')
        body = page.locator('#expert-panel-panel').inner_text()
        assert '不是四位人类专家' in body and '不是多个不同厂商模型' in body
        checks.append('panel_states_that_roles_share_one_backend_model')
        assert '六模型' not in body and '六席' not in body and '专家辩论' not in body
        checks.append('panel_makes_no_multi_model_or_debate_claim')
        assert page.locator('#panel-consent').is_visible() and not page.locator('#panel-consent').is_checked()
        checks.append('panel_requires_an_explicit_unchecked_consent_box')
        expect(page.locator('#run-panel')).to_be_disabled()
        checks.append('panel_run_is_disabled_when_no_model_is_configured')
        expect(page.locator('#panel-count')).to_contain_text('尚未发起')
        checks.append('panel_reports_that_nothing_has_been_run')
        assert not requests, requests
        checks.append('no_panel_request_is_sent_before_the_user_acts')
        context.close()
        browser.close()

    with panel_server(True) as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('request', lambda r: requests.append(r.url) if '/api/expert-panel' in r.url else None)
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('[data-tab="evidence"]').click()
        page.wait_for_function('state.model?.configured===true', timeout=20000)
        page.locator('#run-panel').click()
        expect(page.locator('#panel-status')).to_contain_text('请先勾选同意')
        assert not requests, requests
        checks.append('consented_panel_run_is_refused_without_the_consent_box')
        page.locator('#panel-consent').check()
        page.locator('#run-panel').click()
        for _ in range(60):
            if requests:
                break
            page.wait_for_timeout(250)
        assert requests, 'the consented run never reached the API'
        checks.append('consented_panel_run_reaches_the_model_route')
        for _ in range(120):
            if page.evaluate('state.panelBusy===false'):
                break
            page.wait_for_timeout(500)
        page.wait_for_timeout(1500)
        status_text = page.locator('#panel-status').inner_text()
        envelope = page.evaluate('state.panel')
        assert envelope is not None and envelope['status'] == 'failed', envelope
        assert envelope['findings'] == [], envelope['findings']
        assert 'failed' in status_text, status_text
        checks.append('failed_panel_run_reports_the_failed_status_instead_of_inventing_results')
        expect(page.locator('#panel-count')).to_contain_text('0 条意见')
        checks.append('failed_panel_run_invents_no_opinion')
        page.evaluate('envelope=>{state.panel=envelope;renderPanel();}', FIXTURE)
        expect(page.locator('#panel-count')).to_contain_text('2 条意见')
        expect(page.locator('#panel-count')).to_contain_text('多角色一致 1')
        expect(page.locator('#panel-count')).to_contain_text('分歧 1')
        checks.append('panel_counts_distinguish_corroborated_disputed_and_rejected')
        findings = page.locator('#panel-findings').inner_text()
        assert '消融实验缺失' in findings and 'The evaluation table lists twelve rows.' in findings
        checks.append('panel_shows_each_finding_with_its_verbatim_quote')
        assert '多角色一致 · 仍需人工复核' in findings and '存在分歧 · 保留双方论证' in findings
        checks.append('panel_labels_corroborated_findings_as_still_needing_human_review')
        disagreements = page.locator('#panel-disagreements').inner_text()
        assert '保留的分歧' in disagreements and '原文已限定范围。' in disagreements and '摘要段仍作普遍表述。' in disagreements
        checks.append('panel_keeps_both_sides_of_every_disagreement_visible')
        rejected = page.locator('#panel-rejected').inner_text()
        assert 'span_unbound' in rejected and '引文不在原文中。' in rejected
        checks.append('panel_shows_rejected_proposals_with_their_reason_code')
        roles = page.locator('#panel-roles').inner_text()
        assert '方法学与实验设计审查员' in roles and '表述与可复现性审查员' in roles
        checks.append('panel_lists_every_role_with_its_name')
        verify_panel_proposals(page, checks)
        verify_claim_extraction(page, url, checks)
        context.close()
        browser.close()

    assert not errors, errors
    write_report(checks, errors, report_path)


def write_report(checks, errors, report_path):
    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(),
              'checks_passed': len(checks), 'checks': checks, 'browser_errors': errors,
              'provider_calls': 0,
              'note': 'The panel surface is verified with the provider entry blocked; '
                      'no model call is made by this acceptance.',
              'source_sha256': {x.relative_to(ROOT).as_posix(): hashlib.sha256(x.read_bytes()).hexdigest()
                                for x in sorted((ROOT / 'prototype/web').glob('*')) if x.is_file()}}
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'model_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, default=ROOT / 'evidence/panel_ui_validation.json')
    parser.add_argument('--proposals-only', action='store_true', help='Run only offline proposal rendering regressions.')
    args = parser.parse_args()
    if args.proposals_only and args.report == ROOT / 'evidence/panel_ui_validation.json':
        parser.error('--proposals-only requires --report pointing to a separate temporary report.')
    (proposals_main if args.proposals_only else main)(args.report)
