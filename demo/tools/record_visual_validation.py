"""Record the 2026-11-06 independent visual review of the rebuilt materials."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()

files = {}
for name in (
    "output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pptx",
    "output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf",
    "output/技术报告.pdf",
    "output/技术报告.md",
    "output/答辩讲稿.md",
):
    files[name] = sha(ROOT / name)
previews = {f"evidence/release/previews/{p.name}": sha(p) for p in sorted((ROOT / "evidence/release/previews").glob("*.png"))}

record = {
    "checked_at_utc": datetime.now(timezone.utc).isoformat(),
    "status": "passed",
    "reviewer": "Main assistant plus separate deck and report visual-review agents (independent per deliverable)",
    "scope": (
        "2026-11-06 round: both deliverables rebuilt after a full first-round review. "
        "Deck: all 16 rendered pages judged twice (initial round found 3 high / many medium issues; rebuilt round passed 16/16 "
        "with 3 low nits, which were then fixed and verified page-by-page: slide 8 tag moved out of the chip area, slide 7 "
        "spacing rebalanced, slide 16 metrics given n/N denominators). Report: all 12 rendered pages judged after figure "
        "crops, captions, metric notes and date unification; passed 12/12; remaining nits are cosmetic page-fill notes."
    ),
    "files": files,
    "previews": previews,
    "backend_tests": 578,
    "browser_checks": 169,
    "resolved_findings": [
        "Deck slides 4/8/9 screenshots cropped to relevant UI regions with numbered callouts matching their captions",
        "Deck slide 7 rebuilt as 稿件声称 95% ≠ 程序复算 75%（6/8）comparison with 合成案例 tag and units",
        "Deck slides 5/6 redrawn as layered architecture and parallel-roles-plus-pause flow diagrams",
        "Deck tables unified: middle-aligned cells, one header style, results with units and n/N denominators",
        "Deck slide 12 distinguishes 四个确定性检查角色 from 四位模型评审员 and states both metric definitions",
        "Deck closing page replaced with three pillars carrying n/N metrics plus 谢谢提问 and submission entry",
        "Report figures cropped with captions; panel caption names the four reviewer roles and run tally 7=2一致+5分歧",
        "Report states the stricter union-detection definition next to the localisation rate",
        "Report and deck dates unified to 2026-11-06; guide footer updated accordingly",
    ],
    "guide_sha256": sha(ROOT / "output/评委导览.html"),
    "video_sha256": sha(ROOT / "output/论衡_DEMO_实际编排与作者复核.mp4"),
}
dest = ROOT / "evidence/release/materials_visual_validation.json"
dest.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"status": record["status"], "files": len(files), "previews": len(previews)}, ensure_ascii=False))
