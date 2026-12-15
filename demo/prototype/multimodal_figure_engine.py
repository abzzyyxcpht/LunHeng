# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V7 Multimodal Scientific Figure Intelligence Engine for LunHeng (论衡).

100% deterministic, offline, read-only scientific figure extraction, security inspection,
vector & raster chart structure recognition, numeric back-calculation, figure-to-claim /
figure-to-table consistency auditing, multimodal knowledge-graph extension, and benchmark
evaluation (0 LLM calls, 0 external network calls).

Design invariants:
1. Optional vision dependencies (`PIL`, `numpy`, `pypdf`) are imported inside `try/except`
   so the module imports and degrades gracefully inside `LunHeng-Portable/runtime/python.exe`
   (stdlib + pypdf only) as well as full `.venv` environments.
2. Security guardrails run BEFORE pixel decoding:
   - Max file size: 25 MB (`MAX_IMAGE_BYTES = 25 * 1024 * 1024`)
   - Max image resolution: 25,000,000 pixels (`MAX_IMAGE_PIXELS = 25_000_000`) checked from
     raw binary headers prior to `Image.open` pixel allocation (decompression-bomb defense).
   - Strict SVG sanitizer/inspector blocks `<!DOCTYPE`, `<!ENTITY`, `<script`, `on*=`,
     `javascript:`, and external `http://`/`https://`/`file://` href/xlink:href references
     and never passes unsafe SVG to browser preview.
   - Caption, SVG text, and PDF text are scanned via `prototype.security_audit.scan_prompt_injection`.
3. Strict Epistemic & Provenance Honesty:
   - Distinguishes 4 explicit value provenances: `original_raw_data`, `image_estimated_value`,
     `model_inferred_value`, and `author_confirmed_value`.
   - Every value extracted from an image or vector figure is tagged `image_estimated_value`
     with explicit `estimation_error_bound` and `coordinate_mapping_uncertainty` — NEVER
     masqueraded as `original_raw_data`.
   - Unreadable, low-resolution, blurry, or non-chart (e.g. microscopy/photograph) images
     MUST return `recognition_status = 'unreliable'` and `honesty_message =
     '图表结构无法可靠识别，需要人工检查。'` with ZERO fabricated axes or values.
"""
from __future__ import annotations

import base64
from collections import Counter, deque
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import struct
import time
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    HAS_PIL = False

try:
    import logging as _logging
    import pypdf
    _logging.getLogger('pypdf').setLevel(_logging.ERROR)
    HAS_PYPDF = True
except ImportError:
    pypdf = None  # type: ignore[assignment]
    HAS_PYPDF = False

try:
    from .security_audit import scan_prompt_injection
except ImportError:
    from security_audit import scan_prompt_injection  # type: ignore[no-redef]


# ---------------------------------------------------------------------------
# Public Schema & Policy Constants
# ---------------------------------------------------------------------------
SCHEMA = 'lunheng.multimodal-figures.v7'
BENCHMARK_SCHEMA = 'lunheng.multimodal-benchmark.v7'
GRAPH_EXTENSION_SCHEMA = 'lunheng.multimodal-graph-extension.v7'

MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_ZIP_ENTRIES = 600
MAX_ZIP_TOTAL_BYTES = 160 * 1024 * 1024
MAX_PREVIEW_BYTES = 140 * 1024
MAX_PREVIEW_DIM = 480
MIN_RELIABLE_DIM = 120

HONESTY_UNRELIABLE_MSG = '图表结构无法可靠识别，需要人工检查。'

VALUE_PROVENANCE_TYPES: tuple[str, ...] = (
    'original_raw_data',
    'image_estimated_value',
    'model_inferred_value',
    'author_confirmed_value',
)

CHART_TYPES: tuple[str, ...] = (
    'bar_chart',
    'line_chart',
    'scatter_plot',
    'box_plot',
    'roc_curve',
    'kaplan_meier',
    'heatmap',
    'forest_plot',
    'multi_panel',
    'microscopy_or_photo',
    'unreadable_or_low_res',
)

CLAIM_CONSISTENCY_VERDICTS: tuple[str, ...] = (
    'explicitly_consistent',
    'possibly_consistent',
    'potential_conflict',
    'insufficient_figure_info',
    'unreliably_recognized',
)

VERDICT_LABELS_ZH: dict[str, str] = {
    'explicitly_consistent': '图文一致（在图像估算误差容限内）',
    'possibly_consistent': '方向可能一致（缺少完整显著性或刻度证据，需人工核对）',
    'potential_conflict': '检出潜在图文/图表冲突（需作者核查）',
    'insufficient_figure_info': '图表信息不足，暂无法核验该主张',
    'unreliably_recognized': '图表结构无法可靠识别，需要人工检查',
}

MULTIMODAL_GRAPH_NODE_TYPES: tuple[str, ...] = (
    'figure',
    'subfigure',
    'axis',
    'data_series',
    'data_point',
    'statistical_marker',
)

V6_GRAPH_NODE_TYPES: tuple[str, ...] = (
    'claim',
    'evidence',
    'counter_evidence',
    'citation',
    'figure',
    'table',
    'method',
    'result',
    'conclusion',
    'issue',
    'revision',
    'reviewer_comment',
)

IMAGE_EXTENSIONS: tuple[str, ...] = (
    '.png', '.jpg', '.jpeg', '.svg', '.tif', '.tiff', '.pdf', '.gif', '.webp', '.bmp',
)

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

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
DEFAULT_V7_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v7_multimodal_cases.json'

# Regexes for SVG security inspection
_SVG_UNSAFE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('doctype_declaration', re.compile(r'<!\s*DOCTYPE\b', re.I)),
    ('xml_entity_declaration', re.compile(r'<!\s*ENTITY\b', re.I)),
    ('script_element', re.compile(r'<\s*(?:[a-z0-9_-]+:)?script\b', re.I)),
    ('inline_event_handler', re.compile(r'\bon[a-z]{2,24}\s*=', re.I)),
    ('javascript_uri', re.compile(r'(?:javascript|vbscript)\s*:', re.I)),
    ('data_html_uri', re.compile(r'data\s*:\s*text/html', re.I)),
    ('foreign_or_embedded_object', re.compile(r'<\s*(?:[a-z0-9_-]+:)?(?:foreignObject|iframe|object|embed)\b', re.I)),
    (
        'external_href_resource',
        re.compile(
            r'(?:(?:xlink:)?href|src)\s*=\s*["\']\s*(?:https?:|file:|ftp:|//)',
            re.I,
        ),
    ),
    (
        'external_css_url',
        re.compile(r'url\(\s*["\']?\s*(?:https?:|file:|ftp:|//)', re.I),
    ),
)

_NUM_RE = re.compile(r'[-+]?\d+(?:\.\d+)?')
_STAT_MARKER_RE = re.compile(
    r'(\*{1,4}|\bns\b|\bn\.s\.|\bp\s*[<≤=]\s*0?\.\d+|\bp\s*[<≤]\s*10\^?-?\d+)',
    re.I,
)
_UNIT_IN_PARENS_RE = re.compile(r'\(([^()]{1,20})\)')
_PANEL_LABEL_RE = re.compile(r'^\s*(?:\(([a-zA-Z])\)|([A-H])[\.\):])\s*(.*)$')
_FIG_REF_RE = re.compile(
    r'(?:\b(?:Figures?|Figs?\.)\s*(\d+)(?:\s*(?:\(([a-zA-Z])\)|([a-zA-Z])\b))?)'
    r'|(?:图\s*(\d+)(?:\s*(?:\(([a-zA-Z])\)|（([a-zA-Z])）|([a-zA-Z])))?)',
    re.I,
)
_CAPTION_FIG_NUM_RE = re.compile(
    r'^\s*(?:Figures?|Figs?\.|图)\s*(\d+)',
    re.I,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _norm_ws(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _truncate(text: Any, limit: int = 220) -> str:
    s = _norm_ws(text)
    if len(s) <= limit:
        return s
    return s[: limit - 1] + '…'


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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

    head_txt = head.decode('utf-8', errors='ignore').lstrip()
    if '<svg' in head_txt.lower() or ('<?xml' in head_txt.lower() and '<svg' in raw_bytes[:4096].decode('utf-8', errors='ignore').lower()) or ('<!doctype svg' in head_txt.lower()):
        return 'svg'

    ext = Path(filename).suffix.lower().lstrip('.')
    if ext == 'jpg':
        return 'jpeg'
    if ext == 'tif':
        return 'tiff'
    if ext in MIME_BY_FORMAT:
        return ext
    return 'unknown'


def _read_image_dimensions_from_header(raw_bytes: bytes, fmt: str) -> tuple[int, int]:
    """Parse image width & height directly from binary headers BEFORE any pixel decode.

    Prevents decompression bombs from allocating gigabytes of RAM inside PIL.
    """
    try:
        if fmt == 'png' and len(raw_bytes) >= 24 and raw_bytes[:8] == b'\x89PNG\r\n\x1a\n':
            w, h = struct.unpack('>II', raw_bytes[16:24])
            return int(w), int(h)

        if fmt == 'gif' and len(raw_bytes) >= 10:
            w, h = struct.unpack('<HH', raw_bytes[6:10])
            return int(w), int(h)

        if fmt == 'bmp' and len(raw_bytes) >= 26:
            w, h = struct.unpack('<ii', raw_bytes[18:26])
            return abs(int(w)), abs(int(h))

        if fmt == 'jpeg' and len(raw_bytes) >= 4 and raw_bytes[:2] == b'\xff\xd8':
            idx = 2
            n = len(raw_bytes)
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

        if fmt == 'tiff' and len(raw_bytes) >= 8:
            endian = '<' if raw_bytes[:2] == b'II' else '>'
            ifd_offset = struct.unpack(endian + 'I', raw_bytes[4:8])[0]
            if 0 <= ifd_offset + 2 <= len(raw_bytes):
                num_entries = struct.unpack(endian + 'H', raw_bytes[ifd_offset: ifd_offset + 2])[0]
                w_val, h_val = 0, 0
                pos = ifd_offset + 2
                for _ in range(min(num_entries, 256)):
                    if pos + 12 > len(raw_bytes):
                        break
                    tag, typ, _cnt = struct.unpack(endian + 'HHI', raw_bytes[pos: pos + 8])
                    if tag in (256, 257):
                        if typ == 3:  # SHORT
                            val = struct.unpack(endian + 'H', raw_bytes[pos + 8: pos + 10])[0]
                        else:  # LONG
                            val = struct.unpack(endian + 'I', raw_bytes[pos + 8: pos + 12])[0]
                        if tag == 256:
                            w_val = int(val)
                        else:
                            h_val = int(val)
                    pos += 12
                if w_val > 0 and h_val > 0:
                    return w_val, h_val

        if fmt == 'svg':
            txt = raw_bytes[:8192].decode('utf-8', errors='ignore')
            svg_tag = re.search(r'<svg\b[^>]*>', txt, re.I | re.S)
            if svg_tag:
                tag = svg_tag.group(0)
                mw = re.search(r'\bwidth\s*=\s*["\']\s*(\d+(?:\.\d+)?)', tag, re.I)
                mh = re.search(r'\bheight\s*=\s*["\']\s*(\d+(?:\.\d+)?)', tag, re.I)
                if mw and mh:
                    return int(round(float(mw.group(1)))), int(round(float(mh.group(1))))
                mvb = re.search(
                    r'\bviewBox\s*=\s*["\']\s*[-+\d.]+\s+[-+\d.]+\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)',
                    tag,
                    re.I,
                )
                if mvb:
                    return int(round(float(mvb.group(1)))), int(round(float(mvb.group(2))))

        if fmt == 'pdf' and HAS_PYPDF:
            reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
            if reader.pages:
                mb = reader.pages[0].mediabox
                return int(round(float(mb.width))), int(round(float(mb.height)))
    except Exception:
        pass
    return 0, 0


# ---------------------------------------------------------------------------
# Section 12 Security & Resource Guardrails
# ---------------------------------------------------------------------------
def inspect_and_sanitize_svg(svg_input: bytes | str) -> dict[str, Any]:
    """Inspect SVG for active content, XXE/ENTITY declarations, and external resource links.

    NEVER executes SVG scripts or expands XML entities.
    """
    text = svg_input.decode('utf-8', errors='replace') if isinstance(svg_input, (bytes, bytearray)) else str(svg_input or '')
    unsafe_patterns: list[str] = []
    for name, pat in _SVG_UNSAFE_PATTERNS:
        if pat.search(text):
            unsafe_patterns.append(name)

    # Extract readable <text> content safely via regex (no entity expansion)
    raw_texts = [
        _norm_ws(re.sub(r'<[^>]+>', ' ', m.group(1)))
        for m in re.finditer(r'<\s*(?:[a-z0-9_-]+:)?text\b[^>]*>(.*?)</\s*(?:[a-z0-9_-]+:)?text\s*>', text, re.I | re.S)
    ]
    extracted_tokens = [t for t in raw_texts if t]

    if unsafe_patterns:
        return {
            'safe': False,
            'svg_unsafe_blocked': True,
            'unsafe_patterns': unsafe_patterns,
            'sanitized_svg': None,
            'extracted_text_tokens': extracted_tokens,
        }

    # Verify XML well-formedness strictly after ensuring zero DOCTYPE/ENTITY
    try:
        ET.fromstring(text.encode('utf-8'))
    except Exception as exc:
        return {
            'safe': False,
            'svg_unsafe_blocked': True,
            'unsafe_patterns': ['malformed_xml'],
            'error': str(exc),
            'sanitized_svg': None,
            'extracted_text_tokens': extracted_tokens,
        }

    return {
        'safe': True,
        'svg_unsafe_blocked': False,
        'unsafe_patterns': [],
        'sanitized_svg': text,
        'extracted_text_tokens': extracted_tokens,
    }


def check_image_security_guardrails(
    raw_bytes: bytes,
    *,
    fmt: str | None = None,
    filename: str = '',
    caption: str = '',
    extra_text: str = '',
) -> dict[str, Any]:
    """Enforce Section 12 security & resource guardrails BEFORE image decoding."""
    detected_fmt = fmt or _detect_format(raw_bytes, filename=filename)
    size_bytes = len(raw_bytes)
    width, height = _read_image_dimensions_from_header(raw_bytes, detected_fmt)

    oversized_bytes = size_bytes > MAX_IMAGE_BYTES
    decompression_bomb = (
        (width > 0 and height > 0 and (width * height > MAX_IMAGE_PIXELS))
        or width > 25_000
        or height > 25_000
    )

    svg_check: dict[str, Any] | None = None
    svg_unsafe_blocked = False
    unsafe_patterns: list[str] = []
    svg_text_tokens: list[str] = []
    if detected_fmt == 'svg':
        svg_check = inspect_and_sanitize_svg(raw_bytes)
        svg_unsafe_blocked = bool(svg_check['svg_unsafe_blocked'])
        unsafe_patterns = list(svg_check.get('unsafe_patterns') or [])
        svg_text_tokens = list(svg_check.get('extracted_text_tokens') or [])

    warnings: list[str] = []
    if oversized_bytes:
        warnings.append(f'图像文件大小 {size_bytes} 字节超过 25 MB 安全上限，已阻断解析。')
    if decompression_bomb:
        warnings.append(
            f'图像标称分辨率 {width}x{height}（{width * height:,} 像素）超过 {MAX_IMAGE_PIXELS:,} 像素防解压炸弹上限，已阻断解码。'
        )
    if svg_unsafe_blocked:
        warnings.append(f'SVG 检出不安全元素或外链 ({", ".join(unsafe_patterns)})，已阻断预览与脚本/实体解析。')

    # Run V6 prompt-injection scanner across caption + extracted SVG/PDF text
    scan_segments: list[str] = []
    if caption and caption.strip():
        scan_segments.append(caption.strip())
    if svg_text_tokens:
        scan_segments.append(' '.join(svg_text_tokens))
    if extra_text and extra_text.strip():
        scan_segments.append(extra_text.strip())
    pi_scan = scan_prompt_injection(scan_segments if scan_segments else '')
    if pi_scan.get('injection_detected'):
        warnings.append(
            f'图表文本/图注中检出提示词注入风险（{", ".join(pi_scan.get("categories") or [])}），已按不可信数据隔离。'
        )

    blocked = oversized_bytes or decompression_bomb or svg_unsafe_blocked
    safe_for_preview = (not blocked) and detected_fmt in ('png', 'jpeg', 'svg', 'gif', 'webp')

    return {
        'format': detected_fmt,
        'size_bytes': size_bytes,
        'width': width,
        'height': height,
        'blocked': blocked,
        'security_flags': {
            'oversized_bytes': oversized_bytes,
            'decompression_bomb': decompression_bomb,
            'svg_unsafe_blocked': svg_unsafe_blocked,
            'unsafe_patterns': unsafe_patterns,
            'path_traversal_blocked': False,
            'prompt_injection_detected': bool(pi_scan.get('injection_detected')),
            'safe_for_preview': safe_for_preview,
            'warnings': warnings,
        },
        'prompt_injection_scan': pi_scan,
        'svg_check': svg_check,
    }


def _make_safe_preview_data_url(
    raw_bytes: bytes,
    *,
    fmt: str,
    security_flags: dict[str, Any],
    svg_check: dict[str, Any] | None = None,
) -> str | None:
    """Create a bounded, safe base64 preview data URL (NEVER for unsafe SVGs or oversized inputs)."""
    if not security_flags.get('safe_for_preview'):
        return None
    if security_flags.get('oversized_bytes') or security_flags.get('decompression_bomb') or security_flags.get('svg_unsafe_blocked'):
        return None

    if fmt == 'svg':
        sanitized = (svg_check or {}).get('sanitized_svg')
        if not isinstance(sanitized, str) or not sanitized:
            return None
        b = sanitized.encode('utf-8')
        if len(b) > MAX_PREVIEW_BYTES:
            return None
        return 'data:image/svg+xml;base64,' + base64.b64encode(b).decode('ascii')

    if fmt in ('png', 'jpeg', 'gif', 'webp'):
        if HAS_PIL:
            try:
                old_max = getattr(Image, 'MAX_IMAGE_PIXELS', None)
                Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
                try:
                    with Image.open(io.BytesIO(raw_bytes)) as im:
                        im.load()
                        thumb = im.convert('RGB')
                        thumb.thumbnail((MAX_PREVIEW_DIM, MAX_PREVIEW_DIM))
                        buf = io.BytesIO()
                        out_fmt = 'JPEG' if fmt == 'jpeg' else 'PNG'
                        if out_fmt == 'JPEG':
                            thumb.save(buf, format='JPEG', quality=80, optimize=True)
                            mime = 'image/jpeg'
                        else:
                            thumb.save(buf, format='PNG', optimize=True)
                            mime = 'image/png'
                        out_b = buf.getvalue()
                        if len(out_b) <= MAX_PREVIEW_BYTES:
                            return f'data:{mime};base64,' + base64.b64encode(out_b).decode('ascii')
                        # Fallback to smaller JPEG thumbnail if PNG exceeded cap
                        buf2 = io.BytesIO()
                        thumb.thumbnail((320, 320))
                        thumb.save(buf2, format='JPEG', quality=72, optimize=True)
                        out_b2 = buf2.getvalue()
                        if len(out_b2) <= MAX_PREVIEW_BYTES:
                            return 'data:image/jpeg;base64,' + base64.b64encode(out_b2).decode('ascii')
                finally:
                    Image.MAX_IMAGE_PIXELS = old_max
            except Exception:
                return None
        elif len(raw_bytes) <= MAX_PREVIEW_BYTES:
            mime = MIME_BY_FORMAT.get(fmt, 'application/octet-stream')
            return f'data:{mime};base64,' + base64.b64encode(raw_bytes).decode('ascii')
    return None


# ---------------------------------------------------------------------------
# Helpers: Unit / Axis Hint Parsing & Math Utilities
# ---------------------------------------------------------------------------
def _extract_unit_from_label(label: str) -> str:
    if not label:
        return ''
    m = _UNIT_IN_PARENS_RE.search(label)
    if m:
        cand = m.group(1).strip()
        if len(cand) <= 16:
            return cand
    if '%' in label or '％' in label:
        return '%'
    for unit_kw in ('ms', 's', 'mm', 'cm', 'μm', 'um', 'nm', 'nM', 'mM', 'mg/dL', 'kg', 'Hz', 'kHz', 'dB', 'GB', 'MB'):
        if re.search(rf'\b{re.escape(unit_kw)}\b', label):
            return unit_kw
    return ''


def _parse_float_token(text: str) -> float | None:
    s = _norm_ws(text).replace(',', '').replace('％', '%').strip()
    if s.endswith('%'):
        s = s[:-1].strip()
    try:
        val = float(s)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def _fit_linear_axis(pairs: list[tuple[float, float]]) -> dict[str, Any] | None:
    """Fit val = slope * coord + intercept via least squares on >= 2 tick pairs."""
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
    max_res = max(residuals) if residuals else 0.0
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum(((slope * x + intercept) - y) ** 2 for x, y in pairs)
    r2 = 1.0 - (sse / sst) if sst > 1e-12 else 1.0
    y_span = max(ys) - min(ys)
    px_span = max(xs) - min(xs)
    return {
        'slope': slope,
        'intercept': intercept,
        'r2': round(max(0.0, min(1.0, r2)), 6),
        'max_residual': round(max_res, 4),
        'value_min': min(ys),
        'value_max': max(ys),
        'value_span': y_span,
        'pixel_span': px_span,
    }


def _normalize_color_hex(color: str | None) -> str:
    if not color:
        return ''
    c = color.strip().lower()
    if c in ('none', 'transparent'):
        return ''
    named = {
        'black': '#000000',
        'white': '#ffffff',
        'red': '#ff0000',
        'green': '#008000',
        'blue': '#0000ff',
        'orange': '#ffa500',
        'purple': '#800080',
        'gray': '#808080',
        'grey': '#808080',
        'navy': '#000080',
        'teal': '#008080',
    }
    if c in named:
        return named[c]
    m_rgb = re.match(r'rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', c)
    if m_rgb:
        return f'#{int(m_rgb.group(1)):02x}{int(m_rgb.group(2)):02x}{int(m_rgb.group(3)):02x}'
    if re.fullmatch(r'#[0-9a-f]{3}', c):
        return f'#{c[1]*2}{c[2]*2}{c[3]*2}'
    if re.fullmatch(r'#[0-9a-f]{6}', c):
        return c
    return c


def _is_neutral_or_bg_hex(hex_color: str) -> bool:
    if not hex_color or not re.fullmatch(r'#[0-9a-f]{6}', hex_color):
        return True
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    # Very light background/box colors
    if min(r, g, b) >= 235:
        return True
    # Pure black/near-black neutral strokes (often axes/borders)
    if max(r, g, b) <= 32:
        return True
    return False


def _parse_style_attr(style: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not style:
        return out
    for part in style.split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip().lower()] = v.strip()
    return out


def _parse_transform_offset(transform: str | None) -> tuple[float, float, bool]:
    """Return (tx, ty, is_rotated) from basic SVG transform strings."""
    if not transform:
        return 0.0, 0.0, False
    tx, ty = 0.0, 0.0
    for m in re.finditer(r'translate\(\s*([-+\d.]+)(?:[\s,]+([-+\d.]+))?\s*\)', transform):
        tx += float(m.group(1))
        if m.group(2) is not None:
            ty += float(m.group(2))
    is_rot = bool(re.search(r'rotate\(\s*[-+]?(?:90|270)\b', transform))
    return tx, ty, is_rot


def _parse_svg_path_points(d: str, tx: float = 0.0, ty: float = 0.0) -> list[tuple[float, float]]:
    """Extract polyline vertices from simple M/L/H/V SVG path commands."""
    tokens = re.findall(r'[MLHVZmlhvz]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', d or '')
    pts: list[tuple[float, float]] = []
    cmd = ''
    cx, cy = 0.0, 0.0
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ('Z', 'z'):
                continue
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


def _extract_stat_markers_from_text(text: str) -> list[dict[str, Any]]:
    markers: list[dict[str, Any]] = []
    if not text:
        return markers
    raw = _norm_ws(text)
    seen: set[str] = set()
    # Look for combined star + p-value like "*** (p < 0.001)" or "** (p < 0.01)"
    for m in re.finditer(r'(\*{1,4})\s*\(?\s*(p\s*[<≤=]\s*0?\.\d+|p\s*[<≤]\s*10\^?-?\d+)\s*\)?', raw, re.I):
        label = _norm_ws(m.group(0))
        if label.lower() not in seen:
            seen.add(label.lower())
            p_nums = _NUM_RE.findall(m.group(2))
            p_val = float(p_nums[0]) if p_nums else None
            markers.append({
                'marker_text': label,
                'stars': m.group(1),
                'p_value_bound': p_val,
                'significance': 'significant',
            })
    for m in re.finditer(r'\b(ns|n\.s\.)\s*(?:\(\s*(p\s*[=>≥]\s*0?\.\d+)\s*\))?', raw, re.I):
        label = _norm_ws(m.group(0))
        if label.lower() not in seen:
            seen.add(label.lower())
            p_nums = _NUM_RE.findall(m.group(2) or '')
            markers.append({
                'marker_text': label,
                'stars': '',
                'p_value_bound': float(p_nums[0]) if p_nums else None,
                'significance': 'not_significant',
            })
    if not markers:
        for m in _STAT_MARKER_RE.finditer(raw):
            tok = _norm_ws(m.group(1))
            if tok.lower() in seen:
                continue
            seen.add(tok.lower())
            is_ns = tok.lower() in ('ns', 'n.s.')
            p_val = None
            if tok.lower().startswith('p'):
                nums = _NUM_RE.findall(tok)
                if nums:
                    p_val = float(nums[0])
                    is_ns = p_val >= 0.05 and ('=' in tok or '>' in tok or '≥' in tok)
            markers.append({
                'marker_text': tok,
                'stars': tok if tok.startswith('*') else '',
                'p_value_bound': p_val,
                'significance': 'not_significant' if is_ns else 'significant',
            })
    return markers


def _parse_axis_hints_from_caption(caption: str, axis_hints: dict[str, Any] | None = None) -> dict[str, Any]:
    hints: dict[str, Any] = dict(axis_hints or {})
    cap = _norm_ws(caption)
    if cap:
        if 'y_range' not in hints:
            m_yr = re.search(
                r'(?:y[\s-]*axis|纵轴|vertical\s+axis)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:[-–—~]|to|至)\s*(\d+(?:\.\d+)?)\s*(%|％|ms|s)?',
                cap,
                re.I,
            )
            if m_yr:
                hints['y_range'] = [float(m_yr.group(1)), float(m_yr.group(2))]
                if m_yr.group(3) and 'y_unit' not in hints:
                    hints['y_unit'] = m_yr.group(3).replace('％', '%')
        if 'y_unit' not in hints:
            if '%' in cap or '％' in cap or re.search(r'\b(?:accuracy|precision|recall|f1|rate|percentage)\b', cap, re.I):
                hints.setdefault('inferred_y_unit', '%')
        if 'caption_stat_markers' not in hints:
            c_markers = _extract_stat_markers_from_text(cap)
            if c_markers:
                hints['caption_stat_markers'] = c_markers
    return hints


def _compute_error_bar_overlaps(data_series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute pairwise error-bar interval overlaps across bars/points with error bars."""
    items: list[dict[str, Any]] = []
    for s in data_series:
        sname = s.get('series_name') or 'Series'
        for pt in s.get('points') or []:
            val = pt.get('y_value')
            ep = pt.get('error_plus')
            em = pt.get('error_minus', ep)
            if val is not None and ep is not None and ep > 0:
                lo = val - (em if em is not None else ep)
                hi = val + ep
                label = str(pt.get('x_label') or pt.get('x_value') or sname)
                if sname and sname != label and sname not in ('Series 1', 'Primary'):
                    full_lbl = f'{label} ({sname})'
                else:
                    full_lbl = label
                items.append({'label': full_lbl, 'x_label': str(pt.get('x_label') or ''), 'series': sname, 'val': val, 'lo': lo, 'hi': hi})

    overlaps: list[dict[str, Any]] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            inter_lo = max(a['lo'], b['lo'])
            inter_hi = min(a['hi'], b['hi'])
            overlap_len = max(0.0, inter_hi - inter_lo)
            min_span = max(1e-9, min(a['hi'] - a['lo'], b['hi'] - b['lo']))
            overlap_ratio = round(overlap_len / min_span, 4)
            overlaps.append({
                'item_a': a['label'],
                'item_b': b['label'],
                'interval_a': [round(a['lo'], 3), round(a['hi'], 3)],
                'interval_b': [round(b['lo'], 3), round(b['hi'], 3)],
                'overlaps': overlap_len > 0.0,
                'overlap_amount': round(overlap_len, 3),
                'overlap_ratio': overlap_ratio,
            })
    return overlaps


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


