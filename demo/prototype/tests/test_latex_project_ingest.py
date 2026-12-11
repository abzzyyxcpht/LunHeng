"""真实多文件工程的核查、来源锚点、复核与旧格式兼容。"""
import io
import json
import unittest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from prototype import engine
from prototype.audit_io import import_audit
from prototype.ingest import ingest_document
from prototype.latex_import import convert_project
from prototype.latex_project import load_latex_project


ABSTRACT = (
    'We present XNet, a lightweight attention block.\n'
    'On CIFAR-10, XNet reaches 92.4\\% test accuracy in our experiments.\n'
)
TABLE = r'''﻿\begin{table}
\caption{Accuracy (\%) on CIFAR-10.}
\begin{tabular}{lc}
\toprule
Method & Test accuracy \\
\midrule
XNet (ours) & 91.4 \\
\bottomrule
\end{tabular}
\end{table}
'''.lstrip('\ufeff')
MAIN = (
    '\\documentclass{article}\n\\usepackage{booktabs}\n'
    '\\title{A Multi-file Study}\n\\begin{document}\n'
    '\\input{sections/abstract}\n\\input{tables/results}\n\\end{document}\n'
)


def bundle(files):
    stream = io.BytesIO()
    with ZipFile(stream, 'w', compression=ZIP_DEFLATED) as package:
        for name, text in files.items():
            package.writestr(name, text.encode('utf-8'))
    return stream.getvalue()


def project_files(value='91.4'):
    return {
        'main.tex': MAIN,
        'sections/abstract.tex': ABSTRACT,
        'tables/results.tex': TABLE.replace('91.4', value),
    }


