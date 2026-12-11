"""The expert panel is reachable through the API, sessions, reports and audits."""
import asyncio
import copy
import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from prototype.audit_io import import_audit
from prototype.engine import review, sample_input
from prototype.expert_panel import ROLES, run_expert_panel
from prototype.report_export import build_author_report
from prototype.server import create_server
from prototype.session_store import SessionStore
from prototype.tests.test_expert_panel import (P2_QUOTE, blind_finding, blind_text, build_table,
                                              cross_with, fake_client, one_role_each)

CONFIGURED = {'provider': 'MiniMax', 'model': 'OFFLINE-PANEL', 'base_url': 'https://api.minimaxi.com/anthropic',
               'protocol': 'anthropic', 'configured': True}


def panel_for(doc, cross=None, blind=None):
    """A panel envelope produced entirely offline by the injected client."""
    table = build_table(blind or one_role_each(), cross)
    return run_expert_panel(doc, client=fake_client(table))


def disputed_panel(doc):
    """A panel where one role disputes the first opinion and the rest agree."""
    cross = {role['id']: cross_with() for role in ROLES}
    cross['reporting'] = cross_with({'R1': 'dispute'})
    return panel_for(doc, cross)


def hostile_panel(doc):
    """A self-consistent panel whose model text tries to inject markup."""
    blind = one_role_each()
    blind['methodology'] = blind_text([blind_finding(P2_QUOTE, 'P2', '<script>alert(1)</script>')])
    return panel_for(doc, blind=blind)


def both_sides_panel(doc):
    """Two roles word one location differently and one disputes the other's wording."""
    blind = {'methodology': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足')]),
             'statistics': blind_text([blind_finding(P2_QUOTE, 'P2', '缺少划分随机性说明')])}
    cross = {role['id']: cross_with() for role in ROLES}
    cross['methodology'] = cross_with({'R2': 'dispute'})
    return panel_for(doc, cross, blind)


class ExpertPanelApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = create_server(0, db_path=Path(self.temp.name) / 'sessions.db')
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.doc = sample_input()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def post(self, path, data):
        request = urllib.request.Request(self.url + path, data=json.dumps(data).encode(),
                                         headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=10) as result:
                return result.status, json.load(result)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def wait_for_job(self, job_id):
        for _ in range(200):
            with urllib.request.urlopen(self.url + '/api/jobs/' + job_id, timeout=10) as result:
                job = json.load(result)
            if job['state'] in ('completed', 'failed'):
                return job
            threading.Event().wait(0.05)
        self.fail('任务未在预期时间内结束')

    def test_panel_requires_explicit_consent(self):
        status, body = self.post('/api/expert-panel', {'input': self.doc})
        self.assertEqual(status, 400)
        self.assertIn('同意', body['error'])
        self.assertEqual(self.server.jobs.jobs, {})

    def test_panel_rejects_a_false_consent_value(self):
        status, _ = self.post('/api/expert-panel', {'input': self.doc, 'consent': 'yes'})
        self.assertEqual(status, 400)
        self.assertEqual(self.server.jobs.jobs, {})

    def test_panel_returns_409_when_the_model_is_not_configured(self):
        with patch('prototype.model_adapter.model_status', return_value={'configured': False}):
            status, body = self.post('/api/expert-panel', {'input': self.doc, 'consent': True})
        self.assertEqual(status, 409)
        self.assertIn('凭据', body['error'])
        self.assertEqual(self.server.jobs.jobs, {})

    def test_panel_job_returns_the_envelope(self):
        with patch('prototype.model_adapter.model_status', return_value=CONFIGURED), \
                patch('prototype.expert_panel.call_model', side_effect=fake_client(build_table(one_role_each()))):
            status, body = self.post('/api/expert-panel', {'input': self.doc, 'consent': True})
            self.assertEqual(status, 202)
            job = self.wait_for_job(body['job_id'])
        self.assertEqual(job['state'], 'completed')
        result = job['result']
        self.assertEqual(result['schema_version'], 'lunheng.expert-panel.v1')
        self.assertEqual(result['model_calls'], {'blind': 4, 'cross_examination': 4, 'total': 8})
        self.assertEqual(len(result['roles']), 4)
        self.assertTrue(result['findings'])
        self.assertEqual(result['orchestration']['engine'], 'direct-model-call')

    def test_panel_job_failure_is_reported_without_leaking_details(self):
        def explode(*_args, **_kwargs):
            raise RuntimeError('SECRET_PANEL_FAILURE')
        with patch('prototype.model_adapter.model_status', return_value=CONFIGURED), \
                patch('prototype.expert_panel.run_expert_panel', side_effect=explode):
            status, body = self.post('/api/expert-panel', {'input': self.doc, 'consent': True})
            job = self.wait_for_job(body['job_id'])
        self.assertEqual(job['state'], 'failed')
        self.assertNotIn('SECRET_PANEL_FAILURE', json.dumps(job))

    def test_all_model_failures_produce_a_failed_envelope_not_a_crash(self):
        """A degraded provider must fail loudly rather than invent opinions."""
        def explode(*_args, **_kwargs):
            raise RuntimeError('SECRET_MODEL_DOWN')
        with patch('prototype.model_adapter.model_status', return_value=CONFIGURED), \
                patch('prototype.expert_panel.call_model', side_effect=explode):
            status, body = self.post('/api/expert-panel', {'input': self.doc, 'consent': True})
            job = self.wait_for_job(body['job_id'])
        self.assertEqual(job['state'], 'completed')
        result = job['result']
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['disagreements'], [])
        self.assertEqual(result['rejected'], [])
        self.assertEqual([role['status'] for role in result['roles']], ['failed'] * 4)
        self.assertEqual(len(result['role_failures']), 4)
        for failure in result['role_failures']:
            self.assertEqual(failure['round'], 'blind')
            self.assertEqual(failure['code'], 'request_failed')
            self.assertIsNone(failure['repair_code'])
            self.assertFalse(failure['repair_attempted'])
        for role in result['roles']:
            self.assertEqual(role['blind']['findings'], [])
            self.assertEqual(role['cross_exam']['responses'], [])
        self.assertNotIn('SECRET_MODEL_DOWN', json.dumps(job))

    def test_workflow_mode_runs_the_panel_through_the_openjiuwen_graph(self):
        server = create_server(0, mode='openjiuwen-workflow', db_path=Path(self.temp.name) / 'workflow.db')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f'http://127.0.0.1:{server.server_port}'
            request = urllib.request.Request(url + '/api/expert-panel',
                                             data=json.dumps({'input': self.doc, 'consent': True}).encode(),
                                             headers={'Content-Type': 'application/json'})
            with patch('prototype.model_adapter.model_status', return_value=CONFIGURED), \
                    patch('prototype.expert_panel.call_model', side_effect=fake_client(build_table(one_role_each()))):
                with urllib.request.urlopen(request, timeout=10) as result:
                    body = json.load(result)
                for _ in range(200):
                    with urllib.request.urlopen(url + '/api/jobs/' + body['job_id'], timeout=10) as result:
                        job = json.load(result)
                    if job['state'] in ('completed', 'failed'):
                        break
                    threading.Event().wait(0.05)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(job['state'], 'completed')
        self.assertEqual(job['result']['orchestration']['engine'], 'openjiuwen-workflow')
        self.assertEqual([item['component'] for item in job['result']['orchestration']['trace']],
                         ['computed_facts', 'expert_panel'])


class ExpertPanelSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = SessionStore(Path(self.temp.name) / 'sessions.db')
        self.doc = sample_input()
        self.review = review(self.doc)
        self.panel = panel_for(self.doc)

    def tearDown(self):
        self.temp.cleanup()

    def test_session_round_trip_keeps_the_panel(self):
        saved = self.store.save({'review': self.review, 'expert_panel': self.panel})
        loaded = self.store.get(saved)
        self.assertEqual(loaded['expert_panel'], self.panel)
        self.assertEqual(loaded['review'], self.review)

    def test_base_session_key_set_is_unchanged(self):
        with self.assertRaises(ValueError):
            SessionStore._validate_base_payload({'review': self.review, 'expert_panel': self.panel})

    def test_session_rejects_a_panel_with_edited_findings(self):
        edited = copy.deepcopy(self.panel)
        edited['findings'][0]['title'] = '被改写的意见'
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'expert_panel': edited})

    def test_session_rejects_a_panel_from_other_material(self):
        other = sample_input()
        other['manuscript']['paragraphs'][0]['text'] += '另一份材料。'
        foreign = panel_for(other)
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'expert_panel': foreign})

    def test_session_without_a_panel_is_still_accepted(self):
        saved = self.store.save({'review': self.review})
        self.assertNotIn('expert_panel', self.store.get(saved))


class ExpertPanelReportTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        self.review = review(self.doc)
        self.panel = disputed_panel(self.doc)

    def test_report_renders_the_panel_section_with_both_sides(self):
        result = build_author_report({'review': self.review, 'expert_panel': self.panel})
        self.assertIn('专家评审团', result['html'])
        self.assertIn('存在分歧', result['html'])
        self.assertIn('支持方', result['html'])
        self.assertIn('反对方', result['html'])
        self.assertIn('同一后端模型', result['html'])
        self.assertIn('不是 4 位人类专家', result['html'])
        self.assertNotIn('六模型', result['html'])

    def test_report_explains_a_role_that_appears_on_both_sides(self):
        panel = both_sides_panel(self.doc)
        both = [finding for finding in panel['findings']
                if set(finding['supporting_roles']) & set(finding['objecting_roles'])]
        self.assertTrue(both, '夹具应当产生同一角色既支持又反对的情形')
        result = build_author_report({'review': self.review, 'expert_panel': panel})
        self.assertIn('同时出现在支持方与反对方', result['html'])

    def test_report_summary_counts_the_panel(self):
        result = build_author_report({'review': self.review, 'expert_panel': self.panel})
        summary = result['summary']
        self.assertEqual(summary['panel_findings'], len(self.panel['findings']))
        self.assertEqual(summary['panel_corroborated'],
                         sum(item['status'] == 'corroborated' for item in self.panel['findings']))
        self.assertEqual(summary['panel_disputed'],
                         sum(item['status'] == 'disputed' for item in self.panel['findings']))
        self.assertEqual(summary['panel_rejected'], len(self.panel['rejected']))

    def test_report_without_a_panel_still_renders(self):
        result = build_author_report({'review': self.review})
        self.assertEqual(result['summary']['panel_findings'], 0)
        self.assertIn('没有绑定多角色评审团记录', result['html'])

    def test_report_escapes_untrusted_panel_text(self):
        result = build_author_report({'review': self.review, 'expert_panel': hostile_panel(self.doc)})
        self.assertNotIn('<script>alert(1)</script>', result['html'])
        self.assertIn('&lt;script&gt;', result['html'])

    def test_report_refuses_a_panel_that_was_edited_after_the_fact(self):
        edited = copy.deepcopy(self.panel)
        edited['findings'][0]['title'] = '被改写的意见'
        with self.assertRaises(ValueError):
            build_author_report({'review': self.review, 'expert_panel': edited})


class ExpertPanelAuditTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        self.review = review(self.doc)
        self.panel = panel_for(self.doc)
        self.audit = {'format': 'lunheng.audit.v5', 'project': '论衡 LunHeng', 'team': '不爱吃冻梨',
                      'scope': 'test', 'reviews': [self.review], 'reference_checks': [], 'semantic': None,
                      'triage': [], 'provenance': None, 'expert_panel': self.panel}

    def test_audit_package_with_the_panel_is_importable(self):
        session = import_audit(copy.deepcopy(self.audit))
        self.assertEqual(session['expert_panel'], self.panel)

    def test_audit_package_with_the_panel_requires_v5(self):
        self.audit['format'] = 'lunheng.audit.v4'
        with self.assertRaises(ValueError):
            import_audit(self.audit)

    def test_audit_package_with_a_tampered_panel_is_rejected(self):
        self.audit['expert_panel']['findings'][0]['title'] = '被改写的意见'
        with self.assertRaises(ValueError):
            import_audit(self.audit)

    def test_unknown_audit_keys_are_still_rejected(self):
        self.audit['unexpected'] = 'must not persist'
        with self.assertRaises(ValueError):
            import_audit(self.audit)


class ExpertPanelWorkflowTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec('openjiuwen'), 'openJiuwen SDK is absent')
    def test_openjiuwen_graph_runs_the_panel_and_binds_the_facts(self):
        from prototype.jiuwen_expert_panel import run_expert_panel_workflow
        doc = sample_input()
        result = asyncio.run(run_expert_panel_workflow(doc, client=fake_client(build_table(one_role_each()))))
        self.assertEqual(result['schema_version'], 'lunheng.expert-panel.v1')
        self.assertEqual(result['orchestration']['engine'], 'openjiuwen-workflow')
        self.assertEqual([item['component'] for item in result['orchestration']['trace']],
                         ['computed_facts', 'expert_panel'])
        self.assertEqual(result['facts_hash'], result['orchestration']['trace'][0]['facts_hash'])


if __name__ == '__main__':
    unittest.main()
