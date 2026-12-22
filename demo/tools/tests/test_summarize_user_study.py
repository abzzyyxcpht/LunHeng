from __future__ import annotations

import unittest

from tools.summarize_user_study import summarize_feedback


class SummarizeUserStudyTests(unittest.TestCase):
    def test_consent_filter_and_hand_computed_metrics(self):
        rows = [
            {'participant_id': 'P01', 'consent': 'yes', 'duration_min': '20', 'assist_count': '1',
             'usefulness_1_5': '4', 'trust_q_correct': '5',
             **{f't{i}_done': '1' for i in range(1, 7)}},
            {'participant_id': 'P02', 'consent': 'yes', 'duration_min': '30', 'assist_count': '3',
             'usefulness_1_5': '2', 'trust_q_correct': '3',
             **{f't{i}_done': ('1' if i <= 3 else '0') for i in range(1, 7)}},
            {'participant_id': 'P03', 'consent': 'no', 'duration_min': '5', 'assist_count': '0',
             'usefulness_1_5': '5', 'trust_q_correct': '5',
             **{f't{i}_done': '1' for i in range(1, 7)}},
        ]
        out = summarize_feedback(rows)
        self.assertEqual(out['participants_n'], 2)
        self.assertEqual(out['task_completion_rate'], 0.75)
        self.assertEqual(out['median_duration_min'], 25.0)
        self.assertEqual(out['mean_usefulness_1_5'], 3.0)
        self.assertEqual(out['trust_calibration_rate'], 0.8)
        self.assertEqual(out['mean_assist_count'], 2.0)

    def test_personal_identifier_columns_rejected(self):
        rows = [{'participant_id': 'P01', 'consent': 'yes', 'name': '张三'}]
        with self.assertRaises(ValueError):
            summarize_feedback(rows)

    def test_empty_consented_sample_returns_zero_not_fake(self):
        out = summarize_feedback([])
        self.assertEqual(out['participants_n'], 0)
        self.assertIsNone(out['mean_usefulness_1_5'])



    def test_duplicate_ids_and_negative_assist_rejected(self):
        row = {'participant_id': 'P01', 'consent': 'yes', 'duration_min': '20', 'assist_count': '1',
               'usefulness_1_5': '4', 'trust_q_correct': '4',
               **{f't{i}_done': '1' for i in range(1, 7)}}
        with self.assertRaises(ValueError):
            summarize_feedback([row, dict(row)])
        bad = dict(row, participant_id='P02', assist_count='-1')
        with self.assertRaises(ValueError):
            summarize_feedback([row, bad])


if __name__ == '__main__':
    unittest.main()
