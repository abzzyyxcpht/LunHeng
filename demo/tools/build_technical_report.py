"""Generate a twelve-page technical report from editable Markdown and release facts.

Chrome print rendering is inspected for overflow before PDF generation.
No model call and no network request is needed.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import fitz
import markdown
from PIL import Image
from playwright.sync_api import sync_playwright
from build_defense_ppt import load_facts

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"output"
PREVIEW = ROOT/"build/materials/report"
TEMPLATE = ROOT/"submission_source/demo_report_template.md"
MATERIAL_DATE = "2026-11-06"
# Report figures are pixel crops of the captured UI images in assets/ui, chosen so
# in-figure text stays legible at full text width. Pixels are never edited.
FIGURES = {
    "demo_task.png": (250, 230, 1408, 620),     # task card + author waiting point
    "demo_report.png": (238, 290, 1202, 830),   # action list + recomputed facts
    "panel_review.png": (35, 437, 1703, 758),   # four roles, both rounds complete
}
RATE_TOKENS = ('e2e_correct_close_rate', 'e2e_correct_reopen_rate', 'e2e_spurious_close_rate',
                'e2e_clean_fpr', 'e2e_ablation_agreement', 'e2e_detection_rate',
                'semantic_localisation_rate', 'combined_detection_rate',
                'panel_detection_rate', 'panel_clean_fpr', 'panel_disagreement_rate')
CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
body { margin:0; background:white; color:#252d3a; font-family:'Microsoft YaHei',sans-serif; font-size:12.1px; line-height:1.62; }
.page { position:relative; width:210mm; height:297mm; padding:15mm 16mm 16mm; break-after:page; overflow:hidden; }
.page:last-child { break-after:auto; }
.content { max-height:262mm; }
.running { font-size:9px; letter-spacing:.5px; color:#657080; margin-bottom:7mm; }
.footer { position:absolute; bottom:8mm; left:16mm; right:16mm; display:flex; justify-content:space-between; border-top:.3mm solid #e1dcd3; padding-top:2mm; color:#657080; font-size:9px; }
h1 { font-size:38px; line-height:1.2; color:#8b1f2f; margin:7mm 0 5mm; }
h2 { font-size:23px; line-height:1.35; margin:0 0 6mm; color:#8b1f2f; }
h3 { font-size:15px; line-height:1.4; margin:5mm 0 2mm; color:#8b1f2f; }
p { margin:0 0 3mm; }
strong { font-weight:700; }
blockquote { margin:5mm 0; padding:4mm 5mm; background:#f1ece3; color:#4b4340; }
blockquote p:last-child { margin-bottom:0; }
table { width:100%; border-collapse:collapse; font-size:11.2px; margin:4mm 0; line-height:1.6; }
th { background:#8b1f2f; color:white; text-align:left; font-weight:600; }
td,th { padding:2.4mm 2.8mm; border:1px solid #e3ded6; vertical-align:top; }
tr:nth-child(even) td { background:#faf8f3; }
code { font-family:Consolas,monospace; color:#7a2c36; font-size:10.5px; word-break:break-word; }
pre { background:#f1ece3; padding:2mm 4mm; line-height:1.5; margin:2mm 0 3mm; }
li { padding-left:1mm; margin-bottom:2mm; }
ol,ul { margin:2mm 0 4mm; padding-left:6mm; }
a { color:#285c80; text-decoration:none; }
img { display:block; max-width:100%; max-height:76mm; margin:3mm auto 2mm; object-fit:contain; border:.3mm solid #e1dcd3; }
.content p > em:only-child { display:block; font-style:normal; font-size:10.6px; line-height:1.55; color:#657080; margin:0 0 3mm; }
.page:nth-child(7) img { max-height:72mm; }
.page:nth-child(10) table { font-size:10.8px; line-height:1.5; }
"""


def build(draft=False):
    facts = load_facts(draft)
    source = TEMPLATE.read_text(encoding="utf-8")
    # Rates are read as percentages in the report; the raw ratio stays in the
    # evidence file, and the deck formats them the same way.
    for key in RATE_TOKENS:
        value = facts.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            source = source.replace("{{" + key + "}}", f"{value * 100:.1f}%")
    for key, value in facts.items():
        source = source.replace("{{"+key+"}}", str(value))
    if "{{" in source:
        raise ValueError("Unresolved report tokens")
    OUT.mkdir(exist_ok=True)
    assets = OUT/"报告插图"
    assets.mkdir(exist_ok=True)
    for stale in assets.glob("*.png"):
        if stale.name not in FIGURES:
            stale.unlink()
    for name, box in FIGURES.items():
        image = ROOT/"assets/ui"/name
        if image.exists():
            with Image.open(image) as im:
                if not (0 <= box[0] < box[2] <= im.width and 0 <= box[1] < box[3] <= im.height):
                    raise ValueError(f"Figure crop outside {name}: {box} vs {im.size}")
                im.crop(box).save(assets/name, optimize=True)
        elif draft:
            source = source.replace(f"](报告插图/{name})", "](草稿：等待本版截图)")
        else:
            raise FileNotFoundError(image)
    md_path = OUT/"技术报告.md"
    md_path.write_text(source, encoding="utf-8")
    pages = source.split("<!-- PAGE -->")
    if len(pages) != 12:
        raise ValueError(f"Expected twelve intentional pages, got {len(pages)}")
    fragments = []
    for i, page in enumerate(pages, 1):
        body = markdown.markdown(page, extensions=["tables", "fenced_code", "sane_lists"])
        fragments.append(f'<section class="page"><div class="running">LUNHENG / DEMO TECHNICAL REPORT</div><div class="content">{body}</div><div class="footer"><span>论衡 LunHeng · 不爱吃冻梨队 · {MATERIAL_DATE}</span><span>{i:02d} / 12</span></div></section>')
    PREVIEW.mkdir(parents=True, exist_ok=True)
    html_path = OUT/"技术报告.html"
    html_path.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>论衡 DEMO 技术报告</title><style>'+CSS+'</style><body>'+"".join(fragments)+"</body></html>", encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        page = browser.new_page(viewport={"width":794, "height":1123})
        page.goto(html_path.as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        overflow = page.locator(".page").evaluate_all("""nodes => nodes.map((n, i) => {
          const content=n.querySelector('.content'), footer=n.querySelector('.footer');
          const bottom=content.getBoundingClientRect().top+Math.max(content.scrollHeight, content.getBoundingClientRect().height);
          return {page:i+1, contentBottom:bottom,
            footerTop:footer.getBoundingClientRect().top,
            overflow:bottom > footer.getBoundingClientRect().top-8};
        })""")
        if any(x["overflow"] for x in overflow):
            browser.close()
            raise ValueError("Report layout overflow: "+json.dumps(overflow))
        page.pdf(path=str(OUT/"技术报告.pdf"), print_background=True, prefer_css_page_size=True)
        browser.close()
    pdf = fitz.open(OUT/"技术报告.pdf")
    if len(pdf) != 12:
        raise ValueError(f"Unexpected PDF pagination {len(pdf)}")
    for i, page in enumerate(pdf, 1):
        page.get_pixmap(matrix=fitz.Matrix(1.3, 1.3)).save(PREVIEW/f"page_{i:02}.png")
    report = {"draft": draft, "pages":len(pdf), "overflow":overflow, "path":"output/技术报告.pdf"}
    dest = ROOT/"evidence/release/report_build.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not draft:
        html_path.unlink()
    print(json.dumps({"pages":len(pdf), "draft":draft}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", action="store_true")
    build(parser.parse_args().draft)
