"""在 1920×1080 Chrome 中实录真实源稿、修订、报告与 SwarmFlow 恢复。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import wave

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from prototype.server import create_server
from tools.media import ffmpeg_binary
PROJECT = ROOT / 'prototype/data/real_sources/dev/2105-03011'
SCENES = [
    ('稿件', '论衡面向科研作者投稿前自查。下面从真实开放许可的多文件论文工程开始，所有核查在本机运行。'),
    ('核查', '导入 QASPER 源工程和明确加入的合成探针。程序读取正文与表格，发现同一个准确率在两处不一致。'),
    ('证据', '打开目标工单并选择正文依据。可以看到具体来源文件和行号，另一处则定位到表格单元格。'),
    ('修订', '载入修复副本并提交作者回应。只有材料真正改变，目标工单才关闭，其余待核实事项继续保留。'),
    ('报告', '作者报告保存行动清单、修订依据和两版摘录，审计记录可以离线校验和重放。'),
    ('作者任务', '再次从缺陷稿启动真实 SwarmFlow 作者任务。五类规则并行执行后，流程在人工关口等待。'),
    ('恢复', '向同一任务提交修复材料和回应。原生运行编号保持不变，恢复后完成定向复核。'),
]


def narration_hold_ms(seconds, minimum_ms=2500, tail_ms=600):
    """让当前场景至少等到旁白结束并留出短暂阅读时间。"""
    if seconds < 0 or minimum_ms < 0 or tail_ms < 0:
        raise ValueError('旁白与停留时间不能为负。')
    return max(minimum_ms, round(seconds * 1000) + tail_ms)


def wav_seconds(path):
    with wave.open(str(path), 'rb') as stream:
        return stream.getnframes() / stream.getframerate()


def record(base):
    base = Path(base).resolve()
    materials, shots = base / 'materials', base / 'desktop-evidence'
    materials.mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    ffmpeg = ffmpeg_binary()
    with tempfile.TemporaryDirectory(prefix='lunheng-web-film-') as directory:
        work = Path(directory)
        (work / 'voices.json').write_text(json.dumps(
            [{'id': str(index), 'text': scene[1]} for index, scene in enumerate(SCENES)], ensure_ascii=False),
            encoding='utf-8')
        subprocess.run(['powershell', '-NoProfile', '-File', str(ROOT / 'tools/create_narration.ps1'),
                        '-SceneFile', str(work / 'voices.json'), '-OutputDir', str(work)],
                       check=True, stdout=subprocess.DEVNULL, timeout=240)
        holds = [narration_hold_ms(wav_seconds(work / f'{index}.wav')) for index in range(len(SCENES))]
        server = create_server(0, 'offline-rules', db_path=work / 'sessions.sqlite3')
        from threading import Thread
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        marks, events, errors, model_requests = [], [], [], []
        try:
            with sync_playwright() as playwright:
                context = playwright.chromium.launch(channel='chrome', headless=True).new_context(
                    viewport={'width': 1920, 'height': 1080},
                    record_video_dir=str(work / 'video'),
                    record_video_size={'width': 1920, 'height': 1080},
                )
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda request: model_requests.append(request.url)
                        if request.url.endswith(('/api/semantic', '/api/expert-panel', '/api/claim-extraction')) else None)

                def scene_mark(index, name):
                    page.wait_for_timeout(800)
                    marks.append(time.monotonic())
                    page.screenshot(path=str(shots / f'{index:02d}-{name}.png'))
                    page.wait_for_timeout(holds[index])

                page.goto(f'http://127.0.0.1:{server.server_port}')
                page.wait_for_function('state.input && !state.locked')
                scene_mark(0, '稿件')

                page.locator('#import-document').set_input_files(str(PROJECT / 'mutated.zip'))
                expect(page.locator('#review-title')).to_have_text(
                    'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers')
                page.locator('#run-review').click()
                expect(page.locator('#confirmed')).to_have_text('1')
                scene_mark(1, '核查')

                finding = page.locator('[data-finding="ledger.table_conflict.accuracy.test.auditprobe"]')
                if not finding.locator('details').evaluate('(details) => details.open'):
                    finding.locator('summary').click()
                finding.locator('[data-anchor]').nth(1).click()
                expect(page.locator('#review-tab')).to_contain_text('lh_audit_probe.tex')
                scene_mark(2, '证据')

                page.locator('#revision-files').set_input_files(str(PROJECT / 'repaired.zip'))
                page.locator('#response').fill('修复合成探针。')
                page.locator('#rerun').click()
                expect(page.locator('#resolved')).to_have_text('1')
                scene_mark(3, '修订')

                page.locator('#step-report').click()
                expect(page.locator('#report-preview')).to_be_visible()
                scene_mark(4, '报告')

                page.locator('#close-report-preview').click()
                page.locator('#import-document').set_input_files(str(PROJECT / 'mutated.zip'))
                page.locator('#run-review').click()
                expect(page.locator('#confirmed')).to_have_text('1')
                page.locator('[data-tab="workflow"]').click()
                page.wait_for_function('authorFlow.runtime?.available === true', timeout=90000)
                page.locator('#workflow-start').click()
                page.wait_for_function('authorFlow.run?.status === "awaiting_author" && !authorFlow.busy', timeout=120000)
                first = page.evaluate('authorFlow.run')
                scene_mark(5, '作者任务')
                events.append({'state': 'awaiting_author', 'id': first['run_id'], 'events': len(first['events'])})

                page.locator('[data-tab="review"]').click()
                page.locator('#import-document').set_input_files(str(PROJECT / 'repaired.zip'))
                page.locator('[data-tab="workflow"]').click()
                page.locator('#workflow-use-current').check()
                page.locator('#workflow-response').fill('提交修复后的真实源稿工程。')
                page.locator('#workflow-respond').click()
                page.wait_for_function('authorFlow.run?.status === "completed" && !authorFlow.busy', timeout=120000)
                done = page.evaluate('authorFlow.run')
                assert done['run_id'] == first['run_id']
                assert 'ledger.table_conflict.accuracy.test.auditprobe' in done['review']['rebuttal']['closed_ids']
                scene_mark(6, '恢复')
                events.append({'state': 'completed', 'id': done['run_id'], 'events': len(done['events'])})
                context.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        if errors or model_requests:
            raise ValueError(f'录屏出现浏览器错误或模型请求：{errors} / {model_requests}')

        raw = next((work / 'video').glob('*.webm'))
        origin = marks[0]
        inputs, filters = [], []
        for index in range(len(SCENES)):
            inputs += ['-i', str(work / f'{index}.wav')]
            delay = max(0, round((marks[index] - origin) * 1000))
            filters.append(f'[{index + 1}:a]adelay={delay}:all=1[a{index}]')
        filters.append(''.join(f'[a{index}]' for index in range(len(SCENES))) +
                       f'amix=inputs={len(SCENES)}:normalize=0:dropout_transition=0[aout]')
        output = materials / 'demo_video.mp4'
        subprocess.run([ffmpeg, '-loglevel', 'error', '-y', '-i', str(raw), *inputs,
                        '-filter_complex', ';'.join(filters), '-map', '0:v:0', '-map', '[aout]',
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(output)],
                       check=True, timeout=300)
        subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(output), '-f', 'null', '-'],
                       check=True, timeout=180)
        info = subprocess.run([ffmpeg, '-hide_banner', '-i', str(output)], capture_output=True).stderr.decode('utf-8', 'replace')
        match = re.search(r'Duration: (\d+):(\d+):([\d.]+)', info)
        seconds = int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3])
        if not (0 < seconds < 300 and 'Video: h264' in info and '1920x1080' in info and 'Audio: aac' in info):
            raise ValueError('录制的视频格式、1080P 或时长不合格。')
        result = {
            'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'seconds': seconds,
            'dimensions': [1920, 1080], 'scenes': [scene[0] for scene in SCENES],
            'actual_browser_recording': 'Chrome 1920x1080 / Playwright record_video',
            'real_multi_file_project': 'QASPER 2105.03011v1 + labeled synthetic AuditProbe',
            'real_project_revision_closed': True, 'native_workflow': events,
            'browser_errors': errors, 'provider_calls': len(model_requests),
            'narration': 'Windows SAPI natural-rate scene narration',
            'scene_holds_ms': holds, 'full_video_decode': True,
            'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
        }
        (shots / 'desktop-recording.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                                                       encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / '.local/final-release')
    args = parser.parse_args()
    record(args.out)
