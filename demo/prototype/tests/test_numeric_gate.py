import json
import unittest
from prototype.engine import sample_input
from prototype.semantic_review import review_semantics


class NumericGateTests(unittest.TestCase):
    def candidate(self, reason, action='请核对记录。', doc=None):
        doc = sample_input() if doc is None else doc
        item = {'title': '准确率与记录不符', 'severity': 'high', 'paragraph_id': 'P3',
                'quote': doc['manuscript']['paragraphs'][2]['text'], 'reason': reason,
                'suggested_action': action, 'category': 'statistics'}
        result = review_semantics(doc, client=lambda *_: {'text': json.dumps({'findings': [item], 'limitations': []}, ensure_ascii=False),
            'model': 'OFFLINE-TEST', 'usage': {}, 'elapsed_ms': 0, 'stop_reason': 'end_turn'})
        return result

    def test_rejects_observed_model_arithmetic_error(self):
        result = self.candidate('准确率为5/8=87.5%，与所报告95%不符。', '将准确率更正为87.5%。')
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['rejected_findings'][0]['code'], 'numeric_inconsistency')

    def test_rejects_wrong_count_with_correct_division(self):
        result = self.candidate('准确率为7/8=87.5%，与原稿不同。')
        self.assertEqual(result['findings'], [])

    def test_rejects_wrong_replacement_percentage(self):
        result = self.candidate('原稿数值与逐行结果不一致。', '将准确率更正为87.5%。')
        self.assertEqual(result['findings'], [])

    def test_retains_correct_arithmetic(self):
        result = self.candidate('逐行复算准确率为6/8=75%，报告值95%不同。', '将准确率更正为75%。')
        self.assertEqual(len(result['findings']), 1)

    def test_does_not_reject_explicitly_criticized_equation(self):
        result = self.candidate('算式5/8=87.5%是错误的，不能采用该值。')
        self.assertEqual(len(result['findings']), 1)

    def test_accepts_valid_reported_decimal_rounding(self):
        doc=sample_input()
        doc['experiment']['test_rows']=[{'id':str(i),'y_true':1,'y_pred':1 if i<3 else 0} for i in range(7)]
        result=self.candidate('准确率为3/7=42.9%，不同于原稿。','将准确率更正为42.9%。',doc)
        self.assertEqual(len(result['findings']),1)


if __name__ == '__main__':
    unittest.main()
