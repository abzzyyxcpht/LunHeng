"""Exercise an extracted Windows release with an empty profile and no system Python on PATH."""
import argparse
import base64
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

INPUTS = ('examples/XNet_初稿.docx', 'examples/XNet_修订稿.docx', 'prototype/data/latex_showcase.tex',
          'prototype/data/public_papers/2021.naacl-main.365.pdf')


def require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def serve(root, work, environment, port):
    process = subprocess.Popen([str(root / '论衡.exe'), '--no-browser', '--port', str(port)],
                               cwd=work, env=environment, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        with ThreadPoolExecutor(max_workers=1) as reader:
            try:
                line = reader.submit(process.stdout.readline).result(timeout=30)
            except TimeoutError:
                process.kill()
                raise
        url = line.decode('utf-8').strip()
        require(url.startswith('http://127.0.0.1:'), 'Launcher did not publish a local URL')
        yield url
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)
        process.stdout.close()


def api(url, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    request = urllib.request.Request(url + path, data=data, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=50) as response:
        return json.load(response)


def finish(url, request):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        job = api(url, '/api/jobs/' + request['job_id'])
        if job['state'] == 'completed':
            return job['result']
        require(job['state'] in ('queued', 'running'), 'The native workflow job failed: ' + str(job.get('error')))
        time.sleep(.15)
    raise TimeoutError('Native workflow job timed out')


def verify(release):
    with tempfile.TemporaryDirectory(prefix='论衡 成品验收 ') as directory:
        work = Path(directory)
        root = work / '中文 解压目录'
        root.mkdir()
        shutil.copyfile(release / '论衡.exe', root / '论衡.exe')
        for name in ('runtime', 'source'):
            shutil.copytree(release / name, root / name)
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(('LUNHENG_', 'PYTHON', 'VIRTUAL_ENV', 'CONDA_'))
               and not key.endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN'))}
        env.update(LOCALAPPDATA=str(work / '空白用户'), PATH=str(Path(os.environ['SystemRoot']) / 'System32'))
        python = root / 'runtime' / 'python.exe'
        subprocess.run([str(python), '-B', '-X', 'utf8', '-c',
                        'from prototype.model_adapter import Anthropic, DefaultHttpxClient; assert Anthropic and DefaultHttpxClient'],
                       cwd=work, env=env, check=True, timeout=45)
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            with serve(root, work, env, port) as url:
                require(int(url.rsplit(':', 1)[-1]) != port, 'Occupied port fallback failed')
                require(api(url, '/api/health')['ok'], 'Portable health check failed')
                require(api(url, '/api/model-status')['configured'] is False, 'User profile is not isolated')
                status = api(url, '/api/workflow/status')
                require(status['available'] and status['integration'] == 'portable-native-swarmflow', 'Wrong engine')
                imports = []
                for name in INPUTS:
                    file = root / 'source' / name
                    body = {'filename': file.name, 'content_base64': base64.b64encode(file.read_bytes()).decode()}
                    imports.append(api(url, '/api/import', body))
                first, revised, latex, pdf = imports
                require(pdf['provenance']['page_count'] == 12 and latex['provenance']['table_count'] == 2,
                        'PDF/LaTeX sample mismatch')
                review = api(url, '/api/review', first['document'])
                require(review['summary']['confirmed'] == 1, 'Expected one Word discrepancy')
                sid = api(url, '/api/sessions', {'review': review, 'provenance': first['provenance']})['id']
                started = finish(url, api(url, '/api/workflow/start',
                                          {'input': first['document'], 'provenance': first['provenance']}))
                require(started['status'] == 'awaiting_author', 'Native engine did not pause')
        with serve(root, work, env, 0) as url:
            require(api(url, '/api/sessions/' + sid)['review'] == review, 'Saved session changed on restart')
            restored = api(url, '/api/workflows/' + started['run_id'])
            require(restored['status'] == 'awaiting_author', 'Pending author task was not restored')
            answer = {'run_id': restored['run_id'], 'correlation_id': restored['pending']['correlation_id'],
                      'response': '已修改正文。', 'input': revised['document'], 'provenance': revised['provenance']}
            done = finish(url, api(url, '/api/workflow/respond', answer))
            require(done['status'] == 'completed' and done['review']['summary']['resolved'] == 1, 'Revision did not close issue')
            audit = work / '作者 审计包.json'
            audit.write_text(json.dumps(api(url, '/api/sessions/' + sid + '/audit'), ensure_ascii=False), encoding='utf-8')
            subprocess.run([str(python), '-B', '-X', 'utf8', '-m', 'prototype.cli', 'verify', str(audit)],
                           cwd=work, env=env, check=True, timeout=30, stdout=subprocess.DEVNULL)
        db = work / '空白用户' / 'LunHeng' / 'workbench' / 'sessions.sqlite3'
        require(db.is_file(), 'Session database was not created in the selected user profile')
        return {'verified': True, 'platform': 'Windows x64', 'actual_launcher': '论衡.exe',
                'exe_sha256': hashlib.sha256((root / '论衡.exe').read_bytes()).hexdigest(),
                'source_quickstart_sha256': hashlib.sha256((root / 'source/quickstart.py').read_bytes()).hexdigest(),
                'runtime_lock_sha256': hashlib.sha256((root / 'source/tools/windows_portable/runtime-lock.json').read_bytes()).hexdigest(),
                'verified_inputs': ['source/' + name for name in INPUTS], 'swarmflow': status,
                'start_status': started['status'], 'resumed_after_exe_restart': True, 'final_status': done['status'],
                'events': len(done['events']), 'initial': review['summary'], 'revised': done['review']['summary'],
                'model_calls': 0, 'cli_audit_verified': True, 'occupied_port_fallback': True,
                'no_system_python_on_path': True, 'bundled_model_sdk_imported': True, 'isolated_user_profile': True,
                'unpacked_bytes': sum(p.stat().st_size for p in root.rglob('*') if p.is_file()),
                'default_data_dir': '%LOCALAPPDATA%/LunHeng/workbench', 'source_dir_used': 'source'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path, help='Directory containing 论衡.exe, source, and runtime')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    result = json.dumps(verify(args.release.resolve()), ensure_ascii=False, indent=2) + '\n'
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(result, encoding='utf-8')
    print(result)
