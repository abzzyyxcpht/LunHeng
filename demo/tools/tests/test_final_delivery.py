"""决赛稳定性与正式包硬门槛。"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import tools.assemble_final_submission as final_assembly
from tools.assemble_final_submission import assemble, source_material
from tools.media import ffmpeg_binary
from tools.record_final_web import narration_hold_ms
from tools.verify_final_submission import require_repository_url, validate_file_set
from tools.windows_desktop.soak_release import passing


class FinalDeliveryTests(unittest.TestCase):
    def test_soak_requires_full_duration_two_judges_and_no_failures(self):
        self.assertTrue(passing(1800, 1800, {'a', 'b'}, [], True))
        self.assertFalse(passing(1800, 1799, {'a', 'b'}, [], True))
        self.assertFalse(passing(1800, 1800, {'a'}, [], True))
        self.assertFalse(passing(1800, 1800, {'a', 'b'}, ['failed'], True))
        self.assertFalse(passing(1800, 1800, {'a', 'b'}, [], False))

    def test_repository_url_is_required_before_formal_release(self):
        self.assertEqual(require_repository_url('https://github.com/example/lunheng'),
                         'https://github.com/example/lunheng')
        for value in (None, '', '<待填写>', 'https://example.com/lunheng', 'not-a-url'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                require_repository_url(value)

    def test_every_text_material_source_exists_for_official_nested_path(self):
        for name in ('docs/architecture.md', 'docs/technical_solution.md', 'docs/deployment.md',
                     'ecosystem/ecosystem_report.md', 'README.md'):
            self.assertTrue(source_material(name).is_file(), name)

    def test_materials_use_final_acceptance_metrics(self):
        technical = source_material('docs/technical_solution.md').read_text(encoding='utf-8')
        for value in ('767', '116', '177', '1801.403', '707'):
            self.assertIn(value, technical)
        self.assertNotIn('758 项后端', technical)
        self.assertNotIn('691 轮', technical)
        readme = source_material('README.md').read_text(encoding='utf-8')
        self.assertIn('## 七、团队介绍', readme)

    def test_default_media_are_current_root_artifacts(self):
        self.assertEqual(final_assembly.DEFAULT_VIDEO.name, '论衡演示视频.mp4')
        self.assertEqual(final_assembly.DEFAULT_DECK.name, '论衡答辩PPT.pptx')
        self.assertEqual(final_assembly.FINAL_SOAK.name, 'soak-30min-final.json')

    def test_presentation_reads_the_latest_final_soak(self):
        source = (Path(__file__).parents[1] / 'build_final_materials.py').read_text(encoding='utf-8')
        self.assertIn('evidence/click-stability/after/soak-30min-final.json', source)
        self.assertNotIn('soak_30min_final6.json', source)
        soak = json.loads((Path(__file__).parents[2] /
                           'evidence/click-stability/after/soak-30min-final.json').read_text(encoding='utf-8'))
        self.assertEqual(soak['cycles'], 707)
        self.assertAlmostEqual(soak['elapsed_seconds'], 1801.403, places=3)
        self.assertEqual(soak['errors'], [])

    def test_presentation_uses_mutated_project_counts(self):
        from prototype.ingest import ingest_document
        from prototype.latex_project import load_latex_project
        source = (Path(__file__).parents[1] / 'build_final_materials.py').read_text(encoding='utf-8')
        archive = Path(__file__).parents[2] / 'prototype/data/real_sources/dev/2105-03011/mutated.zip'
        project = load_latex_project(archive.name, archive.read_bytes())
        ingested = ingest_document(archive.name, archive.read_bytes())
        counts = (len(project['sources']), len(ingested['document']['manuscript']['paragraphs']),
                  ingested['provenance']['table_count'])
        self.assertEqual(counts, (10, 92, 6))
        self.assertIn('10 个实际引用源文件、92 个段落、6 张表格', source)
        self.assertNotIn('9 个实际引用源文件、90 个段落、5 张表格', source)

    def test_deployment_does_not_promise_unverified_cross_platform_installers(self):
        deployment = source_material('docs/deployment.md').read_text(encoding='utf-8')
        self.assertNotIn('或支持 Python 的 Linux/macOS', deployment)
        self.assertIn('Windows 10/11 x64', deployment)
        self.assertIn('不提供 Linux/macOS 一键安装承诺', deployment)

    def test_full_assembly_rechecks_an_independently_extracted_zip(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            base = root / 'base'
            materials = base / 'materials'
            materials.mkdir(parents=True)
            (materials / 'demo_video.mp4').write_bytes(b'video-fixture')
            (base / 'desktop-evidence').mkdir()
            with ZipFile(materials / 'defense.pptx', 'w') as package:
                for index in range(10):
                    package.writestr(f'ppt/slides/slide{index + 1}.xml', '<xml/>')

            def fake_read(path):
                if 'soak' in str(path):
                    return {'requested_seconds': 1800, 'elapsed_seconds': 1801.403,
                            'cycles': 707, 'judges': ['评委 A', '评委 B'],
                            'launcher_alive_at_end': True, 'errors': []}
                return {'dimensions': [1920, 1080], 'seconds': 41.0}

            remote = subprocess.CompletedProcess([], 0, b'refs/heads/main\tabc\n', b'')
            with (patch('tools.assemble_final_submission.subprocess.run', return_value=remote),
                  patch('tools.assemble_final_submission._read', side_effect=fake_read),
                  patch('tools.assemble_final_submission._video', create=True, return_value={
                      'width': 1920, 'height': 1080, 'seconds': 41.0, 'bytes': 100,
                      'full_decode': True}),
                  patch('tools.verify_final_submission._video', return_value={
                      'width': 1920, 'height': 1080, 'seconds': 41.0, 'bytes': 100,
                      'full_decode': True}),
                  patch('tools.verify_final_submission._play_video', return_value=True)):
                result = assemble('https://github.com/example/lunheng', base=base,
                                  destination=root / 'delivery')
            self.assertTrue(result['verification']['independent_extract_verified'])
            readme = (root / 'delivery' / 'DEMO-不爱吃冻梨队-论衡' / 'README.md').read_text(encoding='utf-8')
            self.assertNotIn('。。', readme)
            with ZipFile(result['archive']) as package:
                self.assertIsNone(package.testzip())
                self.assertEqual(len(package.namelist()), 7)

    def test_narration_hold_covers_voice_then_leaves_a_short_reading_tail(self):
        self.assertEqual(narration_hold_ms(4.0), 4600)
        self.assertEqual(narration_hold_ms(0.2), 2500)

    def test_ffmpeg_resolves_from_an_installed_media_runtime(self):
        found = Path(ffmpeg_binary())
        self.assertTrue(found.is_file(), found)
        self.assertIn('ffmpeg', found.name.lower())

    def test_official_file_set_contains_no_bundled_source_archive(self):
        expected = {
            'README.md', 'docs/architecture.md', 'docs/technical_solution.md', 'docs/deployment.md',
            'demo/demo_video.mp4', 'ecosystem/ecosystem_report.md', 'presentation/defense.pptx',
        }
        self.assertEqual(validate_file_set(expected), expected)
        with self.assertRaises(ValueError):
            validate_file_set(expected - {'README.md'})
        with self.assertRaises(ValueError):
            validate_file_set(expected | {'source/project.zip'})


if __name__ == '__main__':
    unittest.main()
