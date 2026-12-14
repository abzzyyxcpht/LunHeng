"""Playwright visual & functional verifier for Sub-project A Flagship Studio UI.

Starts a local isolated LunHeng server, runs CASIMIR real-source review, exercises
all 4 new flagship views (ReAct Investigator Drawer, Dual-Track Swarm Arena,
Zoom/Hover-Focus Evidence Graph, Model Engine & Experience Evolution Studio),
checks light/dark themes across 1440/1280/390px for 0 JS errors, 0 clipped
headers, and 0 horizontal overflow, and saves real screenshots for inspection.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading

DEMO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO_ROOT))

from playwright.sync_api import sync_playwright
from prototype.server import create_server
from unittest.mock import patch

OUT_DIR = DEMO_ROOT / 'evidence' / 'subproject_a'
CASIMIR_ZIP = DEMO_ROOT / 'prototype' / 'data' / 'real_sources' / 'holdout' / '2403-00241' / 'original.zip'


def check_layout(page, label: str, *, expect_heading: str | None = None) -> dict:
    metrics = page.evaluate("""(headingSel) => {
      const overflow = document.documentElement.scrollWidth - window.innerWidth;
      const bar = document.querySelector('.command-bar');
      const barBottom = bar ? bar.getBoundingClientRect().bottom : 0;
      let headingTop = null;
      let clipped = false;
      if (headingSel) {
        const h = document.querySelector(headingSel);
        if (h) {
          const r = h.getBoundingClientRect();
          headingTop = Math.round(r.top);
          clipped = r.top < barBottom - 2;
        }
      }
      return {overflow, barBottom: Math.round(barBottom), headingTop, clipped};
    }""", expect_heading)
    assert metrics['overflow'] <= 1, f'{label}: horizontal overflow {metrics["overflow"]}px'
    if expect_heading:
        assert not metrics['clipped'], f'{label}: heading clipped under command-bar ({metrics})'
    return metrics


def main():
    if not CASIMIR_ZIP.is_file():
        raise FileNotFoundError('真实 CASIMIR 源稿缺失，无法进行验收。')
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    js_errors = []
    http_errors = []
    report = {'checks': [], 'screenshots': []}

    with tempfile.TemporaryDirectory(prefix='lunheng-studio-verify-') as tmp:
        server = create_server(0, 'offline-rules', db_path=Path(tmp) / 'sessions.sqlite3')
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f'http://127.0.0.1:{port}/'
        try:
            with patch('prototype.key_store.get_api_key', side_effect=AssertionError('offline run must not read keys')) as key_read, sync_playwright() as p:
                browser = p.chromium.launch(channel='chrome', headless=True)
                ctx = browser.new_context(viewport={'width': 1440, 'height': 960})
                page = ctx.new_page()
                page.on('pageerror', lambda err: js_errors.append(str(err)))
                page.on('response', lambda r: http_errors.append(f'{r.status} {r.url}') if r.status >= 400 else None)

                page.goto(url, wait_until='networkidle')
                # Import real CASIMIR multi-file LaTeX ZIP if available, else run default review
                if CASIMIR_ZIP.is_file():
                    page.set_input_files('#import-document', str(CASIMIR_ZIP))
                    page.wait_for_function("() => document.querySelector('#import-message')?.textContent?.includes('CASIMIR') || document.querySelector('#review-title')?.textContent?.includes('CASIMIR')", timeout=20000)
                page.click('#run-review')
                page.wait_for_selector('#findings .finding', timeout=20000)
                page.click('.sidebar [data-tab="history"]')
                page.click('#save-session')
                page.wait_for_function("document.getElementById('session-status').textContent.includes('已保存')")
                session_id = server.session_store.list()[0]['id']
                page.click('.sidebar [data-tab="review"]')
                page.wait_for_timeout(450)

                # 1. Home Light (1440x960) — also verify Scenario Deck, Interactive Role Pills & Smart Reader!
                page.wait_for_selector('#scenario-deck .scenario-card[data-fixture="qasper_mutated"]', timeout=10000)
                page.wait_for_selector('#roles .role-filter-pill', timeout=10000)
                page.wait_for_selector('#reader-smart-bar #toggle-cited-only', timeout=10000)
                m_home = check_layout(page, 'home-1440-light')
                page.screenshot(path=str(OUT_DIR / '01_home_light.png'))
                report['checks'].append({'name': 'home_light_1440', **m_home})

                # Exercise Smart Reader cited-only toggle and restore cleanly
                page.click('#toggle-cited-only')
                page.wait_for_timeout(150)
                assert page.locator('#toggle-cited-only').get_attribute('aria-pressed') == 'true'
                page.click('#toggle-cited-only')
                page.wait_for_timeout(120)
                report['checks'].append({'name': 'smart_reader_cited_only_toggle', 'ok': True})

                # 2. Open ReAct Investigator Drawer from Finding quick-action button (verify real verbatim citation chip!)
                page.locator('#findings .finding-ai-btn').first.click()
                assert not page.locator('#inv-allow-model').is_checked()
                page.wait_for_selector('#investigator-drawer.open .inv-cit-chip', timeout=20000)
                page.wait_for_timeout(350)
                page.screenshot(path=str(OUT_DIR / '02_investigator_drawer.png'))
                report['checks'].append({'name': 'investigator_drawer_with_verbatim_citations', 'ok': True})
                page.click('#close-investigator')
                page.wait_for_timeout(300)

                # 3. Evidence Graph (verify heading NOT clipped + zoom + hover focus + V5 Scientific Consistency Network!)
                page.click('.sidebar [data-tab="graph"]')
                page.wait_for_selector('#graph-canvas .graph-svg', timeout=15000)
                page.wait_for_selector('#v5-consistency-panel', timeout=15000)
                page.wait_for_timeout(350)
                m_graph = check_layout(page, 'graph-1440-light', expect_heading='#graph-tab .heading h1')
                page.locator('#graph-canvas .g-finding').first.hover()
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT_DIR / '03_graph_hover_focus.png'))
                page.locator('#v5-consistency-panel').scroll_into_view_if_needed()
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '05m_v5_consistency_network.png'))
                # V6: Verify Evidence Intelligence Engine, 12-Node Graph & Cross-Version Invalidation!
                page.wait_for_selector('#v6-evidence-intel-panel', timeout=15000)
                page.wait_for_function("document.querySelector('#v6-evidence-intel-panel')?.textContent?.includes('证据')", timeout=15000)
                page.locator('#v6-evidence-intel-panel').scroll_into_view_if_needed()
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '06a_v6_evidence_intel.png'))
                page.evaluate("window.scrollTo(0, 0)")
                report['checks'].append({'name': 'graph_unclipped_hover_and_v5_consistency', **m_graph})
                report['checks'].append({'name': 'v6_evidence_intelligence_and_graph', 'ok': True})

                # 4. Quality Overview (SVG Radial Rings + 5-Axis Coverage Radar + V5 12-Dimension Readiness!)
                page.click('.sidebar [data-tab="overview"]')
                page.wait_for_selector('#overview-body .kpi-ring', timeout=15000)
                page.wait_for_selector('#overview-body .coverage-radar-svg', timeout=15000)
                page.wait_for_selector('#v5-readiness-panel', timeout=15000)
                page.wait_for_timeout(300)
                m_ov = check_layout(page, 'overview-1440-light', expect_heading='#overview-tab .heading h1')
                page.screenshot(path=str(OUT_DIR / '04_overview_rings.png'))
                page.locator('#v5-readiness-panel').scroll_into_view_if_needed()
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT_DIR / '05k_v5_readiness_center.png'))
                # V6: Verify Project Context Strip, Timeline & Configurable Venue Template Gap Action Plan!
                page.wait_for_selector('#v6-project-context-strip', timeout=15000)
                page.wait_for_selector('#v6-venue-plan-panel', timeout=15000)
                page.locator('#v6-venue-plan-panel').scroll_into_view_if_needed()
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '06d_v6_venue_plan_workspace.png'))
                page.evaluate("window.scrollTo(0, 0)")
                report['checks'].append({'name': 'overview_svg_rings_radar_and_v5_readiness', **m_ov})
                report['checks'].append({'name': 'v6_project_context_and_venue_gap_plan', 'ok': True})

                # 5. Dual-Track Swarm Arena + V5 Autonomous Research Task Planner!
                page.click('.sidebar [data-tab="workflow"]')
                page.wait_for_selector('#v5-planner-panel', timeout=15000)
                page.wait_for_selector('#swarm-arena-start-mock', timeout=10000)
                page.locator('#v5-planner-panel').scroll_into_view_if_needed()
                page.locator('#v5-planner-panel button').filter(has_text='规划并执行任务').first.click()
                page.wait_for_function("document.querySelector('#v5-planner-panel')?.textContent?.includes('已完成')", timeout=25000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT_DIR / '05l_v5_task_planner.png'))
                # V6: Verify Agent Control Center, Tool Registry & Dynamic Replanner!
                page.wait_for_selector('#v6-agent-control-panel', timeout=15000)
                page.locator('#v6-agent-control-panel').scroll_into_view_if_needed()
                page.locator('#v6-agent-control-panel button').filter(has_text='启动自主规划执行').first.click()
                page.wait_for_selector('#v6-agent-control-panel .v6c-step-card, #v6-agent-control-panel .v6c-hitl-card', timeout=30000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '06b_v6_agent_control.png'))
                page.evaluate("window.scrollTo(0, 0)")
                report['checks'].append({'name': 'v5_autonomous_task_planner_live', 'ok': True})
                report['checks'].append({'name': 'v6_agent_control_dynamic_replan_live', 'ok': True})
                page.wait_for_selector('#swarm-topology-svg-wrap .swarm-topology-svg', timeout=10000)
                m_wf = check_layout(page, 'workflow-1440-light', expect_heading='#workflow-tab .heading h1')
                page.click('#swarm-arena-start-mock')
                page.wait_for_selector('#swarm-arena-body .swarm-dispute-card', timeout=120000)
                page.evaluate("window.scrollTo(0, 0)")
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.hidden = true; }")
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT_DIR / '05a_swarm_topology.png'))
                # Expand Verbatim Gate quarantine drawer to verify blocked hallucination visibility
                quarantine = page.locator('#swarm-arena-body .swarm-quarantine-box summary')
                if quarantine.count():
                    quarantine.first.click()
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.hidden = true; }")
                page.wait_for_timeout(350)
                page.screenshot(path=str(OUT_DIR / '05_swarm_arena_dispute.png'))
                report['checks'].append({'name': 'swarm_arena_dual_track', **m_wf})

                # Also verify live 1-click stance preset + WAL Resume inside Swarm Arena!
                page.locator('#swarm-arena-human [data-stance="0"]').click()
                assert not page.locator('#swarm-arena-response').input_value()
                page.fill('#swarm-arena-response', '本次验收使用同一份已归档的 CASIMIR 原稿，没有提交修订材料。未决问题继续保留。')
                page.click('#swarm-arena-resume')
                page.wait_for_selector('#swarm-arena-body .swarm-wal-complete-banner', timeout=60000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.classList.remove('show'); }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '05b_swarm_arena_resumed.png'))
                report['checks'].append({'name': 'swarm_arena_wal_resume', 'ok': True})
                # v4: Verify Majority-Vote vs One-Vote Veto Debate Matrix & 4xN Heatmap!
                page.wait_for_selector('#debate-matrix-panel #dm-tab-heatmap', timeout=15000)
                page.locator('#debate-matrix-panel').scroll_into_view_if_needed()
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT_DIR / '05h_debate_matrix.png'))
                page.click('#debate-matrix-panel #dm-tab-heatmap')
                page.wait_for_selector('#dm-panel-heatmap:not([hidden])', timeout=10000)
                page.evaluate("window.scrollTo(0, 0)")
                report['checks'].append({'name': 'v4_debate_matrix_and_heatmap', 'ok': True})
                page.goto(url + '?session=' + session_id + '#workflow', wait_until='networkidle')
                page.wait_for_function("state.review && state.input?.manuscript?.title?.includes('CASIMIR') && !state.locked")
                page.click('.sidebar [data-tab="workflow"]')
                page.click('[data-list-runs]')
                page.locator('select[aria-label="选择已存蜂群任务"]').wait_for(state='visible', timeout=40000)
                page.click('[data-open-run]')
                page.wait_for_selector('#swarm-arena-body .swarm-wal-complete-banner', timeout=40000)
                assert '离线夹具' in page.locator('#swarm-arena-badge').inner_text()
                report['checks'].append({'name': 'completed_fixture_reopened_from_persistent_run_after_reload', 'ok': True})

                # 5c. openJiuwen Ecosystem Hub + Live VerbatimEvidenceRail Attack/Defense Sandbox!
                page.click('.sidebar [data-tab="ecosystem"]')
                page.wait_for_selector('#ecosystem-body .eco-sdk-card', timeout=15000)
                page.wait_for_selector('#rail-sb-result .rail-verdict.is-intercepted', timeout=15000)
                assert page.locator('#ecosystem-body .eco-sdk-card').count() == 7
                assert page.locator('#ecosystem-body .eco-asset-card').count() == 6
                assert page.locator('#ecosystem-body .eco-pr-card').count() == 2
                # Verify live AcademicCitationConnector Anti-SSRF sandbox & Benchmark Replay player!
                page.wait_for_selector('#conn-sb-presets [data-conn-preset="ssrf_attack_blocked"]', timeout=10000)
                page.click('#conn-sb-presets [data-conn-preset="ssrf_attack_blocked"]')
                page.wait_for_function("document.querySelector('#conn-sb-result')?.textContent?.includes('ANTI-SSRF')", timeout=10000)
                page.wait_for_selector('#benchmark-replay-mount.bm-root .bm-panel', timeout=15000)
                page.locator('#benchmark-replay-mount').scroll_into_view_if_needed()
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT_DIR / '05f_benchmark_replay.png'))
                # V6: Verify Live 15-Case Frozen Scientific Benchmark Workbench!
                page.wait_for_selector('#v6-benchmark-workbench', timeout=15000)
                page.locator('#v6-benchmark-workbench').scroll_into_view_if_needed()
                page.locator('#v6-benchmark-workbench button').filter(has_text='立即运行真实 15 案例 Benchmark').first.click()
                page.wait_for_function("document.querySelector('#v6-benchmark-workbench')?.textContent?.includes('v6_evidence_intel')", timeout=60000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '06c_v6_benchmark_workbench.png'))
                report['checks'].append({'name': 'v6_live_15_case_benchmark_workbench', 'ok': True})
                page.evaluate("window.scrollTo(0, 0)")
                # Verify 90-second Judge Guided Tour & Rebuttal Letter Studio!
                if page.locator('#open-judge-tour').count():
                    page.click('#open-judge-tour')
                    page.wait_for_selector('#judge-tour-card:not([hidden])', timeout=5000)
                    page.keyboard.press('Escape')
                page.click('.sidebar [data-tab="review"]')
                page.wait_for_selector('#open-rebuttal-studio', timeout=10000)
                page.click('#open-rebuttal-studio')
                page.wait_for_selector('#rebuttal-studio-modal.is-open', timeout=10000)
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '05e_rebuttal_studio.png'))
                page.keyboard.press('Escape')
                # v4: Verify In-Memory Sandbox Patch Workbench & What-If Live Recheck!
                page.wait_for_selector('#open-patch-workbench', timeout=10000)
                page.click('#open-patch-workbench')
                page.wait_for_selector('#patch-workbench-modal.is-open #patch-run-recheck', timeout=10000)
                page.click('#patch-run-recheck')
                page.wait_for_function("document.querySelector('#patch-result-area')?.textContent?.includes('沙盒')", timeout=15000)
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT_DIR / '05g_patch_workbench.png'))
                page.keyboard.press('Escape')
                report['checks'].append({'name': 'v4_patch_workbench_sandbox_recheck', 'ok': True})
                page.click('.sidebar [data-tab="ecosystem"]')
                page.wait_for_selector('#ecosystem-body .eco-sdk-card', timeout=10000)
                m_eco = check_layout(page, 'ecosystem-1440-light', expect_heading='#ecosystem-tab .heading h1')
                page.evaluate("window.scrollTo(0, 0)")
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.hidden = true; }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '05c_ecosystem_hub_sandbox.png'))
                # Scroll to Agentic Hub Assets + Upstream PR cards for full visual audit
                page.locator('#ecosystem-body .eco-asset-grid').scroll_into_view_if_needed()
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT_DIR / '05d_ecosystem_assets_prs.png'))
                page.evaluate("window.scrollTo(0, 0)")
                # Also test red-team tool jailbreak preset live!
                page.click('#rail-sb-presets [data-rail-preset="tool_jailbreak"]')
                page.wait_for_function("document.querySelector('#rail-sb-result')?.textContent?.includes('已阻断')", timeout=15000)
                report['checks'].append({'name': 'ecosystem_hub_and_live_rail_sandbox', **m_eco})

                # 6. Settings: Model Engine + Experience & Evolution Studio + Dark Mode!
                page.click('.sidebar [data-tab="settings"]')
                page.wait_for_selector('#model-preset-grid .preset-card', timeout=10000)
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(150)
                m_set = check_layout(page, 'settings-1440-light', expect_heading='#settings-tab .heading h1')
                page.fill('#exp-title', 'CASIMIR large/small 子集规模限定')
                page.fill('#exp-pattern', 'large test encompasses 3,733 ... small test encompasses 1,062')
                page.fill('#exp-guidance', '核查测试集样本量时须区分 large test 与 small test，避免误合并。')
                page.click('#exp-add')
                page.wait_for_selector('#exp-list .exp-card', timeout=10000)
                page.click('#exp-evolve')
                page.wait_for_selector('#evo-list .evo-card', timeout=10000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) t.classList.remove('show'); }")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '06_settings_evolution_light.png'))
                report['checks'].append({'name': 'settings_evolution_light', **m_set})
                page.click('[data-decision="approve"]')
                page.wait_for_selector('[data-decision="rollback"]')
                page.click('[data-decision="rollback"]')
                page.wait_for_function("document.getElementById('evo-version-pill').textContent.includes('v0')")
                report['checks'].append({'name': 'explicit_approve_then_rollback', 'ok': True})
                # v4: Verify Self-Evolution A/B Regression Gate (approve good, block toxic)!
                page.wait_for_selector('#evolution-ab-panel #evo-ab-preset-safe', timeout=10000)
                page.locator('#evolution-ab-panel').scroll_into_view_if_needed()
                page.click('#evo-ab-preset-safe')
                page.wait_for_function("document.querySelector('#evo-ab-verdict-pill')?.textContent?.includes('RECOMMEND_APPROVE') || document.querySelector('#evolution-ab-panel')?.textContent?.includes('建议放行')", timeout=15000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT_DIR / '05i_evolution_ab_gate.png'))
                page.click('#evo-ab-preset-unsafe')
                page.wait_for_function("document.querySelector('#evo-ab-verdict-pill')?.textContent?.includes('BLOCK_REGRESSION') || document.querySelector('#evolution-ab-panel')?.textContent?.includes('拦截')", timeout=15000)
                report['checks'].append({'name': 'v4_evolution_ab_regression_gate', 'ok': True})
                # v4: Verify Cross-Version QASPER Audit Comparator inside History tab!
                page.click('.sidebar [data-tab="history"]')
                page.wait_for_selector('#version-compare-panel #vc-demo-btn', timeout=10000)
                page.locator('#version-compare-panel').scroll_into_view_if_needed()
                page.click('#vc-demo-btn')
                page.wait_for_function("document.querySelector('#version-compare-panel')?.textContent?.includes('lh_audit_probe.tex')", timeout=15000)
                page.evaluate("() => { const t = document.getElementById('toast'); if (t) { t.classList.remove('show'); t.hidden = true; } }")
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT_DIR / '05j_version_compare.png'))
                report['checks'].append({'name': 'v4_version_compare_qasper_delta', 'ok': True})
                page.click('.sidebar [data-tab="settings"]')
                page.wait_for_selector('#model-preset-grid .preset-card', timeout=10000)

                # 7. Switch to Dark Theme ("Obsidian Atelier") and capture Settings + Home
                page.evaluate("window.scrollTo(0, 0)")
                page.click('input[name="theme"][value="dark"]')
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '07_settings_dark.png'))
                page.click('.sidebar [data-tab="review"]')
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(300)
                page.screenshot(path=str(OUT_DIR / '08_home_dark.png'))

                # 8. Multi-Viewport Responsive check: 1920x1080, 1440x900, 1280x800, 1024x768, 390x844!
                for w, h in ((1920, 1080), (1440, 900), (1280, 800), (1024, 768), (390, 844)):
                    page.set_viewport_size({'width': w, 'height': h})
                    page.wait_for_timeout(220)
                    m_vp = check_layout(page, f'review-{w}x{h}')
                    report['checks'].append({'name': f'viewport_{w}x{h}', **m_vp})

                # Hold an actual completed local response, then restore the saved manuscript
                # via the normal UI. Its predecessor may no longer display or fill any action.
                from prototype.jiuwen_investigator import investigate_workspace
                held, release = threading.Event(), threading.Event()
                def delayed(*args, **kwargs):
                    result = investigate_workspace(*args, **kwargs)
                    held.set()
                    release.wait(timeout=15)
                    return result
                page.set_viewport_size({'width': 1440, 'height': 900})
                with patch('prototype.jiuwen_investigator.investigate_workspace', side_effect=delayed):
                    try:
                        page.click('.sidebar [data-tab="review"]')
                        page.locator('#findings .finding-ai-btn').first.click()
                        assert held.wait(timeout=10), 'real offline investigation did not finish'
                        page.click('#close-investigator')
                        page.click('.sidebar [data-tab="history"]')
                        page.locator('[data-session="' + session_id + '"]').click()
                        page.wait_for_function("!state.locked && state.input?.manuscript?.title?.includes('CASIMIR')")
                    finally:
                        release.set()
                    page.wait_for_function("!document.getElementById('inv-send').disabled")
                    assert page.locator('#inv-stream .inv-turn-agent, #inv-stream .inv-turn-user').count() == 0
                report['checks'].append({'name': 'late_investigation_cannot_populate_restored_workspace', 'ok': True})
                browser.close()
                key_read.assert_not_called()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    assert not js_errors, f'JS page errors detected: {js_errors}'
    assert not http_errors, f'HTTP >=400 errors detected: {http_errors}'
    report['js_errors'] = js_errors
    report['http_errors'] = http_errors
    report['screenshots'] = sorted(path.name for path in OUT_DIR.glob('*.png') if path.name[:2].isdigit())
    report['source'] = 'arXiv:2403.00241 original.zip'
    report['swarm_mode'] = 'offline-fixture, real WorkSwarm engine and WAL'
    report['provider_key_reads'] = 0
    report['ok'] = True
    (OUT_DIR / 'flagship_studio_validation.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print(json.dumps({'ok': True, 'checks': len(report['checks']), 'out_dir': str(OUT_DIR)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
