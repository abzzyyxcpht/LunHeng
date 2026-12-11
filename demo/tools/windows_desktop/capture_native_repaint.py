"""Capture real Tk window pixels during same-state navigation and selection."""
from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import tkinter as tk

from PIL import Image, ImageChops, ImageGrab

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from prototype.desktop_app import Desktop
from verify_actions import settle


def ratio(before: Image.Image, after: Image.Image) -> float:
    if before.size != after.size:
        return 1.0
    diff = ImageChops.difference(before, after).convert('L').point(lambda value: 255 if value >= 18 else 0)
    return diff.histogram()[255] / (before.width * before.height)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--clicks', type=int, default=3)
    parser.add_argument('--mode', choices=('same', 'anchor', 'navigation'), default='same')
    args = parser.parse_args()
    ctypes.windll.user32.SetProcessDPIAware()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lunheng-native-repaint-') as data:
        root = tk.Tk()
        root.geometry('1160x770+80+40')
        app = Desktop(root, data)
        try:
            app.check_case(0)
            settle(root, lambda: app.session is not None and not app.pending)
            root.attributes('-topmost', True)
            root.focus_force()
            root.update()
            if args.mode == 'anchor':
                for _ in range(2):
                    app.change_anchor(1)
                    root.update()
            root.update()
            time.sleep(.3)
            root.update()
            hwnd = root.winfo_id()
            bounds = (root.winfo_rootx(), root.winfo_rooty(),
                      root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())

            def snap():
                return ImageGrab.grab(bbox=bounds, all_screens=True).convert('RGB')

            baseline = snap()
            baseline.save(args.output / 'baseline.png')
            references = [baseline]
            if args.mode == 'anchor':
                app.change_anchor(1)
                root.update()
                alternate = snap()
                alternate.save(args.output / 'alternate.png')
                references.append(alternate)
                app.change_anchor(-1)
                root.update()
            frames = []
            stop = threading.Event()

            def record():
                index = 0
                while not stop.is_set():
                    started = time.perf_counter()
                    image = snap()
                    value = min(ratio(reference, image) for reference in references)
                    path = args.output / f'frame-{index:04d}.png'
                    if value > .0002:
                        image.save(path, compress_level=1)
                    frames.append({'index': index, 'at': time.perf_counter(), 'ratio': value,
                                   'file': path.name if value > .0002 else None})
                    index += 1
                    time.sleep(max(0, .02 - (time.perf_counter() - started)))

            thread = threading.Thread(target=record, daemon=True)
            thread.start()
            for index in range(args.clicks):
                if args.mode == 'anchor':
                    app.change_anchor(1)
                elif args.mode == 'navigation':
                    app.navigate('revision' if app.view == 'review' else 'review')
                elif index % 2:
                    app.select(app.finding)
                else:
                    app.navigate('review')
                root.update()
                time.sleep(.18)
            time.sleep(.4)
            stop.set()
            thread.join(timeout=3)
            final = snap()
            final.save(args.output / 'final.png')
            origin = frames[0]['at']
            for frame in frames:
                frame['at'] = round(frame['at'] - origin, 4)
                frame['ratio'] = round(frame['ratio'], 6)
            significant = [frame for frame in frames if frame['ratio'] > .002]
            report = {'mode': args.mode, 'actions': args.clicks,
                      'frames': len(frames), 'significant_frames': significant,
                      'max_changed_ratio': max((frame['ratio'] for frame in frames), default=0),
                      'final_changed_ratio': min(ratio(reference, final) for reference in references), 'frame_records': frames}
            (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps({key: value for key, value in report.items() if key != 'frame_records'}, ensure_ascii=False))
        finally:
            root.destroy()


if __name__ == '__main__':
    main()
