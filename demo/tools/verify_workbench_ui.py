"""First-use author journey against the real local API, without model access."""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from verify_v5_ui import guarded_server, launch


def verify_report_preview(context, url):
    page = context.new_page()
    reports, downloads, unexpected, errors = [], [], [], []
    page.on('download', lambda file: downloads.append(file.suggested_filename))
    page.on('pageerror', lambda error: errors.append(str(error)))

    def observe(request):
        if request.url == url + '/api/report' and request.method == 'POST':
            reports.append(request.post_data_json)
        if (request.url.startswith(('http://', 'https://')) and not request.url.startswith(url + '/')
                or request.method == 'POST' and request.url.endswith(
                    ('/api/semantic', '/api/expert-panel', '/api/claim-extraction', '/api/counterevidence'))):
            unexpected.append(request.url)

    page.on('request', observe)
    step = page.locator('#step-report')
    dialog = page.locator('#report-preview')

    def open_report(button, title, signed, check_pending=False):
        count = len(reports)
        held = []
        if check_pending:
            page.route('**/api/report', lambda route: held.append(route))
        try:
            with page.expect_response('**/api/report') as received:
                button.press('Enter')
                if check_pending:
                    expect(dialog).to_be_visible()
                    expect(page.locator('#report-preview-frame')).to_be_hidden()
                    expect(page.locator('#report-preview-html')).to_be_disabled()
                    expect(page.locator('#report-preview-markdown')).to_be_disabled()
                    assert len(held) == 1
                    held[0].continue_()
        finally:
            if check_pending:
                page.unroute('**/api/report')
        response = received.value
        assert response.ok, response.text()
        generated = response.json()
        summary = generated['summary']
        assert summary['title'] == title and summary['input_hash'] == signed['input_hash']
        assert summary['rule_confirmed'] == signed['summary']['confirmed']
        assert len(reports) == count + 1 and reports[-1]['session']['review']['input_hash'] == signed['input_hash']
        expect(dialog).to_be_visible()
        document = page.frame_locator('#report-preview-frame').locator('body')
        expect(document.locator('h1')).to_have_text(title)
        assert title in page.frame_locator('#report-preview-frame').locator('head > title').text_content()
        expect(document).to_contain_text(f"规则已确认 {summary['rule_confirmed']} 项")
        expect(document).to_contain_text(summary['input_hash'])
        assert page.locator('#report-preview-frame').get_attribute('srcdoc') == generated['html']
        return generated

    def assert_download(kind, suffix, report, button=None, *, verify_offline=False):
        count = len(reports)
        with page.expect_download() as event:
            (button if button is not None else page.locator('#report-preview-' + kind)).press('Enter')
        result = event.value
        assert result.suggested_filename.lower().endswith(suffix)
        assert Path(result.path()).read_bytes() == report[kind].encode('utf-8')
        assert len(reports) == count
        if verify_offline:
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / '离线报告.html'
                result.save_as(path)
                reader = context.new_page()
                reader.on('request', lambda req: unexpected.append(req.url) if req.url.startswith(('http://', 'https://')) else None)
                try:
                    reader.goto(path.as_uri())
                    row = reader.locator('.action-items a').nth(1)
                    target = row.get_attribute('href')
                    back = '#' + row.get_attribute('id')
                    row.press('Enter')
                    expect(reader.locator(target)).to_be_focused()
                    assert reader.url.endswith(target)
                    reader.locator(f'a[href="{back}"]').press('Enter')
                    expect(row).to_be_focused()
                    assert reader.url.endswith(back)
                finally:
                    reader.close()
        return result.suggested_filename

    def apply(paper):
        page.locator('#show-input').click()
        page.locator('#input-json').fill(json.dumps(paper, ensure_ascii=False))
        page.locator('#apply-input').click()

    try:
        page.route('**/api/sample', lambda r: r.fulfill(status=503, json={'error':'离线验收：示例未载入'}))
        with page.expect_response('**/api/sample'):
            page.goto(url)
        page.wait_for_function('state.input === null && !state.locked')
        expect(step).to_be_disabled()
        expect(dialog).to_be_hidden()
        page.unroute('**/api/sample')
        page.reload()
        page.wait_for_function('state.input && !state.locked')
        expect(step).to_be_disabled()
        assert not reports and not downloads

        tabs = ('review', 'evidence', 'counter', 'changes', 'workflow', 'history', 'about')
        forbidden_copy = ('不爱吃冻梨', 'openJiuwen智能体创新大赛', 'DEMO阶段', 'DEMO·实际编排',
                          '正在读取引擎状态', '引擎状态不可用', '本地规则审计·规则审查不调用模型',
                          'openJiuwenCore工作流·规则审查不调用模型')
        for tab in tabs:
            page.locator(f'[data-tab="{tab}"]').click()
            expect(page.locator(f'#{tab}-tab')).to_be_visible()
            visible = ''.join(page.locator('body').inner_text().split())
            assert all(phrase not in visible for phrase in forbidden_copy), tab
            expect(page.locator('#engine-status')).to_be_hidden()

        page.locator('[data-tab="review"]').click()
        a = page.evaluate('state.input')
        title_a = '试板 C07 · 初检'
        a['manuscript']['title'] = title_a
        apply(a)
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        first = page.evaluate('state.review')
        assert first['summary']['confirmed'] > 0
        initial = open_report(step, title_a, first)
        assert not downloads
        # Keyboard round-trip stays inside the preview and does not reload the workbench.
        frame = page.frame_locator('#report-preview-frame')
        opener_url = page.url
        link = frame.locator('.action-items a').nth(1)
        target_id = link.get_attribute('href')[1:]
        return_id = link.get_attribute('id')
        link.press('Enter')
        expect(frame.locator('#' + target_id)).to_be_focused()
        frame.locator('a[href="#' + return_id + '"]').press('Enter')
        expect(link).to_be_focused()
        assert page.url == opener_url and len(reports) == 1
        html_name = assert_download('html', '.html', initial, verify_offline=True)
        assert_download('markdown', '.md', initial)
        page.locator('#close-report-preview').press('Enter')
        expect(dialog).to_be_hidden()
        expect(step).to_be_focused()
        assert assert_download('html', '.html', initial, page.locator('#author-report')) == html_name

        page.locator('[data-tab="history"]').click()
        with page.expect_response(lambda r: r.url == url+'/api/sessions' and r.request.method == 'POST') as saved:
            page.locator('#save-session').click()
        assert saved.value.ok, saved.value.text()
        ident = saved.value.json()['id']
        page.wait_for_function('!state.locked')
        page.locator('[data-tab="review"]').click()
        b = json.loads((ROOT / 'prototype/data/sample_revision.json').read_text(encoding='utf-8'))
        title_b = '试板 C07 · 更正后复检'
        b['manuscript']['title'] = title_b
        apply(b)
        expect(step).to_be_disabled()
        expect(dialog).to_be_hidden()
        assert len(reports) == 1
        page.locator('#response').fill('更正本次试板的实验记录。')
        page.locator('#rerun').click()
        page.wait_for_function('state.review?.version === 2 && !state.locked && !state.dirty')
        second = page.evaluate('state.review')
        assert second['summary']['confirmed'] == 0
        current = open_report(step, title_b, second, check_pending=True)
        assert current['html'] != initial['html']
        page.locator('#close-report-preview').click()
        expect(step).to_be_focused()

        draft = '待补第三批记录，暂不提交。'
        page.locator('#response').fill(draft)
        page.locator('[data-tab="history"]').click()
        snapshot = page.evaluate('lunhengJSON.stringify([state.input, authorSessionPayload(), state.dirty])')
        saved_button = page.locator(f'button[data-session-report="{ident}"]')
        expect(saved_button).to_have_text(title_a)
        historical = open_report(saved_button, title_a, first)
        assert_download('markdown', '.md', historical)
        page.keyboard.press('Escape')
        expect(dialog).to_be_hidden()
        expect(saved_button).to_be_focused()
        expect(page.locator('#history-tab')).to_be_visible()
        expect(page.locator('#response')).to_have_value(draft)
        assert page.evaluate('lunhengJSON.stringify([state.input, authorSessionPayload(), state.dirty])') == snapshot
        assert len(reports) == 3 and len(downloads) == 4
        assert not errors and not unexpected, (errors, unexpected)
    finally:
        page.close()


def verify_local_original_pdf(context, url):
    pdf = ROOT / 'prototype/data/public_papers/2021.naacl-main.365.pdf'
    checksum = hashlib.sha256(pdf.read_bytes()).hexdigest()
    source, replay = context.new_page(), context.new_page()

    def check_original(page, number):
        link = page.locator(f'#scope-pages [data-original-page="{number}"]')
        expect(link).to_have_attribute('target', '_blank')
        expect(link).to_have_attribute('rel', 'noopener')
        href = link.get_attribute('href')
        assert href.startswith('blob:') and href.endswith(f'#page={number}')
        assert page.evaluate('''async href => {
            const response = await fetch(href.split('#')[0]);
            if (response.headers.get('Content-Type') !== 'application/pdf') return null;
            const digest = await crypto.subtle.digest('SHA-256', await response.arrayBuffer());
            return [...new Uint8Array(digest)].map(n => n.toString(16).padStart(2, '0')).join('');
        }''', href) == checksum

    try:
        source.goto(url + '/?example=qasper')
        source.wait_for_function('state.provenance?.page_count === 12 && !state.locked')
        check_original(source, 7)
        source.locator('#guide-primary').click()
        expect(source.locator('#guide-primary')).to_have_text('打开数值底稿')
        source.locator('#guide-primary').click()
        excerpt = source.locator('#numeric-rows li').filter(has=source.get_by_text('5,049', exact=True)).first.locator('button').first
        excerpt.click()
        expect(source.locator('#source-content mark.evidence-span')).to_have_text('5,049')
        expect(source.locator('#source-original-page')).to_have_attribute(
            'href', source.locator('#scope-pages [data-original-page="1"]').get_attribute('href'))
        source.locator('#return-to-finding').click()
        expect(excerpt).to_be_focused()
        source.locator('#scope-start').fill('2')
        source.locator('#scope-end').fill('3')
        source.locator('#apply-scope').click()
        source.wait_for_function('state.input?.review_scope?.start_page === 2 && !state.locked')
        check_original(source, 2)
        expect(source.locator('#scope-pages .included')).to_have_count(2)
        expect(source.locator('#source-content [data-original-page="2"]').first).to_have_attribute(
            'href', source.locator('#scope-pages [data-original-page="2"]').get_attribute('href'))
        source.locator('#run-review').click()
        source.wait_for_function('state.review && !state.locked')
        with source.expect_download() as event:
            source.locator('#export').click()
        audit = Path(event.value.path()).read_bytes()
        assert b'blob:' not in audit

        replay.goto(url + '/#history')
        replay.wait_for_function('state.input && !state.locked')
        replay.locator('#import-audit').set_input_files({'name':'scope.json', 'mimeType':'application/json', 'buffer':audit})
        expect(replay.locator('#session-status')).to_contain_text('通过校验')
        replay.locator('[data-tab="review"]').click()
        expect(replay.locator('#attach-original-controls')).to_be_visible()
        expect(replay.locator('#scope-pages a[href]')).to_have_count(0)
        before = replay.evaluate('lunhengJSON.stringify(authorSessionPayload())')
        requests = []
        # /api/insights is a read-only recomputation of view metrics; the guard below still
        # proves that attaching bytes neither mutates the session nor calls a provider.
        replay.on('request', lambda req: requests.append(req.url) if '/api/' in req.url and req.method == 'POST'
                  and not req.url.endswith('/api/insights') else None)
        replay.locator('#attach-original-pdf').set_input_files({'name':pdf.name, 'mimeType':'application/pdf', 'buffer':b'wrong bytes'})
        expect(replay.locator('#attach-original-status')).to_contain_text('文件与审查时的 PDF 不同')
        expect(replay.locator('#scope-pages a[href]')).to_have_count(0)
        replay.locator('#attach-original-pdf').set_input_files({'name':'renamed.pdf', 'mimeType':'application/pdf', 'buffer':pdf.read_bytes()})
        expect(replay.locator('#scope-pages a[href]')).to_have_count(12)
        check_original(replay, 2)
        expect(replay.locator('#apply-scope')).to_be_disabled()
        assert not requests and replay.evaluate('lunhengJSON.stringify(authorSessionPayload())') == before
    finally:
        replay.close()
        source.close()


