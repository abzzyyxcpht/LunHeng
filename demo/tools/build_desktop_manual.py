"""Rebuild and verify the six-page Windows desktop manual.

Run `python tools/build_desktop_manual.py` from demo with requirements-materials.txt
and Chrome or Playwright Chromium installed. Screenshots must come from the
desktop evidence directory. The application runtime has no dependency on this tool.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
from html import escape
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import fitz
from lxml import etree, html
import markdown
from PIL import Image
from playwright.sync_api import Error as BrowserError, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / ".local/desktop-release"
CAPTIONS = {
    "桌面首页.png": "图 1　选择稿件格式可预览示例材料，点击「核查 Word 稿例」可运行所选示例。",
    "桌面核查.png": "图 2　同一张工单给出表格和摘要两处依据，可点选来源卡逐处核对。",
    "操作搜索.png": "图 3　搜索 91.4，可预览匹配的原文，选择结果即可定位工单。",
}
CSS = """
@page {
  size: A4;
  margin: 0;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  color: #302e29;
  background: white;
  font: 15px/1.62 "Microsoft YaHei","Noto Sans CJK SC",sans-serif;
}

section {
  position: relative;
  break-after: page;
  width: 210mm;
  height: 297mm;
  padding: 13mm 17mm 17mm;
}

section:last-child {
  break-after: auto;
}

header,footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #675f52;
  font-size: 11px;
  line-height: 1.3;
}

header {
  border-bottom: 2px solid #403b32;
  padding: 0 0 2.7mm;
  margin-bottom: 6mm;
  letter-spacing: .06em;
}

header span:first-child {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #3c322c;
  font-weight: 600;
}

header b {
  font: 11px Consolas,monospace;
  letter-spacing: .12em;
  color: #72695d;
}

footer {
  position: absolute;
  left: 17mm;
  right: 17mm;
  bottom: 9.2mm;
  border-top: 1px solid #d7d0c5;
  padding-top: 2.2mm;
}

footer b {
  color: #884337;
  font: 12px Consolas,monospace;
}

h1 {
  font-family: "SimSun","Songti SC",serif;
  font-weight: 700;
  font-size: 34px;
  line-height: 1.23;
  margin: 0 0 5mm;
  color: #2d2b25;
}

.p1 h1 {
  font-size: 38px;
  margin-bottom: 1.2mm;
}

.subtitle {
  font-size: 12px;
  color: #6c6559;
  margin: 0 0 4.5mm;
}

h2 {
  font-size: 21px;
  margin: 3mm 0 1.5mm;
  color: #883f33;
}

p {
  margin: 0 0 4.3mm;
}

strong {
  font-weight: 700;
}

table {
  border-spacing: 0;
  border-collapse: collapse;
  width: 100%;
  font: 14px/1.55 "Microsoft YaHei",sans-serif;
  margin: 4.5mm 0 5mm;
}

th,td {
  padding: 2.1mm 2.7mm;
  vertical-align: top;
  text-align: left;
  border-bottom: 1px solid #d6cfc3;
}

th {
  color: #fffaf3;
  background: #473e34;
  font-weight: 600;
}

td:first-child {
  font-weight: 600;
  color: #47352c;
}

tbody tr:nth-child(2n) {
  background: #f5f2eb;
}

.p1 td:first-child,.p3 td:first-child,.p5 td:first-child {
  width: 21%;
}

.p4 td:first-child {
  width: 40%;
}

.p5 td:nth-child(2) {
  width: 28%;
}

figure {
  margin: 3.5mm 0 4mm;
}

figure img {
  display: block;
  max-width: 100%;
  max-height: 91mm;
  margin: auto;
  border: 1px solid #d7d0c5;
}

figcaption {
  text-align: center;
  font-size: 11.5px;
  color: #665e52;
  margin: 1.4mm 0 0;
}

.callout {
  margin: 4mm 0 0;
  line-height: 1.65;
  padding: 2.6mm 3mm 2.6mm 3.6mm;
  background: #f6f2e9;
  border-left: 2px solid #a44335;
}

.callout strong:first-child {
  color: #873c30;
}

.p1 .callout,.p2 .callout {
  font-size: 14px;
}

ol {
  margin: 2mm 0 4mm;
  padding-left: 7.5mm;
}

li {
  padding-left: 1.7mm;
  margin: 0 0 2.8mm;
}

li::marker {
  font-weight: 700;
  color: #9a4638;
}

code {
  font: 13px Consolas,"Microsoft YaHei",monospace;
  background: #f1ede5;
  padding: 0 2px;
  overflow-wrap: anywhere;
}

.p3,.p4,.p5 {
  font-size: 16px;
}

.p3 table,.p4 table,.p5 table {
  font-size: 14.7px;
}

.p3 td,.p4 td,.p5 td {
  padding-top: 3.1mm;
  padding-bottom: 3.1mm;
}

.p5 td {
  padding-top: 2.8mm;
  padding-bottom: 2.8mm;
}

.p1 figure img,.p2 figure img {
  width: 100%;
  max-height: 120mm;
}

.p3 figure img {
  max-height: 135mm;
  max-width: 100%;
}

.p4 td:first-child {
  width: 23%;
}

.p5 td:first-child {
  width: 38%;
}

.p5 td:nth-child(2) {
  width: auto;
}

.p6 td:first-child {
  width: 20%;
}

.p6 td:nth-child(2) {
  width: 28%;
}

.p4 td {
  padding: 4mm 2.6mm;
}

.p5 td {
  padding: 3.1mm 2.6mm;
}

.p6 td {
  padding: 2.9mm 2.6mm;
}

