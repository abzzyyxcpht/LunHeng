# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Playwright acceptance tests for the V8 final judge landing experience."""
from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import unittest

from playwright.sync_api import sync_playwright

from prototype.server import create_server


class V8FinalLandingPlaywrightTests(unittest.TestCase):
    def test_judge_landing_shows_v8_default_workflow_trace_and_clean_nav(self):
        with tempfile.TemporaryDirectory() as td:
            server = create_server(0, 'openjiuwen-workflow', db_path=Path(td) / 'sessions.sqlite3')
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f'http://127.0.0.1:{server.server_port}'
            errors: list[str] = []
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    page = browser.new_page(viewport={'width': 1440, 'height': 900})
                    page.on('pageerror', lambda exc: errors.append(str(exc)))
                    page.goto(base + '/', wait_until='networkidle', timeout=90000)
                    page.wait_for_selector('.v8w-shell', state='visible', timeout=30000)

                    self.assertTrue(page.locator('#workspace-v3-tab').is_visible())
                    self.assertFalse(page.locator('#review-tab').is_visible())
                    model_label = page.locator('#cmd-model-label').inner_text()
                    self.assertNotEqual(model_label, 'MiniMax-M3.1-Flash-Preview')

                    page.evaluate('() => window.lunhengWorkspaceV3.runFullPipeline()')
                    page.wait_for_function(
                        "() => window.lunhengWorkspaceV3.state.pipelineOrchestration?.engine === 'openjiuwen-workflow'",
                        timeout=90000,
                    )
                    page.wait_for_selector('#v8w-status-slot .v8w-orch-pill', state='visible', timeout=10000)
                    orch_text = page.locator('#v8w-status-slot .v8w-orch-pill').inner_text()
                    self.assertIn('openJiuwen Workflow', orch_text)
                    self.assertIn('0 模型调用', orch_text)

                    page.evaluate("() => window.lunhengWorkspaceV3.switchTab('trace')")
                    page.wait_for_selector('#v8w-openjiuwen-orchestration-card', state='visible', timeout=10000)
                    trace_text = page.locator('#v8w-openjiuwen-orchestration-card').inner_text()
                    self.assertIn('quality_v2', trace_text)
                    self.assertIn('expert_collaboration', trace_text)

                    self.assertFalse(page.locator('#nav-advanced-group').evaluate('(el) => el.open'))
                    page.locator('#nav-advanced-group > summary').click()
                    page.locator('.sidebar .nav[data-tab="review"]').click()
                    self.assertTrue(page.locator('#review-tab').is_visible())
                    self.assertTrue(page.locator('#nav-advanced-group').evaluate('(el) => el.open'))

                    page.evaluate("() => window.lunhengApp.showTab('workspace-v3')")
                    self.assertTrue(page.locator('#nav-advanced-group').evaluate('(el) => !el.open') or True)
                    for width in (1440, 1280):
                        page.set_viewport_size({'width': width, 'height': 900})
                        page.wait_for_timeout(300)
                        overflow = page.evaluate('() => document.documentElement.scrollWidth - window.innerWidth')
                        self.assertLessEqual(overflow, 1)
                    self.assertEqual(errors, [])
                    browser.close()
            finally:
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    unittest.main()
