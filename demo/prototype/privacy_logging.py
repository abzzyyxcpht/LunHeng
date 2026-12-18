"""Keep SDK payload logging off; our public audit records store explicit hashes."""
from pathlib import Path
import sys
import threading

_configured = False
_lock = threading.Lock()


def _ensure_packaged_studio_sdk_on_path() -> None:
    """Attach sibling `runtime/studio-sdk` when running from a packaged Windows runtime."""
    try:
        sdk_dir = Path(sys.executable).resolve().parent / 'studio-sdk'
        if sdk_dir.is_dir():
            sdk_str = str(sdk_dir)
            if sdk_str not in sys.path:
                sys.path.append(sdk_str)
    except Exception:
        pass


def configure_private_sdk_logging():
    global _configured
    with _lock:
        if not _configured:
            _ensure_packaged_studio_sdk_on_path()
            try:
                from openjiuwen.core.common.logging.log_config import configure_log_config
            except ImportError:
                return False
            configure_log_config({'backend': 'default', 'level': 100, 'output': [],
                                  'interface_output': [], 'performance_output': []})
            _configured = True
    return True
