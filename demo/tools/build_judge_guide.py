"""Build the offline entry page for the submission ZIP; no external requests."""
from pathlib import Path
import html
import json

ROOT = Path(__file__).resolve().parents[1]


def link(path, label, cls=''):
    return f'<a class="{cls}" href="{html.escape(path, quote=True)}">{html.escape(label)}</a>'


def main():
    facts = json.loads((ROOT/'evidence/release/material_facts.json').read_text(encoding='utf-8-sig'))
    sample = json.loads((ROOT/'prototype/data/sample.json').read_text(encoding='utf-8'))
    exp = sample['experiment']
    rows = exp['test_rows']
    correct = sum(row['y_true'] == row['y_pred'] for row in rows)
    overlap = sorted(set(exp['train_ids']) & {row['id'] for row in rows})
    app = '01_可运行DEMO/'
    evidence = app+'evidence/'
    video = '02_演示视频与运行证据/论衡_DEMO_实际编排与作者复核.mp4'
    deck = '03_答辩PPT/论衡LunHeng_不爱吃冻梨_DEMO答辩'
    cards = ''.join(f'<a class="file" href="{html.escape(path, quote=True)}"><small>{kind}</small><strong>{title}</strong><span>{body} ↗</span></a>' for path, kind, title, body in [
        (deck+'.pdf', '16 页 · PDF', '答辩演示', '场景、方法、实测结果与下一步'),
        ('04_技术报告/技术报告.pdf', '12 页 · PDF', '技术报告', '架构、复现协议、完整评测边界'),
        ('02_演示视频与运行证据/作者核查报告_真实任务示例.html', '可离线阅读 · HTML', '作者核查报告', '查看一项真实任务完成后的交付结果'),
        (app+'README.md', '源码与固定依赖', '运行与开发说明', '本机启动、测试和模型配置')])
    proof_rows = ''.join(f'<tr><th>{title}</th><td>{value}</td><td>{link(path, label)}</td></tr>' for title, value, path, label in [
        ('当前工程回归', f"{facts['backend_tests']} 项后端 / {facts['ui_checks']} 项浏览器检查", evidence+'release/material_facts.json', '当前发布事实'),
        ('实际编排', 'SwarmFlow 并行、人工等待、重启恢复', '02_演示视频与运行证据/DEMO_真实SwarmFlow运行记录.json', '原始任务记录'),
        ('修订复核', '只有材料通过相同规则后才关闭工单', '02_演示视频与运行证据/DEMO_作者修订审计包.json', '作者修订审计包'),
        ('历史冻结评测', f"{facts['e2e_cohort_cases']} 例合成材料；规则检出 {facts['e2e_detected_cases']}/{facts['e2e_actionable_cases']} 例可判定缺陷", evidence+'e2e_deterministic_all_validation.json', '原始结果与分母'),
        ('模型评审团', '同一模型扮演四位评审员；历史结果，分歧原样保留', '02_演示视频与运行证据/DEMO_多角色评审团真实运行记录.json', '真实模型历史记录'),
        ('生态使用', 'Core 工作流 / WorkSwarm / 5 项 MCP 工具', app+'docs/ecosystem-usage.md', '逐项复现与未接入边界')])
    page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>论衡 LunHeng · 评委导览</title><style>
