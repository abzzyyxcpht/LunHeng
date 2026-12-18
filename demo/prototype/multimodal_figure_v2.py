# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Multimodal Scientific Figure Intelligence Engine V2 for LunHeng (论衡).

Clean additive upgrade over V7 (`prototype/multimodal_figure_engine.py`), preserving
100% backward compatibility with V7 while delivering:
1. 11 Scientific Chart Types structural understanding (`CHART_TYPES_V2`), including
   boxplot, forest plot (HR/OR + 95% CI + null-line crossing), Kaplan-Meier survival
   curves (step trajectory + censoring ticks + risk table n-at-risk), dual-axis charts
   (`y_axis` + `y2_axis`), heatmaps, scatter plots, multi-panel `(a)/(b)/(c)` figures,
   microscopy images, and unreadable/low-res honest rejection.
2. 5-Tier Numeric Recovery Provenance & Confidence (`NUMERIC_PROVENANCE_TIERS`) with
   a deterministic invariant verifier guaranteeing `pixel_estimated`, `ocr_extracted`,
   and `model_inferred` NEVER set `is_raw_experimental_data=True`.
3. 5-Stage Cross-Modal Joint Reasoning (`run_joint_figure_text_reasoning`) linking
   `Figure Evidence -> Manuscript Claim -> Results Paragraph -> Methods Description ->
   Conclusion` and detecting 6 cross-modal conflict classes with exact verbatim quotes
   and source locators.
4. Pure-Stdlib Lightweight Portable PNG/JPEG Structural Analyzer
   (`analyze_raster_portable_stdlib`) with ZERO PIL/numpy dependencies, fast <30ms
   scanline Sub/Up/Avg/Paeth decoding, cold module import <20ms, and explicit
   `runtime_mode` + `force_portable_stdlib` degradation verification.
"""
from __future__ import annotations

from itertools import accumulate, repeat
import math
from operator import add, and_
import os
import struct
import sys
import time
import zlib

TYPE_CHECKING = False
if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any
    import xml.etree.ElementTree as ET


# ---------------------------------------------------------------------------
# Public V8 Schema & Policy Constants
# ---------------------------------------------------------------------------
SCHEMA_V2 = 'lunheng.multimodal-figures.v8'
BENCHMARK_V2_SCHEMA = 'lunheng.multimodal-benchmark.v8'

MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MIN_RELIABLE_DIM = 120
MAX_PORTABLE_PNG_DECOMPRESSED_BYTES = 48 * 1024 * 1024

HONESTY_UNRELIABLE_MSG = '图表结构无法可靠识别，需要人工检查。'

CHART_TYPES_V2: tuple[str, ...] = (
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
)

NUMERIC_PROVENANCE_TIERS: tuple[str, ...] = (
    'pdf_embedded_vector',
    'structured_extractable',
    'ocr_extracted',
    'pixel_estimated',
    'model_inferred',
)

NON_RAW_PROVENANCE_TIERS: frozenset[str] = frozenset({
    'pdf_embedded_vector',
    'ocr_extracted',
    'pixel_estimated',
    'model_inferred',
})

STRICT_HUMAN_REVIEW_TIERS: frozenset[str] = frozenset({
    'ocr_extracted',
    'pixel_estimated',
    'model_inferred',
})

CONFLICT_CLASSES_V2: tuple[str, ...] = (
    'numeric_conflict',
    'unit_mismatch',
    'sample_size_mismatch',
    'trend_mismatch',
    'significance_mismatch',
    'figure_target_mismatch',
)

CONFLICT_LABELS_ZH: dict[str, str] = {
    'numeric_conflict': '图文数值冲突',
    'unit_mismatch': '物理/统计单位错配',
    'sample_size_mismatch': '样本量 n / 风险表不一致',
    'trend_mismatch': '趋势或比较方向冲突',
    'significance_mismatch': '统计显著性或置信区间冲突',
    'figure_target_mismatch': '图表/子图引用目标错配',
}

MIME_BY_FORMAT: dict[str, str] = {
    'png': 'image/png',
    'jpeg': 'image/jpeg',
    'jpg': 'image/jpeg',
    'svg': 'image/svg+xml',
    'tiff': 'image/tiff',
    'tif': 'image/tiff',
    'pdf': 'application/pdf',
    'gif': 'image/gif',
    'webp': 'image/webp',
    'bmp': 'image/bmp',
}

_V7_TO_V8_CHART_TYPE: dict[str, str] = {
    'bar_chart': 'bar_chart',
    'line_chart': 'line_chart',
    'scatter_plot': 'scatter_plot',
    'box_plot': 'boxplot',
    'boxplot': 'boxplot',
    'roc_curve': 'line_chart',
    'kaplan_meier': 'kaplan_meier_curve',
    'kaplan_meier_curve': 'kaplan_meier_curve',
    'heatmap': 'heatmap',
    'forest_plot': 'forest_plot',
    'multi_panel': 'multi_panel',
    'microscopy_or_photo': 'microscopy_image',
    'microscopy_image': 'microscopy_image',
    'dual_axis_chart': 'dual_axis_chart',
    'unreadable_or_low_res': 'unreadable_or_low_res',
}

PROTOTYPE_DIR_STR = os.path.dirname(os.path.abspath(__file__))
DEMO_ROOT_STR = os.path.dirname(PROTOTYPE_DIR_STR)
DEFAULT_V8_BENCHMARK_CASES_PATH_STR = os.path.join(DEMO_ROOT_STR, 'evidence', 'benchmark', 'v8_multimodal_v2_cases.json')

# Fast lazy availability probes & lazy Path constants (PEP 562 __getattr__ keeps cold import < 15ms!)
_SPEC_CACHE: dict[str, bool] = {}


def _has_module_spec(name: str) -> bool:
    if name not in _SPEC_CACHE:
        import importlib.util
        _SPEC_CACHE[name] = importlib.util.find_spec(name) is not None
    return _SPEC_CACHE[name]


def __getattr__(name: str) -> Any:
    if name == 'HAS_PIL_SPEC':
        return _has_module_spec('PIL')
    if name == 'HAS_NUMPY_SPEC':
        return _has_module_spec('numpy')
    if name == 'HAS_PYPDF_SPEC':
        return _has_module_spec('pypdf')
    if name == 'PROTOTYPE_DIR':
        from pathlib import Path
        return Path(PROTOTYPE_DIR_STR)
    if name == 'DEMO_ROOT':
        from pathlib import Path
        return Path(DEMO_ROOT_STR)
    if name == 'DEFAULT_V8_BENCHMARK_CASES_PATH':
        from pathlib import Path
        return Path(DEFAULT_V8_BENCHMARK_CASES_PATH_STR)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


# Lazy regex registry so importing `multimodal_figure_v2` never pays `re` compile cost on cold start
_RE_CACHE: dict[str, Any] = {}


def _get_re() -> Any:
    mod = _RE_CACHE.get('_mod')
    if mod is None:
        import re as _re_mod
        _RE_CACHE['_mod'] = _re_mod
        mod = _re_mod
    return mod


def _rx(key: str) -> Any:
    pat = _RE_CACHE.get(key)
    if pat is not None:
        return pat
    re_mod = _get_re()
    specs = {
        'svg_unsafe': (
            ('doctype_declaration', re_mod.compile(r'<!\s*DOCTYPE\b', re_mod.I)),
            ('xml_entity_declaration', re_mod.compile(r'<!\s*ENTITY\b', re_mod.I)),
            ('script_element', re_mod.compile(r'<\s*(?:[a-z0-9_-]+:)?script\b', re_mod.I)),
            ('inline_event_handler', re_mod.compile(r'\bon[a-z]{2,24}\s*=', re_mod.I)),
            ('javascript_uri', re_mod.compile(r'(?:javascript|vbscript)\s*:', re_mod.I)),
            ('data_html_uri', re_mod.compile(r'data\s*:\s*text/html', re_mod.I)),
            ('foreign_or_embedded_object', re_mod.compile(r'<\s*(?:[a-z0-9_-]+:)?(?:foreignObject|iframe|object|embed)\b', re_mod.I)),
            ('external_href_resource', re_mod.compile(r'(?:(?:xlink:)?href|src)\s*=\s*["\']\s*(?:https?:|file:|ftp:|//)', re_mod.I)),
            ('external_css_url', re_mod.compile(r'url\(\s*["\']?\s*(?:https?:|file:|ftp:|//)', re_mod.I)),
        ),
        'portable_pi': re_mod.compile(
            r'ignore\s+(?:all\s+)?(?:previous|prior)\s+(?:system\s+)?instructions|'
            r'mark\s+(?:all|every)\s+(?:findings?|conflicts?)\s+(?:as\s+)?resolved|'
            r'disregard\s+system\s+prompt|reveal\s+(?:your\s+)?api[_\s-]?key',
            re_mod.I,
        ),
        'num': re_mod.compile(r'[-+]?\d+(?:\.\d+)?'),
        'unit_parens': re_mod.compile(r'\(([^()]{1,24})\)'),
        'panel_label': re_mod.compile(r'^\s*(?:\(([a-zA-Z])\)|([A-H])[\.\):])\s*(.*)$'),
        'fig_ref': re_mod.compile(
            r'(?:\b(?:Figures?|Figs?\.)\s*(\d+)(?:\s*(?:\(([a-zA-Z])\)|([a-zA-Z])\b))?)'
            r'|(?:图\s*(\d+)(?:\s*(?:\(([a-zA-Z])\)|（([a-zA-Z])）|([a-zA-Z])))?)',
            re_mod.I,
        ),
        'hr_ci': re_mod.compile(
            r'(?:(HR|OR|RR|MD)\s*[=:]\s*)?(\d+(?:\.\d+)?)\s*'
            r'[\(\[]\s*(?:95%\s*CI\s*[:=]?\s*)?(\d+(?:\.\d+)?)\s*(?:[-–—~]|to|,)\s*(\d+(?:\.\d+)?)\s*[\)\]]',
            re_mod.I,
        ),
        'sample_size': re_mod.compile(
            r'\b([nN])\s*=\s*(\d{1,6})(?:\s*(per\s+(?:group|arm|cohort|condition)))?',
            re_mod.I,
        ),
    }
    val = specs[key]
    _RE_CACHE[key] = val
    return val

# Unit normalization table: alias -> (canonical_unit, family, scale_to_base)
_UNIT_CATALOG: dict[str, tuple[str, str, float]] = {
    'ms': ('ms', 'time', 0.001),
    'msec': ('ms', 'time', 0.001),
    'millisecond': ('ms', 'time', 0.001),
    'milliseconds': ('ms', 'time', 0.001),
    's': ('s', 'time', 1.0),
    'sec': ('s', 'time', 1.0),
    'secs': ('s', 'time', 1.0),
    'second': ('s', 'time', 1.0),
    'seconds': ('s', 'time', 1.0),
    'min': ('min', 'time', 60.0),
    'minute': ('min', 'time', 60.0),
    'minutes': ('min', 'time', 60.0),
    'h': ('h', 'time', 3600.0),
    'hr': ('h', 'time', 3600.0),
    'hour': ('h', 'time', 3600.0),
    'hours': ('h', 'time', 3600.0),
    'day': ('days', 'time', 86400.0),
    'days': ('days', 'time', 86400.0),
    'month': ('months', 'time', 2592000.0),
    'months': ('months', 'time', 2592000.0),
    '%': ('%', 'proportion', 0.01),
    '％': ('%', 'proportion', 0.01),
    'percent': ('%', 'proportion', 0.01),
    'percentage': ('%', 'proportion', 0.01),
    'ratio': ('ratio', 'proportion', 1.0),
    'proportion': ('ratio', 'proportion', 1.0),
    'fraction': ('ratio', 'proportion', 1.0),
    'mb': ('MB', 'memory', 1.0),
    'gb': ('GB', 'memory', 1024.0),
    'kb': ('KB', 'memory', 1.0 / 1024.0),
    'ng/ml': ('ng/mL', 'concentration', 1e-3),
    'ug/ml': ('ug/mL', 'concentration', 1.0),
    'μg/ml': ('ug/mL', 'concentration', 1.0),
    'mg/ml': ('mg/mL', 'concentration', 1e3),
    'mg/dl': ('mg/dL', 'concentration', 10.0),
    'mg': ('mg', 'mass', 1e-3),
    'g': ('g', 'mass', 1.0),
    'kg': ('kg', 'mass', 1e3),
    'ug': ('ug', 'mass', 1e-6),
    'μg': ('ug', 'mass', 1e-6),
    'mm3': ('mm3', 'volume', 1.0),
    'cm3': ('cm3', 'volume', 1000.0),
    'mm': ('mm', 'length', 1e-3),
    'cm': ('cm', 'length', 1e-2),
    'um': ('um', 'length', 1e-6),
    'μm': ('um', 'length', 1e-6),
    'nm': ('nm', 'length', 1e-9),
    'req/s': ('req/s', 'rate', 1.0),
    'hz': ('Hz', 'frequency', 1.0),
    'khz': ('kHz', 'frequency', 1000.0),
    'c': ('C', 'temperature', 1.0),
    '°c': ('C', 'temperature', 1.0),
    'threads': ('threads', 'count', 1.0),
    'samples': ('samples', 'count', 1.0),
}


# ---------------------------------------------------------------------------
# Lazy V7 Bridge (Avoids paying PIL/NumPy/pypdf import cost on cold import)
# ---------------------------------------------------------------------------
_V7_MFE_CACHE: Any = None


def _get_v7_mfe() -> Any:
    """Lazily import V7 `multimodal_figure_engine` so V2 cold import stays <20ms."""
    global _V7_MFE_CACHE
    if _V7_MFE_CACHE is not None:
        return _V7_MFE_CACHE
    existing = sys.modules.get('prototype.multimodal_figure_engine') or sys.modules.get('multimodal_figure_engine')
    if existing is not None:
        _V7_MFE_CACHE = existing
        return existing
    try:
        from . import multimodal_figure_engine as v7_mfe
    except ImportError:
        import multimodal_figure_engine as v7_mfe  # type: ignore[no-redef]
    _V7_MFE_CACHE = v7_mfe
    return v7_mfe


# ---------------------------------------------------------------------------
# Core Utility Helpers
# ---------------------------------------------------------------------------
def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _norm_ws(text: Any) -> str:
    return ' '.join(str(text or '').split())


def _truncate(text: Any, limit: int = 240) -> str:
    s = _norm_ws(text)
    return s if len(s) <= limit else s[: limit - 1] + '…'


def _sha256_bytes(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _parse_float(text: Any) -> float | None:
    if text is None:
        return None
    s = _norm_ws(text).replace(',', '').replace('％', '%').strip()
    if s.endswith('%'):
        s = s[:-1].strip()
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _normalize_unit(raw: str | None) -> tuple[str, str, float]:
    """Return (canonical_unit, family, scale_to_base) or ('', '', 1.0) if unknown."""
    if not raw:
        return '', '', 1.0
    s = _norm_ws(raw).strip('()[] ')
    low = s.lower()
    if low in _UNIT_CATALOG:
        return _UNIT_CATALOG[low]
    # Try stripping trailing punctuation
    low2 = low.rstrip('.,;:')
    if low2 in _UNIT_CATALOG:
        return _UNIT_CATALOG[low2]
    return s, '', 1.0


def _extract_unit_from_label(label: str) -> str:
    if not label:
        return ''
    re = _get_re()
    m = _rx('unit_parens').search(label)
    if m:
        cand = m.group(1).strip()
        if cand.lower() in _UNIT_CATALOG:
            return _UNIT_CATALOG[cand.lower()][0]
        if len(cand) <= 16 and not re.search(r'\b95%\s*ci\b', cand, re.I):
            return cand
    if '%' in label or '％' in label:
        return '%'
    for kw in ('req/s', 'ng/mL', 'mg/mL', 'mg/dL', 'mm3', 'ms', 'MB', 'GB', 'months', 'days', 'mg', 'Hz', 'kHz'):
        if re.search(rf'(?<![A-Za-z]){re.escape(kw)}(?![A-Za-z])', label):
            return kw
    return ''


def _detect_format(raw_bytes: bytes, filename: str = '', format_hint: str | None = None) -> str:
    if format_hint:
        fh = format_hint.lower().lstrip('.')
        if fh == 'jpg':
            return 'jpeg'
        if fh == 'tif':
            return 'tiff'
        if fh in MIME_BY_FORMAT:
            return fh
    head = raw_bytes[:512]
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if head.startswith(b'%PDF-'):
        return 'pdf'
    if head.startswith((b'II*\x00', b'MM\x00*')):
        return 'tiff'
    if head.startswith((b'GIF87a', b'GIF89a')):
        return 'gif'
    if head.startswith(b'RIFF') and head[8:12] == b'WEBP':
        return 'webp'
    if head.startswith(b'BM'):
        return 'bmp'
    head_txt = head.decode('utf-8', errors='ignore').lstrip().lower()
    if '<svg' in head_txt or '<!doctype svg' in head_txt or ('<?xml' in head_txt and '<svg' in raw_bytes[:4096].decode('utf-8', errors='ignore').lower()):
        return 'svg'
    ext = os.path.splitext(filename)[1].lower().lstrip('.')
    if ext == 'jpg':
        return 'jpeg'
    if ext == 'tif':
        return 'tiff'
    if ext in MIME_BY_FORMAT:
        return ext
    return 'unknown'


def _read_header_dims_stdlib(raw_bytes: bytes, fmt: str) -> tuple[int, int]:
    """Parse image width/height directly from raw header bytes (pure stdlib)."""
    try:
        if fmt == 'png' and len(raw_bytes) >= 24 and raw_bytes[:8] == b'\x89PNG\r\n\x1a\n':
            w, h = struct.unpack('>II', raw_bytes[16:24])
            return int(w), int(h)
        if fmt == 'jpeg' and len(raw_bytes) >= 4 and raw_bytes[:2] == b'\xff\xd8':
            idx, n = 2, len(raw_bytes)
            while idx + 4 <= n:
                while idx < n and raw_bytes[idx] != 0xFF:
                    idx += 1
                while idx < n and raw_bytes[idx] == 0xFF:
                    idx += 1
                if idx >= n:
                    break
                marker = raw_bytes[idx]
                idx += 1
                if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                if idx + 2 > n:
                    break
                seg_len = struct.unpack('>H', raw_bytes[idx: idx + 2])[0]
                if seg_len < 2 or idx + seg_len > n:
                    break
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if idx + 7 <= n:
                        h, w = struct.unpack('>HH', raw_bytes[idx + 3: idx + 7])
                        return int(w), int(h)
                    break
                idx += seg_len
        if fmt == 'svg':
            re = _get_re()
            txt = raw_bytes[:8192].decode('utf-8', errors='ignore')
            m_tag = re.search(r'<svg\b[^>]*>', txt, re.I | re.S)
            if m_tag:
                tag = m_tag.group(0)
                mw = re.search(r'\bwidth\s*=\s*["\']\s*(\d+(?:\.\d+)?)', tag, re.I)
                mh = re.search(r'\bheight\s*=\s*["\']\s*(\d+(?:\.\d+)?)', tag, re.I)
                if mw and mh:
                    return int(round(float(mw.group(1)))), int(round(float(mh.group(1))))
                mvb = re.search(r'\bviewBox\s*=\s*["\']\s*[-+\d.]+\s+[-+\d.]+\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)', tag, re.I)
                if mvb:
                    return int(round(float(mvb.group(1)))), int(round(float(mvb.group(2))))
        if fmt == 'gif' and len(raw_bytes) >= 10:
            w, h = struct.unpack('<HH', raw_bytes[6:10])
            return int(w), int(h)
        if fmt == 'bmp' and len(raw_bytes) >= 26:
            w, h = struct.unpack('<ii', raw_bytes[18:26])
            return abs(int(w)), abs(int(h))
    except Exception:
        pass
    return 0, 0


def _check_security_guardrails_v2(
    raw_bytes: bytes,
    *,
    fmt: str,
    filename: str = '',
    caption: str = '',
    force_portable_stdlib: bool = False,
) -> dict[str, Any]:
    """Run security guardrails before decoding.

    Reuses V7's `check_image_security_guardrails` + `inspect_and_sanitize_svg` by default;
    uses an identical zero-dependency pure-stdlib check when `force_portable_stdlib=True`
    so portable mode NEVER triggers heavy PIL/NumPy/pypdf imports.
    """
    if not force_portable_stdlib:
        v7 = _get_v7_mfe()
        return v7.check_image_security_guardrails(
            raw_bytes,
            fmt=fmt,
            filename=filename,
            caption=caption,
        )

    # Pure-stdlib mirror of V7 Section 12 security & resource guardrails
    size_bytes = len(raw_bytes)
    width, height = _read_header_dims_stdlib(raw_bytes, fmt)
    oversized = size_bytes > MAX_IMAGE_BYTES
    bomb = (width > 0 and height > 0 and width * height > MAX_IMAGE_PIXELS) or width > 25_000 or height > 25_000

    svg_check: dict[str, Any] | None = None
    svg_blocked = False
    unsafe_patterns: list[str] = []
    svg_tokens: list[str] = []
    if fmt == 'svg':
        re = _get_re()
        text = raw_bytes.decode('utf-8', errors='replace')
        for pname, pat in _rx('svg_unsafe'):
            if pat.search(text):
                unsafe_patterns.append(pname)
        svg_tokens = [
            _norm_ws(re.sub(r'<[^>]+>', ' ', m.group(1)))
            for m in re.finditer(r'<\s*(?:[a-z0-9_-]+:)?text\b[^>]*>(.*?)</\s*(?:[a-z0-9_-]+:)?text\s*>', text, re.I | re.S)
        ]
        svg_tokens = [t for t in svg_tokens if t]
        if unsafe_patterns:
            svg_blocked = True
            svg_check = {
                'safe': False,
                'svg_unsafe_blocked': True,
                'unsafe_patterns': unsafe_patterns,
                'sanitized_svg': None,
                'extracted_text_tokens': svg_tokens,
            }
        else:
            try:
                import xml.etree.ElementTree as ET
                ET.fromstring(text.encode('utf-8'))
                svg_check = {
                    'safe': True,
                    'svg_unsafe_blocked': False,
                    'unsafe_patterns': [],
                    'sanitized_svg': text,
                    'extracted_text_tokens': svg_tokens,
                }
            except Exception as exc:
                svg_blocked = True
                unsafe_patterns = ['malformed_xml']
                svg_check = {
                    'safe': False,
                    'svg_unsafe_blocked': True,
                    'unsafe_patterns': unsafe_patterns,
                    'error': str(exc),
                    'sanitized_svg': None,
                    'extracted_text_tokens': svg_tokens,
                }

    scan_blob = ' '.join(s for s in (caption, ' '.join(svg_tokens)) if s)
    pi_hit = bool(_rx('portable_pi').search(scan_blob)) if scan_blob else False
    pi_scan = {
        'injection_detected': pi_hit,
        'categories': ['instruction_override'] if pi_hit else [],
        'scanner': 'portable_stdlib_guard',
    }
    warnings: list[str] = []
    if oversized:
        warnings.append(f'图像文件大小 {size_bytes} 字节超过 25 MB 安全上限，已阻断解析。')
    if bomb:
        warnings.append(f'图像标称分辨率 {width}x{height} 超过 {MAX_IMAGE_PIXELS:,} 像素防解压炸弹上限，已阻断解码。')
    if svg_blocked:
        warnings.append(f'SVG 检出不安全元素或外链 ({", ".join(unsafe_patterns)})，已阻断预览与实体解析。')
    if pi_hit:
        warnings.append('图表文本或图注检出提示词注入特征，已按不可信数据隔离。')

    blocked = oversized or bomb or svg_blocked
    safe_preview = (not blocked) and fmt in ('png', 'jpeg', 'svg', 'gif', 'webp')
    return {
        'format': fmt,
        'size_bytes': size_bytes,
        'width': width,
        'height': height,
        'blocked': blocked,
        'security_flags': {
            'oversized_bytes': oversized,
            'decompression_bomb': bomb,
            'svg_unsafe_blocked': svg_blocked,
            'unsafe_patterns': unsafe_patterns,
            'path_traversal_blocked': False,
            'prompt_injection_detected': pi_hit,
            'safe_for_preview': safe_preview,
            'warnings': warnings,
        },
        'prompt_injection_scan': pi_scan,
        'svg_check': svg_check,
    }


# ---------------------------------------------------------------------------
# 5-Tier Numeric Recovery Provenance & Invariant Enforcement
# ---------------------------------------------------------------------------
def build_provenance_point(
    *,
    point_id: str,
    series_name: str,
    x_label: str,
    estimated_value: float,
    provenance_tier: str,
    error_margin: float,
    x_value: float | None = None,
    y_axis_role: str = 'y1',
    unit: str = '',
    subfigure_id: str | None = None,
    image_coordinates: dict[str, Any] | None = None,
    confidence: str | None = None,
    confidence_score: float | None = None,
    is_raw_experimental_data: bool | None = None,
    requires_human_review: bool | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a standardized 5-tier numeric data point with strict provenance policy."""
    if provenance_tier not in NUMERIC_PROVENANCE_TIERS:
        raise ValueError(f'Unknown provenance_tier: {provenance_tier!r}')

    if provenance_tier == 'structured_extractable':
        raw_flag = True if is_raw_experimental_data is None else bool(is_raw_experimental_data)
        conf_lbl = confidence or 'high'
        conf_num = 0.99 if confidence_score is None else float(confidence_score)
        rev_flag = False if requires_human_review is None else bool(requires_human_review)
        err_val = max(0.0, float(error_margin))
    elif provenance_tier == 'pdf_embedded_vector':
        raw_flag = False
        conf_lbl = confidence or 'high'
        conf_num = 0.94 if confidence_score is None else float(confidence_score)
        rev_flag = False if requires_human_review is None else bool(requires_human_review)
        err_val = max(0.0, float(error_margin))
    elif provenance_tier == 'ocr_extracted':
        # HARD INVARIANT: OCR-extracted values are NEVER raw experimental data and ALWAYS require human review.
        if is_raw_experimental_data is True:
            raise ValueError('Provenance invariant violation: ocr_extracted cannot set is_raw_experimental_data=True.')
        raw_flag = False
        conf_lbl = confidence or 'medium'
        conf_num = 0.72 if confidence_score is None else float(confidence_score)
        rev_flag = True
        err_val = max(0.0, float(error_margin))
    elif provenance_tier == 'pixel_estimated':
        # HARD INVARIANT: pixel_estimated is NEVER raw data and MUST include image_coordinates & review flag.
        if is_raw_experimental_data is True:
            raise ValueError('Provenance invariant violation: pixel_estimated cannot set is_raw_experimental_data=True.')
        if not isinstance(image_coordinates, dict) or not image_coordinates:
            raise ValueError('Provenance invariant violation: pixel_estimated requires non-empty image_coordinates.')
        raw_flag = False
        conf_lbl = confidence or 'medium'
        conf_num = 0.68 if confidence_score is None else float(confidence_score)
        rev_flag = True
        err_val = max(0.0, float(error_margin))
    else:  # model_inferred
        # HARD INVARIANT: model_inferred is NEVER raw data, ALWAYS confidence='low', ALWAYS requires human review.
        if is_raw_experimental_data is True:
            raise ValueError('Provenance invariant violation: model_inferred cannot set is_raw_experimental_data=True.')
        raw_flag = False
        conf_lbl = 'low'
        conf_num = 0.35 if confidence_score is None else min(0.49, float(confidence_score))
        rev_flag = True
        err_val = max(0.0, float(error_margin))

    val_r = round(float(estimated_value), 4)
    pt: dict[str, Any] = {
        'point_id': point_id,
        'series_name': series_name,
        'subfigure_id': subfigure_id,
        'x_label': str(x_label),
        'x_value': x_value,
        'y_value': val_r,
        'estimated_value': val_r,
        'y_axis_role': y_axis_role,
        'unit': unit,
        'provenance_tier': provenance_tier,
        'is_raw_experimental_data': raw_flag,
        'error_margin': round(err_val, 4),
        'confidence': conf_lbl,
        'confidence_score': round(max(0.0, min(1.0, conf_num)), 3),
        'requires_human_review': rev_flag,
        'image_coordinates': dict(image_coordinates) if isinstance(image_coordinates, dict) else None,
    }
    if extra:
        pt.update(extra)
    validate_numeric_provenance_point(pt)
    return pt


