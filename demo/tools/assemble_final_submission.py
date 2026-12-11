"""按官方样例组装决赛材料；无真实仓库或未通过证据时拒绝出包。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.verify_final_submission import REQUIRED, _video, require_repository_url, verify
NAME = 'DEMO-不爱吃冻梨队-论衡'
DEFAULT_VIDEO = ROOT.parent / '论衡演示视频.mp4'
DEFAULT_DECK = ROOT.parent / '论衡答辩PPT.pptx'
FINAL_SOAK = ROOT / 'evidence/click-stability/after/soak-30min-final.json'


def _sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def source_material(relative):
    """官方嵌套目标路径映射到平铺的材料源文件。"""
    return ROOT / 'submission_source/final_release' / Path(relative).name


def assemble(repository, *, base=None, destination=ROOT.parent / '决赛交付'):
    repository = require_repository_url(repository)
    remote = subprocess.run(['git', 'ls-remote', repository], capture_output=True, timeout=45)
    if remote.returncode or not remote.stdout.strip():
        raise ValueError('个人地址必须是当前可公开读取且含引用的 Git 仓库。')
    base = Path(base).resolve() if base is not None else None
    destination = Path(destination).resolve()
    target = destination / NAME
    if target.exists():
        raise FileExistsError('正式目录已存在，拒绝覆盖：' + str(target))
    soak = _read(FINAL_SOAK)
    video_source = base / 'materials/demo_video.mp4' if base is not None else DEFAULT_VIDEO
    deck_source = base / 'materials/defense.pptx' if base is not None else DEFAULT_DECK
    video = _video(video_source)
    if (soak.get('requested_seconds', 0) < 1800
            or soak.get('elapsed_seconds', 0) < soak.get('requested_seconds', 0)
            or len(set(soak.get('judges', []))) < 2 or soak.get('errors')
            or not soak.get('launcher_alive_at_end')):
        raise ValueError('30 分钟稳定性尚未通过。')
    replacements = {
        '{{REPOSITORY_URL}}': repository,
        '{{SOAK_RESULT}}': (f"最终 EXE 活动运行 {soak['elapsed_seconds']:.3f} 秒，"
                            f"双评委 {soak['cycles']} 轮，失败 {len(soak['errors'])} 项"),
        '{{VIDEO_RESULT}}': (f"{video['width']}×{video['height']}，"
                             f"{video['seconds']:.2f} 秒，H.264/AAC，真实源稿修订闭环，完整解码通过"),
    }
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.final-submission-', dir=destination) as scratch:
        stage = Path(scratch) / NAME
        for relative in sorted(REQUIRED):
            output = stage / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            if relative == 'demo/demo_video.mp4':
                shutil.copyfile(video_source, output)
            elif relative == 'presentation/defense.pptx':
                shutil.copyfile(deck_source, output)
            else:
                source = source_material(relative)
                content = source.read_text(encoding='utf-8')
                for marker, value in replacements.items():
                    content = content.replace(marker, value)
                if '{{' in content:
                    raise ValueError('材料仍含未替换占位符：' + relative)
                output.write_text(content, encoding='utf-8')
        result = verify(stage, repository)
        archive = destination / (NAME + '.zip')
        if archive.exists():
            raise FileExistsError('正式 ZIP 已存在，拒绝覆盖：' + str(archive))
        with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as bundle:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    bundle.write(path, (NAME + '/' + path.relative_to(stage).as_posix()))
        with ZipFile(archive) as bundle:
            if bundle.testzip() is not None:
                raise ValueError('正式 ZIP CRC 校验失败。')
            for name in bundle.namelist():
                parts = PurePosixPath(name).parts
                if not parts or parts[0] != NAME or PurePosixPath(name).is_absolute() or '..' in parts:
                    raise ValueError('正式 ZIP 含意外路径：' + name)
            with tempfile.TemporaryDirectory(prefix='.final-extract-', dir=destination) as scratch_copy:
                extracted_root = Path(scratch_copy)
                bundle.extractall(extracted_root)
                extracted = extracted_root / NAME
                for relative in REQUIRED:
                    if _sha(stage / relative) != _sha(extracted / relative):
                        raise ValueError('独立解压后的文件哈希不一致：' + relative)
                verify(extracted, repository)
                result['independent_extract_verified'] = True
        archive.with_suffix('.zip.sha256').write_text(_sha(archive) + '  ' + archive.name + '\n', encoding='utf-8')
        stage.rename(target)
    return {'archive': str(archive), 'bytes': archive.stat().st_size, 'sha256': _sha(archive),
            'verification': result}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--base', type=Path, default=None,
                        help='仅用于测试旧材料目录；正式交付默认读取根目录当前视频与 PPT。')
    parser.add_argument('--destination', type=Path, default=ROOT.parent / '决赛交付')
    args = parser.parse_args()
    print(json.dumps(assemble(args.repository, base=args.base, destination=args.destination), ensure_ascii=False))
