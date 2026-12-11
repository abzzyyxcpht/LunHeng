"""Exercise all four shipped example pairs and replay the Word audit with the bundled CLI."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time


def verify(app, output):
    output.mkdir(parents=True,exist_ok=True)
    command=[str(app/'runtime/python.exe'),'-B','-X','utf8','-m']
    source=app/'source'
    data=source/'prototype/data'
    cases=[
        ('Word',source/'examples/XNet_初稿.docx',source/'examples/XNet_修订稿.docx',None,1),
        ('LaTeX',data/'latex_showcase.tex',data/'latex_showcase_revised.tex',None,4),
        ('Markdown + CSV',data/'v4_showcase_manuscript.md',data/'v4_showcase_corrected.md',data/'v4_predictions.csv',1),
        ('初赛结构化 JSON',data/'sample.json',data/'sample_revision.json',None,3),
    ]
    results={}
    artifacts={}
    with tempfile.TemporaryDirectory(prefix='lunheng-demo-examples-') as temp:
        def dispatch(op,**args):
            request=dict(op=op,data_dir=temp,**args)
            run=subprocess.run(command+['prototype.desktop_bridge'],input=json.dumps(request,ensure_ascii=False).encode(),
                               capture_output=True,check=True,timeout=120)
            response=json.loads(run.stdout)
            if not response['ok']:
                raise ValueError(response['error'])
            return response['result']
        def export(session,kind,filename):
            target=output/filename
            for attempt in range(3):
                result=dispatch('export',id=session['id'],format=kind,path=str(target),overwrite=True)
                path=Path(result.get('path',target))
                try:
                    data=path.read_bytes()
                except FileNotFoundError:
                    if attempt==2:
                        raise ValueError('导出的文件在读取前消失：'+str(path)) from None
                    time.sleep(.2)
                    continue
                if not data:
                    raise ValueError('导出的文件为空：'+str(path))
                artifacts[filename]=data
                return path
        for name,draft,revision,csv,confirmed in cases:
            initial=dispatch('check',path=str(draft),**({'csv':str(csv)} if csv else {}))
            if initial['summary']['confirmed']!=confirmed:
                raise ValueError('Unexpected initial review for '+name)
            if name=='Word':
                export(initial,'json','初稿审计.json')
            revised=dispatch('recheck',id=initial['id'],path=str(revision),response='依据配套实验记录校对稿件。')
            results[name]={'initial':initial['summary'],'revised':revised['summary']}
            if revised['versions']!=2 or revised['summary']['confirmed'] or revised['summary']['resolved']!=confirmed:
                raise ValueError('Unexpected revised review for '+name)
            if name=='Word':
                revised_audit=export(revised,'json','复核审计.json')
                export(revised,'html','Word作者报告.html')
                replay=Path(temp)/'replay.html'
                subprocess.run(command+['prototype.cli','verify',str(revised_audit)],check=True,capture_output=True)
                subprocess.run(command+['prototype.cli','report',str(revised_audit),'--html',str(replay)],check=True,capture_output=True)
                if replay.read_bytes()!=artifacts['Word作者报告.html']:
                    raise ValueError('Replayed author report differs')
    receipt={'checked_at':datetime.now(timezone.utc).isoformat(),'example_cases':results,'cli_report_byte_exact':True,
             'network_model_calls':0,'artifacts':{n:hashlib.sha256(artifacts[n]).hexdigest()
             for n in ('初稿审计.json','复核审计.json','Word作者报告.html')}}
    (output/'桌面流程验收.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    verify(args.app.resolve(),args.output.resolve())