def check_cli_audit_round_trip(page):
    from prototype.engine import sample_input, verify_review

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / 'source.json'
        audit = folder / 'cli-audit.json'
        exported = folder / 'export.json'
        paper = sample_input()
        paper['manuscript']['title'] = '跨端审计核查'
        paper['experiment']['reported_accuracy'] = 1.0
        paper['author_metadata'] = {'run': int('1234567890' * 6), 'scale': 1e-7, 'offset': -0.0}
        source.write_text(json.dumps(paper, ensure_ascii=False), encoding='utf-8')
        cli = [sys.executable, '-B', '-X', 'utf8', '-m', 'prototype.cli']
        made = subprocess.run([*cli, 'check', str(source), '--no-git', '--audit', str(audit)], cwd=ROOT, capture_output=True)
        assert made.returncode == 1, made.stderr
        original = json.loads(audit.read_text(encoding='utf-8'))['reviews'][0]

        def upload(path):
            with page.expect_response('**/api/import-audit') as response:
                page.locator('#import-audit').set_input_files(path)
            assert response.value.ok
            page.wait_for_function('!state.locked')
            expect(page.locator('#session-status')).to_contain_text('审计包已导入并通过校验')

        def download():
            with page.expect_download() as event:
                page.locator('#export').click()
            event.value.save_as(exported)
            subprocess.run([*cli, 'verify', str(exported)], cwd=ROOT, capture_output=True, check=True)
            reviews = json.loads(exported.read_text(encoding='utf-8'))['reviews']
            assert all(verify_review(review) for review in reviews)
            assert reviews[0]['integrity'] == original['integrity']
            return reviews

        page.locator('[data-tab="history"]').click()
        upload(audit)
        assert len(download()) == 1
        upload(exported)
        page.locator('#save-session').click()
        expect(page.locator('#session-status')).to_contain_text('已保存到本机')
        page.locator('.session-row').filter(has_text=paper['manuscript']['title']).locator('[data-session]').first.click()
        expect(page.locator('#session-status')).to_contain_text('已恢复本地会话')
        with page.expect_download() as event:
            page.locator('#author-report').click()
        report = folder / 'report.html'
        event.value.save_as(report)
        assert paper['manuscript']['title'] in report.read_text(encoding='utf-8')
        page.locator('[data-tab="review"]').click()
        page.locator('#show-input').click()
        editor = page.locator('#input-json')
        raw = editor.input_value()
        assert '"reported_accuracy": 1.0' in raw and str(paper['author_metadata']['run']) in raw
        editor.fill(raw.replace('"reported_accuracy": 1.0', '"reported_accuracy": 1'))
        page.locator('#apply-input').click()
        assert page.evaluate('state.dirty')
        page.locator('#response').fill('将报告准确率改为整数表示。')
        page.locator('#rerun').click()
        page.wait_for_function('state.review?.version === 2 && !state.locked')
        first, revised = download()
        assert type(first['input_snapshot']['experiment']['reported_accuracy']) is float
        assert type(revised['input_snapshot']['experiment']['reported_accuracy']) is int
        assert revised['input_snapshot']['author_metadata'] == paper['author_metadata']


def check_sites_only_edit(page):
    page.locator('[data-tab="review"]').click()
    page.locator('#show-input').click()
    current = json.loads(page.locator('#input-json').input_value())
    current['manuscript']['title'] = '来源单项修订'
    experiment = current['experiment']
    experiment['reported_accuracy'] = 0.99123456789123
    experiment.pop('reported_accuracy_decimals', None)
    page.locator('#input-json').fill(json.dumps(current, ensure_ascii=False))
    page.locator('#apply-input').click()
    field = page.locator('#reported-accuracy')
    if not field.is_visible():
        page.locator('#experiment-info summary').click()
    expect(field).to_have_value('99.12345679')
    expect(page.locator('#experiment-info-status')).to_contain_text('99.123456789123%')
    page.locator('#source-sites').fill('site-B')
    page.locator('#confirm-experiment').click()
    page.locator('#response').fill('补充实验来源。')
    before = page.evaluate('state.review.version')
    page.locator('#rerun').click()
    page.wait_for_function('prior => state.review.version > prior && !state.locked', arg=before)
    page.locator('[data-tab="history"]').click()
    with page.expect_response('**/api/sessions') as saved:
        page.locator('#save-session').click()
    assert saved.value.ok
    row = page.locator('.session-row').filter(has_text=current['manuscript']['title'])
    with page.expect_response('**/api/sessions/*') as restored:
        row.locator('[data-session]').first.click()
    assert restored.value.ok
    data = json.loads(restored.value.text())['review']['input_snapshot']['experiment']
    assert data['sites'] == ['site-B'] and data['reported_accuracy'] == experiment['reported_accuracy']
    assert 'reported_accuracy_decimals' not in data


