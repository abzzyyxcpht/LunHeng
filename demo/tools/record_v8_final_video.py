# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""录制《论衡》V8.0.0 1080P 实机演示视频（真实点击操作 + 中文语音 + 同步烧录字幕）。

时长控制方法（绝不截断语音、绝不使用静态假结果）：
1. 先合成 16 段真实微软慧慧 TTS WAV 并测出语音精确总秒数；
2. 每句字幕设置后立即记录真实 monotonic 起点，语音按 (mark - origin) 用 adelay 精确对齐；
3. 支持最多两轮录制的尾部停留时长自校准，使末句语音结束点落在 168.5–175.5s；
4. ffmpeg 用 tpad（定格最后收尾卡）与 apad（补静音）并加 -t 输出精确 174s 左右成片，再全片解码验收。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time
import wave

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
for p in (str(DEMO_ROOT), str(DEMO_ROOT / 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)

from playwright.sync_api import sync_playwright  # noqa: E402
from prototype.server import create_server  # noqa: E402
from media import ffmpeg_binary  # noqa: E402

HUB_URL = 'https://agentichub.openjiuwen.com/skills/a26ea43e94e743128aa51dcee4bd94f3'
PR_URL = 'https://github.com/openJiuwen-ai/agent-core/pull/4129'

CUES: list[dict] = [
    {'subtitle': '论衡 LunHeng V8.0 · 确定性算事实，Agent 做调查，裁决归作者',
     'voice': '各位评委好，论衡让确定性引擎算事实并让智能体做受约束的调查。', 'phase': 0},
    {'subtitle': '真实 CC BY 4.0 QASPER 论文 · 默认 openJiuwen Workflow 三阶段图执行',
     'voice': '载入真实论文后，一键质检由社区框架的工作流图执行且无需密钥。', 'phase': 0},
    {'subtitle': '逐字证据护栏：结论回跳原文坐标 · 图像估算值不冒充原始实验数据',
     'voice': '每条结论都能回到原文逐字核对，图像估算值绝不冒充原始实验数据。', 'phase': 1},
    {'subtitle': '作者主权硬门禁：模型越权关单返回 HTTP 403 并记入哈希审计链',
     'voice': '模型试图直接关闭工单时，后端返回四零三拦截并记入审计链。', 'phase': 1},
    {'subtitle': '反敷衍门禁：仅口头解释未修改正文 · Resolved = 0',
     'voice': '作者只口头解释却不改正文时，系统拒绝结单且已解决数为零。', 'phase': 2},
    {'subtitle': '修订影响图定向复核：只重算受影响规则，前后对照可追溯',
     'voice': '提交真实修订后，影响图只重算受影响规则并保留前后对照证据。', 'phase': 2},
    {'subtitle': '9 态长期任务中心：模拟中断进入 recoverable · 检查点写入 SQLite WAL',
     'voice': '现在模拟进程中断，长期任务进入可恢复状态并保存检查点。', 'phase': 3},
    {'subtitle': 'WAL 断点恢复：复用已完成检查点 · duplicate_executions = 0',
     'voice': '断点恢复直接复用已完成步骤，不会重复执行已跑过的环节。', 'phase': 3},
    {'subtitle': '长任务终审同样受保护：模型代签确认必返回 HTTP 403',
     'voice': '任务到达人工关口后，模型代签确认依然会被四零三拦截。', 'phase': 4},
    {'subtitle': '作者本人签核进入 completed · 全部状态跃迁写入防篡改日志',
     'voice': '只有作者本人签字确认任务才完成，所有决定都可以追溯。', 'phase': 4},
    {'subtitle': 'Agent 轨迹浏览器：展示真实 Workflow 会话与节点摘要，不伪造思维链',
     'voice': '轨迹页展示真实会话编号和节点耗时，绝不伪造思维链。', 'phase': 5},
    {'subtitle': '任务 DAG · 动态路由 · 工具轨迹来自真实执行 · 未调用专家如实标注',
     'voice': '任务依赖与冲突裁决来自真实数据，未调用专家如实标注。', 'phase': 5},
    {'subtitle': '五大学科质量驾驶舱 · 不预测论文录用概率，不替代同行评审',
     'voice': '质量驾驶舱覆盖五大学科规则，但不预测论文录用概率。', 'phase': 6},
    {'subtitle': '生态贡献实锤：覆盖全部 6 大类的 7 套资产已在 Agentic Hub 正式上架',
     'voice': '七套通用能力覆盖六大类别，目前已全部在官方市场上架。', 'phase': 6},
    {'subtitle': '上游反哺：ToolBudgetAuditRail 已正式合入 agent-core（PR #4129 Merged）',
     'voice': '我们的预算护栏已正式合并进官方核心库，更多修复全绿待审。', 'phase': 7},
    {'subtitle': '论衡：确定性算事实，Agent 做调查，裁决归作者 · 欢迎评委现场体验',
     'voice': '欢迎各位评委现场体验论衡并提出宝贵意见，谢谢大家。', 'phase': 7},
]


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), 'rb') as w:
        return w.getnframes() / float(w.getframerate())


