"""Post-cleanup integrity recheck: archive agreement, packaged copies, and V5 baseline.

Regenerates evidence/release/post_cleanup_validation.json for the current release:
the archive hash must agree across the zip, package_validation.json and the sidecar;
every file inside the zip must match its SHA256.json manifest; the packaged copies of
the protected materials and the current prototype/tools sources must equal the
working tree; and the frozen V5 baseline must still verify.
"""
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_helpers import baseline_status  # noqa: E402
from build_demo_package import TOOLS  # noqa: E402

PROTECTED_MATERIALS = [
    # (working-tree source relative to demo/, path inside the archive)
    ("output/00_提交说明.txt", "00_提交说明.txt"),
    ("output/评委导览.html", "00_评委导览.html"),
    ("output/论衡_DEMO_实际编排与作者复核.mp4", "02_演示视频与运行证据/论衡_DEMO_实际编排与作者复核.mp4"),
    ("output/作者核查报告_真实任务示例.html", "02_演示视频与运行证据/作者核查报告_真实任务示例.html"),
    ("output/DEMO_作者修订审计包.json", "02_演示视频与运行证据/DEMO_作者修订审计包.json"),
    ("output/DEMO_真实SwarmFlow运行记录.json", "02_演示视频与运行证据/DEMO_真实SwarmFlow运行记录.json"),
    ("output/DEMO_多角色评审团真实运行记录.json", "02_演示视频与运行证据/DEMO_多角色评审团真实运行记录.json"),
    ("output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pptx", "03_答辩PPT/论衡LunHeng_不爱吃冻梨_DEMO答辩.pptx"),
    ("output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf", "03_答辩PPT/论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf"),
    ("output/答辩讲稿.md", "03_答辩PPT/答辩讲稿.md"),
    ("output/技术报告.pdf", "04_技术报告/技术报告.pdf"),
    ("output/技术报告.md", "04_技术报告/技术报告.md"),
    ("LICENSE", "LICENSE"),
    ("THIRD_PARTY.md", "THIRD_PARTY.md"),
]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    failures = []
    record = read(ROOT / "evidence/release/package_validation.json")
    archive = ROOT / record["archive"]
    archive_sha = sha(archive)
    if archive_sha != record["sha256"]:
        failures.append("package_validation archive hash mismatch")
    sidecar = archive.with_suffix(".zip.sha256")
    expected = sidecar.read_text(encoding="utf-8-sig").split("  ")[0].strip()
    if archive_sha != expected:
        failures.append("sidecar hash mismatch")
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            failures.append("zip CRC check failed")
        manifest = json.loads(z.read("SHA256.json"))
        names = set(z.namelist())
        if names != set(manifest) | {"SHA256.json"} or len(names) != len(set(names)):
            failures.append("zip manifest membership mismatch")
        bad = [n for n, h in manifest.items() if hashlib.sha256(z.read(n)).hexdigest() != h]
        if bad:
            failures.append(f"{len(bad)} packaged files differ from manifest: " + ", ".join(bad[:5]))
        for source_relative, packaged in PROTECTED_MATERIALS:
            source = ROOT / source_relative
            if packaged not in manifest:
                failures.append("packaged copy missing: " + packaged)
            elif hashlib.sha256(z.read(packaged)).hexdigest() != sha(source):
                failures.append("packaged copy differs from working tree: " + packaged)
    source_bound = 0
    with zipfile.ZipFile(archive) as z:
        for path in sorted((ROOT / "prototype").rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix in (".pyc", ".log"):
                continue
            relative = "01_可运行DEMO/" + path.relative_to(ROOT).as_posix()
            if relative not in manifest:
                failures.append("current source missing from package: " + relative)
                continue
            if hashlib.sha256(z.read(relative)).hexdigest() != sha(path):
                failures.append("packaged source differs from working tree: " + relative)
            source_bound += 1
        for name in TOOLS:
            path = ROOT / "tools" / name
            relative = "01_可运行DEMO/tools/" + name
            if not path.is_file() or relative not in manifest:
                failures.append("delivered tool missing: " + name)
                continue
            if hashlib.sha256(z.read(relative)).hexdigest() != sha(path):
                failures.append("delivered tool differs from working tree: " + name)
            source_bound += 1
    baseline = baseline_status(ROOT)
    if baseline["verified_files"] != 572:
        failures.append("V5 baseline changed")
    cleanup = read(ROOT / "evidence/release/cleanup_report.json")
    result = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed": not failures,
        "failures": failures,
        "archive": record["archive"],
        "archive_sha256": archive_sha,
        "archive_bytes": archive.stat().st_size,
        "archive_crc_manifest_and_sidecar_verified": not failures,
        "protected_materials_verified": len(PROTECTED_MATERIALS),
        "current_source_files_verified": source_bound,
        "current_source_files_scope": "prototype/ and tools/ working-tree files compared byte-for-byte with packaged copies",
        "submitted_v5_files_unchanged": baseline["verified_files"],
        "removed_temporary_bytes": cleanup.get("bytes"),
        "cleanup_applied": cleanup.get("applied"),
    }
    (ROOT / "evidence/release/post_cleanup_validation.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("passed", "failures", "archive_sha256", "protected_materials_verified", "current_source_files_verified")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
