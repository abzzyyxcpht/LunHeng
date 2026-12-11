"""Check final material text, pagination, template preservation and evidence binding."""
from __future__ import annotations
import hashlib
import json
import re
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"output"
NAME = "论衡LunHeng_不爱吃冻梨_DEMO答辩"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _NoExternal(etree.Resolver):
    # Last line of defense: even if a parser flag were ever lost, resolving
    # any external reference fails loudly instead of fetching or reading it.
    def resolve(self, url, pid, context):
        raise ValueError("XML external reference refused: " + url)


def canonical(data):
    # PowerPoint may alter prefix ordering without altering the template content.
    # The bytes come from this project's own PPTX parts; entity resolution and
    # DTD loading stay off so no external reference can ever be fetched.
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False,
                             no_network=True)
    parser.resolvers.add(_NoExternal())
    root = etree.parse(BytesIO(data), parser).getroot()
    def node(el):
        return (el.tag, tuple(sorted(el.attrib.items())), (el.text or "").strip(),
                tuple(node(child) for child in el))
    return node(root)


def main():
    # Material-only dependencies stay inside main() so the hardened canonical()
    # above remains importable by the test suite's lighter interpreter.
    import fitz
    from pptx import Presentation
    fact_path = ROOT/"evidence/release/material_facts.json"
    facts = json.loads(fact_path.read_text(encoding="utf-8-sig"))
    deck_meta = json.loads((ROOT/"evidence/release/deck_build.json").read_text(encoding="utf-8"))
    report_meta = json.loads((ROOT/"evidence/release/report_build.json").read_text(encoding="utf-8"))
    if deck_meta["draft"] or report_meta["draft"] or deck_meta["facts"] != facts:
        raise ValueError("Material build is still a draft or uses stale facts.")
    if report_meta["pages"] != 12 or any(x["overflow"] for x in report_meta["overflow"]):
        raise ValueError("Report layout is invalid.")
    paths = [OUT/f"{NAME}.pptx", OUT/f"{NAME}.pdf", OUT/"技术报告.pdf", OUT/"技术报告.md", OUT/"答辩讲稿.md"]
    prs = Presentation(str(paths[0]))
    if len(prs.slides) != 16:
        raise ValueError("Expected 16 final slides.")
    forbidden = re.compile(r"待验收|待本版实机截图|待录制|XXXX|<500|六角色|六席|零配置|90% 以上|365万|38万件")
    content = []
    for slide in prs.slides:
        text = "\n".join(s.text for s in slide.shapes if s.has_text_frame)
        text += "\n" + "\n".join(c.text for s in slide.shapes if s.has_table for row in s.table.rows for c in row.cells)
        if forbidden.search(text):
            raise ValueError("Stale placeholder or unsupported claim in slide: "+forbidden.search(text).group())
        if len(text) < 30:
            raise ValueError("Unexpected empty slide.")
        content.append(text)
        if not slide.notes_slide.notes_text_frame.text.strip():
            raise ValueError("Missing speaker notes.")
    for path in (OUT/"技术报告.md",):
        if forbidden.search(path.read_text(encoding="utf-8")):
            raise ValueError("Stale placeholder or unsupported claim in report.")
    pages = {}
    for path, expected in ((paths[1], 16), (paths[2], 12)):
        doc = fitz.open(path)
        if len(doc) != expected:
            raise ValueError(f"Unexpected page count {path.name}: {len(doc)}")
        for i, page in enumerate(doc, 1):
            if len(page.get_text().strip()) < 30:
                raise ValueError(f"Unexpected empty page {path.name}:{i}")
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block["lines"]:
                    for span in line["spans"]:
                        x0, y0, x1, y1 = span["bbox"]
                        if x0 < -1 or y0 < -1 or x1 > page.rect.width+1 or y1 > page.rect.height+1:
                            raise ValueError(f"Text beyond page boundary {path.name}:{i}")
        pages[path.name] = len(doc)
    template = ROOT/"submission_source/official_template.pptx"
    with zipfile.ZipFile(template) as a, zipfile.ZipFile(paths[0]) as b:
        names = [n for n in a.namelist() if n.endswith(".xml") and n.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/"))]
        for name in names:
            if canonical(a.read(name)) != canonical(b.read(name)):
                raise ValueError("Official template component changed: "+name)
    report = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "status":"passed", "scope":"structural/text/evidence checks; independent visual review recorded separately",
        "pages":pages, "official_template_components_preserved":len(names),
        "material_facts_sha256":sha(fact_path), "files":{str(p.relative_to(ROOT)):sha(p) for p in paths},
        "images":{p.name:sha(p) for p in (OUT/"报告插图").glob("*.png")},
    }
    (ROOT/"evidence/release/materials_validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status":"passed", "pages":pages, "template_components":len(names)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
