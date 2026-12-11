"""Record the first runnable release with two real Word files and a local WorkSwarm task."""
import argparse
from array import array
from functools import partial
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright
from verify_v5_ui import guarded_server, launch
from prototype.server import create_server

ROOT = Path(__file__).resolve().parents[1]
WIDTH, RAW_HEIGHT, CONTENT_HEIGHT, FOOTER = 1360, 774, 760, 112
FPS = 25
TICKET = 'ledger.table_conflict.accuracy.test.xnet'
RESPONSE = '已核对表 1 的 XNet 行，把摘要的测试准确率从 92.4% 订正为 91.4%。'
# The colored registration mark is confined to the bottom 14 pixels, outside the exported picture.
COLORS = [(219,35,43),(25,192,40),(44,54,220),(192,172,30),
          (189,33,187),(26,178,183),(232,108,22),(92,49,155)]
SCENES = [
    ('稿件', '把 Word 初稿交给论衡。原稿包含 9 段文字和 1 张结果表。',
     '投稿前，摘要和结果表里的同一个数字，还对得上吗？这里用一份合成的研究稿，演示作者怎样在本机查清一处冲突。'),
    ('结果表', '表 1 的 XNet 行报告测试准确率 91.4%。',
     '开始核查。四张工单里，一张已确认，三张待核实。打开已确认的工单，先看第一张表第三行第二列。测试准确率是百分之九十一点四。'),
    ('摘要', '切到第二处依据，Word 第 3 段的摘要原句写的是 92.4%。',
     '再看同一张工单的下一处依据。在原稿第三段，摘要写的是百分之九十二点四。两处都指向同一模型的测试准确率，至于该改哪一处，由作者回到实验记录判断。'),
    ('作者复核任务', '实际运行 WorkSwarm，保存这份稿件的核查事件与作者等待点。',
     '把这份初稿交给作者复核任务。本机工作流分别检查实验数据、统计、主张范围、引文和数值一致性。工具运行结束后，任务停下来等待作者回应。'),
    ('恢复任务', '刷新工作台，从本机记录恢复刚才的任务。',
     '刷新页面，再从本机记录恢复同一个任务。原稿、工单和已经执行的步骤仍可查看。作者可以在这里接着处理，无需重新启动一次核查。'),
    ('提交修订', '载入 Word 修订稿，附上作者回应，明确选用这一版材料。',
     '作者核过原表后，把摘要订正为百分之九十一点四。现在载入改好的文档，在同一任务中选用当前材料，并写明这次修改的依据。'),
    ('定向复核', '同一条规则重新通过，数值冲突关闭；其余 3 项仍待核实。',
     '继续复核。摘要与结果表现在一致，原来的数值工单关闭。其余三项缺少相应材料，仍然保留。展开运行事件，可以看到本次关闭的是哪一张工单。'),
    ('作者报告', '报告并排保留 92.4% 与 91.4%，并标明 Word 原文段落。',
     '载入任务结果，打开作者报告。原稿和修订稿并排显示，改动都指向第三段。作者可下载这份报告，也可保存双版本审计包，日后在本机还原。'),
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command):
    return subprocess.run([str(value) for value in command], check=True, capture_output=True)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def write_task(path, task):
    # The native workflow start event records its script's absolute path.
    # Store that path relative to the submitted source in the distributable copy.
    portable = dict(task)
    portable['events'] = []
    for event in task['events']:
        copy = dict(event)
        if copy.get('script_path'):
            copy['script_path'] = Path(copy['script_path']).resolve().relative_to(ROOT).as_posix()
        portable['events'].append(copy)
    write_json(path, portable)


def voice_tracks(work):
    definition = work / 'voice.json'
    write_json(definition, [{'id':str(i),'text':text} for i, (_, _, text) in enumerate(SCENES)])
    run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ROOT/'tools/create_narration.ps1',
         '-SceneFile', definition, '-OutputDir', work])
    lengths = []
    for i in range(len(SCENES)):
        with wave.open(str(work / f'{i}.wav'), 'rb') as wav:
            lengths.append(wav.getnframes() / wav.getframerate())
    return lengths