:root{--ink:#252d3a;--seal:#8b1f2f;--paper:#faf8f3;--muted:#596674;--line:#ddd9d0;--green:#28644b}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.7 'Microsoft YaHei','PingFang SC',sans-serif}a{color:var(--seal);text-underline-offset:4px}a:focus-visible,summary:focus-visible{outline:3px solid #ad7c22;outline-offset:5px}header,main,footer{max-width:1120px;margin:auto;padding:0 32px}header{padding-top:32px;display:flex;justify-content:space-between;align-items:center;font-size:13px;color:var(--muted);gap:20px}.brand{font-family:'STSong','SimSun',serif;font-weight:700;font-size:24px;color:var(--ink)}nav{display:flex;gap:22px;flex-wrap:wrap}nav a{text-decoration:none;color:var(--muted)}.hero{display:grid;grid-template-columns:1.15fr 1fr;gap:54px;padding:65px 0 52px;align-items:center}h1{font-family:'STSong','SimSun',serif;font-size:48px;line-height:1.25;margin:14px 0 22px;letter-spacing:1px}h1 em{color:var(--seal);font-style:normal}.eyebrow{color:var(--seal);font-size:12px;letter-spacing:2px;font-weight:700}.intro{font-size:17px;max-width:510px;color:var(--muted)}.actions{display:flex;gap:14px;flex-wrap:wrap;margin-top:26px}.button{display:inline-block;border:1px solid var(--line);padding:10px 20px;text-decoration:none;border-radius:5px}.primary{background:var(--seal);border-color:var(--seal);color:white}.case{background:white;border:1px solid var(--line);padding:28px;border-radius:8px;box-shadow:0 12px 32px #252d3a08}.case small{color:var(--muted)}.comparison{display:flex;align-items:center;gap:22px;padding:20px 0}.comparison b{font-family:Georgia,serif;font-size:47px;font-weight:400;line-height:1.2}.comparison span{font-size:12px;display:block}.reported{color:var(--seal)}.actual{color:var(--green)}.case p{margin:8px 0}.case-foot{border-top:1px solid var(--line);padding-top:12px;color:var(--muted);font-size:12px}section{padding:40px 0;border-top:1px solid var(--line);scroll-margin-top:15px}h2{font-size:26px;line-height:1.4;margin:0 0 10px}h3{font-size:18px;margin:0 0 12px}.hint{color:var(--muted);font-size:14px;margin:0 0 25px}.video-shell{min-width:0}.video-cover{position:relative;display:block;width:100%;padding:0;border:0;border-radius:6px;overflow:hidden;cursor:pointer;background:var(--ink)}.video-cover img{display:block;width:100%}.video-cover span{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);background:var(--seal);color:white;padding:12px 22px;border-radius:6px;font-size:16px;white-space:nowrap;box-shadow:0 5px 25px #252d3a33}.video-cover[hidden],video[hidden]{display:none}#play-status{font-size:13px;color:var(--muted)}.video-layout{display:grid;grid-template-columns:1.7fr 1fr;gap:32px;align-items:start}video{width:100%;max-height:560px;background:var(--ink);border-radius:6px}.video-aside{border-left:3px solid var(--seal);padding-left:22px}.video-aside p{font-size:14px;color:var(--muted);margin:8px 0 22px}.files{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}.file{padding:20px;background:white;border:1px solid var(--line);border-radius:6px;text-decoration:none;display:flex;flex-direction:column;min-height:180px}.file:hover{border-color:var(--seal)}.file small{color:var(--muted);font-size:11px}.file strong{font-size:19px;margin:12px 0;color:var(--ink)}.file span{font-size:13px;color:var(--muted)}.steps{padding:0;list-style:none;counter-reset:steps;display:grid;grid-template-columns:repeat(3,1fr);gap:22px}.steps li{counter-increment:steps;padding:24px;background:#f0ede5;border-radius:6px}.steps li:before{content:'0' counter(steps);font-family:Georgia,serif;font-size:29px;color:var(--seal)}.steps p{font-size:14px;margin:8px 0;color:var(--muted)}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;border:1px solid var(--line);padding:12px;font:13px/1.7 Consolas,monospace}code{font-family:Consolas,monospace;overflow-wrap:anywhere}.expected{padding:18px 22px;background:#e8efe9;font-size:14px;border-radius:6px}.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:15px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{width:18%;font-weight:600}td:last-child{width:23%}.boundary{margin:24px 0 0;color:var(--muted);font-size:13px}details{background:white;border:1px solid var(--line);border-radius:6px;margin:16px 0;padding:16px 20px}summary{cursor:pointer;font-weight:600}details p{font-size:14px;color:var(--muted)}footer{padding-top:25px;padding-bottom:40px;border-top:1px solid var(--line);font-size:12px;color:var(--muted);display:flex;justify-content:space-between;gap:20px}
@media(max-width:820px){header{align-items:start}header,main,footer{padding-left:20px;padding-right:20px}.hero{grid-template-columns:1fr;gap:28px;padding:40px 0}h1{font-size:39px}.video-layout,.steps{grid-template-columns:1fr}.files{grid-template-columns:1fr 1fr}nav{gap:12px}.comparison b{font-size:43px}th{min-width:100px}.video-aside{margin-top:5px}}@media(max-width:460px){header{flex-direction:column;gap:10px}.files{grid-template-columns:1fr}.file{min-height:130px}h1{font-size:34px}footer{flex-direction:column}}@media print{nav,.actions,video{display:none}.hero{padding:25px 0}section{break-inside:avoid}body{font-size:12px}a{color:inherit}.file{min-height:120px}}
</style><header><div class="brand">论衡 <span lang="en">LunHeng</span></div><nav aria-label="导览"><a href="#watch">看演示</a><a href="#run">亲自体验</a><a href="#proof">核验证据</a></nav></header><main>
<div class="hero"><div><div class="eyebrow">科研预审 · 不爱吃冻梨队</div><h1>先核对证据，<br><em>再决定怎么改。</em></h1><p class="intro">让论文中的数字、实验记录与作者修改逐项对应。从定位问题，到补证复核，再交付一份可以带走的核查报告。</p><div class="actions"><a class="button primary" href="#watch">观看 @SECONDS@ 秒实机演示</a><a class="button" href="#run">开始本机体验</a></div></div>
<aside class="case" aria-label="随包合成案例"><small>随包合成案例 · 同一份实验材料</small><div class="comparison"><div class="reported"><b>@REPORTED@</b><span>稿件声称的准确率</span></div><div aria-hidden="true">→</div><div class="actual"><b>@ACTUAL@</b><span>预测记录逐行复算</span></div></div><p>依据：@CORRECT@ / @ROWS@ 条预测正确</p><p>另发现 @OVERLAP@ 个训练 / 测试重合编号</p><p class="case-foot">这些是人为构造的演示材料，没有实际模型训练。改正数字后仍需保留引文等未核实项。</p></aside></div>
<section id="watch"><h2>先看一次完整闭环</h2><p class="hint">真实本机操作与 SwarmFlow 运行；视频中的历史模型结果另行标注。</p><div class="video-layout"><div class="video-shell"><button id="guide-play" class="video-cover" type="button" aria-label="播放论衡实机演示"><img src="01_可运行DEMO/assets/ui/workbench_revised.png" alt="修订后逐工单对照的真实界面"><span>▶ 播放实机演示</span></button><video id="guide-video" controls preload="metadata" hidden aria-label="论衡实际编排与作者复核演示"><source src="@VIDEO@" type="video/mp4">@VIDEO_LINK@</video><p id="play-status" role="status"></p><noscript>请使用“单独打开视频”链接播放。</noscript></div><div class="video-aside"><h3>解释不等于解决</h3><p>先只提交书面解释：原来的问题仍保留。</p><h3>修订要经过复核</h3><p>提交合成补证稿后，按变化重新核查。每张工单显示本轮状态和依据。</p><h3>结束后留下交付物</h3><p>任务记录可以恢复，作者报告可以离线打开，审计包保留两版历史。</p>@VIDEO_LINK@</div></div></section>
<section id="materials"><h2>四项交付，一处进入</h2><p class="hint">所有链接指向压缩包内文件。请先完整解压，再打开本页。</p><div class="files">@CARDS@</div><p class="boundary">@PPTX@ · @NOTES@ · @INSTRUCTIONS@</p></section>
<section id="run"><h2>亲自验证：问题何时真正关闭</h2><p class="hint">推荐 Windows，Python 3.11–3.13；首次安装需要联网下载依赖。基础核查无需模型密钥。</p><ol class="steps"><li><h3>准备与启动</h3><p>在 <code>01_可运行DEMO</code> 文件夹打开 PowerShell。</p><pre>.\\setup.ps1\n.\\start.ps1</pre><p>浏览器访问 <code>http://127.0.0.1:8770</code>。</p></li><li><h3>核查与定位</h3><p>保留默认合成材料，点击“开始本机核查”。核对数字差异与重合编号，点击工单查看原文证据。</p><p>“本轮核查记录”显示当前材料和实际检查结果。</p></li><li><h3>修改与对照</h3><p>进入“修订复核”。先仅写解释并复核，确认没有新增关闭；再载入示例补证版本并提交。</p><p>查看每条工单的变化，下载作者报告。</p></li></ol><div class="expected"><strong>预期现象：</strong>解释不会自动关闭工单；示例修订通过后，已确认问题减少，仍需核实的引文不会被“全部通过”掩盖。演示只验证材料一致性。</div>
<details><summary>进一步验证暂停恢复与模型路径</summary><p>进入作者任务，以当前材料开始任务。等待作者回应后刷新页面，再从任务列表恢复；回应必须关联对应轮次。任务完成后载入结果并导出报告。</p><p>真实模型核验需要自行配置凭据并单独同意发送材料。历史记录可以直接查看，不代表本次重新推理。详见 @README@。</p></details>
<details><summary>启动诊断与材料重建</summary><p>安装失败时按终端报错修复；不要混装应用与 WorkSwarm 两个环境。用固定环境运行诊断：</p><pre>.venv/Scripts/python.exe -B tools/check_environment.py --require-workswarm</pre><p>材料重建另需 requirements-materials.txt、PowerPoint 和 FFmpeg。解压验收复用了已安装的固定运行环境，未证明全新机器离线安装。</p></details></section>
<section id="proof"><h2>主张对应哪份证据</h2><p class="hint">当前工程验收与历史模型实验分别展示。完整历史记录保留，下面列出首选核查入口。</p><div class="table-wrap"><table><thead><tr><th>核查项</th><th>范围与结果</th><th>原始记录</th></tr></thead><tbody>@PROOF_ROWS@</tbody></table></div><p class="boundary">@BACKEND@ 项后端测试含 14 项框架集成与边界检查，不重复相加。模型评审团在历史干净稿上也会提出候选，四位评审员来自同一模型，不能据此判定论文存在缺陷。当前未取得独立专家评价或真实作者收益数据。</p><p class="boundary">@LICENSE@ · @THIRD_PARTY@ · @HASHES@</p></section></main><footer><span>论衡 LunHeng · 材料定稿 2026-11-06 · 发布复验 2026-11-07</span><span>本页完全离线，不收集数据，不请求外部资源。</span></footer><script>
const cover=document.getElementById('guide-play'), player=document.getElementById('guide-video'), status=document.getElementById('play-status');
cover.addEventListener('click',async()=>{cover.disabled=true;status.textContent='正在打开本地视频…';try{await player.play();cover.hidden=true;player.hidden=false;status.textContent='';player.focus();}catch(error){cover.disabled=false;status.textContent='此浏览器未能播放，请使用“单独打开视频”链接。';}});
</script></html>'''
    values = {'SECONDS':facts['video_seconds'], 'REPORTED':f"{exp['reported_accuracy']:.0%}",
              'ACTUAL':f'{correct/len(rows):.0%}', 'CORRECT':correct, 'ROWS':len(rows),
              'OVERLAP':len(overlap), 'VIDEO':video, 'VIDEO_LINK':link(video,'单独打开视频'),
              'CARDS':cards, 'PPTX':link(deck+'.pptx','可编辑 PPTX'),
              'NOTES':link('03_答辩PPT/答辩讲稿.md','逐页讲稿'),
              'INSTRUCTIONS':link('00_提交说明.txt','完整提交说明'),
              'README':link(app+'README.md','运行说明'), 'PROOF_ROWS':proof_rows,
              'BACKEND':facts['backend_tests'], 'LICENSE':link('LICENSE','Apache-2.0 许可'),
              'THIRD_PARTY':link('THIRD_PARTY.md','依赖与来源声明'), 'HASHES':link('SHA256.json','文件完整性清单')}
    for token,value in values.items():
        page = page.replace('@'+token+'@',str(value))
    out = ROOT/'output/评委导览.html'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(page,encoding='utf-8')
    print(out)


if __name__ == '__main__':
    main()
