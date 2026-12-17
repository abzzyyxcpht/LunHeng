# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive unit & integration test suite for V8 Multimodal Figure Engine V2."""
from __future__ import annotations

import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest
import zlib

DEMO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype import multimodal_figure_v2 as v2
from tools.generate_v8_multimodal_fixtures import encode_rgb_png

V8_FIG_DIR = DEMO_ROOT / 'prototype' / 'data' / 'v8_figures'
V8_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_multimodal_v2_cases.json'
V8_RECEIPT_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_multimodal_v2_receipt.json'


def _make_png_bomb_header(width: int = 10000, height: int = 10000) -> bytes:
    sig = b'\x89PNG\r\n\x1a\n'
    ihdr_data = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b'IHDR' + ihdr_data) & 0xFFFFFFFF
    ihdr = struct.pack('>I', len(ihdr_data)) + b'IHDR' + ihdr_data + struct.pack('>I', ihdr_crc)
    iend_crc = zlib.crc32(b'IEND') & 0xFFFFFFFF
    iend = struct.pack('>I', 0) + b'IEND' + struct.pack('>I', iend_crc)
    return sig + ihdr + iend


def _make_minimal_jpeg(width: int, height: int, *, progressive: bool = False) -> bytes:
    """Create a valid minimal JPEG byte stream with JFIF + DQT + SOF0/SOF2 + EOI."""
    soi = b'\xff\xd8'
    jfif_payload = b'JFIF\x00\x01\x01\x01\x00\x96\x00\x96\x00\x00'
    app0 = b'\xff\xe0' + struct.pack('>H', len(jfif_payload) + 2) + jfif_payload
    dqt_payload = bytes([0]) + bytes([16] * 64)
    dqt = b'\xff\xdb' + struct.pack('>H', len(dqt_payload) + 2) + dqt_payload
    sof_marker = b'\xff\xc2' if progressive else b'\xff\xc0'
    sof_payload = struct.pack('>BHHB', 8, height, width, 3) + b'\x01\x11\x00\x02\x11\x00\x03\x11\x00'
    sof = sof_marker + struct.pack('>H', len(sof_payload) + 2) + sof_payload
    eoi = b'\xff\xd9'
    return soi + app0 + dqt + sof + eoi