def label_strip(work, i):
    fonts = Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    heading = ImageFont.truetype(str(fonts/'msyhbd.ttc'),30)
    caption = ImageFont.truetype(str(fonts/'msyh.ttc'),28)
    small = ImageFont.truetype(str(fonts/'msyh.ttc'),16)
    image = Image.new('RGB', (WIDTH, FOOTER), '#f7f3e9')
    draw = ImageDraw.Draw(image)
    draw.rectangle((0,0,WIDTH-1,1), fill='#b1a491')
    draw.rectangle((0,0,round(WIDTH*(i+1)/len(SCENES)),2),fill='#873f32')
    draw.text((41,18),'论衡  /  稿件复核',font=small,fill='#635a4e')
    draw.text((39,44),SCENES[i][0],font=heading,fill='#40263d')
    draw.line((246,18,246,91),fill='#c3b8a5')
    text = SCENES[i][1]
    lines = ['']
    for letter in text:
        if draw.textlength(lines[-1] + letter, font=caption) > WIDTH - 322:
            lines.append('')
        lines[-1] += letter
    top = (FOOTER - 39*len(lines))//2 - 1
    for n,line in enumerate(lines):
        draw.text((279,top+39*n),line,font=caption,fill='#251f1c')
    path = work/f'label-{i}.png'
    image.save(path)
    return path


