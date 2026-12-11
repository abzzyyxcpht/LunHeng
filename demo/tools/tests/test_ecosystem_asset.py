"""Agentic Hub 候选资产须在独立消费目录真实运行 CLI 与 MCP。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class EcosystemAssetTests(unittest.TestCase):
    def test_asset_runs_cli_and_two_mcp_paths_without_desktop_or_model(self):
        root = Path(__file__).resolve().parents[2]
        script = root / 'ecosystem/research-source-audit/scripts/verify_asset.py'
        with tempfile.TemporaryDirectory(prefix='lunheng-asset-consumer-', ignore_cleanup_errors=True) as folder:
            report = Path(folder) / 'verification.json'
            result = subprocess.run(
                [sys.executable, '-B', '-X', 'utf8', str(script), '--repo', str(root), '--output', str(report)],
                cwd=folder, capture_output=True, timeout=180,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
            evidence = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(evidence['provider_calls'], 0)
            self.assertEqual(evidence['cli']['closed'], 1)
            self.assertEqual(evidence['cli']['verified'], True)
            self.assertEqual(evidence['fastmcp']['matches_direct'], True)
            self.assertEqual(evidence['native_mcp']['matches_direct'], True)
            self.assertEqual(evidence['fastmcp']['survives_invalid_input'], True)
            self.assertEqual(evidence['native_mcp']['survives_invalid_input'], True)


if __name__ == '__main__':
    unittest.main()
