"""Acceptance of actual isolated SwarmFlow, author gate and report delivery."""
import argparse,hashlib,json,sys,tempfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright,expect
from verify_v5_ui import guarded_server,launch,upload


def verify_claim_attachment_restore(context, url):
    from prototype.claim_extraction import extract_claims
    from prototype.engine import review, sample_input, sample_revision
    doc = sample_input()
    text = '🧪 表 1 显示准确率为 95.00%。'
    doc['manuscript']['paragraphs'][2]['text'] = text
    reply = {'model':'local-fixture', 'stop_reason':'end_turn',
             'text':json.dumps({'claims':[{'quote':text,'value_text':'95.00%'}]}, ensure_ascii=False)}
    excerpt = extract_claims(doc, 'P3', client=lambda *_: reply)
    first = review(doc)
    archive = {'format':'lunheng.audit.v5', 'reviews':[first], 'claim_extractions':[excerpt]}
    page = context.new_page()
    calls = []
    page.on('request', lambda req: calls.append(req.url) if req.url.endswith('/api/claim-extraction') else None)
    try:
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        upload(page, archive)
        assert page.evaluate('state.claimExtractions') == [excerpt]
        page.locator('[data-tab="evidence"]').click()
        expect(page.locator('#claim-tally')).to_have_text('已提取 1 段')
        expect(page.locator('#claim-results')).to_contain_text('95.00%')
        page.locator('[data-tab="history"]').click()
        with page.expect_response(lambda r: r.url==url+'/api/sessions' and r.request.method=='POST') as saved:
            page.locator('#save-session').click()
        sid = saved.value.json()['id']
        page.reload()
        page.locator('[data-tab="history"]').click()
        page.locator(f'[data-session="{sid}"]').click()
        page.wait_for_function('state.claimExtractions.length===1 && !state.locked')
        assert page.evaluate('state.claimExtractions') == [excerpt]
        page.locator('[data-tab="review"]').click()
        with tempfile.TemporaryDirectory() as tmp:
            for control in ['export','author-report']:
                with page.expect_download() as downloaded:
                    page.locator('#'+control).click()
                path = Path(tmp)/control
                downloaded.value.save_as(path)
                content = path.read_text(encoding='utf-8')
                if control=='export':
                    assert json.loads(content)['claim_extractions'] == [excerpt]
                else:
                    assert '模型摘录的数值主张' in content and '95.00%' in content
        for version, expected in [(first,[excerpt]), (review(sample_revision()),[])]:
            # Only the surrounding task wrapper is a fixture; the rule record
            # and its manuscript digest come from the actual local kernel.
            page.evaluate("""r=>{authorFlow.run={status:'completed',run_id:'test-attachment',
              review:r,history:[r],events:[]};}""", version)
            page.locator('[data-tab="workflow"]').click()
            page.locator('#workflow-apply').click()
            page.wait_for_function('!state.locked && !document.querySelector("#review-tab").hidden')
            assert page.evaluate('state.claimExtractions') == expected
            page.locator('[data-tab="workflow"]').click()
            page.locator('#workflow-undo').click()
            assert page.evaluate('state.claimExtractions') == [excerpt]
        upload(page, {'format':'lunheng.audit.v5', 'reviews':[first]})
        assert page.evaluate('state.claimExtractions') == []
        assert not calls
    finally:
        page.close()

