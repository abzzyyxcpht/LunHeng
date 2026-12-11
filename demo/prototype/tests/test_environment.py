"""Environment and Windows entry-point regressions; no installs/provider calls."""
import contextlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
POWERSHELL = shutil.which('powershell') or shutil.which('pwsh')


class EnvironmentCheckTests(unittest.TestCase):
    def check(self, versions, *arguments, runtime=None):
        def version(name):
            if name not in versions:
                raise importlib.metadata.PackageNotFoundError(name)
            return versions[name]

        output = io.StringIO()
        with patch.object(sys, 'argv', ['check_environment.py', *arguments]), \
                patch('importlib.metadata.version', side_effect=version), \
                patch('prototype.jiuwen_swarm.runtime_status', return_value=(
                    runtime if runtime is not None else {'available': False, 'model_calls': 0})), \
                contextlib.redirect_stdout(output):
            try:
                runpy.run_path(str(ROOT / 'tools/check_environment.py'), run_name='__main__')
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(output.getvalue())

    def versions(self):
        return dict(line.split('==', 1) for line in
                    (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines()
                    if '==' in line and not line.startswith('#'))

    def test_missing_application_dependencies_fail_even_when_worker_is_available(self):
        code, report = self.check({}, '--require-workswarm', runtime={'available': True})
        self.assertEqual(code, 1)
        self.assertIn('setup.ps1', json.dumps(report))

    def test_wrong_application_core_version_is_rejected(self):
        versions = self.versions()
        versions['openjiuwen'] = '0.1.19'  # WorkSwarm Core belongs in another venv.
        code, _ = self.check(versions)
        self.assertEqual(code, 1)

    def test_unsupported_python_is_rejected(self):
        with patch.object(sys, 'version_info', (3, 14, 0)):
            code, _ = self.check(self.versions())
        self.assertEqual(code, 1)

    def test_unlaunchable_worker_produces_json_diagnostics(self):
        with tempfile.TemporaryDirectory() as folder:
            interpreter = Path(folder) / 'broken-python.exe'
            interpreter.touch()
            env = {**os.environ, 'LUNHENG_WORKSWARM_PYTHON': str(interpreter)}
            result = subprocess.run(
                [sys.executable, '-B', '-X', 'utf8', str(ROOT / 'tools/check_environment.py'),
                 '--require-workswarm'], env=env, cwd=folder, capture_output=True,
                text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stdout.strip(), result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report['workswarm']['available'])
        self.assertIn('Cannot launch worker', report['workswarm']['reason'])
        self.assertNotIn('Traceback', result.stderr)

    def test_optional_worker_absence_does_not_fail_installed_application(self):
        code, report = self.check(self.versions())
        self.assertEqual(code, 0)
        self.assertFalse(report['workswarm']['available'])
        self.assertEqual(report['provider_calls'], 0)

    def test_required_worker_absence_is_a_failure(self):
        code, _ = self.check(self.versions(), '--require-workswarm')
        self.assertEqual(code, 1)

    def test_report_identifies_selected_interpreters_and_repair_command(self):
        with patch.dict(os.environ, {'LUNHENG_WORKSWARM_PYTHON': str(ROOT / 'missing-python.exe')}):
            code, report = self.check(self.versions(), '--require-workswarm')
        self.assertEqual(code, 1)
        self.assertIn('application_python', report)
        self.assertEqual(Path(report['application_python']), Path(sys.executable))
        self.assertEqual(Path(report['workswarm_python']), ROOT / 'missing-python.exe')
        self.assertIn('LUNHENG_WORKSWARM_PYTHON', json.dumps(report))
        self.assertIn('setup.ps1', json.dumps(report))

    def test_application_only_check_does_not_probe_worker(self):
        with patch('prototype.jiuwen_swarm.runtime_status', side_effect=AssertionError('worker probed')):
            # Separate invocation: the helper intentionally stubs the probe.
            output = io.StringIO()
            with patch.object(sys, 'argv', ['check_environment.py', '--skip-workswarm']), \
                    patch('importlib.metadata.version', side_effect=self.versions().__getitem__), \
                    contextlib.redirect_stdout(output):
                with self.assertRaises(SystemExit) as caught:
                    runpy.run_path(str(ROOT / 'tools/check_environment.py'), run_name='__main__')
            self.assertEqual(caught.exception.code, 0)
            self.assertFalse(json.loads(output.getvalue())['workswarm']['checked'])


class WorkerEntrypointTests(unittest.TestCase):
    def test_script_path_works_outside_demo_without_pythonpath(self):
        env = dict(os.environ)
        env.pop('PYTHONPATH', None)
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, '-B', '-X', 'utf8', str(ROOT / 'prototype/swarm_worker.py'),
                 '--storage-root', folder], input='{"operation":"list"}',
                cwd=folder, env=env, text=True, encoding='utf-8', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'ok': True, 'result': []})


