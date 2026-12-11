"""Render current deliverables for human inspection; never mark visual QA passed."""
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import fitz
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from release_helpers import ARTIFACTS

ROOT = Path(__file__).resolve().parents[1]
PREVIEWS = ROOT/'evidence/release/previews'
BUILD = ROOT/'build/visual_review'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def montage(paths, destination, columns, width):
    thumbs = []
    for i, path in enumerate(paths, 1):
        with Image.open(path) as original:
            picture = original.convert('RGB')
        picture.thumbnail((width, int(width*1.42)))
        thumb = Image.new('RGB', (width+20, picture.height+42), '#eeeae3')
        thumb.paste(picture, ((thumb.width-picture.width)//2, 30))
        ImageDraw.Draw(thumb).text((10, 9), str(i), fill='#252d3a')
        thumbs.append(thumb)
    height = max(p.height for p in thumbs)
    canvas = Image.new('RGB', (columns*(width+20), ((len(thumbs)+columns-1)//columns)*height), '#eeeae3')
    for i, thumb in enumerate(thumbs):
        canvas.paste(thumb, ((i%columns)*(width+20), (i//columns)*height))
    canvas.save(destination)


def main():
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    sources = {}
    for filename, label, columns, thumb_width in [
        ('论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf', 'slides', 4, 480),
        ('技术报告.pdf', 'report', 3, 420),
    ]:
        source = ROOT/'output'/filename
        doc = fitz.open(source)
        paths = []
        for i, page in enumerate(doc, 1):
            target = BUILD/f'{label}_{i:02}.png'
            page.get_pixmap(matrix=fitz.Matrix(1.6,1.6), alpha=False).save(target)
            paths.append(target)
        montage(paths, PREVIEWS/f'{label}_overview.png', columns, thumb_width)
        sources[source.relative_to(ROOT).as_posix()] = {'sha256':sha(source), 'pages':len(doc)}

    recording = json.loads((ROOT/'evidence/release/demo_recording.json').read_text(encoding='utf-8'))
    video = ROOT/recording['video']
    frames = []
    for i, scene in enumerate(recording['scenes'], 1):
        target = BUILD/f'video_{i:02}.png'
        offset = scene['start'] + min(scene['duration']*.65, scene['duration']-1)
        subprocess.run(['ffmpeg','-v','error','-y','-ss',str(offset),'-i',str(video),'-frames:v','1',str(target)],check=True)
        frames.append(target)
    montage(frames, PREVIEWS/'video_overview.png', 3, 480)

    # Small disposable copy for local preview; the package verifier checks every
    # final link again against the complete archive, including SHA256.json.
    stage = BUILD/'guide'
    stage.mkdir(exist_ok=True)
    guide = ROOT/'output/评委导览.html'
    target_guide = stage/'00_评委导览.html'
    shutil.copy2(guide,target_guide)
    class Links(HTMLParser):
        def __init__(self):super().__init__();self.paths=set()
        def handle_starttag(self,tag,attrs):
            for key,value in attrs:
                if key in ('href','src','poster') and value and not value.startswith('#'):
                    url=urlsplit(value)
                    if not url.scheme:self.paths.add(unquote(url.path))
    parser=Links();parser.feed(guide.read_text(encoding='utf-8'))
    inverse={value:key for key,value in ARTIFACTS.items()}
    for name in parser.paths:
        source = ROOT/(name.removeprefix('01_可运行DEMO/') if name.startswith('01_可运行DEMO/') else inverse.get(name,name))
        if source.is_file():
            target=stage/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.goto(target_guide.as_uri())
        page.locator("#guide-play img").evaluate("img=>img.decode()")
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=str(PREVIEWS/'judge_guide_desktop.png'),full_page=True)
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=str(PREVIEWS/'judge_guide_mobile.png'),full_page=True)
        browser.close()
    result={'rendered_at_utc':datetime.now(timezone.utc).isoformat(),
            'renderer':'PowerPoint/Chrome outputs rendered with PyMuPDF; FFmpeg scene frames; Chrome guide preview',
            'sources':sources,'guide_sha256':sha(guide),'video_sha256':sha(video),
            'retained_previews':{p.relative_to(ROOT).as_posix():sha(p) for p in sorted(PREVIEWS.glob('*.png'))},
            'note':'Rendering only; independent human-style visual inspection is recorded separately.'}
    (ROOT/'evidence/release/materials_final_render.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'rendered':list(sources),'video_frames':len(frames),'guide_viewports':2},ensure_ascii=False))


if __name__=='__main__':main()