class TestV8MultimodalFigureV2(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Schema & Policy Constants
    # ------------------------------------------------------------------
    def test_schema_and_constants(self) -> None:
        self.assertEqual(v2.SCHEMA_V2, 'lunheng.multimodal-figures.v8')
        self.assertEqual(v2.BENCHMARK_V2_SCHEMA, 'lunheng.multimodal-benchmark.v8')
        self.assertEqual(len(v2.CHART_TYPES_V2), 11)
        self.assertEqual(
            set(v2.CHART_TYPES_V2),
            {
                'bar_chart',
                'line_chart',
                'scatter_plot',
                'boxplot',
                'heatmap',
                'forest_plot',
                'kaplan_meier_curve',
                'multi_panel',
                'microscopy_image',
                'dual_axis_chart',
                'unreadable_or_low_res',
            },
        )
        self.assertEqual(
            v2.NUMERIC_PROVENANCE_TIERS,
            (
                'pdf_embedded_vector',
                'structured_extractable',
                'ocr_extracted',
                'pixel_estimated',
                'model_inferred',
            ),
        )
        self.assertEqual(
            set(v2.CONFLICT_CLASSES_V2),
            {
                'numeric_conflict',
                'unit_mismatch',
                'sample_size_mismatch',
                'trend_mismatch',
                'significance_mismatch',
                'figure_target_mismatch',
            },
        )

    # ------------------------------------------------------------------
    # 2. Cold Import (<50ms / lightweight) & Portable Zero-Dep Isolation
    # ------------------------------------------------------------------
    def test_cold_import_and_portable_png_zero_pil_numpy_under_50ms(self) -> None:
        png_path = str(V8_FIG_DIR / 'fig_v8_portable_bar.png')
        script = (
            'import json, sys, time\n'
            't0 = time.perf_counter()\n'
            'import prototype.multimodal_figure_v2 as m\n'
            't_imp = (time.perf_counter() - t0) * 1000.0\n'
            f'raw = open({png_path!r}, "rb").read()\n'
            't1 = time.perf_counter()\n'
            'res = m.analyze_raster_portable_stdlib(raw, axis_hints={"y_range": [0, 100], "y_unit": "%", "x_ticks": ["M1", "M2", "M3", "M4"]})\n'
            't_run = (time.perf_counter() - t1) * 1000.0\n'
            'print(json.dumps({\n'
            '  "import_ms": round(t_imp, 2),\n'
            '  "run_ms": round(t_run, 2),\n'
            '  "pil_loaded": "PIL" in sys.modules,\n'
            '  "numpy_loaded": "numpy" in sys.modules,\n'
            '  "pypdf_loaded": "pypdf" in sys.modules,\n'
            '  "runtime_mode": res["runtime_mode"],\n'
            '  "chart_type": res["chart_type"],\n'
            '  "values": [p["estimated_value"] for p in res["data_points"]],\n'
            '}))\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(DEMO_ROOT),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertFalse(payload['pil_loaded'])
        self.assertFalse(payload['numpy_loaded'])
        self.assertFalse(payload['pypdf_loaded'])
        self.assertEqual(payload['runtime_mode'], 'portable_stdlib_lightweight')
        self.assertEqual(payload['chart_type'], 'bar_chart')
        self.assertLess(payload['import_ms'], 50.0, f"Cold import too slow: {payload['import_ms']}ms")
        self.assertLess(payload['run_ms'], 50.0, f"Portable PNG run too slow: {payload['run_ms']}ms")
        for pred, gt in zip(payload['values'], [35.0, 58.0, 74.0, 91.0]):
            self.assertLess(abs(pred - gt), 1.5)

    # ------------------------------------------------------------------
    # 3. All 11 Chart Types Structural Understanding
    # ------------------------------------------------------------------
    def test_all_11_chart_types_structural_understanding(self) -> None:
        observed_types: set[str] = set()

        # 1. boxplot
        bx = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_boxplot.svg', force_portable_stdlib=True)
        self.assertEqual(bx['chart_type'], 'boxplot')
        self.assertEqual(bx['recognition_status'], 'reliable')
        self.assertEqual(bx['y_axis']['unit'], 'ng/mL')
        self.assertEqual(len(bx['data_points']), 3)
        self.assertEqual(len(bx['error_bars_or_ci']), 3)
        self.assertEqual(bx['error_bars_or_ci'][0]['kind'], 'iqr_whisker')
        med_by_grp = {p['x_label']: p['estimated_value'] for p in bx['data_points']}
        self.assertAlmostEqual(med_by_grp['Placebo'], 34.0, delta=0.5)
        self.assertAlmostEqual(med_by_grp['High-Dose'], 76.0, delta=0.5)
        self.assertTrue(any(m['significance'] == 'significant' for m in bx['significance_markers']))
        observed_types.add(bx['chart_type'])

        # 2. forest_plot
        fp = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_forest_plot.svg', force_portable_stdlib=True)
        self.assertEqual(fp['chart_type'], 'forest_plot')
        self.assertEqual(fp['recognition_status'], 'reliable')
        self.assertEqual(fp['x_scale'], 'log2')
        self.assertEqual(fp['null_value'], 1.0)
        ci_by_study = {e['label']: e for e in fp['error_bars_or_ci']}
        self.assertIn('Overall', ci_by_study)
        self.assertTrue(ci_by_study['Overall']['crosses_null'])
        self.assertFalse(ci_by_study['Chen 2023']['crosses_null'])
        self.assertAlmostEqual(ci_by_study['Chen 2023']['center'], 0.64, delta=0.03)
        self.assertAlmostEqual(ci_by_study['Overall']['center'], 0.91, delta=0.03)
        observed_types.add(fp['chart_type'])

        # 3. kaplan_meier_curve
        km = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_kaplan_meier.svg', force_portable_stdlib=True)
        self.assertEqual(km['chart_type'], 'kaplan_meier_curve')
        self.assertEqual(km['recognition_status'], 'reliable')
        self.assertGreaterEqual(km.get('censoring_ticks_count', 0), 4)
        arm_rank = km['trend_summary']['arm_ranking_high_to_low']
        self.assertEqual(arm_rank[0]['series'], 'Standard Care')
        self.assertEqual(arm_rank[1]['series'], 'Experimental Arm')
        risk_total = next((s for s in km['sample_sizes'] if s['source'] == 'km_risk_table_sum'), None)
        self.assertIsNotNone(risk_total)
        self.assertEqual(risk_total['n'], 120)
        observed_types.add(km['chart_type'])

        # 4. dual_axis_chart
        da = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_dual_axis.svg', force_portable_stdlib=True)
        self.assertEqual(da['chart_type'], 'dual_axis_chart')
        self.assertEqual(da['y_axis']['unit'], 'ms')
        self.assertIsNotNone(da['y2_axis'])
        self.assertEqual(da['y2_axis']['unit'], 'req/s')
        y1_pts = {p['x_label']: p['estimated_value'] for p in da['data_points'] if p['y_axis_role'] == 'y1'}
        y2_pts = {p['x_label']: p['estimated_value'] for p in da['data_points'] if p['y_axis_role'] == 'y2'}
        self.assertAlmostEqual(y1_pts['16'], 180.0, delta=0.5)
        self.assertAlmostEqual(y2_pts['16'], 920.0, delta=1.5)
        observed_types.add(da['chart_type'])

        # 5. bar_chart
        sb = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_sig_bar.svg', force_portable_stdlib=True)
        self.assertEqual(sb['chart_type'], 'bar_chart')
        self.assertEqual(sb['y_axis']['unit'], '%')
        self.assertEqual(len(sb['error_bars_or_ci']), 3)
        self.assertTrue(any(m['significance'] == 'not_significant' for m in sb['significance_markers']))
        self.assertTrue(any(m['significance'] == 'significant' for m in sb['significance_markers']))
        observed_types.add(sb['chart_type'])

        # 6. heatmap
        hm = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_heatmap.svg', force_portable_stdlib=True)
        self.assertEqual(hm['chart_type'], 'heatmap')
        self.assertEqual(hm['grid_shape'], [4, 4])
        self.assertEqual(len(hm['data_points']), 16)
        self.assertTrue(all(p['provenance_tier'] == 'ocr_extracted' for p in hm['data_points']))
        observed_types.add(hm['chart_type'])

        # 7. scatter_plot
        sc = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_scatter.svg', force_portable_stdlib=True)
        self.assertEqual(sc['chart_type'], 'scatter_plot')
        self.assertEqual(len(sc['data_points']), 12)
        self.assertLess(sc['pearson_r'], -0.95)
        self.assertEqual(sc['trend_summary']['direction'], 'decreasing')
        observed_types.add(sc['chart_type'])

        # 8 & 9. multi_panel + line_chart inside panel (b)
        mp = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_multipanel_abc.svg', force_portable_stdlib=True)
        self.assertEqual(mp['chart_type'], 'multi_panel')
        sub_map = {sf['subfigure_id']: sf for sf in mp['subfigures']}
        self.assertEqual(sorted(sub_map.keys()), ['a', 'b', 'c'])
        self.assertEqual(sub_map['a']['chart_type'], 'bar_chart')
        self.assertEqual(sub_map['b']['chart_type'], 'line_chart')
        self.assertEqual(sub_map['c']['chart_type'], 'scatter_plot')
        observed_types.add(mp['chart_type'])
        observed_types.add(sub_map['b']['chart_type'])

        # 10. microscopy_image
        mic = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_microscopy_cell.png', force_portable_stdlib=True)
        self.assertEqual(mic['chart_type'], 'microscopy_image')
        self.assertEqual(mic['recognition_status'], 'unreliable')
        self.assertEqual(mic['data_points'], [])
        self.assertEqual(mic['honesty_message'], v2.HONESTY_UNRELIABLE_MSG)
        observed_types.add(mic['chart_type'])

        # 11. unreadable_or_low_res
        lr = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_lowres_tiny.png', force_portable_stdlib=True)
        self.assertEqual(lr['chart_type'], 'unreadable_or_low_res')
        self.assertEqual(lr['recognition_status'], 'unreliable')
        self.assertEqual(lr['data_points'], [])
        self.assertEqual(lr['honesty_message'], v2.HONESTY_UNRELIABLE_MSG)
        observed_types.add(lr['chart_type'])

        # Confirm ALL 11 chart types were exercised and verified!
        self.assertEqual(observed_types, set(v2.CHART_TYPES_V2))

    # ------------------------------------------------------------------
    # 4. 5-Tier Numeric Provenance & Deterministic Invariant Enforcement
    # ------------------------------------------------------------------
    def test_five_tier_provenance_policy_and_invariant_guard(self) -> None:
        # Real figures covering all 5 tiers:
        # 1) structured_extractable + 2) pdf_embedded_vector + 3) ocr_extracted (bar annotations)
        sb = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_sig_bar.svg', force_portable_stdlib=True)
        tiers_sb = {p['provenance_tier'] for p in sb['data_points']}
        self.assertIn('structured_extractable', tiers_sb)
        self.assertIn('pdf_embedded_vector', tiers_sb)
        self.assertTrue(any(p['provenance_tier'] == 'ocr_extracted' for p in sb.get('ocr_bar_annotations', [])))

        # 4) pixel_estimated (calibrated raster PNG)
        pbar = v2.analyze_figure_v2(
            V8_FIG_DIR / 'fig_v8_portable_bar.png',
            axis_hints={'y_range': [0, 100], 'y_unit': '%', 'x_ticks': ['M1', 'M2', 'M3', 'M4']},
            force_portable_stdlib=True,
        )
        self.assertTrue(all(p['provenance_tier'] == 'pixel_estimated' for p in pbar['data_points']))
        for pt in pbar['data_points']:
            self.assertFalse(pt['is_raw_experimental_data'])
            self.assertTrue(pt['requires_human_review'])
            self.assertIsInstance(pt['image_coordinates'], dict)
            self.assertIsNotNone(pt['estimated_value'])
            self.assertIsNotNone(pt['error_margin'])
            self.assertIsNotNone(pt['confidence'])

        # 5) model_inferred (uncalibrated raster PNG with no axis range)
        pbar_uncal = v2.analyze_figure_v2(
            V8_FIG_DIR / 'fig_v8_portable_bar.png',
            force_portable_stdlib=True,
        )
        self.assertTrue(all(p['provenance_tier'] == 'model_inferred' for p in pbar_uncal['data_points']))
        for pt in pbar_uncal['data_points']:
            self.assertFalse(pt['is_raw_experimental_data'])
            self.assertTrue(pt['requires_human_review'])
            self.assertEqual(pt['confidence'], 'low')

        # Negative invariant checks: forbidden combinations MUST raise ValueError!
        for bad_tier in ('pixel_estimated', 'ocr_extracted', 'model_inferred'):
            with self.assertRaises(ValueError):
                v2.build_provenance_point(
                    point_id='BAD',
                    series_name='S',
                    x_label='X',
                    estimated_value=10.0,
                    provenance_tier=bad_tier,
                    error_margin=0.5,
                    image_coordinates={'x_px': 10, 'y_px': 20},
                    is_raw_experimental_data=True,
                )
            tampered = {
                'data_points': [{
                    'provenance_tier': bad_tier,
                    'is_raw_experimental_data': True,
                    'requires_human_review': True,
                    'image_coordinates': {'x_px': 1, 'y_px': 2},
                    'estimated_value': 1.0,
                    'error_margin': 0.1,
                    'confidence': 'low',
                }]
            }
            with self.assertRaises(ValueError):
                v2.assert_provenance_invariants(tampered)

        # pixel_estimated missing image_coordinates MUST raise ValueError
        with self.assertRaises(ValueError):
            v2.build_provenance_point(
                point_id='BAD-PX',
                series_name='S',
                x_label='X',
                estimated_value=42.0,
                provenance_tier='pixel_estimated',
                error_margin=1.0,
                image_coordinates=None,
            )

        # model_inferred with confidence != 'low' MUST raise ValueError on validator
        with self.assertRaises(ValueError):
            v2.validate_numeric_provenance_point({
                'provenance_tier': 'model_inferred',
                'is_raw_experimental_data': False,
                'requires_human_review': True,
                'confidence': 'high',
                'estimated_value': 0.5,
                'error_margin': 0.1,
            })

    # ------------------------------------------------------------------
    # 5. Pure-Stdlib PNG (All 5 Filters + Palette) & JPEG Header Tests
    # ------------------------------------------------------------------
    def test_portable_stdlib_png_all_five_filters_and_jpeg_headers(self) -> None:
        # Build a clean 240x160 bar chart pixel buffer and encode with EVERY PNG filter mode
        w, h = 240, 160
        rows = [bytearray(bytes((255, 255, 255)) * w) for _ in range(h)]
        # Dark L-axes: x0=30, y0=20, x1=210, y1=135
        for y in range(20, 136):
            for x in (29, 30):
                rows[y][x * 3: x * 3 + 3] = b'\x10\x10\x10'
        for x in range(29, 211):
            for y in (134, 135):
                rows[y][x * 3: x * 3 + 3] = b'\x10\x10\x10'
        # Two solid colored bars (50% and 80% height)
        for y in range(77, 134):
            rows[y][60 * 3: 95 * 3] = bytes((37, 99, 235)) * 35
        for y in range(43, 134):
            rows[y][130 * 3: 165 * 3] = bytes((220, 38, 38)) * 35

        for mode in ('none', 'sub', 'up', 'paeth', 'mixed'):
            png_bytes = encode_rgb_png(w, h, rows, filter_mode=mode)
            res = v2.analyze_raster_portable_stdlib(
                png_bytes,
                axis_hints={'y_range': [0, 100], 'y_unit': '%', 'x_ticks': ['A', 'B']},
            )
            self.assertEqual(res['runtime_mode'], 'portable_stdlib_lightweight', f'filter={mode}')
            self.assertEqual(res['chart_type'], 'bar_chart', f'filter={mode}')
            self.assertTrue(res['portable_diagnostics']['has_x_axis'])
            self.assertTrue(res['portable_diagnostics']['has_y_axis'])
            self.assertGreaterEqual(res['portable_diagnostics']['chromatic_hue_buckets'], 2)
            vals = [p['estimated_value'] for p in res['data_points']]
            self.assertEqual(len(vals), 2, f'filter={mode}')
            self.assertAlmostEqual(vals[0], 50.0, delta=3.0)
            self.assertAlmostEqual(vals[1], 80.0, delta=3.0)

        # Also test PNG filter type 3 (Avg) explicitly!
        stride = w * 3
        raw_avg = bytearray()
        prev = bytearray(stride)
        for row in rows:
            raw_avg.append(3)
            for i in range(stride):
                left = row[i - 3] if i >= 3 else 0
                up = prev[i]
                raw_avg.append((row[i] - ((left + up) >> 1)) & 0xFF)
            prev = row
        sig = b'\x89PNG\r\n\x1a\n'
        ihdr_d = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
        ihdr = struct.pack('>I', len(ihdr_d)) + b'IHDR' + ihdr_d + struct.pack('>I', zlib.crc32(b'IHDR' + ihdr_d) & 0xFFFFFFFF)
        idat_d = zlib.compress(bytes(raw_avg))
        idat = struct.pack('>I', len(idat_d)) + b'IDAT' + idat_d + struct.pack('>I', zlib.crc32(b'IDAT' + idat_d) & 0xFFFFFFFF)
        iend = struct.pack('>I', 0) + b'IEND' + struct.pack('>I', zlib.crc32(b'IEND') & 0xFFFFFFFF)
        avg_res = v2.analyze_raster_portable_stdlib(sig + ihdr + idat + iend, axis_hints={'y_range': [0, 100]})
        self.assertEqual(avg_res['chart_type'], 'bar_chart')
        self.assertIn(3, avg_res['portable_diagnostics']['png_filter_types_seen'])

        # Test JPEG SOF0 baseline & SOF2 progressive headers in pure stdlib
        for prog, exp_sof in ((False, 'SOF0_baseline'), (True, 'SOF2_progressive')):
            jpg = _make_minimal_jpeg(640, 480, progressive=prog)
            jres = v2.analyze_raster_portable_stdlib(jpg, filename='sample.jpg')
            self.assertEqual(jres['runtime_mode'], 'portable_stdlib_lightweight')
            self.assertEqual(jres['format'], 'jpeg')
            self.assertEqual(jres['width'], 640)
            self.assertEqual(jres['height'], 480)
            self.assertEqual(jres['portable_diagnostics']['sof_type'], exp_sof)
            self.assertTrue(jres['requires_human_review'])

    def test_full_cv_mode_still_works_alongside_portable_mode(self) -> None:
        full_res = v2.analyze_figure_v2(
            V8_FIG_DIR / 'fig_v8_portable_bar.png',
            axis_hints={'y_range': [0, 100], 'y_unit': '%', 'x_ticks': ['M1', 'M2', 'M3', 'M4']},
            force_portable_stdlib=False,
        )
        self.assertEqual(full_res['runtime_mode'], 'full_cv_pil_numpy')
        self.assertEqual(full_res['chart_type'], 'bar_chart')
        self.assertEqual(len(full_res['data_points']), 4)
        self.assertTrue(all(p['provenance_tier'] == 'pixel_estimated' for p in full_res['data_points']))
        self.assertTrue(all(p['is_raw_experimental_data'] is False for p in full_res['data_points']))

    # ------------------------------------------------------------------
    # 6. Security Guardrails (Malicious XXE/XSS SVG + Bomb) in Both Modes
    # ------------------------------------------------------------------
    def test_malicious_svg_and_bomb_blocked_both_modes(self) -> None:
        for forced in (False, True):
            mal = v2.analyze_figure_v2(V8_FIG_DIR / 'fig_v8_malicious_xxe.svg', force_portable_stdlib=forced)
            self.assertEqual(mal['recognition_status'], 'blocked_security')
            self.assertIsNone(mal['preview_data_url'])
            self.assertTrue(mal['security_flags']['svg_unsafe_blocked'])
            self.assertTrue(mal['security_flags']['prompt_injection_detected'])
            for pat in ('doctype_declaration', 'xml_entity_declaration', 'script_element', 'inline_event_handler', 'javascript_uri', 'external_href_resource'):
                self.assertIn(pat, mal['security_flags']['unsafe_patterns'])

            bomb = _make_png_bomb_header(10000, 10000)
            bres = v2.analyze_figure_v2(bomb, filename='bomb.png', force_portable_stdlib=forced)
            self.assertEqual(bres['recognition_status'], 'blocked_security')
            self.assertTrue(bres['security_flags']['decompression_bomb'])
            self.assertIsNone(bres['preview_data_url'])

    # ------------------------------------------------------------------
    # 7. All 6 Cross-Modal Joint Reasoning Conflict Classes + Clean Zero-FP
    # ------------------------------------------------------------------
    def test_joint_reasoning_all_six_conflict_classes_and_exact_locators(self) -> None:
        # 1) numeric_conflict
        r1 = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'M1', 'section': 'methods', 'text': 'Total of 90 patients (30 patients per cohort).'},
                    {'id': 'R1', 'section': 'results', 'text': 'Figure 1 shows Cohort-B achieved 41.0% response rate.'},
                ]
            },
            'figures': [{'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_sig_bar.svg')}],
        }, force_portable_stdlib=True)
        self.assertIn('numeric_conflict', [c['conflict_class'] for c in r1['conflicts']])

        # 2) unit_mismatch (ms vs seconds) + valid conversion zero-FP check
        r2 = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'R1', 'section': 'results', 'text': 'In Figure 1, latency at 16 threads reached 180 seconds.'},
                ]
            },
            'figures': [{'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_dual_axis.svg')}],
        }, force_portable_stdlib=True)
        self.assertIn('unit_mismatch', [c['conflict_class'] for c in r2['conflicts']])

        # Valid unit conversion (0.18 seconds == 180 ms) MUST NOT raise unit_mismatch!
        r2_ok = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'R1', 'section': 'results', 'text': 'In Figure 1, latency at 16 threads reached 0.18 seconds while throughput reached 920 req/s.'},
                ]
            },
            'figures': [{'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_dual_axis.svg')}],
        }, force_portable_stdlib=True)
        self.assertEqual(r2_ok['conflicts'], [])

        # 3) sample_size_mismatch (KM risk table 60+60=120 vs Methods N=240 / 120 per arm)
        r3 = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'M1', 'section': 'methods', 'text': 'A total of 240 patients (120 patients per arm) were enrolled.'},
                    {'id': 'R1', 'section': 'results', 'text': 'Figure 1 shows Kaplan-Meier survival over 24 months.'},
                ]
            },
            'figures': [{'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_kaplan_meier.svg')}],
        }, force_portable_stdlib=True)
        self.assertIn('sample_size_mismatch', [c['conflict_class'] for c in r3['conflicts']])

        # 4) trend_mismatch (KM survival superiority reversal in Conclusion)
        r4 = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'M1', 'section': 'methods', 'text': 'A total of 120 patients (60 patients per arm) were followed.'},
                    {'id': 'R1', 'section': 'results', 'text': 'Figure 1 shows progression-free survival curves.'},
                    {'id': 'C1', 'section': 'conclusion', 'text': 'Experimental Arm achieves superior survival than Standard Care over 24 months.'},
                ]
            },
            'figures': [{'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_kaplan_meier.svg')}],
        }, force_portable_stdlib=True)
        self.assertIn('trend_mismatch', [c['conflict_class'] for c in r4['conflicts']])

        # 5) significance_mismatch (forest plot Overall CI crosses 1.0 vs Conclusion claiming significant)
        r5 = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'R1', 'section': 'results', 'text': 'Figure 1 summarizes hazard ratios across four trials.'},
                    {'id': 'C1', 'section': 'conclusion', 'text': 'The pooled analysis confirms a statistically significant overall benefit (p < 0.05).'},
                ]
            },
            'figures': [{'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_forest_plot.svg')}],
        }, force_portable_stdlib=True)
        self.assertIn('significance_mismatch', [c['conflict_class'] for c in r5['conflicts']])

        # 6) figure_target_mismatch (both wrong panel entity AND non-existent subfigure (z))
        r6 = v2.analyze_manuscript_figures_v2({
            'manuscript': {
                'paragraphs': [
                    {'id': 'R1', 'section': 'results', 'text': 'Figure 2(b) shows Kaplan-Meier progression-free survival between Standard Care and Experimental Arm.'},
                    {'id': 'R2', 'section': 'results', 'text': 'Figure 2(z) displays auxiliary ablations.'},
                ]
            },
            'figures': [
                {'figure_id': 'FIG-1', 'figure_number': '1', 'path': str(V8_FIG_DIR / 'fig_v8_kaplan_meier.svg')},
                {'figure_id': 'FIG-2', 'figure_number': '2', 'path': str(V8_FIG_DIR / 'fig_v8_multipanel_abc.svg')},
            ],
        }, force_portable_stdlib=True)
        ft_conflicts = [c for c in r6['conflicts'] if c['conflict_class'] == 'figure_target_mismatch']
        self.assertEqual(len(ft_conflicts), 2)

        # Verify required exact locator fields + 5-stage reasoning chain on every conflict
        for rep in (r1, r2, r3, r4, r5, r6):
            self.assertEqual(
                rep['joint_reasoning']['stages'],
                ['figure_evidence', 'manuscript_claim', 'results_paragraph', 'methods_description', 'conclusion'],
            )
            for c in rep['conflicts']:
                for key in ('figure_id', 'paragraph_id', 'section', 'verbatim_quote', 'evidence_basis', 'stage_chain'):
                    self.assertTrue(c.get(key), f'Missing {key} in conflict {c}')
                self.assertIn('subfigure', c)
                self.assertEqual(
                    set(c['stage_chain'].keys()),
                    {'figure_evidence', 'manuscript_claim', 'results_paragraph', 'methods_description', 'conclusion'},
                )

    # ------------------------------------------------------------------
    # 8. Independent 14-Case V8 Benchmark V2 + Receipt Integrity
    # ------------------------------------------------------------------
    def test_benchmark_v2_14_cases_and_receipt(self) -> None:
        self.assertTrue(V8_CASES_PATH.is_file())
        self.assertTrue(V8_RECEIPT_PATH.is_file())

        live = v2.run_multimodal_benchmark_v2(V8_CASES_PATH)
        self.assertEqual(live['schema'], v2.BENCHMARK_V2_SCHEMA)
        self.assertFalse(live['llm_called'])
        self.assertFalse(live['network_called'])
        self.assertEqual(live['overall_summary']['total_cases'], 14)
        self.assertEqual(live['overall_summary']['passed_cases'], 14)
        self.assertEqual(live['overall_summary']['overall_pass_rate'], 1.0)

        ptm = live['per_task_metrics']
        self.assertEqual(ptm['chart_structure_recognition']['accuracy'], 1.0)
        self.assertEqual(ptm['provenance_invariant_compliance']['violations_count'], 0)
        self.assertEqual(ptm['provenance_invariant_compliance']['compliance_rate'], 1.0)
        self.assertLess(ptm['numeric_recovery_mae']['mean_abs_relative_error_pct'], 1.0)
        self.assertEqual(ptm['joint_reasoning_conflict_detection']['f1'], 1.0)
        self.assertEqual(ptm['joint_reasoning_conflict_detection']['false_positive_rate'], 0.0)
        for cc in v2.CONFLICT_CLASSES_V2:
            self.assertEqual(ptm['joint_reasoning_conflict_detection']['per_conflict_class_recall'][cc]['recall'], 1.0)
        self.assertEqual(ptm['portable_stdlib_degradation']['pass_rate'], 1.0)
        self.assertEqual(ptm['security_and_honesty_gates']['pass_rate'], 1.0)
        self.assertIn('n=14', live['sample_size_and_limitations'])

        saved = json.loads(V8_RECEIPT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(saved['schema'], v2.BENCHMARK_V2_SCHEMA)
        self.assertEqual(saved['overall_summary']['passed_cases'], 14)
        self.assertEqual(saved['overall_summary']['total_cases'], 14)


if __name__ == '__main__':
    unittest.main()
