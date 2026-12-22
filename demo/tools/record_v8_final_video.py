# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""录制《论衡》V8.0.0 1080P 实机演示视频（分段 Take 精确时长剪辑 + 中文语音 + 同步字幕）。

为什么采用分段 Take：
- 网络页面导航与首次冷初始化耗时波动大，连续单条录制的时间轴无法精确预配；
- 每段独立开录，准备动作/外部页面加载全部在计时起点前完成并裁掉（-ss pre_roll）；
- 每段严格编码为 ``lead + wav_seconds + tail`` 秒，字幕在开录时即显示并与本句语音精确对齐；
- 无损拼接后统一混流 TTS 音轨，总时长数学上等于目标 172s（同时满足 ≤3 分钟与 ≤5 分钟口径）。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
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

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
for p in (str(DEMO_ROOT), str(DEMO_ROOT / 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)

from playwright.sync_api import sync_playwright  # noqa: E402
from prototype.server import create_server  # noqa: E402
from verify_v8_final_submission import mp4_duration_seconds  # noqa: E402
from media import ffmpeg_binary  # noqa: E402

HUB_URL = 'https://agentichub.openjiuwen.com/skills/a26ea43e94e743128aa51dcee4bd94f3'
PR_URL = 'https://github.com/openJiuwen-ai/agent-core/pull/4129'
TARGET_TOTAL_S = 172.0
VOICE_LEAD_S = 0.35

CUES: list[dict] = [
    {'subtitle': '论衡 LunHeng V8.0 · 确定性算事实，Agent 做调查，裁决归作者',
     'voice': '各位评委好，论衡让确定性引擎算事实并让智能体做受约束的调查。'},
    {'subtitle': '真实 CC BY 4.0 QASPER 论文 · 默认 openJiuwen Workflow 三阶段图执行',
     'voice': '载入真实论文后，一键质检由社区框架的工作流图执行且无需密钥。'},
    {'subtitle': '逐字证据护栏：结论回跳原文坐标 · 图像估算值不冒充原始实验数据',
     'voice': '每条结论都能回到原文逐字核对，图像估算值绝不冒充原始实验数据。'},
    {'subtitle': '作者主权硬门禁：模型越权关单返回 HTTP 403 并记入哈希审计链',
     'voice': '模型试图直接关闭工单时，后端返回四零三拦截并记入审计链。'},
    {'subtitle': '反敷衍门禁：仅口头解释未修改正文 · Resolved = 0',
     'voice': '作者只口头解释却不改正文时，系统拒绝结单且已解决数为零。'},
    {'subtitle': '修订影响图定向复核：只重算受影响规则，前后对照可追溯',
     'voice': '提交真实修订后，影响图只重算受影响规则并保留前后对照证据。'},
    {'subtitle': '9 态长期任务中心：模拟中断进入 recoverable · 检查点写入 SQLite WAL',
     'voice': '现在模拟进程中断，长期任务进入可恢复状态并保存检查点。'},
    {'subtitle': 'WAL 断点恢复：复用已完成检查点 · duplicate_executions = 0',
     'voice': '断点恢复直接复用已完成步骤，不会重复执行已跑过的环节。'},
    {'subtitle': '长任务终审同样受保护：模型代签确认必返回 HTTP 403',
     'voice': '任务到达人工关口后，模型代签确认依然会被四零三拦截。'},
    {'subtitle': '作者本人签核进入 completed · 全部状态跃迁写入防篡改日志',
     'voice': '只有作者本人签字确认任务才完成，所有决定都可以追溯。'},
    {'subtitle': 'Agent 轨迹浏览器：展示真实 Workflow 会话与节点摘要，不伪造思维链',
     'voice': '轨迹页展示真实会话编号和节点耗时，绝不伪造思维链。'},
    {'subtitle': '任务 DAG · 动态路由 · 工具轨迹来自真实执行 · 未调用专家如实标注',
     'voice': '任务依赖与冲突裁决来自真实数据，未调用专家如实标注。'},
    {'subtitle': '五大学科质量驾驶舱 · 不预测论文录用概率，不替代同行评审',
     'voice': '质量驾驶舱覆盖五大学科规则，但不预测论文录用概率。'},
    {'subtitle': '生态贡献实锤：覆盖全部 6 大类的 7 套资产已在 Agentic Hub 正式上架',
     'voice': '七套通用能力覆盖六大类别，目前已全部在官方市场上架。'},
    {'subtitle': '上游反哺：ToolBudgetAuditRail 已正式合入 agent-core（PR #4129 Merged）',
     'voice': '我们的预算护栏已正式合并进官方核心库，更多修复全绿待审。'},
    {'subtitle': '论衡：确定性算事实，Agent 做调查，裁决归作者 · 欢迎评委现场体验',
     'voice': '欢迎各位评委现场体验论衡并提出宝贵意见，谢谢大家。'},
]


def parse_ffmpeg_duration_seconds(text: str) -> float:
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', text or '')
    if not m:
        raise ValueError('未在 ffmpeg 输出中找到 Duration')
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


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
        <div style="background:#ffffff;border-radius:22px;padding:32px 44px;width:980px;box-shadow:0 24px 70px rgba(0,0,0,0.35);border-top:8px solid #0f766e;">
          <div style="font:700 36px/1.2 'Microsoft YaHei',sans-serif;color:#0f172a;">论衡 LunHeng · V8.0.0 正式竞赛版</div>
          <div style="font:600 21px/1.5 'Microsoft YaHei',sans-serif;color:#0f766e;margin-top:10px;">确定性算事实 · Agent 做调查 · 裁决归作者</div>
          <div style="margin-top:16px;font:500 19px/1.85 'Microsoft YaHei',sans-serif;color:#1e293b;">
            ✓ 默认 openJiuwen Workflow 真实三阶段图编排，离线零密钥可用<br/>
            ✓ 11 态工单与 9 态 WAL 长任务：模型越权一律 HTTP 403，恢复 0 重复执行<br/>
            ✓ 6 大类 7 套 Agentic Hub 资产已正式上架 · 上游 ToolBudgetAuditRail 已合入
          </div>
          <div style="margin-top:16px;padding:11px 16px;background:#f1f5f9;border-radius:10px;font:600 18px/1.4 Consolas,monospace;color:#0f172a;">
            https://github.com/abzzyyxcpht/LunHeng
          </div>
        </div>`;
      document.body.appendChild(wrap);
    }""")


def _wait_local_idle(page, timeout: int = 90000) -> None:
    page.wait_for_selector('.v8w-shell', state='visible', timeout=30000)
    page.wait_for_function(
        "() => window.lunhengWorkspaceV3 && !window.lunhengWorkspaceV3.state.pipelineBusy",
        timeout=timeout,
    )


def _prepare_task_at_stage(page, project_id: str, stage: str) -> None:
    """stage: 'recoverable' | 'awaiting_human' —— 在正式开录前把任务准备到指定真实状态。"""
    page.evaluate(f"""() => {{
      window.lunhengWorkspaceV3.state.projectId = '{project_id}';
      window.lunhengWorkspaceV3.switchTab('tasks');
    }}""")
    page.wait_for_selector('#v8w-task-interrupt-btn', state='visible', timeout=20000)
    if stage == 'recoverable':
        page.locator('#v8w-task-interrupt-btn').click()
    else:
        # 先点击创建并运行至人工确认（直接到达 awaiting_human），无需再走中断
        page.locator('#v8w-task-create-run-btn').click()
    page.wait_for_function(
        "() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback",
        timeout=120000,
    )


def prepare_segment(page, idx: int, base: str, pid_suffix: str = '') -> None:
    """每段正式开录前的准备（不计入最终片段时长）。"""
    pid = f'v8seg_proj_{idx}{pid_suffix}'
    if idx == 0:
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        page.evaluate("() => window.scrollTo(0, 0)")
        return
    if idx in (1, 2, 10, 11, 12):
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        page.evaluate(f"""() => {{
          window.lunhengWorkspaceV3.state.projectId = '{pid}';
        }}""")
        if idx in (1, 2, 10, 11):
            page.evaluate("() => window.lunhengWorkspaceV3.loadPublicPaper('qasper_2021')")
            page.wait_for_function(
                "() => { const s = window.lunhengWorkspaceV3.state; return s.docSource === 'qasper_2021' && !!s.pipelineOrchestration && !s.pipelineBusy && !s.publicPaperLoading; }",
                timeout=120000,
            )
        if idx == 1:
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('reader')")
        elif idx == 2:
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('reader')")
        elif idx == 10:
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('trace')")
            page.wait_for_selector('#v8w-openjiuwen-orchestration-card', state='visible', timeout=20000)
            page.evaluate("() => window.scrollTo(0, 0)")
        elif idx == 11:
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('trace')")
            page.wait_for_selector('#v8w-trace-refresh-btn', state='visible', timeout=20000)
            page.locator('#v8w-trace-refresh-btn').click()
            page.wait_for_function("() => !window.lunhengWorkspaceV3.state.traceBusy", timeout=60000)
            page.evaluate("() => window.scrollTo(0, 300)")
        elif idx == 12:
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('quality')")
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(500)
        return

    if idx == 3:
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        page.evaluate(f"""() => {{
          window.lunhengWorkspaceV3.state.projectId = '{pid}';
          window.lunhengWorkspaceV3.loadPublicPaper('qasper_2021');
        }}""")
        page.wait_for_function(
            "() => window.lunhengWorkspaceV3.state.docSource === 'qasper_2021' && !!window.lunhengWorkspaceV3.state.pipelineOrchestration && !window.lunhengWorkspaceV3.state.pipelineBusy && !window.lunhengWorkspaceV3.state.publicPaperLoading",
            timeout=120000,
        )
        page.evaluate("() => window.lunhengWorkspaceV3.switchTab('tickets')")
        btn = page.locator('[data-v8w-test-model-close]').first
        btn.wait_for(state='visible', timeout=20000)
        btn.scroll_into_view_if_needed()
        return

    if idx in (4, 5):
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        page.evaluate(f"""() => {{
          window.lunhengWorkspaceV3.state.projectId = '{pid}';
          window.lunhengWorkspaceV3.loadPublicPaper('qasper_2021');
        }}""")
        page.wait_for_function(
            "() => window.lunhengWorkspaceV3.state.docSource === 'qasper_2021' && !!window.lunhengWorkspaceV3.state.pipelineOrchestration && !window.lunhengWorkspaceV3.state.pipelineBusy && !window.lunhengWorkspaceV3.state.publicPaperLoading",
            timeout=120000,
        )
        page.evaluate("() => window.lunhengWorkspaceV3.openRevisionPanel()")
        page.wait_for_selector('#v8w-verbal-only-btn', state='visible', timeout=20000)
        if idx == 5:
            ta = page.locator('#v8w-rev-textarea')
            old = ta.input_value()
            ta.fill((old + ' Author revision: association only in this observed cohort.').strip())
            page.locator('#v8w-rev-response').fill('作者收窄因果措辞并补充观察样本限定，提交定向复核。')
            chk = page.locator('#v8w-rev-confirm')
            if not chk.is_checked():
                chk.check()
            page.locator('#v8w-submit-recheck-btn').scroll_into_view_if_needed()
        return

    if idx == 6:
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        page.evaluate(f"() => {{ window.lunhengWorkspaceV3.state.projectId = '{pid}'; window.lunhengWorkspaceV3.switchTab('tasks'); }}")
        page.wait_for_selector('#v8w-task-interrupt-btn', state='visible', timeout=20000)
        return

    if idx == 7:
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        _prepare_task_at_stage(page, pid, 'recoverable')
        b = page.locator('[data-v8w-task-act="resume"]').first
        b.wait_for(state='visible', timeout=20000)
        b.scroll_into_view_if_needed()
        return

    if idx in (8, 9):
        page.goto(base + '/', wait_until='domcontentloaded', timeout=90000)
        _wait_local_idle(page)
        _prepare_task_at_stage(page, pid, 'awaiting_human')
        sel = '[data-v8w-task-act="model_approve_test"]' if idx == 8 else '[data-v8w-task-act="author_approve"]'
        b = page.locator(sel).first
        b.wait_for(state='visible', timeout=20000)
        b.scroll_into_view_if_needed()
        return

    if idx == 13:
        page.goto(HUB_URL, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_function("() => document.body.innerText.includes('科研源稿确定性一致性审计技能')", timeout=45000)
        page.wait_for_timeout(1200)
        page.evaluate("() => window.scrollTo(0, 0)")
        return

    if idx in (14, 15):
        page.goto(PR_URL, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_function("() => document.body.innerText.includes('Merged')", timeout=60000)
        page.wait_for_timeout(1200)
        page.evaluate("() => window.scrollTo(0, 100)")
        if idx == 15:
            _install_end_card(page)
        return

    raise ValueError(f'未定义片段 {idx}')


def perform_during_segment(page, idx: int, clip_s: float, wav_dur: float) -> float:
    """在正式录制片段期间执行真实点击/定位/滚动，返回动作完成相对 t_clip_start 的秒数。"""
    t_act0 = time.monotonic()
    if idx == 0:
        page.evaluate("() => { const b = document.getElementById('v8w-run-pipeline-btn'); if (b) b.focus({preventScroll:true}); }")
    elif idx == 1:
        loc = page.locator('#v8w-run-pipeline-btn').first
        loc.scroll_into_view_if_needed()
        loc.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.pipelineBusy && !!window.lunhengWorkspaceV3.state.pipelineOrchestration", timeout=90000)
    elif idx == 2:
        page.evaluate("""() => {
          const s = window.lunhengWorkspaceV3.state;
          const t = s.tickets.find(x => x.paragraph_id) || s.tickets[0];
          if (t && t.paragraph_id) window.lunhengWorkspaceV3.locateParagraph(t.paragraph_id);
        }""")
    elif idx == 3:
        loc = page.locator('[data-v8w-test-model-close]').first
        loc.click(timeout=30000)
        page.wait_for_function("() => (window.lunhengWorkspaceV3.state.ticketFeedback || '').includes('403')", timeout=60000)
        page.evaluate("""() => {
          const el = Array.from(document.querySelectorAll('.v8w-notice')).find(e => (e.textContent || '').includes('403'));
          if (el) el.scrollIntoView({block: 'center', behavior: 'instant'});
        }""")
    elif idx == 4:
        loc = page.locator('#v8w-verbal-only-btn').first
        loc.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.revisionBusy && !!(window.lunhengWorkspaceV3.state.revisionNotice || '').length", timeout=90000)
        page.evaluate("() => document.getElementById('v8w-revision-notice')?.scrollIntoView({block: 'center', behavior: 'instant'})")
    elif idx == 5:
        loc = page.locator('#v8w-submit-recheck-btn').first
        loc.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.revisionBusy && !!(window.lunhengWorkspaceV3.state.revisionNotice || '').length", timeout=90000)
        page.evaluate("() => document.getElementById('v8w-revision-notice')?.scrollIntoView({block: 'center', behavior: 'instant'})")
    elif idx == 6:
        page.locator('#v8w-task-interrupt-btn').first.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback", timeout=120000)
    elif idx == 7:
        page.locator('[data-v8w-task-act="resume"]').first.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback", timeout=120000)
    elif idx == 8:
        page.locator('[data-v8w-task-act="model_approve_test"]').first.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.taskBusy && (window.lunhengWorkspaceV3.state.taskFeedback || '').includes('403')", timeout=60000)
    elif idx == 9:
        page.locator('[data-v8w-task-act="author_approve"]').first.click(timeout=30000)
        page.wait_for_function("() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback", timeout=120000)
    elif idx in (10, 11, 12):
        page.evaluate(f"() => window.scrollBy({{top: {90 if idx != 11 else 120}, behavior: 'smooth'}})")
    elif idx == 13:
        page.evaluate("() => window.scrollTo({top: 160, behavior: 'smooth'})")
    elif idx == 14:
        page.evaluate("() => window.scrollTo({top: 240, behavior: 'smooth'})")
    # idx == 15 保持收尾卡稳定展示

    act_end_rel = time.monotonic() - t_act0
    # 保证动作完成后留有充足真实画面（覆盖语音剩余时长与后期尾帧停留），后期按目标总长精确裁剪
    hold_after_action = max(10.0, VOICE_LEAD_S + wav_dur - act_end_rel + 8.0)
    time.sleep(hold_after_action)
    return act_end_rel


def produce_video(out_path: Path, work_base: Path) -> dict:
    ffmpeg = ffmpeg_binary()
    tts_dir = work_base / 'tts'
    wav_durs = synthesize_narration(tts_dir)
    voice_sum = sum(wav_durs)
    n = len(CUES)
    tail_s = (TARGET_TOTAL_S - voice_sum - n * VOICE_LEAD_S) / n
    if tail_s < 0.3:
        raise RuntimeError(f'语音总长 {voice_sum:.2f}s 超出预算，需精简旁白后再录')

    def media_seconds(path: Path) -> float:
        stderr = subprocess.run([ffmpeg, '-hide_banner', '-i', str(path)], capture_output=True).stderr.decode('utf-8', 'replace')
        return parse_ffmpeg_duration_seconds(stderr)

    tmp_env_dir = DEMO_ROOT / '.local' / 'video-tmp'
    tmp_env_dir.mkdir(parents=True, exist_ok=True)
    import os
    env = dict(os.environ, TEMP=str(tmp_env_dir), TMP=str(tmp_env_dir), PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH', None)
    for key in list(env):
        if key.upper().endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN')):
            env.pop(key, None)

    db_dir = work_base / 'db'
    db_dir.mkdir(parents=True, exist_ok=True)
    server = create_server(0, 'openjiuwen-workflow', db_path=db_dir / 'sessions.sqlite3')
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'

    takes: list[dict] = []
    t0_all = time.perf_counter()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, env=env)
            for i in range(n):
                last_err: Exception | None = None
                done_take = None
                for attempt in range(2):
                    seg_dir = work_base / f'take_{i:02d}'
                    if seg_dir.exists():
                        shutil.rmtree(seg_dir, ignore_errors=True)
                    seg_dir.mkdir(parents=True, exist_ok=True)
                    context = browser.new_context(
                        viewport={'width': 1920, 'height': 1080},
                        record_video_dir=str(seg_dir / 'video'),
                        record_video_size={'width': 1920, 'height': 1080},
                        locale='zh-CN',
                    )
                    context.add_init_script("try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}")
                    page = context.new_page()
                    t_page_ready = time.monotonic()
                    # 阻断任何外部模型付费接口
                    def guard(route):
                        req = route.request
                        if req.method == 'POST' and '/api/' in req.url:
                            ep = req.url.split('/api/', 1)[1].split('?')[0]
                            if ep in {'semantic', 'references', 'expert-panel', 'model-test', 'claim-extraction'}:
                                route.abort()
                                return
                        route.continue_()
                    page.route('**/api/**', guard)
                    try:
                        suffix = '' if attempt == 0 else f'_r{attempt + 1}'
                        prepare_segment(page, i, base, suffix)
                        _install_subtitle_bar(page)
                        _set_subtitle(page, CUES[i]['subtitle'])
                        page.wait_for_timeout(120)
                        t_clip_start = time.monotonic()
                        act_end_rel = perform_during_segment(page, i, 0.0, wav_durs[i])
                        context.close()
                        t_closed = time.monotonic()
                        raw_webm = next((seg_dir / 'video').glob('*.webm'))
                        webm_s = media_seconds(raw_webm)
                        lag_est = max(0.0, (t_closed - t_page_ready) - webm_s)
                        pre_roll = max(0.0, (t_clip_start - t_page_ready) - lag_est - 0.10)
                        done_take = {
                            'idx': i, 'raw_webm': raw_webm, 'pre_roll': pre_roll, 'act_end_rel': act_end_rel,
                            'wall_total_s': t_closed - t_page_ready, 'webm_s': webm_s, 'lag_est_s': lag_est,
                        }
                        break
                    except Exception as exc:
                        last_err = exc
                        try:
                            context.close()
                        except Exception:
                            pass
                        print(f'[take {i:02d} attempt {attempt + 1} failed] {type(exc).__name__}: {str(exc)[:200]}', flush=True)
                if done_take is None:
                    raise RuntimeError(f'片段 {i} 两次尝试均失败') from last_err
                takes.append(done_take)
                print(f"[take {i:02d} recorded] act_end={done_take['act_end_rel']:.2f}s pre_roll={done_take['pre_roll']:.2f}s webm={done_take['webm_s']:.2f}s", flush=True)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    # 按实测动作完成时间与语音时长计算每段最小片长，再把剩余预算均摊为尾帧阅读停留
    min_durs = [max(VOICE_LEAD_S + wav_durs[i], takes[i]['act_end_rel'] + 1.0) for i in range(n)]
    total_target = max(TARGET_TOTAL_S, round(sum(min_durs) + 0.25 * n, 3))
    if total_target > 178.5:
        raise RuntimeError(f'实测动作+语音最小总时长 {sum(min_durs):.1f}s 超出 178.5s 上限（需精简旁白或分段动作）')
    extra_total = total_target - sum(min_durs)
    clip_durs = [round(d + extra_total / n, 3) for d in min_durs]
    clip_durs[-1] = round(clip_durs[-1] + (total_target - sum(clip_durs)), 3)

    seg_mp4s: list[Path] = []
    seg_infos = []
    for i, tk in enumerate(takes):
        seg_dir = tk['raw_webm'].parent.parent
        seg_out = seg_dir / f'seg_{i:02d}.mp4'
        vf = 'setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=20,scale=1920:1080,fps=30,format=yuv420p'
        subprocess.run(
            [ffmpeg, '-loglevel', 'error', '-y', '-ss', f"{tk['pre_roll']:.3f}", '-i', str(tk['raw_webm']),
             '-vf', vf, '-t', f'{clip_durs[i]:.3f}', '-an',
             '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-r', '30', '-video_track_timescale', '15360', str(seg_out)],
            check=True, timeout=240, env=env,
        )
        actual_seg = mp4_duration_seconds(seg_out.read_bytes())
        shutil.rmtree(seg_dir / 'video', ignore_errors=True)
        seg_mp4s.append(seg_out)
        seg_infos.append({
            'segment': i, 'planned_s': clip_durs[i], 'encoded_s': round(actual_seg, 3),
            'action_end_s': round(tk['act_end_rel'], 3), 'pre_roll_s': round(tk['pre_roll'], 2),
        })
        print(f'[segment {i:02d} encoded] planned={clip_durs[i]}s actual={actual_seg:.3f}s', flush=True)

    # 无损拼接视频片段
    concat_list = work_base / 'concat_list.txt'
    concat_list.write_text('\n'.join(f"file '{p.as_posix()}'" for p in seg_mp4s) + '\n', encoding='utf-8')
    concat_mp4 = work_base / 'concat_video.mp4'
    subprocess.run(
        [ffmpeg, '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(concat_list), '-c', 'copy', '-movflags', '+faststart', str(concat_mp4)],
        check=True, timeout=120, env=env,
    )

    # 精确混流 16 段旁白到对应片段起点 + lead 处
    offsets_ms: list[int] = []
    acc = 0.0
    for si in seg_infos:
        offsets_ms.append(int(round((acc + VOICE_LEAD_S) * 1000)))
        acc += si['encoded_s']
    total_video_s = round(acc, 3)
    inputs = ['-i', str(concat_mp4)]
    filters = []
    labels = []
    for i, d in enumerate(offsets_ms):
        inputs += ['-i', str(tts_dir / f'{i}.wav')]
        filters.append(f'[{i + 1}:a]adelay={d}:all=1[a{i}]')
        labels.append(f'[a{i}]')
    filters.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:dropout_transition=0,apad[aud]')

    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg, '-loglevel', 'error', '-y', *inputs,
         '-filter_complex', ';'.join(filters), '-map', '0:v:0', '-map', '[aud]',
         '-t', f'{total_video_s:.3f}', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-movflags', '+faststart', str(out_path)],
        check=True, timeout=180, env=env,
    )
    subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(out_path), '-f', 'null', '-'], check=True, timeout=240, env=env)

    info = subprocess.run([ffmpeg, '-hide_banner', '-i', str(out_path)], capture_output=True).stderr.decode('utf-8', 'replace')
    sec = mp4_duration_seconds(out_path.read_bytes())
    seconds = parse_ffmpeg_duration_seconds(info)
    bytes_ = out_path.stat().st_size
    bitrate_mbps = round(bytes_ * 8 / max(seconds, 1) / 1_000_000, 2)

    receipt = {
        'schema': 'lunheng.v8-final-video-receipt.v1',
        'generated_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'passed': (
            170.0 <= seconds <= 178.5 and abs(sec - total_target) < 0.5
            and 'Video: h264' in info and '1920x1080' in info and 'Audio: aac' in info
            and bytes_ < 500 * 1024 * 1024
        ),
        'media': {
            'output': str(out_path), 'seconds': round(seconds, 3), 'mvhd_seconds': round(sec, 3),
            'bytes': bytes_, 'overall_bitrate_mbps': bitrate_mbps,
            'video_ok': 'Video: h264' in info and '1920x1080' in info, 'audio_ok': 'Audio: aac' in info,
        },
        'target_total_s': total_target, 'voice_total_s': round(voice_sum, 3),
        'tail_after_voice_s': round(tail_s, 3),
        'wall_production_s': round(time.perf_counter() - t0_all, 1),
        'segments': seg_infos,
        'cues': CUES,
        'recording_method': '16 independent live V8 segments (pre-roll setup trimmed per take) + exact-duration H.264 concat + per-cue adelay TTS mux',
        'llm_paid_calls_during_recording': 0,
    }
    out_path.with_suffix('.receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')

    # 成功后清理片段中间文件与数据库，只保留最终 MP4、receipt 与 TTS 源（小体积）
    for f in seg_mp4s:
        shutil.rmtree(f.parent, ignore_errors=True)
    concat_mp4.unlink(missing_ok=True)
    shutil.rmtree(db_dir, ignore_errors=True)
    shutil.rmtree(tmp_env_dir, ignore_errors=True)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tts-only', action='store_true')
    parser.add_argument('--work-dir', type=Path, default=WORKTREE_ROOT / 'release' / 'V8-Final' / 'media-work')
    parser.add_argument('--output', type=Path, default=WORKTREE_ROOT / 'release' / 'V8-Final' / 'media' / 'demo_video.mp4')
    args = parser.parse_args(argv)
    if args.tts_only:
        durs = synthesize_narration(args.work_dir / 'tts')
        print(json.dumps({'cue_count': len(durs), 'voice_total_s': round(sum(durs), 3)}, ensure_ascii=False, indent=2))
        return 0
    rep = produce_video(args.output.resolve(), args.work_dir.resolve())
    print(json.dumps({k: rep[k] for k in ('passed', 'media', 'target_total_s', 'tail_after_voice_s', 'wall_production_s')}, ensure_ascii=False, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
