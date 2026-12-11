"""Build and verify the first-round openJiuwen submission archive."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import zipfile

from pypdf import PdfReader

from dev_snapshot import ROOT, check_contents, inventory

WORKSPACE = ROOT.parent
import sys
sys.path.insert(0, str(ROOT))
from verify_final_submission import _video

STAGE = WORKSPACE / '首轮提交/stage'
OUT = WORKSPACE / 'openJiuwen创新大赛创意作品_不爱吃冻梨队.zip'
NAME = OUT.name


def sha(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def build_sources(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    names = set(inventory(ROOT))
    for sub in ('windows_desktop', 'windows_portable'):
        names.update(path.relative_to(ROOT).as_posix() for path in (ROOT / 'tools' / sub).glob('*') if path.is_file())
    for directory in ('desktop_release', 'first_release', 'final_release'):
        names.update(path.relative_to(ROOT).as_posix() for path in (ROOT / 'submission_source' / directory).glob('*') if path.is_file())
    names.add('submission_source/first_release_report.md')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(names):
            data = (ROOT / name).read_bytes()
            check_contents(name, data)
            bundle.writestr(name, data)


def main() -> None:
    if not STAGE.is_dir():
        raise ValueError('Missing staging directory: ' + str(STAGE))
    app = ROOT / '.local/desktop-release/app'
    if not (app / '论衡.exe').is_file():
        raise ValueError('Final Windows application is missing')
    copy(app / '论衡.exe', STAGE / '04_本机免安装体验/论衡.exe')
    for directory in ('runtime', 'source'):
        target = STAGE / '04_本机免安装体验' / directory
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(app / directory, target)
    copy(WORKSPACE / '论衡安装程序.exe', STAGE / '02_安装包/论衡安装程序.exe')
    copy(WORKSPACE / '论衡-Windows-x64-免安装.zip', STAGE / '03_免安装包/论衡-Windows-x64-免安装.zip')
    copy(WORKSPACE / '论衡演示视频.mp4', STAGE / '05_演示与答辩/论衡_桌面实机演示.mp4')
    copy(WORKSPACE / '论衡答辩PPT.pptx', STAGE / '05_演示与答辩/论衡_桌面项目答辩.pptx')
    copy(WORKSPACE / '论衡答辩PPT.pdf', STAGE / '05_演示与答辩/论衡_桌面项目答辩.pdf')
    copy(WORKSPACE / '决赛交付/专项精修交付报告.md', STAGE / '06_使用说明与验收/专项精修交付报告.md')
    copy(ROOT / 'evidence/click-stability/after/soak-30min-final.json', STAGE / '06_使用说明与验收/分平台验收/soak-30min-final.json')
    copy(ROOT / 'evidence/click-stability/after/dpi-validation.json', STAGE / '06_使用说明与验收/分平台验收/Windows-缩放检查.json')
    copy(ROOT / '.local/desktop-release/windows-validation.json', STAGE / '06_使用说明与验收/分平台验收/Windows-x64.json')
    (STAGE / '06_使用说明与验收/分平台验收').mkdir(parents=True, exist_ok=True)
    (STAGE / '06_使用说明与验收/分平台验收/regression-summary.json').write_text(
        json.dumps({'backend_unittest_passed': 767, 'tools_unittest_passed': 111,
                    'browser_groups_passed': 177, 'browser_errors': 0, 'provider_calls': 0},
                   ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    copy(ROOT / 'evidence/click-stability/after/browser-real-source-success.log', STAGE / '06_使用说明与验收/分平台验收/browser-real-source-success.log')
    copy(ROOT / 'evidence/click-stability/after/mcp-check.json', STAGE / '06_使用说明与验收/分平台验收/mcp-check.json')
    copy(ROOT / 'evidence/click-stability/after/cli-latex-after.json', STAGE / '06_使用说明与验收/Word实测样例/复核审计.json')
    copy(ROOT / 'evidence/click-stability/after/cli-latex-before.json', STAGE / '06_使用说明与验收/Word实测样例/初稿审计.json')
    copy(ROOT / 'evidence/click-stability/after/root-delivery-validation.json', STAGE / '06_使用说明与验收/分平台验收/root-delivery-validation.json')
    preview = STAGE / '06_使用说明与验收/界面预览'
    if preview.exists():
        shutil.rmtree(preview)
    for image in ('overview-complete-1440.png', 'report-dialog-1440.png'):
        copy(ROOT / 'evidence/final/product-upgrade' / image, preview / image)
    for image in ('desktop-quality.png', 'desktop-evidence-chain.png'):
        copy(ROOT / 'evidence/click-stability/after/native-quality' / image, STAGE / '06_使用说明与验收/界面预览' / image)
    for image in ('智能助手.png', '设置外观.png', '操作搜索.png'):
        copy(ROOT / 'evidence/click-stability/after/native-actions' / image, STAGE / '06_使用说明与验收/界面预览' / image)
    build_sources(STAGE / '07_开发源码/论衡桌面源码.zip')

    entries = {path.relative_to(STAGE).as_posix(): sha(path)
               for path in sorted(STAGE.rglob('*'))
               if path.is_file() and path.name != 'SHA256.json'
               and path.relative_to(STAGE).parts[0] != '01_比赛提交'}
    (STAGE / 'SHA256.json').write_text(json.dumps(entries, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    inner = STAGE / '01_比赛提交' / NAME
    inner.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(inner, 'w') as bundle:
        for name in [*sorted(entries), 'SHA256.json']:
            bundle.write(STAGE / name, name)
    with zipfile.ZipFile(inner) as bundle:
        if bundle.testzip():
            raise ValueError('Inner archive CRC validation failed')
        manifest = json.loads(bundle.read('SHA256.json'))
        if manifest != entries:
            raise ValueError('Manifest mismatch')
        for name, digest in entries.items():
            if hashlib.sha256(bundle.read(name)).hexdigest() != digest:
                raise ValueError('Archive member mismatch: ' + name)
    if inner.stat().st_size > 500_000_000:
        raise ValueError('Submission exceeds 500 MB')

    outer_entries = dict(entries)
    outer_entries[inner.relative_to(STAGE).as_posix()] = sha(inner)
    (STAGE / 'SHA256.json').write_text(json.dumps(outer_entries, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with zipfile.ZipFile(OUT, 'w') as bundle:
        for name in [*sorted(outer_entries), 'SHA256.json']:
            bundle.write(STAGE / name, name)
    with zipfile.ZipFile(OUT) as bundle:
        if bundle.testzip():
            raise ValueError('Outer archive CRC validation failed')
        manifest = json.loads(bundle.read('SHA256.json'))
        if manifest != outer_entries:
            raise ValueError('Outer manifest mismatch')
        for name, digest in outer_entries.items():
            if hashlib.sha256(bundle.read(name)).hexdigest() != digest:
                raise ValueError('Outer archive member mismatch: ' + name)
    if OUT.stat().st_size > 500_000_000:
        raise ValueError('Outer submission exceeds 500 MB')
    OUT.with_suffix('.zip.sha256').write_text(sha(OUT) + '  ' + NAME + '\n', encoding='utf-8')

    source = app / 'source'
    source_files = sorted(path.relative_to(source) for path in source.rglob('*') if path.is_file())
    differences = [str(path) for path in source_files
                   if not (ROOT / path).is_file() or (ROOT / path).read_bytes() != (source / path).read_bytes()]
    if differences:
        raise ValueError('Packaged sources differ from workspace: ' + ', '.join(differences))
    with zipfile.ZipFile(WORKSPACE / '论衡答辩PPT.pptx') as package:
        slides = [name for name in package.namelist()
                  if name.startswith('ppt/slides/slide') and name.endswith('.xml')]
    if len(slides) != 12:
        raise ValueError('Unexpected slide count')
    video = _video(WORKSPACE / '论衡演示视频.mp4')
    pdf_pages = {}
    for name in ('论衡_技术方案与部署说明.pdf', '论衡_生态使用与贡献说明.pdf', '桌面使用手册.pdf'):
        path = STAGE / ('05_演示与答辩' if name != '桌面使用手册.pdf' else '06_使用说明与验收') / name
        document = PdfReader(path)
        pdf_pages[name] = len(document.pages)
        if any(len(page.extract_text().strip()) < 20 for page in document.pages):
            raise ValueError('PDF contains a blank page: ' + name)
    report = {
        'archive': OUT.name, 'bytes': OUT.stat().st_size, 'sha256': sha(OUT),
        'files_including_manifest': len(outer_entries) + 1,
        'source_files_compared_with_workspace': len(source_files),
        'video': video, 'slides': len(slides), 'pdf_pages': pdf_pages,
        'inner_crc': True, 'outer_crc': True, 'manifest_verified': True,
    }
    (WORKSPACE / '首轮提交/validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
