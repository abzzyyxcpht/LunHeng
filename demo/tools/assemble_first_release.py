"""Assemble the Windows competition ZIP from checked application, evidence and presentation files."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from dev_snapshot import ROOT, check_contents, inventory
from release_helpers import sha, write_verified_archive

WORK = ROOT / '.local/first-release'
FINAL = ROOT.parent / '首次交付/2026-12-02'
ARCHIVE = 'openJiuwen创新大赛创意作品_不爱吃冻梨队.zip'
LIMIT = 500_000_000
TEMPLATES = ROOT / 'submission_source/first_release'
MATERIALS = {
    '论衡_项目答辩.pptx': '答辩/论衡_答辩.pptx', '论衡_项目答辩.pdf': '答辩/论衡_答辩.pdf',
    '论衡_技术方案与部署说明.pdf': '技术方案与部署说明.pdf',
}
SAMPLES = {'Word_作者复核报告.html': '作者复核报告.html', 'Word_双版本审计.json': '双版本审计.json',
           'WorkSwarm_等待作者.json': '任务等待.json', 'WorkSwarm_复核完成.json': '任务完成.json'}
SUITES = {'backend': 'prototype/tests', 'tools': 'tools/tests'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def check(value, message):
    if not value:
        raise ValueError(message)


def suite_sources(suite):
    folder = (ROOT / SUITES[suite]).parent
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(folder.rglob('*.py'))
            if '__pycache__' not in p.parts}


def run_suite(suite):
    # A failing or interrupted run cannot be consumed as a new validation.
    qa = WORK / 'qa'
    qa.mkdir(exist_ok=True, parents=True)
    report = qa / (suite + '.json')
    report.unlink(missing_ok=True)
    before = suite_sources(suite)
    args = ['-B', '-X', 'utf8', '-m', 'unittest', 'discover', '-s', SUITES[suite], '-q']
    result = subprocess.run([sys.executable, *args], cwd=ROOT, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                            capture_output=True, text=True, encoding='utf-8', errors='replace')
    output = (result.stdout + result.stderr).replace('\r', '')
    found = re.search(r'^Ran (\d+) tests? in ([\d.]+)s$', output, re.M)
    if result.returncode or not found or not re.search(r'^OK\s*$', output, re.M):
        raise RuntimeError(suite + ' validation failed:\n' + output[-5000:])
    check(before == suite_sources(suite), suite + ' sources changed during the run')
    record = {'passed': int(found[1]), 'seconds': float(found[2]), 'arguments': args,
              'source_sha256': before, 'completed_at': datetime.now(timezone.utc).isoformat()}
    write(report, record)
    print(suite, record['passed'], flush=True)


def write_ecosystem_pdf(target):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        try:
            page = browser.new_page()
            page.goto((TEMPLATES / '生态使用与贡献说明.html').as_uri())
            page.evaluate('document.fonts.ready')
            page.pdf(path=str(target), prefer_css_page_size=True, print_background=True)
        finally:
            browser.close()


def check_reports(qa, portable):
    reports = {key: read(qa / (key + '.json')) for key in SUITES}
    for key, result in reports.items():
        check(result['passed'] > 0 and result['source_sha256'] == suite_sources(key), 'Stale test run: ' + key)
    browser = read(qa / 'browser.json')
    expected = {'ui', 'revision_ui', 'counterevidence_ui', 'demo_ui', 'panel_ui', 'workbench_ui'}
    check(set(browser) == {k + '_validation' for k in expected}, 'Missing browser suite')
    for key, result in browser.items():
        check(result['checks_passed'] == len(result['checks']) > 0 and not result['browser_errors']
              and result['provider_calls'] == 0 and result['source_sha256'], 'Failed browser suite: ' + key)
        check(all(sha(ROOT / p) == h for p, h in result['source_sha256'].items()), 'Stale browser run: ' + key)
    exe = read(qa / 'portable.json')
    check(exe['verified'] and exe['exe_sha256'] == sha(portable / '论衡.exe') and exe['resumed_after_exe_restart']
          and exe['final_status'] == 'completed' and exe['model_calls'] == 0
          and exe['source_quickstart_sha256'] == sha(ROOT / 'quickstart.py')
          and exe['runtime_lock_sha256'] == sha(ROOT / 'tools/windows_portable/runtime-lock.json'),
          'The portable runtime has not passed its current acceptance checks')
    return reports, browser, exe


def assemble(destination):
    from pypdf import PdfReader
    sys.path.insert(0, str(ROOT))
    from prototype.audit_io import import_audit
    from prototype.report_export import build_author_report

    qa, materials, portable = (WORK / name for name in ('qa', 'materials', 'windows'))
    reports, browser, exe = check_reports(qa, portable)
    video = read(qa / '演示视频验收.json')
    mp4 = materials / video['file']
    check(video['full_decode'] and video['author_report_cli_byte_equivalent']
          and 0 < video['container_duration_seconds'] < 180 and sha(mp4) == video['sha256'], 'Unverified video')
    prior, finished = (read(qa / name) for name in ('WorkSwarm_等待作者.json', 'WorkSwarm_复核完成.json'))
    check(prior['run_id'] == finished['run_id'] and prior['status'] == 'awaiting_author'
          and finished['status'] == 'completed', 'Workflow recording is not one completed task')
    payload = import_audit(read(qa / 'Word_双版本审计.json'))
    check(len(payload['history']) == 2 and payload['review']['summary']['resolved'] == 1 and
          build_author_report(payload)['html'].encode('utf-8') == (qa / 'Word_作者复核报告.html').read_bytes(),
          'Saved report does not match the signed Word review history')
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.first-release-', dir=WORK) as temp:
        stage = Path(temp)
        def copy(source, name):
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)
        copy(portable / '论衡.exe', '论衡.exe')
        shutil.copytree(portable / 'runtime', stage / 'runtime')
        source_files = set(inventory(ROOT))
        source_files.update(p.relative_to(ROOT).as_posix() for p in (ROOT / 'tools/windows_portable').iterdir() if p.is_file())
        for name in sorted(source_files):
            data = (ROOT / name).read_bytes()
            check_contents(name, data)
            if name.startswith(('prototype/', 'config/', 'examples/')) or name == 'quickstart.py':
                check((portable / 'source' / name).read_bytes() == data,
                      'Portable source changed after testing: ' + name)
            copy(ROOT / name, 'source/' + name)
        copy(ROOT / 'LICENSE', 'LICENSE')
        copy(TEMPLATES / '评审导览.html', '评审导览.html')
        (stage / '本地测试.txt').write_text((TEMPLATES / '本地测试.txt').read_text(encoding='utf-8'),
                                          encoding='utf-8-sig', newline='\r\n')
        copy(mp4, '演示视频.mp4')
        for name, delivery in MATERIALS.items():
            copy(materials / name, delivery)
        write_ecosystem_pdf(stage / '生态使用与贡献说明.pdf')
        for name, delivery in SAMPLES.items():
            copy(qa / name, '核查记录/' + delivery)
        copy(ROOT / 'output/DEMO_多角色评审团真实运行记录.json', '核查记录/历史模型样例.json')
        copy(ROOT / 'evidence/release/material_facts.json', '核查记录/历史冻结集统计_20261106.json')
        for name in ('browser.json', 'portable.json', '演示视频验收.json'):
            copy(qa / name, '核查记录/' + name)
        for key in SUITES:
            copy(qa / (key + '.json'), '核查记录/' + key + '.json')
        with ZipFile(stage / MATERIALS['论衡_项目答辩.pptx']) as deck:
            check(deck.testzip() is None, 'Damaged PPTX')
            slide_count = sum(bool(re.fullmatch(r'ppt/slides/slide\d+\.xml', n)) for n in deck.namelist())
        page_counts = {name: len(PdfReader(stage / name).pages) for name in
                       ('答辩/论衡_答辩.pdf', '技术方案与部署说明.pdf', '生态使用与贡献说明.pdf')}
        check(slide_count == page_counts['答辩/论衡_答辩.pdf'] > 0 and min(page_counts.values()) > 0, 'Presentation page mismatch')
        summary = {'checked_at': datetime.now(timezone.utc).isoformat(), 'backend_tests': reports['backend']['passed'],
                   'tool_tests': reports['tools']['passed'], 'browser_checks': sum(v['checks_passed'] for v in browser.values()),
                   'browser_errors': 0, 'browser_provider_calls': 0, 'portable_exe_sha256': exe['exe_sha256'],
                   'portable_runtime': exe['swarmflow'], 'task_run_id': finished['run_id'],
                   'word_review_versions': [r['summary'] for r in payload['history']],
                   'video_seconds': video['container_duration_seconds'], 'video_sha256': video['sha256'],
                   'slides': slide_count, 'pdf_pages': page_counts,
                   'history_note': '历史模型样例来自 2026-10 的已归档运行，本轮 Word 流程无模型调用。'}
        write(stage / '核查记录/本轮验收.json', summary)
        manifest = {p.relative_to(stage).as_posix(): sha(p) for p in sorted(stage.rglob('*')) if p.is_file()}
        write(stage / 'SHA256.json', manifest)
        result = write_verified_archive(stage, destination / ARCHIVE, manifest, max_bytes=LIMIT)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['test', 'assemble'])
    parser.add_argument('--destination', type=Path, default=FINAL)
    args = parser.parse_args()
    if args.command == 'test':
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(run_suite, SUITES))
    else:
        assemble(args.destination.resolve())