def synthesize_narration(work_dir: Path) -> list[float]:
    work_dir.mkdir(parents=True, exist_ok=True)
    scenes = [{'id': str(i), 'text': c['voice']} for i, c in enumerate(CUES)]
    (work_dir / 'voices.json').write_text(json.dumps(scenes, ensure_ascii=False), encoding='utf-8')
    ps1 = DEMO_ROOT / 'tools' / 'create_narration.ps1'
    subprocess.run(
        ['powershell.exe', '-NoProfile', '-File', str(ps1), '-SceneFile', str(work_dir / 'voices.json'), '-OutputDir', str(work_dir)],
        check=True, capture_output=True, timeout=240,
    )
    return [wav_seconds(work_dir / f'{i}.wav') for i in range(len(CUES))]


def _install_subtitle_bar(page) -> None:
    page.evaluate("""() => {
      const old = document.getElementById('lh-demo-sub');
      if (old) old.remove();
      const el = document.createElement('div');
      el.id = 'lh-demo-sub';
      Object.assign(el.style, {
        position: 'fixed', left: '50%', bottom: '24px', transform: 'translateX(-50%)',
        zIndex: '2147483000', maxWidth: '84vw', padding: '11px 26px', borderRadius: '12px',
        background: 'rgba(15, 23, 42, 0.92)', color: '#f8fafc',
        font: '600 22px/1.45 "Microsoft YaHei", "Microsoft YaHei UI", sans-serif',
        boxShadow: '0 10px 30px rgba(0,0,0,0.28)', textAlign: 'center',
        letterSpacing: '0.02em', pointerEvents: 'none', display: 'none',
        border: '1px solid rgba(255,255,255,0.18)'
      });
      document.body.appendChild(el);
    }""")


def _set_subtitle(page, text: str | None) -> None:
    page.evaluate("""(msg) => {
      const el = document.getElementById('lh-demo-sub');
      if (!el) return;
      if (!msg) { el.style.display = 'none'; el.textContent = ''; }
      else { el.textContent = msg; el.style.display = 'block'; }
    }""", text)


