"""多文件 LaTeX 源工程的安全读取与引用顺序。"""
import hashlib
import io
import stat
import unittest
import warnings
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from prototype.latex_project import load_latex_project


MAIN = (
    '\\documentclass{article}\n\\begin{document}\n'
    '\\input{chapters/intro}\n'
    '\\include{tables/main}\n'
    '\\subfile{appendix/proof.tex}\n'
    '\\end{document}\n'
)


def archive(files, *, transform=None):
    buffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        with ZipFile(buffer, 'w', compression=ZIP_DEFLATED) as bundle:
            for name, text in files.items():
                if isinstance(text, bytes):
                    data = text
                else:
                    data = text.encode('utf-8')
                if transform:
                    info = transform(name, data)
                    if info is not None:
                        bundle.writestr(info, data)
                        continue
                bundle.writestr(name, data)
    return buffer.getvalue()


class ProjectReadingTests(unittest.TestCase):
    def test_nested_relative_includes_have_stable_depth_first_order(self):
        content = archive({
            'main.tex': MAIN,
            'chapters/intro.tex': '引言\n\\input{../shared/detail}\n',
            'shared/detail.tex': '共享细节\n',
            'tables/main.tex': '结果表\n',
            'appendix/proof.tex': '附录\n',
            'unreferenced.tex': '不应读取\n',
        })
        result = load_latex_project('paper.zip', content)
        self.assertEqual(result['main'], 'main.tex')
        self.assertEqual([source['path'] for source in result['sources']], [
            'main.tex', 'chapters/intro.tex', 'shared/detail.tex',
            'tables/main.tex', 'appendix/proof.tex',
        ])
        self.assertEqual(result['includes'], [
            {'parent': 'main.tex', 'target': 'chapters/intro.tex', 'command': 'input'},
            {'parent': 'chapters/intro.tex', 'target': 'shared/detail.tex', 'command': 'input'},
            {'parent': 'main.tex', 'target': 'tables/main.tex', 'command': 'include'},
            {'parent': 'main.tex', 'target': 'appendix/proof.tex', 'command': 'subfile'},
        ])
        source = result['sources'][1]
        self.assertEqual(source['sha256'], hashlib.sha256(source['text'].encode()).hexdigest())

    def test_commented_includes_and_duplicate_references_are_not_cycles(self):
        content = archive({
            'main.tex': ('\\begin{document}\n% \\input{missing}\n'
                         '\\input{part}\n\\input{part.tex}\n\\end{document}\n'),
            'part.tex': '同一部分\n',
        })
        result = load_latex_project('paper.zip', content)
        self.assertEqual([source['path'] for source in result['sources']], ['main.tex', 'part.tex'])
        self.assertEqual([edge['target'] for edge in result['includes']], ['part.tex', 'part.tex'])

    def test_subfile_child_document_does_not_create_a_second_main(self):
        content = archive({
            'main.tex': '\\begin{document}\n\\subfile{appendix/proof}\n\\end{document}\n',
            'appendix/proof.tex': '\\begin{document}\n附录证明\n\\end{document}\n',
        })
        result = load_latex_project('paper.zip', content)
        self.assertEqual(result['main'], 'main.tex')
        self.assertEqual([source['path'] for source in result['sources']], ['main.tex', 'appendix/proof.tex'])

    def test_referenced_non_tex_text_file_is_read(self):
        content = archive({
            'main.tex': '\\begin{document}\n\\input{fragments/result.inc}\n\\end{document}\n',
            'fragments/result.inc': '结果为 91.4%。\n',
        })
        result = load_latex_project('paper.zip', content)
        self.assertEqual([source['path'] for source in result['sources']], ['main.tex', 'fragments/result.inc'])
        self.assertEqual(result['sources'][1]['text'], '结果为 91.4%。\n')

    def test_archive_member_paths_are_rejected(self):
        for name in ('/absolute.tex', '../escape.tex', '..\\escape.tex', 'C:/drive.tex', 'a//b.tex'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    load_latex_project('paper.zip', archive({name: 'x', 'main.tex': MAIN}))

    def test_case_insensitive_duplicate_members_are_rejected(self):
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({'main.tex': MAIN, 'MAIN.tex': 'duplicate'}))

    def test_encrypted_and_symbolic_link_members_are_rejected(self):
        def encrypted(name, data):
            if name == 'main.tex':
                info = ZipInfo(name)
                info.flag_bits = 1
                return info
            return None

        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({'main.tex': MAIN}, transform=encrypted))

        def linked(name, data):
            if name == 'main.tex':
                info = ZipInfo(name)
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                return info
            return None

        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({'main.tex': MAIN}, transform=linked))

    def test_non_utf8_source_is_rejected(self):
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({'main.tex': b'\xff\xfe\x00'}))

    def test_unbraced_and_dynamic_includes_are_rejected_not_silently_ignored(self):
        for source in ('\\begin{document}\n\\input chapters/missing\n\\end{document}\n',
                       '\\begin{document}\n\\input\\chaptermacro\n\\end{document}\n'):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, '不支持'):
                load_latex_project('paper.zip', archive({'main.tex': source}))

    def test_missing_include_and_cycle_are_rejected(self):
        with self.assertRaisesRegex(ValueError, '引用'):
            load_latex_project('paper.zip', archive({'main.tex': MAIN}))
        cyclic = '\\begin{document}\n\\input{other}\n\\end{document}\n'
        with self.assertRaisesRegex(ValueError, '循环'):
            load_latex_project('paper.zip', archive({
                'main.tex': cyclic,
                'other.tex': '\\input{main.tex}\n',
            }))

    def test_main_document_must_be_unambiguous(self):
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({'main.tex': '没有 document 环境'}))
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({
                'main.tex': '\\begin{document}\nA\n\\end{document}\n',
                'other.tex': '\\begin{document}\nB\n\\end{document}\n',
            }))

    def test_file_count_text_size_compression_and_depth_are_bounded(self):
        too_many = {'main.tex': MAIN}
        too_many.update({f'unused/{index}.tex': '' for index in range(256)})
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive(too_many))

        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({
                'main.tex': '\\begin{document}\n\\input{large}\n\\end{document}\n',
                'large.tex': 'a' * 600001,
            }))
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive({
                'main.tex': '\\begin{document}\n\\input{compressed}\n\\end{document}\n',
                'compressed.tex': 'a' * 100000,
            }))

        deep = {'main.tex': '\\begin{document}\n\\input{f0}\n\\end{document}\n'}
        for index in range(33):
            deep[f'f{index}.tex'] = f'\\input{{f{index + 1}}}\n'
        deep['f33.tex'] = '过深\n'
        with self.assertRaises(ValueError):
            load_latex_project('paper.zip', archive(deep))


if __name__ == '__main__':
    unittest.main()