def verify_source_namespaces(context, url):
    page = context.new_page()
    try:
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        doc = page.request.get(url + '/api/sample').json()
        for ref in ['R1', 'experiment.test_rows', 'manuscript']:
            doc['manuscript']['paragraphs'].append({'id': ref, 'text': '同名段落，与该记录无关。'})
        doc['manuscript']['paragraphs'].append({'id':'training-count','text':'训练集有 12 个样本。'})
        review = page.request.post(url + '/api/review', data=doc)
        assert review.ok, review.text()
        page.evaluate('async raw => {const r=await readResponse(new Response(raw)); applySavedSession({review:r, history:[r]});}', review.text())
        for ticket, ref, expected, value in [
            ('references.R1', 'R1', 'source-reference:R1', 'taxonomic problems'),
            ('data.leakage', 'experiment.test_rows', 'src-experiment.test_rows', '真实'),
            ('ledger.count_conflict.sample.train', 'experiment.train_ids', 'src-experiment.train_ids', 'S001')
        ]:
            card = page.locator(f'[data-finding="{ticket}"]')
            card.locator('details').evaluate('(el) => {el.open=true;}')
            card.locator(f'[data-anchor="{ref}"]').click()
            expect(page.locator(f'[id="{expected}"]')).to_be_focused()
            saved = page.evaluate("""id => {
                const finding = state.review.findings.find(f => f.id === id);
                const node = document.createElement('article'); node.innerHTML = workflowTicket(finding, state.review);
                return [Array.from(node.querySelectorAll('blockquote'), p=>p.textContent),node.querySelector('.flow-source-records').textContent];
            }""", ticket)
            assert all('同名段落' not in text for text in saved[0])
            assert value in saved[1]
        assert page.evaluate("""() => ['R1','experiment.test_rows','manuscript'].every(
          ref => paragraphSourceTarget(ref).textContent.includes('同名段落') &&
          findingSourceTarget({kind:'paragraph',ref}) === paragraphSourceTarget(ref)
        ) && findingSourceTarget({kind:'manuscript',ref:'manuscript'}).id === 'src-manuscript'""")
        assert page.evaluate("""() => {const ids=[...$('source-content').querySelectorAll('[id]')].map(el=>el.id);
            return new Set(ids).size===ids.length;}""")
        page.locator('#finding-search').fill('同名段落')
        expect(page.locator('#findings [data-finding]')).to_have_count(0)
    finally:
        page.close()

def verify_workflow_drafts(page,url,checks):
    """Restore real rule results through offline task endpoints; preserve raw drafts."""
    document=json.loads((ROOT/'prototype/data/sample_revision.json').read_text(encoding='utf-8'))
    response=page.request.post(url+'/api/review',data=document)
    assert response.ok,response.text()
    review=response.json()
    run={'run_id':'draft-regression','status':'completed','review':review,
         'history':[review],'provenance':None,'events':[]}
    page.route('**/api/workflows',lambda route:route.fulfill(json={'runs':[run]}))
    page.route('**/api/workflows/draft-regression',lambda route:route.fulfill(json=run))
    try:
        for expanded,dirty in [(True,False),(False,True)]:
            page.locator('[data-tab="review"]').click()
            page.locator('#reset').click()
            page.wait_for_function('state.input && !state.review && !state.locked && !state.modelStatusBusy')
            page.locator('#run-review').click()
            page.wait_for_function('state.review && !state.locked')
            page.locator('#show-input').click()
            if dirty:
                changed=page.evaluate('structuredClone(state.input)')
                changed['manuscript']['title']='Applied draft before task load'
                page.locator('#input-json').fill(json.dumps(changed,ensure_ascii=False))
                page.locator('#apply-input').click()
                page.wait_for_function('state.dirty')
                page.locator('#show-input').click()
            response_text='  DRAFT_RESPONSE_ONLY\n作者尚未提交的回应。\n\t '
            # Deliberately incomplete JSON: undo must restore text, not parse it.
            input_text=' \n{\n  "DRAFT_INPUT_ONLY": "尚未完成"\n\t '
            page.locator('#response').fill(response_text)
            page.locator('#input-json').fill(input_text)
            if not expanded:page.locator('#show-input').click()
            before=page.evaluate('({input:state.input,reviewedInput:state.reviewedInput,...currentPayload(),dirty:state.dirty})')
            saved_before=len(page.request.get(url+'/api/sessions').json()['sessions'])
            page.locator('[data-tab="workflow"]').click()
            page.locator('[data-workflow-id="draft-regression"]').click()
            page.wait_for_function('authorFlow.run?.run_id === "draft-regression" && !authorFlow.busy')
            page.locator('#workflow-apply').click()
            page.wait_for_function('!state.locked && authorFlow.undo !== null')
            expect(page.locator('#workflow-status')).to_contain_text('任务结果已载入')
            saved_after=len(page.request.get(url+'/api/sessions').json()['sessions'])
            assert saved_after==saved_before+(0 if dirty else 1)
            # Change expansion after applying, so undo must restore its own snapshot.
            page.locator('#show-input').click()
            page.locator('[data-tab="workflow"]').click()
            page.locator('#workflow-undo').click()
            expect(page.locator('#workflow-status')).to_contain_text('已撤销载入')
            assert page.locator('#response').input_value()==response_text,'Undo lost raw author response'
            assert page.locator('#input-json').input_value()==input_text,'Undo lost raw input draft'
            assert page.locator('#input-editor').is_visible()==expanded,'Undo lost editor expansion'
            expect(page.locator('#show-input')).to_have_attribute('aria-expanded',str(expanded).lower())
            expect(page.locator('#show-input')).to_have_text('收起结构化输入' if expanded else '查看结构化输入')
            assert page.evaluate('({input:state.input,reviewedInput:state.reviewedInput,...currentPayload(),dirty:state.dirty})')==before
            assert page.evaluate('!Object.hasOwn(state,"drafts") && authorFlow.undo === null')
            if not dirty:
                with page.expect_download() as download:page.locator('#export').click()
                with tempfile.TemporaryDirectory() as tmp:
                    exported=Path(tmp)/'draft-audit.json';download.value.save_as(exported)
                    text=exported.read_text(encoding='utf-8');audit=json.loads(text)
                assert audit['reviews']==before['history']
                assert 'DRAFT_RESPONSE_ONLY' not in text and 'DRAFT_INPUT_ONLY' not in text
                assert 'drafts' not in audit
            checks.append('workflow_undo_'+('open_clean' if expanded else 'closed_dirty')+'_editor_preserves_raw_drafts')
        checks.append('workflow_drafts_stay_out_of_state_and_audit_export')
    finally:
        page.unroute('**/api/workflows')
        page.unroute('**/api/workflows/draft-regression')


