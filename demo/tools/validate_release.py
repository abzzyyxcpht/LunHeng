"""Offline backend acceptance with current source hashes and honest test counts."""
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    evidence=ROOT/'evidence';evidence.mkdir(exist_ok=True)
    result=subprocess.run([sys.executable,'-B','-X','utf8','-m','unittest','discover','-s','prototype/tests','-p','test_*.py','-v'],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=360)
    log=result.stdout+result.stderr
    (evidence/'all_tests.log').write_text(log,encoding='utf-8')
    match=re.search(r'Ran (\d+) tests?',log);count=int(match.group(1)) if match else 0
    record={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'all_checks_passed':result.returncode==0 and count>0 and 'skipped=' not in log,'test_count':count,'exit_code':result.returncode,'python':sys.version,'source_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'prototype').rglob('*')) if p.is_file() and p.suffix in ['.py','.js','.css','.html']},'scope':'DEMO current source engineering acceptance including real isolated SwarmFlow tests; no scientific quality or real user outcome is inferred.'}
    (evidence/'runtime_validation.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    (evidence/'release').mkdir(exist_ok=True)
    (evidence/'release/backend_validation.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:record[k] for k in ['all_checks_passed','test_count','exit_code']}))
    if not record['all_checks_passed']:
        print(log[-6500:]);raise SystemExit(1)

if __name__=='__main__':main()
