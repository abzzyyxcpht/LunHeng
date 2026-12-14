"""V5 Modern Design System & Reader Pro regression tests."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / 'prototype' / 'web'
V5_CSS = WEB / 'v5_modern.css'
V5_JS = WEB / 'v5_reader_pro.js'


def _relative_luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return sum(a * b for a, b in zip(linear, (0.2126, 0.7152, 0.0722)))


def _contrast_ratio(fg: str, bg: str) -> float:
    lo, hi = sorted((_relative_luminance(fg), _relative_luminance(bg)))
    return (hi + 0.05) / (lo + 0.05)


def _strip_comments(css: str) -> str:
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def _extract_root_blocks(css: str):
    clean = _strip_comments(css)
    light_match = re.search(r':root\s*\{([^}]*)\}', clean)
    dark_match = re.search(r':root\[data-theme="dark"\]\s*\{([^}]*)\}', clean)
    return light_match, dark_match, clean


class V5DesignSystemTests(unittest.TestCase):
    def test_v5_files_exist(self):
        self.assertTrue(V5_CSS.is_file(), 'Missing v5_modern.css')
        self.assertTrue(V5_JS.is_file(), 'Missing v5_reader_pro.js')

    def test_zero_left_edge_stripes_in_v5_modern_css(self):
        css = V5_CSS.read_text(encoding='utf-8')
        self.assertNotRegex(
            css,
            r'border-(?:left|inline-start)(?:-color|-style|-width)?\s*:',
            'v5_modern.css must not use border-left or border-inline-start',
        )
        self.assertNotRegex(
            css,
            r'box-shadow\s*:[^;]*inset\s+[1-9][^;]*0\s+0',
            'v5_modern.css must not simulate left-edge stripes via inset box-shadow',
        )

    def test_zero_heavy_weights_or_negative_tracking_in_v5_modern_css(self):
        css = _strip_comments(V5_CSS.read_text(encoding='utf-8'))
        self.assertNotRegex(
            css,
            r'(?:font|font-weight)\s*:\s*(?:[^;{}]*?\s)?(?:650|700|800|900|bold|bolder)\b',
            'v5_modern.css must not use font-weight > 600',
        )
        self.assertNotRegex(
            css,
            r'letter-spacing\s*:\s*-',
            'v5_modern.css must not use negative letter-spacing',
        )

    def test_hex_colors_only_in_root_token_blocks(self):
        css = V5_CSS.read_text(encoding='utf-8')
        light_match, dark_match, clean = _extract_root_blocks(css)
        self.assertIsNotNone(light_match, 'v5_modern.css must define :root tokens')
        self.assertIsNotNone(dark_match, 'v5_modern.css must define :root[data-theme="dark"] tokens')

        # Strip :root and :root[data-theme="dark"] blocks; component rules must contain zero hex literals
        component_css = re.sub(r':root(?:\[data-theme="dark"\])?\s*\{[^}]*\}', '', clean)
        hex_matches = re.findall(r'#[0-9a-fA-F]{3,8}\b', component_css)
        self.assertEqual(
            hex_matches,
            [],
            f'Component rules in v5_modern.css must not hardcode hex colors: {hex_matches}',
        )

    def test_wcag_aa_contrast_for_all_light_and_dark_token_overrides(self):
        css = V5_CSS.read_text(encoding='utf-8')
        light_match, dark_match, _ = _extract_root_blocks(css)
        self.assertIsNotNone(light_match)
        self.assertIsNotNone(dark_match)

        pairs = [
            ('text', 'canvas'),
            ('text', 'surface'),
            ('text', 'surface-subtle'),
            ('text-secondary', 'canvas'),
            ('text-secondary', 'surface'),
            ('text-secondary', 'surface-subtle'),
            ('text-muted', 'canvas'),
            ('text-muted', 'surface'),
            ('text-muted', 'surface-subtle'),
            ('accent', 'accent-soft'),
            ('accent', 'surface'),
            ('on-accent', 'accent'),
            ('on-accent', 'accent-hover'),
            ('agent', 'agent-soft'),
            ('danger', 'danger-soft'),
            ('warning', 'warning-soft'),
            ('success', 'success-soft'),
            ('info', 'info-soft'),
            ('toast-text', 'toast-bg'),
            ('v5-search-fg', 'v5-search-bg'),
            ('v5-search-active-fg', 'v5-search-active-bg'),
        ]

        for scheme_name, match in (('light', light_match), ('dark', dark_match)):
            values = dict(re.findall(r'--([\w-]+)\s*:\s*(#[\da-fA-F]{6})\s*;', match.group(1)))
            for fg, bg in pairs:
                self.assertIn(fg, values, f'Missing --{fg} in {scheme_name} scheme')
                self.assertIn(bg, values, f'Missing --{bg} in {scheme_name} scheme')
                ratio = _contrast_ratio(values[fg], values[bg])
                self.assertGreaterEqual(
                    ratio,
                    4.5,
                    f'{scheme_name}: --{fg} ({values[fg]}) on --{bg} ({values[bg]}) has contrast {ratio:.2f} < 4.5',
                )

    def test_no_yellow_or_parchment_canvas_and_surface_tokens(self):
        css = V5_CSS.read_text(encoding='utf-8')
        light_match, dark_match, _ = _extract_root_blocks(css)
        self.assertIsNotNone(light_match)
        self.assertIsNotNone(dark_match)

        banned = {'#fef7e0', '#f5eedc', '#fffbeb', '#fef3c7', '#fdf6b2', '#f5f0e1', '#f4ecd8'}
        for scheme_name, match in (('light', light_match), ('dark', dark_match)):
            values = dict(re.findall(r'--([\w-]+)\s*:\s*(#[\da-fA-F]{6})\s*;', match.group(1)))
            for key, hex_val in values.items():
                self.assertNotIn(
                    hex_val.lower(),
                    banned,
                    f'{scheme_name}: --{key} uses banned yellow/parchment value {hex_val}',
                )

            # Canvas, surface, and surface-subtle must stay cool neutral (blue channel >= red channel)
            for key in ('canvas', 'surface', 'surface-subtle'):
                hx = values[key]
                r, g, b = (int(hx[i:i + 2], 16) for i in (1, 3, 5))
                self.assertGreaterEqual(
                    b,
                    r,
                    f'{scheme_name}: --{key} ({hx}) is warm/yellowish (R={r}, G={g}, B={b})',
                )

            # Warning-soft must remain ultra-restrained (low RGB spread, no bright yellow)
            ws = values['warning-soft']
            r, g, b = (int(ws[i:i + 2], 16) for i in (1, 3, 5))
            self.assertLessEqual(
                max(r, g, b) - min(r, g, b),
                16,
                f'{scheme_name}: --warning-soft ({ws}) is too saturated/yellow',
            )

    def test_modern_geometry_and_responsive_safety_in_v5_modern_css(self):
        css = _strip_comments(V5_CSS.read_text(encoding='utf-8'))
        self.assertIn('--radius-s: 6px;', css)
        self.assertIn('--radius-m: 8px;', css)
        self.assertIn('--radius-l: 12px;', css)
        self.assertNotIn('999px', css, 'v5_modern.css should de-bloat 999px pill overuse')
        self.assertNotIn('transition-duration: .01ms', css)
        self.assertIn('prefers-reduced-motion: reduce', css)
        self.assertIn('overflow-x: clip', css)
        self.assertIn('mark.v5-search-hit', css)
        self.assertIn('.v5-toc-drawer', css)
        self.assertIn('.v5-cite-copy-btn', css)

    def test_v5_reader_pro_js_syntax_and_api_contract(self):
        js = V5_JS.read_text(encoding='utf-8')
        for required in (
            'window.lunhengReaderPro',
            'search',
            'nextHit',
            'prevHit',
            'toggleToc',
            'refresh',
            'v5-reader-search',
            'v5-reader-toc',
            'v5-search-hit',
            'is-current',
            '目录大纲',
            '引用坐标',
            'open-judge-tour',
            'open-rebuttal-studio',
            'open-patch-workbench',
            'stroke="currentColor"',
            '评委导览',
            '审稿回复信',
            '沙盒试修',
        ):
            self.assertIn(required, js, f'v5_reader_pro.js missing expected contract token: {required}')

        node = shutil.which('node')
        if node:
            proc = subprocess.run(
                [node, '--check', str(V5_JS)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f'node --check failed for v5_reader_pro.js:\n{proc.stderr}',
            )


if __name__ == '__main__':
    unittest.main()
