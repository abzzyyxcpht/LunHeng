import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

from prototype.engine import sample_input, review, digest


def fixture():
    doc=sample_input()
    paragraph=doc['manuscript']['paragraphs'][0]
    quote=paragraph['text'][:20]
    anchor={'kind':'paragraph','ref':paragraph['id'],'paragraph_id':paragraph['id'],
            'content_hash':hashlib.sha256(paragraph['text'].encode()).hexdigest(),
            'quote_hash':hashlib.sha256(quote.encode()).hexdigest()}
    candidate={'id':'semantic.test','paragraph_id':paragraph['id'],'quote':quote,
               'source_anchor':anchor,'anchors':[anchor],
               'evidence':[{'paragraph_id':paragraph['id'],'quote':quote,'role':'claim','source_anchor':anchor}],
               'basis':'material_gap','title':'需要作者核对','reason':'合成测试意见','suggested_action':'核对材料'}
    result={'input_hash':digest(doc),'reference_checks_hash':digest([]),'findings':[candidate]}
    return doc,result


class TriageTests(unittest.TestCase):
    def setUp(self):
        try:
            from prototype.triage import append_decision, validate_triage, validate_semantic_binding
        except ImportError:
            self.fail('V3 triage API is not implemented')
        self.append=append_decision
        self.validate=validate_triage
        self.binding=validate_semantic_binding
        self.doc,self.result=fixture()

    def decide(self, events=None, action='accept', note='已核对原文，需要修订。'):
        return self.append(self.doc,self.result,[],events or [],'semantic.test',action,note)

    def test_append_preserves_candidates_and_rule_result(self):
        before=copy.deepcopy(self.result)
        rules=review(self.doc)
        events=self.decide()
        self.assertEqual(self.result,before)
        self.assertEqual(events[0]['input_hash'],digest(self.doc))
        self.assertEqual(events[0]['candidate_hash'],digest(before['findings'][0]))
        self.assertEqual(events[0]['semantic_hash'],digest(before))
        self.assertEqual(events[0]['sequence'],1)
        self.assertEqual(rules['findings'],review(self.doc)['findings'])
        self.validate(self.doc,self.result,[],events)

    def test_accept_defer_reject_chain_keeps_all_events(self):
        first=self.decide()
        second=self.decide(first,'defer','需要核对其他段落。')
        third=self.decide(second,'reject','已在方法中说明，无需修改。')
        self.assertEqual([x['action'] for x in third],['accept','defer','reject'])
        self.assertEqual(third[1]['previous_hash'],third[0]['hash'])
        self.assertEqual(third[2]['previous_hash'],third[1]['hash'])
        self.assertEqual(len(first),1)
        self.validate(self.doc,self.result,[],third)

    def test_invalid_action_note_or_candidate_is_rejected(self):
        for action,note in [('resolve','说明'),('accept',' '),('defer','x'*1001),('reject',None)]:
            with self.subTest(action=action,note=note),self.assertRaises(ValueError):
                self.decide(action=action,note=note)
        with self.assertRaises(ValueError):
            self.append(self.doc,self.result,[],[],'missing','accept','说明')

    def test_tampered_reordered_or_replayed_events_rejected(self):
        events=self.decide(self.decide(),'defer','需要进一步核对。')
        damaged=copy.deepcopy(events); damaged[0]['note']='篡改'
        for value in (damaged,list(reversed(events)),events+[events[0]]):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.validate(self.doc,self.result,[],value)

    def test_document_reference_and_candidate_changes_invalidate(self):
        events=self.decide()
        doc=copy.deepcopy(self.doc);doc['manuscript']['title']='new'
        with self.assertRaises(ValueError):self.validate(doc,self.result,[],events)
        with self.assertRaises(ValueError):self.validate(self.doc,self.result,[{'status':'changed'}],events)
        changed=copy.deepcopy(self.result);changed['findings'][0]['reason']='Different reason'
        with self.assertRaises(ValueError):self.validate(self.doc,changed,[],events)

    def test_secondary_evidence_tamper_is_rejected(self):
        changed=copy.deepcopy(self.result)
        changed['findings'][0]['evidence'].append({'paragraph_id':'missing','quote':'invented quotation','role':'context','source_anchor':{}})
        with self.assertRaises(ValueError):self.binding(self.doc,changed,[])

    def test_mismatched_anchor_array_is_rejected(self):
        changed=copy.deepcopy(self.result);changed['findings'][0]['anchors'][0]['quote_hash']='0'*64
        with self.assertRaises(ValueError):self.binding(self.doc,changed,[])

    def test_withheld_finding_cannot_be_accepted(self):
        self.result['withheld_findings']=self.result.pop('findings')
        self.result['findings']=[]
        with self.assertRaises(ValueError):self.decide()

    def test_all_evidence_groups_are_checked(self):
        for group in ('generated_findings','withheld_findings'):
            changed=copy.deepcopy(self.result)
            changed[group]=copy.deepcopy(changed['findings'])
            changed[group][0]['quote']='not in original paragraph'
            with self.subTest(group=group),self.assertRaises(ValueError):self.binding(self.doc,changed,[])

    def test_nonempty_triage_requires_semantic_result(self):
        with self.assertRaises(ValueError):self.validate(self.doc,None,[],self.decide())
        self.validate(self.doc,None,[],[])

    def test_unknown_event_fields_and_nonfinite_values_rejected(self):
        events=self.decide();events[0]['extra']='disallowed'
        with self.assertRaises(ValueError):self.validate(self.doc,self.result,[],events)
        changed=copy.deepcopy(self.result);changed['findings'][0]['confidence']=float('nan')
        with self.assertRaises(ValueError):self.decide_with_result(changed)

    def decide_with_result(self,result):
        return self.append(self.doc,result,[],[],'semantic.test','accept','说明')

    def test_session_round_trip_includes_triage(self):
        from prototype.session_store import SessionStore
        with tempfile.TemporaryDirectory() as folder:
            store=SessionStore(Path(folder)/'sessions.db')
            events=self.decide()
            sid=store.save({'review':review(self.doc),'semantic':self.result,'triage':events})
            self.assertEqual(store.get(sid)['triage'],events)

    def test_session_rejects_changed_triage_even_with_valid_rule_review(self):
        from prototype.session_store import SessionStore
        with tempfile.TemporaryDirectory() as folder:
            store=SessionStore(Path(folder)/'sessions.db')
            events=self.decide();events[0]['candidate_hash']='0'*64
            with self.assertRaises(ValueError):store.save({'review':review(self.doc),'semantic':self.result,'triage':events})

if __name__=='__main__':unittest.main()
