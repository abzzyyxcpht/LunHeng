"""Create a small standalone submission from validated DEMO artifacts."""
import hashlib,io,json,re,shutil,zipfile
from datetime import datetime,timezone
from pathlib import Path
from release_helpers import (ARTIFACTS, baseline_status, resolve_artifact,
                             validate_material_binding, validate_release_tool_binding,
                             validate_runtime_binding, write_delivery_layout, write_verified_archive)
ROOT=Path(__file__).resolve().parents[1]
NAME='【openJiuwen创新大赛创意作品】不爱吃冻梨队.zip'
TOOLS=['cleanup_release.ps1','tests/test_cleanup_release.py','tests/test_release_package.py','tests/test_quickstart.py','release_helpers.py','configure_model.ps1','create_narration.ps1','check_environment.py','validate_release.py','verify_v4_ui.py','verify_v5_ui.py','verify_counterevidence_ui.py','verify_demo_ui.py','verify_panel_ui.py','verify_workbench_ui.py','build_defense_ppt.py','render_defense_ppt.py','render_release_previews.py','build_technical_report.py','build_judge_guide.py','validate_demo_materials.py','record_demo.py','finalize_evidence.py','build_demo_package.py','verify_demo_package.py','evaluate_revision.py','evaluate_end_to_end.py','e2e_harness.py','serve_mcp.py']
EDITABLE=['official_template.pptx','demo_report_template.md','submission_fields.json','DEMO提交字段.txt','demo_scenes.json','research_sources_v5.md']
IGNORE={'__pycache__','.local','.venv','.deps','.workswarm-venv','user_handoff_source.zip'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def keep(p):return not any(s in IGNORE for s in p.parts) and p.suffix not in ('.log','.pyc','.tmp','.sqlite3','.key','.zip')
def scan(name,data):
    if re.search(rb'sk-(?:cp-)?[A-Za-z0-9_-]{32,}',data):raise ValueError('Credential-like string in '+name)
    if name.endswith(('.pptx','.docx','.xlsx')):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.endswith(('.xml','.rels')):scan(name+'!'+n,z.read(n))
def main():
    facts=read(ROOT/'evidence/release/material_facts.json')
    material=validate_material_binding(ROOT)
    validate_release_tool_binding(ROOT)
    baseline=baseline_status(ROOT)
    validate_runtime_binding(ROOT, facts)
    stage=ROOT/'build'/('package_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'))
    stage.mkdir(parents=True,exist_ok=False)
    def copy(source,destination):
        destination=stage/destination;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,destination)
    prefix=Path('01_可运行DEMO')
    for folder in ['prototype','config','docs','examples','assets']:
        for p in sorted((ROOT/folder).rglob('*')):
            if folder=='assets' and p.is_file() and p.parent.name=='ui' and p.name not in {'demo_task.png','demo_report.png','counterevidence_detail.png','panel_review.png','workbench_start.png','workbench_reviewed.png','workbench_revised.png'}:continue
            if p.is_file() and keep(p.relative_to(ROOT)):copy(p,prefix/p.relative_to(ROOT))
    for p in sorted((ROOT/'evidence').rglob('*')):
        if p.is_file() and keep(p.relative_to(ROOT)) and p.name not in ('package_validation.json','final_package_validation.json','cleanup_report.json','post_cleanup_validation.json'):
            copy(p,prefix/p.relative_to(ROOT))
    for n in ['README.md','LICENSE','THIRD_PARTY.md','.env.example','start.ps1','setup.ps1','quickstart.py','requirements.txt','requirements-dev.txt','requirements-materials.txt','requirements-workswarm.txt']:
        copy(ROOT/n,prefix/n)
    for n in ['LICENSE','THIRD_PARTY.md','.env.example']:
        copy(ROOT/n,Path(n))
    # The packaged README quotes the currently verified counts. The placeholders
    # are replaced in the staged copy only; the workspace source keeps them.
    readme=(ROOT/'README.md').read_text(encoding='utf-8')
    for key,value in facts.items():
        if isinstance(value,(str,int,float)):readme=readme.replace('{{'+key+'}}',str(value))
    if '{{' in readme:raise ValueError('Unresolved README placeholders: '+readme[readme.find('{{'):readme.find('{{')+60])
    (stage/prefix/'README.md').write_text(readme,encoding='utf-8')
    for n in TOOLS:copy(ROOT/'tools'/n,prefix/'tools'/n)
    for n in EDITABLE:copy(ROOT/'submission_source'/n,prefix/'submission_source'/n)
    for source_name,destination in ARTIFACTS.items():
        source=resolve_artifact(ROOT,source_name)
        if source.is_dir():
            for p in sorted(source.rglob('*')):
                if p.is_file() and keep(p.relative_to(source)):copy(p,Path(destination)/p.relative_to(source))
        else:copy(source,Path(destination))
    write_delivery_layout(stage/prefix)
    assert baseline_status(stage/prefix)['scope']=='inherited_record_only'
    validate_material_binding(stage/prefix)
    validate_release_tool_binding(stage/prefix)
    validate_runtime_binding(stage/prefix, facts)
    manifest={}
    for p in sorted(stage.rglob('*')):
        if p.is_file():scan(p.name,p.read_bytes());manifest[p.relative_to(stage).as_posix()]=sha(p)
    (stage/'SHA256.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    target=ROOT/NAME
    write_verified_archive(stage, target, manifest)
    result={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'archive':NAME,'sha256':sha(target),'bytes':target.stat().st_size,'files':len(manifest)+1,'zip_crc_and_manifest_verified':True,'credential_pattern_scan_passed':True,'no_runtime_env_database_or_keys':True,'material_facts':facts,'material_facts_sha256':sha(ROOT/'evidence/release/material_facts.json'),'material_validation_sha256':sha(ROOT/'evidence/release/materials_validation.json'),'visual_validation_sha256':sha(ROOT/'evidence/release/materials_visual_validation.json'),'submitted_v5_baseline':baseline}
    result['release_tool_validation_sha256']=sha(ROOT/'evidence/release/release_tool_validation.json')
    (ROOT/'evidence/release/package_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['archive','sha256','bytes','files']},ensure_ascii=False))
if __name__=='__main__':main()
