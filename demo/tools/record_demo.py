"""Fresh recording: actual WorkSwarm tasks, author decisions and report export."""
import json,hashlib,shutil,subprocess,sys,time,wave
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright,expect
from verify_v5_ui import guarded_server,launch,upload

SCENES=[
 {'id':'guide','title':'从材料到报告，沿步骤完成核查','text':'进入论衡，先用本地合成材料体验。顶部给出当前下一步，核查后可以搜索工单并回到证据。修订与报告由真实结果驱动，待核实事项始终保留。'},
 {'id':'inherited','title':'论衡：从证据核查到作者修订','text':'论衡帮助作者在投稿前核对材料。这里先看继承自初赛的真实模型历史记录：精确引文和四项反证条件都有来源。接下来展示本版新增的实际框架任务，不重复调用模型。'},
 {'id':'start','title':'实际并行核查，等待作者补证','text':'以合成实验材料开始任务。WorkSwarm的真实SwarmFlow引擎，协调数据、统计、范围和引文四类确定性工具。它们不是四个模型评委。检查完成后，系统保存原生人工等待点，等作者补充回应和修订材料。'},
 {'id':'resume','title':'刷新后恢复，解释不会自动关闭问题','text':'刷新页面后，从本机任务记录恢复。先只提交一段书面解释，不修改材料。框架在独立进程中恢复人工轮次，重新交付检查结果；原来的问题仍然保留，因为解释本身不构成补证。'},
 {'id':'revision','title':'实际修订材料，再执行定向复核','text':'再以原材料启动一个任务。这次载入明确标注的合成修订稿：训练测试编号分离，报告数值与逐行复算一致，结论范围收窄。作者说明修改后，框架按材料变化复核，对通过同一规则的项目记录解决依据。'},
 {'id':'report','title':'把结果交付给作者和导师','text':'将任务结果载入工作区，每张工单显示修改前后状态和本轮关闭依据。再导出作者报告，保留计算事实、作者回应和两版历史。报告可离线打开，仍待核实的引文不会被隐藏。'},
 {'id':'ending','title':'每一次变化，都有可检查的记录','text':'本版交付可运行原型、真实框架事件和复现工具。模型费用只在作者另行同意的模型任务中产生；本次录制的规则任务没有模型调用。现阶段效果证据仍来自公开论文和合成场景，真实作者收益与专家评阅仍待验证。'}]

def wav(path):
    with wave.open(str(path),'rb') as f:return f.getparams(),f.readframes(f.getnframes())

def caption_offset(path):
    """Locate the actual first caption frame; browser shutdown adds tail frames.

    The recorder uses a fixed 1440x1000 viewport. This 2x2 area lies in the
    caption's solid left padding (#252438), away from glyphs and its border.
    """
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'stream=avg_frame_rate','-of','json',str(path)],text=True))
    numerator,denominator=map(int,probe['streams'][0]['avg_frame_rate'].split('/'))
    fps=numerator/denominator
    pixels=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-vf',
        'crop=2:2:260:950,format=rgb24','-f','rawvideo','-pix_fmt','rgb24','pipe:1'])
    matches=[all(abs(pixels[i+j]-(37,36,56)[j%3])<12 for j in range(12))
             for i in range(0,len(pixels)-11,12)]
    for index in range(len(matches)-2):
        if all(matches[index:index+3]):return index/fps
    raise ValueError('No stable caption start marker found; published video unchanged.')

