"""Verify, extract and actually launch the submission; keep the tested copy available to the author."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from assemble_first_release import ARCHIVE, FINAL, LIMIT, check, read, write
from release_helpers import sha


def extract_checked(archive):
    digest = sha(archive)
    check(0 < archive.stat().st_size <= LIMIT, 'ZIP exceeds the competition limit')
    check(archive.with_suffix('.zip.sha256').read_text(encoding='utf-8').strip() == digest + '  ' + archive.name,
          'ZIP checksum sidecar mismatch')
    with ZipFile(archive) as z:
        names = z.namelist()
        check(len(names) == len(set(n.casefold() for n in names)) and z.testzip() is None, 'Invalid ZIP or duplicate file')
        for name in names:
            parts = PurePosixPath(name).parts
            check(parts and not name.startswith('/') and not {'..', '.'}.intersection(parts)
                  and not any(c in name for c in (':', '\\')), 'Unexpected ZIP member: ' + name)
        manifest = json.loads(z.read('SHA256.json'))
        check(set(names) == set(manifest) | {'SHA256.json'}, 'Incomplete manifest')
        target = archive.parent / '本地测试'
        if target.exists():
            target = archive.parent / ('本地测试-' + digest[:12])
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=archive.parent, prefix='.extraction-') as scratch:
                stage = Path(scratch) / 'app'
                z.extractall(stage)
                check(all(sha(stage / name) == expected for name, expected in manifest.items()), 'Extraction mismatch')
                stage.rename(target)
        else:
            check(all((target / name).is_file() and sha(target / name) == expected for name, expected in manifest.items()),
                  'Existing test directory differs; choose a new destination for this release')
    return target, len(manifest) + 1


def inspect_browser(root, work):
    from playwright.sync_api import expect, sync_playwright
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('LUNHENG_', 'PYTHON', 'CONDA_', 'VIRTUAL_ENV'))
           and not k.upper().endswith(('API_KEY','API_TOKEN','ACCESS_TOKEN'))}
    env.update(PATH=os.environ['SystemRoot'] + '\\System32', LOCALAPPDATA=str(work), PYTHONDONTWRITEBYTECODE='1')
    proc = subprocess.Popen([str(root / '论衡.exe'), '--port', '0', '--no-browser', '--data-dir', str(work / '会话')],
                            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW, env=env)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                url = pool.submit(proc.stdout.readline).result(timeout=30).decode('utf-8').strip()
            except TimeoutError:
                proc.kill()
                raise
        check(url.startswith('http://127.0.0.1:'), 'EXE did not report a local URL')
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            try:
                page = browser.new_page(viewport={'width':1440, 'height':960})
                errors = []
                page.on('pageerror', lambda err: errors.append(str(err)))
                page.goto((root / '评审导览.html').as_uri())
                links = page.locator('a[href], img[src], video source[src]').evaluate_all(
                    """els=>els.map(e=>e.getAttribute('href')||e.getAttribute('src'))""")
                for link in links:
                    check(not urlsplit(link).scheme and (root / unquote(link)).is_file(), 'Broken guide link: ' + link)
                page.locator('video').evaluate('async v=>{v.muted=true;await v.play()}')
                page.wait_for_function("document.querySelector('video').currentTime > .15")
                video = page.locator('video').evaluate('v=>({seconds:v.duration,width:v.videoWidth,height:v.videoHeight})')
                check(0 < video['seconds'] < 180 and video['width'] > 0, 'Unplayable video')
                page.goto(url + '/?example=word')
                page.wait_for_function("state.provenance?.filename?.endsWith('.docx') && !state.locked")
                page.locator('#guide-primary').click()
                expect(page.locator('#confirmed')).to_have_text('1')
                expect(page.locator('#unverified')).to_have_text('3')
                page.locator('#guide-primary').click()
                expect(page.locator('.evidence-cell mark')).to_have_text('91.4')
                page.locator('#load-revision').click()
                page.wait_for_function('state.dirty && !state.locked')
                page.locator('#response').fill('按表 1 校对摘要。')
                page.locator('#rerun').click()
                expect(page.locator('#confirmed')).to_have_text('0')
                expect(page.locator('#resolved')).to_have_text('1')
                check(not errors, str(errors))
            finally:
                browser.close()
        cli = [str(root / 'runtime/python.exe'), '-B', '-X', 'utf8', '-m', 'prototype.cli']
        history = root / '核查记录/双版本审计.json'
        subprocess.run(cli + ['verify', str(history)], env=env, cwd=root, check=True, capture_output=True, timeout=60)
        report = work / 'replayed.html'
        subprocess.run(cli + ['report', str(history), '--html', str(report)], env=env, cwd=root,
                       check=True, capture_output=True, timeout=60)
        check(report.read_bytes() == (root / '核查记录/作者复核报告.html').read_bytes(), 'Offline report differs')
        return {'guide_links':len(links), 'video':video, 'browser_errors':errors, 'cli_report_byte_exact':True}
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        proc.stdout.close()


def verify(archive):
    archive = archive.resolve()
    root, count = extract_checked(archive)
    with tempfile.TemporaryDirectory(prefix='论衡 交付复测 ') as folder:
        work = Path(folder)
        smoke = inspect_browser(root, work)
        native_record = work / 'native.json'
        subprocess.run([str(root / 'runtime/python.exe'), '-B', '-X', 'utf8',
                        str(root / 'source/tools/verify_windows_portable.py'), str(root), '--report', str(native_record)],
                       cwd=work, capture_output=True, check=True, timeout=240)
        native = read(native_record)
        check(native['verified'] and native['resumed_after_exe_restart'] and native['model_calls'] == 0,
              'Native workflow did not pass')
    pack = {'verified_at':datetime.now(timezone.utc).isoformat(), 'zip':archive.name, 'sha256':sha(archive),
            'bytes':archive.stat().st_size, 'file_count':count, 'tested_directory':root.name,
            'browser_smoke':smoke, 'native_workflow':native}
    write(archive.parent / '解压复测.json', pack)
    print(json.dumps({k: pack[k] for k in ('zip','bytes','file_count','sha256','tested_directory')}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', nargs='?', type=Path, default=FINAL / ARCHIVE)
    verify(parser.parse_args().archive)