def record(work, durations):
    draft, revision = (ROOT/'examples'/f'XNet_{name}.docx' for name in ('初稿','修订稿'))
    errors, unexpected = [], []
    proof = {'draft_sha256':digest(draft),'revision_sha256':digest(revision)}
    # Select the same real engine as the Windows launcher, using the test harness's isolated database.
    engine = patch('prototype.server.create_server', partial(create_server, mode='openjiuwen-workflow'))
    with engine, guarded_server(allow_workflow=True) as (url,forbidden), sync_playwright() as playwright:
        browser = launch(playwright)
        context = browser.new_context(viewport={'width':WIDTH,'height':RAW_HEIGHT},
                                      record_video_dir=str(work), record_video_size={'width':WIDTH,'height':RAW_HEIGHT},
                                      locale='zh-CN', accept_downloads=True)
        def watch(request):
            if request.url.startswith(('http://','https://')) and not request.url.startswith(url+'/'):
                unexpected.append(request.url)
            if request.method == 'POST' and request.url.endswith(('/api/semantic','/api/expert-panel','/api/counterevidence','/api/claim-extraction')):
                unexpected.append(request.url)
        context.on('request',watch)
        page = context.new_page()
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.add_init_script("""setInterval(() => {
          const color = sessionStorage.getItem('film-registration');
          if (!color || !document.body) return;
          let mark = document.getElementById('film-registration');
          if (!mark) {
            mark = document.createElement('div'); mark.id='film-registration';
            mark.setAttribute('aria-hidden','true');
            mark.style.cssText='position:fixed;bottom:0;left:0;width:18px;height:12px;z-index:2147483647;pointer-events:none';
            document.body.append(mark);
          }
          mark.style.backgroundColor=color;
        }, 40);""")
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('[data-tab="workflow"]').click()
        page.wait_for_function('authorFlow.runtime?.available===true',timeout=90000)
        page.locator('[data-tab="review"]').click()

        def frame(target):
            page.locator(target).evaluate('e => e.scrollIntoView({block:"center",behavior:"instant"})')

        for i, (scene, _, _) in enumerate(SCENES):
            started = time.monotonic()
            page.evaluate('color => sessionStorage.setItem("film-registration",color)', 'rgb(%d,%d,%d)'%COLORS[i])
            page.wait_for_timeout(180)
            if i == 0:
                page.locator('#import-document').set_input_files(draft)
                page.wait_for_function('h=>state.provenance?.sha256===h&&!state.locked',arg=proof['draft_sha256'])
                expect(page.locator('#guide-material')).to_contain_text('9 段原文 · 1 张表')
                page.evaluate('window.scrollTo({top:0,behavior:"instant"})')
            elif i == 1:
                page.locator('#guide-primary').click()
                page.wait_for_function('state.review && !state.locked',timeout=90000)
                proof['review_engine'] = page.evaluate('state.review.mode')
                assert proof['review_engine'] == 'openjiuwen-workflow'
                expect(page.locator('#confirmed')).to_have_text('1')
                page.wait_for_timeout(2200)
                page.locator('#guide-primary').click()
                expect(page.locator('.evidence-cell mark')).to_have_text('91.4')
            elif i == 2:
                page.locator('#source-evidence-next').click()
                expect(page.locator('#source-content mark.evidence-span')).to_have_text('92.4')
                expect(page.locator('#source-evidence-context')).to_contain_text('Word 第 3 段')
            elif i == 3:
                page.locator('[data-tab="workflow"]').click()
                page.locator('#workflow-start').click()
                page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=150000)
                first = page.evaluate('authorFlow.run')
                write_task(work/'WorkSwarm_等待作者.json',first)
                proof.update(run_id=first['run_id'], initial=first['review']['summary'],
                             pending=first['pending']['correlation_id'], initial_events=len(first['events']))
                frame('#workflow-state')
            elif i == 4:
                page.reload()
                page.wait_for_function('state.input && !state.locked')
                page.locator('[data-tab="workflow"]').click()
                link = page.locator(f'[data-workflow-id="{proof["run_id"]}"]')
                link.scroll_into_view_if_needed()
                page.wait_for_timeout(1300)
                link.click()
                page.wait_for_function('authorFlow.run?.status==="awaiting_author" && !authorFlow.busy',timeout=90000)
                assert page.evaluate('authorFlow.run.pending.correlation_id') == proof['pending']
                frame('#workflow-human-panel')
            elif i == 5:
                page.locator('[data-tab="review"]').click()
                page.locator('#import-document').set_input_files(revision)
                page.wait_for_function('h=>state.provenance?.sha256===h&&!state.locked',arg=proof['revision_sha256'])
                page.evaluate('window.scrollTo({top:0,behavior:"instant"})')
                page.wait_for_timeout(2000)
                page.locator('[data-tab="workflow"]').click()
                page.locator('#workflow-use-current').check()
                page.locator('#workflow-response').fill(RESPONSE)
                frame('#workflow-human-panel')
            elif i == 6:
                page.locator('#workflow-respond').click()
                page.wait_for_function('authorFlow.run?.status==="completed" && !authorFlow.busy',timeout=150000)
                finished = page.evaluate('authorFlow.run')
                assert finished['run_id'] == proof['run_id']
                assert finished['review']['rebuttal']['closed_ids'] == [TICKET]
                assert len(finished['history']) == 2
                write_task(work/'WorkSwarm_复核完成.json',finished)
                proof.update(final=finished['review']['summary'], closed=[TICKET],final_events=len(finished['events']))
                frame('#workflow-result')
                page.wait_for_timeout(2000)
                event = page.locator('#workflow-events li').filter(has_text='修订稿复核完成')
                event.locator('.flow-event-tickets summary').click()
                event.locator('.flow-ticket').first.evaluate('e=>e.scrollIntoView({block:"center"})')
            else:
                page.locator('#workflow-apply').click()
                page.wait_for_function('state.review?.version===2 && !state.locked')
                with page.expect_download() as audit:
                    page.locator('#export').click()
                audit.value.save_as(work/'Word_双版本审计.json')
                page.locator('#step-report').click()
                report = page.frame_locator('#report-preview-frame')
                expect(report.locator('del')).to_have_text('92.4%')
                expect(report.locator('ins')).to_have_text('91.4%')
                report.locator('del').evaluate('e=>e.scrollIntoView({block:"center"})')
                page.wait_for_timeout(2200)
                with page.expect_download() as result:
                    page.locator('#report-preview-html').click()
                proof['downloaded_report_sha256'] = digest(Path(result.value.path()))
                result.value.save_as(work/'Word_作者复核报告.html')
            # Give each action and its outcome natural screen time, including the last frame.
            page.wait_for_timeout(max(2800,1000*(max(durations[i]+1,10) - (time.monotonic()-started))))
            print(f'Captured {scene}',flush=True)
        video = page.video
        context.close()
        raw = Path(video.path())
        browser.close()
        assert not errors and not unexpected and not forbidden,(errors,unexpected,forbidden)
    proof.update(browser_errors=errors,provider_calls=0,unexpected_requests=unexpected)
    return raw, proof