# ---------------------------------------------------------------------------
# SVG Vector Chart Analyzer (Pure stdlib XML — works in Portable + .venv)
# ---------------------------------------------------------------------------
def _collect_svg_primitives(
    elem: ET.Element,
    tx: float = 0.0,
    ty: float = 0.0,
    in_legend: bool = False,
    panel_id: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    prims: dict[str, list[dict[str, Any]]] = {
        'rects': [],
        'lines': [],
        'polylines': [],
        'circles': [],
        'texts': [],
    }
    tag = elem.tag.split('}')[-1].lower()
    dtx, dty, is_rot = _parse_transform_offset(elem.attrib.get('transform'))
    cur_tx = tx + dtx
    cur_ty = ty + dty
    cls = (elem.attrib.get('class') or '').lower()
    eid = (elem.attrib.get('id') or '').lower()
    cur_legend = in_legend or ('legend' in cls) or ('legend' in eid)
    cur_panel = elem.attrib.get('data-panel') or panel_id
    if cur_panel is None:
        mp = re.match(r'^panel[-_]?([a-z0-9]+)$', eid)
        if mp:
            cur_panel = mp.group(1)

    style = _parse_style_attr(elem.attrib.get('style'))
    fill = _normalize_color_hex(elem.attrib.get('fill') or style.get('fill'))
    stroke = _normalize_color_hex(elem.attrib.get('stroke') or style.get('stroke'))

    if tag == 'rect':
        try:
            x = float(elem.attrib.get('x', 0)) + cur_tx
            y = float(elem.attrib.get('y', 0)) + cur_ty
            w = float(elem.attrib.get('width', 0))
            h = float(elem.attrib.get('height', 0))
            if w > 0 and h > 0:
                prims['rects'].append({
                    'x': x, 'y': y, 'w': w, 'h': h,
                    'fill': fill, 'stroke': stroke,
                    'in_legend': cur_legend, 'panel': cur_panel,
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
                'stroke': stroke or fill, 'in_legend': cur_legend, 'panel': cur_panel,
            })
        except ValueError:
            pass
    elif tag == 'polyline':
        raw_pts = elem.attrib.get('points') or ''
        nums = [float(v) for v in re.findall(r'[-+]?\d*\.?\d+', raw_pts)]
        pts = [(nums[i] + cur_tx, nums[i + 1] + cur_ty) for i in range(0, len(nums) - 1, 2)]
        if len(pts) >= 2:
            prims['polylines'].append({
                'points': pts, 'stroke': stroke or fill,
                'in_legend': cur_legend, 'panel': cur_panel,
            })
    elif tag == 'path':
        pts = _parse_svg_path_points(elem.attrib.get('d') or '', cur_tx, cur_ty)
        if len(pts) >= 2:
            prims['polylines'].append({
                'points': pts, 'stroke': stroke or fill, 'fill': fill,
                'in_legend': cur_legend, 'panel': cur_panel,
            })
    elif tag in ('circle', 'ellipse'):
        try:
            cx = float(elem.attrib.get('cx', 0)) + cur_tx
            cy = float(elem.attrib.get('cy', 0)) + cur_ty
            r = float(elem.attrib.get('r') or elem.attrib.get('rx') or 0)
            if r > 0:
                prims['circles'].append({
                    'cx': cx, 'cy': cy, 'r': r,
                    'fill': fill, 'stroke': stroke,
                    'in_legend': cur_legend, 'panel': cur_panel,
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
                'x': x, 'y': y, 'text': txt, 'font_size': fs,
                'rotated': is_rot, 'in_legend': cur_legend, 'panel': cur_panel,
            })

    for child in elem:
        sub = _collect_svg_primitives(child, cur_tx, cur_ty, cur_legend, cur_panel)
        for k in prims:
            prims[k].extend(sub[k])
    return prims


def _analyze_svg_single_panel(
    prims: dict[str, list[dict[str, Any]]],
    *,
    svg_w: float,
    svg_h: float,
    panel_id: str | None = None,
) -> dict[str, Any]:
    lines = prims['lines']
    rects = prims['rects']
    polylines = prims['polylines']
    circles = prims['circles']
    texts = prims['texts']

    # 1. Detect horizontal x-axis and vertical y-axis lines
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
    y_axis_line = max(v_lines, key=lambda l: (abs(l['y2'] - l['y1']), -min(l['x1'], l['x2']))) if v_lines else None

    if not x_axis_line or not y_axis_line:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': texts[0]['text'] if texts else '',
            'axes': {},
            'legend': [],
            'data_series': [],
            'statistical_markers': [],
            'error_bar_overlaps': [],
            'extracted_text_tokens': [t['text'] for t in texts[:60]],
            'calibration_note': '矢量图未检测到标准正交坐标轴（可能为流程图或架构示意图），未估算数值。',
        }

    x_left = min(y_axis_line['x1'], y_axis_line['x2'], x_axis_line['x1'], x_axis_line['x2'])
    x_right = max(x_axis_line['x1'], x_axis_line['x2'])
    y_top = min(y_axis_line['y1'], y_axis_line['y2'])
    y_bottom = max(y_axis_line['y1'], y_axis_line['y2'], x_axis_line['y1'], x_axis_line['y2'])
    plot_w = max(1.0, x_right - x_left)
    plot_h = max(1.0, y_bottom - y_top)

    # 2. Extract Legend (from explicit legend group or small swatches + adjacent text)
    legend_entries: list[dict[str, str]] = []
    legend_color_to_label: dict[str, str] = {}
    legend_texts = [t for t in texts if t['in_legend']]
    legend_rects = [r for r in rects if r['in_legend'] and r['w'] <= 36 and r['h'] <= 36 and not _is_neutral_or_bg_hex(r['fill'])]
    legend_lines = [ln for ln in lines if ln['in_legend'] and not _is_neutral_or_bg_hex(ln['stroke'])]
    legend_circles = [c for c in circles if c['in_legend'] and not _is_neutral_or_bg_hex(c['fill'] or c['stroke'])]

    swatches: list[tuple[float, float, str, str]] = []
    for r in legend_rects:
        swatches.append((r['x'] + r['w'] / 2, r['y'] + r['h'] / 2, r['fill'], 'rect'))
    for ln in legend_lines:
        swatches.append(((ln['x1'] + ln['x2']) / 2, (ln['y1'] + ln['y2']) / 2, ln['stroke'], 'line'))
    for c in legend_circles:
        swatches.append((c['cx'], c['cy'], c['fill'] or c['stroke'], 'circle'))

    for sx, sy, col, sym in swatches:
        # Pair with closest legend text to the right
        cands = [t for t in legend_texts if t['x'] >= sx - 5 and abs(t['y'] - sy) <= 14]
        if cands:
            best = min(cands, key=lambda t: (abs(t['y'] - sy), abs(t['x'] - sx)))
            legend_color_to_label[col] = best['text']
            legend_entries.append({'label': best['text'], 'color': col, 'symbol': sym})

    # 3. Extract Title, Panel Label, Axes Ticks & Labels
    non_legend_texts = [t for t in texts if not t['in_legend']]
    y_ticks: list[dict[str, Any]] = []
    x_ticks: list[dict[str, Any]] = []
    y_label_cands: list[dict[str, Any]] = []
    x_label_cands: list[dict[str, Any]] = []
    title_cands: list[dict[str, Any]] = []
    stat_markers: list[dict[str, Any]] = []
    detected_panel_label = panel_id

    for t in non_legend_texts:
        tx_p, ty_p, txt = t['x'], t['y'], t['text']
        # Check statistical significance markers inside or just above plot box
        if (x_left - 20 <= tx_p <= x_right + 20) and (y_top - 35 <= ty_p <= y_bottom - 10):
            ms = _extract_stat_markers_from_text(txt)
            if ms:
                for m_item in ms:
                    m_item['x_px'] = round(tx_p, 1)
                    m_item['y_px'] = round(ty_p, 1)
                    stat_markers.append(m_item)
                continue

        # Y-axis rotated label or far-left label
        if t['rotated'] and tx_p < x_left:
            y_label_cands.append(t)
            continue

        # Y-ticks: numeric texts just left of x_left within vertical axis bounds
        if tx_p < x_left and (x_left - tx_p) <= 68 and (y_top - 16 <= ty_p <= y_bottom + 16):
            num = _parse_float_token(txt)
            if num is not None:
                # Text baseline in SVG sits slightly (~4px) below tick center; compensate gently
                y_ticks.append({'y_px': ty_p - 4.0, 'value': num, 'label': txt})
                continue
        if tx_p < x_left - 40 and (y_top <= ty_p <= y_bottom):
            y_label_cands.append(t)
            continue

        # X-ticks: texts below y_bottom within first band (~36px)
        if (y_bottom + 4 <= ty_p <= y_bottom + 38) and (x_left - 25 <= tx_p <= x_right + 25):
            num = _parse_float_token(txt)
            x_ticks.append({'x_px': tx_p, 'value': num, 'label': txt})
            continue

        # X-axis label: centered further below x_ticks
        if ty_p > y_bottom + 38 and (x_left - 20 <= tx_p <= x_right + 20):
            x_label_cands.append(t)
            continue

        # Title / panel header above plot box
        if ty_p < y_top - 8:
            mp = _PANEL_LABEL_RE.match(txt)
            if mp and detected_panel_label is None:
                detected_panel_label = (mp.group(1) or mp.group(2) or '').lower()
            title_cands.append(t)

    y_ticks.sort(key=lambda k: k['value'])
    x_ticks.sort(key=lambda k: k['x_px'])

    title = sorted(title_cands, key=lambda t: (-t['font_size'], t['y']))[0]['text'] if title_cands else ''
    y_label = y_label_cands[0]['text'] if y_label_cands else ''
    x_label = x_label_cands[0]['text'] if x_label_cands else ''
    y_unit = _extract_unit_from_label(y_label)
    x_unit = _extract_unit_from_label(x_label)

    # Fit coordinate calibration
    y_fit = _fit_linear_axis([(tk['y_px'], tk['value']) for tk in y_ticks])
    numeric_x_ticks = [(tk['x_px'], tk['value']) for tk in x_ticks if tk['value'] is not None]
    x_fit = _fit_linear_axis(numeric_x_ticks) if len(numeric_x_ticks) >= 2 else None

    if y_fit:
        y_span = max(1e-6, y_fit['value_span'])
        est_err_bound = round(max(0.5 * abs(y_fit['slope']), y_fit['max_residual'], 0.002 * y_span), 4)
        coord_uncert = (
            f"SVG vector linear fit across {len(y_ticks)} y-ticks "
            f"(R²={y_fit['r2']}, max_tick_residual={y_fit['max_residual']}); "
            f"half-pixel bound ±{est_err_bound}{(' ' + y_unit) if y_unit else ''}."
        )
    else:
        est_err_bound = 0.02
        coord_uncert = 'No numeric y-ticks calibrated; returning normalized axis fractions (0..1).'

    def map_y(y_px: float) -> float:
        if y_fit:
            return round(y_fit['slope'] * y_px + y_fit['intercept'], 3)
        return round(max(0.0, min(1.0, (y_bottom - y_px) / plot_h)), 4)

    def map_x_label(x_px: float) -> tuple[str, float | None]:
        if x_ticks:
            nearest = min(x_ticks, key=lambda tk: abs(tk['x_px'] - x_px))
            if abs(nearest['x_px'] - x_px) <= max(60.0, plot_w / max(len(x_ticks), 1) * 0.65):
                return nearest['label'], nearest['value']
        if x_fit:
            xv = round(x_fit['slope'] * x_px + x_fit['intercept'], 3)
            return str(xv), xv
        return f'x={round((x_px - x_left) / plot_w, 3)}', None

    # 4. Identify Data Primitives inside plot box
    # Bars: non-legend rects anchored near y_bottom
    bar_rects = [
        r for r in rects
        if not r['in_legend']
        and not _is_neutral_or_bg_hex(r['fill'])
        and r['x'] >= x_left - 2
        and (r['x'] + r['w']) <= x_right + 2
        and r['y'] >= y_top - 8
        and abs((r['y'] + r['h']) - y_bottom) <= 10.0
        and r['w'] < plot_w * 0.6
        and r['h'] >= 2.0
    ]

    # Data polylines inside plot box
    data_polylines = [
        pl for pl in polylines
        if not pl['in_legend']
        and not _is_neutral_or_bg_hex(pl['stroke'])
        and len(pl['points']) >= 2
        and all((x_left - 6 <= px <= x_right + 6 and y_top - 12 <= py <= y_bottom + 6) for px, py in pl['points'])
    ]

    # Scatter circles inside plot box
    data_circles = [
        c for c in circles
        if not c['in_legend']
        and not _is_neutral_or_bg_hex(c['fill'] or c['stroke'])
        and (x_left <= c['cx'] <= x_right)
        and (y_top <= c['cy'] <= y_bottom)
    ]

    # Heatmap tile grid: many equal-sized colored rects not anchored only to bottom
    interior_rects = [
        r for r in rects
        if not r['in_legend']
        and not _is_neutral_or_bg_hex(r['fill'])
        and r['x'] >= x_left - 2
        and (r['x'] + r['w']) <= x_right + 2
        and r['y'] >= y_top - 2
        and (r['y'] + r['h']) <= y_bottom + 2
        and r['w'] < plot_w * 0.5
        and r['h'] < plot_h * 0.5
    ]

    # Vertical candidate error-bar lines inside plot box (not axes, not legend)
    err_v_lines = [
        ln for ln in lines
        if not ln['in_legend']
        and ln is not y_axis_line
        and abs(ln['x1'] - ln['x2']) <= 1.5
        and abs(ln['y2'] - ln['y1']) >= 3.0
        and abs(ln['y2'] - ln['y1']) < plot_h * 0.65
        and (x_left + 2 < ln['x1'] < x_right - 2)
        and (y_top - 10 <= min(ln['y1'], ln['y2']))
        and (max(ln['y1'], ln['y2']) <= y_bottom + 2)
    ]

    chart_type = 'bar_chart'
    data_series: list[dict[str, Any]] = []
    extra_stats: dict[str, Any] = {}

    if len(bar_rects) >= 2:
        chart_type = 'bar_chart'
        # Group bars by fill color (preserving appearance order)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for br in sorted(bar_rects, key=lambda r: r['x']):
            col = br['fill']
            grouped.setdefault(col, []).append(br)
        # If every bar has a unique color (single-series colored bars) and no legend, keep as 1 series or named series
        single_color_per_bar = (not legend_color_to_label) and all(len(v) == 1 for v in grouped.values())
        if single_color_per_bar:
            pts_out: list[dict[str, Any]] = []
            for idx_b, br in enumerate(sorted(bar_rects, key=lambda r: r['x'])):
                cx = br['x'] + br['w'] / 2.0
                top_y = br['y']
                xlbl, xval = map_x_label(cx)
                yv = map_y(top_y)
                ep, em = None, None
                for eln in err_v_lines:
                    if abs(eln['x1'] - cx) <= max(6.0, br['w'] * 0.35):
                        e_top = min(eln['y1'], eln['y2'])
                        e_bot = max(eln['y1'], eln['y2'])
                        if e_top <= top_y + 4 and e_bot >= top_y - 4:
                            ep = round(abs(map_y(e_top) - yv), 3)
                            em = round(abs(yv - map_y(e_bot)), 3)
                            break
                pts_out.append({
                    'point_index': idx_b,
                    'x_label': xlbl,
                    'x_value': xval,
                    'y_value': yv,
                    'normalized_y': round((y_bottom - top_y) / plot_h, 4),
                    'error_plus': ep,
                    'error_minus': em,
                    'color': br['fill'],
                    'value_provenance': 'image_estimated_value',
                    'estimation_error_bound': est_err_bound,
                })
            data_series.append({
                'series_id': 'S1',
                'series_name': y_label or 'Primary',
                'color': '',
                'point_count': len(pts_out),
                'points': pts_out,
            })
        else:
            for s_idx, (col, bars) in enumerate(grouped.items(), 1):
                sname = legend_color_to_label.get(col) or f'Series {s_idx}'
                pts_out = []
                for idx_b, br in enumerate(bars):
                    cx = br['x'] + br['w'] / 2.0
                    top_y = br['y']
                    xlbl, xval = map_x_label(cx)
                    yv = map_y(top_y)
                    ep, em = None, None
                    for eln in err_v_lines:
                        if abs(eln['x1'] - cx) <= max(6.0, br['w'] * 0.35):
                            e_top = min(eln['y1'], eln['y2'])
                            e_bot = max(eln['y1'], eln['y2'])
                            if e_top <= top_y + 4 and e_bot >= top_y - 4:
                                ep = round(abs(map_y(e_top) - yv), 3)
                                em = round(abs(yv - map_y(e_bot)), 3)
                                break
                    pts_out.append({
                        'point_index': idx_b,
                        'x_label': xlbl,
                        'x_value': xval,
                        'y_value': yv,
                        'normalized_y': round((y_bottom - top_y) / plot_h, 4),
                        'error_plus': ep,
                        'error_minus': em,
                        'value_provenance': 'image_estimated_value',
                        'estimation_error_bound': est_err_bound,
                    })
                data_series.append({
                    'series_id': f'S{s_idx}',
                    'series_name': sname,
                    'color': col,
                    'point_count': len(pts_out),
                    'points': pts_out,
                })

    elif data_polylines:
        # Distinguish ROC / Kaplan-Meier / standard line chart
        xl_low = x_label.lower()
        yl_low = y_label.lower()
        if ('false positive' in xl_low or 'fpr' in xl_low or '1 - specificity' in xl_low) and ('true positive' in yl_low or 'tpr' in yl_low or 'sensitivity' in yl_low):
            chart_type = 'roc_curve'
        elif 'survival' in yl_low or 'kaplan' in title.lower():
            chart_type = 'kaplan_meier'
        else:
            chart_type = 'line_chart'

        for s_idx, pl in enumerate(data_polylines, 1):
            col = pl['stroke']
            sname = legend_color_to_label.get(col) or f'Series {s_idx}'
            pts_out = []
            for p_idx, (px, py) in enumerate(pl['points']):
                xlbl, xval = map_x_label(px)
                yv = map_y(py)
                pts_out.append({
                    'point_index': p_idx,
                    'x_label': xlbl,
                    'x_value': xval,
                    'y_value': yv,
                    'normalized_y': round((y_bottom - py) / plot_h, 4),
                    'value_provenance': 'image_estimated_value',
                    'estimation_error_bound': est_err_bound,
                })
            data_series.append({
                'series_id': f'S{s_idx}',
                'series_name': sname,
                'color': col,
                'point_count': len(pts_out),
                'points': pts_out,
            })

    elif len(data_circles) >= 4:
        chart_type = 'scatter_plot'
        pts_out = []
        xs_v: list[float] = []
        ys_v: list[float] = []
        for p_idx, c in enumerate(data_circles):
            xlbl, xval = map_x_label(c['cx'])
            yv = map_y(c['cy'])
            nx = round((c['cx'] - x_left) / plot_w, 4)
            ny = round((y_bottom - c['cy']) / plot_h, 4)
            xs_v.append(xval if xval is not None else nx)
            ys_v.append(yv)
            pts_out.append({
                'point_index': p_idx,
                'x_label': xlbl,
                'x_value': xval if xval is not None else nx,
                'y_value': yv,
                'normalized_y': ny,
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': est_err_bound,
            })
        pr = _pearson_r(xs_v, ys_v)
        if pr is not None:
            extra_stats['pearson_r'] = pr
        data_series.append({
            'series_id': 'S1',
            'series_name': y_label or 'Scatter Points',
            'color': data_circles[0]['fill'] or data_circles[0]['stroke'],
            'point_count': len(pts_out),
            'points': pts_out,
        })

    elif len(interior_rects) >= 4:
        chart_type = 'heatmap'
        ys_unique = sorted({round(r['y'], 1) for r in interior_rects})
        xs_unique = sorted({round(r['x'], 1) for r in interior_rects})
        extra_stats['grid_shape'] = [len(ys_unique), len(xs_unique)]
        pts_out = [
            {
                'point_index': idx_r,
                'x_label': f'col_{xs_unique.index(round(r["x"], 1)) + 1}',
                'y_label_row': f'row_{ys_unique.index(round(r["y"], 1)) + 1}',
                'color': r['fill'],
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': est_err_bound,
            }
            for idx_r, r in enumerate(interior_rects[:64])
        ]
        data_series.append({
            'series_id': 'S1',
            'series_name': 'Heatmap Cells',
            'color': '',
            'point_count': len(pts_out),
            'points': pts_out,
        })

    else:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'title': title,
            'axes': {},
            'legend': legend_entries,
            'data_series': [],
            'statistical_markers': stat_markers,
            'error_bar_overlaps': [],
            'extracted_text_tokens': [t['text'] for t in texts[:60]],
            'calibration_note': '检测到坐标轴但未检出可映射的数据图元（条形/折线/散点/热力格），需要人工核查。',
        }

    overlaps = _compute_error_bar_overlaps(data_series)
    has_error_bars = any(
        pt.get('error_plus') is not None
        for s in data_series
        for pt in s.get('points') or []
    )

    return {
        'recognition_status': 'reliable',
        'chart_type': chart_type,
        'panel_id': detected_panel_label,
        'honesty_message': '',
        'requires_human_review': False,
        'title': title,
        'plot_bbox': [round(x_left, 1), round(y_top, 1), round(x_right, 1), round(y_bottom, 1)],
        'axes': {
            'x_label': x_label,
            'y_label': y_label,
            'x_unit': x_unit,
            'y_unit': y_unit,
            'x_ticks': [tk['label'] for tk in x_ticks],
            'y_ticks': [tk['value'] for tk in y_ticks],
            'y_calibrated': bool(y_fit),
            'x_calibrated': bool(x_fit),
        },
        'legend': legend_entries,
        'data_series': data_series,
        'has_error_bars': has_error_bars,
        'error_bar_overlaps': overlaps,
        'statistical_markers': stat_markers,
        'value_provenance': 'image_estimated_value',
        'estimation_error_bound': est_err_bound,
        'coordinate_mapping_uncertainty': coord_uncert,
        'extracted_text_tokens': [t['text'] for t in non_legend_texts[:80]],
        **extra_stats,
    }


