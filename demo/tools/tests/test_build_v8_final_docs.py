from __future__ import annotations

import json
from pathlib import Path
import unittest

from tools.build_v8_final_docs import build_markdown_bundle
from tools.verify_v8_final_submission import FORBIDDEN_SUBSTRINGS

DEMO_ROOT = Path(__file__).resolve().parents[2]


class BuildV8FinalDocsTests(unittest.TestCase):
    def test_bundle_has_no_stale_tokens_and_uses_real_snapshot_links(self):
        snap = json.loads((DEMO_ROOT / 'evidence/ecosystem/v8_final_ecosystem_snapshot.json').read_text(encoding='utf-8'))
        release_info = {
            'portable_name': 'LunHeng-v8.0.0-Windows-x64-Portable.zip',
            'portable_bytes': 210123456,
            'portable_sha256': 'a' * 64,
            'installer_name': 'LunHeng-v8.0.0-Windows-x64-Setup.exe',
            'installer_bytes': 190123456,
            'installer_sha256': 'b' * 64,
        }
        bundle = build_markdown_bundle(snapshot=snap, release_info=release_info, metrics={'live_smoke': {'elapsed_ms': 321.5}})
        expected = {
            'README.md', 'docs/architecture.md', 'docs/technical_solution.md',
            'docs/deployment.md', 'ecosystem/ecosystem_report.md',
        }
        self.assertEqual(set(bundle), expected)
        for name, text in bundle.items():
            for bad in FORBIDDEN_SUBSTRINGS:
                self.assertNotIn(bad, text, f'{name} contains {bad}')
            self.assertIn('8.0.0', text)
        self.assertIn('--engine openjiuwen-workflow', bundle['docs/deployment.md'])
        self.assertIn('--engine openjiuwen-workflow', bundle['README.md'])
        self.assertIn('LunHeng-v8.0.0-Windows-x64-Portable.zip', bundle['README.md'])
        self.assertIn('已合并', bundle['ecosystem/ecosystem_report.md'])
        self.assertIn('正式上架', bundle['ecosystem/ecosystem_report.md'])
        for row in snap['hub_assets']:
            self.assertIn(row['url'], bundle['ecosystem/ecosystem_report.md'])
            self.assertIn(row['url'], bundle['README.md'])


if __name__ == '__main__':
    unittest.main()
