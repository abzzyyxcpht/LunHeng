"""Boundary tests for uploaded documents and author-supplied prediction CSV."""
import hashlib
import io
import unittest
from unittest.mock import patch

try:
    from prototype import ingest
except ImportError:
    ingest = None


def pdf_bytes(text=None, pages=1, encrypted=False):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=595, height=842)
        if text:
            font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                     NameObject('/Subtype'): NameObject('/Type1'),
                                     NameObject('/BaseFont'): NameObject('/Helvetica')})
            page[NameObject('/Resources')] = DictionaryObject({
                NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
            stream = DecodedStreamObject()
            stream.set_data(('BT /F1 12 Tf 50 750 Td (' + text + ') Tj ET').encode('ascii'))
            page[NameObject('/Contents')] = writer._add_object(stream)
    if encrypted:
        writer.encrypt('secret')
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(ingest, 'document ingestion feature is not implemented')

    def test_markdown_preserves_text_and_source_hash(self):
        body = '# Example\n\nA claim.\n\nDOI: 10.1038/nature12373.\n'.encode()
        result = ingest.ingest_document('paper.md', body)
        doc = result['document']
        self.assertEqual(doc['manuscript']['title'], 'Example')
        self.assertEqual(doc['manuscript']['claim_scope'], 'unspecified')
        self.assertEqual(doc['experiment'], {})
        self.assertEqual(doc['manuscript']['paragraphs'][1]['id'], 'PG1-P2')
        self.assertEqual(doc['references'][0]['doi'], '10.1038/nature12373')
        self.assertEqual(doc['references'][0]['paragraph_id'], 'PG1-P3')
        self.assertEqual(result['provenance']['sha256'], hashlib.sha256(body).hexdigest())
        self.assertIn('locator', doc['manuscript']['paragraphs'][0])

    def test_utf8_bom_and_chinese(self):
        result = ingest.ingest_document('稿件.TXT', b'\xef\xbb\xbf' + '标题\n\n正文'.encode())
        self.assertEqual(result['document']['manuscript']['title'], '标题')

    def test_rejects_path_names(self):
        for name in ('../paper.txt', '..\\paper.txt', 'C:\\paper.txt', '/tmp/p.txt', 'x\x00.txt', 'x:evil.txt'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ingest.ingest_document(name, b'hello')

    def test_rejects_unsupported_extension(self):
        with self.assertRaisesRegex(ValueError, '格式|支持'):
            ingest.ingest_document('paper.doc', b'hello')

    def test_rejects_empty_or_invalid_encoding(self):
        for body in (b'', b' \n ', b'\xff\xfe', b'a\x00b'):
            with self.subTest(body=body), self.assertRaises(ValueError):
                ingest.ingest_document('paper.txt', body)

    def test_rejects_file_above_10_mib(self):
        with self.assertRaisesRegex(ValueError, '10|大小'):
            ingest.ingest_document('paper.txt', b'x' * (10 * 1024 * 1024 + 1))

    def test_rejects_text_above_100k(self):
        with self.assertRaisesRegex(ValueError, '100000|文本'):
            ingest.ingest_document('paper.txt', b'x' * 100001)

    def test_rejects_fake_pdf(self):
        for body in (b'not a PDF', b'%PDF-1.7\nThis is fake.'):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, 'PDF'):
                ingest.ingest_document('paper.pdf', body)

    def test_pdf_text_retains_page_location(self):
        result = ingest.ingest_document('paper.pdf', pdf_bytes('Real PDF text.', pages=2))
        paragraphs = result['document']['manuscript']['paragraphs']
        self.assertEqual([p['page'] for p in paragraphs], [1, 2])
        self.assertEqual([p['id'] for p in paragraphs], ['PG1-P1', 'PG2-P1'])
        self.assertEqual(result['provenance']['page_count'], 2)

    def test_rejects_pdf_without_extractable_text(self):
        with self.assertRaisesRegex(ValueError, '扫描|文字'):
            ingest.ingest_document('scan.pdf', pdf_bytes())

    def test_rejects_encrypted_pdf(self):
        with self.assertRaisesRegex(ValueError, '加密'):
            ingest.ingest_document('encrypted.pdf', pdf_bytes('Hidden', encrypted=True))

    def test_rejects_pdf_over_100_pages(self):
        with self.assertRaisesRegex(ValueError, '100|页数'):
            ingest.ingest_document('long.pdf', pdf_bytes(pages=101))

    def test_pdf_missing_optional_dependency_is_explicit(self):
        body = pdf_bytes('A text page')
        with patch.dict('sys.modules', {'pypdf': None}), self.assertRaisesRegex(ValueError, 'pypdf'):
            ingest.ingest_document('paper.pdf', body)

    def test_pdf_character_limit_is_checked_after_extraction(self):
        with self.assertRaisesRegex(ValueError, '100000'):
            ingest.ingest_document('paper.pdf', pdf_bytes('x' * 100001))

    def test_keeps_each_doi_paragraph_occurrence(self):
        result = ingest.ingest_document('a.txt', b'A 10.1038/nature12373\n\nB 10.1038/nature12373')
        refs = result['document']['references']
        self.assertEqual(len(refs), 2)
        self.assertNotEqual(refs[0]['id'], refs[1]['id'])
        self.assertNotEqual(refs[0]['paragraph_id'], refs[1]['paragraph_id'])

    def test_result_accepted_by_existing_engine(self):
        from prototype.engine import validate_input
        result = ingest.ingest_document('a.txt', b'Title\n\nSome text.')
        self.assertEqual(validate_input(result['document']), result['document'])


class ExperimentCsvTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(ingest, 'CSV ingestion feature is not implemented')

    def test_train_blank_labels_and_test_predictions(self):
        result = ingest.parse_experiment_csv('id,split,y_true,y_pred\nA,train,,\nB,test,1,0\nC,test,0,0\n')
        self.assertEqual(result['experiment']['train_ids'], ['A'])
        self.assertEqual(result['experiment']['test_rows'], [
            {'id': 'B', 'y_true': 1, 'y_pred': 0}, {'id': 'C', 'y_true': 0, 'y_pred': 0}])
        self.assertNotIn('reported_accuracy', result['experiment'])
        self.assertTrue(result['warnings'])

    def test_rejects_duplicate_id_across_splits(self):
        with self.assertRaisesRegex(ValueError, '重复'):
            ingest.parse_experiment_csv('id,split,y_true,y_pred\nA,train,,\nA,test,1,0')

    def test_rejects_formula_cells(self):
        for cell in ('=HYPERLINK("evil")', '+cmd', '-1', '@SUM(A1)', ' \t=1+1'):
            with self.subTest(cell=cell), self.assertRaisesRegex(ValueError, '公式'):
                ingest.parse_experiment_csv('id,split,y_true,y_pred\n"' + cell.replace('"', '""') + '",train,,')

    def test_rejects_missing_and_nonbinary_test_labels(self):
        for labels in ('1,', ',0', '2,0', 'true,1', '0.0,1'):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                ingest.parse_experiment_csv('id,split,y_true,y_pred\nA,test,' + labels)

    def test_rejects_bad_schema(self):
        for text in ('id,split,y_true\nA,train,', 'id,split,y_true,y_pred,extra\nA,train,,,x',
                     'id,id,y_true,y_pred\nA,train,,', 'id,split,y_true,y_pred\nA,other,,',
                     'id,split,y_true,y_pred\nA,train', 'id,split,y_true,y_pred\n,train,,'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                ingest.parse_experiment_csv(text)

    def test_rejects_empty_csv(self):
        with self.assertRaises(ValueError):
            ingest.parse_experiment_csv('id,split,y_true,y_pred\n')

    def test_rejects_train_nonbinary_label_but_allows_blank(self):
        with self.assertRaises(ValueError):
            ingest.parse_experiment_csv('id,split,y_true,y_pred\nA,train,2,')

    def test_rejects_control_characters_in_any_csv_cell(self):
        with self.assertRaisesRegex(ValueError, '控制'):
            ingest.parse_experiment_csv('id,split,y_true,y_pred\nA,train\x01,,')


if __name__ == '__main__':
    unittest.main()