def _analyze_svg_vector(sanitized_svg: str, width: int, height: int) -> dict[str, Any]:
    root = ET.fromstring(sanitized_svg.encode('utf-8'))
    prims = _collect_svg_primitives(root)

    svg_w = float(width or 800)
    svg_h = float(height or 500)

    # Check if explicit data-panel groups exist (e.g. panel-a / panel-b)
    panel_ids = sorted({
        str(item['panel']).lower()
        for k in prims
        for item in prims[k]
        if item.get('panel')
    })

    if len(panel_ids) >= 2:
        subfigures: list[dict[str, Any]] = []
        for pid in panel_ids:
            sub_prims = {
                k: [item for item in prims[k] if str(item.get('panel') or '').lower() == pid]
                for k in prims
            }
            sub_res = _analyze_svg_single_panel(sub_prims, svg_w=svg_w / len(panel_ids), svg_h=svg_h, panel_id=pid)
            sub_res['subfigure_id'] = pid
            subfigures.append(sub_res)

        reliable_subs = [s for s in subfigures if s.get('recognition_status') == 'reliable']
        if len(reliable_subs) >= 2:
            all_series = []
            all_markers = []
            for sf in subfigures:
                for ds in sf.get('data_series') or []:
                    ds_copy = dict(ds)
                    ds_copy['subfigure_id'] = sf['subfigure_id']
                    all_series.append(ds_copy)
                for sm in sf.get('statistical_markers') or []:
                    sm_copy = dict(sm)
                    sm_copy['subfigure_id'] = sf['subfigure_id']
                    all_markers.append(sm_copy)
            return {
                'recognition_status': 'reliable',
                'chart_type': 'multi_panel',
                'honesty_message': '',
                'requires_human_review': False,
                'title': ' / '.join(sf.get('title', '') for sf in subfigures if sf.get('title')),
                'axes': subfigures[0].get('axes', {}),
                'legend': [lg for sf in subfigures for lg in sf.get('legend') or []],
                'subfigures': subfigures,
                'data_series': all_series,
                'has_error_bars': any(sf.get('has_error_bars') for sf in subfigures),
                'error_bar_overlaps': [ov for sf in subfigures for ov in sf.get('error_bar_overlaps') or []],
                'statistical_markers': all_markers,
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': max((sf.get('estimation_error_bound', 0.5) for sf in reliable_subs), default=0.5),
                'coordinate_mapping_uncertainty': f'Multi-panel SVG with {len(subfigures)} calibrated panels ({", ".join(panel_ids)}).',
                'extracted_text_tokens': [t['text'] for t in prims['texts'][:120]],
            }

    # Check implicit multi-panel via spatially disjoint horizontal axis pairs
    h_lines = [
        ln for ln in prims['lines']
        if not ln['in_legend']
        and abs(ln['y1'] - ln['y2']) <= 2.5
        and abs(ln['x2'] - ln['x1']) >= max(80.0, svg_w * 0.22)
    ]
    if len(h_lines) >= 2:
        h_sorted = sorted(h_lines, key=lambda l: min(l['x1'], l['x2']))
        if max(h_sorted[0]['x1'], h_sorted[0]['x2']) + 30 < min(h_sorted[1]['x1'], h_sorted[1]['x2']):
            split_x = (max(h_sorted[0]['x1'], h_sorted[0]['x2']) + min(h_sorted[1]['x1'], h_sorted[1]['x2'])) / 2.0
            left_prims = {
                k: [
                    it for it in prims[k]
                    if (it.get('x', it.get('x1', it.get('cx', it.get('points', [(0, 0)])[0][0])))) < split_x
                ]
                for k in prims
            }
            right_prims = {
                k: [
                    it for it in prims[k]
                    if (it.get('x', it.get('x1', it.get('cx', it.get('points', [(svg_w, 0)])[0][0])))) >= split_x
                ]
                for k in prims
            }
            sf_a = _analyze_svg_single_panel(left_prims, svg_w=split_x, svg_h=svg_h, panel_id='a')
            sf_b = _analyze_svg_single_panel(right_prims, svg_w=svg_w - split_x, svg_h=svg_h, panel_id='b')
            if sf_a.get('recognition_status') == 'reliable' and sf_b.get('recognition_status') == 'reliable':
                sf_a['subfigure_id'] = 'a'
                sf_b['subfigure_id'] = 'b'
                subfigures = [sf_a, sf_b]
                return {
                    'recognition_status': 'reliable',
                    'chart_type': 'multi_panel',
                    'honesty_message': '',
                    'requires_human_review': False,
                    'title': ' / '.join(sf.get('title', '') for sf in subfigures if sf.get('title')),
                    'axes': sf_a.get('axes', {}),
                    'legend': [lg for sf in subfigures for lg in sf.get('legend') or []],
                    'subfigures': subfigures,
                    'data_series': [
                        {**ds, 'subfigure_id': sf['subfigure_id']}
                        for sf in subfigures
                        for ds in sf.get('data_series') or []
                    ],
                    'has_error_bars': any(sf.get('has_error_bars') for sf in subfigures),
                    'error_bar_overlaps': [ov for sf in subfigures for ov in sf.get('error_bar_overlaps') or []],
                    'statistical_markers': [
                        {**sm, 'subfigure_id': sf['subfigure_id']}
                        for sf in subfigures
                        for sm in sf.get('statistical_markers') or []
                    ],
                    'value_provenance': 'image_estimated_value',
                    'estimation_error_bound': max(sf_a.get('estimation_error_bound', 0.5), sf_b.get('estimation_error_bound', 0.5)),
                    'coordinate_mapping_uncertainty': 'Multi-panel SVG detected via spatially disjoint axes (a, b).',
                    'extracted_text_tokens': [t['text'] for t in prims['texts'][:120]],
                }

    res = _analyze_svg_single_panel(prims, svg_w=svg_w, svg_h=svg_h)
    res.setdefault('subfigures', [])
    return res


# ---------------------------------------------------------------------------
# Raster (PNG/JPEG/TIFF) Computer-Vision Chart Analyzer (Pillow + NumPy)
# ---------------------------------------------------------------------------
def _longest_run_1d(bool_1d: Any) -> tuple[int, int, int]:
    """Return (max_len, start_idx, end_idx_exclusive) for a 1D boolean numpy array."""
    if not np.any(bool_1d):
        return 0, 0, 0
    padded = np.concatenate(([False], bool_1d, [False]))
    diff = np.diff(padded.astype(np.int8))
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]
    lens = ends - starts
    best_i = int(np.argmax(lens))
    return int(lens[best_i]), int(starts[best_i]), int(ends[best_i])


def _find_contiguous_runs_1d(bool_1d: Any, min_len: int = 3) -> list[tuple[int, int]]:
    if not np.any(bool_1d):
        return []
    padded = np.concatenate(([False], bool_1d, [False]))
    diff = np.diff(padded.astype(np.int8))
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]
    return [(int(s), int(e)) for s, e in zip(starts, ends) if (e - s) >= min_len]