def chapter_frames(binary, raw):
    # Decode a 2×2 center patch from the sacrificial registration strip for every video frame.
    result = run([binary,'-v','error','-i',raw,'-vf',
                  f'fps={FPS},crop=4:4:6:{RAW_HEIGHT-8},scale=1:1,format=rgb24',
                  '-f','rawvideo','-pix_fmt','rgb24','pipe:1']).stdout
    starts = []
    for frame in range(len(result)//3):
        pixel = result[frame*3:frame*3+3]
        if len(starts)<len(COLORS) and all(abs(channel-ref)<31 for channel,ref in zip(pixel,COLORS[len(starts)])):
            starts.append(frame)
    if len(starts)!=len(SCENES):
        raise ValueError(f'Only {len(starts)} of {len(SCENES)} chapter markers found')
    return starts + [len(result)//3]


def mix_narration(work, timeline):
    with wave.open(str(work/'0.wav'),'rb') as first:
        rate, channels, width = first.getframerate(), first.getnchannels(), first.getsampwidth()
    frame_size = channels * width
    duration = timeline[-1]['start'] + timeline[-1]['duration']
    samples = bytearray(round(duration*rate)*frame_size)
    for i, scene in enumerate(timeline):
        with wave.open(str(work/f'{i}.wav'),'rb') as source:
            assert (source.getframerate(),source.getnchannels(),source.getsampwidth()) == (rate,channels,width)
            voice = source.readframes(source.getnframes())
        start = round((scene['start']+.25)*rate)*frame_size
        samples[start:start+len(voice)] = voice
    output = work/'narration.wav'
    with wave.open(str(output),'wb') as track:
        track.setframerate(rate)
        track.setnchannels(channels)
        track.setsampwidth(width)
        track.writeframes(samples)
    return output


def encode(binary, raw, work, voice, output):
    bounds = chapter_frames(binary,raw)
    clips, timeline, offset = [], [], 0
    for i, (title, subtitle, _) in enumerate(SCENES):
        source_duration = (bounds[i+1] - bounds[i])/FPS
        duration = math.ceil(max(voice[i]+1, 10)*FPS)/FPS
        speed = duration/source_duration
        label = label_strip(work,i)
        clip = work/f'chapter-{i}.mp4'
        # Address the decoded source by frame count to avoid seeking to neighboring scene boundaries.
        vf = (f'[0:v]fps={FPS},trim=start_frame={bounds[i]}:end_frame={bounds[i+1]},'
              f'setpts=(PTS-STARTPTS)*{speed:.8f},crop={WIDTH}:{CONTENT_HEIGHT}:0:0,fps={FPS},'
              f'tpad=stop_mode=clone:stop_duration=0.3,setsar=1[top];'
              '[1:v]setsar=1[label];[top][label]vstack=inputs=2:shortest=1,format=yuv420p[v]')
        run([binary,'-y','-v','error','-i',raw,'-loop','1','-framerate',str(FPS),'-i',label,
             '-filter_complex',vf,'-map','[v]','-t',f'{duration:.2f}',
             '-c:v','libx264','-preset','veryfast','-crf','18','-threads','3','-pix_fmt','yuv420p',clip])
        clips.append(f"file '{clip.name}'")
        timeline.append({'title':title,'subtitle':subtitle,'start':round(offset,2),'duration':duration,
                         'voice_seconds':round(voice[i],2),'captured_seconds':round(source_duration,2)})
        offset += duration
    if not 75 <= offset < 180:
        raise ValueError(f'Unexpected duration {offset:.2f}s')
    manifest = work/'clips.txt'
    manifest.write_text('\n'.join(clips)+'\n',encoding='ascii')
    result = work/'first-release.mp4'
    voice_track = mix_narration(work,timeline)
    run([binary,'-y','-v','error','-f','concat','-safe','1','-i',manifest,'-i',voice_track,'-map','0:v:0',
         '-map','1:a:0','-c:v','copy','-af','loudnorm=I=-17:TP=-1.5:LRA=9','-c:a','aac','-ar','48000',
         '-b:a','128k','-movflags','+faststart',result])
    # Decode every video and audio packet before copying into the release directory.
    run([binary,'-v','error','-xerror','-i',result,'-map','0:v:0','-map','0:a:0','-f','null','-'])
    output.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(result,output)
    return timeline


def contact_sheet(binary, video, timeline, output):
    font = ImageFont.truetype(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts/msyh.ttc'),18)
    sheet = Image.new('RGB',(1024,4*367),'#f7f3e9')
    for i, scene in enumerate(timeline):
        offset = scene['start'] + scene['duration'] * .78
        frame = run([binary,'-v','error','-ss',f'{offset:.2f}','-i',video,'-frames:v','1',
                     '-vf','scale=512:-2','-f','image2pipe','-c:v','png','pipe:1']).stdout
        x, y = i%2*512, i//2*367
        ImageDraw.Draw(sheet).text((x+10,y+3),f'{offset:05.1f}s  {scene["title"]}',font=font,fill='#362932')
        with Image.open(io.BytesIO(frame)) as still:
            sheet.paste(still.convert('RGB'),(x,y+34))
    sheet.save(output,quality=91)


def inspect_media(binary, video, timeline):
    details = subprocess.run([binary,'-hide_banner','-i',str(video)],capture_output=True,
                             encoding='utf-8',errors='replace').stderr
    clock = re.search(r'Duration: (\d+):(\d+):([\d.]+)', details)
    if not clock or '1360x872' not in details or 'h264' not in details or 'aac' not in details:
        raise ValueError('The encoded media does not match the intended display and audio formats.')
    seconds = int(clock[1])*3600 + int(clock[2])*60 + float(clock[3])
    if abs(seconds-sum(c['duration'] for c in timeline))>.12 or seconds >= 180:
        raise ValueError(f'Measured container duration is {seconds:.2f}s')
    pcm = run([binary,'-v','error','-xerror','-i',video,'-vn','-ac','1','-ar','16000',
               '-f','s16le','pipe:1'])
    if pcm.stderr:
        raise ValueError(pcm.stderr.decode(errors='replace'))
    samples = array('h')
    samples.frombytes(pcm.stdout)
    if sys.byteorder != 'little':
        samples.byteswap()
    levels=[]
    for chapter in timeline:
        a=round(chapter['start']*16000)
        b=round((chapter['start']+chapter['duration'])*16000)
        part=samples[a:b]
        rms=math.sqrt(sum(x*x for x in part)/len(part))/32768
        if rms < .025:
            raise ValueError(f'Low chapter audio level: {chapter["title"]}')
        levels.append(round(20*math.log10(rms),2))
    return {'container_duration_seconds':seconds,'audio_per_scene_rms_dbfs':levels,
            'video_format':'H.264, yuv420p, 1360×872, 25 fps','audio_format':'AAC mono, 48 kHz'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = ROOT/'.local/first-release'
    parser.add_argument('--materials',type=Path,default=default/'materials')
    parser.add_argument('--qa',type=Path,default=default/'qa')
    parser.add_argument('--work',type=Path,help='Keep recording intermediates here for inspection.')
    args = parser.parse_args()
    binary = shutil.which('ffmpeg')
    if not binary:
        import imageio_ffmpeg
        binary = imageio_ffmpeg.get_ffmpeg_exe()
    target = args.materials/'论衡 · 从原稿到复核.mp4'
    with tempfile.TemporaryDirectory(prefix='lunheng-film-') as temp:
        work = args.work or Path(temp)
        work.mkdir(parents=True,exist_ok=True)
        durations = voice_tracks(work)
        raw, proof = record(work,durations)
        timeline = encode(binary,raw,work,durations,target)
        args.qa.mkdir(parents=True,exist_ok=True)
        for name in ('WorkSwarm_等待作者.json','WorkSwarm_复核完成.json','Word_双版本审计.json','Word_作者复核报告.html'):
            text = (work/name).read_text(encoding='utf-8')
            if any(value.lower() in text.lower() for value in (str(Path.home()),str(ROOT),str(work),'C:\\\\Users\\\\','C:/Users/')):
                raise ValueError(f'{name} contains an absolute local path')
            shutil.copyfile(work/name,args.qa/name)
        proof.update(file=target.name, sha256=digest(target), scenes=timeline,
                     duration=sum(s['duration'] for s in timeline), full_decode=True,
                     recording='Playwright Chromium',narrator='Microsoft Huihui Desktop',
                     event_script_paths='Native script paths are relative to the demo source directory.',
                     source_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in
                                    [Path(__file__),ROOT/'tools/verify_v5_ui.py',*sorted((ROOT/'prototype/web').glob('*'))]
                                    if p.is_file()})
        proof.update(inspect_media(binary,target,timeline))
        contact_sheet(binary,target,timeline,args.qa/'演示视频抽帧.jpg')
        write_json(args.qa/'演示视频验收.json',proof)
        print(f'{target}: {proof["duration"]:.2f}s')


if __name__=='__main__':
    main()