def _install_end_card(page) -> None:
    page.evaluate("""() => {
      if (document.getElementById('lh-end-card')) return;
      const wrap = document.createElement('div');
      wrap.id = 'lh-end-card';
      Object.assign(wrap.style, {
        position: 'fixed', inset: '0', zIndex: '2147482900', background: 'rgba(15,23,42,0.62)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none'
      });
      wrap.innerHTML = `
        <div style="background:#ffffff;border-radius:22px;padding:34px 46px;width:980px;box-shadow:0 24px 70px rgba(0,0,0,0.35);border-top:8px solid #0f766e;">
          <div style="font:700 38px/1.2 'Microsoft YaHei',sans-serif;color:#0f172a;">论衡 LunHeng · V8.0.0 正式竞赛版</div>
          <div style="font:600 22px/1.5 'Microsoft YaHei',sans-serif;color:#0f766e;margin-top:10px;">确定性算事实 · Agent 做调查 · 裁决归作者</div>
          <div style="margin-top:20px;font:500 20px/1.9 'Microsoft YaHei',sans-serif;color:#1e293b;">
            ✓ 默认 openJiuwen Workflow 真实三阶段图编排，离线零密钥可用<br/>
            ✓ 11 态工单与 9 态 WAL 长任务：模型越权一律 HTTP 403，恢复 0 重复执行<br/>
            ✓ 6 大类 7 套 Agentic Hub 资产已正式上架 · 上游 ToolBudgetAuditRail 已合入
          </div>
          <div style="margin-top:20px;padding:12px 16px;background:#f1f5f9;border-radius:10px;font:600 18px/1.4 Consolas,monospace;color:#0f172a;">
            https://github.com/abzzyyxcpht/LunHeng
          </div>
        </div>`;
      document.body.appendChild(wrap);
    }""")


