"""User-local credentials. Nothing from this module belongs in audit artifacts."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess


class KeyStoreError(RuntimeError):
    """An intentionally non-diagnostic public credential error."""


def _key_path():
    local_app_data = os.environ.get('LOCALAPPDATA')
    if os.name != 'nt' or not local_app_data:
        return None
    return Path(local_app_data) / 'LunHeng' / 'minimax-v2.key'


def key_is_configured():
    """Report presence only; status checks must not decrypt a credential."""
    if os.environ.get('LUNHENG_API_KEY', '').strip():
        return True
    path = _key_path()
    try:
        return bool(path and path.is_file() and path.stat().st_size > 0)
    except OSError:
        return False


def _read_dpapi_key(path):
    # The path is passed via the child environment, never interpolated into code.
    # Console output is captured privately; no subprocess diagnostics are exposed.
    script = r"""$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$encrypted = [IO.File]::ReadAllText($env:LUNHENG_KEY_FILE).Trim()
$secure = ConvertTo-SecureString -String $encrypted
$pointer = [IntPtr]::Zero
try {
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    [Console]::Write([Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer))
} finally {
    if ($pointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
    $secure.Dispose()
}
"""
    executable = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) /
                     'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe')
    environment = os.environ.copy()
    environment['LUNHENG_KEY_FILE'] = str(path)
    # A PowerShell 7 parent can otherwise inject incompatible PS7 module paths
    # into Windows PowerShell 5.1. Load only its native security module directory.
    environment['PSModulePath'] = str(Path(executable).parent / 'Modules')
    try:
        result = subprocess.run(
            [executable, '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script],
            env=environment, capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=10, check=False,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0,
        )
        if result.returncode or not result.stdout.strip():
            raise KeyStoreError('本地凭据无法解密，请重新运行 tools/configure_model.ps1。')
        return result.stdout.strip()
    except KeyStoreError:
        raise
    except Exception:
        raise KeyStoreError('本地凭据无法读取，请重新运行 tools/configure_model.ps1。') from None


def get_api_key():
    """Read LUNHENG_API_KEY, then the current Windows user's DPAPI file."""
    environment_key = os.environ.get('LUNHENG_API_KEY', '').strip()
    if environment_key:
        return environment_key
    path = _key_path()
    try:
        if path is None or not path.is_file():
            return None
    except OSError:
        raise KeyStoreError('本地凭据文件不可访问。') from None
    return _read_dpapi_key(path)
