"""Test delivered source in a new extraction with separate verified runtimes."""
import argparse,hashlib,json,os,re,stat,subprocess,sys,zipfile
from datetime import datetime,timezone
from html.parser import HTMLParser
from pathlib import Path,PurePosixPath
from urllib.parse import unquote,urlsplit
from release_helpers import (RELEASE_TOOL_SUITES, baseline_status, resolve_artifact,
                             validate_material_binding, validate_release_tool_binding,
                             validate_runtime_binding)
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))

def run_release_tool_tests(run, record):
    """Recheck each packaged tool suite and compare its measured count to evidence."""
    counts={}
    for key,pattern in RELEASE_TOOL_SUITES.items():
        log=run(['-m','unittest','discover','-s','tools/tests','-p',pattern,'-q'],key.removesuffix('_tests'))
        match=re.search(r'Ran (\d+) tests?',log)
        count=int(match.group(1)) if match else 0
        if count<=0 or count!=record[key] or 'skipped=' in log:
            raise ValueError('Extracted '+key+' count or skipped tests differ from current validation')
        counts[key]=count
    return counts


def validate_guide_links(stage):
    class Links(HTMLParser):
        def __init__(self):super().__init__();self.values=[]
        def handle_starttag(self,tag,attrs):
            self.values.extend(value for key,value in attrs if key in ('href','src','poster') and value)
    guide=stage/'00_评委导览.html';parser=Links();parser.feed(guide.read_text(encoding='utf-8-sig'))
    checked=[]
    for value in parser.values:
        if value.startswith('#'):continue
        url=urlsplit(value)
        if url.scheme in ('http','https'):continue
        path=unquote(url.path);relative=PurePosixPath(path)
        if url.scheme or url.netloc or relative.is_absolute() or '\\' in path or ':' in path:
            raise ValueError('Unsafe local guide URL: '+value)
        target=guide.parent.joinpath(*relative.parts).resolve()
        if not target.is_relative_to(stage.resolve()) or not target.is_file():
            raise ValueError('Missing or escaping local guide link: '+value)
        checked.append(target.relative_to(stage.resolve()).as_posix())
    if not checked:raise ValueError('Guide has no local deliverable links')
    return {'local_links_checked':len(checked),'unique_local_targets':len(set(checked))}
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--app-python',type=Path,required=True);parser.add_argument('--workswarm-python',type=Path,required=True);parser.add_argument('--rebuild-materials',action='store_true',help='Also rebuild PPTX/PDF/report using the installed optional material dependencies and PowerPoint.');parser.add_argument('--materials-python',type=Path,help='Separate optional material environment; used only by the five material rebuilding scripts. Defaults to --app-python.');args=parser.parse_args()
    record=read(ROOT/'evidence/release/package_validation.json');archive=ROOT/record['archive'];assert sha(archive)==record['sha256']
    stage=ROOT/'build'/('verify_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'));stage.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        manifest=json.loads(z.read('SHA256.json'));assert len(z.namelist())==len(set(z.namelist()));assert set(z.namelist())==set(manifest)|{'SHA256.json'}
        for item in z.infolist():
            p=PurePosixPath(item.filename)
            assert not p.is_absolute() and '..' not in p.parts and '\\' not in item.filename and ':' not in item.filename
            assert not stat.S_ISLNK(item.external_attr>>16)
            target=stage.joinpath(*p.parts);assert target.resolve().is_relative_to(stage.resolve())
            raw=z.read(item.filename)
            if item.filename!='SHA256.json':assert hashlib.sha256(raw).hexdigest()==manifest[item.filename],item.filename
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    source=stage/'01_可运行DEMO';env=os.environ.copy();env['PYTHONDONTWRITEBYTECODE']='1';env['LUNHENG_WORKSWARM_PYTHON']=str(args.workswarm_python.resolve());env.pop('PYTHONPATH',None);env.pop('LUNHENG_API_KEY',None)
    for name in ['LICENSE','THIRD_PARTY.md','.env.example']:
        assert (stage/name).is_file() and (source/name).is_file(),name
    assert (stage/'00_评委导览.html').is_file()
    # The delivered README and submission notes promise a Python-only quick entry.
    assert (source/'quickstart.py').is_file(),'quickstart.py missing from the delivered source'
    guide_links=validate_guide_links(stage)
    assert (stage/'02_演示视频与运行证据/DEMO_多角色评审团真实运行记录.json').is_file()
    assert not (source/'output').exists(),'Delivered media must not be duplicated inside source/output'
    assert sha(source/'evidence/release/material_facts.json')==record['material_facts_sha256']
    assert read(source/'evidence/release/material_facts.json')==record['material_facts']
    assert sha(source/'evidence/release/materials_validation.json')==record['material_validation_sha256']
    assert sha(source/'evidence/release/materials_visual_validation.json')==record['visual_validation_sha256']
    assert sha(source/'evidence/release/release_tool_validation.json')==record['release_tool_validation_sha256']
    tool_record=validate_release_tool_binding(source)
    validate_material_binding(source)
    validate_runtime_binding(source, record['material_facts'])
    inherited_baseline=baseline_status(source)
    assert inherited_baseline['scope']=='inherited_record_only' and inherited_baseline['verified_files']==0
    def run(arguments,name,python=None):
        interpreter=(python or args.app_python).resolve()
        result=subprocess.run([str(interpreter),'-B','-X','utf8',*arguments],cwd=source,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=360)
        log=result.stdout+result.stderr;(stage/(name+'.log')).write_text(log,encoding='utf-8')
        if result.returncode:print(log[-6000:]);raise RuntimeError(name+' failed')
        return log
    log=run(['-m','unittest','discover','-s','prototype/tests','-p','test_*.py','-q'],'backend')
    count=int(re.search(r'Ran (\d+) tests?',log).group(1));assert 'skipped=' not in log and count==record['material_facts']['backend_tests']
    tool_counts=run_release_tool_tests(run,tool_record)
    ui=[]
    for script,resultfile in [('verify_v4_ui.py','ui_validation.json'),('verify_v5_ui.py','revision_ui_validation.json'),('verify_counterevidence_ui.py','counterevidence_ui_validation.json'),('verify_demo_ui.py','demo_ui_validation.json'),('verify_panel_ui.py','panel_ui_validation.json'),('verify_workbench_ui.py','workbench_ui_validation.json')]:
        run(['tools/'+script],script[:-3]);report=read(source/'evidence'/resultfile)
        assert report['provider_calls']==0 and not report['browser_errors'];ui.append({'script':script,'checks':report['checks_passed'],'provider_calls':0})
    assert sum(x['checks'] for x in ui)==record['material_facts']['ui_checks']
    baseline=baseline_status(ROOT)
    video=read(source/'evidence/release/demo_recording.json');video_path=resolve_artifact(source,video['video'])
    assert sha(video_path)==video['video_sha256'] and 0<video['seconds']<180
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,codec_name,width,height','-of','json',str(video_path)],text=True))
    subprocess.run(['ffmpeg','-v','error','-i',str(video_path),'-f','null','-'],check=True,capture_output=True)
    guide_code="""import json,sys
from pathlib import Path
sys.path.insert(0,'tools')
from playwright.sync_api import sync_playwright
from verify_v4_ui import launch
with sync_playwright() as p:
    browser=launch(p)
    try:
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda error: errors.append(str(error)))
        page.goto((Path.cwd().parent/'00_评委导览.html').as_uri())
        page.wait_for_function("document.querySelector('video') && document.querySelector('video').readyState >= 1",timeout=30000)
        page.locator('video').evaluate('v=>v.muted=true')
        page.locator('#guide-play').click()
        page.wait_for_function("document.querySelector('video').currentTime>0.15",timeout=30000)
        assert page.locator('video').is_visible() and page.locator('#guide-play').is_hidden()
        page.locator('video').evaluate('v=>v.pause()')
        metadata=page.locator('video').evaluate('(v)=>({duration:v.duration,width:v.videoWidth,height:v.videoHeight,error:v.error&&v.error.message,playback_verified:v.currentTime>0.15})')
        assert not errors and not metadata['error'],(errors,metadata)
        assert 0<metadata['duration']<180 and metadata['width']>0 and metadata['height']>0,metadata
        print(json.dumps(metadata))
    finally:
        browser.close()
"""
    guide_video=json.loads(run(['-c',guide_code],'guide_browser_video').strip().splitlines()[-1])
    run(['tools/finalize_evidence.py'],'finalize_extracted_evidence')
    regenerated=read(source/'evidence/release/material_facts.json')
    assert regenerated['submitted_v5_baseline']['scope']=='inherited_record_only'
    assert regenerated['submitted_v5_files_unchanged']==0
    rebuilt=[]
    materials_python=(args.materials_python or args.app_python).resolve()
    if args.rebuild_materials:
        for script in ['build_defense_ppt.py','render_defense_ppt.py','build_technical_report.py','build_judge_guide.py','validate_demo_materials.py']:
            run(['tools/'+script],'rebuild_'+script[:-3],python=materials_python);rebuilt.append(script)
    result={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'passed':True,'archive':record['archive'],'sha256':record['sha256'],'bytes':record['bytes'],'files':record['files'],'zip_manifest_crc_verified':True,'credential_pattern_scan_passed':record['credential_pattern_scan_passed'],'extracted_backend_tests':count,**tool_counts,'extracted_release_tool_bindings_passed':True,'extracted_browser_checks':ui,'extracted_ui_total':sum(x['checks'] for x in ui),'new_provider_calls':0,'submitted_v5_files_unchanged':baseline['verified_files'],'submitted_v5_baseline':baseline,'extracted_submitted_v5_baseline':inherited_baseline,'extracted_material_bindings_passed':True,'extracted_evidence_rebuild_passed':True,'extracted_material_rebuild_scripts':rebuilt,'guide_links':guide_links,'guide_video_metadata':guide_video,'video_full_decode_passed':True,'video_probe':probe,'environment_boundary':'A newly extracted source copy tested using separately installed pinned application and WorkSwarm runtimes. Optional material rebuilding also needs material dependencies and PowerPoint. Dependency binaries are not bundled; this is not an offline first-install claim.'}
    result['material_rebuild_environment']={'requested':args.rebuild_materials,'python':str(materials_python) if args.rebuild_materials else None,'scope':'Used only for the five optional material scripts; application tests and extracted evidence finalization use --app-python.'}
    (ROOT/'evidence/release/final_package_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