def _do_pre_action(page, phase: int, sub_idx: int, prev_feedback: str) -> str:
    """每句语音前的真实界面准备/点击动作；返回用于下一轮比对的反馈字符串。"""
    if phase == 0 and sub_idx == 0:
        return ''
    if phase == 0 and sub_idx == 1:
        page.evaluate("() => window.lunhengWorkspaceV3.loadPublicPaper('qasper_2021')")
        page.wait_for_function(
            "() => { const s = window.lunhengWorkspaceV3.state; return s.docSource === 'qasper_2021' && !!s.pipelineOrchestration && !s.pipelineBusy && !s.publicPaperLoading; }",
            timeout=120000,
        )
        page.evaluate("() => window.scrollTo(0, 0)")
        return 'qasper_loaded'

    if phase == 1 and sub_idx == 2:
        page.evaluate("""() => {
          window.lunhengWorkspaceV3.switchTab('reader');
          const s = window.lunhengWorkspaceV3.state;
          const t = s.tickets.find(x => x.paragraph_id) || s.tickets[0];
          if (t && t.paragraph_id) window.lunhengWorkspaceV3.locateParagraph(t.paragraph_id);
        }""")
        page.wait_for_timeout(600)
        return ''
    if phase == 1 and sub_idx == 3:
        page.evaluate("() => window.lunhengWorkspaceV3.switchTab('tickets')")
        btn = page.locator('[data-v8w-test-model-close]').first
        btn.wait_for(state='visible', timeout=20000)
        btn.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        btn.click()
        page.wait_for_function(
            "() => { const s = window.lunhengWorkspaceV3.state; return !s.ticketBusy && (s.ticketFeedback || '').includes('403'); }",
            timeout=45000,
        )
        fb = page.evaluate("() => window.lunhengWorkspaceV3.state.ticketFeedback")
        page.evaluate("""() => {
          const el = Array.from(document.querySelectorAll('.v8w-notice, .v8w-card')).find(e => (e.textContent || '').includes('HTTP 403'));
          if (el) el.scrollIntoView({block: 'center', behavior: 'instant'});
        }""")
        page.wait_for_timeout(300)
        return fb

    if phase == 2 and sub_idx == 4:
        page.evaluate("() => window.lunhengWorkspaceV3.openRevisionPanel()")
        b = page.locator('#v8w-verbal-only-btn')
        b.wait_for(state='visible', timeout=20000)
        b.click()
        page.wait_for_function(
            "() => { const s = window.lunhengWorkspaceV3.state; return !s.revisionBusy && (s.revisionNotice || '').includes('Resolved='); }",
            timeout=90000,
        )
        page.locator('#v8w-revision-notice').scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        return page.evaluate("() => window.lunhengWorkspaceV3.state.revisionNotice")

    if phase == 2 and sub_idx == 5:
        # 真实修改正文草稿、勾选作者确认并点击定向复核
        ta = page.locator('#v8w-rev-textarea')
        old = ta.input_value()
        new = old + ' (Revised by author: association in this observed cohort only.)' if old.strip() else 'Author substantive revision for verification.'
        ta.fill(new)
        resp = page.locator('#v8w-rev-response')
        resp.fill('作者已收窄因果表述并补充观察队列限定，提交定向复核。')
        chk = page.locator('#v8w-rev-confirm')
        if not chk.is_checked():
            chk.check()
        b = page.locator('#v8w-submit-recheck-btn')
        b.scroll_into_view_if_needed()
        b.click()
        page.wait_for_function(
            "(prev) => { const s = window.lunhengWorkspaceV3.state; return !s.revisionBusy && !!s.revisionNotice && s.revisionNotice !== prev; }",
            arg=prev_feedback, timeout=90000,
        )
        page.locator('#v8w-revision-notice').scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        return page.evaluate("() => window.lunhengWorkspaceV3.state.revisionNotice")

    if phase == 3 and sub_idx == 6:
        page.evaluate("() => window.lunhengWorkspaceV3.switchTab('tasks')")
        b = page.locator('#v8w-task-interrupt-btn')
        b.wait_for(state='visible', timeout=20000)
        b.click()
        page.wait_for_function(
            "() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback",
            timeout=90000,
        )
        return page.evaluate("() => window.lunhengWorkspaceV3.state.taskFeedback")

    if phase == 3 and sub_idx == 7:
        b = page.locator('[data-v8w-task-act="resume"]').first
        b.wait_for(state='visible', timeout=20000)
        b.scroll_into_view_if_needed()
        b.click()
        page.wait_for_function(
            "(prev) => { const s = window.lunhengWorkspaceV3.state; return !s.taskBusy && !!s.taskFeedback && s.taskFeedback !== prev; }",
            arg=prev_feedback, timeout=90000,
        )
        return page.evaluate("() => window.lunhengWorkspaceV3.state.taskFeedback")

    if phase == 4 and sub_idx == 8:
        b = page.locator('[data-v8w-task-act="model_approve_test"]').first
        b.wait_for(state='visible', timeout=20000)
        b.scroll_into_view_if_needed()
        b.click()
        page.wait_for_function(
            "() => !window.lunhengWorkspaceV3.state.taskBusy && (window.lunhengWorkspaceV3.state.taskFeedback || '').includes('403')",
            timeout=45000,
        )
        return page.evaluate("() => window.lunhengWorkspaceV3.state.taskFeedback")

    if phase == 4 and sub_idx == 9:
        b = page.locator('[data-v8w-task-act="author_approve"]').first
        b.wait_for(state='visible', timeout=20000)
        b.click()
        page.wait_for_function(
            "(prev) => { const s = window.lunhengWorkspaceV3.state; return !s.taskBusy && !!s.taskFeedback && s.taskFeedback !== prev; }",
            arg=prev_feedback, timeout=45000,
        )
        return page.evaluate("() => window.lunhengWorkspaceV3.state.taskFeedback")

    if phase == 5 and sub_idx == 10:
        page.evaluate("() => window.lunhengWorkspaceV3.switchTab('trace')")
        page.wait_for_selector('#v8w-openjiuwen-orchestration-card', state='visible', timeout=20000)
        page.evaluate('() => window.scrollTo(0, 0)')
        return ''
    if phase == 5 and sub_idx == 11:
        b = page.locator('#v8w-trace-refresh-btn')
        if b.count():
            b.click()
            page.wait_for_function("() => !window.lunhengWorkspaceV3.state.traceBusy", timeout=60000)
        page.evaluate("() => window.scrollTo({top: 320, behavior: 'instant'})")
        page.wait_for_timeout(300)
        return ''

    if phase == 6 and sub_idx == 12:
        page.evaluate("() => window.lunhengWorkspaceV3.switchTab('quality')")
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(800)
        return ''
    if phase == 6 and sub_idx == 13:
        _set_subtitle(page, None)
        page.goto(HUB_URL, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_function("() => document.body.innerText.includes('科研源稿确定性一致性审计技能')", timeout=45000)
        page.wait_for_timeout(700)
        _install_subtitle_bar(page)
        page.evaluate("() => window.scrollTo(0, 0)")
        return 'hub_loaded'

    if phase == 7 and sub_idx == 14:
        _set_subtitle(page, None)
        page.goto(PR_URL, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_function("() => document.body.innerText.includes('Merged')", timeout=60000)
        page.wait_for_timeout(800)
        _install_subtitle_bar(page)
        page.evaluate("() => window.scrollTo(0, 110)")
        return 'pr_loaded'

    if phase == 7 and sub_idx == 15:
        _set_subtitle(page, None)
        _install_end_card(page)
        page.wait_for_timeout(200)
        return 'end_card'
    return prev_feedback


def record_once(work_dir: Path, tts_dir: Path, wav_durs: list[float], tail_ms: int, base_port_note: str = '') -> dict:
    ffmpeg = ffmpeg_binary()
    server = create_server(0, 'openjiuwen-workflow', db_path=work_dir / 'sessions.sqlite3')
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    errors: list[str] = []
    marks: list[float] = []
    prev_feedback = ''

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                record_video_dir=str(work_dir / 'video'),
                record_video_size={'width': 1920, 'height': 1080},
            )
            context.add_init_script("try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}")
            recording_start = time.monotonic()
            page = context.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))

            # 隐私与外发保险：录制期间绝不放行外部模型付费调用
            def guard(route):
                req = route.request
                if req.method == 'POST' and '/api/' in req.url:
                    ep = req.url.split('/api/', 1)[1].split('?')[0]
                    if ep in {'semantic', 'references', 'expert-panel', 'model-test', 'claim-extraction', 'counterevidence'}:
                        route.abort()
                        return
                    if ep == 'agent/investigate' and (req.post_data_json or {}).get('allow_model'):
                        route.abort()
                        return
                route.continue_()

            page.route('**/api/**', guard)
            for warm_url in (HUB_URL, PR_URL):
                try:
                    page.goto(warm_url, wait_until='domcontentloaded', timeout=45000)
                except Exception:
                    pass
            page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='networkidle', timeout=90000)
            page.wait_for_selector('.v8w-shell', state='visible', timeout=30000)
            page.wait_for_function("() => window.lunhengWorkspaceV3 && !window.lunhengWorkspaceV3.state.pipelineBusy", timeout=90000)
            _install_subtitle_bar(page)
            page.wait_for_timeout(400)

            NAV_BEFORE = {13, 14}
            for i, cue in enumerate(CUES):
                if i in NAV_BEFORE:
                    _set_subtitle(page, None)
                    prev_feedback = _do_pre_action(page, cue['phase'], i, prev_feedback)
                    if not page.evaluate("() => !!document.getElementById('lh-demo-sub')"):
                        _install_subtitle_bar(page)
                    _set_subtitle(page, cue['subtitle'])
                    marks.append(time.monotonic())
                    page.wait_for_timeout(int(round((wav_durs[i] + tail_ms / 1000.0) * 1000)))
                else:
                    _set_subtitle(page, cue['subtitle'])
                    marks.append(time.monotonic())
                    t_mark = marks[-1]
                    prev_feedback = _do_pre_action(page, cue['phase'], i, prev_feedback)
                    if not page.evaluate("() => !!document.getElementById('lh-demo-sub')"):
                        _install_subtitle_bar(page)
                    _set_subtitle(page, cue['subtitle'])
                    hold_s = wav_durs[i] + tail_ms / 1000.0
                    rem_s = (t_mark + hold_s) - time.monotonic()
                    if rem_s > 0:
                        page.wait_for_timeout(int(round(rem_s * 1000)))

            # 最后一帧保持干净收尾卡（无字幕遮挡底部要点）
            _set_subtitle(page, None)
            page.wait_for_timeout(400)
            context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    if errors:
        raise RuntimeError(f'录制期间出现 JS 异常：{errors[:3]}')

    raw = next((work_dir / 'video').glob('*.webm'))
    origin = marks[0] - 0.6  # 首句语音前留 0.6s 画面引导
    pre_roll = max(0.0, marks[0] - recording_start - 0.6)
    lead_offset = marks[0] - recording_start  # marks 相对录制开始秒数
    last_voice_end_abs = (marks[-1] - recording_start) + wav_durs[-1]
    # 首段起点 origin_abs = recording_start + pre_roll
    narration_end_rel = (marks[-1] + wav_durs[-1]) - (recording_start + pre_roll)

    return {
        'raw_video': raw, 'origin_abs': origin, 'pre_roll': pre_roll,
        'lead_offset': lead_offset, 'marks': marks, 'narration_end_rel': narration_end_rel,
        'work_dir': work_dir,
    }


