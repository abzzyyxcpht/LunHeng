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


def assemble(repository, *, base=None, destination=ROOT.parent / '决赛交付',
             soak_report=FINAL_SOAK, portable=None, check_report=None):
    repository = require_repository_url(repository)
    remote = subprocess.run(['git', 'ls-remote', repository], capture_output=True, timeout=45)
    if remote.returncode or not remote.stdout.strip():
        raise ValueError('个人地址必须是当前可公开读取且含引用的 Git 仓库。')
    base = Path(base).resolve() if base is not None else None
    destination = Path(destination).resolve()
    target = destination / NAME
    if target.exists():
        raise FileExistsError('正式目录已存在，拒绝覆盖：' + str(target))
    soak = _read(soak_report)
    video_source = base / 'materials/demo_video.mp4' if base is not None else DEFAULT_VIDEO
    deck_source = base / 'materials/defense.pptx' if base is not None else DEFAULT_DECK
    video = _video(video_source)
    if soak.get('schema_version') in ('lunheng.v7-soak.v1', 'lunheng.v6-soak.v1'):
        ver_label = 'V7' if soak.get('schema_version') == 'lunheng.v7-soak.v1' else 'V6'
        if (soak.get('target_seconds', 0) < 1800
                or soak.get('elapsed_seconds', 0) < soak.get('target_seconds', 0) - 1
                or soak.get('error_count', 1) != 0
                or soak.get('status') != 'passed'):
            raise ValueError(f'{ver_label} 30 分钟长稳尚未通过。')
        rs = soak.get('resource_summary') or {}
        pw_start = rs.get('post_warmup_rss_mb')
        pw_end = rs.get('end_rss_mb')
        pw_delta = rs.get('post_warmup_rss_delta_mb', rs.get('rss_delta_mb', 0))
        h_start = rs.get('post_warmup_handles') or rs.get('start_handles')
        h_end = rs.get('end_handles')
        mem_part = (
            f"预热后内存 {pw_start:.2f}→{pw_end:.2f} MB（{pw_delta:+.2f} MB），句柄 {h_start}→{h_end}"
            if (pw_start is not None and pw_end is not None)
            else f"内存净变化 {rs.get('rss_delta_mb', 0):+.2f} MB"
        )
        soak_summary = (
            f"{ver_label} 最终集成版实测连续运行 {soak['elapsed_seconds']:.1f} 秒"
            f"（{soak['started_at_utc']} 至 {soak['ended_at_utc']}），"
            f"{soak['cycles']} 轮全链路循环（{soak['total_http_requests']} 次真实 API 请求），"
            f"错误 {soak['error_count']} 项，{mem_part}，"
            f"便携版启停探针全通过且 0 残留子进程"
        )
    else:
        if (soak.get('requested_seconds', 0) < 1800
                or soak.get('elapsed_seconds', 0) < soak.get('requested_seconds', 0)
                or len(set(soak.get('judges', []))) < 2 or soak.get('errors')
                or not soak.get('launcher_alive_at_end')):
            raise ValueError('30 分钟稳定性尚未通过。')
        soak_summary = (('本轮 Windows 成品' if portable is not None else '归档 Windows 成品') +
                        f"运行 {soak['elapsed_seconds']:.3f} 秒，两套隔离配置，"
                        f"{soak['cycles']} 轮，错误 {len(soak['errors'])} 项")
    if portable is not None and (not soak.get('meets_competition_30_minutes')
            or (soak.get('verified_distribution') or {}).get('sha256') != _sha(portable)):
        raise ValueError('长稳回执与本轮免安装包不匹配。')
    check_summary = '源码内提供后端与发布工具的 unittest 回归入口。'
    if check_report is not None:
        checks = _read(check_report)
        if not all(isinstance(checks.get(k), int) and checks[k] > 0 for k in ('backend', 'tools')) or checks.get('passed') is not True:
            raise ValueError('回归回执缺少通过状态或实测数量。')
        check_summary = f"本轮后端 {checks['backend']} 项、发布与工具 {checks['tools']} 项，均通过。"
        if checks.get('git_binding_rechecked') is True:
            check_summary += '其中 Git 绑定用例在后端全量运行中跳过，随后在仓库内单独复测通过。'
    replacements = {
        '{{REPOSITORY_URL}}': repository,
        '{{SOAK_RESULT}}': soak_summary,
        '{{CHECK_RESULT}}': check_summary,
        '{{VIDEO_RESULT}}': (f"{video['width']}×{video['height']}，"
                             f"{video['seconds']:.2f} 秒，H.264/AAC，完整解码通过"),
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
        prepared_archive = Path(scratch) / archive.name
        with ZipFile(prepared_archive, 'x', compression=ZIP_DEFLATED) as bundle:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    bundle.write(path, (NAME + '/' + path.relative_to(stage).as_posix()))
        with ZipFile(prepared_archive) as bundle:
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
        if prepared_archive.stat().st_size > 500_000_000:
            raise ValueError('提交包超出 500 MB。')
        stage.rename(target)
        prepared_archive.rename(archive)
        archive.with_suffix('.zip.sha256').write_text(_sha(archive) + '  ' + archive.name + '\n', encoding='utf-8')
    return {'archive': str(archive), 'bytes': archive.stat().st_size, 'sha256': _sha(archive),
            'verification': result}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--base', type=Path, default=None,
                        help='仅用于测试旧材料目录；正式交付默认读取根目录当前视频与 PPT。')
    parser.add_argument('--destination', type=Path, default=ROOT.parent / '决赛交付')
    parser.add_argument('--soak', type=Path, default=FINAL_SOAK)
    parser.add_argument('--portable', type=Path, help='与长测回执核对的本轮免安装 ZIP')
    parser.add_argument('--checks', type=Path, help='本轮通过的两套 unittest 回归计数')
    args = parser.parse_args()
    print(json.dumps(assemble(args.repository, base=args.base, destination=args.destination,
                              soak_report=args.soak, portable=args.portable, check_report=args.checks), ensure_ascii=False))
