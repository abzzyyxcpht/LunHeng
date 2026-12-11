"""对最终 Windows 成品进行双评委配置的活动稳定性验收。"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes


def passing(seconds, elapsed, judges, errors, launcher_alive):
    """只有时长、双评委、零失败和启动器存活同时满足才通过。"""
    return elapsed >= seconds and len(set(judges)) == 2 and not errors and launcher_alive


def _memory(process):
    if os.name != 'nt':
        return None
    class Counters(ctypes.Structure):
        _fields_ = [('cb', ctypes.c_ulong), *[(name, ctypes.c_ulong) for name in (
            'PageFaultCount', 'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
            'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
            'PagefileUsage', 'PeakPagefileUsage')]]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    api = ctypes.windll.psapi.GetProcessMemoryInfo
    api.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    api.restype = wintypes.BOOL
    if api(int(process._handle), ctypes.byref(counters), counters.cb):
        return counters.WorkingSetSize
    return None


def hide_process_windows(process_id, attempts=20):
    """Hide only the soak launcher's top-level window so desktop clicks cannot end the run."""
    if os.name != 'nt':
        return False
    user32 = ctypes.windll.user32
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(window, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == process_id and user32.IsWindowVisible(window):
            user32.ShowWindow(window, 0)
            found.append(window)
        return True

    callback = callback_type(visit)
    for _ in range(attempts):
        user32.EnumWindows(callback, 0)
        if found:
            return True
        time.sleep(.25)
    return False


def soak(release, seconds, output):
    release = Path(release).resolve()
    output = Path(output)
    launcher_log = output.with_suffix('.launcher.log')
    launcher_log.parent.mkdir(parents=True, exist_ok=True)
    runtime = release / 'runtime/python.exe'
    launcher = release / '论衡.exe'
    if not runtime.is_file() or not launcher.is_file():
        raise ValueError('稳定性验收需要完整桌面 runtime 和 论衡.exe。')
    started_wall = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()
    errors, cycles, samples, judges = [], 0, [], set()
    ui_smoke_profiles = []
    launcher_exit_code = None
    launcher_exited_after = None
    launcher_window_hidden = False
    with tempfile.TemporaryDirectory(prefix='lunheng-final-soak-') as directory, launcher_log.open(
            'w', encoding='utf-8', errors='replace') as launcher_output:
        work = Path(directory)
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(('PYTHON', 'LUNHENG_', 'CONDA_', 'VIRTUAL_ENV'))
               and not key.upper().endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN'))}
        env.update(LOCALAPPDATA=str(work / 'profiles'), PYTHONDONTWRITEBYTECODE='1',
                   LUNHENG_WORKSWARM_PYTHON=str(runtime))
        process = subprocess.Popen([str(launcher), '--data-dir', str(work / 'profiles/judge-A')],
                                   cwd=work, env=env, stdout=launcher_output,
                                   stderr=subprocess.STDOUT)
        try:
            time.sleep(1)
            if process.poll() is not None:
                raise RuntimeError('最终 EXE 在稳定性验收启动时退出。')
            launcher_window_hidden = hide_process_windows(process.pid)
            tools = Path(__file__).resolve().parent
            for judge in ('评委 A', '评委 B'):
                profile = work / judge.replace(' ', '-')
                profile.mkdir(exist_ok=True)
                ui = subprocess.run([str(runtime), '-B', '-X', 'utf8', str(tools / 'verify_actions.py'),
                                     '--data-dir', str(profile)], cwd=profile, env=env,
                                    capture_output=True, timeout=60)
                if ui.returncode:
                    errors.append({'judge': judge, 'error': '桌面 UI 冒烟失败：' +
                                   ui.stderr.decode('utf-8', 'replace')[-800:]})
                else:
                    ui_smoke_profiles.append(judge)
            while time.monotonic() - started < seconds and not errors:
                exit_code = process.poll()
                if exit_code is not None:
                    launcher_exit_code = exit_code
                    launcher_exited_after = time.monotonic() - started
                    errors.append({'cycle': cycles + 1, 'error': f'桌面启动器提前退出，退出码 {exit_code}',
                                   'elapsed_seconds': launcher_exited_after})
                    break
                judge = '评委 A' if cycles % 2 == 0 else '评委 B'
                judges.add(judge)
                folder = work / judge.replace(' ', '-')
                folder.mkdir(exist_ok=True)
                commands = [
                    [str(runtime), '-B', '-X', 'utf8', str(tools / 'verify_review_examples.py'),
                     str(release), str(folder / 'examples')],
                ]
                if cycles % 10 == 0:
                    real = release / 'source/prototype/data/real_sources/dev/2105-03011'
                    before, after = folder / 'real-before.json', folder / 'real-after.json'
                    commands.extend([
                        [str(runtime), '-B', '-X', 'utf8', '-m', 'prototype.cli', 'check', str(real / 'mutated.zip'),
                         '--audit', str(before), '--no-git', '--force'],
                        [str(runtime), '-B', '-X', 'utf8', '-m', 'prototype.cli', 'recheck', str(real / 'repaired.zip'),
                         '--previous', str(before), '--response', '稳定性复核合成探针。', '--audit', str(after),
                         '--no-git', '--force'],
                        [str(runtime), '-B', '-X', 'utf8', '-m', 'prototype.cli', 'verify', str(after)],
                    ])
                for command in commands:
                    result = subprocess.run(command, cwd=folder, env=env, capture_output=True, timeout=90)
                    expected = (0, 1) if 'check' in command else (0,)
                    if result.returncode not in expected:
                        errors.append({'cycle': cycles + 1, 'judge': judge,
                                       'error': result.stderr.decode('utf-8', 'replace')[-1000:]})
                        break
                receipt = folder / 'examples/桌面流程验收.json'
                if receipt.is_file() and json.loads(receipt.read_text(encoding='utf-8')).get('network_model_calls') != 0:
                    errors.append({'cycle': cycles + 1, 'judge': judge, 'error': '检测到模型调用。'})
                cycles += 1
                samples.append({'cycle': cycles, 'elapsed_seconds': time.monotonic() - started,
                                'launcher_working_set_bytes': _memory(process)})
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
            errors.append({'cycle': cycles + 1, 'error': str(exc)})
        finally:
            launcher_alive = process.poll() is None
            if launcher_alive:
                process.terminate()
                process.wait(timeout=10)
    elapsed = time.monotonic() - started
    result = {
        'schema': 'lunheng.final-soak.v1', 'started_at_utc': started_wall,
        'completed_at_utc': datetime.now(timezone.utc).isoformat(),
        'requested_seconds': seconds, 'elapsed_seconds': elapsed, 'cycles': cycles,
        'judges': sorted(judges), 'ui_smoke_profiles': ui_smoke_profiles,
        'execution_model': 'final EXE alive with its desktop window hidden from accidental clicks; one real native UI smoke per judge; continuous packaged-runtime CLI/backend cycles',
        'errors': errors, 'launcher_alive_at_end': launcher_alive,
        'launcher_window_hidden': launcher_window_hidden,
        'launcher_exit_code_at_end': launcher_exit_code,
        'launcher_exited_after_seconds': launcher_exited_after,
        'launcher_log': str(launcher_log),
        'memory_samples': samples, 'provider_calls': 0,
        'passed': passing(seconds, elapsed, judges, errors, launcher_alive),
    }
    result['meets_competition_30_minutes'] = seconds >= 1800 and result['passed'] and len(ui_smoke_profiles) == 2
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=1800)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error('--seconds 必须为正数')
    result = soak(args.release, args.seconds, args.output)
    print(json.dumps({key: result[key] for key in ('elapsed_seconds', 'cycles', 'judges', 'errors',
                                                  'passed', 'meets_competition_30_minutes')}, ensure_ascii=False))
    raise SystemExit(0 if result['passed'] else 1)
