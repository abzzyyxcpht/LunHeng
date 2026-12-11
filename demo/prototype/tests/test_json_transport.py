import json
import unittest
from prototype.engine import sample_input,review,verify_review
from prototype.computed_facts import compute_facts,validate_computed_facts

def browser_roundtrip(value):
    def parse_number(text):
        number=float(text)
        return int(number) if number.is_integer() else number
    return json.loads(json.dumps(value,ensure_ascii=False),parse_float=parse_number)

class JsonTransportTests(unittest.TestCase):
    def doc(self):
        doc=sample_input()
        doc['experiment']['test_rows']=[{'id':'x1','y_true':0,'y_pred':0},{'id':'x2','y_true':1,'y_pred':1}]
        return doc
    def test_integral_computed_numbers_keep_hash_across_browser_json(self):
        doc=self.doc();facts=compute_facts(doc)
        transported=browser_roundtrip(facts)
        self.assertEqual(validate_computed_facts(doc,transported),facts)
    def test_integral_accuracy_evidence_keeps_rule_integrity_after_transport(self):
        checked=browser_roundtrip(review(self.doc()))
        self.assertTrue(verify_review(checked))
    def test_boolean_substitution_remains_invalid(self):
        doc=self.doc();facts=browser_roundtrip(compute_facts(doc))
        facts['facts'][0]['correct_count']=True
        with self.assertRaises(ValueError):validate_computed_facts(doc,facts)

if __name__=='__main__':unittest.main()