def verify_numeric_evidence(context, url):
    from prototype.engine import sample_input

    paper = sample_input()
    paper['manuscript']['paragraphs'] = [
        {'id': f'T{i}', 'text': f'🧪 测试集准确率为 {75 + i % 5}.00%。'} for i in range(25)
    ] + [{'id': 'bounds', 'text': '约 52 个样本。列在附录的数字 19，需要追问。见 [12]。'}]
    page = context.new_page()
    requests, errors, model_requests = [], [], []
    page.on('request', lambda r: model_requests.append(r.url) if r.method == 'POST' and r.url.endswith(('/api/claim-extraction', '/api/semantic', '/api/expert-panel')) else None)
    page.on('request', lambda r: requests.append(r) if r.url.endswith('/api/numeric-evidence') else None)
    page.on('pageerror', lambda e: errors.append(str(e)))
    try:
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('#show-input').click()
        page.locator('#input-json').fill(json.dumps(paper, ensure_ascii=False))
        page.locator('#apply-input').click()
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        panel = page.locator('#numeric-evidence')
        expect(panel).to_be_visible()
        assert not panel.evaluate('(el)=>el.open') and not requests
        panel.locator('summary').press('Enter')
        expect(page.locator('#numeric-rows li')).to_have_count(1)
        expect(page.locator('#numeric-rows mark')).to_have_text('19')
        page.get_by_role('button', name='到本段摘录').click()
        expect(page.locator('#evidence-tab')).to_be_visible()
        expect(page.locator('#claim-paragraph')).to_have_value('bounds')
        expect(page.locator('#claim-preview')).to_contain_text('附录的数字 19')
        expect(page.locator('#claim-consent')).not_to_be_checked()
        assert not model_requests
        page.locator('[data-tab="review"]').click()

        page.locator('[data-numeric-group="typed"]').click()
        expect(page.locator('#numeric-rows li')).to_have_count(20)
        row = page.locator('#numeric-rows li').first
        quote = row.locator('mark').text_content()
        row.locator('button').click()
        expect(page.locator('#src-T0 mark.evidence-span')).to_have_text(quote)
        page.locator('#numeric-next').click()
        expect(page.locator('#numeric-rows li')).to_have_count(8)
        expect(page.locator('#numeric-next')).to_be_disabled()
        record_link = page.get_by_role('button', name='测试逐行记录 ↗').first
        record_link.click()
        expect(page.locator('[id="src-experiment.test_rows"]')).to_be_focused()
        expect(page.locator('#source-content mark.evidence-span')).to_have_count(0)
        expect(page.locator('#source-original-page')).to_be_hidden()
        expect(page.locator('#return-to-finding')).to_have_text('返回数值底稿 →')
        page.locator('#return-to-finding').press('Enter')
        expect(record_link).to_be_focused()
        page.locator('#numeric-prev').click()
        expect(page.locator('#numeric-rows li')).to_have_count(20)

        for group, text in [('excluded','12'),('qualified','52')]:
            page.locator(f'[data-numeric-group="{group}"]').click()
            expect(page.locator('#numeric-rows mark')).to_have_text(text)
        before = len(requests)
        page.locator('[data-numeric-group="modifier"]').click()
        expect(page.locator('#numeric-status')).to_contain_text('没有')
        assert len(requests) == before
        page.set_viewport_size({'width':390, 'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.set_viewport_size({'width':1440, 'height':1000})

        page.locator('#response').fill('材料保持原样。')
        page.locator('#rerun').click()
        page.wait_for_function('state.review.version===2 && !state.locked')
        panel.locator('summary').click()
        expect(page.locator('#numeric-binding')).to_contain_text('与上一版一致')
        expect(page.locator('#numeric-rows li')).to_have_count(1)
        delayed = []
        page.route('**/api/numeric-evidence', lambda route: delayed.append(route))
        with page.expect_request('**/api/numeric-evidence'):
            page.locator('[data-numeric-group="typed"]').click()
        route = delayed[0]
        response = page.request.post(url+'/api/numeric-evidence', data=route.request.post_data_json)
        assert response.ok
        edited = json.loads(json.dumps(paper))
        edited['manuscript']['paragraphs'][0]['text'] = '🧪 修订稿报告 65.00%。'
        page.evaluate('doc=>commitInput(doc)', edited)
        expect(panel).to_be_hidden()
        route.fulfill(response=response)
        page.unroute('**/api/numeric-evidence')
        page.wait_for_load_state('networkidle')
        assert not page.locator('#numeric-rows li').count() and not errors, errors
    finally:
        page.close()


def expect_source_quote(page, paragraph_id, quote, offset):
    """Check the actual marked characters, not just the visibility of their paragraph or pane."""
    marks = page.locator('#source-content mark.evidence-span')
    expect(marks).to_have_count(1)
    mark = page.locator(f'[id="src-{paragraph_id}"] mark.evidence-span')
    expect(mark).to_have_text(quote)
    assert mark.evaluate('''m => {
        const host = m.closest('td[data-start], th[data-start], p') || m.parentElement;
        const range = document.createRange();
        range.selectNodeContents(host);
        range.setEndBefore(m);
        return Number(host.dataset.start || 0) + Array.from(range.toString()).length;
    }''') == offset
    # A tall PDF paragraph can be in view while its cited sentence is still hundreds
    # of pixels below the scroll pane. Hit-test the rendered glyph rectangles.
    page.wait_for_function('''() => {
        const m = document.querySelector('#source-content mark.evidence-span');
        return m && Array.from(m.getClientRects()).some(r => {
            const x = r.left + r.width / 2, y = r.top + r.height / 2;
            return r.width && r.height && x >= 0 && y >= 0 && x < innerWidth && y < innerHeight
                && m.contains(document.elementFromPoint(x,y));
        });
    }''', timeout=5000)


def verify_ticket_source_navigation(page):
    before = page.evaluate('lunhengJSON.stringify([state.input, state.review, state.history])')
    prev = page.locator('#source-evidence-prev')
    nxt = page.locator('#source-evidence-next')
    position = page.locator('#source-evidence-position')
    back = page.locator('#return-to-finding')

    def inspect(ticket, index, quotes):
        anchor = page.evaluate('([id, i]) => state.review.findings.find(f => f.id === id).anchors[i]',
                               [ticket, index])
        assert anchor['quote'] == quotes[index]
        expect(position).to_have_text(re.compile(fr'第\s*{index + 1}\s*/\s*{len(quotes)}\s*处'))
        expect_source_quote(page, anchor['paragraph_id'], anchor['quote'], anchor['start'])
        for control, disabled in ((prev, index == 0), (nxt, index == len(quotes) - 1)):
            if disabled:
                expect(control).to_be_disabled()
            else:
                expect(control).to_be_enabled()

    # The calling scenario is already looking at the cell in the initial XNet manuscript.
    accuracy = 'ledger.table_conflict.accuracy.test.xnet'
    values = ['91.4', '92.4']
    inspect(accuracy, 0, values)
    nxt.press('Enter')
    inspect(accuracy, 1, values)
    prev.press('Enter')
    inspect(accuracy, 0, values)
    back.press('Enter')
    card = page.locator(f'[data-finding="{accuracy}"]')
    expect(card).to_be_focused()
    expect(card.locator('details')).to_have_attribute('open', '')

    partition = 'ledger.table_partition.t1.cifar-10'
    card = page.locator(f'[data-finding="{partition}"]')
    if not card.locator('details').evaluate('node => node.open'):
        card.locator('summary').press('Enter')
    card.locator('[data-anchor-index="0"]').press('Enter')
    # All four anchors refer to PG1-T1. Their different offsets must still navigate.
    values = ['60,000', '45,000', '5,000', '9,000']
    for i in range(len(values)):
        if i:
            nxt.press('Enter')
        inspect(partition, i, values)
        expect(page.locator('#src-PG1-T1 .evidence-cell')).to_have_count(1)
    prev.press('Enter')
    inspect(partition, 2, values)
    assert page.evaluate('lunhengJSON.stringify([state.input, state.review, state.history])') == before


def verify_archived_source_navigation(context, url):
    from verify_v5_ui import upload

    page = context.new_page()
    errors, model_requests = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda r: model_requests.append(r.url) if r.method == 'POST' and r.url.endswith(
        ('/api/semantic', '/api/expert-panel', '/api/claim-extraction', '/api/counterevidence')) else None)

    def open_archive(name):
        path = ROOT / 'examples' / name
        archive = json.loads(path.read_text(encoding='utf-8'))
        page.locator('[data-tab="history"]').click()
        with page.expect_response('**/api/import-audit') as imported:
            page.locator('#import-audit').set_input_files(path)
        assert imported.value.ok, imported.value.text()
        expect(page.locator('#session-status')).to_contain_text('审计包已导入并通过校验')
        page.wait_for_function('head => !state.locked && state.review?.integrity.chain_head === head',
                               arg=archive['reviews'][-1]['integrity']['chain_head'])
        return archive

    def check_link(trigger, tab, pid, quote, start):
        fingerprint = page.evaluate('lunhengJSON.stringify(authorSessionPayload())')
        trigger.press('Enter')
        expect(page.locator('#review-tab')).to_be_visible()
        expect_source_quote(page, pid, quote, start)
        page.locator('#return-to-finding').press('Enter')
        expect(page.locator('#' + tab + '-tab')).to_be_visible()
        expect(trigger).to_be_focused()
        assert page.evaluate('lunhengJSON.stringify(authorSessionPayload())') == fingerprint

    try:
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        paper = open_archive('V5_公开论文最终契约审计包.json')
        candidate = paper['semantic']['findings'][0]
        card = page.locator(f'[data-candidate="{candidate["id"]}"]')
        page.set_viewport_size({'width':390, 'height':844})
        page.locator('[data-tab="evidence"]').click()
        paragraphs = {p['id']:p['text'] for p in paper['reviews'][-1]['input_snapshot']['manuscript']['paragraphs']}
        # These are distinct citations into the same long physical page, one near its end.
        assert candidate['evidence'][0]['paragraph_id'] == candidate['evidence'][2]['paragraph_id'] == 'PG7-P1'
        for i in (0, 2):
            evidence = candidate['evidence'][i]
            pid, quote = evidence['paragraph_id'], evidence['quote']
            text = paragraphs[pid]
            assert text.count(quote) == 1
            if i == 0:
                assert text.index(quote) > 4000
            check_link(card.locator('[data-semantic-anchor]').nth(i), 'evidence', pid, quote, text.index(quote))

        page.set_viewport_size({'width':1440, 'height':1000})
        changed = open_archive('V5_修订对照审计包.json')
        page.locator('[data-tab="changes"]').click()
        item = changed['revision']['report']['items'][0]
        mapping = item['evidence'][0]
        match = mapping['matches'][0]
        quote = mapping['original']['quote']
        source = next(p['text'] for p in changed['reviews'][-1]['input_snapshot']['manuscript']['paragraphs']
                      if p['id'] == match['paragraph_id'])
        assert source[match['start']:match['end']] == quote
        revision = page.locator(f'[data-revision-item="{item["candidate_id"]}"] [data-revision-anchor]').first
        check_link(revision, 'changes', match['paragraph_id'], quote, match['start'])

        data = ROOT / 'prototype/data'
        sample = json.loads((data / 'sample.json').read_text(encoding='utf-8'))
        panel = json.loads((data / 'panel_replay_record.json').read_text(encoding='utf-8'))['expert_panel']
        result = page.request.post(url + '/api/review', data=sample)
        assert result.ok, result.text()
        upload(page, {'format':'lunheng.audit.v5', 'reviews':[result.json()], 'expert_panel':panel})
        page.locator('[data-tab="evidence"]').click()
        finding = panel['findings'][0]
        pid, quote = finding['paragraph_id'], finding['quote']
        text = next(p['text'] for p in sample['manuscript']['paragraphs'] if p['id'] == pid)
        assert text.count(quote) == 1
        check_link(page.locator('#panel-findings [data-panel-anchor]').first, 'evidence', pid, quote, text.index(quote))
        assert not errors and not model_requests, (errors, model_requests)
    finally:
        page.close()


def verify_closed_ticket_changes(page, url):
    """Use two real editions of XNet, then import the same last edition with and without its parent."""
    panel = page.locator('#proof-details')
    if not panel.evaluate('node => node.open'):
        panel.locator('summary').first.click()
    ids = page.evaluate('state.review.rebuttal.closed_ids')
    for ticket_id in ids:
        expect(page.locator(f'[data-proof-change-id="{ticket_id}"] .proof-change-pair').first).to_be_visible()
    accuracy = page.locator('[data-proof-change-id="ledger.table_conflict.accuracy.test.xnet"]')
    pair = accuracy.locator('.proof-change-pair').filter(has=page.locator('[data-change-side="before"]', has_text='92.4')).first
    expect(pair.locator('[data-change-side="after"]')).to_contain_text('91.4')
    sample = page.locator('[data-proof-change-id="ledger.table_conflict.sample.test.cifar-10"]')
    pair = sample.locator('.proof-change-pair').filter(has=page.locator('[data-change-side="before"]', has_text='9,000')).first
    expect(pair.locator('[data-change-side="after"]')).to_contain_text('10,000')
    other_id = 'ledger.table_partition.t1.cifar-10'
    other_title = page.evaluate('(id) => state.review.findings.find(x => x.id === id).title', other_id)
    expect(sample).to_contain_text(other_title)
    significance = page.locator('[data-proof-change-id="ledger.significance.PG1-P5"]')
    expect(significance.locator('[data-change-side="after"]').first).to_contain_text('not statistically significant')
    page.set_viewport_size({'width':390, 'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    sample.locator(f'[data-related-closure="{other_id}"]').press('Enter')
    other = page.locator(f'[data-proof-change-id="{other_id}"]')
    expect(other.locator('h3')).to_be_focused()
    other.locator('[data-related-closure="ledger.table_conflict.sample.test.cifar-10"]').press('Enter')
    expect(sample.locator('h3')).to_be_focused()
    pair.locator('[data-change-locate]').first.click()
    page.wait_for_function("document.activeElement.closest('#source-content .source-block')?.textContent.includes('10,000')")
    page.locator('#return-to-finding').click()
    expect(pair.locator('[data-change-locate]').first).to_be_focused()
    page.set_viewport_size({'width':1440, 'height':1000})

    with page.expect_download() as exported:
        page.locator('#export').click()
    audit = json.loads(Path(exported.value.path()).read_text(encoding='utf-8'))
    old, new = audit['reviews']
    payload = page.evaluate('lunhengJSON.stringify(authorSessionPayload())')
    report = page.request.post(url + '/api/report', data='{"session":' + payload + '}',
                               headers={'Content-Type':'application/json'})
    assert report.ok, report.text()
    exported_report = report.json()
    for text in (exported_report['markdown'], exported_report['html']):
        assert '原稿 · v1' in text and '修订稿 · v2' in text
        assert other_title in text and '92.4%' in text and '91.4%' in text
    for reviews in ([new], [old, new]):
        page.locator('[data-tab="history"]').click()
        with page.expect_response('**/api/import-audit') as loaded:
            page.locator('#import-audit').set_input_files({
                'name':'closure-audit.json', 'mimeType':'application/json',
                'buffer':json.dumps({**audit, 'reviews':reviews}, ensure_ascii=False).encode()})
        assert loaded.value.ok
        page.wait_for_function('(n) => state.history.length === n && !state.locked', arg=len(reviews))
        page.locator('[data-tab="review"]').click()
        if not panel.evaluate('node => node.open'):
            panel.locator('summary').first.click()
        if len(reviews) == 1:
            expect(page.locator('.proof-change-pair')).to_have_count(0)
            expect(page.locator('[data-change-locate]')).to_have_count(0)
        else:
            expect(accuracy.locator('[data-change-side="before"]').filter(has_text='92.4').first).to_be_visible()
        assert page.evaluate('state.review.integrity.chain_head') == new['integrity']['chain_head']


def verify_example_catalog(context, url):
    data = ROOT / 'prototype/data'
    example_hash = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    archive = json.loads((ROOT / 'examples/数值主张摘录_离线演示.json').read_text(encoding='utf-8'))
    requests, children, errors = [], [], []
    origin = context.new_page()

    def track(request):
        if request.method == 'POST':
            requests.append(request.url.removeprefix(url))

    def open_example(name):
        if not origin.locator('#example-catalog').is_visible():
            origin.get_by_role('button', name='打开稿例').click()
        link = origin.locator(f'#example-catalog a[data-example="{name}"]')
        with context.expect_page() as opened:
            link.click()
        child = opened.value
        children.append(child)
        child.on('pageerror', lambda error: errors.append(str(error)))
        child.wait_for_load_state('domcontentloaded')
        assert child.evaluate("new URL(location.href).searchParams.get('example')") == name
        assert child.evaluate('window.opener === null')
        return child

    def wait_input(page, digest):
        page.wait_for_function('(hash) => state.provenance?.sha256 === hash && !state.locked', arg=digest)

    context.on('request', track)
    try:
        origin.goto(url)
        origin.wait_for_function('state.input && !state.locked')
        doc = origin.evaluate('state.input')
        doc['manuscript']['title'] = '作者工作区中的稿件'
        origin.locator('#show-input').click()
        origin.locator('#input-json').fill(json.dumps(doc, ensure_ascii=False))
        origin.locator('#apply-input').click()
        origin.locator('#run-review').click()
        origin.wait_for_function('state.review && !state.locked')
        origin.locator('#response').fill('未提交的补证说明')
        snapshot = origin.evaluate('lunhengJSON.stringify([state.input,state.review,state.history])')
        requests.clear()

        latex = open_example('latex')
        initial_hash = example_hash(data / 'latex_showcase.tex')
        wait_input(latex, initial_hash)
        latex.reload()
        wait_input(latex, initial_hash)
        assert latex.evaluate('state.review === null') and '/api/review' not in requests
        expect(latex.locator('table.source-table')).to_have_count(2)
        with latex.expect_response('**/api/review') as checked:
            latex.locator('#guide-primary').click()
        assert checked.value.ok
        expect(latex.locator('#confirmed')).to_have_text('4')
        expect(latex.locator('#guide-primary')).to_have_text('核对正文与表格')
        latex.locator('#guide-primary').click()
        expect(latex.locator('.evidence-cell mark')).to_have_text('91.4')
        with latex.expect_response('**/api/examples/latex-revised') as revised:
            latex.locator('#load-revision').click()
        assert revised.value.ok
        wait_input(latex, example_hash(data / 'latex_showcase_revised.tex'))
        assert latex.evaluate('state.dirty && state.review.version === 1')
        latex.locator('#response').fill('已按原表修订四处数值。')
        latex.locator('#rerun').click()
        expect(latex.locator('#resolved')).to_have_text('4')
        expect(latex.locator('#confirmed')).to_have_text('0')
        assert latex.evaluate('state.review.rebuttal.closed_ids.length === 4 && state.history.length === 2')
        verify_closed_ticket_changes(latex, url)

        qasper = open_example('qasper')
        pdf_hash = example_hash(data / 'public_papers/2021.naacl-main.365.pdf')
        for visit in range(2):
            if visit:
                qasper.reload()
            wait_input(qasper, pdf_hash)
            assert qasper.evaluate("state.review === null && state.provenance.media_type === 'application/pdf' && state.provenance.page_count === 12")
            assert qasper.evaluate("state.input.manuscript.paragraphs.some(p=>p.page===1 && p.text.includes('5,049')) && state.input.manuscript.paragraphs.some(p=>p.page>1)")

        expect(qasper.locator('#review-title')).to_have_text('A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers')
        qasper.locator('#guide-primary').click()
        expect(qasper.locator('#guide-primary')).to_have_text('打开数值底稿')
        qasper.locator('#guide-primary').click()
        expect(qasper.locator('#numeric-rows mark').filter(has_text='5,049').first).to_be_visible()

        excerpt = open_example('excerpt')
        for visit in range(3):
            if visit:
                excerpt.reload()
            excerpt.wait_for_function("state.claimExtractions?.length && !state.locked")
            expect(excerpt.locator('#evidence-tab')).to_be_visible()
            expect(excerpt.locator('#claim-paragraph')).to_have_value('P3')
            expect(excerpt.locator('#claim-results')).to_contain_text('95%')
            assert excerpt.evaluate('state.claimExtractions') == archive['claim_extractions']
            assert excerpt.evaluate('state.review.integrity.chain_head') == archive['reviews'][-1]['integrity']['chain_head']
        assert not errors, errors
        # The reader started one review for each manuscript and one LaTeX recheck.
        assert requests.count('/api/review') == 2 and requests.count('/api/rebuttal') == 1
        assert not set(requests).intersection({'/api/semantic', '/api/counterevidence', '/api/expert-panel', '/api/claim-extraction'})
        assert origin.evaluate('lunhengJSON.stringify([state.input,state.review,state.history])') == snapshot
        expect(origin.locator('#response')).to_have_value('未提交的补证说明')
    finally:
        context.remove_listener('request', track)
        for child in children:
            child.close()
        origin.close()


def verify_saved_session_library(context, url):
    from prototype.engine import rebuttal, review, sample_input
    from prototype.tests.test_revision import baseline_fixture

    page = context.new_page()
    children, deletes, unwanted, sample_reads, errors = [], [], [], [], []
    prefix = '分页验收稿件'
    twins = prefix + ' <同名校样> A&B [%_+]'
    api = url + '/api/sessions'
    rows = page.locator('#session-list .session-row')
    search = page.locator('#session-search')

    def inspect_request(request):
        if request.method == 'DELETE':
            deletes.append(request.url)
        if request.method == 'GET' and (request.url == url + '/api/sample' or request.url.startswith(url + '/api/examples/')):
            sample_reads.append(request.url)
        if request.method == 'POST' and request.url.endswith(('/api/review', '/api/semantic', '/api/claim-extraction', '/api/expert-panel', '/api/counterevidence')):
            unwanted.append(request.url)

    def ids():
        return {row['id'] for row in page.request.get(api).json()['sessions']}

    def menu_action(ident, action):
        control = page.locator(f'[data-session-{action}="{ident}"]')
        if not control.is_visible():
            page.locator(f'[data-session-more="{ident}"]').click()
        return control

    workspace = "() => lunhengJSON.stringify([state.input,state.review,state.history,$('response').value,$('input-json').value])"
    context.on('request', inspect_request)
    page.on('pageerror', lambda error: errors.append(str(error)))
    try:
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        page.locator('#response').fill('批注尚未写完，请保留这个窗口。')
        page.locator('#show-input').click()
        page.locator('#input-json').fill('{"manuscript": "尚未提交的稿件编辑')
        before = page.evaluate(workspace)
        unwanted.clear()
        sample_reads.clear()
        created = []
        for i in range(9):
            doc = sample_input()
            doc['manuscript']['title'] = twins if i in (0, 8) else f'{prefix} {i}'
            if i == 4:
                doc['manuscript']['title'] += ' [XY+]'  # Would match if entered % and _ were interpreted as wildcards.
            doc['manuscript']['paragraphs'][0]['text'] += f' 记录 {i}。'
            if i in (0, 8):
                doc['experiment']['reported_accuracy'] = 1.0
                saved = baseline_fixture(doc)
                latest = rebuttal(saved['review'], doc, f'同名会话的第 {i} 份回复。')
                saved.update(review=latest, history=[saved['review'], latest])
            else:
                saved = {'review': review(doc)}
            response = page.request.post(api, data=json.dumps(saved, ensure_ascii=False).encode('utf-8'),
                                         headers={'Content-Type':'application/json'})
            assert response.ok, response.text()
            created.append(response.json()['id'])
            if i == 0:
                original = saved
        selected = created[0]  # Oldest row, alone on the second filtered page.
        all_saved = ids()
        page.locator('[data-tab="history"]').click()
        search.fill('  [%_+]  ')
        expect(rows).to_have_count(2)
        assert set(rows.locator('[data-session-report]').evaluate_all('(buttons)=>buttons.map(b=>b.dataset.sessionReport)')) == {selected, created[-1]}
        search.fill(prefix + ' 没有这样的标题')
        expect(page.locator('#session-no-match')).to_be_visible()
        expect(rows).to_have_count(0)
        page.locator('#clear-session-search').click()
        expect(search).to_have_value('')
        search.fill(prefix)
        expect(rows).to_have_count(8)
        page.locator('#session-next').click()
        expect(rows).to_have_count(1)
        page.locator('#session-prev').click()
        expect(rows).to_have_count(8)
        page.locator('#session-next').click()
        expect(rows).to_have_count(1)
        expect(rows.locator('[data-session-report]')).to_have_attribute('data-session-report', selected)

        # A refresh failure must leave the last page and the pending author's response readable.
        page.route(api, lambda route: route.fulfill(status=503, json={'error':'暂时无法读取记录'}))
        try:
            page.locator('#refresh-sessions').click()
            expect(page.locator('#session-status')).to_contain_text('暂时无法读取记录')
            expect(rows.locator('[data-session-report]')).to_have_attribute('data-session-report', selected)
            assert page.evaluate(workspace) == before
        finally:
            page.unroute(api)
        page.locator('#refresh-sessions').click()
        expect(page.locator('#session-status')).not_to_contain_text('暂时无法读取记录')

        page.set_viewport_size({'width':390,'height':844})
        more = rows.locator('[data-session-more]')
        more.press('Enter')
        expect(more).to_have_attribute('aria-expanded', 'true')
        for control in rows.locator('.saved-session-more a, .saved-session-more button').all():
            box = control.bounding_box()
            assert box and box['x'] >= 0 and box['x'] + box['width'] <= 391, box
        more.press('Tab')
        expect(rows.locator('[data-session-open]')).to_be_focused()
        page.keyboard.press('Escape')
        expect(more).to_be_focused()
        expect(more).to_have_attribute('aria-expanded', 'false')
        with context.expect_page() as opened:
            menu_action(selected, 'open').click()
        child = opened.value
        children.append(child)
        child.on('pageerror', lambda error: errors.append(str(error)))
        head = original['review']['integrity']['chain_head']
        for visit in range(2):
            if visit:
                child.reload()
            child.wait_for_function('h => state.review?.integrity?.chain_head === h && !state.locked', arg=head)
            assert child.evaluate("new URL(location.href).searchParams.get('session')") == selected
            assert child.evaluate('window.opener === null && state.history.length === 2')
            assert twins in child.title()
        assert page.evaluate(workspace) == before and not sample_reads, sample_reads

        with tempfile.TemporaryDirectory() as tmp:
            with page.expect_download() as backup:
                menu_action(selected, 'export').click()
            path = Path(tmp) / 'saved.json'
            assert selected[:8] in backup.value.suggested_filename and backup.value.suggested_filename.endswith('.json')
            backup.value.save_as(path)
            audit = json.loads(path.read_text(encoding='utf-8-sig'))
            assert audit['reviews'] == original['history'] and audit['triage'] == original['triage']
            verified = subprocess.run([sys.executable, '-m', 'prototype.cli', 'verify', str(path)], cwd=ROOT,
                                      capture_output=True, text=True, encoding='utf-8', errors='replace')
            assert verified.returncode == 0, verified.stderr
            imported = context.new_page()
            children.append(imported)
            imported.goto(url)
            imported.wait_for_function('state.input && !state.locked')
            imported.locator('[data-tab="history"]').click()
            imported.locator('#import-audit').set_input_files(path)
            expect(imported.locator('#session-status')).to_contain_text('通过校验')
            assert imported.evaluate('state.review.integrity.chain_head') == head
            assert imported.evaluate('state.semantic') == original['semantic']
        assert ids() == all_saved

        dialog = page.locator('#session-remove-dialog')
        menu_action(selected, 'remove').click()
        expect(dialog).to_contain_text(twins)
        expect(page.locator('#session-remove-record time')).to_have_attribute('datetime', re.compile(r'\d{4}-\d\d-\d\d'))
        expect(page.locator('#session-remove-cancel')).to_be_focused()
        with page.expect_download() as copy_before_removal:
            page.locator('#session-remove-backup').press('Enter')
        assert json.loads(Path(copy_before_removal.value.path()).read_bytes()) == audit
        expect(dialog).to_be_visible()
        expect(page.locator('#session-remove-backup')).to_be_focused()
        page.keyboard.press('Escape')
        expect(dialog).to_be_hidden()
        expect(more).to_be_focused()
        assert not deletes and ids() == all_saved
        menu_action(selected, 'remove').click()
        record_url = api + '/' + selected
        page.route(record_url, lambda route: route.fulfill(status=503, json={'error':'暂时无法移除记录'}))
        try:
            page.locator('#session-remove-confirm').click()
            expect(page.locator('#session-remove-status')).to_contain_text('暂时无法移除记录')
            expect(page.locator('#session-remove-confirm')).to_be_focused()
            assert ids() == all_saved and page.evaluate(workspace) == before
        finally:
            page.unroute(record_url)
        assert deletes == [record_url]
        deletes.clear()
        # If the list refresh fails after DELETE succeeds, the removed record must still disappear.
        page.route(api, lambda route: route.fulfill(status=503, json={'error':'刷新暂时中断'}))
        try:
            with page.expect_response(lambda r: r.request.method == 'DELETE' and r.url == record_url) as deleted:
                page.locator('#session-remove-confirm').click()
            assert deleted.value.ok
            expect(dialog).to_be_hidden()
            expect(rows).to_have_count(8)
        finally:
            page.unroute(api)
        page.locator('#refresh-sessions').click()
        expect(rows).to_have_count(8)
        expect(search).to_have_value(prefix)
        assert set(rows.locator('[data-session-report]').evaluate_all('(buttons)=>buttons.map(b=>b.dataset.sessionReport)')) == set(created[1:])
        assert ids() == all_saved - {selected} and deletes == [api+'/'+selected]
        assert page.evaluate(workspace) == before and not unwanted and not errors, (unwanted, errors)

        # A new save inserts ahead of the last visible row and moves that row to page two.
        # Keep the keyboard reader on the same action for the same record.
        oldest = created[1]
        opened_action = menu_action(oldest, 'open')
        opened_action.focus()
        with imported.expect_response(lambda r: r.url == api and r.request.method == 'POST') as saved_again:
            imported.locator('#save-session').click()
        new_id = saved_again.value.json()['id']
        expect(rows).to_have_count(1)
        expect(opened_action).to_be_focused()
        expect(rows.locator('[data-session-more]')).to_have_attribute('aria-expanded', 'true')
        page.locator('#session-prev').focus()
        page.keyboard.press('Enter')
        expect(rows.locator(f'[data-session-report="{new_id}"]')).to_be_visible()
        expect(search).to_have_value(prefix)
        assert page.evaluate(workspace) == before
        # The previously opened copy still works in memory; its removed bookmark has a useful landing place.
        assert child.evaluate('state.review.integrity.chain_head') == head
        child.reload()
        expect(child.locator('#history-tab')).to_be_visible()
        expect(child.locator('#session-status')).to_contain_text('会话不存在')
        assert child.evaluate("!new URL(location.href).searchParams.has('session') && location.hash === '#history'")
        assert not unwanted and not errors, (unwanted, errors)
    finally:
        context.remove_listener('request', inspect_request)
        for child in children:
            child.close()
        page.close()


def verify_word_review(context, url, output=None):
    examples = ROOT / 'examples'
    draft, revision = (examples / name for name in ('XNet_初稿.docx', 'XNet_修订稿.docx'))
    draft_hash, revision_hash = (hashlib.sha256(path.read_bytes()).hexdigest() for path in (draft, revision))
    ticket = 'ledger.table_conflict.accuracy.test.xnet'
    reply = '已逐项核对表 1，摘要中的测试准确率已订正为 91.4%。'
    errors = []

    for width in (1440, 390):
        origin = context.new_page()
        page = origin
        try:
            origin.on('pageerror', lambda error: errors.append(str(error)))
            origin.set_viewport_size({'width':width, 'height':1000 if width == 1440 else 844})
            origin.goto(url)
            origin.wait_for_function('state.input && !state.locked')
            if width == 1440:
                picker = origin.locator('#import-document')
                assert '.docx' in picker.get_attribute('accept').split(',')
                picker.set_input_files(draft)
            else:
                origin.get_by_role('button', name='打开稿例').click()
                with context.expect_page() as opened:
                    origin.locator('#example-catalog [data-example="word"]').click()
                page = opened.value
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('window.opener === null')
            page.wait_for_function('hash => state.provenance?.sha256 === hash && !state.locked', arg=draft_hash)
            expect(page.locator('#review-title')).to_have_text('XNet 在小尺寸图像分类中的表现')
            expect(page.locator('#guide-material')).to_contain_text('9 段原文 · 1 张表')
            table = page.locator('#source-content .source-table')
            expect(table).to_have_accessible_name(re.compile('固定测试集上的分类结果'))
            expect(page.locator('#source-content p').filter(has_text='固定测试集上的分类结果')).to_have_count(1)
            expect(table.locator('thead')).to_contain_text('测试准确率')
            expect(table.locator('tbody tr').last).to_contain_text('91.4')
            expect(page.locator('#source-content [data-original-page]')).to_have_count(0)
            page.locator('#guide-primary').click()
            page.wait_for_function('state.review && !state.locked')
            expect(page.locator('#confirmed')).to_have_text('1')
            expect(page.locator('#guide-primary')).to_have_text('核对正文与表格')
            page.locator('#guide-primary').click()
            anchors = page.evaluate('id => state.review.findings.find(f => f.id === id).anchors',ticket)
            for index, value in enumerate(('91.4','92.4')):
                if index:
                    page.locator('#source-evidence-next').press('Enter')
                anchor = anchors[index]
                expect_source_quote(page, anchor['paragraph_id'], value, anchor['start'])
                location = 'Word 第 1 张表 · 第 3 行第 2 列' if index == 0 else 'Word 第 3 段'
                expect(page.locator('#source-evidence-context')).to_contain_text(location)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if output and index == 0:
                    expect(page.locator('#toast')).to_be_hidden(timeout=6000)
                    page.screenshot(path=output/f'Word原文定位-{width}.png', animations='disabled')
            page.locator('#return-to-finding').click()
            page.locator('#step-report').click()
            first_report = page.frame_locator('#report-preview-frame').locator('body')
            for location in ('Word 第 3 段','Word 第 1 张表','第 3 行第 2 列'):
                expect(first_report).to_contain_text(location)
            with page.expect_download() as first_export:
                page.locator('#report-preview-markdown').click()
            markdown = Path(first_export.value.path()).read_text(encoding='utf-8')
            assert 'Word 第 3 段' in markdown and '91.4' in markdown and '92.4' in markdown
            page.locator('#close-report-preview').click()
            page.locator('#response').fill(reply)
            snapshot = page.evaluate('lunhengJSON.stringify([state.input,state.history,state.provenance])')
            page.locator('#revision-files').set_input_files({'name':'无法读取.docx',
                'mimeType':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                'buffer':b'An incomplete Word file'})
            expect(page.locator('#revision-status')).to_contain_text('导入失败')
            expect(page.locator('#response')).to_have_value(reply)
            assert page.evaluate('lunhengJSON.stringify([state.input,state.history,state.provenance])') == snapshot
            if width == 390:
                page.locator('#load-revision').click()
            else:
                with page.expect_file_chooser() as chooser:
                    page.locator('#load-revision').click()
                chooser.value.set_files(revision)
            page.wait_for_function('h => state.provenance?.sha256 === h && state.dirty && !state.locked',arg=revision_hash)
            expect(page.locator('#response')).to_have_value(reply)
            page.locator('#rerun').click()
            page.wait_for_function('state.review?.version === 2 && !state.locked')
            result = page.evaluate('state.review')
            assert result['rebuttal']['closed_ids'] == [ticket] and result['rebuttal']['response'] == reply
            expect(page.locator('#confirmed')).to_have_text('0')
            expect(page.locator('#resolved')).to_have_text('1')
            page.locator('#step-report').click()
            body = page.frame_locator('#report-preview-frame').locator('body')
            for value in ('XNet 在小尺寸图像分类中的表现','92.4','91.4','Word 第 3 段'):
                expect(body).to_contain_text(value)
            change = body.locator('tr:has(del)')
            expect(change.locator('del')).to_have_text('92.4%')
            expect(change.locator('td').filter(has_text='Word 第 3 段')).to_have_count(2)
            expect(change.locator('ins')).to_have_text('91.4%')
            with page.expect_download() as exported:
                page.locator('#report-preview-html').click()
            assert Path(exported.value.path()).read_bytes() == page.locator('#report-preview-frame').get_attribute('srcdoc').encode()
            if width == 1440:
                page.locator('#close-report-preview').click()
                with page.expect_download() as audited:
                    page.locator('#export').click()
                audit = Path(audited.value.path())
                assert len(json.loads(audit.read_bytes())['reviews']) == 2
                with tempfile.TemporaryDirectory() as temp:
                    restored = Path(temp) / '从审计包还原.html'
                    cli = subprocess.run([sys.executable,'-B','-m','prototype.cli','report',str(audit),'--html',str(restored)],
                                         cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
                    assert cli.returncode == 0, cli.stderr
                    assert restored.read_bytes() == Path(exported.value.path()).read_bytes()
                if output:
                    exported.value.save_as(output / 'XNet-Word作者复核报告.html')
                    audited.value.save_as(output / 'XNet-Word双版本审计包.json')
            if page is not origin:
                assert origin.evaluate('state.review === null && !state.provenance')
                origin.evaluate('''([name, bytes]) => {
                    const files = new DataTransfer();
                    files.items.add(new File([new Uint8Array(bytes)], name));
                    window.dispatchEvent(new DragEvent('drop', {dataTransfer:files,bubbles:true,cancelable:true}));
                }''', [draft.name, list(draft.read_bytes())])
                origin.wait_for_function('h => state.provenance?.sha256 === h && !state.locked', arg=draft_hash)
                expect(origin.locator('#source-content .source-table')).to_have_count(1)
        finally:
            if page is not origin:
                page.close()
            origin.close()
    assert not errors, errors


def main():
    checks, errors = [], []
    shots = ROOT / 'evidence/iteration_20261023'
    shots.mkdir(parents=True, exist_ok=True)
    with guarded_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000}, accept_downloads=True)
        verify_report_preview(context, url)
        checks.extend(['all_workspaces_omit_permanent_competition_and_runtime_badges',
                       'report_preview_downloads_both_formats_from_one_local_report_and_restores_focus',
                       'saved_report_preview_preserves_the_active_manuscript_history_and_response_draft'])
        verify_example_catalog(context, url)
        checks.append('example_catalog_opens_real_material_in_new_tabs_without_replacing_author_draft_or_calling_models')
        checks.append('closed_ticket_excerpts_locate_current_changes_and_replay_only_with_their_linked_previous_snapshot')
        verify_numeric_evidence(context, url)
        checks.append('numeric_ledger_is_lazy_version_bound_paged_and_locates_exact_source')
        verify_archived_source_navigation(context, url)
        checks.extend(['archived_semantic_citations_open_separate_visible_quotes_on_the_same_long_pdf_page',
                       'archived_revision_and_panel_citations_restore_their_exact_origin_buttons_without_model_calls'])
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        expect(page.locator('#guide-primary')).to_be_visible()
        expect(page.locator('#guide-primary')).to_have_text('开始本机核查')
        expect(page.locator('#guide-material')).to_contain_text('合成示例')
        expect(page.locator('#review-title')).to_have_text(page.evaluate('state.input.manuscript.title'))
        expect(page.locator('#review-proof')).to_be_hidden()
        expect(page.locator('#toast')).to_be_hidden()
        design = page.evaluate("""() => {
          const weights = [...new Set([...document.querySelectorAll('body *')]
            .filter(e => { const r=e.getBoundingClientRect(),c=getComputedStyle(e); return c.display!=='none' && r.width && r.height; })
            .map(e => getComputedStyle(e).fontWeight))];
          const action = document.querySelector('.action-bar').getBoundingClientRect();
          const source = document.querySelector('#source-content').getBoundingClientRect();
          return {weights, actionTop: action.top, sourceTop: source.top,
                  overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth};
        }""")
        assert set(design['weights']) <= {'400', '500', '600'}, design['weights']
        assert not design['overflow']
        assert design['actionTop'] < design['sourceTop']
        page.screenshot(path=str(shots / 'workbench_start.png'), full_page=True)
        checks.append('first_action_visible_with_honest_material_identity')
        checks.append('ui_uses_supported_chinese_weights_without_horizontal_overflow_or_buried_primary_action')

        # Keyboard shortcuts change tabs, and a real pointer press leaves a short ink ripple.
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'2',altKey:true,bubbles:true,cancelable:true}))")
        expect(page.locator('#evidence-tab')).to_be_visible()
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'1',altKey:true,bubbles:true,cancelable:true}))")
        expect(page.locator('#review-tab')).to_be_visible()
        assert page.locator('.sidebar .nav').nth(0).get_attribute('aria-keyshortcuts') == 'Alt+1'
        checks.append('alt_number_shortcuts_switch_workspaces_and_are_exposed_to_assistive_technology')
        page.locator('#run-review').evaluate(
            "e => e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerId:1,clientX:350,clientY:670}))")
        expect(page.locator('.action-bar .ink-ripple')).to_have_count(1)
        page.wait_for_timeout(650)
        expect(page.locator('.action-bar .ink-ripple')).to_have_count(0)
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'j',bubbles:true}))")
        expect(page.locator('.keyboard-hint kbd[data-key="j"]')).to_have_class(re.compile(r'is-pressed'))
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keyup',{key:'j',bubbles:true}))")
        expect(page.locator('.keyboard-hint kbd[data-key="j"]')).not_to_have_class(re.compile(r'is-pressed'))
        checks.append('ink_ripple_and_keycap_feedback_follow_pointer_and_keyboard_state')

        page.locator('#guide-primary').click()
        page.wait_for_function('state.review && !state.locked')
        expect(page.locator('#guide-title')).to_contain_text('核查完成')
        expect(page.locator('#guide-primary')).to_have_text('定位问题与证据')
        first = page.evaluate('state.review.findings[0]')
        original = page.evaluate('state.review')
        checks.append('guided_action_runs_real_deterministic_review')
        for status in ('all', 'confirmed', 'unverified', 'resolved'):
            count = len(original['findings']) if status == 'all' else original['summary'][status]
            expect(page.locator(f'[data-filter="{status}"] .filter-count')).to_have_text(str(count))
        checks.append('status_filters_show_actual_unfiltered_ticket_counts')
        expect(page.locator('#review-proof')).to_be_visible()
        expect(page.locator('#proof-summary')).to_contain_text('本轮核查记录')
        expect(page.locator('#proof-method')).to_contain_text(f"{len(original['roles'])} 类检查")
        page.locator('#proof-details > summary').click()
        expect(page.locator('[data-proof-finding]')).to_have_count(len(original['findings']))
        checks.append('actual_review_roles_and_tickets_are_visible_without_simulated_progress')

        page.locator('#finding-search').fill(first['id'])
        expect(page.locator('#findings .finding')).to_have_count(1)
        page.locator('[data-filter="resolved"]').click()
        expect(page.locator('#findings .finding')).to_have_count(0)
        expect(page.locator('#finding-search-status')).to_contain_text('0')
        page.locator('[data-filter="all"]').click()
        page.locator('#finding-search').fill('<script>no match</script>')
        expect(page.locator('#findings .finding')).to_have_count(0)
        page.locator('#clear-finding-search').click()
        expect(page.locator('#findings .finding')).to_have_count(len(original['findings']))
        page.locator('[data-filter="resolved"]').click()
        page.locator('#finding-search').fill('当前组合没有结果')
        page.locator('#reset-finding-filters').click()
        expect(page.locator('#findings .finding')).to_have_count(len(original['findings']))
        expect(page.locator('#finding-search')).to_have_value('')
        expect(page.locator('#finding-search')).to_be_focused()
        expect(page.locator('[data-filter="all"]')).to_have_attribute('aria-pressed', 'true')
        checks.append('empty_search_has_one_action_to_restore_all_tickets_and_focus')
        assert page.evaluate('state.review') == original
        checks.append('search_intersects_status_and_never_changes_review')
        page.locator('[data-filter="resolved"]').click()
        page.locator('#finding-search').fill('此处无结果')
        page.locator('[data-proof-finding]').first.click()
        expect(page.locator('#findings .finding')).to_have_count(1)
        expect(page.locator('#findings .finding')).to_be_focused()
        expect(page.locator('#findings details')).to_have_attribute('open', '')
        assert page.evaluate('state.review') == original
        page.locator('#clear-finding-search').click()
        checks.append('proof_ticket_action_restores_matching_evidence_despite_old_search_and_filter')

        page.locator('#guide-primary').click()
        page.locator('#findings [data-anchor]').first.click()
        expect(page.locator('.source-block.highlight')).to_have_count(1)
        expect(page.locator('#source-evidence-context')).to_be_visible()
        expect(page.locator('#source-evidence-context')).to_contain_text(first['title'])
        expect(page.locator('.source-block.highlight')).to_be_focused()
        page.locator('#return-to-finding').focus()
        page.keyboard.press('Enter')
        expect(page.locator('#findings .finding').first).to_be_focused()
        expect(page.locator('#findings .finding').first.locator('details')).to_have_attribute('open', '')
        page.locator('#findings [data-anchor="experiment.sites"]').evaluate('(button) => button.closest("details").open = true')
        page.locator('#findings [data-anchor="experiment.sites"]').click()
        expect(page.locator('[id="src-experiment.reported_accuracy"]')).to_be_focused()
        expect(page.locator('#source-evidence-context')).to_contain_text('样本来源站点')
        page.locator('#return-to-finding').click()
        # A string appearing in another paragraph is not a source identity.
        # Only the rendered test DOM changes; the signed review remains intact.
        page.evaluate('''() => {
            document.querySelector('#src-manuscript').append(' missing-evidence-anchor');
            document.querySelector('#findings [data-anchor]').dataset.anchor = 'missing-evidence-anchor';
        }''')
        page.locator('#findings [data-anchor]').first.click()
        expect(page.locator('#toast')).to_contain_text('当前材料中未找到')
        expect(page.locator('#src-manuscript')).not_to_be_focused()
        page.evaluate('renderFindings()')
        assert page.evaluate('state.review') == original
        checks.append('source_roundtrip_restores_keyboard_focus_and_never_guesses_a_missing_anchor')
        checks.append('guided_evidence_keeps_source_navigation')

        page.locator('#step-rebuttal').click()
        expect(page.locator('#response')).to_be_focused()
        page.locator('#response').fill('暂时只说明情况，没有改动材料。')
        page.locator('#rerun').click()
        page.wait_for_function('state.review?.version === 2 && !state.locked')
        assert page.evaluate('state.review.summary.confirmed') == original['summary']['confirmed']
        expect(page.locator('#guide-title')).to_contain_text('仍有')
        expect(page.locator('#proof-summary')).to_contain_text('新增关闭 0 项')
        expect(page.locator('#proof-method')).to_contain_text('材料未变化')
        expect(page.locator('#proof-method')).to_contain_text('沿用')
        checks.append('explanation_only_not_presented_as_resolved')

        page.locator('#load-revision').click()
        page.wait_for_function('state.dirty && !state.locked')
        expect(page.locator('#guide-primary')).to_have_text('提交回应并复核')
        expect(page.locator('#step-report')).to_be_disabled()
        expect(page.locator('#proof-summary')).to_contain_text('等待复核')
        expect(page.locator('#proof-details')).to_be_hidden()
        expect(page.locator('#source-evidence-context')).to_be_hidden()
        expect(page.locator('[data-filter="all"]')).to_be_disabled()
        expect(page.locator('[data-filter="all"] .filter-count')).to_have_text('—')
        checks.append('changed_material_hides_old_closure_conclusions_until_rechecked')
        page.locator('#guide-primary').click()
        page.wait_for_function('state.review?.version === 3 && !state.dirty && !state.locked')
        assert page.evaluate('state.review.summary.confirmed') == 0
        assert page.evaluate('state.review.summary.unverified') > 0
        expect(page.locator('#guide-title')).to_contain_text('待核实')
        expect(page.locator('#proof-summary')).to_contain_text('新增关闭 3 项')
        expect(page.locator('#proof-details')).to_have_attribute('open', '')
        expect(page.locator('.proof-transition')).to_have_count(4)
        expect(page.locator('#proof-items')).to_contain_text('待核实 → 待核实')
        expect(page.locator('#proof-items')).to_contain_text('不代表真实实验或全文已获得独立验证')
        checks.append('revision_ledger_distinguishes_new_closures_from_remaining_unknowns')
        resolved = page.evaluate('state.review.findings.find(item => item.status === "resolved")')
        page.locator('#finding-search').fill(resolved['id'])
        card = page.locator('#findings .finding')
        expect(card.locator('.finding-resolution')).to_have_text(resolved['resolution'])
        expect(card.locator('details')).not_to_have_attribute('open', '')
        expect(card.locator('.action-note')).not_to_be_visible()
        card.locator('summary').click()
        expect(card.locator('.action-note')).to_contain_text('原始建议')
        expect(card.locator('.historical-evidence-note')).to_contain_text('原始记录')
        page.locator('#finding-search').fill(resolved['resolution'])
        assert page.locator('#findings .finding').count() > 0
        page.locator('#clear-finding-search').click()
        checks.append('resolved_ticket_leads_with_actual_resolution_and_separates_historical_advice')
        expect(page.locator('#toast')).to_be_hidden(timeout=5000)
        page.screenshot(path=str(shots / 'workbench_reviewed.png'), full_page=True)
        checks.append('revised_material_rechecked_with_unresolved_boundary')

        with page.expect_download() as event:
            page.locator('#guide-primary').click()
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'report.html'
            event.value.save_as(report)
            text = report.read_text(encoding='utf-8')
            assert '作者回应' in text and '待核实' in text
        checks.append('guided_report_download_contains_author_history')

        # Repeating an already repaired review must not re-credit the same closures.
        page.locator('#response').fill('未新增材料，仅再次确认现有修订。')
        page.locator('#rerun').click()
        page.wait_for_function('state.review?.version === 4 && !state.locked')
        expect(page.locator('#proof-summary')).to_contain_text('新增关闭 0 项')
        expect(page.locator('#proof-items')).to_contain_text('已解决 → 已解决')
        assert page.evaluate('state.review.summary.resolved') == 3
        checks.append('already_resolved_tickets_are_not_counted_as_new_closures')

        page.locator('[data-tab="history"]').click()
        latest = page.locator('.history-entry').first
        expect(latest.locator('.history-meta')).to_contain_text('版本 4')
        expect(latest.locator('.history-reply')).to_contain_text('未新增材料')
        expect(latest.locator('pre')).to_be_hidden()
        latest.locator('.history-audit > summary').click()
        expect(latest.locator('code').first).to_have_text(page.evaluate('state.review.input_hash'))
        latest.locator('.history-audit details > summary').click()
        expect(latest.locator('pre')).to_contain_text('targeted-re-review')
        assert json.loads(latest.locator('pre').inner_text()) == page.evaluate('state.review.events')
        page.go_back()
        expect(page.locator('#review-tab')).to_be_visible()
        checks.append('history_links_readable_revision_to_its_original_events_and_hash')

        page.locator('[data-tab="about"]').click()
        expect(page).to_have_url(url + '/#about')
        expect(page.locator('#about-tab h1')).to_be_focused()
        page.go_back()
        expect(page.locator('#review-tab')).to_be_visible()
        page.goto(url + '/#history')
        expect(page.locator('#history-tab')).to_be_visible()
        checks.append('address_back_and_direct_navigation_match_visible_page')

        for width in (1440, 1024, 768, 390):
            page.set_viewport_size({'width': width, 'height': 900})
            for tab in ('review', 'evidence', 'counter', 'changes', 'workflow', 'history', 'about'):
                page.locator(f'[data-tab="{tab}"]').click()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), (width, tab)
            if width == 390:
                page.locator('[data-tab="review"]').click()
                expect(page.locator('#guide-primary')).to_be_in_viewport()
                expect(page.locator('#toast')).to_be_hidden(timeout=5000)
                page.screenshot(path=str(shots / 'workbench_mobile.png'), full_page=True)
        checks.append('all_workbench_routes_fit_four_viewport_sizes')

        # A new initial review keeps earlier review history, including another
        # version 1. Its next rebuttal must use only its own linked predecessor.
        page.set_viewport_size({'width': 1440, 'height': 1000})
        page.locator('#run-review').click()
        page.wait_for_function('state.review?.version === 1 && !state.locked')
        assert page.evaluate('state.review.findings.map(item => item.id)') == ['references.R1']
        branch_input = page.evaluate('state.input')
        branch_input['experiment']['train_ids'] = original['input_snapshot']['experiment']['train_ids']
        page.locator('#show-input').click()
        page.locator('#input-json').fill(json.dumps(branch_input, ensure_ascii=False))
        page.locator('#apply-input').click()
        page.locator('#response').fill('恢复训练清单用于检查新出现的样本交集，其余材料不变。')
        page.locator('#guide-primary').click()
        page.wait_for_function('state.review?.version === 2 && !state.dirty && !state.locked')
        expect(page.locator('.proof-item').filter(has=page.locator('[data-proof-finding="data.leakage"]'))
               .locator('.proof-transition')).to_have_text('已确认')
        expect(page.locator('.proof-item').filter(has=page.locator('[data-proof-finding="references.R1"]'))
               .locator('.proof-transition')).to_have_text('待核实 → 待核实')
        # The ledger reads the length of the training list, so restoring that list moves it too.
        expect(page.locator('#proof-method')).to_contain_text('另 3 类检查沿用未变化的记录')
        assert page.evaluate('state.review.rebuttal.changed_roles') == ['data', 'ledger']
        assert page.evaluate('state.history.filter(item => item.version === 1).length') == 2
        checks.append('restarted_review_uses_its_audit_chain_and_only_changed_role_rechecks')

        page.locator('#reset').click()
        page.wait_for_function('!state.review && !state.locked')
        expect(page.locator('#review-proof')).to_be_hidden()
        page.route('**/api/review', lambda route: route.abort())
        page.locator('#guide-primary').click()
        expect(page.locator('#notice')).to_contain_text('无法连接本机服务')
        expect(page.locator('#guide-primary')).to_be_enabled()
        assert page.evaluate('state.review') is None
        page.unroute('**/api/review')
        page.locator('#guide-primary').click()
        page.wait_for_function('state.review && !state.locked')
        checks.append('failed_request_preserves_material_and_allows_explicit_retry')
        # Changing configuration during a pending panel must invalidate every
        # old display/busy flag. This is a synthetic in-flight state, not a call.
        page.evaluate('''async () => {
            state.model = {configured:true, model:'previous-test-endpoint'};
            state.panelBusy = true; state.panelJob = 'offline-stale-panel';
            state.panel = {status:'completed', findings:[]};
            await loadModelStatus();
        }''')
        assert page.evaluate('!state.panelBusy && state.panelJob === null && state.panel === null')
        expect(page.locator('#guide-primary')).to_be_enabled()
        expect(page.locator('#author-report')).to_be_enabled()
        checks.append('changed_model_configuration_clears_panel_and_releases_controls')

        page.locator('[data-tab="evidence"]').click()
        page.evaluate('''() => {
            const anchor = document.createElement('a'); anchor.id='test-fact-link';
            anchor.href='#model-name'; anchor.textContent='查看模型标识';
            document.querySelector('#evidence-tab').append(anchor);
        }''')
        page.locator('#test-fact-link').click()
        page.locator('[data-tab="about"]').click()
        page.go_back()
        expect(page.locator('#evidence-tab')).to_be_visible()
        expect(page.locator('#model-name')).to_be_focused()
        checks.append('back_to_source_fragment_restores_owning_route_and_focus')

        page.locator('[data-tab="about"]').click()
        page.locator('.skip-link').focus()
        page.keyboard.press('Enter')
        expect(page.locator('#workspace')).to_be_focused()
        page.locator('[data-tab="history"]').click()
        page.go_back()
        expect(page.locator('#about-tab')).to_be_visible()
        checks.append('skip_link_does_not_break_return_navigation')

        # A LaTeX source dropped on the window: tables are read by structure and checked against prose.
        data = ROOT / 'prototype/data'
        drop = '''async ([name, text]) => {
            const transfer = new DataTransfer();
            transfer.items.add(new File([text], name, {type: 'text/x-tex'}));
            window.dispatchEvent(new DragEvent('dragenter', {dataTransfer: transfer, bubbles: true, cancelable: true}));
            const shown = !document.querySelector('.drop-veil').hidden;
            window.dispatchEvent(new DragEvent('drop', {dataTransfer: transfer, bubbles: true, cancelable: true}));
            return shown;
        }'''
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        assert page.evaluate(drop, ['latex_showcase.tex', (data / 'latex_showcase.tex').read_text(encoding='utf-8')])
        page.wait_for_function('state.input?.manuscript?.title?.startsWith("XNet") && !state.locked')
        expect(page.locator('.drop-veil')).to_be_hidden()
        expect(page.locator('#source-content table.source-table')).to_have_count(2)
        expect(page.locator('#source-content .source-heading h3').first).to_have_text('Abstract')
        checks.append('dropped_latex_source_imports_headings_and_three_line_tables')
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        expect(page.locator('#confirmed')).to_have_text('4')
        card = page.locator('[data-finding="ledger.table_conflict.accuracy.test.xnet"]')
        card.locator('details').evaluate('details => { details.open = true; }')
        card.locator('button.anchor[data-anchor-index="0"]').click()
        expect(page.locator('#source-content .evidence-cell mark.evidence-span')).to_have_text('91.4')
        checks.append('table_ticket_locates_and_marks_the_conflicting_cell')
        verify_ticket_source_navigation(page)
        checks.extend(['xnet_ticket_evidence_moves_between_prose_and_table_and_returns_keyboard_focus',
                       'xnet_same_paragraph_table_anchors_follow_actual_cell_offsets_without_changing_the_audit'])
        assert page.evaluate(drop, ['latex_showcase_revised.tex', (data / 'latex_showcase_revised.tex').read_text(encoding='utf-8')])
        page.wait_for_function('state.input?.manuscript?.paragraphs?.some(p => p.text.includes("91.4% test accuracy")) && !state.locked')
        expect(page.locator('#source-evidence-context')).to_be_hidden()
        expect(page.locator('#source-content mark.evidence-span')).to_have_count(0)
        page.locator('#response').fill('按表格与逐行记录改正四处数值')
        page.locator('#rerun').click()
        page.wait_for_function('state.review?.rebuttal && !state.locked')
        expect(page.locator('#confirmed')).to_have_text('0')
        expect(page.locator('#resolved')).to_have_text('4')
        checks.append('dropped_latex_revision_closes_the_four_table_and_prose_tickets')
        expect(page.locator('#source-evidence-context')).to_be_hidden()
        checks.append('replacing_a_manuscript_clears_the_old_evidence_cursor_and_marks_through_recheck')

        # A paper and its records form one replacement. Reject either bad partner before committing.
        intake = page.locator('#import-document')
        old = page.evaluate('JSON.stringify([state.input,state.review,state.provenance])')
        manuscript = {'name':'paired.md', 'mimeType':'text/markdown', 'buffer':b'# Paired paper\n\nMeasurements.'}
        records = {'name':'paired.csv', 'mimeType':'text/csv', 'buffer':b'id,split,y_true,y_pred\nA,train,,\nB,test,1,1'}
        for files in ([manuscript, {**records, 'buffer':b'wrong,columns\nx,y'}],
                      [records, {**manuscript, 'buffer':b''}],
                      [manuscript, {**manuscript, 'name':'other.md'}],
                      [records, {**records, 'name':'other.csv'}],
                      [manuscript, {**records, 'name':'notes.docx'}]):
            intake.set_input_files(files)
            expect(page.locator('#import-message')).to_contain_text('导入失败')
            page.wait_for_function('!state.locked')
            assert page.evaluate('JSON.stringify([state.input,state.review,state.provenance])') == old
        checks.append('invalid_paper_csv_pairs_and_ambiguous_batches_preserve_the_current_review')

        # Under load the last rejected batch can still be releasing the input; Enter only opens an enabled, focused picker.
        page.wait_for_function('!state.locked')
        expect(intake).to_be_enabled()
        intake.focus()
        expect(intake).to_be_focused()
        with page.expect_file_chooser() as chooser:
            page.keyboard.press('Enter')
        chooser.value.set_files([records, manuscript])
        expect(page.locator('#import-message')).to_contain_text('已载入 paired.md、paired.csv')
        assert page.evaluate('state.input.experiment.train_ids') == ['A']
        assert page.evaluate('state.input.experiment.test_rows[0].id') == 'B'
        expect(page.locator('#import-notes summary')).to_be_visible()
        assert '未导入实验数据' not in page.locator('#import-notes').text_content()
        checks.append('keyboard_picker_commits_both_files_in_either_order_and_reports_actual_record_counts')

        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.dirty && !state.locked')
        draft = '第二段补充了测量方法，实验样本沿用上版。'
        page.locator('#response').fill(draft)
        baseline = page.evaluate('JSON.stringify([state.input,state.history,state.provenance])')
        revision_button = page.locator('#load-revision')
        expect(revision_button).to_have_text('选择修订材料')
        with page.expect_file_chooser() as chooser:
            revision_button.click()
        chooser.value.set_files([])
        assert page.evaluate('JSON.stringify([state.input,state.history,state.provenance])') == baseline
        revised = {**manuscript, 'name':'paired-v2.md', 'buffer':b'# Paired paper\n\nMeasurements from two trials.'}
        page.locator('#revision-files').set_input_files([revised, {**records, 'buffer':b'bad csv'}])
        expect(page.locator('#revision-status')).to_contain_text('导入失败')
        page.locator('#revision-files').set_input_files({'name':'history.json', 'mimeType':'application/json', 'buffer':b'{"reviews":[]}'})
        expect(page.locator('#revision-status')).to_contain_text('此文件是审计包')
        assert page.evaluate('JSON.stringify([state.input,state.history,state.provenance])') == baseline
        expect(page.locator('#response')).to_have_value(draft)
        with page.expect_file_chooser() as chooser:
            revision_button.click()
        chooser.value.set_files(revised)
        expect(page.locator('#revision-status')).to_contain_text('已载入 paired-v2.md')
        expect(page.locator('#revision-status')).to_contain_text('沿用 1 条训练记录、1 条测试记录')
        expect(page.locator('#response')).to_have_value(draft)
        assert page.evaluate('state.input.experiment.train_ids') == ['A']
        page.locator('#rerun').click()
        page.wait_for_function('state.review?.rebuttal?.changed && !state.locked')
        assert page.evaluate('state.review.rebuttal.response') == draft
        checks.append('own_manuscript_revision_preserves_authored_response_and_paired_records_through_recheck')

        # An issued record with integral floats must reach Python in its original JSON representation.
        from prototype.engine import review, sample_input
        signed_input = sample_input()
        signed_input['experiment']['reported_accuracy'] = 1.0
        signed = review(signed_input)
        audit_text = json.dumps({'format':'lunheng.audit.v5', 'reviews':[signed]}, ensure_ascii=False)
        assert page.evaluate(drop, ['signed-float.json', audit_text])
        expect(page.locator('#history-tab')).to_be_visible()
        expect(page.locator('#session-status')).to_contain_text('审计包已导入并通过校验')
        assert page.evaluate('state.review.integrity.chain_head') == signed['integrity']['chain_head']
        checks.append('audit_drop_restores_signed_float_without_rewriting_its_spelling')

        check_cli_audit_round_trip(page)
        verify_local_original_pdf(context, url)
        checks.append('original_pdf_page_links_survive_scoping_and_rebind_to_identical_local_bytes_without_mutating_the_audit')
        checks.append('cli_audit_preserves_exact_numbers_through_export_import_session_report_and_edited_recheck')
        check_sites_only_edit(page)
        checks.append('editing_sites_preserves_original_reported_accuracy_and_undeclared_precision_in_saved_session')

        page.route('**/api/model-status', lambda route: route.fulfill(
            json={'configured':True, 'model':'Offline display test', 'provider':'test-provider',
                  'base_url':'https://example.invalid', 'protocol':'anthropic'}))
        page.goto(url + '/?display-test#counter')
        page.wait_for_function('state.model?.model === "Offline display test" && !state.modelStatusBusy')
        expect(page.locator('#counter-model-target')).to_contain_text('Offline display test')
        page.unroute('**/api/model-status')
        checks.append('direct_counter_route_refreshes_asynchronous_model_identity')
        verify_saved_session_library(context, url)
        verify_word_review(context, url)
        checks.extend(['word_picker_and_catalogue_locate_the_exact_table_cell_and_prose_without_pdf_pages',
                       'invalid_word_revision_preserves_the_draft_and_valid_revision_closes_the_same_ticket',
                       'word_revision_exports_a_two_version_report_on_desktop_and_mobile',
                       'cli_report_rebuilds_the_browser_word_report_byte_for_byte_from_the_same_audit'])
        checks.extend(['saved_sessions_filter_and_page_duplicate_titles_and_open_the_selected_id_without_touching_drafts',
                       'saved_audit_download_and_pre_removal_backup_verify_offline_and_reimport',
                       'mobile_session_actions_restore_keyboard_focus_and_retry_failed_requests',
                       'cross_tab_session_saves_preserve_the_focused_record_across_pages_and_deleted_links_recover'])
        assert not forbidden and not errors, (forbidden, errors)
        checks.append('no_browser_errors_or_provider_calls')
        context.close()
        browser.close()
    result = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'checks_passed': len(checks), 'checks': checks,
        'browser_errors': errors, 'provider_calls': 0,
        'source_sha256': {f.relative_to(ROOT).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
                          for f in sorted((ROOT / 'prototype/web').glob('*')) if f.is_file()},
    }
    (ROOT / 'evidence/workbench_ui_validation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'provider_calls': 0}))


if __name__ == '__main__':
    main()
