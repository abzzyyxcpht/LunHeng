"""LaTeX sources and Markdown pipe tables become prose, headings and checkable table paragraphs."""
import unittest
from pathlib import Path

from prototype.claim_ledger import build_ledger
from prototype.ingest import ingest_document
from prototype.latex_import import MATH_PLACEHOLDER, convert
from prototype.tables import validate_table

DATA = Path(__file__).resolve().parents[1] / 'data'


def tex(body, preamble=''):
    return ('\\documentclass{article}\n' + preamble + '\\begin{document}\n' + body + '\n\\end{document}\n').encode()


def paragraphs(result):
    return result['document']['manuscript']['paragraphs']


def texts(blocks, kind='prose'):
    return [block['text'] for block in blocks if block['kind'] == kind]


class ShowcaseImportTests(unittest.TestCase):
    def setUp(self):
        self.result = ingest_document('latex_showcase.tex', (DATA / 'latex_showcase.tex').read_bytes())
        self.rows = paragraphs(self.result)

    def test_structure_title_and_line_locators(self):
        manuscript = self.result['document']['manuscript']
        self.assertEqual(manuscript['title'], 'XNet: Lightweight Attention for Small-Image Classification')
        kinds = [p.get('kind', 'prose') for p in self.rows]
        self.assertEqual(kinds.count('table'), 2)
        self.assertEqual(kinds.count('heading'), 6)
        self.assertEqual(kinds.count('reference'), 2)
        abstract = next(p for p in self.rows if p['id'] == 'PG1-P1')
        self.assertIn('XNet reaches 92.4% test accuracy', abstract['text'])
        self.assertEqual((abstract['locator']['kind'], abstract['locator']['line_start'], abstract['locator']['line_end']),
                         ('tex-lines', 15, 18))
        source = (DATA / 'latex_showcase.tex').read_text(encoding='utf-8').splitlines()
        self.assertIn('92.4', source[abstract['locator']['line_start'] + 1])
        table = next(p for p in self.rows if p['id'] == 'PG1-T2')
        self.assertEqual(table['locator']['kind'], 'tex-table')
        self.assertTrue(source[table['locator']['line_start'] - 1].lstrip().startswith('\\begin{table}'))
        self.assertTrue(source[table['locator']['line_end'] - 1].lstrip().startswith('\\end{table}'))

    def test_comments_authors_and_display_math_are_not_read(self):
        everything = ' '.join(p['text'] for p in self.rows)
        self.assertNotIn('93.1', everything)
        self.assertNotIn('Anonymous', everything)
        self.assertIn(MATH_PLACEHOLDER, everything)
        self.assertNotIn('\\', everything)
        self.assertEqual(self.result['provenance']['latex_reading']['macros_substituted'], 10)

    def test_provenance_warnings_and_references(self):
        provenance = self.result['provenance']
        self.assertEqual((provenance['media_type'], provenance['extraction_method'], provenance['table_count']),
                         ('application/x-tex', 'latex-source-text', 2))
        self.assertTrue(any('未编译、未执行' in warning for warning in self.result['warnings']))
        self.assertEqual(self.result['document']['references'],
                         [{'id': 'R1', 'doi': '10.1109/cvpr.2016.90', 'paragraph_id': 'PG1-B1'}])

    def test_tables_render_with_merged_header_cells(self):
        table = next(p for p in self.rows if p['id'] == 'PG1-T2')
        self.assertEqual(table['text'].splitlines(),
                         ['表 2\u3000Accuracy (%) on CIFAR-10. Best results in bold.', 'Method | Accuracy', ' | Val | Test',
                          'ResNet-50 | 90.1 | 89.0', 'MobileNetV2 | 88.7 | 87.9', 'XNet (ours) | 92.3 | 91.4'])
        grid = validate_table(table)
        self.assertEqual((table['table']['header_rows'], table['table']['label_columns']), (2, 1))
        self.assertEqual(grid[0], ['Method', 'Accuracy', 'Accuracy'])
        self.assertEqual(table['table']['cells'][0][1], table['table']['cells'][0][2])
        # The multirow "Method" continues into the second header row.
        self.assertEqual(table['table']['cells'][1][0], table['table']['cells'][0][0])
        self.assertEqual(grid[4], ['XNet (ours)', '92.3', '91.4'])
        self.assertEqual(table['table']['label'], 'tab:main')