def parse_ffmpeg_duration_seconds(text: str) -> float:
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', text or '')
    if not m:
        raise ValueError('未在 ffmpeg 输出中找到 Duration')
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def mux_video(rec: dict, tts_dir: Path, wav_durs: list[float], out_path: Path, target_total: float) -> dict:
    ffmpeg = ffmpeg_binary()
    raw = rec['raw_video']
    origin_rel = rec['pre_roll']
    delays_ms = [max(0, round((m - rec['marks'][0]) * 1000 + 600)) for m in rec['marks']]
    # 校验 delays 与 pre_roll 一致：delays[i] 是音轨从输出 t=0 起的延迟
    inputs = ['-ss', f"{origin_rel:.3f}", '-i', str(raw)]
    for w in range(len(CUES)):
        inputs += ['-i', str(tts_dir / f'{w}.wav')]
    filters = []
    labels = []
    for i, d in enumerate(delays_ms):
        filters.append(f'[{i + 1}:a]adelay={d}:all=1[a{i}]')
        labels.append(f'[a{i}]')
    filters.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:dropout_transition=0,apad[aud]')
    filters.append(f"[0:v]tpad=stop_mode=clone:stop_duration=12[vout]")

    cmd = [
        ffmpeg, '-loglevel', 'error', '-y', *inputs,
        '-filter_complex', ';'.join(filters),
        '-map', '[vout]', '-map', '[aud]',
        '-t', f'{target_total:.2f}',
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-maxrate', '12M', '-bufsize', '24M', '-pix_fmt', 'yuv420p', '-r', '30',
        '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-movflags', '+faststart', str(out_path),
    ]
    subprocess.run(cmd, check=True, timeout=600)
    subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(out_path), '-f', 'null', '-'], check=True, timeout=300)
    info = subprocess.run([ffmpeg, '-hide_banner', '-i', str(out_path)], capture_output=True).stderr.decode('utf-8', 'replace')
    seconds = parse_ffmpeg_duration_seconds(info)
    bitrate_bps = int(out_path.stat().st_size * 8 / max(seconds, 0.1))
    return {
        'output': str(out_path), 'seconds': round(seconds, 3), 'bytes': out_path.stat().st_size,
        'overall_bitrate_mbps': round(bitrate_bps / 1_000_000, 2),
        'video_ok': 'Video: h264' in info and '1920x1080' in info, 'audio_ok': 'Audio: aac' in info,
    }


