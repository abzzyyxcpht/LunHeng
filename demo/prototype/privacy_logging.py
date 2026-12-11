"""Keep SDK payload logging off; our public audit records store explicit hashes."""
import threading

_configured = False
_lock = threading.Lock()


def configure_private_sdk_logging():
    global _configured
    with _lock:
        if not _configured:
            from openjiuwen.core.common.logging.log_config import configure_log_config
            configure_log_config({'backend': 'default', 'level': 100, 'output': [],
                                  'interface_output': [], 'performance_output': []})
            _configured = True
