"""统一解析本机或随环境安装的 FFmpeg，供录屏与发布校验复用。"""
from __future__ import annotations

from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def ffmpeg_binary():
    """优先使用 PATH，其次使用应用环境或已安装媒体运行时。"""
    found = shutil.which('ffmpeg')
    if found:
        return found
    try:
        import imageio_ffmpeg
        installed = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, RuntimeError, OSError):
        installed = None
    candidates = [installed,
                  ROOT / '.local/tools/ffmpeg-python/imageio_ffmpeg/binaries',
                  ROOT / '.venv/Lib/site-packages/imageio_ffmpeg/binaries']
    for candidate in candidates:
        if candidate is None:
            continue
        if candidate.is_file() and candidate.name.lower().startswith('ffmpeg'):
            return str(candidate)
        if candidate.is_dir():
            binary = next((path for path in sorted(candidate.glob('ffmpeg*.exe')) if path.is_file()), None)
            if binary:
                return str(binary)
    raise ValueError('视频处理需要 FFmpeg；未找到本机或随环境安装的二进制。')