def verify_model_status_reference_gate(page,url,checks):
    """Delay existing API responses without contacting a provider or Crossref."""
    pending=[];reference_requests=[]
    page.route('**/api/model-status',lambda route:pending.append(route))
    def references(route):
        reference_requests.append(route.request.post_data_json)
        route.fulfill(json={'checks':[]})
    page.route('**/api/references',references)
    try:
        for scenario in ['initial','changed','failed']:
            if scenario=='initial':
                with page.expect_request('**/api/model-status'):page.goto(url+'/?reference-gate')
                page.wait_for_function('state.input && !state.locked && state.modelStatusBusy')
                page.locator('[data-tab="evidence"]').click()
            else:
                with page.expect_request('**/api/model-status'):page.locator('#refresh-model').click()
            assert len(pending)==1
            count=len(reference_requests)
            expect(page.locator('#check-references')).to_be_disabled()
            # A stale queued/programmatic click must be blocked by the handler too.
            page.evaluate('async () => { await $("check-references").onclick(); }')
            assert len(reference_requests)==count
            assert page.evaluate('!state.referenceBusy && state.modelStatusBusy')
            checks.append(scenario+'_model_refresh_blocks_reference_button_and_handler')
            request=pending.pop()
            if scenario=='failed':request.abort()
            else:request.fulfill(json={'configured':False,'model':'offline-'+scenario})
            page.wait_for_function('!state.modelStatusBusy && !state.referenceBusy')
            expect(page.locator('#check-references')).to_be_enabled()
            with page.expect_response('**/api/references'):page.locator('#check-references').click()
            page.wait_for_function('!state.referenceBusy')
            assert len(reference_requests)==count+1
            expect(page.locator('#check-references')).to_be_enabled()
            expect(page.locator('#refresh-model')).to_be_enabled()
            expect(page.locator('#guide-primary')).to_be_enabled()
            if scenario=='initial':
                page.locator('[data-tab="review"]').click()
                page.locator('#run-review').click()
                page.wait_for_function('state.review && !state.locked')
                page.locator('[data-tab="evidence"]').click()
            expect(page.locator('#save-session')).to_be_enabled()
            checks.append(scenario+'_model_refresh_releases_reference_gate_without_hanging')
    finally:
        for request in pending:request.abort()
        page.unroute('**/api/model-status')
        page.unroute('**/api/references')


