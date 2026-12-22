from __future__ import annotations

import io
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from tools.verify_v8_final_submission import (
    FORBIDDEN_SUBSTRINGS,
    EXPECTED_RELATIVE_FILES,
    build_minimal_test_mp4_for_test,
    mp4_duration_seconds,
    verify_package_dir,
    verify_submission_zip,
)


def _write_fake_pptx(path: Path, slide_count: int = 18, cover_text: str = '论衡 LunHeng · V8.0.0') -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for i in range(1, slide_count + 1):
            text = cover_text if i == 1 else f'第 {i} 页 openJiuwen Workflow 7 套 Hub 正式上架 PR #4129 已合并 30 分钟长稳'
            xml = f'<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="p" xmlns:a="a"><a:t>{text}</a:t></p:sld>'
            z.writestr(f'ppt/slides/slide{i}.xml', xml)


class VerifyV8FinalSubmissionTests(unittest.TestCase):
    def _make_package(self, root: Path) -> Path:
        pkg = root / 'DEMO-不爱吃冻梨队-论衡'
        (pkg / 'docs').mkdir(parents=True)
        (pkg / 'demo').mkdir()
        (pkg / 'ecosystem').mkdir()
        (pkg / 'presentation').mkdir()
        (pkg / 'README.md').write_text(
            '# 论衡 LunHeng V8.0.0\n仓库：https://github.com/abzzyyxcpht/LunHeng\n', encoding='utf-8'
        )
        (pkg / 'docs' / 'architecture.md').write_text('架构 openJiuwen Workflow', encoding='utf-8')
        (pkg / 'docs' / 'technical_solution.md').write_text('技术方案 8.0.0', encoding='utf-8')
        (pkg / 'docs' / 'deployment.md').write_text(
            'python -m prototype.server --port 8765 --engine openjiuwen-workflow\n'
            'https://github.com/abzzyyxcpht/LunHeng/releases/tag/v8.0.0\n'
            'LunHeng-v8.0.0-Windows-x64-Portable.zip\nLunHeng-v8.0.0-Windows-x64-Setup.exe\n',
            encoding='utf-8',
        )
        (pkg / 'demo' / 'demo_video.mp4').write_bytes(build_minimal_test_mp4_for_test(174.0))
        hub_links = ' '.join(f'https://agentichub.openjiuwen.com/skills/id{i}' for i in range(7))
        (pkg / 'ecosystem' / 'ecosystem_report.md').write_text('7 套已正式上架 APPROVED PR #4129 已合并 #3731 ' + hub_links, encoding='utf-8')
        _write_fake_pptx(pkg / 'presentation' / 'defense.pptx')
        return pkg

    def test_mp4_duration_parser_handles_version0_and_version1(self):
        self.assertAlmostEqual(mp4_duration_seconds(build_minimal_test_mp4_for_test(174.0)), 174.0, places=2)
        data = bytearray(build_minimal_test_mp4_for_test(175.0, version=1))
        self.assertAlmostEqual(mp4_duration_seconds(bytes(data)), 175.0, places=2)

    def test_clean_synthetic_package_passes_without_media_decode(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = self._make_package(Path(td))
            report = verify_package_dir(pkg, run_media_decode=False)
            self.assertTrue(report['passed'], report['errors'])
            zpath = Path(td) / 'DEMO-不爱吃冻梨队-论衡.zip'
            with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
                for f in sorted(pkg.rglob('*')):
                    if f.is_file():
                        z.write(f, f.relative_to(pkg.parent).as_posix())
            zrep = verify_submission_zip(zpath, run_media_decode=False)
            self.assertTrue(zrep['passed'], zrep['errors'])

    def test_stale_flags_v7_cover_extra_source_and_overlong_video_fail(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = self._make_package(Path(td))
            dep = pkg / 'docs' / 'deployment.md'
            dep.write_text(dep.read_text(encoding='utf-8') + '\n--mode offline-rules\n', encoding='utf-8')
            _write_fake_pptx(pkg / 'presentation' / 'defense.pptx', cover_text='论衡 Flagship V7')
            (pkg / 'demo' / 'demo_video.mp4').write_bytes(build_minimal_test_mp4_for_test(185.0))
            (pkg / 'source.py').write_text('print(1)', encoding='utf-8')
            rep = verify_package_dir(pkg, run_media_decode=False)
            self.assertFalse(rep['passed'])
            joined = '\n'.join(rep['errors'])
            self.assertIn('--mode offline-rules', joined)
            self.assertIn('Flagship V7', joined)
            self.assertIn('180', joined)
            self.assertTrue(any('source.py' in e for e in rep['errors']))


if __name__ == '__main__':
    unittest.main()
