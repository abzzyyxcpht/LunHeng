import asyncio
import contextlib
import io
import unittest
from prototype.engine import sample_input


class PrivacyTests(unittest.TestCase):
    def test_rule_sdk_does_not_log_manuscript_payload(self):
        from prototype.jiuwen_adapter import run_review
        from openjiuwen.core.common.logging.log_config import get_log_config_snapshot
        doc = sample_input()
        marker = 'PRIVATE_MANUSCRIPT_TEST_MARKER_329314'
        doc['manuscript']['paragraphs'][0]['text'] = marker
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture), contextlib.redirect_stderr(capture):
            result = asyncio.run(run_review(doc))
        self.assertNotIn(marker, capture.getvalue())
        self.assertEqual(result['input_snapshot']['manuscript']['paragraphs'][0]['text'], marker)
        config = get_log_config_snapshot()
        self.assertEqual(config['output'], [])
        self.assertGreater(config['level'], 50)


if __name__ == '__main__':
    unittest.main()
