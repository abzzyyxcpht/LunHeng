"""Capture real frames around repeated clicks in the running Windows product."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import statistics
import threading
import time

from PIL import Image, ImageChops, ImageGrab, ImageDraw


USER32 = ctypes.windll.user32
ENUM_PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


def find_window(title: str) -> int:
    matches = []

    def callback(hwnd, _):
        length = USER32.GetWindowTextLengthW(hwnd)
        if length and USER32.IsWindowVisible(hwnd):
            buffer = ctypes.create_unicode_buffer(length + 1)
            USER32.GetWindowTextW(hwnd, buffer, length + 1)
            if title.casefold() in buffer.value.casefold():
                matches.append(hwnd)
        return True

    USER32.EnumWindows(ENUM_PROC(callback), 0)
    if len(matches) != 1:
        raise RuntimeError(f'Expected one matching window, found {matches}')
    return matches[0]


def rect(hwnd: int) -> tuple[int, int, int, int]:
    value = wintypes.RECT()
    if not USER32.GetWindowRect(hwnd, ctypes.byref(value)):
        raise RuntimeError('GetWindowRect failed')
    return value.left, value.top, value.right, value.bottom


def click(hwnd: int, x: int, y: int) -> None:
    position = (y << 16) | x
    point = wintypes.POINT(x, y)
    USER32.ClientToScreen(hwnd, ctypes.byref(point))
    USER32.SetCursorPos(point.x, point.y)
    USER32.PostMessageW(hwnd, 0x0200, 0, position)
    time.sleep(.02)
    USER32.PostMessageW(hwnd, 0x0201, 0x0001, position)
    USER32.PostMessageW(hwnd, 0x0202, 0, position)


def changed_ratio(image: Image.Image, baseline: Image.Image, excluded: tuple[int, int, int, int]) -> float:
    diff = ImageChops.difference(image.convert('RGB'), baseline.convert('RGB')).convert('L')
    mask = Image.new('L', image.size, 255)
    ImageDraw.Draw(mask).rectangle(excluded, fill=0)
    diff = ImageChops.multiply(diff.point(lambda value: 255 if value >= 18 else 0), mask)
    histogram = diff.histogram()
    return histogram[255] / (image.width * image.height)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--title', default='论衡 LunHeng')
    parser.add_argument('--relative', nargs=2, type=float, required=True, metavar=('X', 'Y'))
    parser.add_argument('--clicks', type=int, default=5)
    parser.add_argument('--physical', action='store_true', help='Use real cursor input and screen pixels after external activation')
    parser.add_argument('--interval', type=float, default=.16)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    USER32.SetProcessDPIAware()
    hwnd = find_window(args.title)
    USER32.ShowWindow(hwnd, 9)
    if args.physical:
        current_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        target_thread = USER32.GetWindowThreadProcessId(hwnd, None)
        USER32.AttachThreadInput(current_thread, target_thread, True)
        USER32.SetForegroundWindow(hwnd)
        USER32.SetActiveWindow(hwnd)
        USER32.SetFocus(hwnd)
    time.sleep(.2)
    bounds = rect(hwnd)
    client = wintypes.RECT()
    if not USER32.GetClientRect(hwnd, ctypes.byref(client)):
        raise RuntimeError('GetClientRect failed')
    width, height = client.right - client.left, client.bottom - client.top
    local = (round(args.relative[0] * width), round(args.relative[1] * height))
    excluded = (max(0, local[0] - 100), max(0, local[1] - 50),
                min(width, local[0] + 100), min(height, local[1] + 50))
    args.output.mkdir(parents=True, exist_ok=True)

    def snap():
        return ImageGrab.grab(bbox=bounds, all_screens=True) if args.physical else ImageGrab.grab(window=hwnd)

    baseline = snap().convert('RGB')
    baseline.save(args.output / 'baseline.png')
    frames = []
    stop = threading.Event()

    def record():
        index = 0
        while not stop.is_set():
            started = time.perf_counter()
            image = snap().convert('RGB')
            ratio = changed_ratio(image, baseline, excluded)
            path = args.output / f'frame-{index:04d}.png'
            if ratio > .0002:
                image.save(path, compress_level=1)
            frames.append({'index': index, 'at': time.perf_counter(), 'ratio': ratio,
                           'file': path.name if ratio > .0002 else None})
            index += 1
            time.sleep(max(0, .025 - (time.perf_counter() - started)))

    thread = threading.Thread(target=record, name='native-frame-capture', daemon=True)
    thread.start()
    time.sleep(.25)
    for _ in range(args.clicks):
        if args.physical:
            point = wintypes.POINT(*local)
            USER32.ClientToScreen(hwnd, ctypes.byref(point))
            USER32.SetCursorPos(point.x, point.y)
            USER32.mouse_event(0x0002, 0, 0, 0, 0)
            USER32.mouse_event(0x0004, 0, 0, 0, 0)
        else:
            click(hwnd, *local)
        time.sleep(args.interval)
    time.sleep(.5)
    stop.set()
    thread.join(timeout=3)
    final = snap().convert('RGB')
    final.save(args.output / 'final.png')
    ratios = [frame['ratio'] for frame in frames]
    significant = [frame for frame in frames if frame['ratio'] > .002]
    origin = frames[0]['at'] if frames else time.perf_counter()
    for frame in frames:
        frame['at'] = round(frame['at'] - origin, 4)
    report = {
        'window': {'hwnd': hwnd, 'bounds': bounds, 'size': [width, height]},
        'click': {'relative': args.relative, 'client': local, 'count': args.clicks},
        'frames': len(frames),
        'median_capture_interval_ms': round(statistics.median(
            [b['at'] - a['at'] for a, b in zip(frames, frames[1:])]) * 1000, 2) if len(frames) > 1 else None,
        'max_nonlocal_changed_ratio': max(ratios, default=0),
        'significant_frames': significant,
        'final_nonlocal_changed_ratio': changed_ratio(final, baseline, excluded),
        'frame_records': frames,
    }
    (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.physical:
        USER32.AttachThreadInput(current_thread, target_thread, False)
    print(json.dumps({key: value for key, value in report.items() if key != 'frame_records'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
