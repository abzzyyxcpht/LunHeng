import copy
import unittest
from unittest.mock import Mock
from prototype.engine import sample_input
from prototype.semantic_review import review_semantics
from prototype.tests.test_semantic_v3 import candidate,response

class PrimarySpanTests(unittest.TestCase):
    def setUp(self):
        self.doc=sample_input()
        self.doc['manuscript']['paragraphs'][3]['text']='The evaluation uses only this local dataset. The conclusion states a universal guarantee.'
        self.full=self.doc['manuscript']['paragraphs'][3]['text']
        self.part='The conclusion states a universal guarantee.'
    def run_candidate(self,item):
        return review_semantics(self.doc,client=Mock(return_value=response([item])))
    def test_primary_can_be_contained_in_longer_exact_evidence(self):
        item=candidate(self.doc,quote=self.part)
        self.assertEqual(len(self.run_candidate(item)['findings']),1)
    def test_evidence_can_be_contained_in_longer_exact_primary(self):
        item=candidate(self.doc)
        item['evidence'][0]['quote']=self.part
        self.assertEqual(len(self.run_candidate(item)['findings']),1)
    def test_disjoint_spans_in_same_paragraph_do_not_associate(self):
        item=candidate(self.doc,quote=self.part)
        item['evidence'][0]['quote']='The evaluation uses only this local dataset.'
        self.assertEqual(self.run_candidate(item)['rejected_findings'][0]['code'],'primary_evidence_missing')
    def test_containment_never_licenses_invented_quote_text(self):
        item=candidate(self.doc,quote='invented prefix '+self.part)
        item['evidence'][0]['quote']=self.part
        self.assertEqual(self.run_candidate(item)['findings'],[])

if __name__=='__main__':unittest.main()