class ProjectIngestTests(unittest.TestCase):
    def test_numeric_conflict_has_file_line_and_cell_sources(self):
        result = ingest_document('paper.zip', bundle(project_files()))
        self.assertEqual(result['provenance']['extraction_method'], 'latex-source-project')
        self.assertEqual(result['provenance']['latex_reading']['source_files'],
                         ['main.tex', 'sections/abstract.tex', 'tables/results.tex'])
        self.assertEqual(len(result['provenance']['latex_reading']['includes']), 2)
        review = engine.review(result['document'])
        finding = next(item for item in review['findings'] if item['id'].startswith('ledger.table_conflict'))
        self.assertEqual(finding['status'], 'confirmed')
        locations = {anchor['source_path']: anchor for anchor in finding['anchors']}
        self.assertEqual(set(locations), {'sections/abstract.tex', 'tables/results.tex'})
        self.assertEqual(locations['sections/abstract.tex']['source_line_start'], 2)
        self.assertEqual(locations['tables/results.tex']['source_line_start'], 7)
        self.assertEqual(locations['tables/results.tex']['source_line_end'], 7)
        for anchor in finding['anchors']:
            self.assertEqual(len(anchor['source_sha256']), 64)

    def test_identical_text_in_two_files_keeps_distinct_locations(self):
        project = load_latex_project('paper.zip', bundle({
            'main.tex': ('\\begin{document}\n\\input{a}\n\\input{b}\n\\end{document}\n'),
            'a.tex': 'The shared value is 91.4\\%.\n',
            'b.tex': 'The shared value is 91.4\\%.\n',
        }))
        _, blocks, notes = convert_project(project)
        prose = [block for block in blocks if 'shared value' in block['text']]
        self.assertEqual([(block['source_path'], block['line_start']) for block in prose],
                         [('a.tex', 1), ('b.tex', 1)])
        self.assertTrue(all(block['source_sha256'] for block in prose))
        self.assertEqual(notes['includes_not_followed'], 0)
        self.assertEqual(notes['includes_followed'], 2)

    def test_omitted_trailing_cells_have_aligned_empty_sources(self):
        source = ('\\begin{document}\n\\input{table}\n\\end{document}\n')
        table = ('\\begin{table}\n\\caption{Accuracy (\\%) on CIFAR-10.}\n'
                 '\\begin{tabular}{lll}\nMethod & Val & Test \\\\\n'
                 '\\midrule\nXNet (ours) & 92.0 \\\\\n'
                 'Baseline & 90.0 & 89.0 \\\\\n\\end{tabular}\n\\end{table}\n')
        result = ingest_document('paper.zip', bundle({'main.tex': source, 'table.tex': table}))
        paragraph = next(p for p in result['document']['manuscript']['paragraphs'] if p.get('kind') == 'table')
        cells = paragraph['table']['cells']
        origins = paragraph['table']['source_cells']
        self.assertEqual([len(row) for row in cells], [3, 3, 3])
        self.assertEqual([len(row) for row in origins], [3, 3, 3])
        self.assertIsNone(origins[1][2])
        self.assertEqual(origins[1][1]['source_path'], 'table.tex')

    def test_project_uses_its_source_budget_for_real_length_manuscripts(self):
        files = {'main.tex': '\\begin{document}\n\\input{a}\n\\input{b}\n\\end{document}\n'}
        files.update({'a.tex': ' '.join(f'A{i}' for i in range(14000)),
                      'b.tex': ' '.join(f'B{i}' for i in range(14000))})
        expected = sum(len(text) for name, text in files.items() if name != 'main.tex')
        self.assertGreater(expected, 100000)
        result = ingest_document('paper.zip', bundle(files))
        self.assertEqual(sum(len(p['text']) for p in result['document']['manuscript']['paragraphs']), expected)
        self.assertEqual(result['provenance']['extraction_method'], 'latex-source-project')

    def test_include_boundaries_do_not_mix_source_files_or_lines(self):
        project = load_latex_project('paper.zip', bundle({
            'main.tex': '\\begin{document}\nBefore \\input{child} after\n\\end{document}\n',
            'child.tex': 'inside 91.4\\%\n',
        }))
        _, blocks, _ = convert_project(project)
        prose = [block for block in blocks if block['kind'] == 'prose']
        self.assertEqual([block['source_path'] for block in prose], ['main.tex', 'child.tex', 'main.tex'])
        self.assertTrue(all('source_ranges' not in block for block in prose))

    def test_report_location_prefers_the_exact_numeric_anchor(self):
        from prototype.report_export import _location
        paragraph = {'id': 'T1', 'locator': {'kind': 'tex-table', 'source_path': 'lh_audit_probe.tex',
                                             'line_start': 4, 'line_end': 13}}
        anchor = {'paragraph_id': 'T1', 'source_path': 'lh_audit_probe.tex',
                  'source_line_start': 10, 'source_line_end': 10}
        location = _location(anchor, {'T1': paragraph})
        self.assertIn('lh_audit_probe.tex', location)
        self.assertIn('第 10 行', location)
        self.assertNotIn('4—13', location)

    def test_numeric_api_preserves_exact_source_location(self):
        from prototype.numeric_evidence import numeric_evidence_for_review
        result = engine.review(ingest_document('paper.zip', bundle(project_files()))['document'])
        page = numeric_evidence_for_review(result, 'typed')
        row = next(row for row in page['rows'] if row['quote'] == '91.4')
        self.assertEqual(row['source_location']['source_path'], 'tables/results.tex')
        self.assertEqual(row['source_location']['line_start'], 7)

    def test_revision_closes_only_the_changed_numeric_conflict(self):
        initial = ingest_document('paper.zip', bundle(project_files()))
        revised = ingest_document('revised.zip', bundle(project_files('92.4')))
        result = engine.rebuttal(engine.review(initial['document']), revised['document'], '按修订表更正。')
        self.assertEqual(result['rebuttal']['closed_ids'], ['ledger.table_conflict.accuracy.test.xnet'])
        self.assertTrue(engine.verify_review(result))

    def test_single_file_shape_and_checked_in_legacy_audit_stay_compatible(self):
        result = ingest_document('single.tex', MAIN.replace('\\input{sections/abstract}', '正文')
                                 .replace('\\input{tables/results}', '').encode())
        self.assertEqual(result['provenance']['extraction_method'], 'latex-source-text')
        self.assertNotIn('source_files', result['provenance']['latex_reading'])
        self.assertTrue(all('source_path' not in paragraph['locator']
                            for paragraph in result['document']['manuscript']['paragraphs']))
        legacy = Path(__file__).resolve().parents[1] / 'data/v3_legacy_audit.json'
        session = import_audit(json.loads(legacy.read_text(encoding='utf-8')))
        self.assertEqual(session['semantic']['schema_version'], 'lunheng.semantic.v3')

    def test_missing_include_is_an_atomic_value_error(self):
        with self.assertRaisesRegex(ValueError, '引用'):
            ingest_document('paper.zip', bundle({'main.tex': MAIN}))


if __name__ == '__main__':
    unittest.main()
