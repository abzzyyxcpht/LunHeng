"""Resolve the delivered layout and check release bindings without model calls."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

LAYOUT = 'evidence/delivery_layout.json'
BASELINE = 'evidence/submitted_v5_baseline.json'
RELEASE_TOOL_SUITES = {
    'cleanup_tool_tests': 'test_cleanup_release.py',
    'release_tool_tests': 'test_release_package.py',
    'quickstart_tool_tests': 'test_quickstart.py',
}
RELEASE_TOOL_SOURCES = (
    'quickstart.py', 'setup.ps1', 'start.ps1', 'tools/cleanup_release.ps1',
    'tools/release_helpers.py', 'tools/build_demo_package.py', 'tools/verify_demo_package.py',
    'tools/validate_demo_materials.py',
    *('tools/tests/' + name for name in RELEASE_TOOL_SUITES.values()),
)
UI_REPORTS = tuple('evidence/' + name + '_validation.json' for name in (
    'ui', 'revision_ui', 'counterevidence_ui', 'demo_ui', 'panel_ui', 'workbench_ui'))
DECK = '论衡LunHeng_不爱吃冻梨_DEMO答辩'
ARTIFACTS = {
    'output/00_提交说明.txt': '00_提交说明.txt',
    'output/评委导览.html': '00_评委导览.html',
    **{f'output/{name}': f'02_演示视频与运行证据/{name}' for name in (
        '论衡_DEMO_实际编排与作者复核.mp4', '作者核查报告_真实任务示例.html',
        'DEMO_作者修订审计包.json', 'DEMO_真实SwarmFlow运行记录.json',
        'DEMO_多角色评审团真实运行记录.json')},
    **{f'output/{name}': f'03_答辩PPT/{name}' for name in (
        DECK + '.pptx', DECK + '.pdf', '答辩讲稿.md')},
    **{f'output/{name}': f'04_技术报告/{name}' for name in ('技术报告.pdf', '技术报告.md')},
    'output/报告插图': '04_技术报告/报告插图',
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def relative_name(name):
    """Accept old Windows evidence keys, but never absolute or escaping paths."""
    value = str(name).replace('\\', '/')
    path = PurePosixPath(value)
    if not value or path.is_absolute() or '..' in path.parts or ':' in value or path == PurePosixPath('.'):
        raise ValueError('Unsafe release path: ' + value)
    return path.as_posix()


def contained(root, name):
    root = Path(root).resolve()
    path = root.joinpath(*PurePosixPath(relative_name(name)).parts)
    if not path.resolve().is_relative_to(root):
        raise ValueError('Release path escapes its root: ' + str(name))
    return path


def delivery_layout(root):
    path = Path(root) / LAYOUT
    if not path.exists():
        return None
    value = read(path)
    if value.get('schema_version') != 1 or not isinstance(value.get('artifacts'), dict):
        raise ValueError('Invalid delivery layout')
    return value


def write_delivery_layout(root):
    """Write only into the staged source copy, never the development checkout."""
    root = Path(root)
    value = {
        'schema_version': 1,
        'artifacts': ARTIFACTS,
        'baseline_manifest_sha256': sha(root / BASELINE),
        'historical_baseline_scope': 'inherited_record_only_when_original_files_absent',
        'note': 'Original V5 files are not distributed. Their inherited hash record is not a new verification.',
    }
    target = root / LAYOUT
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    return value


def resolve_artifact(root, name):
    """Prefer rebuilt local output, otherwise resolve one distributed copy."""
    root = Path(root).resolve()
    name = relative_name(name)
    local = contained(root, name)
    if local.exists():
        return local
    layout = delivery_layout(root)
    if layout:
        mappings = {relative_name(k): relative_name(v) for k, v in layout['artifacts'].items()}
        for key in sorted(mappings, key=len, reverse=True):
            if name == key or name.startswith(key + '/'):
                suffix = name[len(key):].lstrip('/')
                destination = mappings[key] + ('/' + suffix if suffix else '')
                return contained(root.parent, destination)
    return local


def baseline_status(root):
    """Verify every original in development; explicitly label inherited records."""
    root = Path(root).resolve()
    manifest_path = root / BASELINE
    files = read(manifest_path).get('files')
    if not isinstance(files, dict) or not files:
        raise ValueError('Empty V5 baseline manifest')
    originals = [(contained(root.parent, name), expected) for name, expected in files.items()]
    layout = delivery_layout(root)
    if layout and layout.get('baseline_manifest_sha256') != sha(manifest_path):
        raise ValueError('Inherited V5 baseline manifest has changed')
    # A partially present V5 tree must never be treated as an extracted delivery.
    originals_present = any(contained(root.parent, PurePosixPath(relative_name(name)).parts[0]).exists()
                            for name in files)
    if layout and not originals_present:
        return {'scope': 'inherited_record_only', 'verified_files': 0, 'recorded_files': len(files),
                'note': 'Original V5 files are absent; inherited hashes were not rechecked against originals.'}
    for path, expected in originals:
        if not path.is_file() or sha(path) != expected:
            raise ValueError('V5 baseline missing or changed: ' + str(path))
    return {'scope': 'verified_original_files', 'verified_files': len(files), 'recorded_files': len(files),
            'note': 'Every original V5 file was checked against the submitted baseline.'}


def normalized_hashes(values, label):
    if not isinstance(values, dict):
        raise ValueError(label + ' hashes must be a dictionary')
    result = {}
    for key, value in values.items():
        key = relative_name(key)
        if key in result or not isinstance(value, str) or len(value) != 64:
            raise ValueError('Invalid or duplicate ' + label + ' hash: ' + key)
        result[key] = value
    return result


def validate_release_tool_binding(root):
    """Require current, portable evidence for every delivered release test suite."""
    root = Path(root)
    record = read(root / 'evidence/release/release_tool_validation.json')
    if record.get('passed') is not True or record.get('provider_calls') != 0:
        raise ValueError('Current release tool validation has not passed without model calls')
    for key in RELEASE_TOOL_SUITES:
        if type(record.get(key)) is not int or record[key] <= 0:
            raise ValueError('Missing or invalid release tool test count: ' + key)
    hashes = normalized_hashes(record.get('source_sha256'), 'release tool')
    if not set(RELEASE_TOOL_SOURCES).issubset(hashes):
        raise ValueError('Required release tool source hashes are missing; use DEMO-relative paths')
    for name, expected in hashes.items():
        path = contained(root, name)
        if not path.is_file() or sha(path) != expected:
            raise ValueError('Validated release tool missing or changed: ' + name)
    return record


def validate_runtime_binding(root, facts):
    """Bind every delivered source to successful checks and the published counts."""
    root = Path(root)
    source_names = {p.relative_to(root).as_posix() for p in (root / 'prototype').rglob('*')
                    if p.is_file() and p.suffix in ('.py', '.js', '.css', '.html')}
    web_names = {name for name in source_names if name.startswith('prototype/web/')}

    def check_hashes(record, required, label, exact=False):
        hashes = normalized_hashes(record.get('source_sha256'), label)
        if not required or not required.issubset(hashes) or (exact and set(hashes) != required):
            raise ValueError('Incomplete ' + label + ' source hashes')
        for name, expected in hashes.items():
            path = contained(root, name)
            if not path.is_file() or sha(path) != expected:
                raise ValueError('Validated ' + label + ' source missing or changed: ' + name)

    backend = read(root / 'evidence/release/backend_validation.json')
    if (backend.get('all_checks_passed') is not True or type(backend.get('exit_code')) is not int
            or backend['exit_code'] != 0 or type(backend.get('test_count')) is not int
            or backend['test_count'] <= 0 or type(facts.get('backend_tests')) is not int
            or facts['backend_tests'] != backend['test_count']):
        raise ValueError('Successful backend count does not match material facts')
    check_hashes(backend, source_names, 'backend', exact=True)
    groups = facts.get('ui_groups')
    if not isinstance(groups, dict) or set(groups) != set(UI_REPORTS):
        raise ValueError('Required UI report groups are missing or changed')
    total = 0
    for name in UI_REPORTS:
        report = read(root / name)
        count = report.get('checks_passed')
        checks = report.get('checks')
        if (type(count) is not int or count <= 0 or type(groups[name]) is not int
                or groups[name] != count or not isinstance(checks, list) or len(checks) != count
                or any(not isinstance(check, str) or not check for check in checks)
                or report.get('browser_errors') != [] or type(report.get('provider_calls')) is not int
                or report['provider_calls'] != 0):
            raise ValueError('Unsuccessful or incomplete UI validation: ' + name)
        check_hashes(report, web_names, 'UI')
        total += count
    if type(facts.get('ui_checks')) is not int or facts['ui_checks'] != total:
        raise ValueError('UI total does not match material facts')
    return {'backend_tests': backend['test_count'], 'ui_checks': total,
            'source_files': len(source_names)}


def write_verified_archive(stage, target, manifest, max_bytes=500 * 1024 * 1024):
    """Publish only a verified ZIP; ordinary publication errors restore the old ZIP.

    Each rename is atomic on the same filesystem. The ZIP/checksum pair is not a
    power-loss transaction; readers should always verify the sidecar before use.
    """
    stage, target = Path(stage), Path(target)
    sidecar = target.with_suffix(target.suffix + '.sha256')
    with tempfile.TemporaryDirectory(prefix='.package-', dir=target.parent) as work:
        work = Path(work)
        pending, checksum = work / 'pending.zip', work / 'pending.sha256'
        with zipfile.ZipFile(pending, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(stage).as_posix())
        if pending.stat().st_size > max_bytes:
            raise ValueError('Archive size exceeds the release limit')
        with zipfile.ZipFile(pending) as archive:
            names = archive.namelist()
            if (archive.testzip() is not None or len(names) != len(set(names))
                    or set(names) != set(manifest) | {'SHA256.json'}):
                raise ValueError('Archive CRC or manifest membership mismatch')
            if json.loads(archive.read('SHA256.json')) != manifest:
                raise ValueError('Archive manifest content changed')
            for name, expected in manifest.items():
                if hashlib.sha256(archive.read(name)).hexdigest() != expected:
                    raise ValueError('Archive source hash changed: ' + name)
        result = {'sha256': sha(pending), 'bytes': pending.stat().st_size, 'files': len(names)}
        checksum.write_text(result['sha256'] + '  ' + target.name + '\n', encoding='utf-8', newline='\n')
        previous = work / 'previous.zip'
        existed = target.exists()
        if existed:
            shutil.copy2(target, previous)
        os.replace(pending, target)
        try:
            os.replace(checksum, sidecar)
        except OSError:
            if existed:
                os.replace(previous, target)
            else:
                target.unlink()
            raise
    return result


def validate_material_binding(root):
    """Reject stale facts, documents, report figures, and visual review records."""
    root = Path(root)
    material = read(root / 'evidence/release/materials_validation.json')
    if material.get('status') != 'passed':
        raise ValueError('Current material validation has not passed')
    if material.get('material_facts_sha256') != sha(root / 'evidence/release/material_facts.json'):
        raise ValueError('Material facts changed after material validation')
    files = normalized_hashes(material.get('files'), 'material')
    required = {f'output/{DECK}.pptx', f'output/{DECK}.pdf', 'output/技术报告.pdf'}
    if not required.issubset(files):
        raise ValueError('Required material hashes are missing')
    for name, expected in files.items():
        if sha(resolve_artifact(root, name)) != expected:
            raise ValueError('Validated material changed: ' + name)
    images = normalized_hashes(material.get('images'), 'image')
    for name, expected in images.items():
        if '/' in name or sha(resolve_artifact(root, 'output/报告插图/' + name)) != expected:
            raise ValueError('Validated report image changed: ' + name)
    image_dir = resolve_artifact(root, 'output/报告插图')
    if {p.name for p in image_dir.glob('*.png')} != set(images):
        raise ValueError('Report image list changed after validation')
    visual = read(root / 'evidence/release/materials_visual_validation.json')
    if visual.get('status') != 'passed':
        raise ValueError('Current visual review has not passed')
    visual_files = normalized_hashes(visual.get('files'), 'visual')
    if not required.issubset(visual_files):
        raise ValueError('Required visual review hashes are missing')
    for name, expected in visual_files.items():
        if name not in files or expected != files[name]:
            raise ValueError('Stale visual review: ' + name)
    return material