@unittest.skipUnless(os.name == 'nt' and POWERSHELL, 'Windows PowerShell entry points')
class PowerShellEntrypointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bootstrap_temp = tempfile.TemporaryDirectory(prefix='lunheng-bootstrap-')
        cls.addClassCleanup(cls.bootstrap_temp.cleanup)
        cls.bootstrap = Path(cls.bootstrap_temp.name)
        subprocess.run([sys.executable, '-B', '-m', 'venv', '--without-pip', str(cls.bootstrap)],
                       check=True, capture_output=True, timeout=30)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lunheng-entry-')
        self.addCleanup(self.temp.cleanup)
        # Exercise spaces, Chinese text and brackets in an extraction path.
        self.root = Path(self.temp.name) / '评委 解压 [demo]'
        self.root.mkdir()
        for name in ('setup.ps1', 'start.ps1'):
            shutil.copyfile(ROOT / name, self.root / name)
        (self.root / 'tools').mkdir()
        (self.root / 'prototype').mkdir()
        (self.root / 'tools/check_environment.py').write_text(
            "import os, sys\nprint('CHECKED_APPLICATION')\nsys.exit(int(os.environ.get('CHECK_EXIT', '0')))\n",
            encoding='utf-8')
        (self.root / 'prototype/server.py').write_text(
            "import os, sys\nprint('SERVER_STARTED')\nprint(' '.join(sys.argv[1:]))\n"
            "sys.exit(int(os.environ.get('SERVER_EXIT', '0')))\n", encoding='utf-8')
        # A fake pip prevents every dependency installation, including on failure paths.
        (self.root / 'pip.py').write_text("print('PIP_CALLED')\n", encoding='utf-8')
        self.env = dict(os.environ)
        self.env.pop('PYTHONPATH', None)
        self.env.pop('LUNHENG_WORKSWARM_PYTHON', None)
        self.env['PYTHONDONTWRITEBYTECODE'] = '1'
        self.env['PYTHONIOENCODING'] = 'utf-8'
        self.env['PATH'] = str(self.bootstrap / 'Scripts') + os.pathsep + self.env['PATH']

    def make_app(self):
        scripts = self.root / '.venv/Scripts'
        scripts.mkdir(parents=True)
        shutil.copyfile(self.bootstrap / 'Scripts/python.exe', scripts / 'python.exe')
        shutil.copyfile(self.bootstrap / 'pyvenv.cfg', scripts.parent / 'pyvenv.cfg')

    def run_script(self, name, *arguments):
        return subprocess.run(
            [POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
             '-File', str(self.root / name), *arguments], cwd=self.temp.name, env=self.env,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)

    def test_start_propagates_server_failure(self):
        self.make_app()
        self.env['SERVER_EXIT'] = '23'
        result = self.run_script('start.ps1', '-RulesOnly')
        self.assertEqual(result.returncode, 23, result.stdout + result.stderr)

    def test_default_start_requires_application_installation(self):
        result = self.run_script('start.ps1')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('setup.ps1', result.stdout + result.stderr)
        self.assertNotIn('SERVER_STARTED', result.stdout)

    def test_rules_only_still_runs_without_installed_dependencies(self):
        result = self.run_script('start.ps1', '-RulesOnly', '-Port', '8891')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--engine offline-rules', result.stdout)
        self.assertIn('--port 8891', result.stdout)

    def test_default_start_stops_when_application_check_fails(self):
        self.make_app()
        self.env['CHECK_EXIT'] = '1'
        result = self.run_script('start.ps1')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('SERVER_STARTED', result.stdout)

    def test_app_only_setup_checks_application_before_claiming_success(self):
        self.make_app()
        self.env['CHECK_EXIT'] = '1'
        result = self.run_script('setup.ps1', '-AppOnly')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('CHECKED_APPLICATION', result.stdout)
        self.assertNotIn('Installation complete', result.stdout)

    def test_setup_stops_after_failed_partial_venv_creation(self):
        (self.root / 'venv.py').write_text(
            "import pathlib, shutil, sys\n"
            "target = pathlib.Path(sys.argv[1]); (target / 'Scripts').mkdir(parents=True)\n"
            "shutil.copyfile(sys.executable, target / 'Scripts/python.exe')\n"
            "shutil.copyfile(pathlib.Path(sys.prefix) / 'pyvenv.cfg', target / 'pyvenv.cfg')\n"
            "sys.exit(19)\n", encoding='utf-8')
        result = self.run_script('setup.ps1', '-AppOnly')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn('PIP_CALLED', result.stdout)

    def use_launcher_only(self):
        launchers = Path(self.temp.name) / 'launchers'
        launchers.mkdir()
        # Minimal py launcher fixture, used only for the version/executable probe.
        (launchers / 'py.cmd').write_text(
            '@echo off\r\n"' + str(self.bootstrap / 'Scripts/python.exe') +
            '" %2 %3 %4 %5 %6 %7 %8 %9\r\n', encoding='utf-8')
        self.env['PATH'] = str(launchers) + os.pathsep + str(Path(os.environ['SystemRoot']) / 'System32')

    def test_setup_discovers_python_launcher_without_python_on_path(self):
        self.make_app()
        self.use_launcher_only()
        result = self.run_script('setup.ps1', '-AppOnly')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Installation complete', result.stdout)

    def test_setup_accepts_explicit_interpreter_in_unicode_path_without_path_python(self):
        self.make_app()
        self.env['PATH'] = str(Path(os.environ['SystemRoot']) / 'System32')
        result = self.run_script('setup.ps1', '-AppOnly', '-Python', str(self.root / '.venv/Scripts/python.exe'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Installation complete', result.stdout)

    def test_rules_only_uses_launcher_when_python_is_not_on_path(self):
        self.use_launcher_only()
        result = self.run_script('start.ps1', '-RulesOnly')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('--engine offline-rules', result.stdout)


if __name__ == '__main__':
    unittest.main()