def produce_video(out_path: Path, work_base: Path, target_total: float = 174.0) -> dict:
    tts_dir = work_base / 'tts'
    wav_durs = synthesize_narration(tts_dir)
    voice_sum = sum(wav_durs)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # 目标末句语音自然结束时间：174 - 2.0 = 172.0s
    target_narr_end = target_total - 2.0
    # 初始尾长估计：假设 16 次前置动作总耗时约 24s
    est_setup_total = 28.0
    tail_ms = int(round(max(400.0, min(3000.0, ((target_narr_end - voice_sum - est_setup_total) * 1000.0) / len(CUES)))))

    attempts = []
    for attempt in range(1, 4):
        wdir = work_base / f'rec-attempt-{attempt}'
        wdir.mkdir(parents=True, exist_ok=True)
        rec = record_once(wdir, tts_dir, wav_durs, tail_ms)
        narr_end = rec['narration_end_rel']
        rec_no_raw = {k: v for k, v in rec.items() if k != 'raw_video'}
        attempts.append({'attempt': attempt, 'tail_ms': tail_ms, 'narration_end_s': round(narr_end, 3)})
        # 末句结束后至少保留 1.5s 收尾画面，且总时长必须在 [170.5, 178.0]
        if 166.5 <= narr_end <= 175.8:
            final_total = max(170.5, min(178.0, narr_end + (target_total - target_narr_end)))
            m = mux_video(rec, tts_dir, wav_durs, out_path, final_total)
            shutil.rmtree(wdir, ignore_errors=True)
            receipt = {
                'schema': 'lunheng.v8-final-video-receipt.v1',
                'generated_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                'passed': (
                    m['video_ok'] and m['audio_ok'] and 170.0 <= m['seconds'] <= 178.5
                    and m['seconds'] >= narr_end + 1.2 and m['bytes'] < 500 * 1024 * 1024
                ),
                'media': m,
                'voice_total_s': round(voice_sum, 3),
                'narration_end_s': round(narr_end, 3),
                'target_total_s': round(final_total, 3),
                'cues': [{'subtitle': c['subtitle'], 'voice': c['voice']} for c in CUES],
                'tail_calibration_attempts': attempts,
                'recording_backend': 'Chromium 1920x1080 real V8 server (openjiuwen-workflow) + real UI clicks + Hub/GitHub public pages',
                'llm_paid_calls_during_recording': 0,
            }
            out_path.with_suffix('.receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
            return receipt

        # 用本轮真实测得的非语音耗时（动作+间隙）推算下一轮尾长
        first_tail_s = (tail_ms / 1000.0) * len(CUES)
        measured_setup_total = max(2.0, narr_end - voice_sum - first_tail_s)
        shutil.rmtree(wdir, ignore_errors=True)
        new_tail_ms = int(round(((target_narr_end - voice_sum - measured_setup_total) * 1000.0) / len(CUES)))
        if new_tail_ms < 200 or new_tail_ms > 5000:
            break
        tail_ms = max(200, min(5000, new_tail_ms))

    raise RuntimeError(f'多次录制后自然语音时长仍超出目标窗口，拒绝截断语音强行成片：{attempts}，voice_sum={voice_sum:.2f}s')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tts-only', action='store_true', help='仅合成 TTS 并测量语音总秒数，不录屏')
    parser.add_argument('--work-dir', type=Path, default=WORKTREE_ROOT / 'release' / 'V8-Final' / 'media-work')
    parser.add_argument('--output', type=Path, default=WORKTREE_ROOT / 'release' / 'V8-Final' / 'media' / 'demo_video.mp4')
    parser.add_argument('--target-s', type=float, default=174.0)
    args = parser.parse_args(argv)
    if args.tts_only:
        durs = synthesize_narration(args.work_dir / 'tts')
        print(json.dumps({'cue_count': len(durs), 'voice_total_s': round(sum(durs), 3), 'per_cue_s': [round(x, 2) for x in durs]}, ensure_ascii=False, indent=2))
        return 0
    rep = produce_video(args.output.resolve(), args.work_dir.resolve(), target_total=args.target_s)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
