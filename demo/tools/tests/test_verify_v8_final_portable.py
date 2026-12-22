from __future__ import annotations

import unittest

from tools.verify_v8_final_portable import evaluate_portable_results


def _good():
    return {
        'mcp_module_import_ok': True, 'mcp_tool_count': 6, 'mcp_build_server_ok': True, 'mcp_cli_check_ok': True,
        'model_resilience_get_s': 1.2, 'model_resilience_receipt_available': True,
        'model_resilience_heavy_rail_loaded': False,
        'workswarm_runtime_available': True, 'workswarm_flow_verified': True,
        'http_health_ok': True, 'http_health_mode': 'openjiuwen-workflow', 'http_root_html_ok': True,
        'http_review_workflow_ok': True, 'http_pipeline_workflow_ok': True,
        'program_dir_sqlite_count_after': 0, 'program_dir_sqlite_unchanged': True, 'mcp_stdio_call_ok': True, 'port_released_after_stop': True,
    }


class PortableEvaluatorTests(unittest.TestCase):
    def test_good_bundle_passes(self):
        self.assertTrue(evaluate_portable_results(_good())['passed'])

    def test_each_p2_and_core_http_failure_fails(self):
        for key, val in [
            ('mcp_module_import_ok', False), ('mcp_build_server_ok', False), ('mcp_cli_check_ok', False),
            ('model_resilience_get_s', 30.0), ('model_resilience_receipt_available', False),
            ('model_resilience_heavy_rail_loaded', True),
            ('workswarm_runtime_available', False), ('workswarm_flow_verified', False),
            ('http_pipeline_workflow_ok', False), ('http_review_workflow_ok', False),
            ('program_dir_sqlite_count_after', 1), ('program_dir_sqlite_unchanged', False), ('mcp_stdio_call_ok', False), ('port_released_after_stop', False),
        ]:
            bad = _good()
            bad[key] = val
            self.assertFalse(evaluate_portable_results(bad)['passed'], f'{key}={val} should fail')



    def test_broken_zip_failure_cleans_extract_root(self):
        import tempfile, zipfile
        from pathlib import Path
        from tools.verify_v8_final_portable import verify_portable_zip
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / 'broken.zip'
            with zipfile.ZipFile(zpath, 'w') as z:
                z.writestr('placeholder.txt', 'not a portable runtime')
            ext = Path(td) / 'extract_target'
            try:
                verify_portable_zip(zpath, ext)
            except Exception:
                pass
            self.assertFalse(ext.exists())


if __name__ == '__main__':
    unittest.main()