def regression_main(report_path):
    checks=[];errors=[];blocked=[]
    with guarded_server() as (url,forbidden),sync_playwright() as p:
        browser=launch(p);context=browser.new_context(accept_downloads=True)
        for route in ['**/api/semantic','**/api/counterevidence','**/api/expert-panel']:
            context.route(route,lambda r:(blocked.append(r.request.url),r.abort()))
        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url);page.wait_for_function('state.input && !state.locked && !state.modelStatusBusy')
        verify_workflow_drafts(page,url,checks)
        verify_model_status_reference_gate(page,url,checks)
        assert not errors and not forbidden and not blocked,(errors,forbidden,blocked)
        checks.append('no_browser_or_server_model_entry_called')
        context.close();browser.close()
    report={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'checks_passed':len(checks),
            'checks':checks,'browser_errors':errors,'provider_calls':0,'framework_runs':0,
            'source_sha256':{x.relative_to(ROOT).as_posix():hashlib.sha256(x.read_bytes()).hexdigest()
                             for x in sorted((ROOT/'prototype/web').glob('*')) if x.is_file()}}
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'checks':len(checks),'model_calls':0,'real_framework_runs':0}))


def verify_workflow_panel(page,url,checks):
    """Replay the verified historical panel through real audit/session/report APIs."""
    document=json.loads((ROOT/'prototype/data/sample.json').read_text(encoding='utf-8'))
    panel=json.loads((ROOT/'prototype/data/panel_replay_record.json').read_text(encoding='utf-8'))['expert_panel']
    response=page.request.post(url+'/api/review',data=document)
    assert response.ok,response.text()
    audit={'format':'lunheng.audit.v5','reviews':[response.json()],'expert_panel':panel}
    # Import validates the envelope by offline replay; no panel endpoint is used.
    upload(page,audit)
    assert page.evaluate('state.panel')==panel and panel['findings']
    checks.append('historical_panel_fixture_passes_real_audit_import_and_replay')
    failures=[]

    def check(name,condition):
        (checks if condition else failures).append(name)

    def snapshot():
        return page.evaluate('({input:state.input,reviewedInput:state.reviewedInput,...currentPayload(),panel:state.panel,revision:state.revisionTrack,counterevidence:state.counterEvidence,fullImport:state.fullImport,dirty:state.dirty})')

    def panel_view():
        return page.evaluate('["panel-count","panel-roles","panel-findings","panel-disagreements","panel-rejected","panel-status"].map(id=>$(id).textContent)')

    def task_for(value):
        response=page.request.post(url+'/api/review',data=value)
        assert response.ok,response.text()
        page.evaluate('review=>{authorFlow.run={run_id:"local-panel-regression",status:"completed",review,history:[review],provenance:null,events:[]};renderWorkflow();}',response.json())
        page.locator('[data-tab="workflow"]').click()

    def apply_task():
        page.locator('#workflow-apply').click()
        page.wait_for_function('!state.locked')
        expect(page.locator('#workflow-status')).to_contain_text('任务结果已载入')

    def undo_task():
        page.locator('[data-tab="workflow"]').click()
        page.locator('#workflow-undo').click()
        expect(page.locator('#workflow-status')).to_contain_text('已撤销载入')

    before=snapshot();view=panel_view()
    ids={s['id'] for s in page.request.get(url+'/api/sessions').json()['sessions']}
    task_for(document);apply_task()
    check('same_material_workflow_apply_preserves_panel_and_rendered_evidence',
          page.evaluate('state.panel')==panel and panel_view()==view)
    saved=[s for s in page.request.get(url+'/api/sessions').json()['sessions'] if s['id'] not in ids]
    assert len(saved)==1,'workflow apply must save exactly one previous session'
    backup=page.request.get(url+'/api/sessions/'+saved[0]['id'])
    assert backup.ok,backup.text()
    check('workflow_automatic_backup_preserves_verified_panel',backup.json().get('expert_panel')==panel)
    undo_task()
    check('same_material_workflow_undo_restores_full_workspace_and_panel_view',snapshot()==before and panel_view()==view)

    revision=json.loads((ROOT/'prototype/data/sample_revision.json').read_text(encoding='utf-8'))
    upload(page,audit);before=snapshot();view=panel_view()
    task_for(revision);apply_task()
    check('different_material_workflow_apply_clears_panel_and_rendered_evidence',
          page.evaluate('state.panel') is None and page.locator('#panel-count').inner_text()=='尚未发起'
          and not page.locator('#panel-findings').inner_text() and not page.locator('#panel-disagreements').inner_text())
    undo_task()
    check('different_material_workflow_undo_restores_panel_and_full_workspace',snapshot()==before and panel_view()==view)

    # A verified panel must also reach the actual report API/download, even
    # when it came from an imported historical audit rather than a new run.
    upload(page,audit)
    with page.expect_response(lambda r:r.url==url+'/api/report') as reply,page.expect_download() as downloaded:
        page.locator('#author-report').click()
    response=reply.value
    assert response.ok,response.text()
    with tempfile.TemporaryDirectory() as tmp:
        report=Path(tmp)/'panel-report.html';downloaded.value.save_as(report)
        from html import unescape
        text=unescape(report.read_text(encoding='utf-8'))
    check('author_report_download_preserves_verified_panel_findings',
          all(finding['title'] in text and finding['quote'] in text for finding in panel['findings']))

    for control in ['workflow-apply','workflow-undo','author-report']:
        upload(page,audit);task_for(document);apply_task()
        page.locator('[data-tab="workflow"]').click()
        expect(page.locator('#'+control)).to_be_enabled()
        before=snapshot();undo=page.evaluate('authorFlow.undo');requests=[];downloads=[]
        def record_request(request):
            if request.method=='POST' and request.url in (url+'/api/sessions',url+'/api/report'):
                requests.append(request.url)
        def record_download(download):
            downloads.append(download)
        page.on('request',record_request);page.on('download',record_download)
        # Exercise the pending lifecycle without submitting a paid model job.
        page.evaluate('state.panelBusy=true;state.panelJob="offline-pending-panel";updateControls()')
        check('panel_busy_disables_'+control,page.locator('#'+control).is_disabled())
        try:
            # A stale queued/programmatic action must honor the same busy gate.
            page.evaluate('async id=>{await $(id).onclick();}',control)
            check('panel_busy_guards_'+control+'_without_writes_or_downloads',
                  snapshot()==before and page.evaluate('authorFlow.undo')==undo
                  and page.evaluate('state.panelBusy && state.panelJob==="offline-pending-panel"')
                  and not requests and not downloads)
        finally:
            page.remove_listener('request',record_request);page.remove_listener('download',record_download)
            page.evaluate('state.panelBusy=false;state.panelJob=null;updateControls()')
        check('panel_idle_reenables_'+control,page.locator('#'+control).is_enabled())

    upload(page,{k:v for k,v in audit.items() if k!='expert_panel'})
    before=snapshot();task_for(revision);apply_task();undo_task()
    check('workflow_undo_without_a_panel_keeps_panel_empty',snapshot()==before and page.evaluate('state.panel') is None)
    expect(page.locator('#guide-primary')).to_be_enabled()
    try:
        page.evaluate('authorFlow.busy=true;workflowControls()')
        check('workflow_busy_event_updates_workbench_guide',
              page.locator('#guide-primary').is_disabled() and page.locator('[data-guide-step]:not(:disabled)').count()==0)
    finally:
        page.evaluate('authorFlow.busy=false;workflowControls()')
    check('workflow_idle_event_reenables_workbench_guide',page.locator('#guide-primary').is_enabled())
    assert not failures,'Panel workflow regressions: '+', '.join(failures)


