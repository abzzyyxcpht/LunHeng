"""Run the basic rules experience with Python alone; no installation or model calls.

For actual openJiuwen / WorkSwarm execution, use setup.ps1 and start.ps1.
"""
import argparse
import os
from pathlib import Path
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def port_number(value):
    number = int(value)
    if not 0 <= number <= 65535:
        raise argparse.ArgumentTypeError('Port must be in 0..65535 (0 selects a free port).')
    return number


def main():
    portable = (ROOT.parent / 'runtime' / 'portable-runtime.json').is_file()
    local = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'LunHeng' / 'workbench' if portable else ROOT / '.local'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=port_number, default=8770,
                        help='Preferred local port; if occupied, select a free port.')
    parser.add_argument('--no-browser', action='store_true', help='Print the URL without opening a browser.')
    parser.add_argument('--data-dir', type=Path, default=local, help='Local session storage directory.')
    args = parser.parse_args()
    if not (3, 11) <= sys.version_info[:2] < (3, 14):
        parser.error('Python 3.11-3.13 is required. Try py -3.13 quickstart.py on Windows.')
    from prototype.server import create_server
    fallback = False
    try:
        try:
            server = create_server(args.port, 'offline-rules', db_path=args.data_dir / 'sessions.sqlite3')
        except OSError:
            if not args.port:
                raise
            # Windows reports an occupied listener as WSAEACCES and an OS-excluded
            # port range the same way, so any bind failure on the preferred port
            # falls back to a free one instead of refusing to start.
            fallback = True
            server = create_server(0, 'offline-rules', db_path=args.data_dir / 'sessions.sqlite3')
    except ValueError as exc:
        parser.error(str(exc))
    except OSError as exc:
        parser.error(f'Cannot start local demo: {exc}. Try --port 0 or a writable --data-dir.')
    url = f'http://127.0.0.1:{server.server_port}'
    print(url, flush=True)
    if fallback:
        print(f'Preferred port {args.port} is unavailable; a free port was opened instead.', flush=True)
    if portable:
        print(f'本地数据目录：{args.data_dir.resolve()}', flush=True)
        print('工作台已启动。请保留此窗口，按 Ctrl+C 可关闭服务。', flush=True)
    else:
        print('Basic local rules mode. No packages are installed and no model request is started.', flush=True)
        print('Full framework tasks and PDF import need setup.ps1. Keep this terminal open; Ctrl+C stops it.', flush=True)
    if not args.no_browser:
        opener = threading.Thread(target=webbrowser.open, args=(url,), daemon=True)
        opener.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
