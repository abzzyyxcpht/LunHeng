"""校验决赛官方目录、真实仓库链接、1080P 视频与 PPT 页数。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import subprocess
from urllib.parse import urlsplit
from zipfile import ZipFile

from tools.media import ffmpeg_binary

REQUIRED = {
    'README.md', 'docs/architecture.md', 'docs/technical_solution.md', 'docs/deployment.md',
    'demo/demo_video.mp4', 'ecosystem/ecosystem_report.md', 'presentation/defense.pptx',
}


def require_repository_url(value):
    """正式包只接受实际 GitHub/AtomGit 个人仓库 HTTPS 地址。"""
    if not isinstance(value, str) or '<' in value or '待填写' in value:
        raise ValueError('正式交付需要真实的个人 GitHub/AtomGit 仓库地址。')
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname not in ('github.com', 'atomgit.com')
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or len([part for part in parsed.path.split('/') if part]) < 2):
        raise ValueError('正式交付需要真实的个人 GitHub/AtomGit 仓库地址。')
    return value.rstrip('/')


def validate_file_set(names):
    """官方目录恰好包含规定材料，不夹带源码 ZIP 或其他源码目录。"""
    names = set(names)
    if names != REQUIRED:
        raise ValueError('决赛目录必须恰好包含 README、三份 docs、视频、生态报告和答辩 PPT。')
    return names


def _video(path):
    import re
    ffmpeg = ffmpeg_binary()
    info = subprocess.run([ffmpeg, '-hide_banner', '-i', str(path)], capture_output=True, timeout=60)
    text = info.stderr.decode('utf-8', 'replace')
    duration_match = re.search(r'Duration: (\d+):(\d+):([\d.]+)', text)
    video_match = re.search(r'Video: (h264)[^\n]*? (\d{3,4})x(\d{3,4})(?:\D|$)', text)
    if not duration_match or not video_match:
        raise ValueError('无法读取决赛视频的时长或分辨率。')
    hours, minutes, seconds = duration_match.groups()
    duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    width, height = map(int, video_match.group(2, 3))
    if (width < 1920 or height < 1080 or duration > 300 or path.stat().st_size > 500_000_000
            or 'Audio: aac' not in text):
        raise ValueError('决赛视频须至少 1080P、5 分钟以内、不超过 500MB，并含语音解说音轨。')
    subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'],
                   capture_output=True, check=True, timeout=180)
    return {'width': width, 'height': height, 'seconds': duration,
            'video_codec': video_match.group(1), 'audio_codec': 'aac' if 'Audio: aac' in text else 'unknown',
            'bytes': path.stat().st_size, 'full_decode': True}


def _play_video(path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        try:
            page = browser.new_page()
            page.goto(Path(path).resolve().as_uri())
            page.locator('video').evaluate('async video => { video.muted = true; await video.play(); }')
            page.wait_for_function('document.querySelector("video").currentTime > 0.1', timeout=15000)
            return True
        finally:
            browser.close()


def verify(directory, repository_url):
    directory = Path(directory)
    files = {path.relative_to(directory).as_posix() for path in directory.rglob('*') if path.is_file()}
    validate_file_set(files)
    repository_url = require_repository_url(repository_url)
    if repository_url not in (directory / 'README.md').read_text(encoding='utf-8'):
        raise ValueError('README 未包含本次核验的个人仓库地址。')
    for name in sorted(REQUIRED - {'demo/demo_video.mp4', 'presentation/defense.pptx'}):
        if len((directory / name).read_text(encoding='utf-8').strip()) < 100:
            raise ValueError('材料内容过短或缺失：' + name)
    with ZipFile(directory / 'presentation/defense.pptx') as package:
        slides = [name for name in package.namelist()
                  if name.startswith('ppt/slides/slide') and name.endswith('.xml')]
    if not 10 <= len(slides) <= 25:
        raise ValueError('答辩 PPT 须为 10–25 页。')
    video = _video(directory / 'demo/demo_video.mp4')
    video['actual_playback'] = _play_video(directory / 'demo/demo_video.mp4')
    return {'verified': True, 'files': sorted(files), 'repository': repository_url,
            'slides': len(slides), 'video': video}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--repository', required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory, args.repository), ensure_ascii=False))
