"""Collect verified installers, portable builds and judging materials into one submission."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from dev_snapshot import ROOT, inventory, check_contents

BUILD = ROOT / '.local/desktop-release'
DEST = ROOT.parent / '首次交付/2026-12-02-Windows版'
NAME = 'openJiuwen创新大赛创意作品_不爱吃冻梨队.zip'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def copy(src,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dest)


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def text(path,content):
    path.write_text(content,encoding='utf-8-sig')


def build_sources(path):
    names=set(inventory(ROOT))
    for sub in ('windows_desktop','windows_portable'):
        names.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'tools'/sub).glob('*') if p.is_file())
    for directory in ('desktop_release','first_release'):
        names.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'submission_source'/directory).glob('*') if p.is_file())
    names.add('submission_source/first_release_report.md')
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for name in sorted(names):
            src=ROOT/name
            check_contents(name,src.read_bytes())
            z.write(src,name)


def build(destination):
    if destination.exists():
        raise ValueError('Choose a fresh destination; existing delivery and user data are preserved.')
    destination.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.desktop-delivery-', dir=destination.parent) as scratch:
        stage=Path(scratch)/'delivery'
        stage.mkdir()
        qa=stage/'06_使用说明与验收'
        records=qa/'分平台验收'
        records.mkdir(parents=True)
        receipt=BUILD/'windows-validation.json'
        copy(receipt,records/'Windows-x64.json')
        artifacts=read(receipt)['artifacts']
        packages={'论衡安装程序.exe':'02_安装包','论衡-Windows-x64-免安装.zip':'03_免安装包'}
        if set(artifacts)!=set(packages):
            raise ValueError('Expected the tested Windows installer and portable ZIP')
        for name,directory in packages.items():
            src=BUILD/name
            if sha(src)!=artifacts[name]['sha256'] or src.stat().st_size!=artifacts[name]['bytes']:
                raise ValueError('Verification record is stale: '+str(src))
            copy(src,stage/directory/name)
        portable=stage/'03_免安装包/论衡-Windows-x64-免安装.zip'
        with ZipFile(portable) as bundle:
            for member in bundle.namelist():
                if member.startswith('source/') and bundle.read(member)!=(ROOT/member[len('source/'):]).read_bytes():
                    raise ValueError('The Windows product does not match the current source: '+member)
        materials=BUILD/'materials'
        for name in ('论衡_桌面实机演示.mp4','论衡_桌面项目答辩.pptx','论衡_桌面项目答辩.pdf',
                     '论衡_技术方案与部署说明.pdf','论衡_生态使用与贡献说明.pdf'):
            copy(materials/name,stage/'05_演示与答辩'/name)
        record=BUILD/'desktop-evidence/desktop-recording.json'
        video=read(record)
        if (sha(materials/'论衡_桌面实机演示.mp4')!=video['sha256'] or not 0<video['seconds']<180
                or not video['full_video_decode'] or not video['desktop_source_sha256']
                or any(sha(ROOT/name)!=digest for name,digest in video['desktop_source_sha256'].items())):
            raise ValueError('Unverified desktop video')
        copy(record,records/'桌面录屏.json')
        actions=read(BUILD/'windows-actions.json')
        if actions['portable_sha256']!=sha(portable) or not all(actions['checks'].values()):
            raise ValueError('The command palette and desktop actions have not passed on this build')
        copy(BUILD/'windows-actions.json',records/'Windows-交互与显示.json')
        display=read(BUILD/'windows-dpi.json')
        if (display['portable_sha256']!=sha(portable) or not display['passed_regular']
                or not any(case['stress'] for case in display['cases'])
                or any(case['problems'] or case['callbacks'] or not all(k[-1] for k in case['draft_and_shortcuts'])
                       for case in display['cases'])):
            raise ValueError('Windows display or keyboard validation failed for the current build')
        copy(BUILD/'windows-dpi.json',records/'Windows-缩放检查.json')
        copy(materials/'桌面使用手册.pdf',qa/'桌面使用手册.pdf')
        for name in ('桌面首页.png','桌面核查.png','深色复核.png','证据夹.png','操作搜索.png','智能助手.png','设置外观.png'):
            copy(BUILD/'desktop-evidence'/name,qa/'界面预览'/name)
        for name in ('初稿审计.json','复核审计.json','Word作者报告.html','桌面流程验收.json'):
            copy(BUILD/'review-example'/name,qa/'Word实测样例'/name)
        code=stage/'07_开发源码'
        code.mkdir()
        build_sources(code/'论衡桌面源码.zip')
        text(stage/'从这里开始.txt',
             '论衡 LunHeng · 科研稿件预审与作者复核\n\n'
             'Windows 快速体验：把 03_免安装包 内的 ZIP 全部解压，双击论衡.exe。\n'
             '如果你使用本机已整理的交付目录，可直接双击 04_本机免安装体验/论衡.exe。\n'
             '在首页点击「核查 Word 稿例」，查看摘要 92.4% 和表 1 的 91.4，再提交配套修订稿。\n'
             '点击证据卡可切换出处，收藏后可以从证据夹引用到作者回应。在顶栏点击「搜索操作」或按 Ctrl+K 搜索。\n\n'
             '02_安装包：Windows x64 中文安装向导。\n'
             '03_免安装包：可完整解压后直接运行的 Windows x64 程序。\n'
             '05_演示与答辩：实机视频、答辩 PPTX 与 PDF、技术部署说明和生态说明。\n'
             '06_使用说明与验收：使用手册、实机样例、界面与 Windows 验收记录。\n'
             '07_开发源码：应用、样例、测试与 Windows 构建脚本。\n')
        entries={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob('*')) if p.is_file()}
        (stage/'SHA256.json').write_text(json.dumps(entries,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        upload=stage/'01_比赛提交'/NAME
        upload.parent.mkdir()
        with ZipFile(upload,'w') as z:
            for name in [*sorted(entries),'SHA256.json']:
                z.write(stage/name,name,compress_type=ZIP_STORED if name.endswith(('.zip','.deb','.pkg','.exe','.mp4','.gz','.pdf','.pptx','.png')) else ZIP_DEFLATED)
        if upload.stat().st_size>500_000_000:
            raise ValueError('Submission exceeds the size limit')
        with ZipFile(upload) as z:
            if set(z.namelist())!=set(entries)|{'SHA256.json'} or read(stage/'SHA256.json')!=json.loads(z.read('SHA256.json')):
                raise ValueError('Manifest membership mismatch')
            for name,digest in entries.items():
                with z.open(name) as stream:
                    if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:
                        raise ValueError('Archive content mismatch: '+name)
        upload.with_suffix('.zip.sha256').write_text(sha(upload)+'  '+upload.name+'\n',encoding='utf-8')
        with ZipFile(portable) as z:
            for info in z.infolist():
                parts=Path(info.filename).parts
                if not parts or '..' in parts or ':' in info.filename or '\\' in info.filename or info.filename.startswith('/'):
                    raise ValueError('Unexpected portable name')
            z.extractall(stage/'04_本机免安装体验')
            for name in z.namelist():
                p=stage/'04_本机免安装体验'/name
                if sha(p)!=hashlib.sha256(z.read(name)).hexdigest():
                    raise ValueError('Local portable extraction mismatch: '+name)
        print(json.dumps({'zip':NAME,'bytes':upload.stat().st_size,'sha256':sha(upload),'files':len(entries)+1},ensure_ascii=False))
        stage.rename(destination)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination',type=Path,default=DEST)
    build(parser.parse_args().destination.resolve())