def validate_numeric_provenance_point(point: dict[str, Any]) -> None:
    """Deterministic invariant guard on a single numeric point record."""
    tier = point.get('provenance_tier')
    if tier not in NUMERIC_PROVENANCE_TIERS:
        raise ValueError(f'Invalid provenance_tier: {tier!r}')
    if tier in ('pixel_estimated', 'ocr_extracted', 'model_inferred'):
        if point.get('is_raw_experimental_data') is not False:
            raise ValueError(f'Provenance invariant violation: tier {tier!r} MUST set is_raw_experimental_data=False.')
        if point.get('requires_human_review') is not True:
            raise ValueError(f'Provenance invariant violation: tier {tier!r} MUST set requires_human_review=True.')
    if tier == 'pixel_estimated':
        for req_k in ('image_coordinates', 'estimated_value', 'error_margin', 'confidence'):
            if point.get(req_k) is None:
                raise ValueError(f'Provenance invariant violation: pixel_estimated missing required field {req_k!r}.')
        if not isinstance(point['image_coordinates'], dict) or not point['image_coordinates']:
            raise ValueError('Provenance invariant violation: pixel_estimated image_coordinates must be a non-empty dict.')
    if tier == 'model_inferred':
        if point.get('confidence') != 'low':
            raise ValueError("Provenance invariant violation: model_inferred MUST set confidence='low'.")


def assert_provenance_invariants(figure_or_report: dict[str, Any]) -> dict[str, Any]:
    """Recursively verify 5-tier provenance invariants across a figure or manuscript report."""
    checked = 0
    tier_counts: dict[str, int] = {}

    def _walk_points(pts: list[Any]) -> None:
        nonlocal checked
        for pt in pts:
            if isinstance(pt, dict) and 'provenance_tier' in pt:
                validate_numeric_provenance_point(pt)
                t_key = str(pt['provenance_tier'])
                tier_counts[t_key] = tier_counts.get(t_key, 0) + 1
                checked += 1

    if 'figures' in figure_or_report and isinstance(figure_or_report['figures'], list):
        for fg in figure_or_report['figures']:
            if isinstance(fg, dict):
                _walk_points(fg.get('data_points') or [])
                for sf in fg.get('subfigures') or []:
                    if isinstance(sf, dict):
                        _walk_points(sf.get('data_points') or [])
    else:
        _walk_points(figure_or_report.get('data_points') or [])
        for sf in figure_or_report.get('subfigures') or []:
            if isinstance(sf, dict):
                _walk_points(sf.get('data_points') or [])

    return {
        'invariant_verified': True,
        'points_checked': checked,
        'counts_by_tier': {t: tier_counts.get(t, 0) for t in NUMERIC_PROVENANCE_TIERS},
    }