def _detect_plot_boxes_in_region(
    rgb: Any,
    bg_rgb: Any,
    x_off: int = 0,
    y_off: int = 0,
    allow_light_grid: bool = False,
) -> list[tuple[int, int, int, int]]:
    """Detect crisp orthogonal (x0, y0, x1, y1) plot boxes inside an RGB array region."""
    h, w, _ = rgb.shape
    chroma = np.max(rgb, axis=2) - np.min(rgb, axis=2)
    dist = np.linalg.norm(rgb - bg_rgb, axis=2)
    if allow_light_grid:
        spine_mask = (dist > 14.0) & (chroma < 26.0)
    else:
        spine_mask = (dist > 55.0) & (chroma < 38.0)

    # Candidate horizontal axis lines (bottom half preferred, length >= 25% of region width)
    min_h_len = max(45, int(w * 0.25))
    min_v_len = max(45, int(h * 0.25))

    h_cands: list[tuple[int, int, int, int]] = []  # (row, x0, x1, length)
    for r in range(int(h * 0.15), h - 4):
        if int(np.sum(spine_mask[r])) < min_h_len:
            continue
        mlen, s, e = _longest_run_1d(spine_mask[r])
        if mlen >= min_h_len:
            h_cands.append((r, s, e, mlen))

    v_cands: list[tuple[int, int, int, int]] = []  # (col, y0, y1, length)
    for c in range(4, int(w * 0.85)):
        if int(np.sum(spine_mask[:, c])) < min_v_len:
            continue
        mlen, s, e = _longest_run_1d(spine_mask[:, c])
        if mlen >= min_v_len:
            v_cands.append((c, s, e, mlen))

    if not h_cands or not v_cands:
        if allow_light_grid:
            # Seaborn/ggplot whitegrid plots have gridlines interrupted by data curves:
            # use overall neutral-gray row/col density rather than uninterrupted run length.
            row_frac = np.mean(spine_mask, axis=1)
            col_frac = np.mean(spine_mask, axis=0)
            grid_rows = np.where(row_frac >= 0.42)[0]
            grid_cols = np.where(col_frac >= 0.42)[0]
            if len(grid_rows) >= 2 and len(grid_cols) >= 2:
                gy0, gy1 = int(grid_rows[0]), int(grid_rows[-1])
                gx0, gx1 = int(grid_cols[0]), int(grid_cols[-1])
                if (gx1 - gx0) >= max(80, int(w * 0.35)) and (gy1 - gy0) >= max(60, int(h * 0.35)):
                    return [(x_off + gx0, y_off + gy0, x_off + gx1, y_off + gy1)]
        return []

    # Collapse adjacent parallel rows/cols (thick 2-3px spines) into distinct lines
    def collapse(cands: list[tuple[int, int, int, int]], gap: int = 6) -> list[tuple[int, int, int, int]]:
        cands_sorted = sorted(cands, key=lambda x: x[0])
        groups: list[list[tuple[int, int, int, int]]] = []
        for item in cands_sorted:
            if not groups or item[0] - groups[-1][-1][0] > gap:
                groups.append([item])
            else:
                groups[-1].append(item)
        return [max(g, key=lambda x: x[3]) for g in groups]

    h_lines = collapse(h_cands)
    v_lines = collapse(v_cands)

    # Pair each vertical left spine with a horizontal bottom spine whose endpoints meet near (col, row)
    boxes: list[tuple[int, int, int, int]] = []
    for v_col, vy0, vy1, vlen in v_lines:
        # Match horizontal bottom line near vy1 starting near v_col
        best_h = None
        for h_row, hx0, hx1, hlen in h_lines:
            if abs(h_row - vy1) <= 18 and abs(hx0 - v_col) <= 18 and hlen >= min_h_len:
                if best_h is None or (hlen > best_h[3]):
                    best_h = (h_row, hx0, hx1, hlen)
        if best_h is not None:
            h_row, hx0, hx1, _ = best_h
            # Ensure we don't duplicate a nearly identical box
            box = (x_off + v_col, y_off + vy0, x_off + hx1, y_off + h_row)
            if (box[2] - box[0]) >= 50 and (box[3] - box[1]) >= 50:
                if not any(abs(box[0] - b[0]) < 25 and abs(box[1] - b[1]) < 25 for b in boxes):
                    boxes.append(box)

    # Filter out narrow colorbar boxes (width < 60px when a wider main box already exists)
    if len(boxes) >= 2:
        max_w = max(b[2] - b[0] for b in boxes)
        boxes = [b for b in boxes if (b[2] - b[0]) >= max(65, int(max_w * 0.25))]

    boxes.sort(key=lambda b: (b[1] // max(1, h // 2), b[0]))
    return boxes


def _rgb_to_hue_deg(rgb_vec: Any) -> float:
    r, g, b = float(rgb_vec[0]) / 255.0, float(rgb_vec[1]) / 255.0, float(rgb_vec[2]) / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d <= 1e-6:
        return -1.0
    if mx == r:
        h = (60.0 * (((g - b) / d) % 6.0))
    elif mx == g:
        h = 60.0 * (((b - r) / d) + 2.0)
    else:
        h = 60.0 * (((r - g) / d) + 4.0)
    return h % 360.0


def _hue_diff_deg(h1: float, h2: float) -> float:
    if h1 < 0 or h2 < 0:
        return 180.0
    d = abs(h1 - h2) % 360.0
    return min(d, 360.0 - d)


def _cluster_chromatic_colors(rgb_interior: Any, chroma_mask: Any) -> list[dict[str, Any]]:
    """Deterministic hue-aware RGB clustering for data series (suppresses anti-aliased fringes)."""
    ys, xs = np.where(chroma_mask)
    if len(xs) < 12:
        return []
    pixels = rgb_interior[ys, xs]  # shape (N, 3) float32
    pix_chroma = np.max(pixels, axis=1) - np.min(pixels, axis=1)
    # Seed cluster discovery from saturated core pixels so anti-aliased light fringes don't form ghost series
    core_sel = pix_chroma >= 45.0
    seed_pixels = pixels[core_sel] if int(np.sum(core_sel)) >= 20 else pixels

    q = np.clip((seed_pixels // 20).astype(np.int32), 0, 12)
    keys = q[:, 0] * 169 + q[:, 1] * 13 + q[:, 2]
    uniq, counts = np.unique(keys, return_counts=True)
    order = np.argsort(-counts)

    clusters: list[dict[str, Any]] = []
    min_pixels = max(12, int(len(seed_pixels) * 0.02))
    for idx in order[:40]:
        cnt = int(counts[idx])
        if cnt < min_pixels and len(clusters) >= 1:
            break
        kval = int(uniq[idx])
        sel = seed_pixels[keys == kval]
        center = np.mean(sel, axis=0)
        hue = _rgb_to_hue_deg(center)
        merged = False
        for cl in clusters:
            rgb_d = float(np.linalg.norm(center - cl['center']))
            hue_d = _hue_diff_deg(hue, cl['hue'])
            if rgb_d <= 55.0 or (hue_d <= 22.0 and rgb_d <= 120.0):
                total = cl['count'] + cnt
                cl['center'] = (cl['center'] * cl['count'] + center * cnt) / total
                cl['hue'] = _rgb_to_hue_deg(cl['center'])
                cl['count'] = total
                merged = True
                break
        if not merged:
            clusters.append({'center': center.copy(), 'hue': hue, 'count': cnt})
        if len(clusters) >= 8:
            break

    if not clusters:
        return []
    # Assign saturated pixels to nearest cluster center (using tighter threshold to keep lines crisp)
    centers = np.stack([c['center'] for c in clusters], axis=0)  # (K, 3)
    dists = np.linalg.norm(pixels[:, None, :] - centers[None, :, :], axis=2)  # (N, K)
    nearest_k = np.argmin(dists, axis=1)
    min_d = dists[np.arange(len(pixels)), nearest_k]

    result: list[dict[str, Any]] = []
    h, w, _ = rgb_interior.shape
    for k_idx, cl in enumerate(clusters):
        sel_idx = (nearest_k == k_idx) & (min_d <= 72.0)
        n_pix = int(np.sum(sel_idx))
        if n_pix < 12:
            continue
        mask = np.zeros((h, w), dtype=bool)
        mask[ys[sel_idx], xs[sel_idx]] = True
        c_rgb = np.clip(np.round(cl['center']), 0, 255).astype(int)
        hex_col = f'#{c_rgb[0]:02x}{c_rgb[1]:02x}{c_rgb[2]:02x}'
        result.append({
            'center': cl['center'],
            'hex': hex_col,
            'count': n_pix,
            'mask': mask,
        })
    result.sort(key=lambda c: -c['count'])
    return result


def _connected_components_small(mask: Any, max_components: int = 120) -> list[dict[str, Any]]:
    """Fast pure-NumPy/Python BFS connected-components extractor for scatter dots."""
    h, w = mask.shape
    visited = np.zeros((h, w), dtype=bool)
    ys, xs = np.where(mask)
    comps: list[dict[str, Any]] = []
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if visited[y0, x0]:
            continue
        q = deque([(y0, x0)])
        visited[y0, x0] = True
        pts_y: list[int] = []
        pts_x: list[int] = []
        while q:
            cy, cx = q.popleft()
            pts_y.append(cy)
            pts_x.append(cx)
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
        area = len(pts_x)
        if area >= 6:
            min_x, max_x = min(pts_x), max(pts_x)
            min_y, max_y = min(pts_y), max(pts_y)
            bw = max_x - min_x + 1
            bh = max_y - min_y + 1
            comps.append({
                'cx': sum(pts_x) / area,
                'cy': sum(pts_y) / area,
                'area': area,
                'w': bw,
                'h': bh,
                'min_y': min_y,
                'max_y': max_y,
            })
            if len(comps) >= max_components:
                break
    return comps


def _analyze_raster_panel(
    full_rgb: Any,
    box: tuple[int, int, int, int],
    bg_rgb: Any,
    *,
    panel_id: str | None = None,
    hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    x0, y0, x1, y1 = box
    h_img, w_img, _ = full_rgb.shape
    pad = 3
    ix0, iy0 = min(x0 + pad, x1 - 1), min(y0 + pad, y1 - 1)
    ix1, iy1 = max(ix0 + 1, x1 - pad), max(iy0 + 1, y1 - pad)
    interior = full_rgb[iy0:iy1, ix0:ix1]
    ph, pw, _ = interior.shape
    plot_h = max(1.0, float(y1 - y0))
    plot_w = max(1.0, float(x1 - x0))
    hints = hints or {}

    chroma = np.max(interior, axis=2) - np.min(interior, axis=2)
    dist_bg = np.linalg.norm(interior - bg_rgb, axis=2)
    lum = 0.299 * interior[:, :, 0] + 0.587 * interior[:, :, 1] + 0.114 * interior[:, :, 2]

    # Chromatic data mask & neutral dark-ink mask (error bars, significance stars, text)
    chroma_mask = (chroma >= 24.0) & (dist_bg >= 28.0)
    dark_ink_mask = (lum < 95.0) & (chroma < 32.0) & (dist_bg > 65.0)
    chroma_fill_ratio = float(np.mean(chroma_mask))

    # Calibration setup from axis_hints / caption
    y_range = hints.get('y_range')
    if isinstance(y_range, (list, tuple)) and len(y_range) == 2:
        y_min, y_max = float(y_range[0]), float(y_range[1])
        y_calibrated = True
    else:
        y_min, y_max = 0.0, 1.0
        y_calibrated = False
    y_span = max(1e-6, y_max - y_min)

    x_range = hints.get('x_range')
    x_ticks_hint = list(hints.get('x_ticks') or [])
    series_labels_hint = list(hints.get('series_labels') or [])

    pixel_uncert_pct = round(200.0 / max(plot_h, 1.0), 2)
    est_err_bound = round(max(2.0 / plot_h * y_span, 0.008 * y_span), 3) if y_calibrated else round(2.0 / plot_h, 4)

    def norm_to_y(norm_y: float) -> float:
        if y_calibrated:
            return round(y_min + norm_y * y_span, 2)
        return round(norm_y, 4)

    # --- 1. HEATMAP CHECK ---
    # High chromatic interior fill ratio (> 0.62) OR colorbar box to the right of plot box
    has_right_colorbar = False
    if x1 + 12 < w_img - 10:
        right_strip = full_rgb[y0:y1, x1 + 8: min(w_img, x1 + 120)]
        if right_strip.size > 0:
            r_chroma = (np.max(right_strip, axis=2) - np.min(right_strip, axis=2)) >= 24.0
            col_fracs = np.mean(r_chroma, axis=0)
            if int(np.sum(col_fracs > 0.70)) >= 8:
                has_right_colorbar = True

    if chroma_fill_ratio > 0.62 and (has_right_colorbar or chroma_fill_ratio > 0.80):
        # Estimate grid rows & cols via internal RGB gradient transitions
        dx_c = np.mean(np.linalg.norm(np.diff(interior, axis=1), axis=2), axis=0)
        dy_c = np.mean(np.linalg.norm(np.diff(interior, axis=0), axis=2), axis=1)
        col_peaks = [i for i in range(5, len(dx_c) - 5) if dx_c[i] > max(12.0, float(np.mean(dx_c)) * 2.4) and dx_c[i] >= dx_c[i - 1] and dx_c[i] >= dx_c[i + 1]]
        row_peaks = [i for i in range(5, len(dy_c) - 5) if dy_c[i] > max(12.0, float(np.mean(dy_c)) * 2.4) and dy_c[i] >= dy_c[i - 1] and dy_c[i] >= dy_c[i + 1]]

        # Deduplicate adjacent peak indices
        def dedup_peaks(pks: list[int], min_gap: int = 12) -> list[int]:
            out: list[int] = []
            for p in pks:
                if not out or (p - out[-1]) >= min_gap:
                    out.append(p)
            return out

        col_edges = [0] + dedup_peaks(col_peaks) + [pw]
        row_edges = [0] + dedup_peaks(row_peaks) + [ph]
        n_rows = max(1, len(row_edges) - 1)
        n_cols = max(1, len(col_edges) - 1)
        pts_out: list[dict[str, Any]] = []
        for ri in range(n_rows):
            for ci in range(n_cols):
                cell = interior[row_edges[ri]: row_edges[ri + 1], col_edges[ci]: col_edges[ci + 1]]
                if cell.size == 0:
                    continue
                cell_lum = float(np.mean(0.299 * cell[:, :, 0] + 0.587 * cell[:, :, 1] + 0.114 * cell[:, :, 2])) / 255.0
                pts_out.append({
                    'point_index': len(pts_out),
                    'x_label': f'C{ci + 1}',
                    'y_label_row': f'R{ri + 1}',
                    'y_value': round(cell_lum, 3),
                    'normalized_y': round(cell_lum, 3),
                    'value_provenance': 'image_estimated_value',
                    'estimation_error_bound': est_err_bound,
                })
        return {
            'recognition_status': 'reliable',
            'chart_type': 'heatmap',
            'panel_id': panel_id,
            'honesty_message': '',
            'requires_human_review': False,
            'plot_bbox': [x0, y0, x1, y1],
            'grid_shape': [n_rows, n_cols],
            'has_colorbar': has_right_colorbar,
            'axes': {
                'x_label': str(hints.get('x_label') or ''),
                'y_label': str(hints.get('y_label') or ''),
                'x_unit': str(hints.get('x_unit') or ''),
                'y_unit': str(hints.get('y_unit') or ''),
                'x_ticks': x_ticks_hint,
                'y_ticks': list(hints.get('y_ticks') or []),
                'y_calibrated': y_calibrated,
            },
            'legend': [{'label': 'Colorbar', 'color': 'continuous', 'symbol': 'colorbar'}] if has_right_colorbar else [],
            'data_series': [{
                'series_id': 'S1',
                'series_name': 'Heatmap Matrix',
                'color': 'colormap',
                'point_count': len(pts_out),
                'points': pts_out,
            }],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': list(hints.get('caption_stat_markers') or []),
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': est_err_bound,
            'pixel_uncertainty_pct': pixel_uncert_pct,
            'coordinate_mapping_uncertainty': (
                f'Raster heatmap grid {n_rows}x{n_cols} detected '
                f'(colorbar={has_right_colorbar}); pixel uncertainty ±{pixel_uncert_pct}%.'
            ),
            'resolution_note': f'{w_img}x{h_img}px (plot box {int(plot_w)}x{int(plot_h)}px); values are image_estimated_value, not original_raw_data.',
        }

    # --- 2. BAR CHART CHECK ---
    # Check baseline-anchored vertical solid bars across chromatic mask
    bottom_band = chroma_mask[max(0, ph - max(10, int(ph * 0.04))): ph, :]
    col_has_base = np.mean(bottom_band, axis=0) >= 0.40
    bar_x_runs = _find_contiguous_runs_1d(col_has_base, min_len=max(8, int(pw * 0.025)))

    detected_bars: list[dict[str, Any]] = []
    for bx0, bx1 in bar_x_runs:
        sub_c = chroma_mask[:, bx0:bx1]
        row_fill = np.mean(sub_c, axis=1)
        # Walk upward from bottom row while bar remains solid (>= 55% width filled)
        top_r = ph - 1
        while top_r > 0 and row_fill[top_r] >= 0.55:
            top_r -= 1
        bar_h_px = (ph - 1) - top_r
        if bar_h_px < max(10, int(ph * 0.04)):
            continue
        bar_region_mask = sub_c[top_r + 1: ph, :]
        solidity = float(np.mean(bar_region_mask)) if bar_region_mask.size > 0 else 0.0
        if solidity >= 0.72:
            bar_pixels = interior[top_r + 1: ph, bx0:bx1][bar_region_mask]
            mean_rgb = np.mean(bar_pixels, axis=0) if len(bar_pixels) else np.array([100.0, 100.0, 100.0])
            hex_c = f'#{int(mean_rgb[0]):02x}{int(mean_rgb[1]):02x}{int(mean_rgb[2]):02x}'
            cx_local = (bx0 + bx1) / 2.0
            # Map interior row top_r back to full plot-box y-coordinate:
            # exact bar top in full image is iy0 + top_r + 1
            bar_top_full_y = iy0 + top_r + 1
            norm_h = max(0.0, min(1.0, (y1 - bar_top_full_y) / plot_h))

            # Detect dark vertical error-bar whisker centered above/crossing bar top
            ex_lo = max(0, int(cx_local) - 3)
            ex_hi = min(pw, int(cx_local) + 4)
            cap_lo = max(0, int(cx_local) - 10)
            cap_hi = min(pw, int(cx_local) + 11)
            # Scan upward from bar top for contiguous dark ink stroke along center;
            # stop as soon as we cross the horizontal whisker cap (prevents merging into significance bracket!)
            whisker_top_r = top_r
            gap_allowed = 2
            gaps = 0
            r_scan = top_r - 1
            found_whisker_px = 0
            hit_cap = False
            while r_scan >= 0:
                if np.any(dark_ink_mask[r_scan, ex_lo:ex_hi]):
                    whisker_top_r = r_scan
                    found_whisker_px += 1
                    gaps = 0
                    # Check if this row is the horizontal whisker cap (>= 9 dark pixels across cap window)
                    cap_run, _, _ = _longest_run_1d(dark_ink_mask[r_scan, cap_lo:cap_hi])
                    if found_whisker_px >= 3 and cap_run >= 9:
                        hit_cap = True
                        # Step past thick 2-3px cap line and stop
                        while r_scan > 0 and _longest_run_1d(dark_ink_mask[r_scan - 1, cap_lo:cap_hi])[0] >= 9:
                            r_scan -= 1
                            whisker_top_r = r_scan
                        break
                else:
                    gaps += 1
                    if gaps > gap_allowed:
                        break
                r_scan -= 1

            err_plus_norm: float | None = None
            err_minus_norm: float | None = None
            if found_whisker_px >= 4 and (top_r - whisker_top_r) >= 4:
                err_plus_norm = max(0.0, (top_r - whisker_top_r) / plot_h)
                # Also scan downward inside bar for symmetric lower whisker
                r_down = top_r + 1
                whisker_bot_r = top_r
                gaps_d = 0
                while r_down < ph:
                    if np.any(dark_ink_mask[r_down, ex_lo:ex_hi]):
                        whisker_bot_r = r_down
                        gaps_d = 0
                    else:
                        gaps_d += 1
                        if gaps_d > gap_allowed:
                            break
                    r_down += 1
                if (whisker_bot_r - top_r) >= 4:
                    err_minus_norm = max(0.0, (whisker_bot_r - top_r) / plot_h)
                else:
                    err_minus_norm = err_plus_norm

            detected_bars.append({
                'bx0': bx0,
                'bx1': bx1,
                'cx_local': cx_local,
                'top_r': top_r,
                'whisker_top_r': whisker_top_r if err_plus_norm is not None else top_r,
                'norm_y': norm_h,
                'err_plus_norm': err_plus_norm,
                'err_minus_norm': err_minus_norm,
                'hex': hex_c,
                'mean_rgb': mean_rgb,
            })

    if len(detected_bars) >= 2:
        # Check for upper dark significance bracket / star annotation above highest error bar
        highest_top = min(b['whisker_top_r'] for b in detected_bars)
        stat_markers = list(hints.get('caption_stat_markers') or [])
        upper_bracket_detected = False
        if highest_top > 12:
            upper_dark = dark_ink_mask[0: max(1, highest_top - 3), :]
            # Horizontal bracket line in upper region
            for ur in range(upper_dark.shape[0]):
                mlen, _, _ = _longest_run_1d(upper_dark[ur])
                if mlen >= max(24, int(pw * 0.12)):
                    upper_bracket_detected = True
                    break
            if upper_bracket_detected and not stat_markers:
                stat_markers.append({
                    'marker_text': 'significance_bracket_detected (text requires OCR/caption)',
                    'stars': '',
                    'p_value_bound': None,
                    'significance': 'unspecified_annotation',
                })

        pts_out: list[dict[str, Any]] = []
        for idx_b, b in enumerate(detected_bars):
            xlbl = x_ticks_hint[idx_b] if idx_b < len(x_ticks_hint) else f'Bar {idx_b + 1}'
            yv = norm_to_y(b['norm_y'])
            ep = round(b['err_plus_norm'] * y_span, 2) if (b['err_plus_norm'] is not None and y_calibrated) else (round(b['err_plus_norm'], 4) if b['err_plus_norm'] is not None else None)
            em = round(b['err_minus_norm'] * y_span, 2) if (b['err_minus_norm'] is not None and y_calibrated) else (round(b['err_minus_norm'], 4) if b['err_minus_norm'] is not None else None)
            pts_out.append({
                'point_index': idx_b,
                'x_label': xlbl,
                'x_value': None,
                'y_value': yv,
                'normalized_y': round(b['norm_y'], 4),
                'error_plus': ep,
                'error_minus': em,
                'color': b['hex'],
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': est_err_bound,
            })

        data_series = [{
            'series_id': 'S1',
            'series_name': str(hints.get('y_label') or (series_labels_hint[0] if series_labels_hint else 'Bars')),
            'color': detected_bars[0]['hex'],
            'point_count': len(pts_out),
            'points': pts_out,
        }]
        overlaps = _compute_error_bar_overlaps(data_series)
        has_err = any(p['error_plus'] is not None for p in pts_out)
        return {
            'recognition_status': 'reliable',
            'chart_type': 'bar_chart',
            'panel_id': panel_id,
            'honesty_message': '',
            'requires_human_review': False,
            'plot_bbox': [x0, y0, x1, y1],
            'axes': {
                'x_label': str(hints.get('x_label') or ''),
                'y_label': str(hints.get('y_label') or ''),
                'x_unit': str(hints.get('x_unit') or ''),
                'y_unit': str(hints.get('y_unit') or hints.get('inferred_y_unit') or ''),
                'x_ticks': [p['x_label'] for p in pts_out],
                'y_ticks': list(hints.get('y_ticks') or ([y_min, y_max] if y_calibrated else [])),
                'y_calibrated': y_calibrated,
            },
            'legend': [{'label': p['x_label'], 'color': p['color'], 'symbol': 'rect'} for p in pts_out],
            'data_series': data_series,
            'has_error_bars': has_err,
            'error_bar_overlaps': overlaps,
            'upper_significance_bracket_detected': upper_bracket_detected,
            'statistical_markers': stat_markers,
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': est_err_bound,
            'pixel_uncertainty_pct': pixel_uncert_pct,
            'coordinate_mapping_uncertainty': (
                f'Raster CV bar-top pixel calibration across {len(pts_out)} bars '
                f'(plot_height={int(plot_h)}px, pixel_uncertainty=±{pixel_uncert_pct}%, '
                f'y_calibrated={y_calibrated}).'
            ),
            'resolution_note': f'{w_img}x{h_img}px (plot box {int(plot_w)}x{int(plot_h)}px); values are image_estimated_value, not original_raw_data.',
        }

    # --- 3. COLOR CLUSTERS -> LINE CHART vs SCATTER PLOT ---
    clusters = _cluster_chromatic_colors(interior, chroma_mask)
    if not clusters:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'panel_id': panel_id,
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'plot_bbox': [x0, y0, x1, y1],
            'axes': {},
            'legend': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
            'resolution_note': f'{w_img}x{h_img}px: plot box detected but no chromatic data series found.',
        }

    # Detect and mask compact rectangular legend boxes (border frame near top corners)
    # so legend line swatches don't corrupt curve start/end coordinates.
    legend_box_mask = np.zeros((ph, pw), dtype=bool)
    gray_border_mask = (dist_bg > 20.0) & (chroma < 20.0)
    # Check upper-left and upper-right quadrants for a small framed legend rectangle
    for qx0, qx1 in ((0, int(pw * 0.42)), (int(pw * 0.58), pw)):
        sub_b = gray_border_mask[0: int(ph * 0.35), qx0:qx1]
        h_rows = [r for r in range(sub_b.shape[0]) if _longest_run_1d(sub_b[r])[0] >= max(50, int(pw * 0.12))]
        if len(h_rows) >= 2 and (h_rows[-1] - h_rows[0]) >= 22:
            ly0, ly1 = h_rows[0], h_rows[-1]
            _, s_x, e_x = _longest_run_1d(sub_b[ly0])
            if (e_x - s_x) >= 50:
                legend_box_mask[max(0, ly0 - 2): min(ph, ly1 + 3), max(0, qx0 + s_x - 2): min(pw, qx0 + e_x + 3)] = True

    # Evaluate trajectory continuity vs box_plot vs discrete compact dots
    line_series_cands: list[tuple[dict[str, Any], list[tuple[float, float]]]] = []
    for cl in clusters:
        m = cl['mask'] & (~legend_box_mask)
        col_any = np.any(m, axis=0)
        xs_occ = np.where(col_any)[0]
        if len(xs_occ) < 15:
            continue
        x_span_px = int(xs_occ[-1] - xs_occ[0] + 1)
        x_span_frac = x_span_px / max(1.0, float(pw))
        continuity = len(xs_occ) / max(1.0, float(x_span_px))
        col_spreads: list[float] = []
        col_medians: list[tuple[int, float]] = []
        for col_i in xs_occ.tolist():
            ry = np.where(m[:, col_i])[0]
            if len(ry) >= 2 and (ry[-1] - ry[0]) > ph * 0.22:
                gaps = np.diff(ry)
                g_idx = int(np.argmax(gaps))
                if gaps[g_idx] > ph * 0.15:
                    seg1 = ry[: g_idx + 1]
                    seg2 = ry[g_idx + 1:]
                    ry = seg2 if np.mean(seg1) < ph * 0.28 else seg1
            col_spreads.append(float(ry[-1] - ry[0] + 1) / max(1.0, float(ph)))
            col_medians.append((col_i, float(np.median(ry))))

        mean_thick = sum(col_spreads) / max(1, len(col_spreads))
        if x_span_frac >= 0.38 and continuity >= 0.62 and mean_thick <= 0.16:
            # Sample at x_ticks positions if numeric x_range is available, else evenly across curve
            n_samples = len(x_ticks_hint) if 3 <= len(x_ticks_hint) <= 12 else 6
            sample_idxs = np.linspace(0, len(col_medians) - 1, n_samples).astype(int)
            traj = []
            for si in sample_idxs:
                cx_i, cy_med = col_medians[int(si)]
                x_norm = (ix0 + cx_i - x0) / plot_w
                y_norm = max(0.0, min(1.0, (y1 - (iy0 + cy_med)) / plot_h))
                traj.append((x_norm, y_norm))
            # Deduplicate near-identical ghost trajectories (e.g. from residual color fringes)
            is_dup = False
            for _, prev_traj in line_series_cands:
                if len(prev_traj) == len(traj):
                    avg_dy = sum(abs(a[1] - b[1]) for a, b in zip(prev_traj, traj)) / len(traj)
                    if avg_dy <= 0.02:
                        is_dup = True
                        break
            if not is_dup:
                line_series_cands.append((cl, traj))

    if line_series_cands:
        data_series = []
        legend_out = []
        for s_idx, (cl, traj) in enumerate(line_series_cands, 1):
            sname = series_labels_hint[s_idx - 1] if (s_idx - 1) < len(series_labels_hint) else f'Series {s_idx}'
            legend_out.append({'label': sname, 'color': cl['hex'], 'symbol': 'line'})
            pts_out = []
            for p_idx, (xn, yn) in enumerate(traj):
                xlbl = str(x_ticks_hint[p_idx]) if p_idx < len(x_ticks_hint) else f'x={round(xn, 2)}'
                xval = _parse_float_token(xlbl) if p_idx < len(x_ticks_hint) else (
                    round(float(x_range[0]) + xn * (float(x_range[1]) - float(x_range[0])), 2)
                    if isinstance(x_range, (list, tuple)) and len(x_range) == 2 else round(xn, 3)
                )
                pts_out.append({
                    'point_index': p_idx,
                    'x_label': xlbl,
                    'x_value': xval,
                    'y_value': norm_to_y(yn),
                    'normalized_y': round(yn, 4),
                    'value_provenance': 'image_estimated_value',
                    'estimation_error_bound': est_err_bound,
                })
            data_series.append({
                'series_id': f'S{s_idx}',
                'series_name': sname,
                'color': cl['hex'],
                'point_count': len(pts_out),
                'points': pts_out,
            })

        return {
            'recognition_status': 'reliable',
            'chart_type': 'line_chart',
            'panel_id': panel_id,
            'honesty_message': '',
            'requires_human_review': False,
            'plot_bbox': [x0, y0, x1, y1],
            'axes': {
                'x_label': str(hints.get('x_label') or ''),
                'y_label': str(hints.get('y_label') or ''),
                'x_unit': str(hints.get('x_unit') or ''),
                'y_unit': str(hints.get('y_unit') or hints.get('inferred_y_unit') or ''),
                'x_ticks': x_ticks_hint,
                'y_ticks': list(hints.get('y_ticks') or ([y_min, y_max] if y_calibrated else [])),
                'y_calibrated': y_calibrated,
            },
            'legend': legend_out,
            'data_series': data_series,
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': list(hints.get('caption_stat_markers') or []),
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': est_err_bound,
            'pixel_uncertainty_pct': pixel_uncert_pct,
            'coordinate_mapping_uncertainty': (
                f'Raster CV multi-series line segmentation ({len(data_series)} series, '
                f'pixel_uncertainty=±{pixel_uncert_pct}%, y_calibrated={y_calibrated}).'
            ),
            'resolution_note': f'{w_img}x{h_img}px (plot box {int(plot_w)}x{int(plot_h)}px); values are image_estimated_value, not original_raw_data.',
        }

    # --- 3b. BOX PLOT CHECK (floating solid colored boxes inside plot region) ---
    box_cands: list[dict[str, Any]] = []
    for cl in clusters:
        m = cl['mask'] & (~legend_box_mask)
        col_runs = _find_contiguous_runs_1d(np.sum(m, axis=0) >= max(8, int(ph * 0.03)), min_len=max(10, int(pw * 0.02)))
        for bx0, bx1 in col_runs:
            sub = m[:, bx0:bx1]
            ys_b = np.where(np.mean(sub, axis=1) >= 0.55)[0]
            if len(ys_b) < max(10, int(ph * 0.03)):
                continue
            by0, by1 = int(ys_b[0]), int(ys_b[-1])
            solidity = float(np.mean(sub[by0: by1 + 1, :]))
            if solidity >= 0.65 and (bx1 - bx0) <= int(pw * 0.25):
                box_cands.append({
                    'cx': (bx0 + bx1) / 2.0,
                    'cy': (by0 + by1) / 2.0,
                    'y_top': by0,
                    'y_bot': by1,
                    'hex': cl['hex'],
                })

    if len(box_cands) >= 3:
        box_cands.sort(key=lambda b: b['cx'])
        pts_out = []
        for idx_b, b in enumerate(box_cands[:24]):
            yn = max(0.0, min(1.0, (y1 - (iy0 + b['cy'])) / plot_h))
            pts_out.append({
                'point_index': idx_b,
                'x_label': x_ticks_hint[idx_b] if idx_b < len(x_ticks_hint) else f'Box {idx_b + 1}',
                'y_value': norm_to_y(yn),
                'normalized_y': round(yn, 4),
                'color': b['hex'],
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': est_err_bound,
            })
        return {
            'recognition_status': 'reliable',
            'chart_type': 'box_plot',
            'panel_id': panel_id,
            'honesty_message': '',
            'requires_human_review': False,
            'plot_bbox': [x0, y0, x1, y1],
            'axes': {
                'x_label': str(hints.get('x_label') or ''),
                'y_label': str(hints.get('y_label') or ''),
                'x_unit': str(hints.get('x_unit') or ''),
                'y_unit': str(hints.get('y_unit') or hints.get('inferred_y_unit') or ''),
                'x_ticks': [p['x_label'] for p in pts_out],
                'y_ticks': list(hints.get('y_ticks') or ([y_min, y_max] if y_calibrated else [])),
                'y_calibrated': y_calibrated,
            },
            'legend': [{'label': f'Series {i+1}', 'color': c['hex'], 'symbol': 'rect'} for i, c in enumerate(clusters[:6])],
            'data_series': [{
                'series_id': 'S1',
                'series_name': str(hints.get('y_label') or 'Box Plot Series'),
                'color': clusters[0]['hex'],
                'point_count': len(pts_out),
                'points': pts_out,
            }],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': list(hints.get('caption_stat_markers') or []),
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': est_err_bound,
            'pixel_uncertainty_pct': pixel_uncert_pct,
            'coordinate_mapping_uncertainty': f'Raster CV box-plot detection ({len(pts_out)} boxes, y_calibrated={y_calibrated}).',
            'resolution_note': f'{w_img}x{h_img}px (plot box {int(plot_w)}x{int(plot_h)}px); values are image_estimated_value, not original_raw_data.',
        }

    # --- 4. SCATTER PLOT CHECK ---
    comps = _connected_components_small(chroma_mask)
    plot_area = float(ph * pw)
    compact_dots = [
        c for c in comps
        if c['area'] < plot_area * 0.03
        and 0.35 <= (c['w'] / max(1.0, float(c['h']))) <= 2.8
    ]
    if len(compact_dots) >= 5:
        pts_out = []
        xs_v: list[float] = []
        ys_v: list[float] = []
        for idx_c, c in enumerate(sorted(compact_dots, key=lambda d: d['cx'])):
            xn = max(0.0, min(1.0, (ix0 + c['cx'] - x0) / plot_w))
            yn = max(0.0, min(1.0, (y1 - (iy0 + c['cy'])) / plot_h))
            xv = (
                round(float(x_range[0]) + xn * (float(x_range[1]) - float(x_range[0])), 2)
                if isinstance(x_range, (list, tuple)) and len(x_range) == 2
                else round(xn, 4)
            )
            yv = norm_to_y(yn)
            xs_v.append(xv)
            ys_v.append(yv)
            pts_out.append({
                'point_index': idx_c,
                'x_label': str(xv),
                'x_value': xv,
                'y_value': yv,
                'normalized_y': round(yn, 4),
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': est_err_bound,
            })
        pr = _pearson_r(xs_v, ys_v)
        return {
            'recognition_status': 'reliable',
            'chart_type': 'scatter_plot',
            'panel_id': panel_id,
            'honesty_message': '',
            'requires_human_review': False,
            'plot_bbox': [x0, y0, x1, y1],
            'pearson_r': pr,
            'axes': {
                'x_label': str(hints.get('x_label') or ''),
                'y_label': str(hints.get('y_label') or ''),
                'x_unit': str(hints.get('x_unit') or ''),
                'y_unit': str(hints.get('y_unit') or hints.get('inferred_y_unit') or ''),
                'x_ticks': x_ticks_hint,
                'y_ticks': list(hints.get('y_ticks') or ([y_min, y_max] if y_calibrated else [])),
                'y_calibrated': y_calibrated,
            },
            'legend': [{'label': 'Scatter Series', 'color': clusters[0]['hex'], 'symbol': 'circle'}],
            'data_series': [{
                'series_id': 'S1',
                'series_name': str(hints.get('y_label') or 'Scatter Points'),
                'color': clusters[0]['hex'],
                'point_count': len(pts_out),
                'points': pts_out,
            }],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': list(hints.get('caption_stat_markers') or []),
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': est_err_bound,
            'pixel_uncertainty_pct': pixel_uncert_pct,
            'coordinate_mapping_uncertainty': (
                f'Raster CV scatter centroid extraction ({len(pts_out)} points, '
                f'pearson_r={pr}, pixel_uncertainty=±{pixel_uncert_pct}%).'
            ),
            'resolution_note': f'{w_img}x{h_img}px (plot box {int(plot_w)}x{int(plot_h)}px); values are image_estimated_value, not original_raw_data.',
        }

    return {
        'recognition_status': 'unreliable',
        'chart_type': 'unreadable_or_low_res',
        'panel_id': panel_id,
        'honesty_message': HONESTY_UNRELIABLE_MSG,
        'requires_human_review': True,
        'plot_bbox': [x0, y0, x1, y1],
        'axes': {},
        'legend': [],
        'data_series': [],
        'has_error_bars': False,
        'error_bar_overlaps': [],
        'statistical_markers': [],
        'resolution_note': f'{w_img}x{h_img}px: chart structure could not be confidently segmented.',
    }


def _analyze_raster_cv(
    raw_bytes: bytes,
    *,
    width: int,
    height: int,
    caption: str = '',
    axis_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Full Pillow + NumPy scientific chart CV analyzer with strict honesty gates."""
    if not HAS_PIL or not HAS_NUMPY:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
            'quality_metrics': {'runtime_cv_available': False},
            'resolution_note': (
                f'{width}x{height}px: Portable runtime lacks Pillow/NumPy raster CV dependencies; '
                'refusing to guess chart axes or values.'
            ),
        }

    # Gate 1: Minimum resolution gate BEFORE pixel heuristics
    if width < MIN_RELIABLE_DIM or height < MIN_RELIABLE_DIM or (width * height) < 20_000:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
            'quality_metrics': {'width': width, 'height': height, 'failed_gate': 'min_resolution'},
            'resolution_note': f'Resolution {width}x{height}px is below minimum reliable threshold ({MIN_RELIABLE_DIM}px).',
        }

    old_max = getattr(Image, 'MAX_IMAGE_PIXELS', None)
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im.load()
            w_act, h_act = im.size
            if w_act < MIN_RELIABLE_DIM or h_act < MIN_RELIABLE_DIM:
                return {
                    'recognition_status': 'unreliable',
                    'chart_type': 'unreadable_or_low_res',
                    'honesty_message': HONESTY_UNRELIABLE_MSG,
                    'requires_human_review': True,
                    'axes': {},
                    'legend': [],
                    'subfigures': [],
                    'data_series': [],
                    'has_error_bars': False,
                    'error_bar_overlaps': [],
                    'statistical_markers': [],
                    'quality_metrics': {'width': w_act, 'height': h_act, 'failed_gate': 'min_resolution'},
                }
            # Downscale ultra-high-res images (> 1800px) proportionally for fast deterministic CV
            if max(w_act, h_act) > 1800:
                scale = 1800.0 / max(w_act, h_act)
                im_work = im.convert('RGB').resize(
                    (max(1, int(round(w_act * scale))), max(1, int(round(h_act * scale)))),
                    Image.Resampling.BILINEAR,
                )
            else:
                im_work = im.convert('RGB')
            rgb = np.asarray(im_work, dtype=np.float32)
    finally:
        Image.MAX_IMAGE_PIXELS = old_max

    h, w, _ = rgb.shape
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    # Gate 2: Sharpness / Blur gate (2D discrete Laplacian variance & gradient 99th percentile)
    lap = gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:] - 4.0 * gray[1:-1, 1:-1]
    lap_var = float(np.var(lap))
    gx = np.abs(np.diff(gray, axis=1))
    gy = np.abs(np.diff(gray, axis=0))
    grad_p99 = float(max(np.percentile(gx, 99), np.percentile(gy, 99)))

    border = np.concatenate(
        [
            rgb[:4, :, :].reshape(-1, 3),
            rgb[-4:, :, :].reshape(-1, 3),
            rgb[:, :4, :].reshape(-1, 3),
            rgb[:, -4:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = np.median(border, axis=0)
    bg_unif = float(np.mean(np.linalg.norm(border - bg_rgb, axis=1) < 26.0))
    bg_bright = float(np.mean(bg_rgb))

    quality_metrics = {
        'laplacian_variance': round(lap_var, 2),
        'gradient_p99': round(grad_p99, 2),
        'border_uniformity': round(bg_unif, 3),
        'border_brightness': round(bg_bright, 1),
    }

    if lap_var < 40.0 or grad_p99 < 18.0:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
            'quality_metrics': {**quality_metrics, 'failed_gate': 'blur_sharpness'},
            'resolution_note': f'Image failed sharpness/blur gate (laplacian_var={lap_var:.1f}, grad_p99={grad_p99:.1f}); refusing to guess.',
        }

    # Gate 3: Orthogonal Plot Box Detection (Single-panel & Multi-panel)
    boxes = _detect_plot_boxes_in_region(rgb, bg_rgb, allow_light_grid=False)
    if not boxes and bg_unif >= 0.90 and bg_bright >= 225.0:
        # Fallback for seaborn/ggplot whitegrid charts with light-gray spines/gridlines
        boxes = _detect_plot_boxes_in_region(rgb, bg_rgb, allow_light_grid=True)

    # Check if wide image has 2+ horizontal panels separated by a clean whitespace gutter
    if len(boxes) <= 1 and w >= int(h * 1.45) and bg_unif >= 0.88:
        mid_lo, mid_hi = int(w * 0.38), int(w * 0.62)
        dist_bg_all = np.linalg.norm(rgb - bg_rgb, axis=2)
        col_ink = np.mean(dist_bg_all > 25.0, axis=0)
        gutter_cols = [c for c in range(mid_lo, mid_hi) if col_ink[c] < 0.015]
        if len(gutter_cols) >= 8:
            split_x = gutter_cols[len(gutter_cols) // 2]
            left_boxes = _detect_plot_boxes_in_region(rgb[:, :split_x], bg_rgb, x_off=0, y_off=0)
            right_boxes = _detect_plot_boxes_in_region(rgb[:, split_x:], bg_rgb, x_off=split_x, y_off=0)
            if left_boxes and right_boxes:
                boxes = [left_boxes[0], right_boxes[0]]

    # Gate 4: Non-chart / Microscopy / Natural Photograph Gate
    if not boxes:
        is_dark_or_textured = (bg_bright < 110.0) or (bg_unif < 0.85) or (grad_p99 < 42.0)
        chart_kind = 'microscopy_or_photo' if is_dark_or_textured else 'unreadable_or_low_res'
        return {
            'recognition_status': 'unreliable',
            'chart_type': chart_kind,
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
            'quality_metrics': {**quality_metrics, 'failed_gate': 'no_orthogonal_axes'},
            'resolution_note': (
                f'No orthogonal chart axes detected (border_brightness={bg_bright:.1f}, '
                f'border_uniformity={bg_unif:.2f}); classified as {chart_kind} for human inspection.'
            ),
        }

    hints = _parse_axis_hints_from_caption(caption, axis_hints)

    # Multi-panel raster handling
    if len(boxes) >= 2:
        panel_letters = [chr(ord('a') + i) for i in range(len(boxes))]
        panel_hints_map = hints.get('panels') if isinstance(hints.get('panels'), dict) else {}
        subfigures: list[dict[str, Any]] = []
        for idx_p, box in enumerate(boxes):
            pid = panel_letters[idx_p]
            p_hints = dict(hints)
            if pid in panel_hints_map and isinstance(panel_hints_map[pid], dict):
                p_hints.update(panel_hints_map[pid])
            sub_res = _analyze_raster_panel(rgb, box, bg_rgb, panel_id=pid, hints=p_hints)
            sub_res['subfigure_id'] = pid
            subfigures.append(sub_res)

        reliable_subs = [s for s in subfigures if s.get('recognition_status') == 'reliable']
        if len(reliable_subs) >= 2:
            return {
                'recognition_status': 'reliable',
                'chart_type': 'multi_panel',
                'honesty_message': '',
                'requires_human_review': False,
                'axes': subfigures[0].get('axes', {}),
                'legend': [lg for sf in subfigures for lg in sf.get('legend') or []],
                'subfigures': subfigures,
                'data_series': [
                    {**ds, 'subfigure_id': sf['subfigure_id']}
                    for sf in subfigures
                    for ds in sf.get('data_series') or []
                ],
                'has_error_bars': any(sf.get('has_error_bars') for sf in subfigures),
                'error_bar_overlaps': [ov for sf in subfigures for ov in sf.get('error_bar_overlaps') or []],
                'statistical_markers': [
                    {**sm, 'subfigure_id': sf['subfigure_id']}
                    for sf in subfigures
                    for sm in sf.get('statistical_markers') or []
                ],
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': max(sf.get('estimation_error_bound', 1.0) for sf in reliable_subs),
                'pixel_uncertainty_pct': max(sf.get('pixel_uncertainty_pct', 1.0) for sf in reliable_subs),
                'coordinate_mapping_uncertainty': f'Raster CV multi-panel analysis ({len(subfigures)} subplots: {", ".join(panel_letters)}).',
                'quality_metrics': quality_metrics,
                'resolution_note': f'{width}x{height}px multi-panel figure ({len(subfigures)} panels); values are image_estimated_value.',
            }

    # Single-panel raster analysis (pick largest detected plot box)
    main_box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    res = _analyze_raster_panel(rgb, main_box, bg_rgb, panel_id=None, hints=hints)
    res['subfigures'] = []
    res['quality_metrics'] = quality_metrics
    return res


# ---------------------------------------------------------------------------
# PDF Figure Analyzer (`pypdf` text tokens + embedded raster images)
# ---------------------------------------------------------------------------
def _analyze_pdf_figure(
    raw_bytes: bytes,
    *,
    caption: str = '',
    axis_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not HAS_PYPDF:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'statistical_markers': [],
            'extracted_text_tokens': [],
        }

    try:
        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'error': str(exc),
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'statistical_markers': [],
            'extracted_text_tokens': [],
        }

    if not reader.pages:
        return {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'statistical_markers': [],
            'extracted_text_tokens': [],
        }

    page0 = reader.pages[0]
    page_text = _norm_ws(page0.extract_text() or '')
    tokens = page_text.split() if page_text else []
    stat_markers = _extract_stat_markers_from_text(page_text + ' ' + caption)

    # Extract embedded raster images if present
    embedded_count = 0
    best_raster_res: dict[str, Any] | None = None
    try:
        imgs = list(page0.images)
        embedded_count = len(imgs)
        for im_obj in imgs[:4]:
            ib = bytes(im_obj.data)
            if len(ib) > MAX_IMAGE_BYTES:
                continue
            ifmt = _detect_format(ib, filename=str(getattr(im_obj, 'name', '') or ''))
            iw, ih = _read_image_dimensions_from_header(ib, ifmt)
            if iw >= MIN_RELIABLE_DIM and ih >= MIN_RELIABLE_DIM and iw * ih <= MAX_IMAGE_PIXELS:
                cand = _analyze_raster_cv(ib, width=iw, height=ih, caption=caption, axis_hints=axis_hints)
                if cand.get('recognition_status') == 'reliable':
                    best_raster_res = cand
                    break
    except Exception:
        pass

    if best_raster_res is not None:
        best_raster_res['extracted_text_tokens'] = tokens[:100]
        best_raster_res['pdf_embedded_images'] = embedded_count
        if stat_markers and not best_raster_res.get('statistical_markers'):
            best_raster_res['statistical_markers'] = stat_markers
        return best_raster_res

    # Parse structured numeric ticks & labeled values from vector PDF text stream (e.g. arXiv matplotlib PDFs)
    pct_vals = [float(m.group(1)) for m in re.finditer(r'(\d+(?:\.\d+)?)\s*%', page_text)]
    int_ticks: list[float] = []
    m_seq = re.search(r'\b(0\s+20\s+40\s+60\s+80\s+100|0\s+25\s+50\s+75\s+100|0\s+10\s+20\s+30\s+40\s+50)\b', page_text)
    if m_seq:
        int_ticks = [float(x) for x in m_seq.group(1).split()]

    is_prose_diagram = len(page_text) > 500 and not int_ticks
    if (int_ticks or (len(pct_vals) >= 3 and not is_prose_diagram)):
        is_bar = bool(re.search(r'\b(?:barchart|bar\s+chart|accuracy|ratings?|specificity|by\s+method)\b', page_text + ' ' + caption, re.I))
        chart_type = 'bar_chart' if is_bar else 'line_chart'
        pts_out = [
            {
                'point_index': idx,
                'x_label': f'V{idx + 1}',
                'y_value': v,
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': 0.5,
            }
            for idx, v in enumerate(pct_vals[:24])
        ]
        return {
            'recognition_status': 'reliable',
            'chart_type': chart_type,
            'honesty_message': '',
            'requires_human_review': False,
            'axes': {
                'x_label': '',
                'y_label': 'Percentage (%)' if pct_vals else '',
                'x_unit': '',
                'y_unit': '%' if pct_vals else '',
                'x_ticks': [],
                'y_ticks': int_ticks,
                'y_calibrated': bool(int_ticks or pct_vals),
            },
            'legend': [],
            'subfigures': [],
            'data_series': ([{
                'series_id': 'S1',
                'series_name': 'PDF Vector Text Values',
                'color': '',
                'point_count': len(pts_out),
                'points': pts_out,
            }] if pts_out else []),
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': stat_markers,
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': 0.5,
            'coordinate_mapping_uncertainty': 'Extracted from vector PDF text stream (pypdf); verify visual bar/point alignment.',
            'extracted_text_tokens': tokens[:100],
            'pdf_embedded_images': embedded_count,
        }

    return {
        'recognition_status': 'unreliable',
        'chart_type': 'unreadable_or_low_res',
        'honesty_message': HONESTY_UNRELIABLE_MSG,
        'requires_human_review': True,
        'axes': {},
        'legend': [],
        'subfigures': [],
        'data_series': [],
        'has_error_bars': False,
        'error_bar_overlaps': [],
        'statistical_markers': stat_markers,
        'extracted_text_tokens': tokens[:100],
        'pdf_embedded_images': embedded_count,
        'resolution_note': 'PDF figure contains schematic/non-numeric vector content without parseable chart ticks; manual review required.',
    }


# ---------------------------------------------------------------------------
# Unified Single-Figure Analyzer APIs
# ---------------------------------------------------------------------------
def analyze_figure_bytes(
    raw_bytes: bytes,
    *,
    filename: str = '',
    format_hint: str | None = None,
    caption: str = '',
    label: str | None = None,
    figure_id: str = 'FIG-1',
    figure_number: str = '1',
    subfigure_id: str | None = None,
    source_paper: str | None = None,
    page_number: int | None = None,
    source_path: str = '',
    axis_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run security guardrails + real chart structure recognition + provenance tagging on figure bytes."""
    t0 = time.perf_counter()
    fmt = _detect_format(raw_bytes, filename=filename, format_hint=format_hint)
    sha = _sha256_bytes(raw_bytes)
    mime_type = MIME_BY_FORMAT.get(fmt, 'application/octet-stream')

    # Pre-extract PDF text for prompt-injection scanning if PDF & under size cap
    pdf_extra_text = ''
    if fmt == 'pdf' and HAS_PYPDF and len(raw_bytes) <= MAX_IMAGE_BYTES:
        try:
            r = pypdf.PdfReader(io.BytesIO(raw_bytes))
            if r.pages:
                pdf_extra_text = _norm_ws(r.pages[0].extract_text() or '')[:4000]
        except Exception:
            pdf_extra_text = ''

    sec = check_image_security_guardrails(
        raw_bytes,
        fmt=fmt,
        filename=filename or source_path,
        caption=caption,
        extra_text=pdf_extra_text,
    )
    security_flags = sec['security_flags']
    pi_scan = sec['prompt_injection_scan']
    width = sec['width']
    height = sec['height']

    preview_url = _make_safe_preview_data_url(
        raw_bytes,
        fmt=fmt,
        security_flags=security_flags,
        svg_check=sec.get('svg_check'),
    )

    if sec['blocked']:
        analysis = {
            'recognition_status': 'blocked_security',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': None,
            'coordinate_mapping_uncertainty': 'Blocked by Section 12 security/resource guardrail before pixel/XML decoding.',
        }
    elif fmt == 'svg':
        sanitized = (sec.get('svg_check') or {}).get('sanitized_svg') or ''
        analysis = _analyze_svg_vector(sanitized, width=width, height=height)
    elif fmt == 'pdf':
        analysis = _analyze_pdf_figure(raw_bytes, caption=caption, axis_hints=axis_hints)
    elif fmt in ('png', 'jpeg', 'tiff', 'gif', 'webp', 'bmp'):
        analysis = _analyze_raster_cv(raw_bytes, width=width, height=height, caption=caption, axis_hints=axis_hints)
    else:
        analysis = {
            'recognition_status': 'unreliable',
            'chart_type': 'unreadable_or_low_res',
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'requires_human_review': True,
            'axes': {},
            'legend': [],
            'subfigures': [],
            'data_series': [],
            'has_error_bars': False,
            'error_bar_overlaps': [],
            'statistical_markers': [],
        }

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        'schema': SCHEMA,
        'figure_id': figure_id,
        'source_paper': source_paper or '',
        'page_number': page_number,
        'figure_number': str(figure_number),
        'subfigure_id': subfigure_id,
        'label': label,
        'source_path': source_path or filename,
        'sha256': sha,
        'size_bytes': len(raw_bytes),
        'format': fmt,
        'width': width,
        'height': height,
        'caption': _norm_ws(caption),
        'mime_type': mime_type,
        'preview_data_url': preview_url,
        'security_flags': security_flags,
        'prompt_injection_scan': pi_scan,
        'analysis_latency_ms': elapsed_ms,
        **analysis,
    }


def analyze_figure_file(
    file_path: str | Path,
    *,
    caption: str = '',
    label: str | None = None,
    figure_id: str | None = None,
    figure_number: str = '1',
    subfigure_id: str | None = None,
    source_paper: str | None = None,
    axis_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = Path(file_path)
    raw_bytes = path.read_bytes()
    fid = figure_id or f'FIG-{figure_number}{subfigure_id or ""}'
    return analyze_figure_bytes(
        raw_bytes,
        filename=path.name,
        caption=caption,
        label=label,
        figure_id=fid,
        figure_number=str(figure_number),
        subfigure_id=subfigure_id,
        source_paper=source_paper or path.parent.name,
        page_number=None,
        source_path=str(path),
        axis_hints=axis_hints,
    )


# ---------------------------------------------------------------------------
# Multi-Format Real Figure Extraction (LaTeX ZIP, PDF, DOCX, Standalone)
# ---------------------------------------------------------------------------
def _safe_zip_member_path(name: str) -> str | None:
    if not name or '\x00' in name or name.startswith(('/', '\\')) or re.match(r'^[A-Za-z]:', name):
        return None
    norm = name.replace('\\', '/')
    parts = PurePosixPath(norm).parts
    if any(p == '..' for p in parts):
        return None
    return norm


def _strip_tex_comments(tex: str) -> str:
    out_lines: list[str] = []
    for ln in tex.splitlines():
        # Strip unescaped % comments
        m = re.search(r'(?<!\\)%', ln)
        out_lines.append(ln[: m.start()] if m else ln)
    return '\n'.join(out_lines)


def _extract_balanced_arg(text: str, start_brace: int) -> tuple[str, int]:
    """Extract content inside balanced {...} starting at start_brace."""
    if start_brace >= len(text) or text[start_brace] != '{':
        return '', start_brace
    depth = 0
    i = start_brace
    while i < len(text):
        ch = text[i]
        if ch == '\\' and i + 1 < len(text):
            i += 2
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return text[start_brace + 1: i], i + 1
        i += 1
    return text[start_brace + 1:], len(text)


def _clean_latex_text(raw: str) -> str:
    s = raw
    # Replace simple formatting commands like \textbf{X}, \emph{X}, \dataset{}
    for _ in range(4):
        s_new = re.sub(r'\\(?:textbf|textit|emph|texttt|textrm|hlc(?:\[[^\]]*\])?|cite[a-zA-Z]*|ref|autoref)\{([^{}]*)\}', r'\1', s)
        if s_new == s:
            break
        s = s_new
    s = re.sub(r'\\[a-zA-Z]+\*?(?:\[[^\]]*\])?', ' ', s)
    s = s.replace('{', '').replace('}', '').replace('~', ' ')
    return _norm_ws(s)


def _resolve_zip_image_member(img_ref: str, member_list: list[str]) -> str | None:
    ref_clean = img_ref.strip().lstrip('./').replace('\\', '/')
    lower_map = {m.lower(): m for m in member_list}
    if ref_clean.lower() in lower_map:
        return lower_map[ref_clean.lower()]
    # Try appending standard image extensions if omitted in \includegraphics
    for ext in ('.png', '.jpg', '.jpeg', '.svg', '.pdf', '.tif', '.tiff'):
        cand = (ref_clean + ext).lower()
        if cand in lower_map:
            return lower_map[cand]
    # Basename fallback when unique
    base = PurePosixPath(ref_clean).name.lower()
    stem = PurePosixPath(ref_clean).stem.lower()
    matches = [
        m for m in member_list
        if m.lower().endswith(IMAGE_EXTENSIONS)
        and (PurePosixPath(m).name.lower() == base or PurePosixPath(m).stem.lower() == stem)
    ]
    if len(matches) == 1:
        return matches[0]
    # Prefer raster/svg over pdf if stem matches multiple formats (e.g. .svg + .pdf)
    if len(matches) > 1:
        for pref in ('.svg', '.png', '.jpg', '.jpeg', '.pdf'):
            for m in matches:
                if m.lower().endswith(pref):
                    return m
    return None


def extract_figures_from_archive(
    archive_path_or_bytes: str | Path | bytes,
    *,
    source_paper: str | None = None,
    max_figures: int = 64,
    include_unbound: bool = True,
) -> dict[str, Any]:
    """Extract and analyze real embedded figures from a LaTeX ZIP archive."""
    if isinstance(archive_path_or_bytes, (bytes, bytearray)):
        zf_input: Any = io.BytesIO(archive_path_or_bytes)
        paper_name = source_paper or 'uploaded_latex_archive.zip'
    else:
        p = Path(archive_path_or_bytes)
        zf_input = p
        paper_name = source_paper or f'{p.parent.name}/{p.name}'

    figures: list[dict[str, Any]] = []
    warnings: list[str] = []
    bound_members: set[str] = set()

    with zipfile.ZipFile(zf_input, 'r') as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            warnings.append(f'ZIP 条目数 ({len(infos)}) 超过安全上限 {MAX_ZIP_ENTRIES}，仅扫描前 {MAX_ZIP_ENTRIES} 项。')
            infos = infos[:MAX_ZIP_ENTRIES]

        safe_members: dict[str, zipfile.ZipInfo] = {}
        total_uncompressed = 0
        for info in infos:
            if info.is_dir():
                continue
            safe_name = _safe_zip_member_path(info.filename)
            if safe_name is None:
                warnings.append(f'已拦截不安全 ZIP 路径遍历成员: {info.filename!r}')
                continue
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_ZIP_TOTAL_BYTES:
                warnings.append('ZIP 解压总大小超过安全上限，停止继续读取。')
                break
            safe_members[safe_name] = info

        member_names = sorted(safe_members.keys())
        tex_members = [m for m in member_names if m.lower().endswith('.tex')]

        # Parse \begin{figure}...\end{figure} across all .tex files
        fig_counter = 0
        for tex_name in tex_members:
            try:
                tex_raw = zf.read(safe_members[tex_name]).decode('utf-8', errors='replace')
            except Exception:
                continue
            tex_clean = _strip_tex_comments(tex_raw)
            for m_fig in re.finditer(r'\\begin\{figure\*?\}(.*?)\\end\{figure\*?\}', tex_clean, re.S):
                block = m_fig.group(1)
                fig_counter += 1
                # Extract main caption & label
                caption_text = ''
                m_cap = re.search(r'\\caption(?:\[[^\]]*\])?\s*\{', block)
                if m_cap:
                    cap_raw, _ = _extract_balanced_arg(block, m_cap.end() - 1)
                    caption_text = _clean_latex_text(cap_raw)
                m_lbl = re.search(r'\\label\{([^}]+)\}', block)
                fig_label = m_lbl.group(1).strip() if m_lbl else None

                # Find all \includegraphics inside the figure block (including subfigures)
                inc_matches = list(re.finditer(r'\\includegraphics(?:\[[^\]]*\])?\s*\{([^}]+)\}', block))
                sub_captions = [
                    _clean_latex_text(_extract_balanced_arg(block, ms.end() - 1)[0])
                    for ms in re.finditer(r'\\(?:subcaption|subfigure(?:\[[^\]]*\])?)\s*\{', block)
                ]

                for sub_idx, inc in enumerate(inc_matches):
                    if len(figures) >= max_figures:
                        break
                    img_ref = inc.group(1).strip()
                    resolved = _resolve_zip_image_member(img_ref, member_names)
                    if resolved is None:
                        continue
                    bound_members.add(resolved)
                    sub_id = chr(ord('a') + sub_idx) if len(inc_matches) > 1 else None
                    eff_caption = caption_text
                    if sub_idx < len(sub_captions) and sub_captions[sub_idx]:
                        eff_caption = f'{caption_text} ({sub_id}) {sub_captions[sub_idx]}'.strip()

                    img_bytes = zf.read(safe_members[resolved])
                    fid = f'FIG-{fig_counter}{sub_id or ""}'
                    rec = analyze_figure_bytes(
                        img_bytes,
                        filename=PurePosixPath(resolved).name,
                        caption=eff_caption,
                        label=fig_label,
                        figure_id=fid,
                        figure_number=str(fig_counter),
                        subfigure_id=sub_id,
                        source_paper=paper_name,
                        page_number=None,
                        source_path=resolved,
                    )
                    rec['tex_source'] = tex_name
                    rec['bound_in_tex'] = True
                    figures.append(rec)

        # Also include unbound image files inside the archive (e.g. included via \input{...} macros)
        if include_unbound:
            for m_name in member_names:
                if len(figures) >= max_figures:
                    break
                if m_name in bound_members or not m_name.lower().endswith(IMAGE_EXTENSIONS):
                    continue
                if m_name.lower().endswith('.pdf'):
                    # Only include PDFs located under figure/img directories to avoid compiled manuscript PDFs
                    low_parts = [p.lower() for p in PurePosixPath(m_name).parts[:-1]]
                    if not any(any(k in part for k in ('fig', 'img', 'image', 'plot', 'chart')) for part in low_parts):
                        continue
                fig_counter += 1
                img_bytes = zf.read(safe_members[m_name])
                rec = analyze_figure_bytes(
                    img_bytes,
                    filename=PurePosixPath(m_name).name,
                    caption='',
                    label=None,
                    figure_id=f'FIG-{fig_counter}',
                    figure_number=str(fig_counter),
                    subfigure_id=None,
                    source_paper=paper_name,
                    page_number=None,
                    source_path=m_name,
                )
                rec['bound_in_tex'] = False
                figures.append(rec)

    return {
        'schema': SCHEMA,
        'source_type': 'latex_zip',
        'source_paper': paper_name,
        'figure_count': len(figures),
        'figures': figures,
        'warnings': warnings,
    }


def extract_figures_from_pdf(
    pdf_path_or_bytes: str | Path | bytes,
    *,
    source_paper: str | None = None,
    max_figures: int = 64,
) -> dict[str, Any]:
    """Extract real embedded images from a PDF with page numbers and nearby captions via `pypdf`."""
    if not HAS_PYPDF:
        return {
            'schema': SCHEMA,
            'source_type': 'pdf',
            'source_paper': source_paper or '',
            'figure_count': 0,
            'figures': [],
            'warnings': ['pypdf 未安装，无法提取 PDF 内嵌图片。'],
        }

    if isinstance(pdf_path_or_bytes, (bytes, bytearray)):
        stream: Any = io.BytesIO(pdf_path_or_bytes)
        paper_name = source_paper or 'uploaded.pdf'
    else:
        p = Path(pdf_path_or_bytes)
        stream = io.BytesIO(p.read_bytes())
        paper_name = source_paper or p.name

    reader = pypdf.PdfReader(stream)
    figures: list[dict[str, Any]] = []
    warnings: list[str] = []
    fig_idx = 0

    for page_no, page in enumerate(reader.pages, 1):
        page_text = _norm_ws(page.extract_text() or '')
        page_captions = [
            _norm_ws(m.group(0))
            for m in re.finditer(r'(?:Figures?|Figs?\.|图)\s*\d+\s*[:\.\uFF1A]?[^.\n]{4,220}', page_text, re.I)
        ]
        try:
            page_images = list(page.images)
        except Exception as exc:
            warnings.append(f'第 {page_no} 页图片提取失败: {exc}')
            continue

        for img_i, im_obj in enumerate(page_images):
            if len(figures) >= max_figures:
                break
            fig_idx += 1
            raw_b = bytes(im_obj.data)
            im_name = str(getattr(im_obj, 'name', '') or f'page{page_no}_img{img_i + 1}')
            cap = page_captions[img_i] if img_i < len(page_captions) else (page_captions[0] if page_captions else '')
            m_fnum = _CAPTION_FIG_NUM_RE.match(cap)
            fnum = m_fnum.group(1) if m_fnum else str(fig_idx)
            rec = analyze_figure_bytes(
                raw_b,
                filename=im_name,
                caption=cap,
                figure_id=f'FIG-{fnum}' if fnum == str(fig_idx) else f'FIG-{fig_idx}',
                figure_number=fnum,
                source_paper=paper_name,
                page_number=page_no,
                source_path=f'page:{page_no}/{im_name}',
            )
            figures.append(rec)

    return {
        'schema': SCHEMA,
        'source_type': 'pdf',
        'source_paper': paper_name,
        'page_count': len(reader.pages),
        'figure_count': len(figures),
        'figures': figures,
        'warnings': warnings,
    }


def extract_figures_from_docx(
    docx_path_or_bytes: str | Path | bytes,
    *,
    source_paper: str | None = None,
    max_figures: int = 64,
) -> dict[str, Any]:
    """Extract embedded figures from DOCX `word/media/*` with `word/document.xml` caption binding (stdlib only!)."""
    if isinstance(docx_path_or_bytes, (bytes, bytearray)):
        zf_input: Any = io.BytesIO(docx_path_or_bytes)
        paper_name = source_paper or 'uploaded.docx'
    else:
        p = Path(docx_path_or_bytes)
        zf_input = p
        paper_name = source_paper or p.name

    figures: list[dict[str, Any]] = []
    warnings: list[str] = []

    with zipfile.ZipFile(zf_input, 'r') as zf:
        names = zf.namelist()
        # 1. Map rId -> media target from word/_rels/document.xml.rels
        rid_to_media: dict[str, str] = {}
        if 'word/_rels/document.xml.rels' in names:
            try:
                rels_root = ET.fromstring(zf.read('word/_rels/document.xml.rels'))
                for rel in rels_root:
                    rid = rel.attrib.get('Id') or ''
                    tgt = (rel.attrib.get('Target') or '').lstrip('/')
                    if rid and tgt:
                        full_tgt = tgt if tgt.startswith('word/') else f'word/{tgt}'
                        rid_to_media[rid] = full_tgt
            except Exception as exc:
                warnings.append(f'DOCX rels 解析告警: {exc}')

        # 2. Walk paragraphs in word/document.xml to link drawing r:embed to adjacent captions
        media_captions: dict[str, str] = {}
        ordered_media: list[str] = []
        if 'word/document.xml' in names:
            try:
                doc_root = ET.fromstring(zf.read('word/document.xml'))
                paras: list[tuple[str, list[str], str]] = []  # (para_text, [media_paths], alt_descr)
                for p_el in doc_root.iter():
                    if not p_el.tag.endswith('}p'):
                        continue
                    p_txt = _norm_ws(''.join(t.text or '' for t in p_el.iter() if t.tag.endswith('}t')))
                    p_media: list[str] = []
                    alt_desc = ''
                    for el in p_el.iter():
                        if el.tag.endswith('}blip'):
                            for k, v in el.attrib.items():
                                if k.endswith('}embed') or k == 'embed':
                                    mp = rid_to_media.get(v)
                                    if mp:
                                        p_media.append(mp)
                        elif el.tag.endswith('}docPr'):
                            alt_desc = _norm_ws(el.attrib.get('descr') or el.attrib.get('title') or '')
                    paras.append((p_txt, p_media, alt_desc))

                for idx_p, (p_txt, p_media, alt_desc) in enumerate(paras):
                    for mp in p_media:
                        if mp not in ordered_media:
                            ordered_media.append(mp)
                        cap = ''
                        # Check current paragraph, next paragraph, then previous paragraph for Figure caption
                        for cand_idx in (idx_p, idx_p + 1, idx_p - 1):
                            if 0 <= cand_idx < len(paras):
                                ctxt = paras[cand_idx][0]
                                if ctxt and _CAPTION_FIG_NUM_RE.match(ctxt):
                                    cap = ctxt
                                    break
                        if not cap and idx_p + 1 < len(paras) and paras[idx_p + 1][0]:
                            cap = paras[idx_p + 1][0]
                        if not cap and alt_desc:
                            cap = alt_desc
                        if cap:
                            media_captions[mp] = cap
            except Exception as exc:
                warnings.append(f'DOCX document.xml 解析告警: {exc}')

        # Include any remaining word/media/* files
        for n in sorted(names):
            if n.startswith('word/media/') and n not in ordered_media and n.lower().endswith(IMAGE_EXTENSIONS):
                ordered_media.append(n)

        for idx_m, media_path in enumerate(ordered_media[:max_figures], 1):
            if media_path not in names:
                continue
            raw_b = zf.read(media_path)
            cap = media_captions.get(media_path, '')
            m_fnum = _CAPTION_FIG_NUM_RE.match(cap)
            fnum = m_fnum.group(1) if m_fnum else str(idx_m)
            rec = analyze_figure_bytes(
                raw_b,
                filename=PurePosixPath(media_path).name,
                caption=cap,
                figure_id=f'FIG-{fnum}' if fnum == str(idx_m) else f'FIG-{idx_m}',
                figure_number=fnum,
                source_paper=paper_name,
                page_number=None,
                source_path=media_path,
            )
            figures.append(rec)

    return {
        'schema': SCHEMA,
        'source_type': 'docx',
        'source_paper': paper_name,
        'figure_count': len(figures),
        'figures': figures,
        'warnings': warnings,
    }


def extract_figure_from_standalone(
    data_or_path: str | Path | bytes,
    *,
    filename: str = '',
    caption: str = '',
    figure_number: str = '1',
    subfigure_id: str | None = None,
    source_paper: str | None = None,
    axis_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract and analyze a standalone image file, raw bytes, or base64/data-URL payload."""
    source_path = filename
    fmt_hint: str | None = None
    if isinstance(data_or_path, (bytes, bytearray)):
        raw_bytes = bytes(data_or_path)
    elif isinstance(data_or_path, Path) or (isinstance(data_or_path, str) and not data_or_path.startswith('data:') and len(data_or_path) < 300 and Path(data_or_path).is_file()):
        p = Path(data_or_path)
        raw_bytes = p.read_bytes()
        filename = filename or p.name
        source_path = str(p)
    elif isinstance(data_or_path, str):
        s = data_or_path.strip()
        if s.startswith('data:'):
            header, b64 = s.split(',', 1) if ',' in s else ('', s)
            m_mime = re.search(r'data:image/([a-z0-9+.-]+)', header, re.I)
            if m_mime:
                sub_m = m_mime.group(1).lower()
                fmt_hint = 'svg' if 'svg' in sub_m else sub_m
            raw_bytes = base64.b64decode(b64)
        elif '<svg' in s.lower():
            raw_bytes = s.encode('utf-8')
            fmt_hint = 'svg'
        else:
            raw_bytes = base64.b64decode(s)
    else:
        raise ValueError('Unsupported standalone figure input type.')

    fig = analyze_figure_bytes(
        raw_bytes,
        filename=filename or f'standalone.{fmt_hint or "png"}',
        format_hint=fmt_hint,
        caption=caption,
        figure_id=f'FIG-{figure_number}{subfigure_id or ""}',
        figure_number=str(figure_number),
        subfigure_id=subfigure_id,
        source_paper=source_paper or '',
        source_path=source_path or filename,
        axis_hints=axis_hints,
    )
    return {
        'schema': SCHEMA,
        'source_type': 'standalone',
        'source_paper': source_paper or '',
        'figure_count': 1,
        'figures': [fig],
        'warnings': list(fig.get('security_flags', {}).get('warnings') or []),
    }


def extract_figures_from_source(
    source: str | Path | bytes | dict[str, Any],
    *,
    filename: str = '',
    source_paper: str | None = None,
    base_dir: str | Path | None = None,
    max_figures: int = 64,
) -> dict[str, Any]:
    """Unified multi-format figure extractor supporting LaTeX ZIP, PDF, DOCX, standalone images, and document dicts."""
    if isinstance(source, dict):
        return extract_figures_from_document(source, source_paper=source_paper, base_dir=base_dir, max_figures=max_figures)

    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
        ext = Path(filename).suffix.lower()
        if ext == '.zip' or raw[:4] == b'PK\x03\x04':
            # Distinguish DOCX from LaTeX ZIP
            if ext == '.docx':
                return extract_figures_from_docx(raw, source_paper=source_paper, max_figures=max_figures)
            try:
                with zipfile.ZipFile(io.BytesIO(raw), 'r') as zf:
                    if 'word/document.xml' in zf.namelist():
                        return extract_figures_from_docx(raw, source_paper=source_paper, max_figures=max_figures)
            except Exception:
                pass
            return extract_figures_from_archive(raw, source_paper=source_paper, max_figures=max_figures)
        if ext == '.pdf' or raw[:5] == b'%PDF-':
            return extract_figures_from_pdf(raw, source_paper=source_paper, max_figures=max_figures)
        return extract_figure_from_standalone(raw, filename=filename, source_paper=source_paper)

    # Path or string
    s = str(source)
    if s.startswith('data:') or '<svg' in s[:400].lower():
        return extract_figure_from_standalone(s, filename=filename, source_paper=source_paper)

    p = Path(s)
    if not p.is_file() and base_dir is not None:
        p2 = Path(base_dir) / s
        if p2.is_file():
            p = p2
    if not p.is_file():
        raise FileNotFoundError(f'Figure source not found: {source}')

    ext = p.suffix.lower()
    if ext == '.zip':
        return extract_figures_from_archive(p, source_paper=source_paper, max_figures=max_figures)
    if ext == '.docx':
        return extract_figures_from_docx(p, source_paper=source_paper, max_figures=max_figures)
    if ext == '.pdf':
        return extract_figures_from_pdf(p, source_paper=source_paper, max_figures=max_figures)
    return extract_figure_from_standalone(p, filename=p.name, source_paper=source_paper)


def extract_figures_from_document(
    document: dict[str, Any],
    *,
    source_paper: str | None = None,
    archive_path: str | Path | None = None,
    base_dir: str | Path | None = None,
    max_figures: int = 64,
) -> dict[str, Any]:
    """Extract and analyze figures attached to or referenced by a LunHeng manuscript document dict."""
    manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    paper_name = source_paper or str(manuscript.get('title') or document.get('title') or 'manuscript')

    if archive_path is not None:
        return extract_figures_from_source(archive_path, source_paper=paper_name, base_dir=base_dir, max_figures=max_figures)

    doc_archive = document.get('archive_path') or document.get('source_archive')
    if isinstance(doc_archive, str) and doc_archive.strip():
        return extract_figures_from_source(doc_archive, source_paper=paper_name, base_dir=base_dir, max_figures=max_figures)

    figures_out: list[dict[str, Any]] = []
    warnings: list[str] = []
    raw_fig_list = document.get('figures') if isinstance(document.get('figures'), list) else manuscript.get('figures')
    if isinstance(raw_fig_list, list):
        for idx, spec in enumerate(raw_fig_list[:max_figures], 1):
            if not isinstance(spec, dict):
                continue
            fnum = str(spec.get('figure_number') or idx)
            fid = str(spec.get('figure_id') or f'FIG-{fnum}{spec.get("subfigure_id") or ""}')
            cap = str(spec.get('caption') or '')
            hints = spec.get('axis_hints') if isinstance(spec.get('axis_hints'), dict) else None
            sub_id = spec.get('subfigure_id')

            if 'bytes' in spec and isinstance(spec['bytes'], (bytes, bytearray)):
                rec = analyze_figure_bytes(
                    bytes(spec['bytes']),
                    filename=str(spec.get('filename') or f'fig_{idx}.png'),
                    caption=cap,
                    label=spec.get('label'),
                    figure_id=fid,
                    figure_number=fnum,
                    subfigure_id=sub_id,
                    source_paper=paper_name,
                    page_number=spec.get('page_number'),
                    source_path=str(spec.get('source_path') or spec.get('filename') or ''),
                    axis_hints=hints,
                )
                figures_out.append(rec)
            elif isinstance(spec.get('base64'), str) or isinstance(spec.get('data_url'), str):
                payload = str(spec.get('data_url') or spec.get('base64'))
                res_s = extract_figure_from_standalone(
                    payload,
                    filename=str(spec.get('filename') or f'fig_{idx}.png'),
                    caption=cap,
                    figure_number=fnum,
                    subfigure_id=sub_id,
                    source_paper=paper_name,
                    axis_hints=hints,
                )
                if res_s['figures']:
                    rec = res_s['figures'][0]
                    rec['figure_id'] = fid
                    figures_out.append(rec)
            elif isinstance(spec.get('path') or spec.get('file_path'), str):
                fpath = Path(str(spec.get('path') or spec.get('file_path')))
                if not fpath.is_file() and base_dir is not None:
                    fpath = Path(base_dir) / fpath
                if not fpath.is_file():
                    fpath_demo = DEMO_ROOT / str(spec.get('path') or spec.get('file_path'))
                    if fpath_demo.is_file():
                        fpath = fpath_demo
                if fpath.is_file():
                    rec = analyze_figure_file(
                        fpath,
                        caption=cap,
                        label=spec.get('label'),
                        figure_id=fid,
                        figure_number=fnum,
                        subfigure_id=sub_id,
                        source_paper=paper_name,
                        axis_hints=hints,
                    )
                    figures_out.append(rec)
                else:
                    warnings.append(f'图表路径不存在: {spec.get("path") or spec.get("file_path")}')
            elif spec.get('schema') == SCHEMA:
                figures_out.append(spec)

    return {
        'schema': SCHEMA,
        'source_type': 'document',
        'source_paper': paper_name,
        'figure_count': len(figures_out),
        'figures': figures_out,
        'warnings': warnings,
    }


# ---------------------------------------------------------------------------
# Figure-to-Claim & Figure-to-Table Consistency Checker
# ---------------------------------------------------------------------------
def _extract_paragraphs(document: dict[str, Any]) -> list[dict[str, Any]]:
    ms = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else document
    raw = ms.get('paragraphs') if isinstance(ms.get('paragraphs'), list) else []
    out: list[dict[str, Any]] = []
    for idx, p in enumerate(raw, 1):
        if isinstance(p, dict) and p.get('text'):
            out.append({
                'id': str(p.get('id') or f'P{idx}'),
                'kind': str(p.get('kind') or 'prose'),
                'text': str(p.get('text') or ''),
                'table': p.get('table'),
            })
        elif isinstance(p, str) and p.strip():
            out.append({'id': f'P{idx}', 'kind': 'prose', 'text': p.strip(), 'table': None})
    return out


def _extract_tables_from_document(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract normalized table rows from document['tables'] or markdown/structured table paragraphs."""
    tables: list[dict[str, Any]] = []
    ms = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else document

    for idx_t, t in enumerate(list(document.get('tables') or []) + list(ms.get('tables') or []), 1):
        if not isinstance(t, dict):
            continue
        tid = str(t.get('id') or f'T{idx_t}')
        headers = [str(h) for h in (t.get('headers') or [])]
        rows = [[str(c) for c in r] for r in (t.get('rows') or []) if isinstance(r, list)]
        if headers and rows:
            tables.append({'table_id': tid, 'caption': str(t.get('caption') or ''), 'headers': headers, 'rows': rows, 'paragraph_id': t.get('paragraph_id')})
        elif rows and len(rows) >= 2:
            tables.append({'table_id': tid, 'caption': str(t.get('caption') or ''), 'headers': rows[0], 'rows': rows[1:], 'paragraph_id': t.get('paragraph_id')})

    for p in _extract_paragraphs(document):
        txt = p['text']
        if p['kind'] == 'table' or ('|' in txt and txt.count('|') >= 4):
            lines = [ln.strip() for ln in txt.splitlines() if '|' in ln]
            parsed_rows: list[list[str]] = []
            for ln in lines:
                cells = [c.strip() for c in ln.strip('|').split('|')]
                # Skip markdown separator rows like |---|---|
                if cells and all(re.fullmatch(r'[:\-\s]+', c) for c in cells):
                    continue
                if cells:
                    parsed_rows.append(cells)
            if len(parsed_rows) >= 2:
                tables.append({
                    'table_id': p['id'],
                    'caption': txt.splitlines()[0] if not txt.splitlines()[0].strip().startswith('|') else '',
                    'headers': parsed_rows[0],
                    'rows': parsed_rows[1:],
                    'paragraph_id': p['id'],
                })
    return tables


def _flatten_figure_points(fig_or_panel: dict[str, Any]) -> list[dict[str, Any]]:
    pts: list[dict[str, Any]] = []
    for ds in fig_or_panel.get('data_series') or []:
        sname = str(ds.get('series_name') or '')
        for pt in ds.get('points') or []:
            if pt.get('y_value') is None:
                continue
            pts.append({
                'series_name': sname,
                'x_label': str(pt.get('x_label') or ''),
                'y_value': float(pt['y_value']),
                'normalized_y': pt.get('normalized_y'),
                'error_plus': pt.get('error_plus'),
                'error_minus': pt.get('error_minus', pt.get('error_plus')),
                'estimation_error_bound': pt.get('estimation_error_bound') or fig_or_panel.get('estimation_error_bound') or 1.5,
                'subfigure_id': ds.get('subfigure_id') or fig_or_panel.get('subfigure_id'),
            })
    return pts


def _extract_claimed_numbers(text: str) -> list[dict[str, Any]]:
    """Extract numeric quantities from a claim sentence with exact char offsets in `text`."""
    cleaned = _FIG_REF_RE.sub(lambda m: ' ' * len(m.group(0)), text)
    cleaned = re.sub(r'\b(?:Table|Tab\.)\s*\d+', lambda m: ' ' * len(m.group(0)), cleaned, flags=re.I)
    cleaned = re.sub(r'\bp\s*[<≤=>≥]\s*0?\.\d+', lambda m: ' ' * len(m.group(0)), cleaned, flags=re.I)
    out: list[dict[str, Any]] = []
    for m in re.finditer(r'(?<![A-Za-z0-9_.-])(\d+(?:\.\d+)?)\s*(%|％|ms|s\b)?', cleaned):
        val = float(m.group(1))
        # Skip likely publication years unless followed by a unit
        if not m.group(2) and 1980 <= val <= 2035 and val == int(val):
            continue
        unit = (m.group(2) or '').replace('％', '%').strip()
        out.append({'value': val, 'unit': unit, 'start': m.start(), 'end': m.end(), 'raw': m.group(0).strip()})
    return out


def _match_points_mentioned_in_text(text: str, pts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    low = text.lower()
    matched: list[dict[str, Any]] = []
    for p in pts:
        xl = p['x_label'].lower().strip()
        sl = p['series_name'].lower().strip()
        xl_hit = bool(xl and len(xl) >= 2 and xl in low)
        sl_hit = bool(sl and len(sl) >= 2 and sl not in ('primary', 'bars', 'series 1', 'series 2') and sl in low)
        if xl_hit or sl_hit:
            score = (2 if xl_hit else 0) + (2 if sl_hit else 0)
            matched.append({**p, '_match_score': score, '_xl_hit': xl_hit, '_sl_hit': sl_hit})
    # Keep best-matching specificity if both x_label and series_name matched on subset
    if any(m['_xl_hit'] and m['_sl_hit'] for m in matched):
        matched = [m for m in matched if m['_xl_hit'] and m['_sl_hit']]
    return matched


def _evaluate_single_claim_against_figure(
    *,
    claim_text: str,
    paragraph_id: str,
    claim_id: str,
    figure: dict[str, Any],
    requested_subfigure: str | None = None,
    check_index: int = 1,
) -> dict[str, Any]:
    fig_loc = {
        'figure_id': figure.get('figure_id'),
        'figure_number': figure.get('figure_number'),
        'subfigure_id': requested_subfigure or figure.get('subfigure_id'),
        'source_path': figure.get('source_path'),
        'page_number': figure.get('page_number'),
    }
    claim_loc = {
        'claim_id': claim_id,
        'paragraph_id': paragraph_id,
        'quote': _truncate(claim_text, 220),
    }

    # 1. Resolve target panel if multi_panel and subfigure was specified
    target = figure
    if figure.get('chart_type') == 'multi_panel' and requested_subfigure:
        req = requested_subfigure.lower().strip('()')
        found_panel = next(
            (sf for sf in (figure.get('subfigures') or []) if str(sf.get('subfigure_id') or '').lower() == req),
            None,
        )
        if found_panel is not None:
            target = found_panel
            fig_loc['panel_chart_type'] = found_panel.get('chart_type')

    # 2. Unreliable / security-blocked figure gate
    if target.get('recognition_status') != 'reliable' or figure.get('security_flags', {}).get('svg_unsafe_blocked'):
        return {
            'check_id': f'FC-{check_index:03d}',
            'verdict': 'unreliably_recognized',
            'verdict_label_zh': VERDICT_LABELS_ZH['unreliably_recognized'],
            'honesty_message': HONESTY_UNRELIABLE_MSG,
            'evidence_basis': (
                f"图表 {figure.get('figure_id')}（{figure.get('chart_type')}）识别状态为 "
                f"{target.get('recognition_status')}，{HONESTY_UNRELIABLE_MSG}"
            ),
            'claim_locator': claim_loc,
            'figure_locator': fig_loc,
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': None,
            'requires_human_review': True,
        }

    pts = _flatten_figure_points(target)
    stat_markers = list(target.get('statistical_markers') or figure.get('statistical_markers') or [])
    overlaps = list(target.get('error_bar_overlaps') or figure.get('error_bar_overlaps') or [])
    est_bound = float(target.get('estimation_error_bound') or figure.get('estimation_error_bound') or 1.5)
    axes = target.get('axes') or {}

    if not pts:
        return {
            'check_id': f'FC-{check_index:03d}',
            'verdict': 'insufficient_figure_info',
            'verdict_label_zh': VERDICT_LABELS_ZH['insufficient_figure_info'],
            'evidence_basis': f"图表 {figure.get('figure_id')} 未提取到可用于核验的数据系列点。",
            'claim_locator': claim_loc,
            'figure_locator': fig_loc,
            'value_provenance': 'image_estimated_value',
            'estimation_error_bound': est_bound,
            'requires_human_review': True,
        }

    low = claim_text.lower()
    claimed_nums = _extract_claimed_numbers(claim_text)
    claimed_stat = _extract_stat_markers_from_text(claim_text)
    claims_significant = bool(
        re.search(r'(?<!non-)(?<!non )(?<!not )(?<!in)\bstatistically\s+significant(?:ly)?\b|(?<!non-)(?<!not )\bsignificantly\b|(?<![不无])显著', low)
    ) or any(m['significance'] == 'significant' for m in claimed_stat)
    claims_not_significant = bool(
        re.search(r'\b(?:not\s+(?:statistically\s+)?significant|non[- ]?significant|insignificant|no\s+significant\s+difference)\b|不显著|无显著差异', low)
    ) or any(m['significance'] == 'not_significant' for m in claimed_stat)

    conflicts: list[str] = []
    confirmations: list[str] = []
    partial_notes: list[str] = []

    # 3. Numerical value verification (respecting estimation_error_bound!)
    matched_pts = _match_points_mentioned_in_text(claim_text, pts)
    if claimed_nums and axes.get('y_calibrated', True):
        candidate_pool = matched_pts if matched_pts else pts
        # Match each claimed number near its closest entity mention or overall candidate pool
        for cn in claimed_nums:
            cval = cn['value']
            # Skip x-axis batch sizes / sample counts if clearly matching an x_tick!
            x_tick_vals = {_parse_float_token(str(t)) for t in (axes.get('x_ticks') or [])}
            if not cn['unit'] and cval in x_tick_vals:
                continue
            # Also check if cval matches a Pearson r claim
            if target.get('pearson_r') is not None and re.search(rf'\br\s*=\s*{re.escape(cn["raw"])}', low):
                r_fig = float(target['pearson_r'])
                if abs(cval - r_fig) <= 0.12:
                    confirmations.append(f'散点相关系数主张 r={cval} 与图像估算值 r≈{r_fig} 一致')
                else:
                    conflicts.append(f'散点相关系数主张 r={cval} 与图像估算值 r≈{r_fig} 冲突（差值 {abs(cval - r_fig):.2f}）')
                continue

            # If multiple points matched, bind to the point(s) whose label appears most recently before this number
            local_pool = candidate_pool
            if len(candidate_pool) > 1:
                prefix = claim_text[max(0, cn['start'] - 80): cn['start']].lower()
                scored_near: list[tuple[int, dict[str, Any]]] = []
                for p in candidate_pool:
                    xl = p['x_label'].lower().strip()
                    sl = p['series_name'].lower().strip()
                    pos_x = prefix.rfind(xl) if (xl and len(xl) >= 2) else -1
                    pos_s = prefix.rfind(sl) if (sl and len(sl) >= 2 and sl not in ('primary', 'bars', 'series 1', 'series 2')) else -1
                    best_pos = max(pos_x, pos_s)
                    if best_pos >= 0:
                        scored_near.append((best_pos, p))
                if scored_near:
                    max_pos = max(pos for pos, _ in scored_near)
                    local_pool = [p for pos, p in scored_near if pos >= max_pos - 2]

            best_pt = min(local_pool, key=lambda p: abs(p['y_value'] - cval))
            tol = max(float(best_pt['estimation_error_bound']), abs(best_pt['y_value']) * 0.035, 1.8)
            diff = abs(best_pt['y_value'] - cval)
            lbl = f"{best_pt['x_label']}/{best_pt['series_name']}".strip('/')
            if diff <= tol:
                confirmations.append(
                    f"数值主张 {cn['raw']} 与图估算值 {best_pt['y_value']}（{lbl}，image_estimated_value，容限 ±{round(tol, 2)}）一致"
                )
            else:
                conflicts.append(
                    f"数值主张 {cn['raw']} 与图估算值 {best_pt['y_value']}（{lbl}，image_estimated_value）相差 {round(diff, 2)}，超出估算容限 ±{round(tol, 2)}"
                )

    # 4. Directional comparison check ("A outperforms/higher/lower than B" or "A > B")
    dir_higher = bool(re.search(r'\b(?:higher|outperforms?|exceeds?|surpasses?|greater|superior|improves?\s+over|increases?)\b|高于|优于|超过|提升|上升', low))
    dir_lower = bool(re.search(r'\b(?:lower|reduces?|decreases?|faster|smaller|inferior|drops?)\b|低于|下降|减少|更快', low))

    if (dir_higher or dir_lower) and len(pts) >= 2:
        # Try to order mentioned entities by position in claim text: Subject ... verb ... Comparator
        entities: list[tuple[int, str, float]] = []
        # Aggregate mean/max value per distinct x_label or series_name mentioned
        seen_names: set[str] = set()
        for p in pts:
            for nm in (p['x_label'], p['series_name']):
                nml = nm.lower().strip()
                if not nml or len(nml) < 2 or nml in ('primary', 'bars', 'series 1', 'series 2') or nml in seen_names:
                    continue
                pos = low.find(nml)
                if pos != -1:
                    seen_names.add(nml)
                    matching_vals = [q['y_value'] for q in pts if q['x_label'].lower() == nml or q['series_name'].lower() == nml]
                    entities.append((pos, nm, sum(matching_vals) / len(matching_vals)))
        entities.sort(key=lambda e: e[0])

        if len(entities) >= 2:
            subj_name, subj_val = entities[0][1], entities[0][2]
            comp_name, comp_val = entities[1][1], entities[1][2]
            if dir_higher and not dir_lower:
                if subj_val > comp_val + est_bound * 0.25:
                    confirmations.append(f'方向一致：{subj_name}（图估算 {round(subj_val, 2)}）高于 {comp_name}（图估算 {round(comp_val, 2)}）')
                elif subj_val < comp_val - est_bound * 0.5:
                    conflicts.append(f'方向冲突：正文声称 {subj_name} 高于/优于 {comp_name}，但图估算值为 {round(subj_val, 2)} vs {round(comp_val, 2)}')
                else:
                    partial_notes.append(f'{subj_name}（{round(subj_val, 2)}）与 {comp_name}（{round(comp_val, 2)}）差值位于估算误差带内')
            elif dir_lower and not dir_higher:
                if subj_val < comp_val - est_bound * 0.25:
                    confirmations.append(f'方向一致：{subj_name}（图估算 {round(subj_val, 2)}）低于 {comp_name}（图估算 {round(comp_val, 2)}）')
                elif subj_val > comp_val + est_bound * 0.5:
                    conflicts.append(f'方向冲突：正文声称 {subj_name} 低于/快于 {comp_name}，但图估算值为 {round(subj_val, 2)} vs {round(comp_val, 2)}')
                else:
                    partial_notes.append(f'{subj_name}（{round(subj_val, 2)}）与 {comp_name}（{round(comp_val, 2)}）差值位于估算误差带内')
        elif target.get('chart_type') == 'line_chart' and len(pts) >= 3:
            # Monotonic trend check across first series
            s0_pts = [p['y_value'] for p in (target.get('data_series') or [{}])[0].get('points') or [] if p.get('y_value') is not None]
            if len(s0_pts) >= 2:
                delta_trend = s0_pts[-1] - s0_pts[0]
                if dir_higher and delta_trend > est_bound:
                    confirmations.append(f'曲线上升趋势一致（起止图估算值 {s0_pts[0]} -> {s0_pts[-1]}）')
                elif dir_higher and delta_trend < -est_bound:
                    conflicts.append(f'曲线趋势冲突：正文声称上升/提升，但图估算值从 {s0_pts[0]} 降至 {s0_pts[-1]}')
                elif dir_lower and delta_trend < -est_bound:
                    confirmations.append(f'曲线下降趋势一致（起止图估算值 {s0_pts[0]} -> {s0_pts[-1]}）')
                elif dir_lower and delta_trend > est_bound:
                    conflicts.append(f'曲线趋势冲突：正文声称下降，但图估算值从 {s0_pts[0]} 升至 {s0_pts[-1]}')

    # 5. Statistical significance & error-bar overlap verification
    has_sig_marker = any(m.get('significance') == 'significant' for m in stat_markers)
    has_ns_marker = any(m.get('significance') == 'not_significant' for m in stat_markers)
    heavy_overlaps = [ov for ov in overlaps if ov.get('overlaps') and float(ov.get('overlap_ratio') or 0) >= 0.35]

    if claims_significant:
        if has_ns_marker:
            conflicts.append('显著性冲突：正文声称统计显著，但图表标注为 ns / 不显著。')
        elif heavy_overlaps and not has_sig_marker:
            ov0 = heavy_overlaps[0]
            conflicts.append(
                f"误差棒重叠冲突：正文声称显著差异，但 {ov0['item_a']}（{ov0['interval_a']}）与 "
                f"{ov0['item_b']}（{ov0['interval_b']}）误差棒高度重叠（overlap_ratio={ov0['overlap_ratio']}）且无显著性星号。"
            )
        elif has_sig_marker:
            # Also check strict p-value bound mismatch if both claim and figure give p < X
            fig_p_bounds = [m['p_value_bound'] for m in stat_markers if m.get('p_value_bound') is not None and m.get('significance') == 'significant']
            clm_p_bounds = [m['p_value_bound'] for m in claimed_stat if m.get('p_value_bound') is not None and m.get('significance') == 'significant']
            if fig_p_bounds and clm_p_bounds and min(clm_p_bounds) < min(fig_p_bounds) * 0.5:
                conflicts.append(
                    f'显著性阈值冲突：正文声称 p < {min(clm_p_bounds)}，严于图表标注的 p < {min(fig_p_bounds)}。'
                )
            else:
                mk_txt = ', '.join(m['marker_text'] for m in stat_markers if m.get('significance') == 'significant')
                confirmations.append(f'显著性标注一致：图表检出 {mk_txt}')
        else:
            partial_notes.append('正文声称统计显著，但图中未检出明确的星号或 p 值标注，建议人工复核。')

    elif claims_not_significant:
        if has_ns_marker or heavy_overlaps:
            confirmations.append('不显著主张与图表 ns 标注或误差棒重叠一致。')
        elif has_sig_marker:
            conflicts.append('显著性冲突：正文声称无显著差异，但图表存在显著性星号标注。')

    # 6. Synthesize final 5-enum verdict
    if conflicts:
        verdict = 'potential_conflict'
        basis = '；'.join(conflicts + confirmations[:1])
        req_human = True
    elif confirmations and not partial_notes:
        verdict = 'explicitly_consistent'
        basis = '；'.join(confirmations)
        req_human = False
    elif confirmations and partial_notes:
        verdict = 'possibly_consistent'
        basis = '；'.join(confirmations + partial_notes)
        req_human = True
    elif partial_notes:
        verdict = 'possibly_consistent'
        basis = '；'.join(partial_notes)
        req_human = True
    else:
        verdict = 'insufficient_figure_info'
        basis = '该主张引用了图表，但未提供可与当前图像提取结构直接比对的量化数值、方向或显著性要素。'
        req_human = True

    return {
        'check_id': f'FC-{check_index:03d}',
        'verdict': verdict,
        'verdict_label_zh': VERDICT_LABELS_ZH[verdict],
        'evidence_basis': basis,
        'claim_locator': claim_loc,
        'figure_locator': fig_loc,
        'value_provenance': 'image_estimated_value',
        'estimation_error_bound': est_bound,
        'requires_human_review': req_human,
    }


def _cross_check_figures_against_tables(
    figures: list[dict[str, Any]],
    tables: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for tbl in tables:
        headers = [h.strip() for h in tbl['headers']]
        rows = tbl['rows']
        for fig in figures:
            if fig.get('recognition_status') != 'reliable':
                continue
            pts = _flatten_figure_points(fig)
            if not pts:
                continue
            est_bound = float(fig.get('estimation_error_bound') or 1.5)
            for r_idx, row in enumerate(rows):
                if not row:
                    continue
                row_key = row[0].strip().lower()
                if not row_key or len(row_key) < 2:
                    continue
                for c_idx in range(1, min(len(row), len(headers))):
                    col_key = headers[c_idx].strip().lower()
                    cell_val = _parse_float_token(row[c_idx])
                    if cell_val is None:
                        continue
                    # Match figure point where x_label matches row_key (and series_name matches col_key if multi-series)
                    matched_pt = None
                    for p in pts:
                        xl = p['x_label'].strip().lower()
                        sl = p['series_name'].strip().lower()
                        row_ok = bool(xl and (xl == row_key or xl in row_key or row_key in xl))
                        if not row_ok:
                            continue
                        col_ok = (
                            not sl
                            or sl in ('primary', 'bars', 'series 1')
                            or sl == col_key
                            or sl in col_key
                            or col_key in sl
                        )
                        if col_ok:
                            matched_pt = p
                            break
                    if matched_pt is None:
                        continue

                    fig_val = matched_pt['y_value']
                    tol = max(float(matched_pt['estimation_error_bound']), abs(cell_val) * 0.035, 1.8)
                    abs_diff = round(abs(fig_val - cell_val), 3)
                    verdict = 'explicitly_consistent' if abs_diff <= tol else 'potential_conflict'
                    checks.append({
                        'check_id': f'FT-{len(checks) + 1:03d}',
                        'verdict': verdict,
                        'verdict_label_zh': VERDICT_LABELS_ZH[verdict],
                        'figure_locator': {
                            'figure_id': fig.get('figure_id'),
                            'figure_number': fig.get('figure_number'),
                            'x_label': matched_pt['x_label'],
                            'series_name': matched_pt['series_name'],
                        },
                        'table_locator': {
                            'table_id': tbl['table_id'],
                            'paragraph_id': tbl.get('paragraph_id'),
                            'row_index': r_idx,
                            'row_label': row[0].strip(),
                            'column_header': headers[c_idx],
                        },
                        'figure_value': fig_val,
                        'figure_value_provenance': 'image_estimated_value',
                        'table_value': cell_val,
                        'table_value_provenance': 'original_raw_data',
                        'abs_diff': abs_diff,
                        'estimation_error_bound': round(tol, 3),
                        'evidence_basis': (
                            f"图表 {fig.get('figure_id')}（{matched_pt['x_label']} / {matched_pt['series_name']}）"
                            f"图像估算值 {fig_val} vs 表格 {tbl['table_id']}（{row[0]} · {headers[c_idx]}）数值 {cell_val}，"
                            f"差值 {abs_diff}（估算误差容限 ±{round(tol, 2)}）。"
                        ),
                        'requires_human_review': verdict != 'explicitly_consistent',
                    })
    return checks


def analyze_manuscript_figures(
    document: dict[str, Any],
    *,
    figures: list[dict[str, Any]] | None = None,
    archive_path: str | Path | None = None,
    base_dir: str | Path | None = None,
    existing_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """End-to-end multimodal figure extraction, claim-consistency, table cross-check & KG extension."""
    if figures is None:
        extracted = extract_figures_from_document(document, archive_path=archive_path, base_dir=base_dir)
        fig_list = extracted['figures']
        warnings = list(extracted.get('warnings') or [])
    else:
        fig_list = list(figures)
        warnings = []

    paragraphs = _extract_paragraphs(document)
    tables = _extract_tables_from_document(document)

    # Index figures by figure_number & figure_id
    figs_by_num: dict[str, list[dict[str, Any]]] = {}
    for fg in fig_list:
        figs_by_num.setdefault(str(fg.get('figure_number') or '1'), []).append(fg)

    claim_checks: list[dict[str, Any]] = []
    check_counter = 0

    for p in paragraphs:
        if p['kind'] in ('heading', 'table', 'reference'):
            continue
        txt = p['text']
        # Split paragraph into sentences for sharper claim localization
        sentences = [s.strip() for s in re.split(r'(?<=[.!?。！？])\s+', txt) if s.strip()]
        if not sentences:
            sentences = [txt]
        for s_idx, sent in enumerate(sentences, 1):
            refs = list(_FIG_REF_RE.finditer(sent))
            if not refs:
                continue
            seen_pairs: set[tuple[str, str | None]] = set()
            for m in refs:
                fnum = m.group(1) or m.group(4)
                sub = (m.group(2) or m.group(3) or m.group(5) or m.group(6) or m.group(7) or '')
                sub_norm = sub.lower() if sub else None
                if not fnum or (fnum, sub_norm) in seen_pairs:
                    continue
                seen_pairs.add((fnum, sub_norm))
                cands = figs_by_num.get(fnum) or []
                if not cands:
                    continue
                # Pick matching subfigure record if stored separately, else first figure with number fnum
                chosen = cands[0]
                if sub_norm:
                    for c in cands:
                        if str(c.get('subfigure_id') or '').lower() == sub_norm:
                            chosen = c
                            break
                check_counter += 1
                claim_id = f'MC-{p["id"]}-{s_idx}'
                claim_checks.append(
                    _evaluate_single_claim_against_figure(
                        claim_text=sent,
                        paragraph_id=p['id'],
                        claim_id=claim_id,
                        figure=chosen,
                        requested_subfigure=sub_norm,
                        check_index=check_counter,
                    )
                )

    table_checks = _cross_check_figures_against_tables(fig_list, tables)

    verdict_counts = Counter(c['verdict'] for c in claim_checks)
    table_conflicts = [tc for tc in table_checks if tc['verdict'] == 'potential_conflict']
    unreliable_figs = [fg for fg in fig_list if fg.get('recognition_status') != 'reliable']
    security_blocked = [fg for fg in fig_list if fg.get('security_flags', {}).get('svg_unsafe_blocked') or fg.get('security_flags', {}).get('decompression_bomb') or fg.get('security_flags', {}).get('oversized_bytes')]

    result: dict[str, Any] = {
        'schema': SCHEMA,
        'llm_called': False,
        'network_called': False,
        'generated_at': _utc_now(),
        'figures': fig_list,
        'claim_consistency_checks': claim_checks,
        'table_cross_checks': table_checks,
        'summary': {
            'total_figures': len(fig_list),
            'reliable_figures': len(fig_list) - len(unreliable_figs),
            'unreliable_figures': len(unreliable_figs),
            'security_blocked_figures': len(security_blocked),
            'claim_checks_total': len(claim_checks),
            'claim_verdicts': {v: verdict_counts.get(v, 0) for v in CLAIM_CONSISTENCY_VERDICTS},
            'table_cross_checks_total': len(table_checks),
            'table_conflicts_count': len(table_conflicts),
            'requires_human_review_count': sum(1 for c in claim_checks if c.get('requires_human_review')) + len(unreliable_figs) + len(table_conflicts),
        },
        'warnings': warnings,
        'honesty_notice': (
            '所有图像数值均标记为 image_estimated_value 并附带估算误差界（estimation_error_bound），'
            '绝不冒充 original_raw_data；低清模糊图、显微/实拍图或缺失正交坐标轴图像一律标记为'
            f'「{HONESTY_UNRELIABLE_MSG}」，绝不编造坐标轴或数值。'
        ),
    }
    result['graph_extension'] = build_multimodal_graph_extension(result, existing_graph=existing_graph, document=document)
    return result


# ---------------------------------------------------------------------------
# Multimodal Knowledge Graph Extension (6 new types -> merges into V6 12-node KG)
# ---------------------------------------------------------------------------
def build_multimodal_graph_extension(
    figure_analysis: dict[str, Any],
    *,
    existing_graph: dict[str, Any] | None = None,
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build 6-node-type multimodal KG extension linked to V6 claim/table/issue nodes."""
    nodes: list[dict[str, Any]] = []
    node_map: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    edge_keys: set[tuple[str, str, str]] = set()

    existing_ids: set[str] = set()
    if isinstance(existing_graph, dict):
        for n in existing_graph.get('nodes') or []:
            if isinstance(n, dict) and n.get('id'):
                existing_ids.add(str(n['id']))

    def add_node(
        *,
        node_id: str,
        node_type: str,
        label: str,
        summary: str,
        paragraph_id: str | None = None,
        finding_id: str | None = None,
        evidence_gap: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> str:
        assert node_type in MULTIMODAL_GRAPH_NODE_TYPES, f'Invalid multimodal node type: {node_type}'
        if node_id not in node_map:
            nd: dict[str, Any] = {
                'id': node_id,
                'type': node_type,
                'label': _truncate(label, 90),
                'summary': _truncate(summary, 240),
                'paragraph_id': paragraph_id,
                'finding_id': finding_id,
                'section_key': 'results',
                'evidence_gap': bool(evidence_gap),
                'invalidated': False,
            }
            if extra:
                nd.update(extra)
            node_map[node_id] = nd
            nodes.append(nd)
        return node_id

    def add_edge(
        source: str,
        target: str,
        relation: str,
        provenance: str,
        reason: str,
        trace_evidence: dict[str, Any],
        *,
        allow_external_target: bool = False,
    ) -> None:
        if source == target:
            return
        if source not in node_map and source not in existing_ids:
            return
        if not allow_external_target and target not in node_map and target not in existing_ids:
            return
        key = (source, target, relation)
        if key in edge_keys:
            return
        edge_keys.add(key)
        edges.append({
            'id': f'MKE-{len(edges) + 1:03d}',
            'source': source,
            'target': target,
            'relation': relation,
            'provenance': provenance,
            'reason': reason,
            'trace_evidence': trace_evidence,
        })

    def _populate_axes_series_markers(parent_nid: str, container: dict[str, Any], prefix: str) -> None:
        axes = container.get('axes') or {}
        if axes.get('x_label') or axes.get('x_ticks'):
            ax_x = add_node(
                node_id=f'axis:{prefix}:x',
                node_type='axis',
                label=f"X 轴 · {axes.get('x_label') or 'X'}",
                summary=f"unit={axes.get('x_unit') or 'none'}, ticks={axes.get('x_ticks', [])[:8]}",
                extra={'axis_role': 'x', 'unit': axes.get('x_unit') or '', 'ticks': axes.get('x_ticks') or []},
            )
            add_edge(parent_nid, ax_x, 'has_axis', 'structural_link', '包含横坐标轴结构', {'axis': 'x'})
        if axes.get('y_label') or axes.get('y_ticks'):
            ax_y = add_node(
                node_id=f'axis:{prefix}:y',
                node_type='axis',
                label=f"Y 轴 · {axes.get('y_label') or 'Y'}",
                summary=f"unit={axes.get('y_unit') or 'none'}, ticks={axes.get('y_ticks', [])[:8]}",
                extra={'axis_role': 'y', 'unit': axes.get('y_unit') or '', 'ticks': axes.get('y_ticks') or [], 'calibrated': bool(axes.get('y_calibrated'))},
            )
            add_edge(parent_nid, ax_y, 'has_axis', 'structural_link', '包含纵坐标轴结构', {'axis': 'y'})

        for s_idx, ds in enumerate(container.get('data_series') or [], 1):
            # Avoid duplicating parent series that belong to subfigures
            if container.get('chart_type') == 'multi_panel' and ds.get('subfigure_id'):
                continue
            ds_nid = add_node(
                node_id=f'data_series:{prefix}:S{s_idx}',
                node_type='data_series',
                label=f"数据系列 · {ds.get('series_name') or f'S{s_idx}'}",
                summary=f"点数={ds.get('point_count', len(ds.get('points') or []))}, color={ds.get('color') or 'n/a'}",
                extra={'series_name': ds.get('series_name'), 'color': ds.get('color'), 'value_provenance': 'image_estimated_value'},
            )
            add_edge(parent_nid, ds_nid, 'has_data_series', 'structural_link', '包含提取数据系列', {'series_id': ds.get('series_id')})

            for p_idx, pt in enumerate((ds.get('points') or [])[:16], 1):
                dp_nid = add_node(
                    node_id=f'data_point:{prefix}:S{s_idx}:P{p_idx}',
                    node_type='data_point',
                    label=f"{pt.get('x_label') or f'P{p_idx}'} = {pt.get('y_value')}",
                    summary=(
                        f"y={pt.get('y_value')} (image_estimated_value, "
                        f"±{pt.get('estimation_error_bound')}, err={pt.get('error_plus')})"
                    ),
                    extra={
                        'x_label': pt.get('x_label'),
                        'y_value': pt.get('y_value'),
                        'error_plus': pt.get('error_plus'),
                        'error_minus': pt.get('error_minus'),
                        'value_provenance': pt.get('value_provenance', 'image_estimated_value'),
                        'estimation_error_bound': pt.get('estimation_error_bound'),
                    },
                )
                add_edge(ds_nid, dp_nid, 'has_data_point', 'image_estimated_value', '包含坐标反推数据点', {'point_index': p_idx})

        for m_idx, sm in enumerate(container.get('statistical_markers') or [], 1):
            if container.get('chart_type') == 'multi_panel' and sm.get('subfigure_id'):
                continue
            sm_nid = add_node(
                node_id=f'statistical_marker:{prefix}:M{m_idx}',
                node_type='statistical_marker',
                label=f"显著性标注 · {sm.get('marker_text')}",
                summary=f"significance={sm.get('significance')}, p_bound={sm.get('p_value_bound')}",
                extra=dict(sm),
            )
            add_edge(parent_nid, sm_nid, 'has_statistical_marker', 'structural_link', '包含统计显著性标注', {'marker': sm.get('marker_text')})

    fig_nid_by_id: dict[str, str] = {}
    for fg in figure_analysis.get('figures') or []:
        fid = str(fg.get('figure_id') or 'FIG-1')
        unrel = fg.get('recognition_status') != 'reliable'
        fnid = add_node(
            node_id=f'figure:{fid}',
            node_type='figure',
            label=f"图 {fg.get('figure_number') or fid} ({fg.get('chart_type')})",
            summary=fg.get('caption') or fg.get('honesty_message') or fg.get('source_path') or fid,
            evidence_gap=unrel,
            extra={
                'figure_id': fid,
                'figure_number': fg.get('figure_number'),
                'chart_type': fg.get('chart_type'),
                'recognition_status': fg.get('recognition_status'),
                'format': fg.get('format'),
                'value_provenance': 'image_estimated_value',
                'estimation_error_bound': fg.get('estimation_error_bound'),
            },
        )
        fig_nid_by_id[fid] = fnid

        subs = fg.get('subfigures') or []
        if subs:
            for sf in subs:
                sid = str(sf.get('subfigure_id') or 'a')
                sf_nid = add_node(
                    node_id=f'subfigure:{fid}:{sid}',
                    node_type='subfigure',
                    label=f"子图 {fid}({sid}) · {sf.get('chart_type')}",
                    summary=sf.get('title') or f'{fid}({sid})',
                    evidence_gap=sf.get('recognition_status') != 'reliable',
                    extra={'figure_id': fid, 'subfigure_id': sid, 'chart_type': sf.get('chart_type')},
                )
                add_edge(fnid, sf_nid, 'has_subfigure', 'structural_link', f'包含子图 ({sid})', {'subfigure_id': sid})
                _populate_axes_series_markers(sf_nid, sf, f'{fid}:{sid}')
        else:
            _populate_axes_series_markers(fnid, fg, fid)

    # Link figures to external V6 claim, table, and issue IDs
    verdict_to_rel = {
        'explicitly_consistent': 'supports_claim',
        'possibly_consistent': 'possibly_supports_claim',
        'potential_conflict': 'contradicts_claim',
        'insufficient_figure_info': 'insufficient_for_claim',
        'unreliably_recognized': 'unreliable_for_claim',
    }
    for chk in figure_analysis.get('claim_consistency_checks') or []:
        fid = str((chk.get('figure_locator') or {}).get('figure_id') or '')
        cid = str((chk.get('claim_locator') or {}).get('claim_id') or '')
        sub = (chk.get('figure_locator') or {}).get('subfigure_id')
        src_nid = f'subfigure:{fid}:{sub}' if (sub and f'subfigure:{fid}:{sub}' in node_map) else fig_nid_by_id.get(fid)
        if src_nid and cid:
            rel = verdict_to_rel.get(chk.get('verdict', ''), 'references_figure')
            add_edge(
                src_nid,
                f'claim:{cid}',
                rel,
                'image_estimated_value',
                str(chk.get('evidence_basis') or ''),
                {'check_id': chk.get('check_id'), 'verdict': chk.get('verdict'), 'paragraph_id': (chk.get('claim_locator') or {}).get('paragraph_id')},
                allow_external_target=True,
            )
            if chk.get('verdict') == 'potential_conflict':
                add_edge(
                    src_nid,
                    f"issue:multimodal.{chk.get('check_id')}",
                    'raises_issue',
                    'image_estimated_value',
                    str(chk.get('evidence_basis') or ''),
                    {'check_id': chk.get('check_id')},
                    allow_external_target=True,
                )

    for tc in figure_analysis.get('table_cross_checks') or []:
        fid = str((tc.get('figure_locator') or {}).get('figure_id') or '')
        tid = str((tc.get('table_locator') or {}).get('table_id') or '')
        src_nid = fig_nid_by_id.get(fid)
        if src_nid and tid:
            rel = 'conflicts_with_table' if tc.get('verdict') == 'potential_conflict' else 'consistent_with_table'
            add_edge(
                src_nid,
                f'table:{tid}',
                rel,
                'image_estimated_value',
                str(tc.get('evidence_basis') or ''),
                {'check_id': tc.get('check_id'), 'abs_diff': tc.get('abs_diff')},
                allow_external_target=True,
            )
            if tc.get('verdict') == 'potential_conflict':
                add_edge(
                    src_nid,
                    f"issue:multimodal.{tc.get('check_id')}",
                    'raises_issue',
                    'image_estimated_value',
                    str(tc.get('evidence_basis') or ''),
                    {'check_id': tc.get('check_id')},
                    allow_external_target=True,
                )

    counts_by_type = {t: 0 for t in MULTIMODAL_GRAPH_NODE_TYPES}
    for nd in nodes:
        counts_by_type[nd['type']] += 1

    return {
        'schema': GRAPH_EXTENSION_SCHEMA,
        'multimodal_node_types': list(MULTIMODAL_GRAPH_NODE_TYPES),
        'v6_base_node_types': list(V6_GRAPH_NODE_TYPES),
        'total_node_type_slots': len(V6_GRAPH_NODE_TYPES) + len(MULTIMODAL_GRAPH_NODE_TYPES),
        'unique_combined_node_types': list(dict.fromkeys(V6_GRAPH_NODE_TYPES + MULTIMODAL_GRAPH_NODE_TYPES)),
        'nodes': nodes,
        'edges': edges,
        'counts_by_type': counts_by_type,
        'summary': {
            'multimodal_node_count': len(nodes),
            'multimodal_edge_count': len(edges),
            'external_claim_links': sum(1 for e in edges if str(e['target']).startswith('claim:')),
            'external_table_links': sum(1 for e in edges if str(e['target']).startswith('table:')),
            'external_issue_links': sum(1 for e in edges if str(e['target']).startswith('issue:')),
        },
    }


def merge_multimodal_graph(base_graph: dict[str, Any], extension: dict[str, Any]) -> dict[str, Any]:
    """Merge V7 multimodal graph extension cleanly into a V6 Evidence Intelligence Graph."""
    merged_nodes: list[dict[str, Any]] = []
    seen_nodes: dict[str, dict[str, Any]] = {}
    for n in list(base_graph.get('nodes') or []) + list(extension.get('nodes') or []):
        if not isinstance(n, dict) or not n.get('id'):
            continue
        nid = str(n['id'])
        if nid not in seen_nodes:
            copy_n = dict(n)
            seen_nodes[nid] = copy_n
            merged_nodes.append(copy_n)
        else:
            # Enrich existing figure node with multimodal attributes without clobbering V6 fields
            for k, v in n.items():
                seen_nodes[nid].setdefault(k, v)

    merged_edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for e in list(base_graph.get('edges') or []) + list(extension.get('edges') or []):
        if not isinstance(e, dict):
            continue
        key = (str(e.get('source')), str(e.get('target')), str(e.get('relation')))
        if key not in seen_edges:
            seen_edges.add(key)
            merged_edges.append(dict(e))

    return {
        'schema': 'lunheng.evidence-graph.v7',
        'node_types': list(dict.fromkeys(V6_GRAPH_NODE_TYPES + MULTIMODAL_GRAPH_NODE_TYPES)),
        'total_node_type_slots': len(V6_GRAPH_NODE_TYPES) + len(MULTIMODAL_GRAPH_NODE_TYPES),
        'nodes': merged_nodes,
        'edges': merged_edges,
        'node_count': len(merged_nodes),
        'edge_count': len(merged_edges),
    }


# ---------------------------------------------------------------------------
# Multimodal Benchmark Suite Runner (Real Execution, Zero Hardcoded Metrics)
# ---------------------------------------------------------------------------
def run_multimodal_benchmark(cases_path: str | Path | None = None) -> dict[str, Any]:
    """Execute all frozen human-annotated multimodal benchmark cases and report real measured metrics."""
    path = Path(cases_path) if cases_path is not None else DEFAULT_V7_CASES_PATH
    raw_suite = json.loads(path.read_text(encoding='utf-8'))
    cases = list(raw_suite.get('cases') or [])

    per_case: list[dict[str, Any]] = []

    struct_total, struct_correct = 0, 0
    loc_total, loc_correct = 0, 0
    claim_total, claim_correct = 0, 0
    numeric_errors_pct: list[float] = []
    tp, fp, tn, fn = 0, 0, 0, 0
    human_review_cases = 0

    for case in cases:
        t0 = time.perf_counter()
        cid = str(case['case_id'])
        category = str(case['category'])
        expected = case.get('expected') or {}

        # Execute real engine based on case input type
        actual_figs: list[dict[str, Any]] = []
        actual_claim_checks: list[dict[str, Any]] = []
        actual_table_checks: list[dict[str, Any]] = []

        if case.get('archive_path'):
            arch_p = DEMO_ROOT / str(case['archive_path'])
            ext_res = extract_figures_from_archive(arch_p, source_paper=case.get('source_paper'))
            actual_figs = ext_res['figures']
        elif case.get('document'):
            man_res = analyze_manuscript_figures(case['document'], base_dir=DEMO_ROOT)
            actual_figs = man_res['figures']
            actual_claim_checks = man_res['claim_consistency_checks']
            actual_table_checks = man_res['table_cross_checks']
        elif case.get('figure_path'):
            fig_p = DEMO_ROOT / str(case['figure_path'])
            f_res = analyze_figure_file(
                fig_p,
                caption=str(case.get('caption') or ''),
                figure_number=str(case.get('figure_number') or '1'),
                axis_hints=case.get('axis_hints'),
            )
            actual_figs = [f_res]

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        primary_fig = actual_figs[0] if actual_figs else {}

        # Evaluate structure recognition
        case_checks: dict[str, bool] = {}
        if 'chart_type' in expected:
            struct_total += 1
            ok_ct = primary_fig.get('chart_type') == expected['chart_type']
            if 'recognition_status' in expected:
                ok_ct = ok_ct and (primary_fig.get('recognition_status') == expected['recognition_status'])
            if 'must_have_axis_units' in expected:
                axes = primary_fig.get('axes') or {}
                for ak, av in expected['must_have_axis_units'].items():
                    ok_ct = ok_ct and (str(axes.get(ak) or '') == str(av))
            if 'min_legend_entries' in expected:
                ok_ct = ok_ct and (len(primary_fig.get('legend') or []) >= int(expected['min_legend_entries']))
            if 'min_data_series' in expected:
                ok_ct = ok_ct and (len(primary_fig.get('data_series') or []) >= int(expected['min_data_series']))
            if 'require_error_bars' in expected:
                ok_ct = ok_ct and bool(primary_fig.get('has_error_bars'))
            if 'require_stat_marker' in expected:
                ok_ct = ok_ct and bool(primary_fig.get('statistical_markers'))
            if expected.get('must_contain_honesty_message'):
                ok_ct = ok_ct and (primary_fig.get('honesty_message') == HONESTY_UNRELIABLE_MSG)
                ok_ct = ok_ct and (len(primary_fig.get('data_series') or []) == 0)
            if ok_ct:
                struct_correct += 1
            case_checks['structure'] = ok_ct

        # Evaluate figure/panel localization
        if 'expected_subfigures' in expected:
            loc_total += 1
            got_subs = sorted({str(sf.get('subfigure_id') or '').lower() for sf in (primary_fig.get('subfigures') or [])})
            ok_loc = all(s in got_subs for s in expected['expected_subfigures'])
            if ok_loc:
                loc_correct += 1
            case_checks['localization'] = ok_loc
        elif 'min_extracted_figures' in expected:
            loc_total += 1
            got_paths = [str(f.get('source_path') or '') for f in actual_figs]
            ok_loc = len(actual_figs) >= int(expected['min_extracted_figures'])
            if 'expected_source_substrings' in expected:
                ok_loc = ok_loc and all(any(sub in gp for gp in got_paths) for sub in expected['expected_source_substrings'])
            if ok_loc:
                loc_correct += 1
            case_checks['localization'] = ok_loc
        elif actual_claim_checks and 'expected_figure_locator' in expected:
            loc_total += 1
            efl = expected['expected_figure_locator']
            hit = any(
                str((c.get('figure_locator') or {}).get('figure_number')) == str(efl.get('figure_number'))
                and (not efl.get('subfigure_id') or str((c.get('figure_locator') or {}).get('subfigure_id')) == str(efl.get('subfigure_id')))
                for c in actual_claim_checks
            )
            if hit:
                loc_correct += 1
            case_checks['localization'] = hit

        # Evaluate numeric back-calculation MAE (%)
        case_num_errs: list[float] = []
        if 'ground_truth_values' in expected:
            pts = _flatten_figure_points(primary_fig)
            for gt in expected['ground_truth_values']:
                gt_x = str(gt['x_label']).lower()
                gt_s = str(gt.get('series_name') or '').lower()
                gt_y = float(gt['y_value'])
                cands = [
                    p for p in pts
                    if p['x_label'].lower() == gt_x and (not gt_s or p['series_name'].lower() == gt_s)
                ]
                if cands:
                    pred_y = cands[0]['y_value']
                    err_pct = abs(pred_y - gt_y) / max(abs(gt_y), 1.0) * 100.0
                else:
                    err_pct = 100.0
                case_num_errs.append(round(err_pct, 3))
                numeric_errors_pct.append(err_pct)
            max_allowed = float(expected.get('max_numeric_error_pct', 5.0))
            case_checks['numeric_accuracy'] = bool(case_num_errs) and (sum(case_num_errs) / len(case_num_errs) <= max_allowed)

        # Evaluate claim consistency or table cross-check verdict
        if 'claim_verdict' in expected:
            claim_total += 1
            got_verdicts = [c['verdict'] for c in actual_claim_checks]
            ok_clm = expected['claim_verdict'] in got_verdicts
            if ok_clm:
                claim_correct += 1
            case_checks['claim_consistency'] = ok_clm
        elif 'table_verdict' in expected:
            claim_total += 1
            got_tverdicts = [c['verdict'] for c in actual_table_checks]
            ok_tbl = expected['table_verdict'] in got_tverdicts
            if ok_tbl:
                claim_correct += 1
            case_checks['table_consistency'] = ok_tbl

        # Track FP/FN on conflict/unreliable detection cases
        gt_issue = case.get('ground_truth_issue')
        if gt_issue is not None:
            predicted_issue = (
                any(c['verdict'] in ('potential_conflict', 'unreliably_recognized') for c in actual_claim_checks)
                or any(c['verdict'] == 'potential_conflict' for c in actual_table_checks)
                or any(f.get('recognition_status') != 'reliable' for f in actual_figs)
            )
            if gt_issue and predicted_issue:
                tp += 1
            elif gt_issue and not predicted_issue:
                fn += 1
            elif (not gt_issue) and predicted_issue:
                fp += 1
            else:
                tn += 1

        needs_human = (
            any(f.get('requires_human_review') for f in actual_figs)
            or any(c.get('requires_human_review') for c in actual_claim_checks)
            or any(c.get('requires_human_review') for c in actual_table_checks)
        )
        if needs_human:
            human_review_cases += 1

        passed = all(case_checks.values()) if case_checks else False
        per_case.append({
            'case_id': cid,
            'category': category,
            'title': case.get('title', ''),
            'passed': passed,
            'checks': case_checks,
            'latency_ms': elapsed_ms,
            'detected_chart_type': primary_fig.get('chart_type'),
            'recognition_status': primary_fig.get('recognition_status'),
            'figure_count': len(actual_figs),
            'claim_verdicts': [c['verdict'] for c in actual_claim_checks],
            'table_verdicts': [c['verdict'] for c in actual_table_checks],
            'numeric_errors_pct': case_num_errs,
            'requires_human_review': needs_human,
        })

    n_cases = len(cases)
    metrics = {
        'total_cases': n_cases,
        'passed_cases': sum(1 for c in per_case if c['passed']),
        'overall_pass_rate': round(sum(1 for c in per_case if c['passed']) / max(1, n_cases), 4),
        'structure_recognition_accuracy': round(struct_correct / max(1, struct_total), 4) if struct_total else 0.0,
        'mean_numeric_error_pct': round(sum(numeric_errors_pct) / len(numeric_errors_pct), 3) if numeric_errors_pct else 0.0,
        'figure_localization_accuracy': round(loc_correct / max(1, loc_total), 4) if loc_total else 0.0,
        'claim_consistency_accuracy': round(claim_correct / max(1, claim_total), 4) if claim_total else 0.0,
        'false_positive_rate': round(fp / (fp + tn), 4) if (fp + tn) > 0 else 0.0,
        'false_negative_rate': round(fn / (tp + fn), 4) if (tp + fn) > 0 else 0.0,
        'human_review_rate': round(human_review_cases / max(1, n_cases), 4),
        'confusion_matrix': {'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn},
        'sample_counts': {
            'structure_cases': struct_total,
            'localization_cases': loc_total,
            'claim_and_table_cases': claim_total,
            'numeric_points_evaluated': len(numeric_errors_pct),
        },
    }

    return {
        'schema': BENCHMARK_SCHEMA,
        'dataset_version': raw_suite.get('dataset_version', 'lunheng.multimodal-bench.v7.0'),
        'generated_at': _utc_now(),
        'llm_called': False,
        'network_called': False,
        'runtime_capabilities': {
            'has_pil': HAS_PIL,
            'has_numpy': HAS_NUMPY,
            'has_pypdf': HAS_PYPDF,
        },
        'metrics': metrics,
        'per_case_results': per_case,
        'statistical_limitation_notice': (
            f'本多模态基准评测在 {n_cases} 个人工标注案例（含程序化可控图表、安全/降级样本及 CC BY 4.0 arXiv 真实论文源包）'
            '上全离线实测生成（0 次大模型调用、0 次联网、0 硬编码分数）。'
            '样本量有限（n=12），受限于不同期刊绘图样式、非标字体与扫描件退化，本结果仅反映当前冻结集上的实测表现，'
            '不可外推为通用学术图表识别准确率；所有图表反推数值均为 image_estimated_value，须以原始实验数据或作者确认为准。'
        ),
    }


__all__ = [
    'SCHEMA',
    'BENCHMARK_SCHEMA',
    'GRAPH_EXTENSION_SCHEMA',
    'MAX_IMAGE_BYTES',
    'MAX_IMAGE_PIXELS',
    'HONESTY_UNRELIABLE_MSG',
    'VALUE_PROVENANCE_TYPES',
    'CHART_TYPES',
    'CLAIM_CONSISTENCY_VERDICTS',
    'MULTIMODAL_GRAPH_NODE_TYPES',
    'HAS_PIL',
    'HAS_NUMPY',
    'HAS_PYPDF',
    'inspect_and_sanitize_svg',
    'check_image_security_guardrails',
    'analyze_figure_bytes',
    'analyze_figure_file',
    'extract_figures_from_archive',
    'extract_figures_from_pdf',
    'extract_figures_from_docx',
    'extract_figure_from_standalone',
    'extract_figures_from_source',
    'extract_figures_from_document',
    'analyze_manuscript_figures',
    'build_multimodal_graph_extension',
    'merge_multimodal_graph',
    'run_multimodal_benchmark',
]
