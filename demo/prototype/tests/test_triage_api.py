import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from prototype.engine import review
from prototype.server import create_server
from prototype.tests.test_triage import fixture

class TriageApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.server=create_server(0,db_path=Path(self.temp.name)/'test.db')
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.url=f'http://127.0.0.1:{self.server.server_port}'
        self.doc,self.semantic=fixture()
        self.payload={'input':self.doc,'semantic':self.semantic,'reference_checks':[],'triage':[],
                      'candidate_id':'semantic.test','action':'accept','note':'已逐项核对，计划修订。'}

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()

    def request(self,path,payload=None,origin=None):
        headers={'Content-Type':'application/json'}
        if origin:headers['Origin']=origin
        req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
        try:
            with urllib.request.urlopen(req,timeout=5) as response:return response.status,json.load(response)
        except urllib.error.HTTPError as error:return error.code,json.load(error)

    def test_author_event_roundtrip_has_server_timestamp_and_no_model_job(self):
        status,result=self.request('/api/triage',self.payload)
        self.assertEqual(status,200)
        self.assertEqual(result['event'],result['triage'][-1])
        self.assertIn('+00:00',result['event']['created_at'])
        self.assertEqual(self.server.jobs.jobs,{})
        status,saved=self.request('/api/sessions',{'review':review(self.doc),'semantic':self.semantic,'triage':result['triage']})
        self.assertEqual(status,200)
        self.assertEqual(self.request('/api/sessions/'+saved['id'])[1]['triage'],result['triage'])

    def test_cross_origin_cannot_submit_author_decision(self):
        self.assertEqual(self.request('/api/triage',self.payload,'https://foreign.invalid')[0],403)

    def test_replayed_event_for_modified_candidate_is_rejected(self):
        _,result=self.request('/api/triage',self.payload)
        payload=copy.deepcopy(self.payload)
        payload['triage']=result['triage'];payload['semantic']['findings'][0]['reason']='new content'
        self.assertEqual(self.request('/api/triage',payload)[0],400)

    def test_missing_reason_and_nonexistent_candidate_return_safe_input_error(self):
        for change in ({'note':''},{'candidate_id':'unknown'},{'action':'resolved'},{'semantic':None}):
            with self.subTest(change=change):
                status,result=self.request('/api/triage',{**self.payload,**change})
                self.assertEqual(status,400);self.assertIn('error',result)

if __name__=='__main__':unittest.main()