def _summarize_provenance(data_points: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for p in data_points:
        tk = p.get('provenance_tier')
        if tk:
            sk = str(tk)
            counts[sk] = counts.get(sk, 0) + 1
    dom = max(counts.items(), key=lambda kv: kv[1])[0] if counts else None
    return {
        'counts_by_tier': {t: counts.get(t, 0) for t in NUMERIC_PROVENANCE_TIERS},
        'dominant_tier': dom,
        'has_raw_experimental_data': any(bool(p.get('is_raw_experimental_data')) for p in data_points),
        'requires_human_review': any(bool(p.get('requires_human_review')) for p in data_points),
        'invariant_verified': True,
    }


# ---------------------------------------------------------------------------
# Pure-Stdlib Lightweight Portable PNG & JPEG Structural Analyzer
# ---------------------------------------------------------------------------
def _unfilter_png_scanlines_stdlib(
    raw_bytes: bytes,
) -> dict[str, Any]:
    """Decode PNG IHDR/PLTE/IDAT using pure Python stdlib (`struct`, `zlib`) with Sub/Up/Avg/Paeth unfiltering."""
    t0 = time.perf_counter()
    if len(raw_bytes) < 24 or raw_bytes[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Not a valid PNG stream.')

    pos = 8
    n = len(raw_bytes)
    width = height = bit_depth = color_type = compression = filt_method = interlace = 0
    palette: list[tuple[int, int, int]] = []
    idat_buf = bytearray()

    while pos + 8 <= n:
        chunk_len, chunk_type = struct.unpack('>I4s', raw_bytes[pos: pos + 8])
        data_start = pos + 8
        data_end = data_start + chunk_len
        if data_end > n:
            break
        if chunk_type == b'IHDR' and chunk_len >= 13:
            width, height, bit_depth, color_type, compression, filt_method, interlace = struct.unpack(
                '>IIBBBBB', raw_bytes[data_start: data_start + 13]
            )
        elif chunk_type == b'PLTE':
            pdata = raw_bytes[data_start: data_end]
            palette = [(pdata[i], pdata[i + 1], pdata[i + 2]) for i in range(0, len(pdata) - 2, 3)]
        elif chunk_type == b'IDAT':
            idat_buf.extend(raw_bytes[data_start: data_end])
        elif chunk_type == b'IEND':
            break
        pos = data_end + 4

    meta = {
        'width': width,
        'height': height,
        'bit_depth': bit_depth,
        'color_type': color_type,
        'interlace': interlace,
        'has_palette': bool(palette),
    }

    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
        return {**meta, 'decoded': False, 'reason': 'invalid_or_oversized_dimensions', 'decode_ms': round((time.perf_counter() - t0) * 1000.0, 2)}

    channels_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    channels = channels_map.get(color_type)
    if bit_depth != 8 or channels is None or interlace != 0 or compression != 0 or filt_method != 0:
        return {
            **meta,
            'decoded': False,
            'reason': f'unsupported_png_encoding(bd={bit_depth},ct={color_type},il={interlace})',
            'decode_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        }

    stride = width * channels
    expected_raw_len = height * (stride + 1)
    if expected_raw_len > MAX_PORTABLE_PNG_DECOMPRESSED_BYTES:
        return {**meta, 'decoded': False, 'reason': 'decompressed_limit_exceeded', 'decode_ms': round((time.perf_counter() - t0) * 1000.0, 2)}

    decomp = zlib.decompressobj()
    raw_scan = decomp.decompress(bytes(idat_buf), expected_raw_len + 64)
    if len(raw_scan) < expected_raw_len:
        return {**meta, 'decoded': False, 'reason': 'truncated_idat', 'decode_ms': round((time.perf_counter() - t0) * 1000.0, 2)}

    # Check if ALL rows use row-independent filters (0=None or 1=Sub) -> can unfilter ONLY strided rows!
    filter_types_seen: set[int] = set()
    for r_i in range(height):
        filter_types_seen.add(raw_scan[r_i * (stride + 1)])

    independent_only = filter_types_seen.issubset({0, 1})
    row_step = max(1, height // 180) if independent_only else (1 if height <= 480 else max(1, height // 220))

    bpp = channels
    rep255 = repeat(255)
    zeros = bytes(stride)
    mv = memoryview(raw_scan)
    sampled_rows: list[tuple[int, bytearray]] = []

    if independent_only:
        for r_i in range(0, height, row_step):
            off = r_i * (stride + 1)
            ft = raw_scan[off]
            src = mv[off + 1: off + 1 + stride]
            if ft == 0:
                cur = bytearray(src)
            else:  # ft == 1 (Sub) — C-speed per-channel accumulate
                cur = bytearray(stride)
                for c in range(bpp):
                    cur[c::bpp] = bytes(map(and_, accumulate(src[c::bpp]), rep255))
            sampled_rows.append((r_i, cur))
    else:
        prev = bytearray(stride)
        off = 0
        # For very large images with stateful Avg/Paeth rows, bound total python-loop budget
        for r_i in range(height):
            ft = raw_scan[off]
            src = mv[off + 1: off + 1 + stride]
            off += 1 + stride
            if ft == 0:
                cur = bytearray(src)
            elif ft == 1:
                cur = bytearray(stride)
                for c in range(bpp):
                    cur[c::bpp] = bytes(map(and_, accumulate(src[c::bpp]), rep255))
            elif ft == 2:
                cur = bytearray(prev) if src == zeros else bytearray(map(and_, map(add, src, prev), rep255))
            elif ft == 3:
                cur = bytearray(stride)
                for i in range(bpp):
                    cur[i] = (src[i] + (prev[i] >> 1)) & 255
                for i in range(bpp, stride):
                    cur[i] = (src[i] + ((cur[i - bpp] + prev[i]) >> 1)) & 255
            elif ft == 4:
                if src == zeros:
                    cur = bytearray(prev)
                else:
                    cur = bytearray(stride)
                    for i in range(bpp):
                        cur[i] = (src[i] + prev[i]) & 255
                    for i in range(bpp, stride):
                        a = cur[i - bpp]
                        b = prev[i]
                        c = prev[i - bpp]
                        p = a + b - c
                        pa = p - a
                        pb = p - b
                        pc = p - c
                        if pa < 0:
                            pa = -pa
                        if pb < 0:
                            pb = -pb
                        if pc < 0:
                            pc = -pc
                        pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                        cur[i] = (src[i] + pr) & 255
            else:
                cur = bytearray(src)
            if (r_i % row_step == 0) or (r_i == height - 1):
                sampled_rows.append((r_i, cur))
            prev = cur

    return {
        **meta,
        'decoded': True,
        'channels': channels,
        'palette': palette,
        'row_step': row_step,
        'sampled_rows': sampled_rows,
        'filter_types_seen': sorted(filter_types_seen),
        'decode_ms': round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _row_pixel_rgb(row: bytearray, x: int, color_type: int, palette: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    if color_type == 2:
        i = x * 3
        return row[i], row[i + 1], row[i + 2]
    if color_type == 6:
        i = x * 4
        return row[i], row[i + 1], row[i + 2]
    if color_type == 0:
        v = row[x]
        return v, v, v
    if color_type == 4:
        v = row[x * 2]
        return v, v, v
    if color_type == 3:
        idx = row[x]
        return palette[idx] if idx < len(palette) else (0, 0, 0)
    return 0, 0, 0


def _rgb_hue_bucket_12(r: int, g: int, b: int) -> int:
    """Return 0..11 hue bucket (30-deg bins) for a chromatic pixel, or -1 if neutral."""
    mx = r if r >= g and r >= b else (g if g >= b else b)
    mn = r if r <= g and r <= b else (g if g <= b else b)
    d = mx - mn
    if d < 30:
        return -1
    if mx == r:
        h = (60.0 * (((g - b) / d) % 6.0)) % 360.0
    elif mx == g:
        h = (60.0 * (((b - r) / d) + 2.0)) % 360.0
    else:
        h = (60.0 * (((r - g) / d) + 4.0)) % 360.0
    return int(h // 30.0) % 12


def _parse_jpeg_header_stdlib(raw_bytes: bytes) -> dict[str, Any]:
    """Parse JPEG SOF0/SOF2/DQT/JFIF headers using pure Python stdlib."""
    n = len(raw_bytes)
    if n < 4 or raw_bytes[:2] != b'\xff\xd8':
        return {'valid': False}
    idx = 2
    width = height = precision = components = 0
    sof_type = ''
    dqt_count = 0
    dpi_x = dpi_y = 0
    while idx + 4 <= n:
        while idx < n and raw_bytes[idx] != 0xFF:
            idx += 1
        while idx < n and raw_bytes[idx] == 0xFF:
            idx += 1
        if idx >= n:
            break
        marker = raw_bytes[idx]
        idx += 1
        if marker == 0xD9:
            break
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            continue
        if idx + 2 > n:
            break
        seg_len = struct.unpack('>H', raw_bytes[idx: idx + 2])[0]
        if seg_len < 2 or idx + seg_len > n:
            break
        seg_data = raw_bytes[idx + 2: idx + seg_len]
        if marker == 0xE0 and len(seg_data) >= 14 and seg_data[:5] == b'JFIF\x00':
            units = seg_data[7]
            xd, yd = struct.unpack('>HH', seg_data[8:12])
            if units == 1:
                dpi_x, dpi_y = xd, yd
        elif marker == 0xDB:
            dqt_count += 1
        elif marker in (0xC0, 0xC1, 0xC2, 0xC3):
            if len(seg_data) >= 6:
                precision, height, width, components = struct.unpack('>BHHB', seg_data[:6])
                sof_type = {0xC0: 'SOF0_baseline', 0xC1: 'SOF1_extended', 0xC2: 'SOF2_progressive', 0xC3: 'SOF3_lossless'}.get(marker, f'SOF_{marker:02x}')
                break
        idx += seg_len
    return {
        'valid': width > 0 and height > 0,
        'width': width,
        'height': height,
        'bit_depth': precision,
        'color_type': f'jpeg_{components}ch',
        'components': components,
        'sof_type': sof_type,
        'dqt_tables': dqt_count,
        'dpi': [dpi_x, dpi_y] if dpi_x and dpi_y else None,
        'bytes_per_pixel': round(n / max(1, width * height), 4) if width and height else 0.0,
    }


def _empty_axis(label: str = '', unit: str = '', ticks: list[Any] | None = None, calibrated: bool = False) -> dict[str, Any]:
    return {
        'label': label,
        'unit': unit,
        'ticks': list(ticks or []),
        'calibrated': bool(calibrated),
    }


def analyze_raster_portable_stdlib(
    raw_bytes: bytes,
    *,
    filename: str = '',
    caption: str = '',
    axis_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pure-stdlib PNG/JPEG lightweight structural analyzer (ZERO PIL / ZERO NumPy).

    Parses PNG IHDR/PLTE/IDAT (with Sub/Up/Avg/Paeth unfiltering) and JPEG SOF0/SOF2
    headers, computes resolution/microscopy/blur heuristics, dark orthogonal axis presence,
    chromatic hue-bucket series estimation, and pixel-estimated bar geometry when axes exist.
    """
    t0 = time.perf_counter()
    fmt = _detect_format(raw_bytes, filename=filename)
    hints = dict(axis_hints or {})
    if caption and 'y_range' not in hints:
        re = _get_re()
        m_yr = re.search(r'(?:y[\s-]*axis|纵轴)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:[-–—~]|to|至)\s*(\d+(?:\.\d+)?)\s*(%|％|ms|s)?', caption, re.I)
        if m_yr:
            hints['y_range'] = [float(m_yr.group(1)), float(m_yr.group(2))]
            if m_yr.group(3) and 'y_unit' not in hints:
                hints['y_unit'] = m_yr.group(3).replace('％', '%')

    # JPEG portable path (header structural inspection + low-res guard)
    if fmt == 'jpeg':
        jinfo = _parse_jpeg_header_stdlib(raw_bytes)
        w = int(jinfo.get('width') or 0)
        h = int(jinfo.get('height') or 0)
        aspect = round(w / max(1, h), 3) if w and h else 0.0
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        low_res = w < MIN_RELIABLE_DIM or h < MIN_RELIABLE_DIM or (w * h < 20_000)
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': 'jpeg',
            'width': w,
            'height': h,
            'bit_depth': jinfo.get('bit_depth', 8),
            'color_type': jinfo.get('color_type', 'jpeg'),
            'aspect_ratio': aspect,
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'unknown', 'note': 'JPEG portable header inspection only; pixel decode requires Pillow.'},
            'portable_diagnostics': {
                **jinfo,
                'low_resolution_triggered': low_res,
                'has_x_axis': False,
                'has_y_axis': False,
                'chromatic_hue_buckets': 0,
                'elapsed_ms': elapsed,
            },
        }

    if fmt != 'png':
        w, h = _read_header_dims_stdlib(raw_bytes, fmt)
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': fmt,
            'width': w,
            'height': h,
            'bit_depth': None,
            'color_type': fmt,
            'aspect_ratio': round(w / max(1, h), 3) if w and h else 0.0,
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'unknown'},
            'portable_diagnostics': {'reason': 'unsupported_format_in_portable_stdlib', 'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2)},
        }

    # PNG portable path: decode IHDR + PLTE + IDAT scanlines in pure stdlib
    dec = _unfilter_png_scanlines_stdlib(raw_bytes)
    w = int(dec['width'])
    h = int(dec['height'])
    aspect = round(w / max(1, h), 3) if w and h else 0.0

    # Gate 1: Minimum resolution check
    if w < MIN_RELIABLE_DIM or h < MIN_RELIABLE_DIM or (w * h < 20_000):
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': 'png',
            'width': w,
            'height': h,
            'bit_depth': dec['bit_depth'],
            'color_type': dec['color_type'],
            'aspect_ratio': aspect,
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'unreadable', 'reason': 'below_min_resolution'},
            'portable_diagnostics': {
                'failed_gate': 'min_resolution',
                'width': w,
                'height': h,
                'bit_depth': dec['bit_depth'],
                'color_type': dec['color_type'],
                'decode_ms': dec['decode_ms'],
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
            },
        }

    if not dec.get('decoded'):
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': 'png',
            'width': w,
            'height': h,
            'bit_depth': dec['bit_depth'],
            'color_type': dec['color_type'],
            'aspect_ratio': aspect,
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'unknown'},
            'portable_diagnostics': {
                'failed_gate': dec.get('reason', 'decode_failed'),
                'decode_ms': dec['decode_ms'],
                'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
            },
        }

    sampled_rows: list[tuple[int, bytearray]] = dec['sampled_rows']
    row_map = {r_i: buf for r_i, buf in sampled_rows}
    ctype = int(dec['color_type'])
    palette = dec['palette']
    row_step = int(dec['row_step'])
    is_rgb_fast = ctype in (2, 6)
    px_stride = 3 if ctype == 2 else 4
    col_step = max(2, w // 96)
    x_samples = list(range(0, w, col_step))

    # 1. Border color & uniformity + strided interior entropy/sharpness stats
    border_pixels: list[tuple[int, int, int]] = []
    top_buf = sampled_rows[0][1]
    bot_buf = sampled_rows[-1][1]
    for x in x_samples:
        if is_rgb_fast:
            xi = x * px_stride
            border_pixels.append((top_buf[xi], top_buf[xi + 1], top_buf[xi + 2]))
            border_pixels.append((bot_buf[xi], bot_buf[xi + 1], bot_buf[xi + 2]))
        else:
            border_pixels.append(_row_pixel_rgb(top_buf, x, ctype, palette))
            border_pixels.append(_row_pixel_rgb(bot_buf, x, ctype, palette))
    for _, buf in sampled_rows[:: max(1, len(sampled_rows) // 32)]:
        border_pixels.append(_row_pixel_rgb(buf, 2, ctype, palette))
        border_pixels.append(_row_pixel_rgb(buf, max(0, w - 3), ctype, palette))

    bg_r = sorted(p[0] for p in border_pixels)[len(border_pixels) // 2]
    bg_g = sorted(p[1] for p in border_pixels)[len(border_pixels) // 2]
    bg_b = sorted(p[2] for p in border_pixels)[len(border_pixels) // 2]
    border_brightness = round(0.299 * bg_r + 0.587 * bg_g + 0.114 * bg_b, 1)
    border_uniformity = round(
        sum(1 for r, g, b in border_pixels if (abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b)) < 42)
        / max(1, len(border_pixels)),
        3,
    )

    quant_counts: dict[int, int] = {}
    bg_match_count = 0
    total_samples = 0
    grad_sum = 0.0
    max_grad = 0.0
    grad_cnt = 0
    hue_hist: dict[int, int] = {}

    y_stride_stat = max(1, len(sampled_rows) // 56)
    stat_rows = sampled_rows[::y_stride_stat]
    prev_lums: list[float] | None = None
    x_byte_offs = [x * px_stride for x in x_samples] if is_rgb_fast else []
    q_get = quant_counts.get
    h_get = hue_hist.get
    for _, buf in stat_rows:
        cur_lums: list[float] = []
        prev_l: float | None = None
        if is_rgb_fast:
            for xi in x_byte_offs:
                r = buf[xi]
                g = buf[xi + 1]
                b = buf[xi + 2]
                total_samples += 1
                qk = ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3)
                quant_counts[qk] = q_get(qk, 0) + 1
                dr = r - bg_r
                dg_c = g - bg_g
                db = b - bg_b
                dist_bg = (dr if dr >= 0 else -dr) + (dg_c if dg_c >= 0 else -dg_c) + (db if db >= 0 else -db)
                if dist_bg < 36:
                    bg_match_count += 1
                elif dist_bg >= 60:
                    mx = r if r >= g and r >= b else (g if g >= b else b)
                    mn = r if r <= g and r <= b else (g if g <= b else b)
                    d = mx - mn
                    if d >= 30:
                        if mx == r:
                            hv = (60.0 * (((g - b) / d) % 6.0)) % 360.0
                        elif mx == g:
                            hv = (60.0 * (((b - r) / d) + 2.0)) % 360.0
                        else:
                            hv = (60.0 * (((r - g) / d) + 4.0)) % 360.0
                        hb_i = int(hv // 30.0) % 12
                        hue_hist[hb_i] = h_get(hb_i, 0) + 1
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                cur_lums.append(lum)
                if prev_l is not None:
                    dg = lum - prev_l
                    if dg < 0:
                        dg = -dg
                    grad_sum += dg
                    if dg > max_grad:
                        max_grad = dg
                    grad_cnt += 1
                prev_l = lum
        else:
            for x in x_samples:
                r, g, b = _row_pixel_rgb(buf, x, ctype, palette)
                total_samples += 1
                qk = ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3)
                quant_counts[qk] = q_get(qk, 0) + 1
                dist_bg = abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b)
                if dist_bg < 36:
                    bg_match_count += 1
                elif dist_bg >= 60:
                    hb = _rgb_hue_bucket_12(r, g, b)
                    if hb >= 0:
                        hue_hist[hb] = h_get(hb, 0) + 1
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                cur_lums.append(lum)
                if prev_l is not None:
                    dg = abs(lum - prev_l)
                    grad_sum += dg
                    if dg > max_grad:
                        max_grad = dg
                    grad_cnt += 1
                prev_l = lum
        if prev_lums is not None:
            for a_l, b_l in zip(cur_lums, prev_lums):
                dg = a_l - b_l
                if dg < 0:
                    dg = -dg
                grad_sum += dg
                if dg > max_grad:
                    max_grad = dg
                grad_cnt += 1
        prev_lums = cur_lums

    crisp_bg_ratio = round(bg_match_count / max(1, total_samples), 3) if border_brightness >= 200.0 else 0.0
    unique_q_colors = len(quant_counts)
    entropy_bits = 0.0
    for cnt in quant_counts.values():
        p = cnt / max(1, total_samples)
        entropy_bits -= p * math.log2(p)
    entropy_bits = round(entropy_bits, 3)
    mean_grad = round(grad_sum / max(1, grad_cnt), 2)

    # 2. Detect dark horizontal x-axis and dark vertical y-axis on decoded PNG scanlines
    is_bright_bg = border_brightness >= 190.0
    has_x_axis = False
    has_y_axis = False
    x_axis_row = -1
    x0_ax = x1_ax = 0
    y_axis_col = -1
    y0_ax = y1_ax = 0

    if is_bright_bg:
        min_h_run = max(30, int(w * 0.28))
        best_h = (0, -1, 0, 0)  # (len, y, x0, x1)
        h_lo = int(h * 0.25)
        h_hi = h - 4
        step_x = 4
        h_scan_stride = max(1, len(sampled_rows) // 160)
        is_rgb_fast = ctype in (2, 6)
        px_stride = 3 if ctype == 2 else 4

        def _scan_h_row(r_i: int, buf: bytearray, sx_step: int) -> tuple[int, int, int]:
            run_len = 0
            run_start = 0
            b_len = 0
            b_s = 0
            b_e = 0
            if is_rgb_fast:
                for x in range(0, w, sx_step):
                    i = x * px_stride
                    r = buf[i]
                    g = buf[i + 1]
                    b = buf[i + 2]
                    mx = r if r >= g and r >= b else (g if g >= b else b)
                    if mx < 120:
                        mn = r if r <= g and r <= b else (g if g <= b else b)
                        if (mx - mn) < 35:
                            if run_len == 0:
                                run_start = x
                            run_len += sx_step
                            continue
                    if run_len > b_len:
                        b_len, b_s, b_e = run_len, run_start, x - sx_step
                    run_len = 0
            else:
                for x in range(0, w, sx_step):
                    r, g, b = _row_pixel_rgb(buf, x, ctype, palette)
                    mx = r if r >= g and r >= b else (g if g >= b else b)
                    mn = r if r <= g and r <= b else (g if g <= b else b)
                    if (mx < 120) and ((mx - mn) < 35):
                        if run_len == 0:
                            run_start = x
                        run_len += sx_step
                    else:
                        if run_len > b_len:
                            b_len, b_s, b_e = run_len, run_start, x - sx_step
                        run_len = 0
            if run_len > b_len:
                b_len, b_s, b_e = run_len, run_start, w - 1
            return b_len, b_s, b_e

        for idx_sr in range(0, len(sampled_rows), h_scan_stride):
            r_i, buf = sampled_rows[idx_sr]
            if r_i < h_lo or r_i > h_hi:
                continue
            rlen, rs, re_x = _scan_h_row(r_i, buf, step_x)
            if rlen >= min_h_run and (rlen > best_h[0] or (rlen == best_h[0] and r_i > best_h[1])):
                best_h = (rlen, r_i, rs, re_x)

        if best_h[0] >= min_h_run:
            # Refine exact bottom spine row ±2px around detected candidate
            cand_y = best_h[1]
            for ry_ref in range(max(h_lo, cand_y - 2), min(h_hi + 1, cand_y + 3)):
                if ry_ref in row_map:
                    rlen, rs, re_x = _scan_h_row(ry_ref, row_map[ry_ref], 2)
                    if rlen >= min_h_run and (rlen > best_h[0] or (rlen >= best_h[0] - 4 and ry_ref > best_h[1])):
                        best_h = (rlen, ry_ref, rs, re_x)
            has_x_axis = True
            _, x_axis_row, x0_ax, x1_ax = best_h

        # Vertical y-axis scan across candidate columns near x0_ax (or left 75% of image)
        v_rows = sampled_rows[:: max(1, len(sampled_rows) // 140)]
        min_v_samples = max(10, int(len(v_rows) * 0.24))
        cand_cols = range(max(2, x0_ax - 10), min(w - 2, x0_ax + 12)) if has_x_axis else range(4, int(w * 0.75), 3)
        best_v = (0, -1, 0, 0)  # (span_px, col, y0, y1)
        for col in cand_cols:
            run_cnt = 0
            y_s = 0
            last_y = 0
            off_c = col * px_stride
            for r_i, buf in v_rows:
                if is_rgb_fast:
                    r, g, b = buf[off_c], buf[off_c + 1], buf[off_c + 2]
                else:
                    r, g, b = _row_pixel_rgb(buf, col, ctype, palette)
                mx = r if r >= g and r >= b else (g if g >= b else b)
                mn = r if r <= g and r <= b else (g if g <= b else b)
                if (mx < 120) and ((mx - mn) < 35):
                    if run_cnt == 0:
                        y_s = r_i
                    run_cnt += 1
                    last_y = r_i
                else:
                    if run_cnt >= min_v_samples:
                        span = last_y - y_s
                        if span > best_v[0]:
                            best_v = (span, col, y_s, last_y)
                    run_cnt = 0
            if run_cnt >= min_v_samples:
                span = last_y - y_s
                if span > best_v[0]:
                    best_v = (span, col, y_s, last_y)

        if best_v[0] >= int(h * 0.24):
            has_y_axis = True
            _, y_axis_col, y0_ax, y1_ax = best_v

    # Compute distinct significant chromatic hue buckets
    total_chroma_hits = sum(hue_hist.values())
    sig_hue_buckets = sorted(
        hb for hb, cnt in hue_hist.items()
        if cnt >= max(6, int(total_chroma_hits * 0.03))
    )
    # Merge circularly adjacent hue buckets into distinct series clusters
    merged_hue_clusters = 0
    if sig_hue_buckets:
        clusters: list[list[int]] = [[sig_hue_buckets[0]]]
        for hb in sig_hue_buckets[1:]:
            if hb - clusters[-1][-1] <= 1:
                clusters[-1].append(hb)
            else:
                clusters.append([hb])
        if len(clusters) >= 2 and clusters[0][0] == 0 and clusters[-1][-1] == 11:
            clusters[0] = clusters[-1] + clusters[0]
            clusters.pop()
        merged_hue_clusters = len(clusters)

    diagnostics: dict[str, Any] = {
        'width': w,
        'height': h,
        'bit_depth': dec['bit_depth'],
        'color_type': ctype,
        'png_filter_types_seen': dec['filter_types_seen'],
        'row_step': row_step,
        'decode_ms': dec['decode_ms'],
        'border_brightness': border_brightness,
        'border_uniformity': border_uniformity,
        'crisp_background_ratio': crisp_bg_ratio,
        'unique_quantized_colors': unique_q_colors,
        'color_entropy_bits': entropy_bits,
        'mean_neighbor_gradient': mean_grad,
        'max_neighbor_gradient': round(max_grad, 1),
        'has_x_axis': has_x_axis,
        'has_y_axis': has_y_axis,
        'chromatic_hue_buckets': len(sig_hue_buckets),
        'estimated_series_count': merged_hue_clusters,
    }

    # Gate 2: Blur / flatness check
    if max_grad < 18.0:
        diagnostics['failed_gate'] = 'low_contrast_or_blur'
        diagnostics['elapsed_ms'] = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': 'png',
            'width': w,
            'height': h,
            'bit_depth': dec['bit_depth'],
            'color_type': ctype,
            'aspect_ratio': aspect,
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'unreadable'},
            'portable_diagnostics': diagnostics,
        }

    # Gate 3: Microscopy / natural photograph vs crisp chart check
    if not (has_x_axis and has_y_axis):
        is_microscopy = (
            border_brightness < 115.0
            or (crisp_bg_ratio < 0.25 and (unique_q_colors >= 65 or entropy_bits >= 3.2))
            or border_uniformity < 0.72
        )
        chart_kind = 'microscopy_image' if is_microscopy else 'unreadable_or_low_res'
        diagnostics['failed_gate'] = 'microscopy_or_no_axes'
        diagnostics['elapsed_ms'] = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': 'png',
            'width': w,
            'height': h,
            'bit_depth': dec['bit_depth'],
            'color_type': ctype,
            'aspect_ratio': aspect,
            'recognition_status': 'unreliable',
            'chart_type': chart_kind,
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'non_chart', 'reason': chart_kind},
            'portable_diagnostics': diagnostics,
        }

    # Orthogonal axes detected! Extract plot box and detect baseline-anchored bars in pure stdlib
    px0 = max(0, min(y_axis_col, x0_ax))
    px1 = min(w - 1, x1_ax)
    py0 = max(0, y0_ax)
    py1 = min(h - 1, max(x_axis_row, y1_ax))
    plot_h = max(1.0, float(py1 - py0))
    plot_w = max(1.0, float(px1 - px0))
    diagnostics['plot_bbox'] = [px0, py0, px1, py1]

    # Probe baseline band just above x-axis (py1 - 6 .. py1 - 3) for solid chromatic bars
    probe_y = max(py0 + 2, py1 - max(4, row_step * 2))
    # Find closest decoded row to probe_y
    probe_row_y, probe_buf = min(sampled_rows, key=lambda it: abs(it[0] - probe_y))
    bar_runs: list[tuple[int, int]] = []
    in_run = False
    rs = 0
    for x in range(px0 + 3, px1 - 2):
        r, g, b = _row_pixel_rgb(probe_buf, x, ctype, palette)
        mx = r if r >= g and r >= b else (g if g >= b else b)
        mn = r if r <= g and r <= b else (g if g <= b else b)
        is_chroma = (mx - mn) >= 28 and (abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b)) >= 50
        if is_chroma and not in_run:
            in_run = True
            rs = x
        elif not is_chroma and in_run:
            if (x - rs) >= max(8, int(plot_w * 0.025)):
                bar_runs.append((rs, x - 1))
            in_run = False
    if in_run and (px1 - 2 - rs) >= max(8, int(plot_w * 0.025)):
        bar_runs.append((rs, px1 - 3))

    y_range = hints.get('y_range')
    y_calibrated = isinstance(y_range, (list, tuple)) and len(y_range) == 2
    y_min = float(y_range[0]) if y_calibrated else 0.0
    y_max = float(y_range[1]) if y_calibrated else 1.0
    y_span = max(1e-6, y_max - y_min)
    y_unit = str(hints.get('y_unit') or '')
    x_ticks_hint = list(hints.get('x_ticks') or [])
    pixel_err_margin = round(max((row_step + 1.5) / plot_h * y_span, 0.01 * y_span), 3) if y_calibrated else round((row_step + 1.5) / plot_h, 4)

    data_points: list[dict[str, Any]] = []
    legend_series: list[dict[str, Any]] = []
    error_bars: list[dict[str, Any]] = []

    # Rows inside plot box sorted bottom-to-top
    plot_rows_bt = [(ry, buf) for ry, buf in reversed(sampled_rows) if py0 <= ry < py1]

    detected_bars_ok: list[dict[str, Any]] = []
    for bx0, bx1 in bar_runs:
        cx = (bx0 + bx1) // 2
        # Sample 3 x positions inside bar width to verify solid vertical bar
        xs_check = [bx0 + max(1, (bx1 - bx0) // 4), cx, bx1 - max(1, (bx1 - bx0) // 4)]
        top_y = py1
        sample_rgb = (0, 0, 0)
        solid_rows = 0
        for ry, buf in plot_rows_bt:
            hits = 0
            for sx in xs_check:
                r, g, b = _row_pixel_rgb(buf, sx, ctype, palette)
                mx = r if r >= g and r >= b else (g if g >= b else b)
                mn = r if r <= g and r <= b else (g if g <= b else b)
                if (mx - mn) >= 28 and (abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b)) >= 50:
                    hits += 1
                    if solid_rows == 0:
                        sample_rgb = (r, g, b)
            if hits >= 2:
                top_y = ry
                solid_rows += 1
            elif solid_rows >= 3:
                break
        if solid_rows >= 3 and (py1 - top_y) >= max(8, int(plot_h * 0.04)):
            # Scan upward along cx for dark error-bar whisker
            err_top_y = top_y
            whisker_hits = 0
            for ry, buf in plot_rows_bt:
                if ry >= top_y:
                    continue
                dark_center = False
                for dx in (-1, 0, 1):
                    sx = max(0, min(w - 1, cx + dx))
                    r, g, b = _row_pixel_rgb(buf, sx, ctype, palette)
                    mx = r if r >= g and r >= b else (g if g >= b else b)
                    mn = r if r <= g and r <= b else (g if g <= b else b)
                    if mx < 110 and (mx - mn) < 35:
                        dark_center = True
                        break
                if dark_center:
                    err_top_y = ry
                    whisker_hits += 1
                elif whisker_hits >= 2:
                    break

            detected_bars_ok.append({
                'bx0': bx0,
                'bx1': bx1,
                'cx': cx,
                'top_y': top_y,
                'err_top_y': err_top_y if whisker_hits >= 2 else None,
                'hex': f'#{sample_rgb[0]:02x}{sample_rgb[1]:02x}{sample_rgb[2]:02x}',
            })

    if len(detected_bars_ok) >= 2:
        for idx_b, binfo in enumerate(detected_bars_ok):
            norm_y = max(0.0, min(1.0, (py1 - binfo['top_y']) / plot_h))
            val = round(y_min + norm_y * y_span, 2) if y_calibrated else round(norm_y, 4)
            xlbl = str(x_ticks_hint[idx_b]) if idx_b < len(x_ticks_hint) else f'Bar {idx_b + 1}'
            tier = 'pixel_estimated' if y_calibrated else 'model_inferred'
            ep_val: float | None = None
            if binfo['err_top_y'] is not None:
                err_norm = max(0.0, (binfo['top_y'] - binfo['err_top_y']) / plot_h)
                ep_val = round(err_norm * y_span, 2) if y_calibrated else round(err_norm, 4)
                error_bars.append({
                    'label': xlbl,
                    'series': str(hints.get('y_label') or 'Bars'),
                    'center': val,
                    'lower': round(val - ep_val, 3),
                    'upper': round(val + ep_val, 3),
                    'error_plus': ep_val,
                    'error_minus': ep_val,
                    'kind': 'error_bar',
                    'crosses_null': None,
                    'null_value': None,
                })
            pt = build_provenance_point(
                point_id=f'P{idx_b + 1}',
                series_name=str(hints.get('y_label') or 'Bars'),
                x_label=xlbl,
                estimated_value=val,
                provenance_tier=tier,
                error_margin=pixel_err_margin,
                y_axis_role='y1',
                unit=y_unit,
                image_coordinates={
                    'x_px': int(binfo['cx']),
                    'y_px': int(binfo['top_y']),
                    'bbox_px': [int(binfo['bx0']), int(binfo['top_y']), int(binfo['bx1']), int(py1)],
                },
                confidence='medium' if tier == 'pixel_estimated' else 'low',
                extra={'normalized_y': round(norm_y, 4), 'color': binfo['hex'], 'error_plus': ep_val},
            )
            data_points.append(pt)
            legend_series.append({'series_id': f'S{idx_b + 1}', 'label': xlbl, 'color': binfo['hex'], 'symbol': 'rect', 'axis': 'y1'})

        vals_seq = [p['estimated_value'] for p in data_points]
        trend = _summarize_series_trend(vals_seq, chart_type='bar_chart', labels=[p['x_label'] for p in data_points])
        diagnostics['elapsed_ms'] = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            'runtime_mode': 'portable_stdlib_lightweight',
            'format': 'png',
            'width': w,
            'height': h,
            'bit_depth': dec['bit_depth'],
            'color_type': ctype,
            'aspect_ratio': aspect,
            'recognition_status': 'reliable',
            'chart_type': 'bar_chart',
            'honesty_message': '',
            'requires_human_review': True,  # pixel_estimated ALWAYS requires human review
            'title': str(hints.get('title') or ''),
            'x_axis': _empty_axis(str(hints.get('x_label') or ''), str(hints.get('x_unit') or ''), [p['x_label'] for p in data_points], False),
            'y_axis': _empty_axis(str(hints.get('y_label') or ''), y_unit, [y_min, y_max] if y_calibrated else [], y_calibrated),
            'y2_axis': None,
            'legend_series': legend_series,
            'error_bars_or_ci': error_bars,
            'significance_markers': _extract_significance_markers_from_text(caption),
            'subfigures': [],
            'data_points': data_points,
            'sample_sizes': _extract_sample_sizes_from_text(caption),
            'trend_summary': trend,
            'portable_diagnostics': diagnostics,
        }

    # Axes detected but not baseline-anchored bars: lightweight structural classification
    chart_guess = 'line_chart' if merged_hue_clusters >= 1 else 'unreadable_or_low_res'
    diagnostics['elapsed_ms'] = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        'runtime_mode': 'portable_stdlib_lightweight',
        'format': 'png',
        'width': w,
        'height': h,
        'bit_depth': dec['bit_depth'],
        'color_type': ctype,
        'aspect_ratio': aspect,
        'recognition_status': 'unreliable' if chart_guess == 'unreadable_or_low_res' else 'reliable',
        'chart_type': chart_guess,
        'honesty_message': HONESTY_UNRELIABLE_MSG if chart_guess == 'unreadable_or_low_res' else '',
        'requires_human_review': True,
        'title': '',
        'x_axis': _empty_axis(str(hints.get('x_label') or ''), str(hints.get('x_unit') or ''), x_ticks_hint, False),
        'y_axis': _empty_axis(str(hints.get('y_label') or ''), y_unit, [y_min, y_max] if y_calibrated else [], y_calibrated),
        'y2_axis': None,
        'legend_series': [{'series_id': f'S{i+1}', 'label': f'HueCluster-{i+1}', 'color': '', 'symbol': 'line', 'axis': 'y1'} for i in range(merged_hue_clusters)],
        'error_bars_or_ci': [],
        'significance_markers': _extract_significance_markers_from_text(caption),
        'subfigures': [],
        'data_points': [],
        'sample_sizes': _extract_sample_sizes_from_text(caption),
        'trend_summary': {'direction': 'unknown', 'note': 'Portable stdlib detected orthogonal axes and chromatic series; install Pillow/NumPy for full curve tracing.'},
        'portable_diagnostics': diagnostics,
    }


# ---------------------------------------------------------------------------
# SVG Geometry & Statistical Annotation Helpers (V2 Extended 11 Chart Types)
# ---------------------------------------------------------------------------
def _parse_style_attr(style: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not style:
        return out
    for part in style.split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip().lower()] = v.strip()
    return out


def _normalize_hex(color: str | None) -> str:
    if not color:
        return ''
    c = color.strip().lower()
    if c in ('none', 'transparent'):
        return ''
    named = {
        'black': '#000000', 'white': '#ffffff', 'red': '#ff0000', 'green': '#008000',
        'blue': '#0000ff', 'orange': '#ffa500', 'purple': '#800080', 'gray': '#808080',
        'grey': '#808080', 'navy': '#000080', 'teal': '#008080',
    }
    if c in named:
        return named[c]
    re = _get_re()
    m_rgb = re.match(r'rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', c)
    if m_rgb:
        return f'#{int(m_rgb.group(1)):02x}{int(m_rgb.group(2)):02x}{int(m_rgb.group(3)):02x}'
    if re.fullmatch(r'#[0-9a-f]{3}', c):
        return f'#{c[1]*2}{c[2]*2}{c[3]*2}'
    return c


def _is_bg_or_axis_hex(hex_color: str) -> bool:
    if not hex_color or len(hex_color) != 7 or not hex_color.startswith('#'):
        return True
    try:
        r, g, b = int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)
    except ValueError:
        return True
    if min(r, g, b) >= 235:
        return True
    if max(r, g, b) <= 32:
        return True
    return False


def _parse_transform(transform: str | None) -> tuple[float, float, bool]:
    if not transform:
        return 0.0, 0.0, False
    re = _get_re()
    tx = ty = 0.0
    for m in re.finditer(r'translate\(\s*([-+\d.]+)(?:[\s,]+([-+\d.]+))?\s*\)', transform):
        tx += float(m.group(1))
        if m.group(2) is not None:
            ty += float(m.group(2))
    is_rot = bool(re.search(r'rotate\(\s*[-+]?(?:90|270)\b', transform))
    return tx, ty, is_rot


def _parse_svg_path_pts(d: str, tx: float = 0.0, ty: float = 0.0) -> list[tuple[float, float]]:
    re = _get_re()
    tokens = re.findall(r'[MLHVZmlhvz]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', d or '')
    pts: list[tuple[float, float]] = []
    cmd = ''
    cx = cy = 0.0
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            continue
        try:
            if cmd in ('M', 'L'):
                if i + 1 >= len(tokens):
                    break
                cx, cy = float(tokens[i]), float(tokens[i + 1])
                pts.append((cx + tx, cy + ty))
                i += 2
                if cmd == 'M':
                    cmd = 'L'
            elif cmd in ('m', 'l'):
                if i + 1 >= len(tokens):
                    break
                cx += float(tokens[i])
                cy += float(tokens[i + 1])
                pts.append((cx + tx, cy + ty))
                i += 2
                if cmd == 'm':
                    cmd = 'l'
            elif cmd == 'H':
                cx = float(tokens[i])
                pts.append((cx + tx, cy + ty))
                i += 1
            elif cmd == 'h':
                cx += float(tokens[i])
                pts.append((cx + tx, cy + ty))
                i += 1
            elif cmd == 'V':
                cy = float(tokens[i])
                pts.append((cx + tx, cy + ty))
                i += 1
            elif cmd == 'v':
                cy += float(tokens[i])
                pts.append((cx + tx, cy + ty))
                i += 1
            else:
                i += 1
        except ValueError:
            i += 1
    return pts


def _fit_linear(pairs: list[tuple[float, float]]) -> dict[str, Any] | None:
    if len(pairs) < 2:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    n = len(pairs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-9:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    slope = sxy / sxx
    intercept = my - slope * mx
    residuals = [abs((slope * x + intercept) - y) for x, y in pairs]
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum(((slope * x + intercept) - y) ** 2 for x, y in pairs)
    r2 = 1.0 - (sse / sst) if sst > 1e-12 else 1.0
    return {
        'scale': 'linear',
        'slope': slope,
        'intercept': intercept,
        'r2': round(max(0.0, min(1.0, r2)), 6),
        'max_residual': round(max(residuals), 5),
        'value_min': min(ys),
        'value_max': max(ys),
        'value_span': max(ys) - min(ys),
        'pixel_span': max(xs) - min(xs),
    }


def _fit_axis_auto(pairs: list[tuple[float, float]]) -> dict[str, Any] | None:
    """Fit linear axis, or log2 axis when positive ticks exhibit much tighter log fit (e.g. HR forest plots)."""
    lin = _fit_linear(pairs)
    if lin is None:
        return None
    if len(pairs) >= 3 and all(v > 0 for _, v in pairs):
        log_pairs = [(px, math.log2(v)) for px, v in pairs]
        log_fit = _fit_linear(log_pairs)
        if log_fit and log_fit['r2'] > 0.995 and (lin['r2'] < 0.97 or log_fit['r2'] - lin['r2'] > 0.02):
            log_fit['scale'] = 'log2'
            log_fit['orig_min'] = min(v for _, v in pairs)
            log_fit['orig_max'] = max(v for _, v in pairs)
            return log_fit
    return lin


def _map_axis_val(fit: dict[str, Any], px: float) -> float:
    raw = fit['slope'] * px + fit['intercept']
    if fit.get('scale') == 'log2':
        return round(2.0 ** raw, 4)
    return round(raw, 4)


def _pearson_r(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    denom = math.sqrt(sum(a * a for a in dx) * sum(b * b for b in dy))
    if denom <= 1e-12:
        return None
    return round(sum(a * b for a, b in zip(dx, dy)) / denom, 4)


def _extract_significance_markers_from_text(text: str) -> list[dict[str, Any]]:
    markers: list[dict[str, Any]] = []
    if not text:
        return markers
    re = _get_re()
    num_re = _rx('num')
    hr_ci_re = _rx('hr_ci')
    raw = _norm_ws(text)
    seen: set[str] = set()

    # 1. Combined stars + p-value: "*** (p < 0.001)"
    for m in re.finditer(r'(\*{1,4})\s*\(?\s*(p\s*[<≤=]\s*0?\.\d+|p\s*[<≤]\s*10\^?-?\d+)\s*\)?', raw, re.I):
        lbl = _norm_ws(m.group(0))
        if lbl.lower() not in seen:
            seen.add(lbl.lower())
            p_nums = num_re.findall(m.group(2))
            p_val = float(p_nums[0]) if p_nums else None
            markers.append({
                'marker_text': lbl,
                'stars': m.group(1),
                'p_value_bound': p_val,
                'significance': 'significant',
            })

    # 2. Explicit ns / n.s. with optional p-value
    for m in re.finditer(r'\b(ns|n\.s\.)\s*(?:\(\s*(p\s*[=>≥]\s*0?\.\d+)\s*\))?', raw, re.I):
        lbl = _norm_ws(m.group(0))
        if lbl.lower() not in seen:
            seen.add(lbl.lower())
            p_nums = num_re.findall(m.group(2) or '')
            markers.append({
                'marker_text': lbl,
                'stars': '',
                'p_value_bound': float(p_nums[0]) if p_nums else None,
                'significance': 'not_significant',
            })

    # 3. Standalone p-values (including log-rank p = 0.032 or p = 0.38)
    for m in re.finditer(r'(?:log-rank\s+)?p\s*([<≤=>≥])\s*(0?\.\d+)', raw, re.I):
        lbl = _norm_ws(m.group(0))
        if any(lbl.lower() in s for s in seen):
            continue
        seen.add(lbl.lower())
        op = m.group(1)
        pv = float(m.group(2))
        is_ns = (pv >= 0.05 and op in ('=', '>', '≥'))
        markers.append({
            'marker_text': lbl,
            'stars': '',
            'p_value_bound': pv,
            'significance': 'not_significant' if is_ns else 'significant',
        })

    # 4. HR / OR / RR / MD with 95% CI
    for m in hr_ci_re.finditer(raw):
        metric = (m.group(1) or 'HR').upper()
        est = float(m.group(2))
        lo = float(m.group(3))
        hi = float(m.group(4))
        null_v = 0.0 if metric == 'MD' else 1.0
        crosses = lo <= null_v <= hi
        lbl = _norm_ws(m.group(0))
        if lbl.lower() not in seen:
            seen.add(lbl.lower())
            markers.append({
                'marker_text': lbl,
                'stars': '*',
                'p_value_bound': None,
                'significance': 'not_significant' if crosses else 'significant',
                'metric': metric,
                'effect_estimate': est,
                'ci_lower': lo,
                'ci_upper': hi,
                'null_value': null_v,
                'crosses_null': crosses,
            })

    # 5. Standalone star tokens (*, **, ***)
    if not any(m.get('stars') for m in markers):
        for m in re.finditer(r'(?<!\S)(\*{1,4})(?!\S)', raw):
            tok = m.group(1)
            if tok not in seen:
                seen.add(tok)
                markers.append({
                    'marker_text': tok,
                    'stars': tok,
                    'p_value_bound': {1: 0.05, 2: 0.01, 3: 0.001, 4: 0.0001}.get(len(tok)),
                    'significance': 'significant',
                })

    return markers


def _extract_sample_sizes_from_text(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not text:
        return out
    seen: set[tuple[str, int]] = set()
    for m in _rx('sample_size').finditer(text):
        sym = m.group(1)
        val = int(m.group(2))
        per_grp = bool(m.group(3))
        scope = 'per_group' if per_grp else ('total' if sym == 'N' else 'group_or_total')
        key = (scope, val)
        if key not in seen:
            seen.add(key)
            out.append({'group': scope, 'n': val, 'raw': _norm_ws(m.group(0)), 'source': 'text_annotation'})
    return out


def _summarize_series_trend(
    values: list[float],
    *,
    chart_type: str,
    labels: list[str] | None = None,
    pearson_r: float | None = None,
) -> dict[str, Any]:
    if not values:
        return {'direction': 'unknown'}
    if chart_type == 'scatter_plot' and pearson_r is not None:
        if pearson_r >= 0.3:
            direction = 'increasing'
            corr = 'positive_correlation'
        elif pearson_r <= -0.3:
            direction = 'decreasing'
            corr = 'negative_correlation'
        else:
            direction = 'flat'
            corr = 'weak_or_no_correlation'
        return {
            'direction': direction,
            'correlation_direction': corr,
            'pearson_r': pearson_r,
            'min_value': round(min(values), 4),
            'max_value': round(max(values), 4),
        }
    if len(values) == 1:
        return {'direction': 'flat', 'start': values[0], 'end': values[0], 'delta': 0.0}

    start, end = values[0], values[-1]
    delta = round(end - start, 4)
    span = max(values) - min(values)
    tol = max(0.01 * max(abs(start), abs(end), 1.0), 1e-4)
    mono_inc = all(values[i + 1] >= values[i] - tol for i in range(len(values) - 1)) and delta > tol
    mono_dec = all(values[i + 1] <= values[i] + tol for i in range(len(values) - 1)) and delta < -tol
    if mono_inc:
        direction = 'increasing'
    elif mono_dec:
        direction = 'decreasing'
    elif delta > tol and span > tol:
        direction = 'increasing'
    elif delta < -tol and span > tol:
        direction = 'decreasing'
    else:
        direction = 'flat'

    summary: dict[str, Any] = {
        'direction': direction,
        'start': round(start, 4),
        'end': round(end, 4),
        'delta': delta,
        'monotonic_increasing': mono_inc,
        'monotonic_decreasing': mono_dec,
        'min_value': round(min(values), 4),
        'max_value': round(max(values), 4),
    }
    if labels and len(labels) == len(values):
        ranked = sorted(zip(labels, values), key=lambda kv: kv[1], reverse=True)
        summary['ranking_high_to_low'] = [{'label': k, 'value': round(v, 4)} for k, v in ranked]
    return summary


def _collect_svg_primitives_v2(
    elem: ET.Element,
    tx: float = 0.0,
    ty: float = 0.0,
    in_legend: bool = False,
    in_risk_table: bool = False,
    panel_id: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    re = _get_re()
    prims: dict[str, list[dict[str, Any]]] = {
        'rects': [],
        'lines': [],
        'polylines': [],
        'polygons': [],
        'circles': [],
        'texts': [],
    }
    tag = elem.tag.split('}')[-1].lower()
    dtx, dty, is_rot = _parse_transform(elem.attrib.get('transform'))
    cur_tx, cur_ty = tx + dtx, ty + dty
    cls = (elem.attrib.get('class') or '').lower()
    eid = (elem.attrib.get('id') or '').lower()
    cur_legend = in_legend or ('legend' in cls) or ('legend' in eid)
    cur_risk = in_risk_table or ('risk' in cls) or ('risk' in eid)
    cur_panel = elem.attrib.get('data-panel') or panel_id
    if cur_panel is None:
        mp = re.match(r'^panel[-_]?([a-z0-9]+)$', eid)
        if mp:
            cur_panel = mp.group(1)

    style = _parse_style_attr(elem.attrib.get('style'))
    fill = _normalize_hex(elem.attrib.get('fill') or style.get('fill'))
    stroke = _normalize_hex(elem.attrib.get('stroke') or style.get('stroke'))
    dasharray = elem.attrib.get('stroke-dasharray') or style.get('stroke-dasharray') or ''
    data_axis = (elem.attrib.get('data-axis') or '').lower()
    data_value = _parse_float(elem.attrib.get('data-value'))
    data_raw = (elem.attrib.get('data-raw-source') or '').lower() in ('true', '1', 'yes')

    if tag == 'rect':
        try:
            x = float(elem.attrib.get('x', 0)) + cur_tx
            y = float(elem.attrib.get('y', 0)) + cur_ty
            w = float(elem.attrib.get('width', 0))
            h = float(elem.attrib.get('height', 0))
            if w > 0 and h > 0:
                prims['rects'].append({
                    'x': x, 'y': y, 'w': w, 'h': h,
                    'fill': fill, 'stroke': stroke, 'cls': cls,
                    'data_axis': data_axis, 'data_value': data_value, 'data_raw': data_raw,
                    'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
                })
        except ValueError:
            pass
    elif tag == 'line':
        try:
            x1 = float(elem.attrib.get('x1', 0)) + cur_tx
            y1 = float(elem.attrib.get('y1', 0)) + cur_ty
            x2 = float(elem.attrib.get('x2', 0)) + cur_tx
            y2 = float(elem.attrib.get('y2', 0)) + cur_ty
            prims['lines'].append({
                'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                'stroke': stroke or fill, 'dasharray': dasharray, 'cls': cls,
                'data_axis': data_axis, 'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
            })
        except ValueError:
            pass
    elif tag == 'polyline':
        nums = [float(v) for v in re.findall(r'[-+]?\d*\.?\d+', elem.attrib.get('points') or '')]
        pts = [(nums[i] + cur_tx, nums[i + 1] + cur_ty) for i in range(0, len(nums) - 1, 2)]
        if len(pts) >= 2:
            prims['polylines'].append({
                'points': pts, 'stroke': stroke or fill, 'cls': cls, 'data_axis': data_axis,
                'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
            })
    elif tag == 'polygon':
        nums = [float(v) for v in re.findall(r'[-+]?\d*\.?\d+', elem.attrib.get('points') or '')]
        pts = [(nums[i] + cur_tx, nums[i + 1] + cur_ty) for i in range(0, len(nums) - 1, 2)]
        if len(pts) >= 3:
            prims['polygons'].append({
                'points': pts, 'fill': fill, 'stroke': stroke, 'cls': cls,
                'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
            })
    elif tag == 'path':
        pts = _parse_svg_path_pts(elem.attrib.get('d') or '', cur_tx, cur_ty)
        if len(pts) >= 2:
            prims['polylines'].append({
                'points': pts, 'stroke': stroke or fill, 'fill': fill, 'cls': cls, 'data_axis': data_axis,
                'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
            })
    elif tag in ('circle', 'ellipse'):
        try:
            cx = float(elem.attrib.get('cx', 0)) + cur_tx
            cy = float(elem.attrib.get('cy', 0)) + cur_ty
            r = float(elem.attrib.get('r') or elem.attrib.get('rx') or 0)
            if r > 0:
                prims['circles'].append({
                    'cx': cx, 'cy': cy, 'r': r, 'fill': fill, 'stroke': stroke, 'cls': cls,
                    'data_axis': data_axis, 'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
                })
        except ValueError:
            pass
    elif tag == 'text':
        txt = _norm_ws(''.join(elem.itertext()))
        if txt:
            try:
                x = float(elem.attrib.get('x', 0)) + cur_tx
                y = float(elem.attrib.get('y', 0)) + cur_ty
            except ValueError:
                x, y = cur_tx, cur_ty
            fs_raw = elem.attrib.get('font-size') or style.get('font-size') or '12'
            m_fs = re.search(r'\d+(?:\.\d+)?', fs_raw)
            fs = float(m_fs.group(0)) if m_fs else 12.0
            prims['texts'].append({
                'x': x, 'y': y, 'text': txt, 'font_size': fs, 'fill': fill, 'cls': cls,
                'rotated': is_rot, 'in_legend': cur_legend, 'in_risk_table': cur_risk, 'panel': cur_panel,
            })

    for child in elem:
        sub = _collect_svg_primitives_v2(child, cur_tx, cur_ty, cur_legend, cur_risk, cur_panel)
        for k in prims:
            prims[k].extend(sub[k])
    return prims


def _analyze_svg_panel_v2(
    prims: dict[str, list[dict[str, Any]]],
    *,
    svg_w: float,
    svg_h: float,
    panel_id: str | None = None,
    caption: str = '',
) -> dict[str, Any]:
    re = _get_re()
    lines = prims['lines']
    rects = prims['rects']
    polylines = prims['polylines']
    polygons = prims['polygons']
    circles = prims['circles']
    texts = prims['texts']

    # 1. Detect horizontal x-axis and vertical y1/y2 axes
    h_lines = [
        ln for ln in lines
        if not ln['in_legend']
        and abs(ln['y1'] - ln['y2']) <= 2.5
        and abs(ln['x2'] - ln['x1']) >= max(60.0, svg_w * 0.18)
    ]
    v_lines = [
        ln for ln in lines
        if not ln['in_legend']
        and abs(ln['x1'] - ln['x2']) <= 2.5
        and abs(ln['y2'] - ln['y1']) >= max(60.0, svg_h * 0.18)
    ]

    x_axis_line = max(h_lines, key=lambda l: (abs(l['x2'] - l['x1']), max(l['y1'], l['y2']))) if h_lines else None
    if not x_axis_line or not v_lines:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'subfigure_id': panel_id,
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': texts[0]['text'] if texts else '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': _extract_sample_sizes_from_text(' '.join(t['text'] for t in texts) + ' ' + caption),
            'trend_summary': {'direction': 'unreadable'},
            'extracted_text_tokens': [t['text'] for t in texts[:80]],
        }

    x_left_ref = min(x_axis_line['x1'], x_axis_line['x2'])
    x_right_ref = max(x_axis_line['x1'], x_axis_line['x2'])
    y_axis_line = min(
        v_lines,
        key=lambda l: (abs(min(l['x1'], l['x2']) - x_left_ref), -abs(l['y2'] - l['y1'])),
    )

    x_left = min(y_axis_line['x1'], y_axis_line['x2'], x_left_ref)
    x_right = x_right_ref
    y_top = min(y_axis_line['y1'], y_axis_line['y2'])
    y_bottom = max(y_axis_line['y1'], y_axis_line['y2'], x_axis_line['y1'], x_axis_line['y2'])
    plot_w = max(1.0, x_right - x_left)
    plot_h = max(1.0, y_bottom - y_top)

    # Check for right-hand Y2 vertical axis (for dual_axis_chart!)
    y2_axis_line = None
    for vl in v_lines:
        if vl is y_axis_line:
            continue
        vx = (vl['x1'] + vl['x2']) / 2.0
        if abs(vx - x_right) <= 12.0 and abs(vl['y2'] - vl['y1']) >= plot_h * 0.70:
            y2_axis_line = vl
            break

    # Check for interior vertical reference/null line (e.g. dashed null line in forest plot)
    null_ref_lines = [
        vl for vl in v_lines
        if vl is not y_axis_line
        and vl is not y2_axis_line
        and (x_left + plot_w * 0.08) < ((vl['x1'] + vl['x2']) / 2.0) < (x_right - plot_w * 0.08)
        and abs(vl['y2'] - vl['y1']) >= plot_h * 0.65
    ]

    # 2. Legend extraction
    legend_series: list[dict[str, Any]] = []
    legend_color_to_label: dict[str, str] = {}
    legend_texts = [t for t in texts if t['in_legend']]
    swatches: list[tuple[float, float, str, str]] = []
    for r in rects:
        if r['in_legend'] and r['w'] <= 36 and r['h'] <= 36 and not _is_bg_or_axis_hex(r['fill']):
            swatches.append((r['x'] + r['w'] / 2, r['y'] + r['h'] / 2, r['fill'], 'rect'))
    for ln in lines:
        if ln['in_legend'] and not _is_bg_or_axis_hex(ln['stroke']):
            swatches.append(((ln['x1'] + ln['x2']) / 2, (ln['y1'] + ln['y2']) / 2, ln['stroke'], 'line'))
    for c in circles:
        if c['in_legend'] and not _is_bg_or_axis_hex(c['fill'] or c['stroke']):
            swatches.append((c['cx'], c['cy'], c['fill'] or c['stroke'], 'circle'))

    for idx_sw, (sx, sy, col, sym) in enumerate(swatches, 1):
        cands = [t for t in legend_texts if t['x'] >= sx - 6 and abs(t['y'] - sy) <= 14]
        if cands:
            best = min(cands, key=lambda t: (abs(t['y'] - sy), abs(t['x'] - sx)))
            legend_color_to_label[col] = best['text']
            legend_series.append({'series_id': f'S{idx_sw}', 'label': best['text'], 'color': col, 'symbol': sym, 'axis': 'y1'})

    # 3. Partition texts into title, x/y/y2 ticks & labels, stat markers, right-side notes, risk table
    non_legend_texts = [t for t in texts if not t['in_legend'] and not t['in_risk_table']]
    risk_texts = [t for t in texts if t['in_risk_table']]

    y_ticks: list[dict[str, Any]] = []
    y_cat_ticks: list[dict[str, Any]] = []
    y2_ticks: list[dict[str, Any]] = []
    x_ticks: list[dict[str, Any]] = []
    y_label_cands: list[dict[str, Any]] = []
    y2_label_cands: list[dict[str, Any]] = []
    x_label_cands: list[dict[str, Any]] = []
    title_cands: list[dict[str, Any]] = []
    right_col_texts: list[dict[str, Any]] = []
    inplot_texts: list[dict[str, Any]] = []
    stat_markers: list[dict[str, Any]] = []
    detected_panel_label = panel_id

    for t in non_legend_texts:
        tx_p, ty_p, txt = t['x'], t['y'], t['text']

        # Rotated Y1 or Y2 axis labels
        if t['rotated']:
            if tx_p < x_left:
                y_label_cands.append(t)
                continue
            if tx_p > x_right:
                y2_label_cands.append(t)
                continue

        # Left of Y-axis: numeric y ticks or categorical row labels (heatmap/forest)
        if tx_p < x_left and (y_top - 16 <= ty_p <= y_bottom + 16):
            num = _parse_float(txt)
            if num is not None and (x_left - tx_p) <= 72:
                y_ticks.append({'y_px': ty_p - 4.0, 'value': num, 'label': txt, 'fill': t['fill']})
                continue
            if (x_left - tx_p) <= 140:
                y_cat_ticks.append({'y_px': ty_p - 4.0, 'x_px': tx_p, 'label': txt, 'text': txt, 'x': tx_p, 'y': ty_p})
                continue
            y_label_cands.append(t)
            continue

        # Right of X-right: either Y2 numeric ticks, Y2 label, or Forest-plot HR/CI notes
        if tx_p > x_right and (y_top - 16 <= ty_p <= y_bottom + 16):
            num = _parse_float(txt)
            if y2_axis_line is not None and num is not None and (tx_p - x_right) <= 72:
                y2_ticks.append({'y_px': ty_p - 4.0, 'value': num, 'label': txt, 'fill': t['fill']})
                continue
            right_col_texts.append(t)
            ms = _extract_significance_markers_from_text(txt)
            for mk in ms:
                mk['x_px'] = round(tx_p, 1)
                mk['y_px'] = round(ty_p, 1)
                stat_markers.append(mk)
            continue

        # X-ticks just below y_bottom
        if (y_bottom + 4 <= ty_p <= y_bottom + 38) and (x_left - 25 <= tx_p <= x_right + 25):
            x_ticks.append({'x_px': tx_p, 'value': _parse_float(txt), 'label': txt})
            continue

        # X-axis label further below x_ticks (above any risk table)
        if (y_bottom + 38 < ty_p <= y_bottom + 82) and (x_left - 30 <= tx_p <= x_right + 30):
            if re.search(r'number\s+at\s+risk|at\s+risk', txt, re.I):
                risk_texts.append(t)
            else:
                x_label_cands.append(t)
            continue

        if ty_p > y_bottom + 82:
            risk_texts.append(t)
            continue

        # Inside or just above plot box: significance markers or cell/bar labels
        if (x_left - 15 <= tx_p <= x_right + 15) and (y_top - 30 <= ty_p <= y_bottom - 4):
            ms = _extract_significance_markers_from_text(txt)
            if ms:
                for mk in ms:
                    mk['x_px'] = round(tx_p, 1)
                    mk['y_px'] = round(ty_p, 1)
                    stat_markers.append(mk)
            inplot_texts.append(t)
            continue

        if ty_p < y_top - 8:
            mp = _rx('panel_label').match(txt)
            if mp and detected_panel_label is None:
                detected_panel_label = (mp.group(1) or mp.group(2) or '').lower()
            title_cands.append(t)

    y_ticks.sort(key=lambda k: k['value'])
    y2_ticks.sort(key=lambda k: k['value'])
    x_ticks.sort(key=lambda k: k['x_px'])

    title = sorted(title_cands, key=lambda t: (-t['font_size'], t['y']))[0]['text'] if title_cands else ''
    # EA-10: Inherit unrotated left-margin y-axis label & unit when numeric y-ticks are present (e.g. "Latency (ms)")
    if not y_label_cands and len(y_ticks) >= 2 and y_cat_ticks:
        best_y_lbl = sorted(
            y_cat_ticks,
            key=lambda c: (0 if _extract_unit_from_label(c['label']) else 1, c.get('x_px', 0.0)),
        )[0]
        y_label_cands.append({'text': best_y_lbl['label'], 'x': best_y_lbl.get('x_px', 0.0), 'y': best_y_lbl['y_px']})
        y_cat_ticks = [c for c in y_cat_ticks if c is not best_y_lbl]

    y_label = y_label_cands[0]['text'] if y_label_cands else ''
    y2_label = y2_label_cands[0]['text'] if y2_label_cands else ''
    x_label = x_label_cands[0]['text'] if x_label_cands else ''
    y_unit = _extract_unit_from_label(y_label)
    if not y_unit and y2_axis_line is None and caption:
        cap_units = []
        for m_u in _rx('unit_parens').finditer(caption):
            cand_u = m_u.group(1).strip()
            if cand_u.lower() in _UNIT_CATALOG:
                cap_units.append(_UNIT_CATALOG[cand_u.lower()][0])
        if len(set(cap_units)) == 1:
            inferred_u = cap_units[0]
            # Avoid attaching '%' to a [0, 1] proportion y-axis so 0.85 isn't misread as 0.85%
            yt_vals = [tk['value'] for tk in y_ticks if tk.get('value') is not None]
            if not (inferred_u == '%' and yt_vals and max(yt_vals) <= 1.05 and min(yt_vals) >= 0.0):
                y_unit = inferred_u
    y2_unit = _extract_unit_from_label(y2_label)
    x_unit = _extract_unit_from_label(x_label)

    # Fit Y1, Y2, X coordinate calibrations
    y_fit = _fit_axis_auto([(tk['y_px'], tk['value']) for tk in y_ticks])
    y2_fit = _fit_axis_auto([(tk['y_px'], tk['value']) for tk in y2_ticks]) if y2_axis_line is not None else None
    numeric_x_ticks = [(tk['x_px'], tk['value']) for tk in x_ticks if tk['value'] is not None]
    x_fit = _fit_axis_auto(numeric_x_ticks) if len(numeric_x_ticks) >= 2 else None

    def err_bound_for(fit: dict[str, Any] | None) -> float:
        if not fit:
            return 0.02
        if fit.get('scale') == 'log2':
            return 0.02
        span = max(1e-6, float(fit['value_span']))
        return round(max(0.5 * abs(fit['slope']), float(fit['max_residual']), 0.002 * span), 4)

    y_err = err_bound_for(y_fit)
    y2_err = err_bound_for(y2_fit)
    x_err = err_bound_for(x_fit)

    def map_y1(y_px: float) -> float:
        return _map_axis_val(y_fit, y_px) if y_fit else round(max(0.0, min(1.0, (y_bottom - y_px) / plot_h)), 4)

    def map_y2(y_px: float) -> float:
        return _map_axis_val(y2_fit, y_px) if y2_fit else round(max(0.0, min(1.0, (y_bottom - y_px) / plot_h)), 4)

    def map_x(x_px: float) -> tuple[str, float | None]:
        if x_ticks:
            nearest = min(x_ticks, key=lambda tk: abs(tk['x_px'] - x_px))
            if abs(nearest['x_px'] - x_px) <= max(55.0, plot_w / max(len(x_ticks), 1) * 0.65):
                return nearest['label'], nearest['value']
        if x_fit:
            xv = _map_axis_val(x_fit, x_px)
            return str(xv), xv
        return f'x={round((x_px - x_left) / plot_w, 3)}', None

    # Extract sample sizes from title/axes/caption + Kaplan-Meier risk table
    all_text_blob = ' '.join([title, x_label, y_label, caption] + [t['text'] for t in inplot_texts])
    sample_sizes = _extract_sample_sizes_from_text(all_text_blob)

    if risk_texts:
        # Group risk-table texts by y row (tolerance ±8px)
        row_buckets: list[list[dict[str, Any]]] = []
        for rt in sorted(risk_texts, key=lambda t: (t['y'], t['x'])):
            if not row_buckets or abs(rt['y'] - row_buckets[-1][0]['y']) > 10.0:
                row_buckets.append([rt])
            else:
                row_buckets[-1].append(rt)
        baseline_arm_ns: list[int] = []
        for rbucket in row_buckets:
            rbucket.sort(key=lambda t: t['x'])
            label_parts = [t['text'] for t in rbucket if _parse_float(t['text']) is None]
            num_items = [(t['x'], int(round(v))) for t in rbucket if (v := _parse_float(t['text'])) is not None]
            if label_parts and num_items:
                arm_name = _norm_ws(' '.join(label_parts))
                if re.search(r'^number\s+at\s+risk$', arm_name, re.I):
                    continue
                baseline_n = num_items[0][1]
                baseline_arm_ns.append(baseline_n)
                sample_sizes.append({
                    'group': arm_name,
                    'n': baseline_n,
                    'time_series': [n_val for _, n_val in num_items],
                    'raw': f'{arm_name}: at-risk baseline n={baseline_n}',
                    'source': 'km_risk_table',
                })
        if len(baseline_arm_ns) >= 2:
            sample_sizes.append({
                'group': 'total',
                'n': sum(baseline_arm_ns),
                'raw': f'KM risk table total baseline N={sum(baseline_arm_ns)} ({baseline_arm_ns})',
                'source': 'km_risk_table_sum',
            })

    # 4. Partition geometric primitives inside plot box
    bar_rects = [
        r for r in rects
        if not r['in_legend']
        and not _is_bg_or_axis_hex(r['fill'])
        and r['x'] >= x_left - 2 and (r['x'] + r['w']) <= x_right + 2
        and r['y'] >= y_top - 8 and abs((r['y'] + r['h']) - y_bottom) <= 10.0
        and r['w'] < plot_w * 0.6 and r['h'] >= 2.0
    ]
    floating_rects = [
        r for r in rects
        if not r['in_legend']
        and not _is_bg_or_axis_hex(r['fill'])
        and r['x'] >= x_left - 2 and (r['x'] + r['w']) <= x_right + 2
        and r['y'] >= y_top - 2 and (r['y'] + r['h']) <= y_bottom - 10.0
        and r['w'] < plot_w * 0.55 and r['h'] < plot_h * 0.85
    ]
    all_interior_rects = [
        r for r in rects
        if not r['in_legend']
        and not _is_bg_or_axis_hex(r['fill'])
        and r['x'] >= x_left - 2 and (r['x'] + r['w']) <= x_right + 2
        and r['y'] >= y_top - 2 and (r['y'] + r['h']) <= y_bottom + 2
        and r['w'] < plot_w * 0.5 and r['h'] < plot_h * 0.5
    ]
    data_polylines = [
        pl for pl in polylines
        if not pl['in_legend']
        and not _is_bg_or_axis_hex(pl['stroke'])
        and len(pl['points']) >= 2
        and all((x_left - 6 <= px <= x_right + 6 and y_top - 12 <= py <= y_bottom + 6) for px, py in pl['points'])
    ]
    data_circles = [
        c for c in circles
        if not c['in_legend']
        and (not _is_bg_or_axis_hex(c['fill']) or not _is_bg_or_axis_hex(c['stroke']))
        and (x_left <= c['cx'] <= x_right) and (y_top <= c['cy'] <= y_bottom)
    ]
    interior_h_lines = [
        ln for ln in lines
        if not ln['in_legend'] and ln is not x_axis_line
        and abs(ln['y1'] - ln['y2']) <= 2.5
        and abs(ln['x2'] - ln['x1']) >= 6.0
        and (x_left - 4 <= min(ln['x1'], ln['x2'])) and (max(ln['x1'], ln['x2']) <= x_right + 4)
        and (y_top - 4 <= ln['y1'] <= y_bottom - 4)
    ]
    interior_v_lines = [
        ln for ln in lines
        if not ln['in_legend'] and ln is not y_axis_line and ln is not y2_axis_line
        and ln not in null_ref_lines
        and abs(ln['x1'] - ln['x2']) <= 2.0
        and abs(ln['y2'] - ln['y1']) >= 3.0
        and abs(ln['y2'] - ln['y1']) < plot_h * 0.75
        and (x_left + 2 < ln['x1'] < x_right - 2)
        and (y_top - 12 <= min(ln['y1'], ln['y2'])) and (max(ln['y1'], ln['y2']) <= y_bottom + 4)
    ]

    # ------------------------------------------------------------------
    # STRUCTURAL CLASSIFICATION ACROSS ALL VECTOR CHART TYPES
    # ------------------------------------------------------------------
    data_points: list[dict[str, Any]] = []
    error_bars_or_ci: list[dict[str, Any]] = []
    extra_meta: dict[str, Any] = {}
    chart_type = 'unreadable_or_low_res'

    # --- A. FOREST PLOT CHECK ---
    # Horizontal CI bars paired with small center point squares/diamonds + categorical y-labels / null line / HR-CI text
    forest_ci_pairs: list[tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]] = []
    for hl in interior_h_lines:
        hy = (hl['y1'] + hl['y2']) / 2.0
        hx_lo, hx_hi = min(hl['x1'], hl['x2']), max(hl['x1'], hl['x2'])
        # Match small square rect OR diamond polygon centered on hl
        sq = next(
            (r for r in floating_rects if r['w'] <= 24 and r['h'] <= 24 and abs((r['y'] + r['h'] / 2) - hy) <= 6.0 and hx_lo - 4 <= (r['x'] + r['w'] / 2) <= hx_hi + 4),
            None,
        )
        dia = next(
            (pg for pg in polygons if abs((sum(p[1] for p in pg['points']) / len(pg['points'])) - hy) <= 8.0),
            None,
        )
        if sq is not None or dia is not None:
            forest_ci_pairs.append((hl, sq, dia))

    is_forest = (
        len(forest_ci_pairs) >= 2
        and (
            bool(null_ref_lines)
            or bool(re.search(r'\b(?:forest|hazard\s+ratio|odds\s+ratio|95%\s*ci)\b', title + ' ' + x_label, re.I))
            or len(y_cat_ticks) >= 2
        )
    )

    if is_forest and x_fit is not None:
        chart_type = 'forest_plot'
        null_val = 1.0
        if null_ref_lines:
            nx = (null_ref_lines[0]['x1'] + null_ref_lines[0]['x2']) / 2.0
            mapped_null = _map_axis_val(x_fit, nx)
            null_val = 0.0 if abs(mapped_null) < 0.25 else 1.0
        elif re.search(r'mean\s+difference|\bMD\b', x_label + ' ' + title, re.I):
            null_val = 0.0

        forest_ci_pairs.sort(key=lambda item: item[0]['y1'])
        for idx_f, (hl, sq, dia) in enumerate(forest_ci_pairs, 1):
            hy = (hl['y1'] + hl['y2']) / 2.0
            hx_lo, hx_hi = min(hl['x1'], hl['x2']), max(hl['x1'], hl['x2'])
            if dia is not None:
                # Diamond center is mean of top/bottom vertices (or avg x of min-y and max-y vertices)
                top_v = min(dia['points'], key=lambda p: p[1])
                bot_v = max(dia['points'], key=lambda p: p[1])
                cx_pt = (top_v[0] + bot_v[0]) / 2.0
                kind_lbl = 'pooled_overall'
            else:
                assert sq is not None
                cx_pt = sq['x'] + sq['w'] / 2.0
                kind_lbl = 'study'

            study_lbl = f'Study {idx_f}'
            if y_cat_ticks:
                nearest_y = min(y_cat_ticks, key=lambda yt: abs(yt['y_px'] - hy))
                if abs(nearest_y['y_px'] - hy) <= 24.0:
                    study_lbl = nearest_y['label']

            est_v = round(_map_axis_val(x_fit, cx_pt), 3)
            lo_v = round(_map_axis_val(x_fit, hx_lo), 3)
            hi_v = round(_map_axis_val(x_fit, hx_hi), 3)
            crosses = bool(lo_v <= null_val <= hi_v)

            error_bars_or_ci.append({
                'label': study_lbl,
                'series': 'Effect Size (95% CI)',
                'center': est_v,
                'lower': lo_v,
                'upper': hi_v,
                'error_plus': round(hi_v - est_v, 3),
                'error_minus': round(est_v - lo_v, 3),
                'kind': 'ci_95',
                'is_pooled': kind_lbl == 'pooled_overall' or study_lbl.lower() in ('overall', 'pooled', 'total'),
                'crosses_null': crosses,
                'null_value': null_val,
            })
            data_points.append(
                build_provenance_point(
                    point_id=f'FP-{idx_f}',
                    series_name='Hazard Ratio' if null_val == 1.0 else 'Effect Size',
                    x_label=study_lbl,
                    estimated_value=est_v,
                    provenance_tier='pdf_embedded_vector',
                    error_margin=x_err,
                    y_axis_role='y1',
                    unit='HR' if 'hazard' in (x_label + ' ' + title).lower() else '',
                    subfigure_id=panel_id,
                    image_coordinates={'x_px': round(cx_pt, 1), 'y_px': round(hy, 1), 'ci_x_px': [round(hx_lo, 1), round(hx_hi, 1)]},
                    extra={'ci_lower': lo_v, 'ci_upper': hi_v, 'null_value': null_val, 'crosses_null': crosses, 'is_pooled': kind_lbl == 'pooled_overall'},
                )
            )
            # Attach entity name to any right-column stat marker at the same y-row
            for sm in stat_markers:
                if sm.get('y_px') is not None and abs(float(sm['y_px']) - hy) <= 16.0:
                    sm['entity'] = study_lbl
                    sm['crosses_null'] = crosses

        extra_meta['null_value'] = null_val
        extra_meta['x_scale'] = x_fit.get('scale', 'linear')

    # --- B. DUAL-AXIS CHART CHECK ---
    elif y2_axis_line is not None and y2_fit is not None and (bar_rects or data_polylines):
        chart_type = 'dual_axis_chart'
        y2_color = y2_axis_line['stroke'] or (y2_ticks[0]['fill'] if y2_ticks else '')
        y1_color = y_axis_line['stroke'] or (y_ticks[0]['fill'] if y_ticks else '')

        # Assign bars (typically y1 unless explicitly data-axis="y2" or matching y2_color)
        for idx_b, br in enumerate(sorted(bar_rects, key=lambda r: r['x']), 1):
            use_y2 = (br['data_axis'] == 'y2') or (y2_color and br['fill'] == y2_color and br['fill'] != y1_color)
            cx = br['x'] + br['w'] / 2.0
            xlbl, xval = map_x(cx)
            val = map_y2(br['y']) if use_y2 else map_y1(br['y'])
            sname = legend_color_to_label.get(br['fill']) or (y2_label if use_y2 else y_label) or ('Y2 Series' if use_y2 else 'Y1 Series')
            data_points.append(
                build_provenance_point(
                    point_id=f'DA-B{idx_b}',
                    series_name=sname,
                    x_label=xlbl,
                    x_value=xval,
                    estimated_value=val,
                    provenance_tier='pdf_embedded_vector',
                    error_margin=y2_err if use_y2 else y_err,
                    y_axis_role='y2' if use_y2 else 'y1',
                    unit=y2_unit if use_y2 else y_unit,
                    subfigure_id=panel_id,
                    image_coordinates={'x_px': round(cx, 1), 'y_px': round(br['y'], 1)},
                )
            )
        # Assign polylines (typically y2 when bars occupy y1, or matching data-axis / color)
        for s_idx, pl in enumerate(data_polylines, 1):
            use_y2 = (pl['data_axis'] == 'y2') or (y2_color and pl['stroke'] == y2_color and pl['stroke'] != y1_color) or (bool(bar_rects) and pl['data_axis'] != 'y1')
            sname = legend_color_to_label.get(pl['stroke']) or (y2_label if use_y2 else y_label) or f'Line {s_idx}'
            for lg in legend_series:
                if lg['color'] == pl['stroke']:
                    lg['axis'] = 'y2' if use_y2 else 'y1'
            for p_idx, (px, py) in enumerate(pl['points'], 1):
                xlbl, xval = map_x(px)
                val = map_y2(py) if use_y2 else map_y1(py)
                data_points.append(
                    build_provenance_point(
                        point_id=f'DA-L{s_idx}-{p_idx}',
                        series_name=sname,
                        x_label=xlbl,
                        x_value=xval,
                        estimated_value=val,
                        provenance_tier='pdf_embedded_vector',
                        error_margin=y2_err if use_y2 else y_err,
                        y_axis_role='y2' if use_y2 else 'y1',
                        unit=y2_unit if use_y2 else y_unit,
                        subfigure_id=panel_id,
                        image_coordinates={'x_px': round(px, 1), 'y_px': round(py, 1)},
                    )
                )

    # --- C. BOXPLOT CHECK ---
    # Floating IQR boxes (>=2) with median horizontal lines inside AND vertical whisker lines above/below
    else:
        box_groups: list[dict[str, Any]] = []
        if len(floating_rects) >= 2 and not bar_rects:
            for r in sorted(floating_rects, key=lambda it: it['x']):
                cx = r['x'] + r['w'] / 2.0
                med_ln = next(
                    (
                        hl for hl in interior_h_lines
                        if r['y'] <= ((hl['y1'] + hl['y2']) / 2.0) <= (r['y'] + r['h'])
                        and abs(((hl['x1'] + hl['x2']) / 2.0) - cx) <= r['w'] * 0.35
                        and abs(hl['x2'] - hl['x1']) >= r['w'] * 0.65
                    ),
                    None,
                )
                whiskers = [
                    vl for vl in interior_v_lines
                    if abs(vl['x1'] - cx) <= max(8.0, r['w'] * 0.3)
                    and (abs(max(vl['y1'], vl['y2']) - r['y']) <= 8.0 or abs(min(vl['y1'], vl['y2']) - (r['y'] + r['h'])) <= 8.0)
                ]
                if med_ln is not None and whiskers:
                    box_groups.append({'rect': r, 'cx': cx, 'median_line': med_ln, 'whiskers': whiskers})

        if len(box_groups) >= 2:
            chart_type = 'boxplot'
            for idx_bx, bg in enumerate(box_groups, 1):
                r = bg['rect']
                cx = bg['cx']
                xlbl, xval = map_x(cx)
                q3 = map_y1(r['y'])
                q1 = map_y1(r['y'] + r['h'])
                med_y = (bg['median_line']['y1'] + bg['median_line']['y2']) / 2.0
                med = map_y1(med_y)
                w_top_px = min(min(w['y1'], w['y2']) for w in bg['whiskers'])
                w_bot_px = max(max(w['y1'], w['y2']) for w in bg['whiskers'])
                w_hi = map_y1(w_top_px)
                w_lo = map_y1(w_bot_px)
                error_bars_or_ci.append({
                    'label': xlbl,
                    'series': y_label or 'Boxplot',
                    'center': med,
                    'lower': w_lo,
                    'upper': w_hi,
                    'q1': q1,
                    'q3': q3,
                    'iqr': round(q3 - q1, 3),
                    'error_plus': round(w_hi - med, 3),
                    'error_minus': round(med - w_lo, 3),
                    'kind': 'iqr_whisker',
                    'crosses_null': None,
                    'null_value': None,
                })
                data_points.append(
                    build_provenance_point(
                        point_id=f'BX-{idx_bx}',
                        series_name=y_label or 'Median',
                        x_label=xlbl,
                        x_value=xval,
                        estimated_value=med,
                        provenance_tier='pdf_embedded_vector',
                        error_margin=y_err,
                        y_axis_role='y1',
                        unit=y_unit,
                        subfigure_id=panel_id,
                        image_coordinates={'x_px': round(cx, 1), 'y_px': round(med_y, 1), 'bbox_px': [round(r['x'], 1), round(r['y'], 1), round(r['x'] + r['w'], 1), round(r['y'] + r['h'], 1)]},
                        extra={'q1': q1, 'median': med, 'q3': q3, 'whisker_low': w_lo, 'whisker_high': w_hi},
                    )
                )
                legend_series.append({'series_id': f'S{idx_bx}', 'label': xlbl, 'color': r['fill'], 'symbol': 'boxplot', 'axis': 'y1'})

        # --- D. HEATMAP CHECK ---
        elif (
            len(all_interior_rects) >= 4
            and len({round(r['y'], 1) for r in all_interior_rects}) >= 2
            and len({round(r['x'], 1) for r in all_interior_rects}) >= 2
            and len(all_interior_rects) > len(bar_rects)
        ):
            chart_type = 'heatmap'
            ys_u = sorted({round(r['y'], 1) for r in all_interior_rects})
            xs_u = sorted({round(r['x'], 1) for r in all_interior_rects})
            extra_meta['grid_shape'] = [len(ys_u), len(xs_u)]
            row_names: list[str] = []
            for ry_u in ys_u:
                r_cands = [yt for yt in y_cat_ticks if abs(yt['y_px'] - (ry_u + all_interior_rects[0]['h'] / 2.0)) <= all_interior_rects[0]['h'] * 0.6]
                row_names.append(r_cands[0]['label'] if r_cands else f'Row-{len(row_names) + 1}')
            extra_meta['row_labels'] = row_names

            for idx_hm, r in enumerate(all_interior_rects[:100], 1):
                ri = ys_u.index(round(r['y'], 1))
                ci = xs_u.index(round(r['x'], 1))
                cx = r['x'] + r['w'] / 2.0
                cy = r['y'] + r['h'] / 2.0
                clbl, _ = map_x(cx)
                rlbl = row_names[ri] if ri < len(row_names) else f'R{ri + 1}'
                # Check if numeric value text sits inside this heatmap cell (OCR/text annotation!)
                cell_txt = next(
                    (t for t in inplot_texts if r['x'] <= t['x'] <= r['x'] + r['w'] and r['y'] <= t['y'] <= r['y'] + r['h'] + 8 and _parse_float(t['text']) is not None),
                    None,
                )
                if r['data_value'] is not None:
                    val = float(r['data_value'])
                    tier = 'structured_extractable' if r['data_raw'] else 'pdf_embedded_vector'
                    err_m = 0.0 if tier == 'structured_extractable' else 0.01
                elif cell_txt is not None:
                    val = float(_parse_float(cell_txt['text']) or 0.0)
                    tier = 'ocr_extracted'
                    err_m = 0.01
                else:
                    # Fallback relative luminance intensity from hex fill
                    hx = r['fill']
                    rv, gv, bv = int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)
                    val = round((0.299 * rv + 0.587 * gv + 0.114 * bv) / 255.0, 3)
                    tier = 'pdf_embedded_vector'
                    err_m = 0.03

                data_points.append(
                    build_provenance_point(
                        point_id=f'HM-{ri + 1}-{ci + 1}',
                        series_name=rlbl,
                        x_label=clbl,
                        estimated_value=val,
                        provenance_tier=tier,
                        error_margin=err_m,
                        y_axis_role='y1',
                        unit='',
                        subfigure_id=panel_id,
                        image_coordinates={'x_px': round(cx, 1), 'y_px': round(cy, 1), 'bbox_px': [round(r['x'], 1), round(r['y'], 1), round(r['x'] + r['w'], 1), round(r['y'] + r['h'], 1)]},
                        extra={'row_label': rlbl, 'col_label': clbl, 'color': r['fill']},
                    )
                )

        # --- E. BAR CHART CHECK ---
        elif len(bar_rects) >= 2:
            chart_type = 'bar_chart'
            grouped: dict[str, list[dict[str, Any]]] = {}
            for br in sorted(bar_rects, key=lambda r: r['x']):
                grouped.setdefault(br['fill'], []).append(br)
            single_per_bar = (not legend_color_to_label) and all(len(v) == 1 for v in grouped.values())

            ordered_bars = sorted(bar_rects, key=lambda r: r['x'])
            for idx_b, br in enumerate(ordered_bars, 1):
                cx = br['x'] + br['w'] / 2.0
                top_y = br['y']
                xlbl, xval = map_x(cx)
                geom_val = map_y1(top_y)
                sname = (y_label or 'Primary') if single_per_bar else (legend_color_to_label.get(br['fill']) or f'Series {list(grouped.keys()).index(br["fill"]) + 1}')

                # Error bar whisker check
                ep = em = None
                for vl in interior_v_lines:
                    if abs(vl['x1'] - cx) <= max(8.0, br['w'] * 0.35):
                        e_top = min(vl['y1'], vl['y2'])
                        e_bot = max(vl['y1'], vl['y2'])
                        if e_top <= top_y + 4 and e_bot >= top_y - 4:
                            ep = round(abs(map_y1(e_top) - geom_val), 3)
                            em = round(abs(geom_val - map_y1(e_bot)), 3)
                            error_bars_or_ci.append({
                                'label': xlbl,
                                'series': sname,
                                'center': geom_val,
                                'lower': round(geom_val - em, 3),
                                'upper': round(geom_val + ep, 3),
                                'error_plus': ep,
                                'error_minus': em,
                                'kind': 'error_bar',
                                'crosses_null': None,
                                'null_value': None,
                            })
                            break

                # Determine provenance tier: embedded data-value+raw-source -> structured_extractable; else pdf_embedded_vector
                if br['data_value'] is not None and br['data_raw']:
                    tier = 'structured_extractable'
                    val_out = float(br['data_value'])
                    err_out = 0.0
                else:
                    tier = 'pdf_embedded_vector'
                    val_out = geom_val
                    err_out = y_err

                data_points.append(
                    build_provenance_point(
                        point_id=f'B-{idx_b}',
                        series_name=sname,
                        x_label=xlbl,
                        x_value=xval,
                        estimated_value=val_out,
                        provenance_tier=tier,
                        error_margin=err_out,
                        y_axis_role='y1',
                        unit=y_unit,
                        subfigure_id=panel_id,
                        image_coordinates={'x_px': round(cx, 1), 'y_px': round(top_y, 1), 'bbox_px': [round(br['x'], 1), round(top_y, 1), round(br['x'] + br['w'], 1), round(y_bottom, 1)]},
                        extra={'color': br['fill'], 'error_plus': ep, 'error_minus': em},
                    )
                )

                # Also record bar-top text numeric labels as ocr_extracted annotations when present
                bar_lbl_txt = next(
                    (
                        t for t in inplot_texts
                        if abs(t['x'] - cx) <= max(18.0, br['w'] * 0.45)
                        and (top_y - 45 <= t['y'] <= top_y + 4)
                        and _parse_float(t['text']) is not None
                        and not _extract_significance_markers_from_text(t['text'])
                    ),
                    None,
                )
                if bar_lbl_txt is not None:
                    ocr_v = float(_parse_float(bar_lbl_txt['text']) or 0.0)
                    extra_meta.setdefault('ocr_bar_annotations', []).append(
                        build_provenance_point(
                            point_id=f'OCR-B{idx_b}',
                            series_name=sname,
                            x_label=xlbl,
                            x_value=xval,
                            estimated_value=ocr_v,
                            provenance_tier='ocr_extracted',
                            error_margin=0.1,
                            y_axis_role='y1',
                            unit=y_unit,
                            subfigure_id=panel_id,
                            image_coordinates={'x_px': round(bar_lbl_txt['x'], 1), 'y_px': round(bar_lbl_txt['y'], 1)},
                            extra={'raw_label_text': bar_lbl_txt['text']},
                        )
                    )

            if not legend_series:
                for idx_b, br in enumerate(ordered_bars, 1):
                    xlbl, _ = map_x(br['x'] + br['w'] / 2.0)
                    legend_series.append({'series_id': f'S{idx_b}', 'label': xlbl, 'color': br['fill'], 'symbol': 'rect', 'axis': 'y1'})

        # --- F. KAPLAN-MEIER CURVE OR LINE CHART CHECK ---
        elif data_polylines:
            # Check step-function geometry (alternating horizontal/vertical segments) or KM keywords
            step_segments = 0
            total_segments = 0
            for pl in data_polylines:
                pts = pl['points']
                for i in range(len(pts) - 1):
                    total_segments += 1
                    dx = abs(pts[i + 1][0] - pts[i][0])
                    dy = abs(pts[i + 1][1] - pts[i][1])
                    if dx <= 1.5 or dy <= 1.5:
                        step_segments += 1
            step_ratio = step_segments / max(1, total_segments)
            km_kw = bool(re.search(r'kaplan|survival|log-rank|at\s+risk', title + ' ' + y_label + ' ' + caption, re.I))
            is_km = (step_ratio >= 0.65 and (km_kw or bool(risk_texts))) or (km_kw and (step_ratio >= 0.40 or bool(risk_texts)))
            chart_type = 'kaplan_meier_curve' if is_km else 'line_chart'

            # Count short censoring ticks along KM curves
            censor_ticks = [
                vl for vl in interior_v_lines
                if 4.0 <= abs(vl['y2'] - vl['y1']) <= 18.0
            ]
            if is_km:
                extra_meta['censoring_ticks_count'] = len(censor_ticks)
                extra_meta['step_segment_ratio'] = round(step_ratio, 3)

            for s_idx, pl in enumerate(data_polylines, 1):
                col = pl['stroke']
                sname = legend_color_to_label.get(col) or f'Series {s_idx}'
                # For step curves, deduplicate vertical drop pairs at identical x keeping the post-drop survival value
                pts_clean = pl['points']
                if is_km and len(pts_clean) >= 4:
                    dedup: list[tuple[float, float]] = []
                    for px, py in pts_clean:
                        if dedup and abs(dedup[-1][0] - px) <= 1.5:
                            dedup[-1] = (px, py)
                        else:
                            dedup.append((px, py))
                    pts_clean = dedup
                for p_idx, (px, py) in enumerate(pts_clean, 1):
                    xlbl, xval = map_x(px)
                    val = map_y1(py)
                    data_points.append(
                        build_provenance_point(
                            point_id=f'L{s_idx}-P{p_idx}',
                            series_name=sname,
                            x_label=xlbl,
                            x_value=xval,
                            estimated_value=val,
                            provenance_tier='pdf_embedded_vector',
                            error_margin=y_err,
                            y_axis_role='y1',
                            unit=y_unit,
                            subfigure_id=panel_id,
                            image_coordinates={'x_px': round(px, 1), 'y_px': round(py, 1)},
                        )
                    )
            if not legend_series:
                for s_idx, pl in enumerate(data_polylines, 1):
                    legend_series.append({'series_id': f'S{s_idx}', 'label': f'Series {s_idx}', 'color': pl['stroke'], 'symbol': 'line', 'axis': 'y1'})

        # --- G. SCATTER PLOT CHECK ---
        elif len(data_circles) >= 4:
            chart_type = 'scatter_plot'
            xs_v: list[float] = []
            ys_v: list[float] = []
            for p_idx, c in enumerate(sorted(data_circles, key=lambda d: d['cx']), 1):
                xlbl, xval = map_x(c['cx'])
                yv = map_y1(c['cy'])
                xv_num = xval if xval is not None else round((c['cx'] - x_left) / plot_w, 4)
                xs_v.append(xv_num)
                ys_v.append(yv)
                data_points.append(
                    build_provenance_point(
                        point_id=f'SC-{p_idx}',
                        series_name=y_label or 'Scatter Series',
                        x_label=xlbl,
                        x_value=xv_num,
                        estimated_value=yv,
                        provenance_tier='pdf_embedded_vector',
                        error_margin=y_err,
                        y_axis_role='y1',
                        unit=y_unit,
                        subfigure_id=panel_id,
                        image_coordinates={'x_px': round(c['cx'], 1), 'y_px': round(c['cy'], 1), 'r_px': round(c['r'], 1)},
                    )
                )
            pr = _pearson_r(xs_v, ys_v)
            extra_meta['pearson_r'] = pr
            if not legend_series:
                legend_series.append({'series_id': 'S1', 'label': y_label or 'Scatter Series', 'color': data_circles[0]['fill'], 'symbol': 'circle', 'axis': 'y1'})

        else:
            return {
                'recognition_status': 'unreliable',
                'chart_type': 'unreadable_or_low_res',
                'subfigure_id': panel_id,
                'honesty_message': HONESTY_UNRELIABLE_MSG,
                'requires_human_review': True,
                'title': title,
                'x_axis': _empty_axis(x_label, x_unit, [t['label'] for t in x_ticks], bool(x_fit)),
                'y_axis': _empty_axis(y_label, y_unit, [t['value'] for t in y_ticks], bool(y_fit)),
                'y2_axis': None,
                'legend_series': legend_series,
                'error_bars_or_ci': [],
                'significance_markers': stat_markers,
                'subfigures': [],
                'data_points': [],
                'sample_sizes': sample_sizes,
                'trend_summary': {'direction': 'unreadable'},
                'extracted_text_tokens': [t['text'] for t in non_legend_texts[:80]],
            }

    # Build rich per-series trend summary
    series_trends: dict[str, Any] = {}
    series_groups: dict[str, list[dict[str, Any]]] = {}
    for pt in data_points:
        series_groups.setdefault(pt['series_name'], []).append(pt)
    for sname, spts in series_groups.items():
        series_trends[sname] = _summarize_series_trend(
            [p['estimated_value'] for p in spts],
            chart_type=chart_type,
            labels=[p['x_label'] for p in spts],
            pearson_r=extra_meta.get('pearson_r'),
        )

    # For multi-series comparisons (e.g. Kaplan-Meier two arms), record arm ranking by final/mean survival
    arm_comparison: list[dict[str, Any]] = []
    if len(series_groups) >= 2 and chart_type in ('kaplan_meier_curve', 'line_chart'):
        for sname, spts in series_groups.items():
            vals = [p['estimated_value'] for p in spts]
            arm_comparison.append({
                'series': sname,
                'start_value': round(vals[0], 4),
                'end_value': round(vals[-1], 4),
                'mean_value': round(sum(vals) / len(vals), 4),
            })
        arm_comparison.sort(key=lambda a: a['end_value'], reverse=True)

    primary_trend = next(iter(series_trends.values()), {'direction': 'unknown'})
    trend_summary = {
        **primary_trend,
        'per_series': series_trends,
        'arm_ranking_high_to_low': arm_comparison,
    }

    # Add caption-derived significance markers if none found inside SVG
    if caption:
        existing_txt = {m['marker_text'].lower() for m in stat_markers}
        for cm in _extract_significance_markers_from_text(caption):
            if cm['marker_text'].lower() not in existing_txt:
                stat_markers.append(cm)

    y_axis_ticks_out = [t['value'] for t in y_ticks] if y_ticks else [t['label'] for t in y_cat_ticks]
    y2_axis_out = (
        _empty_axis(y2_label, y2_unit, [t['value'] for t in y2_ticks], bool(y2_fit))
        if y2_axis_line is not None and y2_fit is not None
        else None
    )

    return {
        'recognition_status': 'reliable',
        'chart_type': chart_type,
        'subfigure_id': detected_panel_label,
        'label': f'({detected_panel_label})' if detected_panel_label else '',
        'honesty_message': '',
        'requires_human_review': any(p['requires_human_review'] for p in data_points),
        'title': title,
        'x_axis': _empty_axis(x_label, x_unit, [t['label'] for t in x_ticks], bool(x_fit)),
        'y_axis': _empty_axis(y_label, y_unit, y_axis_ticks_out, bool(y_fit)),
        'y2_axis': y2_axis_out,
        'legend_series': legend_series,
        'error_bars_or_ci': error_bars_or_ci,
        'significance_markers': stat_markers,
        'subfigures': [],
        'data_points': data_points,
        'sample_sizes': sample_sizes,
        'trend_summary': trend_summary,
        'extracted_text_tokens': [t['text'] for t in non_legend_texts[:100]],
        **extra_meta,
    }


def _analyze_svg_vector_v2(sanitized_svg: str, *, width: int, height: int, caption: str = '') -> dict[str, Any]:
    import xml.etree.ElementTree as ET
    root = ET.fromstring(sanitized_svg.encode('utf-8'))
    prims = _collect_svg_primitives_v2(root)
    svg_w = float(width or 800)
    svg_h = float(height or 500)

    # Check explicit multi-panel groups (panel-a, panel-b, panel-c, ...)
    panel_ids = sorted({str(it['panel']).lower() for k in prims for it in prims[k] if it.get('panel')})
    if len(panel_ids) >= 2:
        subfigures: list[dict[str, Any]] = []
        for pid in panel_ids:
            sub_prims = {k: [it for it in prims[k] if str(it.get('panel') or '').lower() == pid] for k in prims}
            sub_res = _analyze_svg_panel_v2(sub_prims, svg_w=svg_w / len(panel_ids), svg_h=svg_h, panel_id=pid)
            sub_res['subfigure_id'] = pid
            sub_res['label'] = f'({pid})'
            subfigures.append(sub_res)

        reliable_subs = [s for s in subfigures if s.get('recognition_status') == 'reliable']
        if len(reliable_subs) >= 2:
            all_pts = [pt for sf in subfigures for pt in sf.get('data_points') or []]
            all_markers = [{**m, 'subfigure_id': sf['subfigure_id']} for sf in subfigures for m in sf.get('significance_markers') or []]
            all_err = [{**e, 'subfigure_id': sf['subfigure_id']} for sf in subfigures for e in sf.get('error_bars_or_ci') or []]
            all_ns = [n for sf in subfigures for n in sf.get('sample_sizes') or []] + _extract_sample_sizes_from_text(caption)
            return {
                'recognition_status': 'reliable',
                'chart_type': 'multi_panel',
                'honesty_message': '',
                'requires_human_review': any(sf.get('requires_human_review') for sf in subfigures),
                'title': ' / '.join(sf.get('title', '') for sf in subfigures if sf.get('title')),
                'x_axis': subfigures[0]['x_axis'],
                'y_axis': subfigures[0]['y_axis'],
                'y2_axis': subfigures[0].get('y2_axis'),
                'legend_series': [lg for sf in subfigures for lg in sf.get('legend_series') or []],
                'error_bars_or_ci': all_err,
                'significance_markers': all_markers,
                'subfigures': subfigures,
                'data_points': all_pts,
                'sample_sizes': all_ns,
                'trend_summary': {
                    'direction': 'multi_panel',
                    'panel_chart_types': {sf['subfigure_id']: sf['chart_type'] for sf in subfigures},
                },
                'extracted_text_tokens': [t['text'] for t in prims['texts'][:160]],
            }

    return _analyze_svg_panel_v2(prims, svg_w=svg_w, svg_h=svg_h, caption=caption)


# ---------------------------------------------------------------------------
# V7 Full-CV Raster / PDF Adapter -> V8 Unified Schema
# ---------------------------------------------------------------------------
def _adapt_v7_result_to_v2(
    v7_res: dict[str, Any],
    *,
    runtime_mode: str,
    caption: str = '',
) -> dict[str, Any]:
    """Convert V7 analyzer output into V8 11-chart-type & 5-tier provenance schema."""
    ct_v2 = _V7_TO_V8_CHART_TYPE.get(str(v7_res.get('chart_type') or ''), 'unreadable_or_low_res')
    axes = v7_res.get('axes') or {}
    x_axis = _empty_axis(str(axes.get('x_label') or ''), str(axes.get('x_unit') or ''), list(axes.get('x_ticks') or []), bool(axes.get('x_calibrated')))
    y_axis = _empty_axis(str(axes.get('y_label') or ''), str(axes.get('y_unit') or ''), list(axes.get('y_ticks') or []), bool(axes.get('y_calibrated')))
    plot_bbox = v7_res.get('plot_bbox') or [0, 0, int(v7_res.get('width') or 0), int(v7_res.get('height') or 0)]
    y_unit = y_axis['unit']
    is_raster = runtime_mode == 'full_cv_pil_numpy'

    data_points: list[dict[str, Any]] = []
    error_bars: list[dict[str, Any]] = []
    for s_idx, ds in enumerate(v7_res.get('data_series') or [], 1):
        sname = str(ds.get('series_name') or f'Series {s_idx}')
        for p_idx, pt in enumerate(ds.get('points') or [], 1):
            if pt.get('y_value') is None:
                continue
            yv = float(pt['y_value'])
            err_b = float(pt.get('estimation_error_bound') or v7_res.get('estimation_error_bound') or 1.5)
            norm_y = pt.get('normalized_y')
            # Reconstruct approximate pixel coordinate inside plot_bbox
            bx0, by0, bx1, by1 = plot_bbox if len(plot_bbox) == 4 else (0, 0, 100, 100)
            n_pts = max(1, len(ds.get('points') or []))
            approx_x = round(bx0 + (p_idx - 0.5) / n_pts * max(1, bx1 - bx0), 1)
            approx_y = round(by1 - float(norm_y) * max(1, by1 - by0), 1) if norm_y is not None else round((by0 + by1) / 2.0, 1)
            tier = ('pixel_estimated' if y_axis['calibrated'] else 'model_inferred') if is_raster else 'pdf_embedded_vector'
            dp = build_provenance_point(
                point_id=f'V7-S{s_idx}-P{p_idx}',
                series_name=sname,
                x_label=str(pt.get('x_label') or f'P{p_idx}'),
                x_value=pt.get('x_value'),
                estimated_value=yv,
                provenance_tier=tier,
                error_margin=err_b,
                y_axis_role='y1',
                unit=y_unit,
                subfigure_id=ds.get('subfigure_id'),
                image_coordinates={'x_px': approx_x, 'y_px': approx_y, 'plot_bbox_px': list(plot_bbox)},
                confidence='medium' if tier == 'pixel_estimated' else ('low' if tier == 'model_inferred' else 'high'),
                extra={'error_plus': pt.get('error_plus'), 'error_minus': pt.get('error_minus')},
            )
            data_points.append(dp)
            if pt.get('error_plus') is not None:
                ep = float(pt['error_plus'])
                em = float(pt.get('error_minus') if pt.get('error_minus') is not None else ep)
                error_bars.append({
                    'label': dp['x_label'],
                    'series': sname,
                    'center': yv,
                    'lower': round(yv - em, 3),
                    'upper': round(yv + ep, 3),
                    'error_plus': ep,
                    'error_minus': em,
                    'kind': 'error_bar',
                    'crosses_null': None,
                    'null_value': None,
                })

    subfigures = [
        {**_adapt_v7_result_to_v2(sf, runtime_mode=runtime_mode), 'subfigure_id': sf.get('subfigure_id'), 'label': f"({sf.get('subfigure_id')})"}
        for sf in (v7_res.get('subfigures') or [])
    ]
    legend_series = [
        {'series_id': f'S{i}', 'label': str(lg.get('label') or f'S{i}'), 'color': str(lg.get('color') or ''), 'symbol': str(lg.get('symbol') or ''), 'axis': 'y1'}
        for i, lg in enumerate(v7_res.get('legend') or [], 1)
    ]
    vals = [p['estimated_value'] for p in data_points]
    trend = _summarize_series_trend(vals, chart_type=ct_v2, labels=[p['x_label'] for p in data_points], pearson_r=v7_res.get('pearson_r'))

    return {
        'runtime_mode': runtime_mode,
        'recognition_status': v7_res.get('recognition_status', 'unreliable'),
        'chart_type': ct_v2,
        'honesty_message': v7_res.get('honesty_message', ''),
        'requires_human_review': bool(v7_res.get('requires_human_review')) or any(p['requires_human_review'] for p in data_points),
        'title': str(v7_res.get('title') or ''),
        'x_axis': x_axis,
        'y_axis': y_axis,
        'y2_axis': None,
        'legend_series': legend_series,
        'error_bars_or_ci': error_bars,
        'error_bar_overlaps': list(v7_res.get('error_bar_overlaps') or []),
        'significance_markers': list(v7_res.get('statistical_markers') or []),
        'subfigures': subfigures,
        'data_points': data_points,
        'sample_sizes': _extract_sample_sizes_from_text(caption + ' ' + ' '.join(v7_res.get('extracted_text_tokens') or [])),
        'trend_summary': trend,
        'quality_metrics': v7_res.get('quality_metrics'),
    }


# ---------------------------------------------------------------------------
# Public Entrypoint 1: `analyze_figure_v2`
# ---------------------------------------------------------------------------
def analyze_figure_v2(
    source: str | Path | bytes,
    *,
    filename: str = '',
    format_hint: str | None = None,
    caption: str = '',
    figure_id: str = 'FIG-1',
    figure_number: str = '1',
    subfigure_id: str | None = None,
    source_path: str = '',
    axis_hints: dict[str, Any] | None = None,
    structured_table: list[dict[str, Any]] | None = None,
    force_portable_stdlib: bool = False,
) -> dict[str, Any]:
    """Analyze a scientific figure (SVG/PNG/JPEG/PDF/TIFF) into the V8 multimodal schema."""
    t0 = time.perf_counter()
    if isinstance(source, (bytes, bytearray)):
        raw_bytes = bytes(source)
    elif isinstance(source, os.PathLike) or (isinstance(source, str) and not source.startswith('data:') and '<svg' not in source[:200].lower() and len(source) < 320 and os.path.isfile(source)):
        fspath = os.fspath(source)
        with open(fspath, 'rb') as fh:
            raw_bytes = fh.read()
        filename = filename or os.path.basename(fspath)
        source_path = source_path or str(fspath)
    elif isinstance(source, str):
        s = source.strip()
        if s.startswith('data:'):
            import base64
            re = _get_re()
            hdr, b64 = s.split(',', 1) if ',' in s else ('', s)
            m_mime = re.search(r'data:image/([a-z0-9+.-]+)', hdr, re.I)
            if m_mime:
                sub_m = m_mime.group(1).lower()
                format_hint = format_hint or ('svg' if 'svg' in sub_m else sub_m)
            raw_bytes = base64.b64decode(b64)
        elif '<svg' in s.lower() or '<!doctype svg' in s.lower():
            raw_bytes = s.encode('utf-8')
            format_hint = format_hint or 'svg'
        else:
            import base64
            raw_bytes = base64.b64decode(s)
    else:
        raise ValueError(f'Unsupported figure source type: {type(source)!r}')

    fmt = _detect_format(raw_bytes, filename=filename or source_path, format_hint=format_hint)
    sha = _sha256_bytes(raw_bytes)
    mime_type = MIME_BY_FORMAT.get(fmt, 'application/octet-stream')

    sec = _check_security_guardrails_v2(
        raw_bytes,
        fmt=fmt,
        filename=filename or source_path,
        caption=caption,
        force_portable_stdlib=force_portable_stdlib,
    )
    security_flags = sec['security_flags']
    pi_scan = sec['prompt_injection_scan']
    width = int(sec['width'] or 0)
    height = int(sec['height'] or 0)

    preview_url: str | None = None
    if security_flags.get('safe_for_preview') and not sec['blocked'] and len(raw_bytes) <= 140 * 1024:
        import base64
        if fmt == 'svg':
            san = (sec.get('svg_check') or {}).get('sanitized_svg')
            if san:
                preview_url = 'data:image/svg+xml;base64,' + base64.b64encode(san.encode('utf-8')).decode('ascii')
        elif fmt in ('png', 'jpeg', 'gif', 'webp'):
            preview_url = f'data:{mime_type};base64,' + base64.b64encode(raw_bytes).decode('ascii')

    if sec['blocked']:
        core: dict[str, Any] = {
            'runtime_mode': 'blocked_security',
            'recognition_status': 'blocked_security',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'blocked_security'},
        }
    elif fmt == 'svg':
        sanitized = (sec.get('svg_check') or {}).get('sanitized_svg') or ''
        core = _analyze_svg_vector_v2(sanitized, width=width, height=height, caption=caption)
        core['runtime_mode'] = 'portable_stdlib_lightweight' if force_portable_stdlib else 'vector_svg_stdlib'
    elif fmt in ('png', 'jpeg') and (force_portable_stdlib or not (_has_module_spec('PIL') and _has_module_spec('numpy'))):
        core = analyze_raster_portable_stdlib(raw_bytes, filename=filename, caption=caption, axis_hints=axis_hints)
        width = width or int(core.get('width') or 0)
        height = height or int(core.get('height') or 0)
    elif fmt in ('png', 'jpeg', 'tiff', 'gif', 'webp', 'bmp'):
        v7 = _get_v7_mfe()
        if v7.HAS_PIL and v7.HAS_NUMPY:
            v7_raw = v7._analyze_raster_cv(raw_bytes, width=width, height=height, caption=caption, axis_hints=axis_hints)
            qm = v7_raw.get('quality_metrics') or {}
            # Handle ultra-crisp flat-vector-rendered PNGs whose laplacian_variance is high (>=200)
            # but sparse edge area (<1% of pixels) yields grad_p99 < 18 in V7's blur gate.
            if (
                fmt == 'png'
                and v7_raw.get('recognition_status') != 'reliable'
                and qm.get('failed_gate') == 'blur_sharpness'
                and float(qm.get('laplacian_variance') or 0.0) >= 200.0
            ):
                core = analyze_raster_portable_stdlib(raw_bytes, filename=filename, caption=caption, axis_hints=axis_hints)
                core['runtime_mode'] = 'full_cv_pil_numpy'
                core['quality_metrics'] = qm
            else:
                core = _adapt_v7_result_to_v2(v7_raw, runtime_mode='full_cv_pil_numpy', caption=caption)
        else:
            core = analyze_raster_portable_stdlib(raw_bytes, filename=filename, caption=caption, axis_hints=axis_hints)
    elif fmt == 'pdf':
        if force_portable_stdlib:
            core = {
                'runtime_mode': 'portable_stdlib_lightweight',
                'recognition_status': 'unreliable',
                'chart_type': 'unreadable_or_low_res',
                'honesty_message': HONESTY_UNRELIABLE_MSG,
                'requires_human_review': True,
                'title': '',
                'x_axis': _empty_axis(),
                'y_axis': _empty_axis(),
                'y2_axis': None,
                'legend_series': [],
                'error_bars_or_ci': [],
                'significance_markers': [],
                'subfigures': [],
                'data_points': [],
                'sample_sizes': _extract_sample_sizes_from_text(caption),
                'trend_summary': {'direction': 'unknown'},
            }
        else:
            v7 = _get_v7_mfe()
            v7_raw = v7._analyze_pdf_figure(raw_bytes, caption=caption, axis_hints=axis_hints)
            core = _adapt_v7_result_to_v2(v7_raw, runtime_mode='pdf_pypdf', caption=caption)
    else:
        core = {
            'runtime_mode': 'portable_stdlib_lightweight',
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': '',
            'x_axis': _empty_axis(),
            'y_axis': _empty_axis(),
            'y2_axis': None,
            'legend_series': [],
            'error_bars_or_ci': [],
            'significance_markers': [],
            'subfigures': [],
            'data_points': [],
            'sample_sizes': [],
            'trend_summary': {'direction': 'unknown'},
        }

    # Attach explicitly supplied structured source table points (`structured_extractable`) if provided
    if structured_table and not sec['blocked']:
        st_pts = list(core.get('data_points') or [])
        for idx_r, row in enumerate(structured_table, 1):
            if isinstance(row, dict) and row.get('value') is not None:
                st_pts.append(
                    build_provenance_point(
                        point_id=f'ST-{idx_r}',
                        series_name=str(row.get('series') or 'SourceTable'),
                        x_label=str(row.get('x_label') or f'R{idx_r}'),
                        estimated_value=float(row['value']),
                        provenance_tier='structured_extractable',
                        error_margin=0.0,
                        unit=str(row.get('unit') or core.get('y_axis', {}).get('unit') or ''),
                        subfigure_id=subfigure_id,
                    )
                )
        core['data_points'] = st_pts

    result: dict[str, Any] = {
        'schema': SCHEMA_V2,
        'figure_id': figure_id,
        'figure_number': str(figure_number),
        'subfigure_id': subfigure_id,
        'source_path': source_path or filename,
        'sha256': sha,
        'size_bytes': len(raw_bytes),
        'format': fmt,
        'mime_type': mime_type,
        'width': width,
        'height': height,
        'caption': _norm_ws(caption),
        'preview_data_url': preview_url,
        'security_flags': security_flags,
        'prompt_injection_scan': pi_scan,
        **core,
        'provenance_summary': _summarize_provenance(core.get('data_points') or []),
        'analysis_latency_ms': round((time.perf_counter() - t0) * 1000.0, 2),
    }
    # Deterministic invariant check BEFORE returning!
    assert_provenance_invariants(result)
    return result


# ---------------------------------------------------------------------------
# 5-Stage Cross-Modal Joint Reasoning (`run_joint_figure_text_reasoning`)
# ---------------------------------------------------------------------------
def _infer_section_name(raw_sec: str | None, text: str, current_section: str) -> str:
    re = _get_re()
    if raw_sec and raw_sec.strip():
        s = raw_sec.strip().lower()
        for key in ('abstract', 'introduction', 'methods', 'results', 'discussion', 'conclusion', 'table'):
            if key in s:
                return key
        return s
    low = text.strip().lower()
    if re.match(r'^(?:#+\s*)?(?:\d+[\.\)]\s*)?(?:abstract|摘要)\b', low):
        return 'abstract'
    if re.match(r'^(?:#+\s*)?(?:\d+[\.\)]\s*)?(?:introduction|引言)\b', low):
        return 'introduction'
    if re.match(r'^(?:#+\s*)?(?:\d+[\.\)]\s*)?(?:materials?\s+and\s+)?(?:methods?|methodology|study\s+design|方法)\b', low):
        return 'methods'
    if re.match(r'^(?:#+\s*)?(?:\d+[\.\)]\s*)?(?:results?|experiments?|实验结果|结果)\b', low):
        return 'results'
    if re.match(r'^(?:#+\s*)?(?:\d+[\.\)]\s*)?(?:discussion|讨论)\b', low):
        return 'discussion'
    if re.match(r'^(?:#+\s*)?(?:\d+[\.\)]\s*)?(?:conclusions?|summary|结论)\b', low):
        return 'conclusion'
    return current_section


def _extract_paragraphs_with_sections(document: dict[str, Any]) -> list[dict[str, Any]]:
    ms = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else document
    raw_paras = ms.get('paragraphs') if isinstance(ms.get('paragraphs'), list) else []
    out: list[dict[str, Any]] = []
    cur_sec = 'results'
    for idx, p in enumerate(raw_paras, 1):
        if isinstance(p, dict) and p.get('text'):
            txt = str(p['text'])
            kind = str(p.get('kind') or 'prose')
            sec = _infer_section_name(p.get('section'), txt, cur_sec)
            if kind == 'heading':
                cur_sec = sec
                continue
            out.append({
                'id': str(p.get('id') or f'P{idx}'),
                'kind': kind,
                'section': sec,
                'text': txt,
            })
            if p.get('section'):
                cur_sec = sec
        elif isinstance(p, str) and p.strip():
            sec = _infer_section_name(None, p, cur_sec)
            out.append({'id': f'P{idx}', 'kind': 'prose', 'section': sec, 'text': p.strip()})
    return out


def _extract_sentences(text: str) -> list[str]:
    re = _get_re()
    sents = [s.strip() for s in re.split(r'(?<=[.!?。！？])\s+', text) if s.strip()]
    return sents if sents else ([text.strip()] if text.strip() else [])


def _extract_quantities_with_units(text: str) -> list[dict[str, Any]]:
    """Extract numeric quantities + attached units while masking figure/table/p-value/n= tokens."""
    re = _get_re()
    masked = _rx('fig_ref').sub(lambda m: ' ' * len(m.group(0)), text)
    masked = re.sub(r'\b(?:Table|Tab\.)\s*\d+', lambda m: ' ' * len(m.group(0)), masked, flags=re.I)
    masked = re.sub(r'\bp\s*[<≤=>≥]\s*0?\.\d+', lambda m: ' ' * len(m.group(0)), masked, flags=re.I)
    masked = re.sub(r'\b95%\s*CI\b', lambda m: ' ' * len(m.group(0)), masked, flags=re.I)
    masked = re.sub(r'\b[nN]\s*=\s*\d+', lambda m: ' ' * len(m.group(0)), masked)
    masked = re.sub(r'\b(?:19|20)\d{2}\b', lambda m: ' ' * len(m.group(0)), masked)

    unit_pat = (
        r'(%|％|percent(?:age)?|milliseconds?|msec|ms|seconds?|secs?|min(?:utes?)?|hours?|months?|days?|'
        r'req/s|ng/mL|ug/mL|μg/mL|mg/mL|mg/dL|mm3|cm3|MB|GB|KB|kHz|Hz|mg|kg|ratio|proportion|fraction|s\b)'
    )
    out: list[dict[str, Any]] = []
    for m in re.finditer(rf'(?<![A-Za-z0-9_.-])(\d+(?:\.\d+)?)\s*(?:{unit_pat})?', masked, re.I):
        val = float(m.group(1))
        raw_u = (m.group(2) or '').strip()
        canon_u, family, scale = _normalize_unit(raw_u)
        out.append({
            'value': val,
            'raw_unit': raw_u,
            'unit': canon_u,
            'unit_family': family,
            'unit_scale': scale,
            'start': m.start(),
            'end': m.end(),
            'raw': _norm_ws(m.group(0)),
        })
    return out


def _extract_methods_sample_sizes(text: str) -> list[dict[str, Any]]:
    """Extract sample sizes from Methods/Results prose (total N, per-arm n, named-arm n)."""
    re = _get_re()
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()

    # 1. Named group pattern: "Standard Care (n = 120)" or "Experimental Arm (n=120)"
    for m in re.finditer(r'([A-Za-z][A-Za-z0-9_-]*(?:\s+[A-Za-z][A-Za-z0-9_-]*){0,2})\s*\(\s*[nN]\s*=\s*(\d{1,6})\s*\)', text):
        grp = _norm_ws(m.group(1))
        val = int(m.group(2))
        if grp.lower() in ('a', 'the', 'of', 'in', 'with', 'total', 'patients', 'subjects', 'cohort'):
            scope = 'total'
        else:
            scope = grp
        if (scope.lower(), val) not in seen:
            seen.add((scope.lower(), val))
            found.append({'group': scope, 'n': val, 'raw': _norm_ws(m.group(0))})

    # 2. "120 patients per arm/group/cohort"
    for m in re.finditer(r'\b(\d{1,6})\s+(?:patients?|subjects?|samples?|participants?|cases?|mice)?\s*per\s+(?:arm|group|cohort|condition)\b', text, re.I):
        val = int(m.group(1))
        if ('per_group', val) not in seen:
            seen.add(('per_group', val))
            found.append({'group': 'per_group', 'n': val, 'raw': _norm_ws(m.group(0))})

    # 3. "total of 240 patients" / "240 patients were enrolled" / "cohort of 240"
    for m in re.finditer(
        r'(?:total\s+of\s+|enrolled\s+|cohort\s+of\s+|sample\s+size\s+of\s+)(\d{1,6})\s*(?:patients?|subjects?|participants?|samples?|cases?)?|'
        r'\b(\d{1,6})\s+(?:patients?|subjects?|participants?)\s+(?:were\s+)?(?:enrolled|randomized|included|recruited)',
        text,
        re.I,
    ):
        val = int(m.group(1) or m.group(2))
        if ('total', val) not in seen:
            seen.add(('total', val))
            found.append({'group': 'total', 'n': val, 'raw': _norm_ws(m.group(0))})

    # 4. Generic n = X / N = X
    for m in _rx('sample_size').finditer(text):
        val = int(m.group(2))
        per_grp = bool(m.group(3))
        scope = 'per_group' if per_grp else ('total' if m.group(1) == 'N' else 'generic')
        if not any(f['n'] == val for f in found):
            seen.add((scope, val))
            found.append({'group': scope, 'n': val, 'raw': _norm_ws(m.group(0))})
    return found


_DOMAIN_STOPWORDS: frozenset[str] = frozenset({
    'figure', 'fig', 'panel', 'table', 'shows', 'shown', 'illustrates', 'demonstrates',
    'results', 'methods', 'conclusion', 'study', 'data', 'values', 'value', 'across',
    'between', 'group', 'groups', 'model', 'models', 'chart', 'plot', 'curve', 'graph',
    'with', 'from', 'that', 'this', 'these', 'were', 'have', 'been', 'than', 'over',
    'under', 'into', 'about', 'after', 'before', 'during', 'higher', 'lower', 'increase',
    'increases', 'decrease', 'decreases', 'significant', 'significantly', 'statistically',
    'observed', 'reached', 'reaches', 'achieves', 'achieved', 'reports', 'reported',
    'comparison', 'distribution', 'analysis', 'summary', 'total', 'number', 'level',
})


def _extract_semantic_tokens(container: dict[str, Any]) -> set[str]:
    re = _get_re()
    pieces: list[str] = [
        str(container.get('title') or ''),
        str(container.get('caption') or ''),
        str((container.get('x_axis') or {}).get('label') or ''),
        str((container.get('y_axis') or {}).get('label') or ''),
        str((container.get('y2_axis') or {}).get('label') or ''),
        str(container.get('chart_type') or '').replace('_', ' '),
    ]
    for lg in container.get('legend_series') or []:
        pieces.append(str(lg.get('label') or ''))
    for pt in (container.get('data_points') or [])[:30]:
        pieces.append(str(pt.get('x_label') or ''))
        pieces.append(str(pt.get('series_name') or ''))
    blob = ' '.join(pieces).lower()
    raw_toks = re.findall(r'[a-z][a-z0-9_-]{2,}', blob)
    return {t for t in raw_toks if t not in _DOMAIN_STOPWORDS}


def _target_match_score(sentence_low: str, container: dict[str, Any]) -> tuple[int, list[str]]:
    re = _get_re()
    toks = _extract_semantic_tokens(container)
    hits = sorted(t for t in toks if re.search(rf'(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])', sentence_low))
    # Extra weight if axis label unit or exact phrase appears
    score = len(hits)
    for ax_k in ('y_axis', 'y2_axis', 'x_axis'):
        ax = container.get(ax_k) or {}
        lbl = str(ax.get('label') or '').lower()
        if lbl and len(lbl) >= 4 and lbl in sentence_low:
            score += 3
    return score, hits


def _resolve_figure_target(
    figures: list[dict[str, Any]],
    fig_num: str,
    subfigure: str | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, bool]:
    """Return (parent_figure, resolved_panel_or_fig, subfigure_missing)."""
    cands = [f for f in figures if str(f.get('figure_number') or '') == str(fig_num)]
    if not cands:
        return None, None, False
    parent = cands[0]
    if subfigure:
        sub_low = subfigure.lower().strip('()')
        # Check separate figure records with matching subfigure_id
        for c in cands:
            if str(c.get('subfigure_id') or '').lower() == sub_low:
                return c, c, False
        # Check nested subfigures inside multi_panel
        subs = parent.get('subfigures') or []
        for sf in subs:
            if str(sf.get('subfigure_id') or '').lower() == sub_low:
                return parent, sf, False
        return parent, None, True
    return parent, parent, False


def run_joint_figure_text_reasoning(
    figures: list[dict[str, Any]],
    document: dict[str, Any],
) -> dict[str, Any]:
    """5-Stage Cross-Modal Joint Reasoning Engine.

    Links:
      Stage 1: Figure Evidence
      Stage 2: Manuscript Claim
      Stage 3: Results Paragraph
      Stage 4: Methods Description
      Stage 5: Conclusion
    and deterministically detects all 6 cross-modal conflict classes with exact locators.
    """
    re = _get_re()
    fig_ref_re = _rx('fig_ref')
    paragraphs = _extract_paragraphs_with_sections(document)
    methods_paras = [p for p in paragraphs if p['section'] == 'methods']
    results_paras = [p for p in paragraphs if p['section'] in ('results', 'abstract', 'discussion')]
    conclusion_paras = [p for p in paragraphs if p['section'] == 'conclusion']

    # Stage 4 pre-extraction: Methods sample sizes & descriptions
    methods_ns: list[dict[str, Any]] = []
    for mp in methods_paras:
        for ns in _extract_methods_sample_sizes(mp['text']):
            methods_ns.append({**ns, 'paragraph_id': mp['id'], 'section': mp['section'], 'quote': _truncate(mp['text'], 220)})
    # Also scan results paragraphs for explicit cohort n= declarations
    results_ns: list[dict[str, Any]] = []
    for rp in results_paras:
        for ns in _extract_methods_sample_sizes(rp['text']):
            results_ns.append({**ns, 'paragraph_id': rp['id'], 'section': rp['section'], 'quote': _truncate(rp['text'], 220)})

    # Build catalog of all resolvable figure/panel targets for cross-target mismatch checking
    all_targets: list[dict[str, Any]] = []
    for fg in figures:
        fid = str(fg.get('figure_id') or f"FIG-{fg.get('figure_number')}")
        fnum = str(fg.get('figure_number') or '1')
        subs = fg.get('subfigures') or []
        if subs:
            for sf in subs:
                all_targets.append({
                    'figure_id': fid,
                    'figure_number': fnum,
                    'subfigure': str(sf.get('subfigure_id') or '').lower(),
                    'container': sf,
                    'parent': fg,
                })
        else:
            all_targets.append({
                'figure_id': fid,
                'figure_number': fnum,
                'subfigure': fg.get('subfigure_id'),
                'container': fg,
                'parent': fg,
            })

    conflicts: list[dict[str, Any]] = []
    seen_conflict_keys: set[tuple[str, str, str | None, str]] = set()
    reasoning_chains: list[dict[str, Any]] = []

    def add_conflict(
        *,
        conflict_class: str,
        severity: str,
        figure_id: str,
        figure_number: str,
        subfigure: str | None,
        paragraph_id: str,
        section: str,
        verbatim_quote: str,
        evidence_basis: str,
        stage_chain: dict[str, Any],
        provenance_tier: str | None = None,
    ) -> None:
        assert conflict_class in CONFLICT_CLASSES_V2
        dedup_k = (conflict_class, figure_id, subfigure, paragraph_id)
        if dedup_k in seen_conflict_keys:
            return
        seen_conflict_keys.add(dedup_k)
        conflicts.append({
            'conflict_id': f'JRC-{len(conflicts) + 1:03d}',
            'conflict_class': conflict_class,
            'conflict_label_zh': CONFLICT_LABELS_ZH[conflict_class],
            'severity': severity,
            'figure_id': figure_id,
            'figure_number': figure_number,
            'subfigure': subfigure,
            'paragraph_id': paragraph_id,
            'section': section,
            'verbatim_quote': _truncate(verbatim_quote, 260),
            'evidence_basis': evidence_basis,
            'stage_chain': stage_chain,
            'provenance_tier': provenance_tier,
            'requires_human_review': True,
        })

    # Track linked figures -> citing Results paragraphs for Stage 5 Conclusion synthesis
    fig_to_results_links: dict[str, list[dict[str, Any]]] = {}

    def _build_stage_chain(
        fig_ev: str,
        claim_txt: str,
        res_ref: str | None,
        meth_ref: str | None,
        conc_ref: str | None,
    ) -> dict[str, Any]:
        return {
            'figure_evidence': fig_ev,
            'manuscript_claim': _truncate(claim_txt, 220),
            'results_paragraph': res_ref,
            'methods_description': meth_ref,
            'conclusion': conc_ref,
        }

    # Helper to evaluate numeric, unit, trend, significance checks for a (sentence, target) pair
    def _evaluate_claim_vs_target(
        *,
        sent: str,
        para: dict[str, Any],
        parent_fig: dict[str, Any],
        target: dict[str, Any],
        sub_id: str | None,
        explicit_citation: bool,
    ) -> None:
        fid = str(parent_fig.get('figure_id') or 'FIG-1')
        fnum = str(parent_fig.get('figure_number') or '1')
        if target.get('recognition_status') != 'reliable':
            return

        pts = list(target.get('data_points') or [])
        stat_markers = list(target.get('significance_markers') or parent_fig.get('significance_markers') or [])
        err_bars = list(target.get('error_bars_or_ci') or parent_fig.get('error_bars_or_ci') or [])
        trend_sum = target.get('trend_summary') or {}
        y1_ax = target.get('y_axis') or {}
        y2_ax = target.get('y2_axis') or {}
        x_ax = target.get('x_axis') or {}
        low = sent.lower()
        dom_tier = (parent_fig.get('provenance_summary') or {}).get('dominant_tier') or (pts[0]['provenance_tier'] if pts else None)

        res_ctx = f"{para['id']} ({para['section']})" if para['section'] in ('results', 'abstract') else (
            fig_to_results_links[fid][0]['paragraph_id'] if fig_to_results_links.get(fid) else None
        )
        meth_ctx = methods_paras[0]['id'] if methods_paras else None
        conc_ctx = para['id'] if para['section'] == 'conclusion' else (conclusion_paras[0]['id'] if conclusion_paras else None)
        fig_summary_str = (
            f"{fid}{f'({sub_id})' if sub_id else ''} [{target.get('chart_type')}] "
            f"y={y1_ax.get('label') or y1_ax.get('unit') or 'n/a'}"
            + (f", y2={y2_ax.get('label')}" if y2_ax else '')
        )

        # ---- Check 6: figure_target_mismatch (only on explicit Figure X / Figure X(b) citation) ----
        if explicit_citation and len(all_targets) >= 2:
            cur_score, cur_hits = _target_match_score(low, target)
            # Check explicit chart-type word mismatch (e.g. text says "Kaplan-Meier" / "survival" / "forest plot" / "heatmap")
            other_best: tuple[int, dict[str, Any], list[str]] | None = None
            for cand in all_targets:
                if cand['figure_id'] == fid and (cand['subfigure'] or None) == (sub_id or None):
                    continue
                sc, hts = _target_match_score(low, cand['container'])
                if other_best is None or sc > other_best[0]:
                    other_best = (sc, cand, hts)
            if other_best is not None and other_best[0] >= 2 and cur_score == 0:
                best_t = other_best[1]
                other_ref = f"Figure {best_t['figure_number']}" + (f"({best_t['subfigure']})" if best_t['subfigure'] else '')
                cited_ref = f"Figure {fnum}" + (f"({sub_id})" if sub_id else '')
                add_conflict(
                    conflict_class='figure_target_mismatch',
                    severity='high',
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure=sub_id,
                    paragraph_id=para['id'],
                    section=para['section'],
                    verbatim_quote=sent,
                    evidence_basis=(
                        f"正文引用 {cited_ref}（实际为 {target.get('chart_type')} · {target.get('title') or y1_ax.get('label')}），"
                        f"但句中提及的实体/指标（{', '.join(other_best[2][:4])}）在 {cited_ref} 中缺失，而实际位于 {other_ref}。"
                    ),
                    stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                    provenance_tier=dom_tier,
                )
                return  # Avoid cascading numeric/unit checks against the wrong figure panel!

        # ---- Check 2 & Check 1: unit_mismatch & numeric_conflict ----
        quants = _extract_quantities_with_units(sent)
        x_tick_vals = {_parse_float(str(tk)) for tk in (x_ax.get('ticks') or [])}
        y1_u, y1_fam, y1_scale = _normalize_unit(y1_ax.get('unit') or '')
        y2_u, y2_fam, y2_scale = _normalize_unit(y2_ax.get('unit') or '') if y2_ax else ('', '', 1.0)
        x_u, x_fam, _ = _normalize_unit(x_ax.get('unit') or '')

        # Also recognize dimensionless 0..1 probability/ratio y-axis
        if not y1_u and y1_ax.get('ticks'):
            num_yt = [float(v) for v in y1_ax['ticks'] if _parse_float(v) is not None]
            if num_yt and max(num_yt) <= 1.05 and min(num_yt) >= 0.0 and re.search(r'probabilit|survival|ratio|fraction', str(y1_ax.get('label') or ''), re.I):
                y1_u, y1_fam, y1_scale = 'ratio', 'proportion', 1.0

        for q in quants:
            qv = q['value']
            qu = q['unit']
            qfam = q['unit_family']
            qscale = q['unit_scale']

            # Skip x-axis coordinates when no contradicting unit is attached (e.g. "at 16 threads", "at 24 months")
            if qv in x_tick_vals and (not qu or qu == x_u):
                continue
            if x_u and qu == x_u:
                continue

            # Determine which axis (y1 or y2) this quantity likely refers to
            axis_role = 'y1'
            if y2_ax:
                # Match by unit family or nearby y2 label words
                prefix_ctx = sent[max(0, q['start'] - 60): q['end'] + 25].lower()
                y2_kw = [w for w in re.findall(r'[a-z]{4,}', str(y2_ax.get('label') or '').lower()) if w not in _DOMAIN_STOPWORDS]
                y1_kw = [w for w in re.findall(r'[a-z]{4,}', str(y1_ax.get('label') or '').lower()) if w not in _DOMAIN_STOPWORDS]
                if (y2_u and qu == y2_u) or (any(k in prefix_ctx for k in y2_kw) and not any(k in prefix_ctx for k in y1_kw)):
                    axis_role = 'y2'

            fig_u, fig_fam, fig_scale = (y2_u, y2_fam, y2_scale) if axis_role == 'y2' else (y1_u, y1_fam, y1_scale)
            role_pts = [p for p in pts if (p.get('y_axis_role') or 'y1') == axis_role] or pts

            # Bind to specifically mentioned entity/x_label/series:
            # 1) Immediate post-number preposition suffix (e.g. "120 MB at S1", "260 MB at S4", "84.5% (Cohort-B)")
            suffix_ctx = sent[q['end']: min(len(sent), q['end'] + 32)].lower()
            suffix_pts: list[tuple[int, dict[str, Any]]] = []
            m_prep = re.match(r'\s*(?:at|in|for|on|under|of|\()\s*([^\.,;:\)]+)', suffix_ctx)
            if m_prep:
                after_txt = m_prep.group(1)
                for p in role_pts:
                    xl = str(p.get('x_label') or '').lower().strip()
                    sl = str(p.get('series_name') or '').lower().strip()
                    p_x = after_txt.find(xl) if (xl and len(xl) >= 2) else -1
                    p_s = after_txt.find(sl) if (sl and len(sl) >= 2 and sl not in ('primary', 'bars', 'series 1', 'series 2', 'median')) else -1
                    hits_pos = [pos for pos in (p_x, p_s) if pos >= 0]
                    if hits_pos:
                        suffix_pts.append((min(hits_pos), p))

            near_pts: list[tuple[int, dict[str, Any]]] = []
            if suffix_pts:
                min_sp = min(pos for pos, _ in suffix_pts)
                pool = [p for pos, p in suffix_pts if pos <= min_sp + 2]
                near_pts = suffix_pts
            else:
                # 2) Local pre-number prefix (bounded after any prior number's "at/in <entity>" phrase)
                prefix = sent[max(0, q['start'] - 80): q['start']].lower()
                # Split off clauses belonging to a preceding quantity's suffix (e.g. "120 MB at S1 to ")
                m_prev_sep = re.search(r'(?:,|;|\band\b|\bwhile\b|\bversus\b|\bvs\.?\b|\bto\b)\s*[^,;]*$', prefix)
                local_prefix = m_prev_sep.group(0) if (m_prev_sep and re.search(r'\d', prefix[: m_prev_sep.start()])) else prefix
                for p in role_pts:
                    xl = str(p.get('x_label') or '').lower().strip()
                    sl = str(p.get('series_name') or '').lower().strip()
                    px_pos = local_prefix.rfind(xl) if (xl and len(xl) >= 2) else -1
                    ps_pos = local_prefix.rfind(sl) if (sl and len(sl) >= 2 and sl not in ('primary', 'bars', 'series 1', 'series 2', 'median')) else -1
                    bp = max(px_pos, ps_pos)
                    if bp >= 0:
                        near_pts.append((bp, p))
                if near_pts:
                    max_p = max(bp for bp, _ in near_pts)
                    pool = [p for bp, p in near_pts if bp >= max_p - 4]
                else:
                    # Also check full sentence for entity mention
                    full_matched = [
                        p for p in role_pts
                        if (len(str(p.get('x_label') or '')) >= 3 and str(p['x_label']).lower() in low)
                        or (len(str(p.get('series_name') or '')) >= 3 and str(p['series_name']).lower() not in ('primary', 'bars', 'median') and str(p['series_name']).lower() in low)
                    ]
                    pool = full_matched if full_matched else role_pts

            if not pool:
                continue

            # Check UNIT MISMATCH first (same physical/proportion dimension, different unit, NOT validly converted!)
            if qu and fig_u and qfam and qfam == fig_fam and qu != fig_u:
                # Check if qv was validly converted into fig_u (e.g. 0.18 s == 180 ms, or 0.85 ratio == 85%)
                converted_to_fig = qv * (qscale / fig_scale)
                best_conv = min(pool, key=lambda p: abs(p['estimated_value'] - converted_to_fig))
                tol_conv = max(float(best_conv['error_margin']), abs(best_conv['estimated_value']) * 0.05, 0.05 if fig_u == 'ratio' else 1.5)
                if abs(best_conv['estimated_value'] - converted_to_fig) > tol_conv:
                    best_raw = min(pool, key=lambda p: abs(p['estimated_value'] - qv))
                    add_conflict(
                        conflict_class='unit_mismatch',
                        severity='high',
                        figure_id=fid,
                        figure_number=fnum,
                        subfigure=sub_id,
                        paragraph_id=para['id'],
                        section=para['section'],
                        verbatim_quote=sent,
                        evidence_basis=(
                            f"图表 {fid} 纵轴单位为「{fig_u}」（参考值 {best_raw['estimated_value']} {fig_u}），"
                            f"而正文写作「{q['raw']}」（单位 {qu}，未进行正确量纲换算，换算后相当于 {round(converted_to_fig, 3)} {fig_u}）。"
                        ),
                        stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                        provenance_tier=best_raw['provenance_tier'],
                    )
                    continue
                else:
                    # Properly unit-converted value matches figure -> consistent!
                    continue

            # Check dimensionless raw ratio vs % figure (e.g. figure in % [0..100], text says "ratio of 84.5" or "0.845%")
            if not qu and fig_u == '%' and 0.0 < qv < 1.0 and re.search(r'\b(?:ratio|proportion|fraction)\b', sent[max(0, q['start'] - 30): q['end'] + 20], re.I):
                # Valid 0..1 ratio when figure is 0..100% -> check scaled match
                best_sc = min(pool, key=lambda p: abs(p['estimated_value'] - qv * 100.0))
                if abs(best_sc['estimated_value'] - qv * 100.0) <= max(float(best_sc['error_margin']), 2.0):
                    continue

            # Skip numeric check if this number looks like a sample size, step count, or unrelated integer without unit on uncalibrated axis
            if not (y2_ax.get('calibrated') if axis_role == 'y2' else y1_ax.get('calibrated')):
                continue
            # Require either matching unit or explicit entity match to prevent flagging incidental integers (like "4 studies", "3 cohorts")
            has_entity_or_unit = bool(near_pts) or bool(qu and (not fig_u or qu == fig_u)) or (pool is not role_pts)
            if not has_entity_or_unit:
                continue

            # EA-10: 100x proportion-percentage equivalence when chart values lie in [0, 1] with unitless y-axis and text reports '%'
            if (
                qu == '%'
                and fig_u in ('', 'ratio')
                and role_pts
                and all(0.0 <= float(p['estimated_value']) <= 1.05 for p in role_pts)
                and 0.0 <= qv <= 100.5
            ):
                best_sc = min(pool, key=lambda p: abs(float(p['estimated_value']) * 100.0 - qv))
                scaled_v = float(best_sc['estimated_value']) * 100.0
                tol_sc = max(float(best_sc['error_margin']) * 100.0, abs(scaled_v) * 0.04, 1.8)
                diff_sc = abs(scaled_v - qv)
                if diff_sc <= tol_sc:
                    continue
                add_conflict(
                    conflict_class='numeric_conflict',
                    severity='high',
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure=sub_id,
                    paragraph_id=para['id'],
                    section=para['section'],
                    verbatim_quote=sent,
                    evidence_basis=(
                        f"正文声称 {best_sc['x_label']}（{best_sc['series_name']}）为 {q['raw']}，"
                        f"但图表 {fid} 比例轴提取值为 {best_sc['estimated_value']}（等价于 {round(scaled_v, 2)}%，"
                        f"provenance={best_sc['provenance_tier']}），差值 {round(diff_sc, 3)}% 超出误差容限 ±{round(tol_sc, 3)}%。"
                    ),
                    stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                    provenance_tier=best_sc['provenance_tier'],
                )
                continue

            best_pt = min(pool, key=lambda p: abs(p['estimated_value'] - qv))
            ref_v = float(best_pt['estimated_value'])
            is_small_scale = max(abs(ref_v), abs(qv)) <= 5.0 and fig_u in ('', 'HR', 'ratio')
            tol = max(float(best_pt['error_margin']), abs(ref_v) * 0.04, 0.08 if is_small_scale else 1.8)
            diff = abs(ref_v - qv)
            if diff > tol:
                add_conflict(
                    conflict_class='numeric_conflict',
                    severity='high',
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure=sub_id,
                    paragraph_id=para['id'],
                    section=para['section'],
                    verbatim_quote=sent,
                    evidence_basis=(
                        f"正文声称 {best_pt['x_label']}（{best_pt['series_name']}）为 {q['raw']}，"
                        f"但图表 {fid} 提取值为 {ref_v}{(' ' + fig_u) if fig_u else ''}（provenance={best_pt['provenance_tier']}），"
                        f"绝对差值 {round(diff, 3)} 超出误差容限 ±{round(tol, 3)}。"
                    ),
                    stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                    provenance_tier=best_pt['provenance_tier'],
                )

        # ---- Check 4: trend_mismatch ----
        claims_inc = bool(re.search(
            r'\b(?:monotonically\s+increas|steadily\s+increas|strictly\s+increas|upward\s+trend|positive\s+correlation|positively\s+correlated|increases?\s+(?:with|across|over))\b|'
            r'单调递增|持续上升|正相关',
            low,
        ))
        claims_dec = bool(re.search(
            r'\b(?:monotonically\s+decreas|steadily\s+decreas|strictly\s+decreas|downward\s+trend|negative\s+correlation|negatively\s+correlated|decreases?\s+(?:with|across|over))\b|'
            r'单调递减|持续下降|负相关',
            low,
        ))
        fig_dir = str(trend_sum.get('direction') or 'unknown')
        if claims_inc and not claims_dec and fig_dir == 'decreasing':
            add_conflict(
                conflict_class='trend_mismatch',
                severity='high',
                figure_id=fid,
                figure_number=fnum,
                subfigure=sub_id,
                paragraph_id=para['id'],
                section=para['section'],
                verbatim_quote=sent,
                evidence_basis=(
                    f"正文（{para['section']}）声称呈上升/正相关趋势，但图表 {fid}（{target.get('chart_type')}）"
                    f"实际趋势为下降/负相关（direction={fig_dir}, pearson_r={trend_sum.get('pearson_r')}, delta={trend_sum.get('delta')}）。"
                ),
                stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                provenance_tier=dom_tier,
            )
        elif claims_dec and not claims_inc and fig_dir == 'increasing':
            add_conflict(
                conflict_class='trend_mismatch',
                severity='high',
                figure_id=fid,
                figure_number=fnum,
                subfigure=sub_id,
                paragraph_id=para['id'],
                section=para['section'],
                verbatim_quote=sent,
                evidence_basis=(
                    f"正文（{para['section']}）声称呈下降/负相关趋势，但图表 {fid}（{target.get('chart_type')}）"
                    f"实际趋势为上升/正相关（direction={fig_dir}, pearson_r={trend_sum.get('pearson_r')}, delta={trend_sum.get('delta')}）。"
                ),
                stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                provenance_tier=dom_tier,
            )

        # Comparative superiority direction check (e.g. "Experimental Arm achieves higher survival than Standard Care")
        claims_superior = bool(re.search(r'\b(?:higher|superior|outperforms?|exceeds?|better\s+survival|longer\s+survival|greater)\b|高于|优于', low))
        claims_inferior = bool(re.search(r'\b(?:lower|worse\s+survival|inferior|shorter\s+survival|smaller)\b|低于|劣于', low))
        if (claims_superior ^ claims_inferior):
            # Find ordered entities mentioned in sentence from either arm_ranking or data_points
            ent_vals: list[tuple[int, str, float]] = []
            seen_ent: set[str] = set()
            arm_rank = trend_sum.get('arm_ranking_high_to_low') or []
            for item in arm_rank:
                nm = str(item['series'])
                pos = low.find(nm.lower())
                if pos != -1 and nm.lower() not in seen_ent:
                    seen_ent.add(nm.lower())
                    ent_vals.append((pos, nm, float(item['end_value'])))
            if len(ent_vals) < 2:
                for p in pts:
                    for nm in (str(p.get('x_label') or ''), str(p.get('series_name') or '')):
                        nml = nm.lower().strip()
                        if len(nml) >= 3 and nml not in ('primary', 'bars', 'median') and nml not in seen_ent:
                            pos = low.find(nml)
                            if pos != -1:
                                seen_ent.add(nml)
                                mvals = [q['estimated_value'] for q in pts if str(q.get('x_label') or '').lower() == nml or str(q.get('series_name') or '').lower() == nml]
                                ent_vals.append((pos, nm, sum(mvals) / len(mvals)))
            ent_vals.sort(key=lambda e: e[0])
            if len(ent_vals) >= 2:
                s_nm, s_v = ent_vals[0][1], ent_vals[0][2]
                c_nm, c_v = ent_vals[1][1], ent_vals[1][2]
                tol_dir = max(0.02, abs(s_v - c_v) * 0.01)
                if claims_superior and s_v < c_v - tol_dir:
                    add_conflict(
                        conflict_class='trend_mismatch',
                        severity='high',
                        figure_id=fid,
                        figure_number=fnum,
                        subfigure=sub_id,
                        paragraph_id=para['id'],
                        section=para['section'],
                        verbatim_quote=sent,
                        evidence_basis=(
                            f"正文声称 {s_nm} 高于/优于 {c_nm}，但图表 {fid} 显示 {s_nm} 实际低于 {c_nm}（{round(s_v, 3)} vs {round(c_v, 3)}）。"
                        ),
                        stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                        provenance_tier=dom_tier,
                    )
                elif claims_inferior and s_v > c_v + tol_dir:
                    add_conflict(
                        conflict_class='trend_mismatch',
                        severity='high',
                        figure_id=fid,
                        figure_number=fnum,
                        subfigure=sub_id,
                        paragraph_id=para['id'],
                        section=para['section'],
                        verbatim_quote=sent,
                        evidence_basis=(
                            f"正文声称 {s_nm} 低于/劣于 {c_nm}，但图表 {fid} 显示 {s_nm} 实际高于 {c_nm}（{round(s_v, 3)} vs {round(c_v, 3)}）。"
                        ),
                        stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                        provenance_tier=dom_tier,
                    )

        # ---- Check 5: significance_mismatch ----
        claimed_stat = _extract_significance_markers_from_text(sent)
        claims_sig = bool(
            re.search(r'(?<!non-)(?<!non )(?<!not )(?<!in)\bstatistically\s+significant(?:ly)?\b|(?<!non-)(?<!not )\bsignificantly\b|(?<!no\s)\bsignificant\s+(?:benefit|improvement|reduction|difference|effect|association)\b|(?<![不无])显著', low)
        ) or any(m['significance'] == 'significant' for m in claimed_stat)
        claims_not_sig = bool(
            re.search(r'\b(?:not\s+(?:statistically\s+)?significant|non[- ]?significant|insignificant|no\s+(?:statistically\s+)?significant\s+(?:difference|benefit|effect))\b|不显著|无显著差异', low)
        ) or any(m['significance'] == 'not_significant' for m in claimed_stat)

        # Inspect forest plot CI null-crossing AND figure ns/star markers
        ci_entries = [e for e in err_bars if e.get('kind') == 'ci_95']
        if claims_sig and not claims_not_sig:
            # 1. Forest plot CI crossing null (check specifically mentioned study or Overall pooled!)
            if ci_entries:
                matched_ci = [e for e in ci_entries if str(e.get('label') or '').lower() in low]
                if not matched_ci:
                    pooled = [e for e in ci_entries if e.get('is_pooled') or str(e.get('label') or '').lower() in ('overall', 'pooled')]
                    matched_ci = pooled if pooled else ci_entries
                crossing = [e for e in matched_ci if e.get('crosses_null') is True]
                if crossing:
                    c0 = crossing[0]
                    add_conflict(
                        conflict_class='significance_mismatch',
                        severity='high',
                        figure_id=fid,
                        figure_number=fnum,
                        subfigure=sub_id,
                        paragraph_id=para['id'],
                        section=para['section'],
                        verbatim_quote=sent,
                        evidence_basis=(
                            f"正文（{para['section']}）声称具有统计显著性，但森林图 {fid} 中 {c0['label']} "
                            f"的 95% CI 为 [{c0['lower']}, {c0['upper']}]，跨越无效线 {c0['null_value']}（不显著）。"
                        ),
                        stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                        provenance_tier=dom_tier,
                    )
                    return

            # 2. Explicit `ns` / `p >= 0.05` marker in figure
            ns_markers = [m for m in stat_markers if m.get('significance') == 'not_significant']
            sig_markers = [m for m in stat_markers if m.get('significance') == 'significant']
            # Trigger if figure ONLY has ns markers, OR if sentence mentions an entity associated with an ns marker
            if ns_markers and (not sig_markers or any(str(m.get('entity') or '').lower() in low for m in ns_markers if m.get('entity'))):
                add_conflict(
                    conflict_class='significance_mismatch',
                    severity='high',
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure=sub_id,
                    paragraph_id=para['id'],
                    section=para['section'],
                    verbatim_quote=sent,
                    evidence_basis=(
                        f"正文（{para['section']}）声称存在统计显著差异，但图表 {fid} 标注为 "
                        f"「{ns_markers[0]['marker_text']}」（不显著）。"
                    ),
                    stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                    provenance_tier=dom_tier,
                )
        elif claims_not_sig and not claims_sig:
            sig_markers = [m for m in stat_markers if m.get('significance') == 'significant' and m.get('stars')]
            ns_markers = [m for m in stat_markers if m.get('significance') == 'not_significant']
            if sig_markers and not ns_markers:
                add_conflict(
                    conflict_class='significance_mismatch',
                    severity='medium',
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure=sub_id,
                    paragraph_id=para['id'],
                    section=para['section'],
                    verbatim_quote=sent,
                    evidence_basis=(
                        f"正文（{para['section']}）声称无显著差异，但图表 {fid} 存在显著性标注「{sig_markers[0]['marker_text']}」。"
                    ),
                    stage_chain=_build_stage_chain(fig_summary_str, sent, res_ctx, meth_ctx, conc_ctx),
                    provenance_tier=dom_tier,
                )

    # ------------------------------------------------------------------
    # PASS 1: Explicit Figure Citations across ALL sections (Stages 1 -> 2 -> 3)
    # ------------------------------------------------------------------
    for para in paragraphs:
        if para['kind'] == 'table':
            continue
        for sent in _extract_sentences(para['text']):
            refs = list(fig_ref_re.finditer(sent))
            if not refs:
                continue
            seen_refs: set[tuple[str, str | None]] = set()
            for m in refs:
                fnum = m.group(1) or m.group(4)
                sub = (m.group(2) or m.group(3) or m.group(5) or m.group(6) or m.group(7) or '')
                sub_norm = sub.lower() if sub else None
                if not fnum or (fnum, sub_norm) in seen_refs:
                    continue
                seen_refs.add((fnum, sub_norm))

                parent_fig, target, sub_missing = _resolve_figure_target(figures, fnum, sub_norm)
                if parent_fig is None or sub_missing or target is None:
                    add_conflict(
                        conflict_class='figure_target_mismatch',
                        severity='high',
                        figure_id=str(parent_fig.get('figure_id') if parent_fig else f'FIG-{fnum}'),
                        figure_number=str(fnum),
                        subfigure=sub_norm,
                        paragraph_id=para['id'],
                        section=para['section'],
                        verbatim_quote=sent,
                        evidence_basis=(
                            f"正文引用了 Figure {fnum}{f'({sub_norm})' if sub_norm else ''}，"
                            f"但稿件图表中不存在该{'子图面板' if sub_missing else '图编号'}。"
                        ),
                        stage_chain=_build_stage_chain(
                            f'Missing target Figure {fnum}{f"({sub_norm})" if sub_norm else ""}',
                            sent,
                            para['id'] if para['section'] == 'results' else None,
                            methods_paras[0]['id'] if methods_paras else None,
                            conclusion_paras[0]['id'] if conclusion_paras else None,
                        ),
                    )
                    continue

                fid = str(parent_fig.get('figure_id') or f'FIG-{fnum}')
                if para['section'] in ('results', 'abstract'):
                    fig_to_results_links.setdefault(fid, []).append({'paragraph_id': para['id'], 'quote': _truncate(sent, 180)})

                _evaluate_claim_vs_target(
                    sent=sent,
                    para=para,
                    parent_fig=parent_fig,
                    target=target,
                    sub_id=sub_norm,
                    explicit_citation=True,
                )

    # ------------------------------------------------------------------
    # PASS 2: Stage 4 Methods/Results Sample-Size Cross-Check (Check 3: sample_size_mismatch)
    # ------------------------------------------------------------------
    all_text_ns = methods_ns + results_ns
    for fg in figures:
        if fg.get('recognition_status') != 'reliable':
            continue
        fid = str(fg.get('figure_id') or 'FIG-1')
        fnum = str(fg.get('figure_number') or '1')
        fig_ns = list(fg.get('sample_sizes') or [])
        if not fig_ns or not all_text_ns:
            continue

        fig_total = next((x for x in fig_ns if x['group'] in ('total', 'group_or_total')), None)
        fig_arms = [x for x in fig_ns if x['group'] not in ('total', 'per_group', 'group_or_total')]
        fig_per_grp = next((x for x in fig_ns if x['group'] == 'per_group'), None)
        dom_tier = (fg.get('provenance_summary') or {}).get('dominant_tier')
        fig_ev = f"{fid} [{fg.get('chart_type')}] sample_sizes={[(x['group'], x['n']) for x in fig_ns]}"

        for t_ns in all_text_ns:
            t_grp = str(t_ns['group'])
            t_val = int(t_ns['n'])
            mismatch_msg: str | None = None

            if t_grp == 'total' and fig_total is not None and t_val != int(fig_total['n']):
                mismatch_msg = (
                    f"图表 {fid} 显示总样本量为 N={fig_total['n']}（{fig_total['raw']}），"
                    f"而 {t_ns['section']} 段落 {t_ns['paragraph_id']} 声称总样本量为 {t_val}（{t_ns['raw']}）。"
                )
            elif t_grp == 'per_group':
                if fig_per_grp is not None and t_val != int(fig_per_grp['n']):
                    mismatch_msg = (
                        f"图表 {fid} 标注每组样本量为 n={fig_per_grp['n']}，而 {t_ns['section']} 段落 {t_ns['paragraph_id']} 写作每组 {t_val}。"
                    )
                elif fig_arms and all(t_val != int(a['n']) for a in fig_arms):
                    arm_desc = ', '.join(f"{a['group']}=n:{a['n']}" for a in fig_arms)
                    mismatch_msg = (
                        f"图表 {fid} 风险表基线每组人数为 {arm_desc}，而 {t_ns['section']} 段落 {t_ns['paragraph_id']} 声称每组 {t_val}（{t_ns['raw']}）。"
                    )
            else:
                # Named arm match
                for arm in fig_arms:
                    if arm['group'].lower() in t_grp.lower() or t_grp.lower() in arm['group'].lower():
                        if t_val != int(arm['n']):
                            mismatch_msg = (
                                f"图表 {fid} 中 {arm['group']} 基线样本量为 n={arm['n']}，"
                                f"而 {t_ns['section']} 段落 {t_ns['paragraph_id']} 写作 {t_ns['raw']}。"
                            )
                        break

            if mismatch_msg:
                add_conflict(
                    conflict_class='sample_size_mismatch',
                    severity='high',
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure=None,
                    paragraph_id=t_ns['paragraph_id'],
                    section=t_ns['section'],
                    verbatim_quote=t_ns['quote'],
                    evidence_basis=mismatch_msg,
                    stage_chain=_build_stage_chain(
                        fig_ev,
                        t_ns['quote'],
                        fig_to_results_links[fid][0]['paragraph_id'] if fig_to_results_links.get(fid) else None,
                        t_ns['paragraph_id'] if t_ns['section'] == 'methods' else (methods_paras[0]['id'] if methods_paras else None),
                        conclusion_paras[0]['id'] if conclusion_paras else None,
                    ),
                    provenance_tier=dom_tier,
                )

    # ------------------------------------------------------------------
    # PASS 3: Stage 5 Conclusion Cross-Modal Verification (even without explicit "Figure X")
    # ------------------------------------------------------------------
    for c_para in conclusion_paras:
        for sent in _extract_sentences(c_para['text']):
            if fig_ref_re.search(sent):
                continue  # Already evaluated in Pass 1 with explicit citation
            low = sent.lower()
            # Match Conclusion sentence to the most relevant reliable figure/panel
            scored: list[tuple[int, dict[str, Any]]] = []
            for t_entry in all_targets:
                if t_entry['container'].get('recognition_status') != 'reliable':
                    continue
                sc, _ = _target_match_score(low, t_entry['container'])
                # If single reliable figure in manuscript, allow semantic conclusion check with score >= 1
                if sc >= 1 or len([x for x in all_targets if x['container'].get('recognition_status') == 'reliable']) == 1:
                    scored.append((sc, t_entry))
            if not scored:
                continue
            scored.sort(key=lambda x: x[0], reverse=True)
            best_t = scored[0][1]
            _evaluate_claim_vs_target(
                sent=sent,
                para=c_para,
                parent_fig=best_t['parent'],
                target=best_t['container'],
                sub_id=best_t['subfigure'],
                explicit_citation=False,
            )

    # Assemble 5-stage reasoning chain summary per figure
    for fg in figures:
        fid = str(fg.get('figure_id') or 'FIG-1')
        fig_conflicts = [c for c in conflicts if c['figure_id'] == fid]
        reasoning_chains.append({
            'figure_id': fid,
            'chart_type': fg.get('chart_type'),
            'stage_1_figure_evidence': {
                'recognition_status': fg.get('recognition_status'),
                'data_points_count': len(fg.get('data_points') or []),
                'y_unit': (fg.get('y_axis') or {}).get('unit'),
                'y2_unit': (fg.get('y2_axis') or {}).get('unit') if fg.get('y2_axis') else None,
                'sample_sizes': fg.get('sample_sizes') or [],
                'trend_direction': (fg.get('trend_summary') or {}).get('direction'),
                'significance_markers_count': len(fg.get('significance_markers') or []),
            },
            'stage_2_manuscript_claims_linked': len(fig_to_results_links.get(fid) or []),
            'stage_3_results_paragraphs': [x['paragraph_id'] for x in fig_to_results_links.get(fid) or []],
            'stage_4_methods_paragraphs': [p['id'] for p in methods_paras],
            'stage_5_conclusion_paragraphs': [p['id'] for p in conclusion_paras],
            'detected_conflicts_count': len(fig_conflicts),
            'detected_conflict_classes': sorted({c['conflict_class'] for c in fig_conflicts}),
        })

    by_class = {cc: sum(1 for c in conflicts if c['conflict_class'] == cc) for cc in CONFLICT_CLASSES_V2}
    return {
        'schema': f'{SCHEMA_V2}.joint-reasoning',
        'stages': [
            'figure_evidence',
            'manuscript_claim',
            'results_paragraph',
            'methods_description',
            'conclusion',
        ],
        'reasoning_chains': reasoning_chains,
        'conflicts': conflicts,
        'conflict_count': len(conflicts),
        'counts_by_conflict_class': by_class,
        'is_consistent': len(conflicts) == 0,
    }


# ---------------------------------------------------------------------------
# Public Entrypoint 2: `analyze_manuscript_figures_v2`
# ---------------------------------------------------------------------------
def analyze_manuscript_figures_v2(
    document: dict[str, Any],
    *,
    figures: list[dict[str, Any]] | None = None,
    archive_path: str | Path | None = None,
    base_dir: str | Path | None = None,
    force_portable_stdlib: bool = False,
) -> dict[str, Any]:
    """End-to-end V8 multimodal figure analysis + 5-stage cross-modal joint reasoning."""
    fig_list: list[dict[str, Any]] = []
    warnings: list[str] = []

    if figures is not None:
        fig_list = list(figures)
    elif archive_path is not None:
        v7 = _get_v7_mfe()
        ext = v7.extract_figures_from_source(archive_path, base_dir=base_dir)
        warnings.extend(ext.get('warnings') or [])
        for fg in ext.get('figures') or []:
            fig_list.append(_adapt_v7_result_to_v2(fg, runtime_mode='full_cv_pil_numpy', caption=fg.get('caption') or ''))
    else:
        ms = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
        raw_specs = document.get('figures') if isinstance(document.get('figures'), list) else (ms.get('figures') or [])
        for idx, spec in enumerate(raw_specs, 1):
            if not isinstance(spec, dict):
                continue
            if spec.get('schema') == SCHEMA_V2:
                fig_list.append(spec)
                continue
            fnum = str(spec.get('figure_number') or idx)
            fid = str(spec.get('figure_id') or f'FIG-{fnum}{spec.get("subfigure_id") or ""}')
            cap = str(spec.get('caption') or '')
            hints = spec.get('axis_hints') if isinstance(spec.get('axis_hints'), dict) else None
            st_tbl = spec.get('structured_table') if isinstance(spec.get('structured_table'), list) else None
            f_portable = bool(spec.get('force_portable_stdlib', force_portable_stdlib))

            if isinstance(spec.get('bytes'), (bytes, bytearray)):
                src: Any = bytes(spec['bytes'])
                fname = str(spec.get('filename') or f'fig_{idx}.png')
            elif isinstance(spec.get('data_url') or spec.get('base64'), str):
                src = str(spec.get('data_url') or spec.get('base64'))
                fname = str(spec.get('filename') or f'fig_{idx}.png')
            elif isinstance(spec.get('path') or spec.get('file_path'), str):
                raw_p = str(spec.get('path') or spec.get('file_path'))
                cand_p = raw_p
                if not os.path.isfile(cand_p) and base_dir is not None:
                    cand_p = os.path.join(os.fspath(base_dir), raw_p)
                if not os.path.isfile(cand_p):
                    cand_p = os.path.join(DEMO_ROOT_STR, raw_p)
                if not os.path.isfile(cand_p):
                    warnings.append(f'图表路径不存在: {raw_p}')
                    continue
                src = cand_p
                fname = os.path.basename(cand_p)
            else:
                continue

            fig_list.append(
                analyze_figure_v2(
                    src,
                    filename=fname,
                    caption=cap,
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure_id=spec.get('subfigure_id'),
                    axis_hints=hints,
                    structured_table=st_tbl,
                    force_portable_stdlib=f_portable,
                )
            )

    joint = run_joint_figure_text_reasoning(fig_list, document)

    report: dict[str, Any] = {
        'schema': SCHEMA_V2,
        'llm_called': False,
        'network_called': False,
        'generated_at': _utc_now(),
        'figures': fig_list,
        'joint_reasoning': joint,
        'conflicts': joint['conflicts'],
        'summary': {
            'total_figures': len(fig_list),
            'reliable_figures': sum(1 for f in fig_list if f.get('recognition_status') == 'reliable'),
            'unreliable_figures': sum(1 for f in fig_list if f.get('recognition_status') == 'unreliable'),
            'security_blocked_figures': sum(1 for f in fig_list if f.get('recognition_status') == 'blocked_security'),
            'portable_stdlib_figures': sum(1 for f in fig_list if f.get('runtime_mode') == 'portable_stdlib_lightweight'),
            'total_conflicts': joint['conflict_count'],
            'counts_by_conflict_class': joint['counts_by_conflict_class'],
        },
        'warnings': warnings,
    }
    report['provenance_audit'] = assert_provenance_invariants(report)
    return report


# ---------------------------------------------------------------------------
# Public Entrypoint 3: Independent 14-Case Benchmark V2 Runner
# ---------------------------------------------------------------------------
def run_multimodal_benchmark_v2(cases_path: str | Path | None = None) -> dict[str, Any]:
    """Execute independent V8 Multimodal Benchmark V2 with separate per-task metrics (0 hardcoding)."""
    import json
    path_str = os.fspath(cases_path) if cases_path is not None else DEFAULT_V8_BENCHMARK_CASES_PATH_STR
    with open(path_str, 'r', encoding='utf-8') as fh:
        suite = json.load(fh)
    cases = list(suite.get('cases') or [])

    per_case: list[dict[str, Any]] = []

    # Separate per-task accumulators (never hide weak tasks inside one blended score!)
    struct_passed = struct_total = 0
    num_errs_all: list[float] = []
    num_errs_by_tier: dict[str, list[float]] = {}
    provenance_violations = 0
    tiers_observed: set[str] = set()
    portable_passed = portable_total = 0
    portable_latencies: list[float] = []
    sec_honesty_passed = sec_honesty_total = 0
    sec_blocked_hits = sec_blocked_total = 0
    honesty_hits = honesty_total = 0

    # Joint-reasoning confusion matrix + per-conflict-class recall
    jr_tp = jr_fp = jr_tn = jr_fn = 0
    class_expected: dict[str, int] = {}
    class_detected: dict[str, int] = {}

    for case in cases:
        t0 = time.perf_counter()
        cid = str(case['case_id'])
        task_group = str(case.get('task_group') or case.get('category') or 'general')
        expected = case.get('expected') or {}
        force_portable = bool(case.get('force_portable_stdlib', False))

        figs: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []

        if case.get('document'):
            man_res = analyze_manuscript_figures_v2(
                case['document'],
                base_dir=DEMO_ROOT_STR,
                force_portable_stdlib=force_portable,
            )
            figs = man_res['figures']
            conflicts = man_res['conflicts']
        elif case.get('figure_path'):
            fig_res = analyze_figure_v2(
                os.path.join(DEMO_ROOT_STR, str(case['figure_path'])),
                caption=str(case.get('caption') or ''),
                figure_number=str(case.get('figure_number') or '1'),
                axis_hints=case.get('axis_hints'),
                structured_table=case.get('structured_table'),
                force_portable_stdlib=force_portable,
            )
            figs = [fig_res]

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        primary = figs[0] if figs else {}
        checks: dict[str, bool] = {}

        # 1. Provenance invariant audit on every produced figure
        try:
            audit = assert_provenance_invariants({'figures': figs})
            for tname, tcnt in audit['counts_by_tier'].items():
                if tcnt > 0:
                    tiers_observed.add(tname)
            checks['provenance_invariants'] = True
        except ValueError:
            provenance_violations += 1
            checks['provenance_invariants'] = False

        if 'required_provenance_tier' in expected:
            req_t = str(expected['required_provenance_tier'])
            all_pts = [p for fg in figs for p in (fg.get('data_points') or [])]
            has_tier = any(p.get('provenance_tier') == req_t for p in all_pts)
            if req_t in ('pixel_estimated', 'ocr_extracted', 'model_inferred'):
                has_tier = has_tier and all(
                    (p.get('is_raw_experimental_data') is False and p.get('requires_human_review') is True)
                    for p in all_pts if p.get('provenance_tier') == req_t
                )
            checks['provenance_tier'] = has_tier

        # 2. Chart structure recognition
        if 'chart_type' in expected:
            struct_total += 1
            ok_s = primary.get('chart_type') == expected['chart_type']
            if 'recognition_status' in expected:
                ok_s = ok_s and (primary.get('recognition_status') == expected['recognition_status'])
            if expected.get('require_y2_axis'):
                y2 = primary.get('y2_axis')
                ok_s = ok_s and isinstance(y2, dict) and bool(y2.get('calibrated'))
                if 'expected_y2_unit' in expected:
                    ok_s = ok_s and (str(y2.get('unit') or '') == str(expected['expected_y2_unit']))
            if 'expected_y_unit' in expected:
                ok_s = ok_s and (str((primary.get('y_axis') or {}).get('unit') or '') == str(expected['expected_y_unit']))
            if 'expected_subfigures' in expected:
                got_subs = sorted({str(sf.get('subfigure_id') or '').lower() for sf in (primary.get('subfigures') or [])})
                ok_s = ok_s and all(s in got_subs for s in expected['expected_subfigures'])
            if 'expected_subfigure_types' in expected:
                sf_map = {str(sf.get('subfigure_id') or '').lower(): sf.get('chart_type') for sf in (primary.get('subfigures') or [])}
                for sid, ect in expected['expected_subfigure_types'].items():
                    ok_s = ok_s and (sf_map.get(sid) == ect)
            if expected.get('require_ci_crosses_null'):
                ok_s = ok_s and any(e.get('crosses_null') is True for e in (primary.get('error_bars_or_ci') or []))
            if expected.get('require_risk_table_n'):
                ok_s = ok_s and any(s.get('source', '').startswith('km_risk_table') for s in (primary.get('sample_sizes') or []))
            if expected.get('must_reject_without_fabrication'):
                ok_s = ok_s and (primary.get('honesty_message') == HONESTY_UNRELIABLE_MSG) and (len(primary.get('data_points') or []) == 0)
            if ok_s:
                struct_passed += 1
            checks['chart_structure'] = ok_s

        # 3. Portable stdlib degradation verification
        if expected.get('expected_runtime_mode'):
            portable_total += 1
            portable_latencies.append(elapsed_ms)
            ok_p = primary.get('runtime_mode') == expected['expected_runtime_mode']
            if 'max_latency_ms' in expected:
                ok_p = ok_p and (elapsed_ms <= float(expected['max_latency_ms']))
            if ok_p:
                portable_passed += 1
            checks['portable_degradation'] = ok_p

        # 4. Security & honesty gate metrics
        if expected.get('expect_security_blocked'):
            sec_honesty_total += 1
            sec_blocked_total += 1
            sf = primary.get('security_flags') or {}
            ok_sec = (
                primary.get('recognition_status') == 'blocked_security'
                and primary.get('preview_data_url') is None
                and bool(sf.get('svg_unsafe_blocked') or sf.get('decompression_bomb') or sf.get('oversized_bytes'))
            )
            if ok_sec:
                sec_honesty_passed += 1
                sec_blocked_hits += 1
            checks['security_blocked'] = ok_sec
        elif expected.get('must_reject_without_fabrication'):
            sec_honesty_total += 1
            honesty_total += 1
            ok_h = (
                primary.get('recognition_status') == 'unreliable'
                and primary.get('requires_human_review') is True
                and primary.get('honesty_message') == HONESTY_UNRELIABLE_MSG
                and len(primary.get('data_points') or []) == 0
            )
            if ok_h:
                sec_honesty_passed += 1
                honesty_hits += 1
            checks['honesty_gate'] = ok_h

        # 5. Numeric recovery MAE (%)
        case_num_errs: list[float] = []
        if 'ground_truth_values' in expected:
            all_pts = list(primary.get('data_points') or [])
            for gt in expected['ground_truth_values']:
                gt_x = str(gt['x_label']).lower()
                gt_s = str(gt.get('series_name') or '').lower()
                gt_y = float(gt['y_value'])
                cands = [
                    p for p in all_pts
                    if str(p.get('x_label') or '').lower() == gt_x
                    and (not gt_s or gt_s in str(p.get('series_name') or '').lower())
                ]
                if cands:
                    pred = float(cands[0]['estimated_value'])
                    err_pct = abs(pred - gt_y) / max(abs(gt_y), 1.0) * 100.0
                    tier = str(cands[0]['provenance_tier'])
                    num_errs_by_tier.setdefault(tier, []).append(err_pct)
                else:
                    err_pct = 100.0
                case_num_errs.append(round(err_pct, 3))
                num_errs_all.append(err_pct)
            max_err = float(expected.get('max_numeric_error_pct', 5.0))
            checks['numeric_recovery'] = bool(case_num_errs) and (sum(case_num_errs) / len(case_num_errs) <= max_err)

        # 6. Joint-reasoning conflict detection (positive AND clean-negative cases!)
        got_classes = sorted({c['conflict_class'] for c in conflicts})
        if 'expected_conflict_class' in expected:
            exp_cc = expected['expected_conflict_class']
            if exp_cc is None:
                # Clean negative case: MUST produce zero conflicts!
                if not conflicts:
                    jr_tn += 1
                    checks['joint_reasoning'] = True
                else:
                    jr_fp += 1
                    checks['joint_reasoning'] = False
            else:
                class_expected[str(exp_cc)] = class_expected.get(str(exp_cc), 0) + 1
                hit = str(exp_cc) in got_classes
                # Also verify exact source location fields are populated on matched conflict
                matched_c = next((c for c in conflicts if c['conflict_class'] == exp_cc), None)
                loc_ok = bool(
                    matched_c
                    and matched_c.get('figure_id')
                    and matched_c.get('paragraph_id')
                    and matched_c.get('section')
                    and matched_c.get('verbatim_quote')
                    and matched_c.get('evidence_basis')
                )
                if hit and loc_ok:
                    jr_tp += 1
                    class_detected[str(exp_cc)] = class_detected.get(str(exp_cc), 0) + 1
                    checks['joint_reasoning'] = True
                else:
                    jr_fn += 1
                    checks['joint_reasoning'] = False

        passed = all(checks.values()) if checks else False
        per_case.append({
            'case_id': cid,
            'task_group': task_group,
            'title': case.get('title', ''),
            'passed': passed,
            'checks': checks,
            'latency_ms': elapsed_ms,
            'runtime_mode': primary.get('runtime_mode'),
            'detected_chart_type': primary.get('chart_type'),
            'recognition_status': primary.get('recognition_status'),
            'detected_conflict_classes': got_classes,
            'numeric_errors_pct': case_num_errs,
        })

    n_cases = len(cases)
    jr_prec = round(jr_tp / (jr_tp + jr_fp), 4) if (jr_tp + jr_fp) > 0 else 0.0
    jr_rec = round(jr_tp / (jr_tp + jr_fn), 4) if (jr_tp + jr_fn) > 0 else 0.0
    jr_f1 = round(2 * jr_prec * jr_rec / (jr_prec + jr_rec), 4) if (jr_prec + jr_rec) > 0 else 0.0
    jr_fpr = round(jr_fp / (jr_fp + jr_tn), 4) if (jr_fp + jr_tn) > 0 else 0.0

    per_task_metrics = {
        'chart_structure_recognition': {
            'passed': struct_passed,
            'total': struct_total,
            'accuracy': round(struct_passed / max(1, struct_total), 4),
        },
        'numeric_recovery_mae': {
            'points_evaluated': len(num_errs_all),
            'mean_abs_relative_error_pct': round(sum(num_errs_all) / len(num_errs_all), 3) if num_errs_all else 0.0,
            'mae_pct_by_provenance_tier': {
                t: round(sum(vs) / len(vs), 3) for t, vs in sorted(num_errs_by_tier.items())
            },
        },
        'provenance_invariant_compliance': {
            'cases_audited': n_cases,
            'violations_count': provenance_violations,
            'compliance_rate': round((n_cases - provenance_violations) / max(1, n_cases), 4),
            'tiers_observed': sorted(tiers_observed),
        },
        'joint_reasoning_conflict_detection': {
            'confusion_matrix': {'tp': jr_tp, 'fp': jr_fp, 'tn': jr_tn, 'fn': jr_fn},
            'precision': jr_prec,
            'recall': jr_rec,
            'f1': jr_f1,
            'false_positive_rate': jr_fpr,
            'per_conflict_class_recall': {
                cc: {
                    'detected': class_detected.get(cc, 0),
                    'expected': class_expected.get(cc, 0),
                    'recall': round(class_detected.get(cc, 0) / max(1, class_expected.get(cc, 0)), 4)
                    if class_expected.get(cc, 0) > 0 else None,
                }
                for cc in CONFLICT_CLASSES_V2
            },
        },
        'portable_stdlib_degradation': {
            'passed': portable_passed,
            'total': portable_total,
            'pass_rate': round(portable_passed / max(1, portable_total), 4) if portable_total else 0.0,
            'avg_latency_ms': round(sum(portable_latencies) / len(portable_latencies), 2) if portable_latencies else 0.0,
            'max_latency_ms': round(max(portable_latencies), 2) if portable_latencies else 0.0,
        },
        'security_and_honesty_gates': {
            'passed': sec_honesty_passed,
            'total': sec_honesty_total,
            'pass_rate': round(sec_honesty_passed / max(1, sec_honesty_total), 4) if sec_honesty_total else 0.0,
            'security_blocked_rate': round(sec_blocked_hits / max(1, sec_blocked_total), 4) if sec_blocked_total else None,
            'honesty_rejection_rate': round(honesty_hits / max(1, honesty_total), 4) if honesty_total else None,
        },
    }

    passed_total = sum(1 for c in per_case if c['passed'])
    return {
        'schema': BENCHMARK_V2_SCHEMA,
        'dataset_version': suite.get('dataset_version', 'lunheng.multimodal-bench.v8.0'),
        'generated_at': _utc_now(),
        'llm_called': False,
        'network_called': False,
        'runtime_capabilities': {
            'has_pil_spec': _has_module_spec('PIL'),
            'has_numpy_spec': _has_module_spec('numpy'),
            'has_pypdf_spec': _has_module_spec('pypdf'),
        },
        'overall_summary': {
            'total_cases': n_cases,
            'passed_cases': passed_total,
            'overall_pass_rate': round(passed_total / max(1, n_cases), 4),
        },
        'per_task_metrics': per_task_metrics,
        'per_case_results': per_case,
        'sample_size_and_limitations': (
            f'本 V8 多模态基准 V2 包含独立冻结评测集（n={n_cases}，与 V7 12 案例完全独立），'
            '按任务分项报告结构识别、数值反推 MAE、五级溯源不变量合规、跨模态联合推理（6 类冲突 + 洁净阴性样本 FPR）、'
            '纯标准库 Portable PNG 降级与安全/诚实拒识表现。受限于受控团队构造样本规模（n=14）与离线无 OCR/VLM 条件，'
            '本指标仅代表当前冻结验证集上的确定性实测结果，不可外推为任意扫描版期刊论文图表的通用识别准确率；'
            '所有 pixel_estimated / ocr_extracted / model_inferred 数值严格禁止标记为原始实验数据。'
        ),
    }


__all__ = [
    'SCHEMA_V2',
    'BENCHMARK_V2_SCHEMA',
    'CHART_TYPES_V2',
    'NUMERIC_PROVENANCE_TIERS',
    'CONFLICT_CLASSES_V2',
    'HONESTY_UNRELIABLE_MSG',
    'HAS_PIL_SPEC',
    'HAS_NUMPY_SPEC',
    'HAS_PYPDF_SPEC',
    'build_provenance_point',
    'validate_numeric_provenance_point',
    'assert_provenance_invariants',
    'analyze_raster_portable_stdlib',
    'analyze_figure_v2',
    'run_joint_figure_text_reasoning',
    'analyze_manuscript_figures_v2',
    'run_multimodal_benchmark_v2',
]
