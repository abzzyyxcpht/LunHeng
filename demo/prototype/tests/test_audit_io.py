import copy
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
from prototype.engine import review,rebuttal,sample_input,sample_revision
from prototype.server import create_server
from prototype.session_store import SessionStore

def audit_fixture():
    first=review(sample_input())
    last=rebuttal(first,sample_revision(),'补充记录并收窄主张')
    return {'format':'lunheng.audit.v4','project':'论衡 LunHeng','team':'不爱吃冻梨','scope':'test',
            'reviews':[first,last],'reference_checks':[],'semantic':None,'triage':[],'provenance':None}

class AuditImportTests(unittest.TestCase):
    def setUp(self):
        try:from prototype.audit_io import import_audit
        except ImportError:self.fail('Audit import validation is not implemented')
        self.import_audit=import_audit
        self.audit=audit_fixture()
    def test_complete_history_roundtrip_is_detached_and_preserves_versions(self):
        original=copy.deepcopy(self.audit)
        session=self.import_audit(self.audit)
        self.assertEqual(session['history'],self.audit['reviews'])
        self.assertEqual(session['review'],self.audit['reviews'][-1])
        session['history'][0]['input_snapshot']['manuscript']['title']='changed'
        self.assertEqual(self.audit,original)
    def test_legacy_export_without_format_is_supported(self):
        del self.audit['format']
        self.assertEqual(len(self.import_audit(self.audit)['history']),2)
    def test_unknown_format_empty_history_and_unknown_metadata_are_rejected(self):
        for changes in ({'format':'future.unknown'},{'reviews':[]},{'extra':'must not persist'}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.import_audit({**self.audit,**changes})
    def test_corrupt_material_and_reordered_history_rejected(self):
        damaged=copy.deepcopy(self.audit);damaged['reviews'][0]['input_snapshot']['manuscript']['title']='forged'
        for audit in (damaged,{**self.audit,'reviews':list(reversed(self.audit['reviews']))}):
            with self.assertRaises(ValueError):self.import_audit(audit)
    def test_invalid_model_triage_and_provenance_rejected(self):
        for changes in ({'semantic':{'findings':[],'input_hash':'bad'}},{'triage':[{'action':'accept'}]}, {'provenance':{'sha256':'not a hash'}}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.import_audit({**self.audit,**changes})
    def test_validation_does_not_create_database_or_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            store=SessionStore(Path(directory)/'sessions.db')
            self.assertEqual(store.list(),[])
            session=self.import_audit(self.audit)
            normalized=SessionStore.validate_payload(session)
            self.assertEqual(normalized['history'],session['history'])
            self.assertEqual(store.list(),[])
    def test_checked_in_v3_browser_archive_remains_importable(self):
        path=Path(__file__).resolve().parents[1]/'data/v3_legacy_audit.json'
        self.assertTrue(path.exists())
        exported=json.loads(path.read_text(encoding='utf-8'))
        session=self.import_audit(exported)
        self.assertEqual(session['semantic']['schema_version'],'lunheng.semantic.v3')
        self.assertEqual(len(session['triage']),2)

class AuditImportApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.server=create_server(0,db_path=Path(self.tmp.name)/'sessions.db')
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url=f'http://127.0.0.1:{self.server.server_port}'
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def post(self,data,origin=None):
        headers={'Content-Type':'application/json'}
        if origin:headers['Origin']=origin
        request=urllib.request.Request(self.url+'/api/import-audit',data=json.dumps(data).encode(),headers=headers)
        try:
            with urllib.request.urlopen(request,timeout=5) as response:return response.status,json.load(response)
        except urllib.error.HTTPError as error:return error.code,json.load(error)
    def test_real_api_import_is_validation_only(self):
        status,data=self.post({'audit':audit_fixture()})
        self.assertEqual(status,200)
        self.assertEqual([x['version'] for x in data['history']],[1,2])
        self.assertEqual(self.server.session_store.list(),[])
        self.assertEqual(self.server.jobs.jobs,{})
    def test_foreign_origin_and_invalid_archive_rejected(self):
        self.assertEqual(self.post({'audit':audit_fixture()},'https://foreign.invalid')[0],403)
        self.assertEqual(self.post({'audit':{'reviews':[]}})[0],400)

    def saved_request(self, suffix, method='GET', *, headers=None, body=None):
        request = urllib.request.Request(self.url + '/api/sessions' + suffix, method=method, headers=headers or {}, data=body)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    def test_library_reports_temporary_database_failure_and_recovers(self):
        store = self.server.session_store
        payload = {'review': review(sample_input())}
        sid = store.save(payload)
        with patch.object(store, '_connect', side_effect=sqlite3.OperationalError('database is locked')):
            requests = [('', 'GET', None), ('/' + sid, 'GET', None), ('/' + sid + '/audit', 'GET', None),
                        ('', 'POST', json.dumps(payload).encode()), ('/' + sid, 'DELETE', None)]
            for suffix, method, data in requests:
                with self.subTest(suffix=suffix, method=method):
                    status, headers, body = self.saved_request(suffix, method, headers={'Content-Type':'application/json'}, body=data)
                    self.assertEqual(status, 503)
                    self.assertIn('重试', json.loads(body)['error'])
                    self.assertIsNone(headers.get_content_disposition())
        self.assertEqual([row['id'] for row in store.list()], [sid])
        self.assertEqual(self.saved_request('/' + sid + '/audit')[0], 200)

    def test_export_preserves_issued_numeric_values_and_cli_can_verify_exact_download(self):
        paper = sample_input()
        paper['manuscript']['title'] = '试板 "C07"/复核'
        paper['experiment']['reported_accuracy'] = 1.0
        paper['author_metadata'] = {'run': 123456789012345678901234567890, 'offset': -0.0}
        first = review(paper)
        second = rebuttal(first, response='保留原读数')
        sid = self.server.session_store.save({'review': second, 'history': [first, second]})
        code, headers, data = self.saved_request('/' + sid + '/audit')
        self.assertEqual((code, headers.get_content_type(), headers.get_content_charset()),
                         (200, 'application/json', 'utf-8'))
        self.assertEqual(int(headers['Content-Length']), len(data))
        self.assertEqual(headers.get_content_disposition(), 'attachment')
        self.assertEqual(headers.get_filename(), f'试板 _C07__复核_v2_审计包_{sid[:8]}.json')
        audit = json.loads(data)
        self.assertEqual((audit['format'], audit['reviews']), ('lunheng.audit.v5', [first, second]))
        self.assertIs(type(audit['reviews'][0]['input_snapshot']['experiment']['reported_accuracy']), float)
        file = Path(self.tmp.name) / 'saved-audit.json'
        file.write_bytes(data)
        completed = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'prototype.cli', 'verify', str(file)],
                                   cwd=Path(__file__).resolve().parents[2], capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self.post({'audit': audit})[1]['review']['integrity'], second['integrity'])

    def test_saved_audit_roundtrips_legacy_records_and_all_persisted_attachments(self):
        from prototype.audit_io import import_audit
        root = Path(__file__).resolve().parents[2]
        files = [root/'prototype/data/v3_legacy_audit.json', root/'examples/V5_修订对照审计包.json',
                 root/'examples/V5_公开论文最终契约审计包.json', root/'examples/数值主张摘录_离线演示.json']
        packages = [json.loads(f.read_text(encoding='utf-8-sig')) for f in files]
        panel = json.loads((root/'prototype/data/panel_replay_record.json').read_text(encoding='utf-8'))['expert_panel']
        packages.append({'format': 'lunheng.audit.v5', 'reviews': [review(sample_input())], 'expert_panel': panel})
        for package in packages:
            with self.subTest(head=package['reviews'][-1]['integrity']['chain_head']):
                saved = import_audit(package)
                sid = self.server.session_store.save(saved)
                status, _, data = self.saved_request('/' + sid + '/audit')
                exported = json.loads(data)
                self.assertEqual((status, exported['format']), (200, 'lunheng.audit.v5'))
                self.assertEqual(import_audit(exported), saved)
                self.assertEqual(json.loads(self.saved_request('/' + sid)[2]), saved)

    def test_delete_affects_only_the_requested_id_and_retries_report_missing(self):
        store = self.server.session_store
        first = store.save({'review': review(sample_input())})
        second = store.save({'review': review(sample_revision())})
        self.assertEqual(self.saved_request('/bad-id', 'DELETE')[0], 400)
        self.assertEqual(self.saved_request('/bad-id/audit')[0], 400)
        self.assertEqual(self.saved_request('/' + first + '/audit', 'DELETE')[0], 404)
        self.assertEqual(self.saved_request('/' + first, 'DELETE', headers={'Origin':'https://example.invalid'})[0], 403)
        self.assertEqual(self.saved_request('/' + first, 'DELETE', body=b'{}')[0], 400)
        self.assertEqual(len(store.list()), 2)
        status, _, body = self.saved_request('/' + first, 'DELETE')
        self.assertEqual((status, json.loads(body)), (200, {'id': first, 'deleted': True}))
        for route, method in [('/' + first, 'DELETE'), ('/' + first, 'GET'), ('/' + first + '/audit', 'GET')]:
            self.assertEqual(self.saved_request(route, method)[0], 404)
        self.assertEqual([item['id'] for item in json.loads(self.saved_request('')[2])['sessions']], [second])
        self.assertEqual(self.saved_request('/' + second)[0], 200)

    def test_corrupt_session_returns_validation_error_instead_of_download(self):
        store = self.server.session_store
        sid = store.save({'review': review(sample_input())})
        saved = store.get(sid)
        saved['review']['input_snapshot']['manuscript']['title'] += ' changed'
        with store._connect() as db:
            db.execute('UPDATE sessions SET payload=? WHERE id=?', (json.dumps(saved), sid))
        status, headers, body = self.saved_request('/' + sid + '/audit')
        self.assertEqual(status, 400)
        self.assertIn('校验', json.loads(body)['error'])
        self.assertIsNone(headers.get_content_disposition())

    def test_an_already_saved_session_at_four_mib_can_be_exported_and_reimported(self):
        from prototype.audit_io import import_audit
        store = self.server.session_store
        paper = {'manuscript': {'title': '接近上限的稿件'}, 'experiment': {}, 'supplement': ''}
        minimal = store.validate_payload({'review': review(paper)})
        size = len(json.dumps(minimal, ensure_ascii=False).encode())
        # The snapshot occurs in both review and history in a stored session.
        paper['supplement'] = 'x' * ((4 * 1024 * 1024 - size) // 2)
        sid = store.save({'review': review(paper)})
        status, _, raw = self.saved_request('/' + sid + '/audit')
        self.assertEqual(status, 200)
        restored = import_audit(json.loads(raw))
        self.assertEqual(restored, store.get(sid))

if __name__=='__main__':unittest.main()
