"""在 1920×1080 Chrome 中实录论衡（LunHeng）旗舰工作台全流程：
真实多文件 LaTeX 源稿预审 → 逐字定位与 2 跳证据图谱/SVG 总览 → 修订闭环与报告
→ openJiuwen ReAct 自主调查抽屉 + VerbatimEvidenceRail → WorkSwarm 双轨蜂群 Swarm Arena
→ 多协议模型引擎 + LLMCallOperator 经验演进 Diff → Obsidian Atelier 深色主题收尾。
含中文语音解说与底部同步字幕，输出 1080P H.264/AAC MP4 及全场景高清截图。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time
import wave

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from prototype.server import create_server
from tools.media import ffmpeg_binary

QASPER = ROOT / 'prototype/data/real_sources/dev/2105-03011'
CASIMIR = ROOT / 'prototype/data/real_sources/holdout/2403-00241'

SCENES = [
    ('稿件预审', '这是论衡，科研作者的投稿前自查工作台。我们在公开论文 QASPER 的副本里加入一个已知数值冲突，用它检验核查与修复。工单保留原稿文件和行号。'),
    ('证据与质量', '从工单点进原文，定位到探针所在的表格。图谱连接工单、段落和来源文件，质量总览给出覆盖率的分子与分母。缺少的证据仍需作者补充。'),
    ('修订与报告', '现在提交修复后的工程和作者回应。同一项探针经规则复核转为已解决，其他待核实事项保留在报告里，可逐项追溯。'),
    ('限定词调查', '第二份材料是公开论文 CASIMIR 原始工程。三千七百三十三和一千零六十二分别描述两个测试子集。这里运行本地调查，作者可以在原句中核对限定词；模型建议不会自动关闭工单。'),
    ('多角色交接', '这里启动离线演练。候选发言来自测试角色，框架实际执行证据检查和状态写入。运行停在作者关口。填写意见，恢复同一次运行，保留原有分歧。'),
    ('经验审签', '为这次子集混淆记录一条审稿经验。系统展示待审签的变更文本。作者决定是否采用，已批准的经验也可以回滚。'),
    ('继续工作', '再看 openJiuwen 生态、护栏与 V7 四标签基准安全中心：七项核心能力与六类 v2.0.0 跨领域资产实时可见，护栏沙盒与十八项安全不变量现场验证。切换深色主题并用命令面板随时回到工作现场。'),
]
CAPTIONS = [
    'QASPER 开放源稿的受控副本  ·  数值探针由团队加入',
    '工单 → 原稿位置 → 来源文件  ·  五维核查轮廓与覆盖率',
    '提交修复工程与作者回应  ·  规则重新核查并生成报告',
    'CASIMIR 原始工程  ·  本次为本地调查，未调用外部模型',
    'WorkSwarm 双轨拓扑与离线演练  ·  逐字闸门与 WAL 人工关口',
    '经验记忆 → 变更对照 → 作者审签',
    'openJiuwen 生态护栏、V7 四标签基准与 18/18 安全审计  ·  曜石深色主题',
]


def narration_hold_ms(seconds: float, minimum_ms: int = 2800, tail_ms: int = 750) -> int:
    return max(minimum_ms, round(seconds * 1000) + tail_ms)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), 'rb') as stream:
        return stream.getnframes() / stream.getframerate()


def _install_subtitle_bar(page):
    page.evaluate("""() => {
      if (document.getElementById('lh-demo-sub')) return;
      const el = document.createElement('div');
      el.id = 'lh-demo-sub';
      Object.assign(el.style, {
        position: 'fixed', left: '50%', bottom: '22px', transform: 'translateX(-50%)',
        zIndex: '99999', maxWidth: '78vw', padding: '10px 22px', borderRadius: '12px',
        background: 'rgba(15, 23, 42, 0.88)', color: '#f8fafc',
        font: '500 18px/1.55 "Microsoft YaHei UI", "PingFang SC", sans-serif',
        boxShadow: '0 10px 28px rgba(0,0,0,0.35)', textAlign: 'center',
        letterSpacing: '0.01em', pointerEvents: 'none', display: 'none',
        border: '1px solid rgba(255,255,255,0.14)', backdropFilter: 'blur(8px)'
      });
      document.body.appendChild(el);
    }""")


def _set_subtitle(page, text: str | None):
    page.evaluate("""(msg) => {
      const el = document.getElementById('lh-demo-sub');
      if (!el) return;
      if (!msg) { el.style.display = 'none'; el.textContent = ''; }
      else { el.textContent = msg; el.style.display = 'block'; }
    }""", text)


def _hide_toast(page):
    page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.classList.remove('show'); }")


def embed_captions(base: Path, result: dict):
    """Supply timed Chinese captions to players independently of the recorded application's dialogs."""
    output = base/'materials/demo_video.mp4'
    if result.get('subtitle_track') and hashlib.sha256(output.read_bytes()).hexdigest() == result['sha256']:
        return result
    ffmpeg = ffmpeg_binary()
    def stamp(seconds):
        ms=round(seconds*1000)
        return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='caption-mux-') as where:
        folder=Path(where)
        caption_file=folder/'captions.srt'
        cues=[]
        for i,cue in enumerate(result['narration'],1):
            begin=cue['offset_s']; end=min(result['seconds'], begin+cue['voice_s']+.2)
            cues.append(f'{i}\n{stamp(begin)} --> {stamp(end)}\n{cue["caption"]}\n')
        caption_file.write_text('\n'.join(cues),encoding='utf-8')
        edit=folder/'captioned.mp4'
        subprocess.run([ffmpeg,'-v','error','-i',str(output),'-i',str(caption_file),'-map','0:v:0',
                        '-map','0:a:0','-map','1:0','-c:v','copy','-c:a','copy','-c:s','mov_text',
                        '-metadata:s:s:0','language=zho','-disposition:s:0','0','-movflags','+faststart',str(edit)],
                       check=True,timeout=90)
        edit.replace(output)
    result.update(subtitle_track='zho / mov_text / seven timed scene summaries',
                  bytes=output.stat().st_size,sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    (base/'desktop-evidence/desktop-recording.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    return result


def finish_recording(base: Path, result: dict):
    """Cut only silent portions of waits between scene narrations; preserve visible arrival and response."""
    shot_dir = base / 'desktop-evidence'
    output = base / 'materials/demo_video.mp4'
    if 'idle_waits_removed' in result:
        return result
    ffmpeg = ffmpeg_binary()
    cues = result['narration']
    total = result['seconds']
    cuts = []
    for left, right in zip(cues, cues[1:]):
        # Keep both the actionable transition and the refreshed result on screen.
        start = round(left['offset_s'] + left['voice_s'] + 4, 2)
        end = round(right['offset_s'] - 4, 2)
        if end - start > 5:
            cuts.append((start, end))
    if cuts:
        intervals = list(zip([0] + [e for _, e in cuts], [s for s, _ in cuts] + [total]))
        filters = []
        for i, (start, end) in enumerate(intervals):
            filters.append(f'[0:v]trim=start={start}:end={end},setpts=PTS-STARTPTS[v{i}]')
            filters.append(f'[0:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{i}]')
        streams = ''.join(f'[v{i}][a{i}]' for i in range(len(intervals)))
        filters.append(f'{streams}concat=n={len(intervals)}:v=1:a=1[v][a]')
        with tempfile.TemporaryDirectory(dir=output.parent, prefix='film-cut-') as folder:
            edit = Path(folder) / 'edited.mp4'
            subprocess.run([ffmpeg,'-v','error','-i',str(output),'-filter_complex',';'.join(filters),
                            '-map','[v]','-map','[a]','-c:v','libx264','-crf','18','-preset','veryfast',
                            '-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(edit)],
                           check=True,timeout=480)
            subprocess.run([ffmpeg,'-v','error','-xerror','-i',str(edit),'-f','null','-'],check=True,timeout=240)
            edit.replace(output)
        for cue in cues:
            t = cue['offset_s']
            cue['offset_s'] = round(t - sum(b-a for a,b in cuts if b <= t), 2)
    info = subprocess.run([ffmpeg,'-hide_banner','-i',str(output)],capture_output=True).stderr.decode('utf-8','replace')
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)',info)
    seconds = int(m[1])*3600 + int(m[2])*60 + float(m[3])
    if not (0 < seconds < 180 and 'Video: h264' in info and '1920x1080' in info and 'Audio: aac' in info):
        raise ValueError('最终成片不符合 1080P、H.264/AAC、三分钟以内验收条件')
    result.update(seconds=round(seconds,2), uncut_seconds=total, idle_waits_removed=cuts,
                  bytes=output.stat().st_size, sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    (shot_dir/'desktop-recording.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n','utf8')
    return result


def record(base: Path):
    base = Path(base).resolve()
    materials, shots = base / 'materials', base / 'desktop-evidence'
    materials.mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    ffmpeg = ffmpeg_binary()
    actions = []

    with tempfile.TemporaryDirectory(prefix='lunheng-grand-film-') as directory:
        work = Path(directory)
        (work / 'voices.json').write_text(
            json.dumps([{'id': str(i), 'text': s[1]} for i, s in enumerate(SCENES)], ensure_ascii=False),
            encoding='utf-8',
        )
        subprocess.run(
            ['powershell', '-NoProfile', '-File', str(ROOT / 'tools/create_narration.ps1'),
             '-SceneFile', str(work / 'voices.json'), '-OutputDir', str(work)],
            check=True, stdout=subprocess.DEVNULL, timeout=240,
        )
        holds = [narration_hold_ms(wav_seconds(work / f'{i}.wav')) for i in range(len(SCENES))]

        server = create_server(0, 'offline-rules', db_path=work / 'sessions.sqlite3')
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        marks, errors = [], []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                context = browser.new_context(
                    viewport={'width': 1920, 'height': 1080},
                    record_video_dir=str(work / 'video'),
                    record_video_size={'width': 1920, 'height': 1080},
                )
                recording_start = time.monotonic()
                page = context.new_page()
                def inspect_request(route):
                    request = route.request
                    if request.method == 'POST' and '/api/' in request.url:
                        path = request.url.split('/api/', 1)[1]
                        data = request.post_data_json or {}
                        if path == 'agent/investigate' and data.get('allow_model'):
                            route.abort(); raise RuntimeError('演示只允许本地调查')
                        if path == 'agentic-workflow/start' and not data.get('mock_mode'):
                            route.abort(); raise RuntimeError('演示只允许标注的离线演练')
                        if path in {'semantic','references','expert-panel','model-test','model-config','claim-extraction'}:
                            route.abort(); raise RuntimeError('演示未授权外部调用')
                        actions.append(path)
                    route.continue_()
                page.route('**/api/**', inspect_request)
                page.on('pageerror', lambda err: errors.append(str(err)))

                def capture_scene(idx: int, label: str, *, extra_action=None):
                    page.wait_for_timeout(450)
                    _hide_toast(page)
                    _set_subtitle(page, None)
                    page.wait_for_timeout(120)
                    page.screenshot(path=str(shots / f'{idx:02d}-{label}.png'))
                    _set_subtitle(page, CAPTIONS[idx])
                    marks.append(time.monotonic())
                    if extra_action:
                        extra_action(holds[idx])
                    else:
                        page.wait_for_timeout(holds[idx])

                page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='networkidle')
                page.wait_for_function('state.input && !state.locked', timeout=20000)
                _install_subtitle_bar(page)

                # Scene 0: Import real QASPER multi-file LaTeX ZIP & deterministic review
                page.locator('#import-document').set_input_files(str(QASPER / 'mutated.zip'))
                expect(page.locator('#review-title')).to_have_text(
                    'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
                    timeout=20000,
                )
                page.locator('#run-review').click()
                expect(page.locator('#confirmed')).to_have_text('1', timeout=20000)
                capture_scene(0, '旗舰工作台与真实源稿')

                # Scene 1: Locate verbatim evidence -> Evidence Graph hover focus -> Quality Overview rings
                if page.locator('#toggle-reading').count():
                    page.locator('#toggle-reading').click()
                    page.wait_for_timeout(600)
                    page.screenshot(path=str(shots / 'workspace.png'))
                finding = page.locator('[data-finding="ledger.table_conflict.accuracy.test.auditprobe"]')
                if not finding.locator('details').evaluate('(d) => d.open'):
                    finding.locator('summary').click()
                finding.locator('[data-anchor]').nth(1).click()
                expect(page.locator('#review-tab')).to_contain_text('lh_audit_probe.tex')
                page.wait_for_timeout(600)
                page.screenshot(path=str(shots / 'source.png'))
                if page.locator('#review-tab.reading-mode').count():
                    page.locator('#toggle-reading').click()
                page.locator('.sidebar [data-tab="graph"]').click()
                page.wait_for_selector('#graph-canvas .graph-svg', timeout=15000)
                page.wait_for_timeout(350)
                page.locator('#graph-canvas .g-finding').first.hover()
                page.wait_for_timeout(250)

                def _scene1_tour(ms: int):
                    half = max(1800, ms // 2)
                    page.wait_for_timeout(half)
                    page.locator('.sidebar [data-tab="overview"]').click()
                    page.wait_for_selector('#overview-body .kpi-ring', timeout=15000)
                    page.wait_for_timeout(250)
                    _hide_toast(page)
                    _set_subtitle(page, None)
                    page.screenshot(path=str(shots / '01b-质量总览环形仪.png'))
                    _set_subtitle(page, CAPTIONS[1])
                    page.wait_for_timeout(max(1200, ms - half))

                capture_scene(1, '逐字证据与聚焦图谱', extra_action=_scene1_tour)

                # Scene 2: Revision closure & publication-grade author report
                page.locator('.sidebar [data-tab="review"]').click()
                page.locator('#revision-files').set_input_files(str(QASPER / 'repaired.zip'))
                page.locator('#response').fill('修复正文与实验表格中的合成探针准确率冲突。')
                page.locator('#rerun').click()
                expect(page.locator('#resolved')).to_have_text('1', timeout=20000)
                page.evaluate('window.scrollTo(0, 0)')
                page.wait_for_timeout(300)
                page.locator('#step-report').click()
                expect(page.frame_locator('#report-preview-frame').locator('h1')).to_be_visible()
                capture_scene(2, '修订闭环与作者报告')
                page.locator('#close-report-preview').click()

                # Scene 3: CASIMIR + ReAct Investigator Slide-over Drawer + VerbatimEvidenceRail (real verbatim citation!)
                page.locator('#import-document').set_input_files(str(CASIMIR / 'original.zip'))
                page.wait_for_function(
                    "() => document.querySelector('#review-title')?.textContent?.includes('CASIMIR')",
                    timeout=20000,
                )
                page.locator('#run-review').click()
                page.wait_for_selector('#findings .finding-ai-btn', timeout=20000)
                page.evaluate('window.scrollTo(0, 0)')
                page.locator('[data-finding="ledger.count_conflict.sample.test"] .finding-ai-btn').click()
                page.wait_for_selector('#investigator-drawer.open .inv-cit-chip', timeout=20000)
                capture_scene(3, 'ReAct自主调查与逐字护栏')
                page.locator('#close-investigator').click()
                page.wait_for_timeout(250)

                # Scene 4: WorkSwarm Dual-Track Swarm Arena (verbatim gate quarantine + one-vote veto + live WAL resume!)
                page.locator('.sidebar [data-tab="workflow"]').click()
                page.wait_for_selector('#swarm-arena-start-mock', timeout=15000)
                page.locator('#swarm-arena-start-mock').click()
                page.wait_for_selector('#swarm-arena-body .swarm-dispute-card', timeout=95000)
                quarantine = page.locator('#swarm-arena-body .swarm-quarantine-box summary')
                if quarantine.count():
                    quarantine.first.click()
                page.evaluate('window.scrollTo(0, 0)')

                def _scene4_wal_resume(ms: int):
                    half = max(2400, ms // 2)
                    page.wait_for_timeout(half)
                    response = '我已核对 CASIMIR 正文 PG1-P63：large test 对应 3,733 对，small test 对应 1,062 对。两个数值属于不同子集。本次仅提供核对意见，保留原审查与待核实项。'
                    author_input = page.locator('#swarm-arena-response')
                    page.locator('#swarm-arena-human [data-stance="0"]').click()
                    if author_input.input_value():
                        raise ValueError('作者意见输入应由用户自己填写')
                    author_input.fill(response)
                    expect(author_input).to_have_value(response)
                    author_input.scroll_into_view_if_needed()
                    page.wait_for_timeout(950)
                    try:
                        with page.expect_request(lambda req: req.url.endswith('/api/agentic-workflow/respond'), timeout=6000):
                            page.locator('#swarm-arena-resume').click()
                        page.wait_for_selector('#swarm-arena-body .swarm-wal-complete-banner', timeout=90000)
                    except Exception as exc:
                        let_status = page.locator('#swarm-arena-status').inner_text()
                        raise RuntimeError(f'作者回应后未确认恢复。界面：{let_status}；JS：{errors}') from exc
                    page.screenshot(path=str(shots / 'resume.png'))
                    page.wait_for_timeout(max(1200, ms - half))

                capture_scene(4, 'WorkSwarm双轨协同蜂群', extra_action=_scene4_wal_resume)

                # Scene 5: Multi-Protocol Model Engine + Experience Evolution Studio
                page.locator('.sidebar [data-tab="settings"]').click()
                page.wait_for_selector('#model-preset-grid .preset-card', timeout=15000)
                page.fill('#exp-title', 'CASIMIR large/small 子集规模限定')
                page.fill('#exp-pattern', 'large test encompasses 3,733 ... small test encompasses 1,062')
                page.fill('#exp-guidance', '核查测试集样本量时须区分 large test 与 small test，避免误合并。')
                page.click('#exp-add')
                page.wait_for_selector('#exp-list .exp-card', timeout=15000)
                page.click('#exp-evolve')
                page.wait_for_selector('#evo-list .evo-card', timeout=15000)
                page.evaluate('window.scrollTo(0, 220)')
                capture_scene(5, '多协议引擎与自演进工作室')

                # Scene 6: openJiuwen Ecosystem Hub & Live VerbatimEvidenceRail Sandbox -> 1-click Obsidian Atelier Dark Mode finale!
                page.locator('.sidebar [data-tab="ecosystem"]').click()
                page.wait_for_selector('#rail-sb-result .rail-verdict.is-intercepted', timeout=15000)
                page.evaluate('window.scrollTo(0, 0)')
                page.wait_for_timeout(350)
                _hide_toast(page)
                _set_subtitle(page, None)
                page.screenshot(path=str(shots / '05b-openJiuwen生态与护栏沙盒.png'))

                def _scene6_eco_and_dark(ms: int):
                    first_part = max(3200, int(ms * 0.56))
                    page.wait_for_timeout(first_part)
                    page.click('#quick-theme-toggle')
                    page.wait_for_timeout(300)
                    _hide_toast(page)
                    _set_subtitle(page, None)
                    page.screenshot(path=str(shots / '06a-设置页深色主题.png'))
                    page.locator('.sidebar [data-tab="review"]').click()
                    page.evaluate('window.scrollTo(0, 0)')
                    page.locator('#open-palette').click()
                    page.locator('#palette-input').fill('CASIMIR')
                    expect(page.locator('#palette-results')).to_contain_text('CASIMIR')
                    page.wait_for_timeout(250)
                    page.screenshot(path=str(shots / '06-曜石深色主题收尾.png'))
                    _set_subtitle(page, CAPTIONS[6])
                    page.wait_for_timeout(max(1400, ms - first_part))

                capture_scene(6, 'openJiuwen生态与曜石深色收尾', extra_action=_scene6_eco_and_dark)

                context.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        if errors:
            raise ValueError(f'录屏出现 JS 错误：{errors}')

        raw = next((work / 'video').glob('*.webm'))
        origin = marks[0]
        # Playwright records the actions preceding scene one as well. Trim that pre-roll
        # so the first narration starts with its actual on-screen caption.
        pre_roll = max(0, origin - recording_start)
        inputs, filters = [], []
        for idx in range(len(SCENES)):
            inputs += ['-i', str(work / f'{idx}.wav')]
            delay = max(0, round((marks[idx] - origin) * 1000))
            filters.append(f'[{idx + 1}:a]adelay={delay}:all=1[a{idx}]')
        filters.append(
            ''.join(f'[a{i}]' for i in range(len(SCENES)))
            + f'amix=inputs={len(SCENES)}:normalize=0:dropout_transition=0[aout]'
        )
        output = materials / 'demo_video.mp4'
        subprocess.run(
            [ffmpeg, '-loglevel', 'error', '-y', '-ss', str(round(pre_roll, 3)), '-i', str(raw), *inputs,
             '-filter_complex', ';'.join(filters), '-map', '0:v:0', '-map', '[aout]',
             '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(output)],
            check=True, timeout=300,
        )
        subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(output), '-f', 'null', '-'],
                       check=True, timeout=180)
        info = subprocess.run([ffmpeg, '-hide_banner', '-i', str(output)], capture_output=True).stderr.decode('utf-8', 'replace')
        match = re.search(r'Duration: (\d+):(\d+):([\d.]+)', info)
        seconds = int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3])
        if not (0 < seconds and 'Video: h264' in info and '1920x1080' in info and 'Audio: aac' in info):
            raise ValueError('录制的视频格式、1080P 或时长不合格。')

        result = {
            'checked_at_utc': datetime.now(timezone.utc).isoformat(),
            'seconds': round(seconds, 2),
            'dimensions': [1920, 1080],
            'scenes': [s[0] for s in SCENES],
            'actual_browser_recording': 'Chromium 1920x1080 / Playwright record_video + burned subtitles + SAPI narration',
            'real_project_revision_closed': True,
            'revision_fixture': 'QASPER mutated.zip → repaired.zip (team-injected numeric probe)',
            'inspection_fixture': 'CASIMIR original.zip, unmodified',
            'source_file_hashes': {name:hashlib.sha256((ROOT/'prototype'/name).read_bytes()).hexdigest()
                for name in ['server.py','ecosystem_telemetry.py','rebuttal_composer.py','connector_probe.py','benchmark_panel.py','patch_workbench.py','debate_matrix.py','evolution_arena.py','version_compare.py','projects_store.py','submission_readiness.py','task_planner.py','consistency_network.py','evidence_engine.py','tool_registry.py','agent_orchestrator_v6.py','v6_benchmark_suite.py','venue_templates.py','project_timeline.py','security_audit.py','multimodal_figure_engine.py','cross_paper_evidence.py','v7_planner_tools.py','v7_model_eval.py','deep_quality_engine.py','project_knowledge_space.py','v7_security_compliance.py','v7_api_bridge.py','cli.py','desktop_app.py','desktop_web.py','desktop_webview2.py','desktop_widgets.py','web/index.html','web/v5_modern.css','web/v5_reader_pro.js','web/v5_projects_hub.js','web/v5_planner_studio.js','web/v5_consistency_view.js','web/v6_evidence_intel.js','web/v6_agent_control.js','web/v6_benchmark_workbench.js','web/v6_workspace_hub.js','web/v6_reader_max.js','web/v7_flagship.css','web/v7_multimodal_reader.js','web/v7_knowledge_and_quality.js','web/v7_benchmark_dashboard.js','web/investigator.js','web/swarm_arena.js','web/experience_studio.js','web/studio_innovations.js','web/ecosystem_hub.js','web/rebuttal_studio.js','web/benchmark_view.js','web/patch_studio.js','web/debate_visualizer.js','web/evolution_arena.js','web/version_compare.js']},
            'manual_author_reply': 'PG1-P63，核对 large test 3,733 对与 small test 1,062 对；保留待核实项',
            'provider_calls': 0, 'role_output': 'offline test roles (mock_mode=true)',
            'api_actions': actions,
            'narration': [{'scene': SCENES[i][0], 'offset_s':round(mark-origin,2),
                           'voice_s':round(wav_seconds(work / f'{i}.wav'),2),
                           'caption':CAPTIONS[i]} for i,mark in enumerate(marks)],
            'browser_errors': errors,
            'full_video_decode': True,
            'bytes': output.stat().st_size,
            'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
        }
        (shots / 'desktop-recording.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )
        result = embed_captions(base, finish_recording(base, result))
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / '.local/delivery-20261212')
    args = parser.parse_args()
    record(args.out)
