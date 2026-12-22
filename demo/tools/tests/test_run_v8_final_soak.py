from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

from tools.run_v8_final_soak import run_soak

DEMO_ROOT = Path(__file__).resolve().parents[2]


class RunV8FinalSoakTests(unittest.TestCase):
    def test_short_real_soak_runs_clean_and_releases_port(self):
        with tempfile.TemporaryDirectory() as td:
            rep = run_soak(
                python_exe=Path(sys.executable),
                source_dir=DEMO_ROOT,
                db_dir=Path(td),
                duration_s=2.0,
                engine='offline-rules',
                workers=2,
                interval_s=0.0, pipeline_every=0,
            )
            self.assertGreaterEqual(rep['duration_actual_s'], 2.0)
            self.assertGreaterEqual(rep['requests_total'], 3)
            self.assertEqual(rep['errors_count'], 0)
            self.assertTrue(rep['port_released_after_stop'])
            self.assertTrue(rep['passed'])
            if sys.platform == 'win32':
                self.assertIsNotNone(rep['memory_and_handles']['rss_start_mb'])
                self.assertGreater(rep['memory_and_handles']['rss_end_mb'], 0)



    def test_cli_parser_defaults_are_defined(self):
        from tools.run_v8_final_soak import build_arg_parser, DEMO_ROOT as MOD_DEMO
        args = build_arg_parser().parse_args([])
        self.assertEqual(Path(args.source_dir), MOD_DEMO)
        self.assertGreaterEqual(args.duration_s, 1800)

    def test_openjiuwen_workflow_soak_covers_v8_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            rep = run_soak(
                python_exe=Path(sys.executable), source_dir=DEMO_ROOT, db_dir=Path(td),
                duration_s=8.0, engine='openjiuwen-workflow', workers=2,
                interval_s=0.05, pipeline_every=6,
            )
            self.assertTrue(rep['passed'], rep.get('errors_sample'))
            self.assertGreaterEqual(rep['v8_pipeline_calls'], 1)
            self.assertEqual(rep['v8_pipeline_ok'], rep['v8_pipeline_calls'])
            self.assertEqual(rep['errors_total'], 0)


if __name__ == '__main__':
    unittest.main()