class ConverterTests(unittest.TestCase):
    maxDiff = None

    def prose(self, body, preamble=''):
        _, blocks, notes = convert(tex(body, preamble).decode())
        return texts(blocks), notes

    def test_inline_commands_and_mathematics(self):
        found, _ = self.prose('We report \\textbf{95.3\\%} accuracy~\\cite{a,b} with $p<0.05$ and '
                              '$92.1 \\pm 0.3$ on \\emph{SST-2}---see \\url{https://x.org} or \\href{https://y.org}{here}.'
                              ' Caf\\\'e da\\"o \\(n=500\\) items\\footnote{Rounded.}.')
        self.assertEqual(found, ['We report 95.3% accuracy [a, b] with p<0.05 and 92.1 ± 0.3 on SST-2—see https://x.org '
                                 'or here. Cafe dao n=500 items（脚注：Rounded.）.'])

    def test_references_resolve_like_latex(self):
        body = ('\\section{Intro}\\label{sec:intro}\nSee Table~\\ref{tab:x}, \\autoref{tab:x} and Section~\\ref{sec:intro}; '
                'missing \\ref{nope}.\n\n\\begin{table}\\caption{T}\\label{tab:x}\\begin{tabular}{ll}a & b\\\\\n'
                '\\end{tabular}\\end{table}')
        found, _ = self.prose(body)
        self.assertEqual(found, ['See Table 1, Table 1 and Section 1; missing ??.'])

    def test_display_math_lists_and_unknown_commands(self):
        found, notes = self.prose('Before\n\\begin{equation} a = 0.97 \\end{equation}\nafter \\[ x = 3 \\] end.\n\n'
                                  '\\begin{itemize}\\item First 1\\item Second \\mystery{kept}\\end{itemize}')
        self.assertEqual(found, [f'Before {MATH_PLACEHOLDER} after {MATH_PLACEHOLDER} end.', '• First 1', '• Second kept'])
        self.assertEqual(notes['unknown'], {'mystery': 1})
        self.assertNotIn('0.97', ' '.join(found))

    def test_only_zero_argument_text_macros_are_substituted(self):
        found, notes = self.prose('\\ours{} uses \\bold{x} and \\sys.', '\\newcommand{\\ours}{XNet}\\newcommand{\\bold}[1]'
                                  '{\\textbf{#1}}\\def\\sys{LunHeng}\n')
        self.assertEqual(found, ['XNet uses x and LunHeng.'])
        self.assertEqual(notes['macros_substituted'], 2)

    def test_tabular_variants_and_rules(self):
        body = ('\\begin{table*}\\caption{Two parts}\\resizebox{\\linewidth}{!}{\\begin{tabular*}{\\linewidth}{@{}ll@{}}'
                '\\hline A & B \\\\ \\hline 1 & 2 \\\\ \\hline\\end{tabular*}}'
                '\\begin{tabularx}{\\linewidth}{XX} C & D \\\\[2pt] 3 & 4 \\end{tabularx}\\end{table*}\n\n'
                '\\begin{tabular}{cc} \\multicolumn{2}{c}{Head} \\\\ x & 5 \\end{tabular}')
        _, blocks, _ = convert(tex(body).decode())
        tables = [block for block in blocks if block['kind'] == 'table']
        self.assertEqual([(t['number'], t['header_rows']) for t in tables], [('1a', 1), ('1b', None), ('（未编号）', None)])
        self.assertEqual(tables[0]['rows'], [[('A', 1), ('B', 1)], [('1', 1), ('2', 1)]])
        self.assertEqual(tables[2]['rows'][0], [('Head', 2)])


