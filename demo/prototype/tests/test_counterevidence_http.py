"""Consent, local preview and real asynchronous route without provider access."""
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
from prototype.counterevidence import build_counterevidence_pack
from prototype.server import create_server
from prototype.tests.test_counterevidence import fixture,response_for

class CounterevidenceHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.server=create_server(0,db_path=Path(self.temp.name)/'session.sqlite3')
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.url=f'http://127.0.0.1:{self.server.server_port}'
        self.session,self.full=fixture()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.temp.cleanup()
    def request(self,path,data=None):
        request=urllib.request.Request(self.url+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request,timeout=10) as response:return response.status,json.load(response)
        except urllib.error.HTTPError as error:return error.code,json.load(error)
    def test_preview_validates_and_does_not_construct_model_or_queue_job(self):
        with patch('prototype.counterevidence.call_model',side_effect=AssertionError('provider forbidden')),patch.object(self.server.jobs,'submit',side_effect=AssertionError('job forbidden')):
            code,pack=self.request('/api/counterevidence-preview',{'session':self.session,'full_source':self.full})
        self.assertEqual(code,200);self.assertEqual(pack['coverage']['search_pages'],[2,3])
    def test_consent_must_be_exact_true_before_any_job(self):
        for value in [False,None,1,'true']:
            with patch.object(self.server.jobs,'submit',side_effect=AssertionError('job forbidden')):
                code,_=self.request('/api/counterevidence',{'session':self.session,'full_source':self.full,'consent':value})
            self.assertEqual(code,400)
    def test_unconfigured_service_rejects_without_background_job(self):
        with patch('prototype.model_adapter.model_status',return_value={'configured':False}),patch.object(self.server.jobs,'submit',side_effect=AssertionError('job forbidden')):
            code,_=self.request('/api/counterevidence',{'session':self.session,'full_source':self.full,'consent':True})
        self.assertEqual(code,409)
    def test_completed_job_uses_bound_snapshot_and_one_offline_model_fixture(self):
        raw=response_for(build_counterevidence_pack(self.session,self.full))
        with patch('prototype.model_adapter.model_status',return_value={'configured':True}),patch('prototype.counterevidence.call_model',return_value=raw) as model:
            code,job=self.request('/api/counterevidence',{'session':self.session,'full_source':self.full,'consent':True});self.assertEqual(code,202)
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                _,job=self.request('/api/jobs/'+job['job_id'])
                if job['state'] in ('completed','failed'):break
                time.sleep(.02)
        self.assertEqual(job['state'],'completed');self.assertEqual(model.call_count,1)
        self.assertEqual(job['result']['input_hash'],self.session['review']['input_hash'])
    def test_unknown_request_field_rejected_without_model(self):
        with patch('prototype.counterevidence.call_model',side_effect=AssertionError('provider forbidden')):
            code,_=self.request('/api/counterevidence-preview',{'session':self.session,'full_source':self.full,'ignore_source_validation':True})
        self.assertEqual(code,400)
