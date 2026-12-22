# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""《论衡》V8.0.0 正式比赛提交包一致性与媒体合规门禁。

按官方目录结构严格检查 7 项材料（不混入源码）、敏感/本机路径、历史过期文案、
错误启动参数、MP4 时长/编码/完整解码与 PPT 页数/版本标识。
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

PACKAGE_ROOT_NAME = 'DEMO-不爱吃冻梨队-论衡'
EXPECTED_RELATIVE_FILES = frozenset({
    'README.md',
    'docs/architecture.md',
    'docs/technical_solution.md',
    'docs/deployment.md',
    'demo/demo_video.mp4',
    'ecosystem/ecosystem_report.md',
    'presentation/defense.pptx',
})
FORBIDDEN_SUBSTRINGS = (
    '--mode offline-rules',
    'Pending Manual Upload',
    '待人工登录上传',
    'Flagship V7',
    'file:///',
    'E:\\machinedeeplearning',
    'C:\\Users\\lenovo',
    '{{CHECK_RESULT}}',
    '{{SOAK_RESULT}}',
    '{{VIDEO_RESULT}}',
)


def _boxes(data: bytes, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        size = struct.unpack_from('>I', data, pos)[0]
        header = 8
        if size == 1 and pos + 16 <= end:
            size = struct.unpack_from('>Q', data, pos + 8)[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            break
        yield data[pos + 4:pos + 8], pos + header, pos + size
        pos += size


def mp4_duration_seconds(data: bytes) -> float:
    """从 MP4 `moov/mvhd` atom 读取时长（秒），兼容 version 0 与 version 1。"""
    for kind, s, e in _boxes(data, 0, len(data)):
        if kind != b'moov':
            continue
        for ckind, cs, ce in _boxes(data, s, e):
            if ckind != b'mvhd':
                continue
            version = data[cs]
            if version == 0:
                timescale = struct.unpack_from('>I', data, cs + 12)[0]
                duration = struct.unpack_from('>I', data, cs + 16)[0]
            else:
                timescale = struct.unpack_from('>I', data, cs + 20)[0]
                duration = struct.unpack_from('>Q', data, cs + 24)[0]
            return duration / float(timescale) if timescale else 0.0
    raise ValueError('未找到合法的 moov/mvhd 时长结构。')


def build_minimal_test_mp4_for_test(seconds: float, version: int = 0) -> bytes:
    """构造仅含 ftyp + moov/mvhd 的最小测试容器（仅供单测，不可用于真实播放）。"""
    def box(name: bytes, payload: bytes) -> bytes:
        return struct.pack('>I', 8 + len(payload)) + name + payload

    ver_flags = bytes([version, 0, 0, 0])
    dur_ms = int(round(seconds * 1000))
    dur_bytes = struct.pack('>Q', dur_ms) if version == 1 else struct.pack('>I', dur_ms)
    mvhd_payload = ver_flags + b'\x00' * (16 if version == 1 else 8) + struct.pack('>I', 1000) + dur_bytes + b'\x00' * 84
    return box(b'ftyp', b'isom\x00\x00\x02\x00isomiso2') + box(b'moov', box(b'mvhd', mvhd_payload))


def _ppt_slide_texts(pptx_path: Path) -> list[str]:
    with zipfile.ZipFile(pptx_path) as z:
        names = [n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)]
        names.sort(key=lambda n: int(re.search(r'(\d+)', n.split('/')[-1]).group(1)))
        texts = []
        for name in names:
            xml = z.read(name).decode('utf-8', errors='replace')
            parts = [html.unescape(t) for t in re.findall(r'<a:t[^>]*>(.*?)</a:t>', xml, flags=re.S)]
            texts.append(' '.join(parts))
    return texts


def verify_package_dir(pkg_dir: Path, *, run_media_decode: bool = True) -> dict:
    """检查未压缩的 `DEMO-不爱吃冻梨队-论衡/` 目录。"""
    from media import ffmpeg_binary

    pkg_dir = Path(pkg_dir)
    errors: list[str] = []
    actual = {
        p.relative_to(pkg_dir).as_posix()
        for p in pkg_dir.rglob('*') if p.is_file()
    }
    if actual != EXPECTED_RELATIVE_FILES:
        missing = sorted(EXPECTED_RELATIVE_FILES - actual)
        extra = sorted(actual - EXPECTED_RELATIVE_FILES)
        if missing:
            errors.append('缺少必交文件: ' + ', '.join(missing))
        if extra:
            errors.append('存在多余或源码文件（仅允许 7 项必交材料）: ' + ', '.join(extra))

    for rel in sorted(EXPECTED_RELATIVE_FILES - {'demo/demo_video.mp4', 'presentation/defense.pptx'}):
        p = pkg_dir / rel
        if not p.is_file():
            continue
        text = p.read_text(encoding='utf-8', errors='replace')
        for token in FORBIDDEN_SUBSTRINGS:
            if token in text:
                errors.append(f'{rel} 含禁止/过期内容 `{token}`')

    dep_path = pkg_dir / 'docs' / 'deployment.md'
    if dep_path.is_file():
        dep = dep_path.read_text(encoding='utf-8')
        for required in (
            'https://github.com/abzzyyxcpht/LunHeng',
            'https://github.com/abzzyyxcpht/LunHeng/releases/tag/v8.0.0',
            'LunHeng-v8.0.0-Windows-x64-Portable.zip',
            'LunHeng-v8.0.0-Windows-x64-Setup.exe',
            '--engine openjiuwen-workflow',
        ):
            if required not in dep:
                errors.append(f'docs/deployment.md 缺少 `{required}`')

    eco_path = pkg_dir / 'ecosystem' / 'ecosystem_report.md'
    if eco_path.is_file():
        eco = eco_path.read_text(encoding='utf-8')
        for required in ('已合并', '4129', '3731', 'agentichub.openjiuwen.com'):
            if required not in eco:
                errors.append(f'ecosystem_report.md 缺少 `{required}`')
        if eco.count('https://agentichub.openjiuwen.com/') < 7:
            errors.append('ecosystem_report.md 未列出全部 7 个 Agentic Hub 公开链接')

    video_path = pkg_dir / 'demo' / 'demo_video.mp4'
    video_duration = None
    if video_path.is_file():
        raw_head = video_path.read_bytes()[:32]
        if b'ftyp' not in raw_head:
            errors.append('demo_video.mp4 不是有效的 MP4 容器（缺少 ftyp）')
        try:
            video_duration = mp4_duration_seconds(video_path.read_bytes())
            if not (150.0 <= video_duration <= 180.0):
                errors.append(f'视频时长 {video_duration:.2f}s 超出 150–180s 窗口（不得达到或超过 180s）')
        except Exception as exc:
            errors.append(f'无法解析 MP4 时长: {exc}')
        if run_media_decode:
            ffmpeg = ffmpeg_binary()
            info = subprocess.run(
                [ffmpeg, '-hide_banner', '-i', str(video_path)],
                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60,
            )
            meta = (info.stderr or '') + (info.stdout or '')
            if 'Video: h264' not in meta or '1920x1080' not in meta:
                errors.append('视频编码或分辨率不符合 1920x1080 H.264')
            if 'Audio: aac' not in meta:
                errors.append('视频缺少 AAC 中文语音音轨')
            dec = subprocess.run(
                [ffmpeg, '-v', 'error', '-xerror', '-i', str(video_path), '-f', 'null', '-'],
                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300,
            )
            if dec.returncode != 0:
                errors.append(f'视频完整解码失败: {(dec.stderr or "")[-200:]}')

    pptx_path = pkg_dir / 'presentation' / 'defense.pptx'
    if pptx_path.is_file():
        try:
            with zipfile.ZipFile(pptx_path) as z:
                bad = z.testzip()
                if bad:
                    errors.append(f'PPTX 内层 ZIP CRC 失败: {bad}')
            slides = _ppt_slide_texts(pptx_path)
            if not (18 <= len(slides) <= 20):
                errors.append(f'PPT 页数 {len(slides)} 不在目标 18–20 页范围内')
            for idx, stext in enumerate(slides, start=1):
                for token in FORBIDDEN_SUBSTRINGS:
                    if token in stext:
                        errors.append(f'PPT 第 {idx} 页含禁止内容 `{token}`')
            joined = ' '.join(slides)
            for required in ('8.0.0', '4129', '已合并', '正式上架'):
                if required not in joined:
                    errors.append(f'PPT 缺少关键一致性标识 `{required}`')
        except Exception as exc:
            errors.append(f'PPT 解析失败: {exc}')

    return {'passed': not errors, 'errors': errors, 'video_duration_s': video_duration}


def verify_submission_zip(zip_path: Path, *, run_media_decode: bool = True) -> dict:
    """检查最终 `DEMO-不爱吃冻梨队-论衡.zip` 压缩包。"""
    import hashlib

    zip_path = Path(zip_path)
    errors: list[str] = []
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        if bad is not None:
            errors.append(f'ZIP CRC 失败成员: {bad}')
        names = [n for n in z.namelist() if not n.endswith('/')]
        prefix = PACKAGE_ROOT_NAME + '/'
        if not all(n.startswith(prefix) for n in names):
            errors.append('ZIP 内所有文件必须位于唯一顶层目录 ' + prefix)
        inner = [n[len(prefix):] for n in names if n.startswith(prefix)]
        if set(inner) != EXPECTED_RELATIVE_FILES or len(inner) != len(EXPECTED_RELATIVE_FILES):
            errors.append('ZIP 内层文件集合与官方 7 文件要求不一致: ' + ', '.join(sorted(set(inner) ^ EXPECTED_RELATIVE_FILES)))
        (DEMO_ROOT / '.local').mkdir(exist_ok=True)
        td = Path(tempfile.mkdtemp(prefix='.vz', dir=str(DEMO_ROOT / '.local')))
        try:
            z.extractall(td)
            drep = verify_package_dir(td / PACKAGE_ROOT_NAME, run_media_decode=run_media_decode)
            errors.extend(drep['errors'])
            duration = drep['video_duration_s']
        finally:
            import shutil
            shutil.rmtree(td, ignore_errors=True)
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    return {
        'passed': not errors,
        'errors': errors,
        'zip_path': str(zip_path),
        'bytes': zip_path.stat().st_size,
        'sha256': digest,
        'video_duration_s': locals().get('duration'),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path, help='提交目录或 ZIP 文件路径')
    parser.add_argument('--no-decode', action='store_true', help='跳过 ffmpeg 全片解码（仅用于快速预检）')
    args = parser.parse_args(argv)
    p = args.path.resolve()
    report = verify_submission_zip(p, run_media_decode=not args.no_decode) if p.suffix.lower() == '.zip' else verify_package_dir(p, run_media_decode=not args.no_decode)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
