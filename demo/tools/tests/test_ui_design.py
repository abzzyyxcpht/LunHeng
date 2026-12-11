"""界面结构回归：禁止左侧色条，并保证主操作紧邻导入区。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / 'prototype/web'


class WorkbenchDesignTests(unittest.TestCase):
    def test_no_left_edge_stripe_is_used_for_selection_or_emphasis(self):
        offenders = []
        for name in ('style.css', 'workbench.css'):
            text = (WEB / name).read_text(encoding='utf-8')
            for match in re.finditer(r'(?:^|[;{]\s*)(border-(?:left|inline-start)(?:-color|-style|-width)?\s*:|box-shadow:[^;]*inset\s+[1-9][^;]*0\s+0)', text):
                line = text.count('\n', 0, match.start()) + 1
                offenders.append(f'{name}:{line}: {match.group(0).strip()}')
        self.assertEqual(offenders, [])

    def test_chinese_ui_does_not_synthesize_heavy_weights_or_negative_tracking(self):
        offenders = []
        for name in ('style.css', 'workbench.css'):
            text = (WEB / name).read_text(encoding='utf-8')
            patterns = (r'(?:font|font-weight)\s*:\s*(?:[^;{}]*?\s)?(?:650|700|800|900)\b',
                        r'letter-spacing\s*:\s*-')
            for pattern in patterns:
                for match in re.finditer(pattern, text):
                    line = text.count('\n', 0, match.start()) + 1
                    offenders.append(f'{name}:{line}: {match.group(0).strip()}')
        self.assertEqual(offenders, [])

    def test_interaction_layer_is_loaded_and_reduced_motion_safe(self):
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        css = (WEB / 'style.css').read_text(encoding='utf-8')
        script = (WEB / 'polish.js').read_text(encoding='utf-8')
        self.assertIn('src="polish.js"', html)
        self.assertIn('data-key="j"', html)
        self.assertIn('.ink-ripple', css)
        self.assertIn('prefers-reduced-motion: reduce', css)
        self.assertIn('aria-keyshortcuts', script)
        self.assertIn("'j', 'k', 'l', 'enter'", script)

    def test_root_launchers_exist_for_web_and_packaged_desktop(self):
        root = WEB.parents[2]
        web = root / '启动论衡网页版.bat'
        desktop = root / '启动论衡桌面版.bat'
        self.assertIn('demo\\quickstart.py', web.read_text(encoding='utf-8'))
        self.assertIn('LunHeng-Portable', desktop.read_text(encoding='utf-8'))

    def test_semantic_colour_alpha_derives_from_tokens(self):
        css = (WEB / 'style.css').read_text(encoding='utf-8')
        workbench = (WEB / 'workbench.css').read_text(encoding='utf-8')
        for token in ('--ink-rgb:', '--purple-rgb:', '--mark-rgb:', '--green-rgb:', '--quote-rule-rgb:'):
            self.assertIn(token, css)
        for stale in (r'rgba\(\s*31\s*,\s*27\s*,\s*22', r'rgba\(\s*168\s*,\s*50\s*,\s*26',
                      r'rgba\(\s*102\s*,\s*65\s*,\s*132', r'rgba\(\s*29\s*,\s*107\s*,\s*74',
                      r'rgba\(\s*184\s*,\s*144\s*,\s*90'):
            self.assertNotRegex(css + workbench, stale)

    def test_premium_neutral_palette_and_stable_command_bar(self):
        css = (WEB / 'editorial.css').read_text(encoding='utf-8')
        self.assertIn('--paper: #f5f4f1', css)
        self.assertIn('--ink-3: #686159', css)
        self.assertIn('white-space: nowrap', css)
        self.assertIn('dialog::backdrop', css)
        self.assertNotIn('transition-duration: .01ms', css)

    def test_primary_review_action_comes_before_the_manuscript_pane(self):
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertLess(html.index('id="import-status"'), html.index('class="action-bar"'))
        self.assertLess(html.index('class="action-bar"'), html.index('id="source-content"'))


if __name__ == '__main__':
    unittest.main()