def main():
    missing=[name for name in ['ffmpeg','ffprobe','powershell'] if not shutil.which(name)]
    if missing:
        raise SystemExit('Missing recording tools: '+', '.join(missing)+'. Install them and add their directory to PATH before recording; no existing video was changed.')
    build=ROOT/'build/demo';out=ROOT/'output';shots=ROOT/'assets/ui'
    for p in [build,out,shots,build/'audio',ROOT/'evidence/release']:p.mkdir(parents=True,exist_ok=True)
    scene_file=ROOT/'submission_source/demo_scenes.json';scene_file.write_text(json.dumps(SCENES,ensure_ascii=False,indent=2),encoding='utf-8')
    subprocess.run(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tools/create_narration.ps1'),'-SceneFile',str(scene_file),'-OutputDir',str(build/'audio')],check=True,capture_output=True)
    voices={s['id']:wav(build/'audio'/f'{s["id"]}.wav') for s in SCENES};durations={k:p.nframes/p.framerate for k,(p,b) in voices.items()}
    # Some application-bundled ffmpeg builds omit WAV or H.264 support. Fail
    # before the browser take, and never replace the published video on failure.
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=s=16x16:d=0.1',
                    '-i',str(build/'audio'/f'{SCENES[0]["id"]}.wav'),'-t','0.1',
                    '-c:v','libx264','-c:a','aac','-af','loudnorm','-f','null','-'],check=True,capture_output=True)
    timings=[];errors=[];blocked=[];snapshots={}
    with guarded_server(allow_workflow=True) as (url,forbidden),sync_playwright() as p:
        browser=launch(p);context=browser.new_context(viewport={'width':1440,'height':1000},record_video_dir=str(build/'video'),record_video_size={'width':1440,'height':1000},accept_downloads=True)
        for endpoint in ['**/api/semantic','**/api/counterevidence']:
            context.route(endpoint,lambda r:(blocked.append(r.request.url),r.abort()))
        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url);page.wait_for_function('state.input && !state.locked')
        # Probe the real local environment before the video starts; no paid calls.
        page.locator('[data-tab="workflow"]').click();page.wait_for_function('authorFlow.runtime?.available===true',timeout=90000)
        def caption(title):
            page.evaluate('''title=>{let e=document.getElementById('demo-caption');if(!e){e=document.createElement('div');e.id='demo-caption';e.style='position:fixed;pointer-events:none;z-index:9999;left:250px;right:24px;bottom:16px;padding:15px 22px;background:#252438;color:white;border-left:4px solid #c8ac79;font:18px Microsoft YaHei;border-radius:8px';document.body.append(e);}e.textContent=title+' · 实际本机操作 / 零新增模型请求';}''',title)
        def shot(name,locator=None):
            page.evaluate("document.getElementById('demo-caption').hidden=true;if(document.getElementById('toast'))document.getElementById('toast').hidden=true")
            (locator or page).screenshot(path=str(shots/(name+'.png')))
            page.evaluate("document.getElementById('demo-caption').hidden=false")
        start=time.monotonic()
        for scene in SCENES:
            begin=time.monotonic()-start;caption(scene['title']);sid=scene['id']
            if sid=='guide':
                page.locator('[data-tab="review"]').click();caption(scene['title']);shot('workbench_start')
                page.locator('#guide-primary').click();page.wait_for_function('state.review && !state.locked')
                page.locator('#finding-search').fill('accuracy');page.locator('#clear-finding-search').click()
                page.evaluate('window.scrollTo(0,0)');shot('workbench_reviewed')
            elif sid=='inherited':
                audit=json.loads((ROOT/'examples/V5_最终契约反证审计包.json').read_text(encoding='utf-8'));upload(page,audit)
                page.locator('[data-tab="counter"]').click();page.locator('#counter-results').scroll_into_view_if_needed();shot('demo_inherited')
            elif sid=='start':
                page.locator('[data-tab="review"]').click();page.locator('#reset').click();page.wait_for_function('state.input && !state.locked && state.review===null')
                page.locator('[data-tab="workflow"]').click();page.locator('#workflow-start').click()
                page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=120000)
                snapshots['initial']=page.evaluate('authorFlow.run');shot('demo_task')
            elif sid=='resume':
                runid=snapshots['initial']['run_id'];page.reload();page.wait_for_function('state.input && !state.locked');page.locator('[data-tab="workflow"]').click();caption(scene['title'])
                page.locator(f'[data-workflow-id="{runid}"]').click();page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=90000)
                page.locator('#workflow-response').fill('作者已阅读核查意见，目前仅解释，未提交修订材料。');page.locator('#workflow-use-current').uncheck();page.locator('#workflow-respond').click()
                page.wait_for_function('authorFlow.run?.status==="completed" && !authorFlow.busy',timeout=120000)
                snapshots['explanation_only']=page.evaluate('authorFlow.run')
                assert snapshots['explanation_only']['review']['summary']['confirmed']==snapshots['initial']['review']['summary']['confirmed']
                page.locator('#workflow-result').scroll_into_view_if_needed();shot('demo_unchanged')
            elif sid=='revision':
                page.evaluate('window.scrollTo(0,0)');page.locator('#workflow-start').click();page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=120000)
                page.locator('[data-tab="review"]').click();page.locator('#show-input').click()
                revised=json.loads((ROOT/'prototype/data/sample_revision.json').read_text(encoding='utf-8'))
                page.locator('#input-json').fill(json.dumps(revised,ensure_ascii=False));page.locator('#apply-input').click()
                page.locator('[data-tab="workflow"]').click();page.locator('#workflow-use-current').check();page.locator('#workflow-response').fill('合成演示修订：分离训练测试编号，准确率改为逐行复算的75%，并收窄适用范围。')
                page.locator('#workflow-respond').click();page.wait_for_function('authorFlow.run?.status==="completed" && !authorFlow.busy',timeout=120000)
                snapshots['revised']=page.evaluate('authorFlow.run');assert snapshots['revised']['review']['summary']['confirmed']==0
                page.locator('#workflow-result').scroll_into_view_if_needed();shot('demo_completed')
            elif sid=='report':
                page.evaluate('window.scrollTo(0,0)');page.locator('#workflow-apply').click()
                page.locator('#review-proof').scroll_into_view_if_needed();shot('workbench_revised')
                page.wait_for_timeout(2800)
                with page.expect_download() as event:page.locator('#author-report').click()
                html=out/'作者核查报告_真实任务示例.html';event.value.save_as(html)
                content=html.read_text(encoding='utf-8');assert snapshots['revised']['review']['rebuttal']['response'] in content
                page.goto(html.as_uri());caption(scene['title']);shot('demo_report')
                assert page.locator('h1').count()>=1
            elif sid=='ending':
                page.goto(url);page.wait_for_function('state.input && !state.locked');page.locator('[data-tab="workflow"]').click();caption(scene['title'])
                page.locator(f'[data-workflow-id="{snapshots["revised"]["run_id"]}"]').click();page.wait_for_function('authorFlow.run?.status==="completed" && !authorFlow.busy',timeout=90000)
                page.locator('#workflow-apply').click()
                with page.expect_download() as e:page.locator('#export').click()
                e.value.save_as(out/'DEMO_作者修订审计包.json');page.locator('[data-tab="workflow"]').click();caption(scene['title'])
            if '--smoke' not in sys.argv:page.wait_for_timeout(max(2000,(durations[sid]+1.5-(time.monotonic()-start-begin))*1000))
            timings.append({**scene,'start':begin,'duration':time.monotonic()-start-begin,'voice_seconds':durations[sid]})
        total=time.monotonic()-start;video=page.video;context.close();raw=Path(video.path());browser.close();assert not errors and not blocked and not forbidden
    if '--smoke' in sys.argv:print('Actual task/report demo smoke passed. No final video produced.');return
    assert total<180,f'Demo too long: {total}'
    params=next(iter(voices.values()))[0];frame_bytes=params.sampwidth*params.nchannels;audio=bytearray(int(total*params.framerate+1)*frame_bytes)
    for s in timings:
        par,data=voices[s['id']];assert (par.framerate,par.nchannels,par.sampwidth)==(params.framerate,params.nchannels,params.sampwidth)
        offset=int(s['start']*params.framerate)*frame_bytes;audio[offset:offset+len(data)]=data
    with wave.open(str(build/'narration.wav'),'wb') as f:f.setparams(params);f.writeframes(audio)
    trim_seconds=caption_offset(raw)
    target=out/'论衡_DEMO_实际编排与作者复核.mp4'
    (build/'recording_take.json').write_text(json.dumps({'seconds':total,'raw_video':str(raw),'trim_seconds':trim_seconds,'sync_method':'first stable visible caption frame','scenes':timings,'snapshots':snapshots},ensure_ascii=False,indent=2),encoding='utf-8')
    encoded=build/'encoded_demo.mp4'
    subprocess.run(['ffmpeg','-y','-hide_banner','-loglevel','error','-ss',str(trim_seconds),'-i',str(raw),'-i',str(build/'narration.wav'),'-t',str(total),'-c:v','libx264','-preset','medium','-crf','22','-pix_fmt','yuv420p','-af','loudnorm=I=-16:LRA=11:TP=-1.5','-c:a','aac','-ar','48000','-b:a','128k','-movflags','+faststart',str(encoded)],check=True)
    encoded.replace(target)
    (out/'DEMO_真实SwarmFlow运行记录.json').write_text(json.dumps(snapshots,ensure_ascii=False,indent=2),encoding='utf-8')
    evidence={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'seconds':total,'video_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'video':target.relative_to(ROOT).as_posix(),'actual_browser_recording':True,'actual_workswarm_runs':2,'new_provider_calls':0,'inherited_model_records':'V5 real model output replay, separately labelled','author_response_in_report':True,'explanation_only_keeps_issues':True,'corrected_rule_confirmed':0,'browser_errors':errors,'scenes':timings,'source_sha256':{str(x.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(x.read_bytes()).hexdigest() for x in [ROOT/'prototype/jiuwen_swarm.py',ROOT/'prototype/swarm_worker.py',ROOT/'prototype/swarmflow/lunheng_review_flow.py',ROOT/'prototype/report_export.py',Path(__file__),*sorted((ROOT/'prototype/web').glob('*'))] if x.is_file()}}
    (ROOT/'evidence/release/demo_recording.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'seconds':total,'actual_workswarm_runs':2,'provider_calls':0}))

if __name__=='__main__':main()
