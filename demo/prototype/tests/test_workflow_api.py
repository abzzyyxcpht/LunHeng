"""Task boundary regressions: validation and duplicates before execution."""
import unittest
from unittest.mock import Mock
from prototype.workflow_api import WorkflowService
from prototype.engine import sample_input

class WorkflowAPITests(unittest.TestCase):
    def setUp(self):
        self.runner=Mock();self.service=WorkflowService(None,self.runner)
        self.jobs=Mock();self.jobs.submit.return_value={'job_id':'safe-job','state':'queued'}
    def test_duplicate_pending_input_cannot_queue_twice(self):
        request={'input':sample_input(),'provenance':None}
        self.service.submit(self.jobs,'start',request)
        with self.assertRaisesRegex(ValueError,'正在执行'):self.service.submit(self.jobs,'start',request)
        self.assertEqual(self.jobs.submit.call_count,1)
    def test_failed_queue_releases_active_marker(self):
        request={'input':sample_input()};self.jobs.submit.side_effect=ValueError('capacity')
        with self.assertRaises(ValueError):self.service.submit(self.jobs,'start',request)
        self.assertFalse(self.service.active)
    def test_failed_worker_releases_active_marker(self):
        self.runner.start.side_effect=ValueError('worker failure')
        self.service.submit(self.jobs,'start',{'input':sample_input()})
        operation=self.jobs.submit.call_args.args[0]
        with self.assertRaises(ValueError):operation()
        self.assertFalse(self.service.active)
    def test_response_must_match_current_pending_turn(self):
        self.runner.get.return_value={'status':'awaiting_author','pending':{'correlation_id':'correct'}}
        with self.assertRaisesRegex(ValueError,'不等待'):
            self.service.submit(self.jobs,'respond',{'run_id':'run','correlation_id':'wrong','response':'explanation'})
        self.jobs.submit.assert_not_called()
    def test_invalid_revision_rejected_before_execution(self):
        with self.assertRaises(ValueError):
            self.service.submit(self.jobs,'respond',{'run_id':'run','correlation_id':'turn','response':'explanation','input':{}})
        self.jobs.submit.assert_not_called()
    def test_missing_or_blank_response_rejected(self):
        for response in ['',None,'  ']:
            with self.assertRaises(ValueError):self.service.submit(self.jobs,'respond',{'run_id':'run','correlation_id':'turn','response':response})
        self.jobs.submit.assert_not_called()
    def test_unknown_fields_rejected(self):
        with self.assertRaises(ValueError):self.service.submit(self.jobs,'start',{'input':sample_input(),'command':'unsafe'})
        self.jobs.submit.assert_not_called()