def main(report_path=ROOT/'evidence/demo_ui_validation.json'):
    checks=[];errors=[];blocked=[]
    with guarded_server(allow_workflow=True) as (url,forbidden),sync_playwright() as p:
        browser=launch(p);context=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True)
        for route in ['**/api/semantic','**/api/counterevidence','**/api/expert-panel']:
            context.route(route,lambda r:(blocked.append(r.request.url),r.abort()))
        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url);page.wait_for_function('state.input && !state.locked')
        verify_source_namespaces(context, url)
        checks.append('same_paragraph_reference_and_table_ids_resolve_to_their_own_source_kinds')
        verify_claim_attachment_restore(context, url)
        checks.append('model_excerpts_restore_export_report_and_workflow_undo_offline')
        verify_workflow_drafts(page,url,checks)
        verify_model_status_reference_gate(page,url,checks)
        verify_workflow_panel(page,url,checks)
        page.locator('[data-tab="workflow"]').click()
        page.wait_for_function('authorFlow.runtime?.available===true',timeout=90000)
        expect(page.locator('#workflow-runtime')).to_contain_text('实际引擎可用');checks.append('actual_workswarm_runtime_probe_visible')
        page.locator('#workflow-start').click();expect(page.locator('#workflow-start')).to_be_disabled()
        page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=120000)
        first=page.evaluate('authorFlow.run');assert first['review']['summary']['confirmed']>0
        expect(page.locator('#workflow-human-panel')).to_be_visible();checks.append('real_native_workflow_checks_then_waits_for_author')
        assert first['events'];checks.append('framework_events_displayed_with_task_record')
        role = next(role for role in first['history'][0]['roles'] if role['findings'])
        event = page.locator('#workflow-events li').filter(has_text=role['name']+'完成核查').first
        event.locator('.flow-event-tickets summary').press('Enter')
        expect(event.locator('.flow-ticket').first).to_contain_text(role['findings'][0]['title'])
        expect(event.locator('.flow-event-raw pre')).to_be_empty()
        event.locator('.flow-event-raw summary').click()
        expect(event.locator('pre')).to_contain_text('tool_completed')
        checks.append('keyboard_opens_saved_tool_finding_and_raw_event_loads_on_demand')
        # Two views can claim the same chain head. Each incoming copy has its own verdict.
        changed = {**first['review'], 'summary': {**first['review']['summary'], 'decision': '记录内容已变动'}}
        assert page.evaluate("""async raw => {
            const old = authorFlow.run.review, incoming = await readResponse(new Response(raw));
            await lunhengIntegrity.settle();
            return [lunhengIntegrity.status(old), lunhengIntegrity.status(incoming)];
        }""", json.dumps(changed, ensure_ascii=False)) == ['verified', 'broken']
        checks.append('changed_record_cannot_borrow_previously_verified_chain_head')
        runid=first['run_id']
        page.reload();page.wait_for_function('state.input && !state.locked');page.locator('[data-tab="workflow"]').click()
        page.locator(f'[data-workflow-id="{runid}"]').click();page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=90000)
        assert page.evaluate('authorFlow.run.run_id')==runid;checks.append('browser_reload_restores_pending_task_without_restarting')
        assert not page.locator('#workflow-use-current').is_checked()
        assert page.locator('#workflow-response').input_value()=='';checks.append('restored_task_does_not_reuse_workspace_or_response_without_explicit_choice')
        page.locator('#workflow-response').fill('仅作书面解释，材料没有改变。');page.locator('#workflow-use-current').uncheck()
        page.locator('#workflow-respond').click();page.wait_for_function('authorFlow.run?.status==="completed" && !authorFlow.busy',timeout=120000)
        unchanged=page.evaluate('authorFlow.run');assert unchanged['review']['summary']['confirmed']==first['review']['summary']['confirmed']
        checks.append('oral_explanation_cannot_close_confirmed_rule_issues')
        expect(page.locator('#workflow-respond')).to_be_disabled();checks.append('completed_turn_cannot_be_submitted_again')
        page.locator('#workflow-start').click();page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=120000)
        second=page.evaluate('authorFlow.run');assert second['run_id']!=runid
        page.locator('[data-tab="review"]').click();page.locator('#show-input').click()
        revision=json.loads((ROOT/'prototype/data/sample_revision.json').read_text(encoding='utf-8'))
        page.locator('#input-json').fill(json.dumps(revision,ensure_ascii=False));page.locator('#apply-input').click()
        page.locator('[data-tab="workflow"]').click();page.locator('#workflow-use-current').check()
        page.locator('#workflow-response').fill('移除训练测试重合编号，报告值改为逐行复算结果，并收窄结论适用范围。')
        page.locator('#workflow-respond').click();page.wait_for_function('authorFlow.run?.status==="completed" && !authorFlow.busy',timeout=120000)
        completed=page.evaluate('authorFlow.run');assert completed['review']['summary']['confirmed']==0
        assert len(completed['history'])==2;checks.append('actual_material_revision_reruns_rules_and_preserves_two_versions')
        closure = page.locator('#workflow-events li').filter(has_text='修订稿复核完成')
        closure.locator('.flow-event-tickets summary').click()
        expect(closure.locator('.flow-ticket')).to_have_count(len(page.evaluate('authorFlow.run.review.rebuttal.closed_ids')))
        expect(closure.locator('blockquote').first).to_contain_text('修订稿')
        checks.append('targeted_recheck_event_opens_its_own_closed_tickets_and_revision_text')
        page.locator('#workflow-apply').click();page.wait_for_function('state.review?.summary.confirmed===0 && !state.dirty')
        expect(page.locator('#chain-seal')).to_be_visible()
        expect(page.locator('#chain-seal')).to_have_text('校验一致')
        assert page.evaluate('state.history.length')==2;checks.append('validated_workflow_result_applies_to_regular_workspace')
        with page.expect_download() as result:page.locator('#author-report').click()
        with tempfile.TemporaryDirectory() as tmp:
            report=Path(tmp)/'report.html';result.value.save_as(report);text=report.read_text(encoding='utf-8')
            assert '<html' in text.lower() and revision['manuscript']['title'] in text
            assert '<script' not in text.lower();checks.append('standalone_author_report_download_contains_current_material_without_scripts')
        page.locator('[data-tab="workflow"]').click()
        for width in [1440,390]:
            page.set_viewport_size({'width':width,'height':1000});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        checks.append('workflow_workbench_fits_desktop_and_mobile')
        page.set_viewport_size({'width':1440,'height':1000})
        archive=json.loads((ROOT/'prototype/data/v4_replay_audit.json').read_text(encoding='utf-8'))
        upload(page,archive)
        before=page.evaluate('({semantic:state.semantic,triage:state.triage,provenance:state.provenance})')
        # Use a genuinely server-validated rule result to isolate the UI merge
        # regression; no third framework run or paid model is implied.
        new_review=page.request.post(url+'/api/review',data=archive['reviews'][-1]['input_snapshot']).json()
        page.evaluate('r=>authorFlow.run={run_id:"local-merge-regression",status:"completed",review:r.review,history:[r.review],provenance:r.provenance,events:[]}',{'review':new_review,'provenance':archive['provenance']})
        page.locator('[data-tab="workflow"]').click();page.locator('#workflow-apply').click();page.wait_for_function('!state.locked')
        assert page.evaluate('state.semantic')==before['semantic'] and page.evaluate('state.triage')==before['triage']
        assert len(page.request.get(url+'/api/sessions').json()['sessions'])>=1;checks.append('applying_same_material_task_preserves_model_and_author_records_with_saved_backup')
        page.locator('[data-tab="workflow"]').click();page.locator('#workflow-undo').click()
        assert page.evaluate('state.review')==archive['reviews'][-1];checks.append('task_apply_can_be_undone_without_losing_previous_workspace')
        assert not errors and not forbidden and not blocked;checks.append('no_browser_or_server_model_entry_called')
        context.close();browser.close()
    report={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'checks_passed':len(checks),'checks':checks,'browser_errors':errors,'provider_calls':0,'framework_runs':2,'framework':'WorkSwarm SwarmFlow isolated runtime','source_sha256':{x.relative_to(ROOT).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted((ROOT/'prototype/web').glob('*')) if x.is_file()}}
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'checks':len(checks),'model_calls':0,'real_framework_runs':2}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,default=ROOT/'evidence/demo_ui_validation.json',help='Write validation to an alternate path without replacing existing evidence.')
    parser.add_argument('--regressions-only',action='store_true',help='Run only offline draft and model-status browser regressions.')
    args=parser.parse_args()
    if args.regressions_only and args.report==ROOT/'evidence/demo_ui_validation.json':
        parser.error('--regressions-only requires --report pointing to a separate temporary report.')
    (regression_main if args.regressions_only else main)(args.report)