class IngestBoundaryTests(unittest.TestCase):
    def test_rejects_bad_encoding_and_control_characters(self):
        for body in (b'\xff\xfe\\begin{document}', b'\\begin{document}a\x00b\\end{document}'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                ingest_document('paper.tex', body)

    def test_warns_about_inputs_bibliography_files_and_missing_document(self):
        result = ingest_document('paper.tex', tex('Text \\input{sec/intro} here.\\bibliography{refs}'))
        joined = ' '.join(result['warnings'])
        self.assertIn('未读取被引用的文件', joined)
        self.assertIn('.bib', joined)
        fragment = ingest_document('fragment.tex', b'Just a fragment with 3 numbers.')
        self.assertIn('\\begin{document}', ' '.join(fragment['warnings']))
        self.assertEqual(paragraphs(fragment)[0]['text'], 'Just a fragment with 3 numbers.')

    def test_size_limit(self):
        with self.assertRaisesRegex(ValueError, '600000'):
            ingest_document('big.tex', b'%' * 600001)

    def test_pandoc_row_separators_and_grouped_cells_keep_their_grid(self):
        source = (r'\begin{tabular}{ll}\toprule {Model} & Test accuracy (\%)\tabularnewline' '\n'
                  r'\midrule {XNet} & 91.4\tabularnewline[2pt]' '\n'
                  r'A\&B & 85.2\tabularnewline \bottomrule\end{tabular}')
        table, = paragraphs(ingest_document('paper.tex', tex(source)))
        self.assertEqual(validate_table(table), [['Model', 'Test accuracy (%)'], ['XNet', '91.4'], ['A&B', '85.2']])
        self.assertEqual(table['table']['header_rows'], 1)

    def test_longtable_page_headers_and_footers_stay_out_of_data_rows(self):
        source = r'''\begin{longtable}[]{lr}
\caption{Scores on SST-2.}\tabularnewline
\toprule\noalign{} Model & Test accuracy (\%) \\ \endfirsthead
\toprule\noalign{} Model & Test accuracy (\%) \\ \endhead
XNet & 70.0 \\ \endfoot
\bottomrule\noalign{} \endlastfoot
XNet & 91.4 \\ BERT & 88.2 \\
\end{longtable}'''
        result = ingest_document('long.tex', tex(source))
        table, = paragraphs(result)
        self.assertEqual(validate_table(table), [['Model', 'Test accuracy (%)'], ['XNet', '91.4'], ['BERT', '88.2']])
        self.assertEqual(table['table']['header_rows'], 1)
        self.assertEqual([m['value'] for m in build_ledger(result['document'])['mentions']], [91.4, 88.2])


class MarkdownTableTests(unittest.TestCase):
    BODY = ('# Paper\n\nIntro text.\n\nTable 3: Results on SST-2 (%).\n\n| Model | Test Acc |\n|:--|--:|\n'
            '| BERT | 91.2 |\n| **Ours** | 93.5 |\n\nOur model reaches 94.5% test accuracy on SST-2.\n')

    def test_pipe_tables_keep_prose_numbering_and_captions(self):
        result = ingest_document('paper.md', self.BODY.encode())
        rows = paragraphs(result)
        self.assertEqual([p['id'] for p in rows], ['PG1-P1', 'PG1-P2', 'PG1-T1', 'PG1-P3'])
        table = rows[2]
        self.assertEqual(table['text'].splitlines(),
                         ['表 3\u3000Results on SST-2 (%).', 'Model | Test Acc', 'BERT | 91.2', 'Ours | 93.5'])
        self.assertEqual((table['locator']['line_start'], table['locator']['line_end']), (5, 10))
        without = ingest_document('paper.md', self.BODY.replace('| **Ours** | 93.5 |\n', '').encode())
        self.assertEqual(paragraphs(without)[3]['id'], 'PG1-P3')
        self.assertIn('Markdown 表格', ' '.join(result['warnings']))

    def test_files_without_tables_are_read_as_before(self):
        body = '# T\n\nA | B is prose, not a table.\n\nNext.'.encode()
        self.assertEqual([p['id'] for p in paragraphs(ingest_document('a.md', body))], ['PG1-P1', 'PG1-P2', 'PG1-P3'])
        self.assertNotIn('kind', paragraphs(ingest_document('a.md', body))[1])

    def test_fenced_examples_do_not_supply_claims_or_references(self):
        sample = self.BODY[self.BODY.index('Table 3'):].rstrip()
        source = '# Paper\n\n````md\n' + sample + '\n```\n10.5555/example\n````\n\n' + sample
        result = ingest_document('paper.md', source.encode())
        rows = paragraphs(result)
        self.assertEqual([p.get('kind', 'prose') for p in rows], ['prose', 'code', 'table', 'prose'])
        self.assertIn('10.5555/example', rows[1]['text'])
        self.assertEqual(result['document']['references'], [])
        self.assertEqual(result['provenance']['table_count'], 1)
        claimed = {m['paragraph_id'] for m in build_ledger(result['document'])['mentions']}
        self.assertEqual(claimed, {rows[2]['id'], rows[3]['id']})
        for row in rows:
            if row.get('kind') in ('code', 'table'):
                start = row['locator']['line_start'] - 1
                self.assertTrue(source.splitlines()[start].startswith('````' if row['kind'] == 'code' else 'Table 3'))

    def test_unclosed_tilde_fence_is_visible_through_end_of_file(self):
        result = ingest_document('example.md', b'Title\n ~~~ text\n| Model | Test |\n|---|---|\n| Ours | 93 |')
        prose, code = paragraphs(result)
        self.assertEqual((prose['text'], code['kind'], code['locator']['line_end']), ('Title', 'code', 5))
        self.assertNotIn('table_count', result['provenance'])

    def test_tampered_table_offsets_are_rejected(self):
        result = ingest_document('paper.md', self.BODY.encode())
        document = result['document']
        document['manuscript']['paragraphs'][2]['table']['cells'][1][1] = [0, 999]
        with self.assertRaisesRegex(ValueError, '单元格位置'):
            build_ledger(document)


if __name__ == '__main__':
    unittest.main()