.p5 table,.p6 table {
  font-size: 14.5px;
}

.p3 ol {
  font-size: 16px;
}
"""


def embed(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode(
        "ascii"
    )


def prepare(source, screenshots):
    fragments = source.read_text(encoding="utf-8-sig").split("<!-- page -->")
    if len(fragments) != 6:
        raise ValueError("手册应按分页标记提供六页正文。")
    logo = embed(ROOT / "prototype/web/lunheng-seal.png")
    sections, checks = [], []
    for number, fragment in enumerate(fragments, 1):
        content = markdown.markdown(fragment.strip(), extensions=["tables"])
        article = html.fragment_fromstring(content, create_parent="article")
        title = article.find("h1")
        if title is None:
            raise ValueError(f"第 {number} 页缺少标题。")
        if number == 1:
            subtitle = title.getnext()
            if subtitle is not None and subtitle.tag == "p":
                subtitle.set("class", "subtitle")
        images = []
        for img in article.xpath(".//img"):
            name = img.get("src")
            if name not in CAPTIONS:
                raise ValueError(f"未识别的实机截图：{name}")
            path = screenshots / name
            images.append(path)
            fig = img.getparent()
            if fig.tag != "p" or len(fig) != 1:
                raise ValueError(f"{name} 需要独立成段。")
            fig.tag = "figure"
            img.set("src", embed(path))
            etree.SubElement(fig, "figcaption").text = CAPTIONS[name]
        for paragraph in article.xpath("./p"):
            first = paragraph[0] if len(paragraph) else None
            if (
                first is not None
                and first.tag == "strong"
                and not (paragraph.text or "").strip()
            ):
                paragraph.set("class", "callout")
        checks.append((title.text_content(), images))
        header = f'<header><span><img width="24" height="24" src="{logo}">论衡 <b>LUNHENG</b></span><span>桌面使用手册</span></header>'
        footer = f"<footer><span>不爱吃冻梨队　／　科研稿件预审与作者复核</span><b>{number:02} / {len(fragments):02}</b></footer>"
        body = etree.tostring(article, encoding="unicode", method="html")
        sections.append(f'<section class="p{number}">{header}{body}{footer}</section>')
    names = [path.name for _, images in checks for path in images]
    if names != list(CAPTIONS):
        raise ValueError("手册应依序使用首页、核查与操作搜索三张实机截图。")
    head = f'<meta charset="utf-8"><title>{escape(checks[0][0])}</title><style>{CSS}</style>'
    return (
        '<!doctype html><html lang="zh-CN"><head>'
        + head
        + "</head><body>"
        + "".join(sections)
        + "</body></html>",
        checks,
    )


def render(html_source):
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except BrowserError:
            browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html_source, wait_until="load")
            page.emulate_media(media="print")
            page.evaluate("document.fonts.ready")
            if not page.locator("img").evaluate_all(
                "imgs => imgs.every(i => i.complete && i.naturalWidth > 0)"
            ):
                raise ValueError("手册图像未加载。")
            gaps = page.locator("section").evaluate_all(
                "ss => ss.map(s => s.querySelector('footer').getBoundingClientRect().top"
                " - s.querySelector('article').getBoundingClientRect().bottom)"
            )
            if min(gaps) < 15:
                raise ValueError(
                    f"正文过于接近页脚，第 {gaps.index(min(gaps)) + 1} 页。"
                )
            return page.pdf(print_background=True, prefer_css_page_size=True)
        finally:
            browser.close()


def verify(pdf, checks):
    def normalized(value):
        return re.sub(r"\s+", "", value)

    with fitz.open(stream=pdf, filetype="pdf") as document:
        if len(document) != len(checks):
            raise ValueError("PDF 页数与源稿不符。")
        for index, (title, screenshots) in enumerate(checks):
            page = document[index]
            text = normalized(page.get_text())
            if (
                normalized(title) not in text
                or f"{index + 1:02}/{len(checks):02}" not in text
            ):
                raise ValueError(f"第 {index + 1} 页的标题或页码不完整。")
            for block in page.get_text("blocks"):
                if not fitz.Rect(
                    -1, -1, page.rect.width + 1, page.rect.height + 1
                ).contains(fitz.Rect(block[:4])):
                    raise ValueError(f"第 {index + 1} 页出现越界内容。")
            for screenshot in screenshots:
                with Image.open(screenshot) as source:
                    rgb = source.convert("RGB")
                    digest = hashlib.sha256(rgb.tobytes()).digest()
                for img in page.get_images():
                    if (img[2], img[3]) != rgb.size:
                        continue
                    pix = fitz.Pixmap(document, img[0])
                    if hashlib.sha256(pix.samples).digest() == digest:
                        break
                else:
                    raise ValueError(
                        f"第 {index + 1} 页嵌入图像与 {screenshot.name} 像素不一致。"
                    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT / "submission_source/desktop_release/桌面使用手册.md",
    )
    parser.add_argument("--screenshots", type=Path, default=RUN / "desktop-evidence")
    parser.add_argument("--out", type=Path, default=RUN / "materials/桌面使用手册.pdf")
    args = parser.parse_args()
    html_source, checks = prepare(args.source, args.screenshots)
    pdf = render(html_source)
    verify(pdf, checks)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent, prefix=".manual-") as temp:
        stage = Path(temp) / args.out.name
        stage.write_bytes(pdf)
        stage.replace(args.out)
    print(
        f"{args.out}　{len(checks)} 页，{len(pdf):,} 字节；三张实机图逐像素核验通过。"
    )


if __name__ == "__main__":
    main()
