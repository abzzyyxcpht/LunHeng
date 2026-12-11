"""Release integrity tests use disposable files and never rewrite real evidence."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_helpers import (baseline_status, resolve_artifact, validate_material_binding,
                             write_delivery_layout)
import release_helpers
import verify_demo_package


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReleasePackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lunheng-release-', ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'demo'
        self.root.mkdir()

    def put(self, name, value, root=None):
        path = (root or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) if isinstance(value, dict) else value, encoding='utf-8')
        return path

    def baseline(self):
        old = self.put('v5/source.py', 'unchanged', self.base)
        self.put('evidence/submitted_v5_baseline.json', {'files': {'v5/source.py': digest(old)}})
        return old

    def delivered(self):
        self.put('evidence/submitted_v5_baseline.json', {'files': {'v5/source.py': 'a' * 64}})
        write_delivery_layout(self.root)

    def materials(self):
        facts = self.put('evidence/release/material_facts.json', {'backend_tests': 1})
        paths = ['output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pptx',
                 'output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf', 'output/技术报告.pdf']
        files = {name: digest(self.put(name, name)) for name in paths}
        picture = self.put('output/报告插图/demo_task.png', 'pixels')
        record = {'status': 'passed', 'material_facts_sha256': digest(facts), 'files': files,
                  'images': {'demo_task.png': digest(picture)}}
        self.put('evidence/release/materials_validation.json', record)
        self.put('evidence/release/materials_visual_validation.json', {'status': 'passed', 'files': files})
        return record

    def test_development_baseline_requires_every_original_file(self):
        old = self.baseline()
        self.assertEqual(baseline_status(self.root)['verified_files'], 1)
        old.write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'baseline'):
            baseline_status(self.root)

    def test_missing_development_baseline_cannot_silently_pass(self):
        old = self.baseline()
        old.unlink()
        old.parent.rmdir()
        with self.assertRaises((FileNotFoundError, ValueError)):
            baseline_status(self.root)

    def test_delivered_history_is_explicitly_not_reverified(self):
        self.delivered()
        result = baseline_status(self.root)
        self.assertEqual(result['scope'], 'inherited_record_only')
        self.assertEqual(result['verified_files'], 0)
        self.assertEqual(result['recorded_files'], 1)

    def test_delivery_marker_does_not_mask_present_development_tampering(self):
        old = self.baseline()
        write_delivery_layout(self.root)
        old.write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'baseline'):
            baseline_status(self.root)

    def test_altered_inherited_manifest_is_rejected(self):
        self.delivered()
        self.put('evidence/submitted_v5_baseline.json', {'files': {'v5/source.py': 'b' * 64}})
        with self.assertRaisesRegex(ValueError, 'baseline'):
            baseline_status(self.root)

    def test_delivered_video_resolves_without_duplicate_output(self):
        self.delivered()
        name = '论衡_DEMO_实际编排与作者复核.mp4'
        target = self.put('02_演示视频与运行证据/' + name, 'video', self.base)
        self.assertEqual(resolve_artifact(self.root, 'output/' + name), target)
        self.assertFalse((self.root / 'output').exists())

    def test_newly_rebuilt_local_output_takes_precedence(self):
        self.delivered()
        self.put('04_技术报告/技术报告.pdf', 'old', self.base)
        new = self.put('output/技术报告.pdf', 'rebuilt')
        self.assertEqual(resolve_artifact(self.root, 'output/技术报告.pdf'), new)

    def test_artifact_lookup_rejects_path_escape(self):
        self.delivered()
        with self.assertRaises(ValueError):
            resolve_artifact(self.root, '../../secret')
        marker = json.loads((self.root / 'evidence/delivery_layout.json').read_text(encoding='utf-8'))
        marker['artifacts']['output/技术报告.pdf'] = '../../secret'
        self.put('evidence/delivery_layout.json', marker)
        with self.assertRaises(ValueError):
            resolve_artifact(self.root, 'output/技术报告.pdf')

    def test_current_materials_and_visual_review_are_accepted(self):
        self.materials()
        self.assertEqual(validate_material_binding(self.root)['status'], 'passed')

    def test_facts_changed_since_material_validation_are_rejected(self):
        self.materials()
        self.put('evidence/release/material_facts.json', {'backend_tests': 2})
        with self.assertRaisesRegex(ValueError, 'facts'):
            validate_material_binding(self.root)

    def test_document_changed_after_validation_is_rejected(self):
        self.materials()
        self.put('output/技术报告.pdf', 'edited')
        with self.assertRaisesRegex(ValueError, 'material'):
            validate_material_binding(self.root)

    def test_stale_visual_review_is_rejected(self):
        self.materials()
        self.put('evidence/release/materials_visual_validation.json', {'status': 'passed', 'files': {}})
        with self.assertRaisesRegex(ValueError, 'visual'):
            validate_material_binding(self.root)

    def test_replaced_report_image_is_rejected(self):
        self.materials()
        self.put('output/报告插图/demo_task.png', 'replacement')
        with self.assertRaisesRegex(ValueError, 'image'):
            validate_material_binding(self.root)

    def test_windows_material_keys_match_portable_visual_keys(self):
        record = self.materials()
        record['files'] = {name.replace('/', '\\'): value for name, value in record['files'].items()}
        self.put('evidence/release/materials_validation.json', record)
        self.assertEqual(validate_material_binding(self.root)['status'], 'passed')

    def test_distributed_documents_and_images_keep_their_hash_binding(self):
        self.materials()
        self.delivered()
        for source, destination in [
            ('output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pptx', '03_答辩PPT/论衡LunHeng_不爱吃冻梨_DEMO答辩.pptx'),
            ('output/论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf', '03_答辩PPT/论衡LunHeng_不爱吃冻梨_DEMO答辩.pdf'),
            ('output/技术报告.pdf', '04_技术报告/技术报告.pdf'),
            ('output/报告插图/demo_task.png', '04_技术报告/报告插图/demo_task.png'),
        ]:
            target = self.base / destination
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(self.root / source), target)
        (self.root / 'output/报告插图').rmdir()
        (self.root / 'output').rmdir()
        self.assertEqual(validate_material_binding(self.root)['status'], 'passed')
        self.assertFalse((self.root / 'output').exists())

    def test_material_canonicalization_never_resolves_external_entities(self):
        """Template comparison must refuse entity resolution on every lxml build.

        A default parser either resolves the external entity (the classic XXE
        file read on older lxml releases) or rejects the document outright; the
        hardened parser must do neither — the reference survives unresolved and
        the referenced file's bytes never enter the comparison result.
        """
        from validate_demo_materials import canonical
        secret = self.base / 'secret.txt'
        secret.write_text('TOP-SECRET-CONTENT', encoding='utf-8')
        payload = ('<!DOCTYPE r [<!ENTITY probe SYSTEM "' + secret.as_uri() + '">]>'
                   '<r>&probe;<child a="1">t</child></r>').encode('utf-8')
        result = repr(canonical(payload))
        self.assertNotIn('TOP-SECRET-CONTENT', result)
        self.assertIn('&probe;', result)

    def test_partial_baseline_tree_cannot_claim_inherited_history(self):
        old = self.baseline()
        write_delivery_layout(self.root)
        old.unlink()
        with self.assertRaisesRegex(ValueError, 'baseline'):
            baseline_status(self.root)

    def test_package_root_whitelist_covers_the_documented_quickstart_entry(self):
        """The delivered README and submission notes promise a Python-only entry; it must ship."""
        import re
        source = (Path(__file__).resolve().parents[1] / 'build_demo_package.py').read_text(encoding='utf-8')
        match = re.search(r"for n in \[(.*?)\]:", source, re.S)
        self.assertIsNotNone(match, 'root file whitelist not found in build_demo_package.py')
        whitelisted = set(re.findall(r"'([^']+)'", match.group(1)))
        for required in ('README.md', 'LICENSE', 'THIRD_PARTY.md', '.env.example',
                         'start.ps1', 'setup.ps1', 'quickstart.py',
                         'requirements.txt', 'requirements-dev.txt',
                         'requirements-materials.txt', 'requirements-workswarm.txt'):
            self.assertIn(required, whitelisted, required + ' missing from the delivered root files')
        self.assertTrue((Path(__file__).resolve().parents[2] / 'quickstart.py').is_file(),
                        'quickstart.py must exist in the workspace to be packaged')

    def tool_record(self):
        names = ['quickstart.py', 'setup.ps1', 'start.ps1', 'tools/cleanup_release.ps1',
                 'tools/release_helpers.py', 'tools/build_demo_package.py',
                 'tools/verify_demo_package.py', 'tools/validate_demo_materials.py',
                 'tools/tests/test_cleanup_release.py',
                 'tools/tests/test_release_package.py', 'tools/tests/test_quickstart.py']
        record = {'passed': True, 'provider_calls': 0,
                  'cleanup_tool_tests': 1, 'release_tool_tests': 1, 'quickstart_tool_tests': 1,
                  'source_sha256': {name: digest(self.put(name, name)) for name in names}}
        self.put('evidence/release/release_tool_validation.json', record)
        return record

    def check_tool_record(self):
        validator = getattr(release_helpers, 'validate_release_tool_binding', None)
        self.assertTrue(callable(validator), 'Release tool evidence must bind the delivered source')
        return validator(self.root)

    def run_tool_fixtures(self, quickstart='pass'):
        record = {'cleanup_tool_tests': 1, 'release_tool_tests': 1, 'quickstart_tool_tests': 1}
        for name in ('cleanup_release', 'release_package', 'quickstart'):
            if name == 'quickstart' and quickstart == 'missing':
                continue
            assertion = "self.fail('first-run path broken')" if name == 'quickstart' and quickstart == 'fail' else 'self.assertTrue(True)'
            self.put('tools/tests/test_' + name + '.py',
                     'import unittest\nclass EntryTest(unittest.TestCase):\n'
                     '    def test_entry(self):\n        ' + assertion + '\n')
        runner = getattr(verify_demo_package, 'run_release_tool_tests', None)
        self.assertTrue(callable(runner), 'Extracted validation must execute all recorded tool suites')
        def run(arguments, name):
            result = subprocess.run([sys.executable, '-B', *arguments], cwd=self.root,
                                    capture_output=True, text=True, timeout=20)
            log = result.stdout + result.stderr
            if result.returncode:
                raise RuntimeError(log)
            return log
        return runner(run, record)

    def test_package_includes_the_quickstart_regression_suite(self):
        from build_demo_package import TOOLS
        self.assertIn('tests/test_quickstart.py', TOOLS)

    def test_tool_record_binds_current_demo_relative_sources(self):
        record = self.tool_record()
        self.assertEqual(self.check_tool_record(), record)

    def test_tool_record_rejects_changed_quickstart(self):
        self.tool_record()
        self.put('quickstart.py', 'changed after test')
        with self.assertRaisesRegex(ValueError, 'tool'):
            self.check_tool_record()

    def test_tool_record_rejects_missing_quickstart_test_hash(self):
        record = self.tool_record()
        del record['source_sha256']['tools/tests/test_quickstart.py']
        self.put('evidence/release/release_tool_validation.json', record)
        with self.assertRaisesRegex(ValueError, 'tool'):
            self.check_tool_record()

    def test_tool_record_rejects_repository_relative_hash_paths(self):
        record = self.tool_record()
        record['source_sha256'] = {'demo/' + name: value for name, value in record['source_sha256'].items()}
        self.put('evidence/release/release_tool_validation.json', record)
        with self.assertRaisesRegex(ValueError, 'tool'):
            self.check_tool_record()

    def test_extracted_tool_runner_rejects_failing_quickstart(self):
        with self.assertRaisesRegex(RuntimeError, 'first-run path broken'):
            self.run_tool_fixtures('fail')

    def test_extracted_tool_runner_rejects_missing_quickstart(self):
        # Python 3.13 also rejects an empty discovery with a nonzero exit code.
        with self.assertRaisesRegex((ValueError, RuntimeError), 'quickstart|NO TESTS RAN'):
            self.run_tool_fixtures('missing')

    def test_extracted_tool_runner_reports_all_three_suites(self):
        self.assertEqual(self.run_tool_fixtures(),
                         {'cleanup_tool_tests': 1, 'release_tool_tests': 1, 'quickstart_tool_tests': 1})

    def runtime_records(self):
        paths = ['prototype/server.py', 'prototype/web/index.html']
        hashes = {name: digest(self.put(name, name)) for name in paths}
        backend = {'all_checks_passed': True, 'exit_code': 0, 'test_count': 2,
                   'source_sha256': hashes}
        self.put('evidence/release/backend_validation.json', backend)
        names = ['ui', 'revision_ui', 'counterevidence_ui', 'demo_ui', 'panel_ui', 'workbench_ui']
        groups = {'evidence/' + name + '_validation.json': 1 for name in names}
        for name in groups:
            self.put(name, {'checks_passed': 1, 'checks': ['real check'], 'browser_errors': [],
                            'provider_calls': 0, 'source_sha256': {paths[1]: hashes[paths[1]]}})
        return {'backend_tests': 2, 'ui_checks': 6, 'ui_groups': groups}, backend

    def check_runtime(self, facts):
        validator = getattr(release_helpers, 'validate_runtime_binding', None)
        self.assertTrue(callable(validator), 'Packaging must reject failed or incomplete runtime evidence')
        return validator(self.root, facts)

    def test_current_runtime_reports_bind_the_complete_source_and_counts(self):
        facts, _ = self.runtime_records()
        self.assertEqual(self.check_runtime(facts)['ui_checks'], 6)

    def test_failed_backend_report_cannot_be_packaged(self):
        facts, backend = self.runtime_records()
        backend.update(all_checks_passed=False, exit_code=1)
        self.put('evidence/release/backend_validation.json', backend)
        with self.assertRaisesRegex(ValueError, 'backend'):
            self.check_runtime(facts)

    def test_missing_backend_source_hash_cannot_be_packaged(self):
        facts, backend = self.runtime_records()
        del backend['source_sha256']['prototype/server.py']
        self.put('evidence/release/backend_validation.json', backend)
        with self.assertRaisesRegex(ValueError, 'backend'):
            self.check_runtime(facts)

    def test_new_untested_source_cannot_be_packaged(self):
        facts, _ = self.runtime_records()
        self.put('prototype/new_feature.py', 'unverified')
        with self.assertRaisesRegex(ValueError, 'backend'):
            self.check_runtime(facts)

    def test_backend_count_must_match_material_facts(self):
        facts, _ = self.runtime_records()
        facts['backend_tests'] = 99
        with self.assertRaisesRegex(ValueError, 'backend'):
            self.check_runtime(facts)

    def test_ui_errors_calls_incomplete_checks_and_hashes_are_rejected(self):
        for changes in ({'browser_errors': ['error']}, {'provider_calls': 1},
                        {'checks': []}, {'source_sha256': {}}, {'checks_passed': True}):
            with self.subTest(changes=changes):
                facts, _ = self.runtime_records()
                path = self.root / 'evidence/ui_validation.json'
                record = json.loads(path.read_text(encoding='utf-8'))
                record.update(changes)
                self.put('evidence/ui_validation.json', record)
                with self.assertRaisesRegex(ValueError, 'UI'):
                    self.check_runtime(facts)

    def test_ui_report_groups_and_total_cannot_be_omitted_or_changed(self):
        for change in ('group', 'total', 'count'):
            with self.subTest(change=change):
                facts, _ = self.runtime_records()
                if change == 'group':
                    del facts['ui_groups']['evidence/ui_validation.json']
                elif change == 'total':
                    facts['ui_checks'] = 5
                else:
                    facts['ui_groups']['evidence/ui_validation.json'] = 2
                with self.assertRaisesRegex(ValueError, 'UI'):
                    self.check_runtime(facts)

    def archive_fixture(self):
        stage = self.base / 'stage'
        source = self.put('source.py', 'new source', stage)
        manifest = {'source.py': digest(source)}
        self.put('SHA256.json', manifest, stage)
        target = self.put('submission.zip', 'previous verified archive')
        sidecar = self.put('submission.zip.sha256', 'previous checksum')
        return stage, target, sidecar, manifest

    def publish_archive(self, stage, target, manifest, **kwargs):
        writer = getattr(release_helpers, 'write_verified_archive', None)
        self.assertTrue(callable(writer), 'Verify a temporary archive before replacing the last good release')
        return writer(stage, target, manifest, **kwargs)

    def test_new_archive_refreshes_checksum_and_verifies_members(self):
        stage, target, sidecar, manifest = self.archive_fixture()
        result = self.publish_archive(stage, target, manifest)
        self.assertEqual(result['sha256'], digest(target))
        self.assertEqual(sidecar.read_text(encoding='utf-8'), digest(target) + '  submission.zip\n')
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read('source.py'), b'new source')
        self.assertFalse(list(self.root.glob('.package-*')))

    def test_manifest_failure_keeps_last_good_archive_and_checksum(self):
        stage, target, sidecar, manifest = self.archive_fixture()
        self.put('source.py', 'changed after manifest', stage)
        with self.assertRaisesRegex(ValueError, 'hash'):
            self.publish_archive(stage, target, manifest)
        self.assertEqual(target.read_text(), 'previous verified archive')
        self.assertEqual(sidecar.read_text(), 'previous checksum')
        self.assertFalse(list(self.root.glob('.package-*')))

    def test_size_limit_failure_keeps_last_good_archive_and_checksum(self):
        stage, target, sidecar, manifest = self.archive_fixture()
        with self.assertRaisesRegex(ValueError, 'size'):
            self.publish_archive(stage, target, manifest, max_bytes=1)
        self.assertEqual(target.read_text(), 'previous verified archive')
        self.assertEqual(sidecar.read_text(), 'previous checksum')

    def test_checksum_replace_failure_rolls_back_archive(self):
        stage, target, sidecar, manifest = self.archive_fixture()
        import os
        replace = os.replace
        def fail_sidecar(source, destination):
            if Path(destination) == sidecar:
                raise OSError('checksum destination locked')
            return replace(source, destination)
        with patch('os.replace', side_effect=fail_sidecar):
            with self.assertRaisesRegex(OSError, 'locked'):
                self.publish_archive(stage, target, manifest)
        self.assertEqual(target.read_text(), 'previous verified archive')
        self.assertEqual(sidecar.read_text(), 'previous checksum')


if __name__ == '__main__':
    unittest.main()
