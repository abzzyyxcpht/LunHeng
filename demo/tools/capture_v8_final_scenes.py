# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""驱动真实 V8 Web 工作台完成核心闭环并截取 1920×1080 实机证据图与回执。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402
from prototype.server import create_server  # noqa: E402


def capture_all(out_dir: Path, receipt_path: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    (DEMO_ROOT / '.local').mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='lh-scene-cap-', dir=DEMO_ROOT / '.local'))
    server = create_server(0, 'openjiuwen-workflow', db_path=tmp / 'sessions.sqlite3')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    shots: dict[str, str] = {}
    summary: dict = {
        'schema': 'lunheng.v8-final-scene-evidence.v1',
        'generated_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'server_audit_mode': server.audit_mode,
        'llm_live_calls_this_run': 0,
        'screenshots': shots,
    }

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
            context.add_init_script("try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}")
            page = context.new_page()
            errors: list[str] = []
            page.on('pageerror', lambda e: errors.append(str(e)))

            page.goto(base + '/', wait_until='networkidle', timeout=90000)
            page.wait_for_selector('.v8w-shell', state='visible', timeout=30000)
            page.wait_for_function(
                "() => window.lunhengWorkspaceV3 && !window.lunhengWorkspaceV3.state.pipelineBusy",
                timeout=90000,
            )
            page.evaluate("() => window.lunhengWorkspaceV3.loadPublicPaper('qasper_2021')")
            page.wait_for_function(
                "() => { const s = window.lunhengWorkspaceV3.state; return s.docSource === 'qasper_2021' && !!s.pipelineOrchestration && !s.pipelineBusy && !s.publicPaperLoading; }",
                timeout=120000,
            )
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(400)

            q_info = page.evaluate("""() => {
              const s = window.lunhengWorkspaceV3.state;
              const openT = s.tickets.filter(t => !['Resolved','Rejected with Evidence'].includes(t.status)).length;
              return {
                manuscript_key: s.manuscriptKey, discipline: s.qualityAnalysis?.discipline || null,
                tickets_total: s.tickets.length, tickets_open: openT,
                audit_chain_valid: s.ticketAuditChain?.valid === true,
                last_elapsed_ms: s.lastElapsedMs, orchestration: s.pipelineOrchestration,
                paragraph_count: (s.currentDoc?.manuscript?.paragraphs || []).length,
              };
            }""")
            summary['qasper_full_pipeline'] = q_info
            p1 = out_dir / '01_qasper_reader_workflow.png'
            page.screenshot(path=str(p1))
            shots['qasper_reader'] = str(p1)

            # 2. Ticket model-closure HTTP 403 hard gate
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('tickets')")
            page.wait_for_selector('[data-v8w-test-model-close]', state='visible', timeout=15000)
            btn = page.locator('[data-v8w-test-model-close]').first
            btn.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            btn.click()
            page.wait_for_function(
                "() => { const s = window.lunhengWorkspaceV3.state; return !s.ticketBusy && (s.ticketFeedback || '').includes('403'); }",
                timeout=45000,
            )
            summary['model_close_feedback'] = page.evaluate("() => window.lunhengWorkspaceV3.state.ticketFeedback")
            p2a = out_dir / '02a_ticket_model_403.png'
            page.screenshot(path=str(p2a))
            shots['ticket_model_403'] = str(p2a)
            page.locator('#v8w-notif-toggle').click()
            page.wait_for_timeout(300)
            p2b = out_dir / '02b_ticket_403_with_notifications.png'
            page.screenshot(path=str(p2b))
            shots['ticket_403_notifications'] = str(p2b)
            page.locator('#v8w-notif-close').click()

            # 3. Verbal-only revision must not close tickets
            page.evaluate("() => window.lunhengWorkspaceV3.openRevisionPanel()")
            page.wait_for_selector('#v8w-verbal-only-btn', state='visible', timeout=15000)
            page.locator('#v8w-verbal-only-btn').click()
            page.wait_for_function(
                "() => { const s = window.lunhengWorkspaceV3.state; return !s.revisionBusy && !!s.revisionNotice && s.revisionNotice.includes('Resolved='); }",
                timeout=90000,
            )
            summary['verbal_only_feedback'] = page.evaluate("() => window.lunhengWorkspaceV3.state.revisionNotice")
            page.evaluate("() => document.getElementById('v8w-revision-notice')?.scrollIntoView({block:'center'})")
            page.wait_for_timeout(300)
            p3 = out_dir / '03_revision_verbal_gate.png'
            page.screenshot(path=str(p3))
            shots['verbal_gate'] = str(p3)

            # 4. Long task center: interrupt -> resume -> model 403 -> author complete
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('tasks')")
            page.wait_for_selector('#v8w-task-interrupt-btn', state='visible', timeout=15000)
            page.locator('#v8w-task-interrupt-btn').click()
            page.wait_for_function(
                "() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback",
                timeout=90000,
            )
            p4a = out_dir / '04a_long_task_recoverable.png'
            page.screenshot(path=str(p4a))
            shots['task_recoverable'] = str(p4a)

            resume_btn = page.locator('[data-v8w-task-act="resume"]').first
            resume_btn.wait_for(state='visible', timeout=15000)
            resume_btn.click()
            page.wait_for_function(
                "() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback",
                timeout=90000,
            )
            p4b = out_dir / '04b_long_task_resumed.png'
            page.screenshot(path=str(p4b))
            shots['task_resumed'] = str(p4b)

            m_btn = page.locator('[data-v8w-task-act="model_approve_test"]').first
            m_btn.wait_for(state='visible', timeout=15000)
            m_btn.click()
            page.wait_for_function(
                "() => !window.lunhengWorkspaceV3.state.taskBusy && (window.lunhengWorkspaceV3.state.taskFeedback || '').includes('403')",
                timeout=45000,
            )
            summary['task_model_approve_feedback'] = page.evaluate("() => window.lunhengWorkspaceV3.state.taskFeedback")
            p4c = out_dir / '04c_long_task_model_403.png'
            page.screenshot(path=str(p4c))
            shots['task_model_403'] = str(p4c)

            a_btn = page.locator('[data-v8w-task-act="author_approve"]').first
            a_btn.wait_for(state='visible', timeout=15000)
            a_btn.click()
            page.wait_for_function(
                "() => !window.lunhengWorkspaceV3.state.taskBusy && !!window.lunhengWorkspaceV3.state.taskFeedback",
                timeout=45000,
            )
            summary['task_author_approve_feedback'] = page.evaluate("() => window.lunhengWorkspaceV3.state.taskFeedback")
            summary['task_selected_snapshot'] = page.evaluate("""() => {
              const s = window.lunhengWorkspaceV3.state;
              const t = (s.longTasks || []).find(x => x.task_id === s.selectedLongTaskId) || {};
              return {task_id: t.task_id || null, status: t.status || null, completed_steps: (t.completed_steps || []).length};
            }""")
            p4d = out_dir / '04d_long_task_completed.png'
            page.screenshot(path=str(p4d))
            shots['task_completed'] = str(p4d)

            # 5. Trace explorer with openJiuwen orchestration card
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('trace')")
            page.wait_for_selector('#v8w-openjiuwen-orchestration-card', state='visible', timeout=20000)
            page.evaluate('() => window.scrollTo(0, 0)')
            page.wait_for_timeout(300)
            p5 = out_dir / '05_openjiuwen_workflow_trace.png'
            page.screenshot(path=str(p5))
            shots['orchestration_trace'] = str(p5)

            # 6. Quality dashboard
            page.evaluate("() => window.lunhengWorkspaceV3.switchTab('quality')")
            page.wait_for_timeout(1200)
            p6 = out_dir / '06_quality_dashboard.png'
            page.screenshot(path=str(p6))
            shots['quality_dashboard'] = str(p6)

            summary['page_errors'] = errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    summary['passed'] = (
        bool(summary.get('qasper_full_pipeline', {}).get('audit_chain_valid'))
        and (summary.get('qasper_full_pipeline', {}).get('orchestration') or {}).get('engine') == 'openjiuwen-workflow'
        and '403' in str(summary.get('model_close_feedback'))
        and '403' in str(summary.get('task_model_approve_feedback'))
        and not summary.get('page_errors')
    )
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=WORKTREE_ROOT / 'release' / 'V8-Final' / 'assets' / 'screens')
    parser.add_argument('--receipt', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_qasper_real_run_receipt.json')
    args = parser.parse_args(argv)
    rep = capture_all(args.out_dir, args.receipt)
    print(json.dumps({
        'passed': rep['passed'], 'qasper': rep.get('qasper_full_pipeline'),
        'model_close': rep.get('model_close_feedback'), 'verbal': rep.get('verbal_only_feedback'),
        'task_model_403': rep.get('task_model_approve_feedback'), 'task_snapshot': rep.get('task_selected_snapshot'),
    }, ensure_ascii=False, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
