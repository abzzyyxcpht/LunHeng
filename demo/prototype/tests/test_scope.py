import copy
import unittest
from unittest.mock import patch

from prototype.ingest import ingest_document
from prototype.provenance import validate_provenance
from prototype.scope import select_document_pages


class ScopeTests(unittest.TestCase):
    def setUp(self):
        with patch('prototype.ingest._pdf_pages', return_value=[
                'Title\n\nFirst page DOI 10.1000/first',
                'Middle page with wrapped\ntext. DOI 10.1000/middle',
                'Final page DOI 10.1000/last']):
            imported = ingest_document('paper.pdf', b'%PDF-scope-fixture')
        self.document, self.provenance = imported['document'], imported['provenance']
        self.document['experiment'] = {'reported_accuracy': .667, 'reported_accuracy_decimals': 1,
                                       'test_rows': [{'id': 'one', 'y_true': 0, 'y_pred': 0}]}

    def select(self, start=2, end=2):
        return select_document_pages(self.document, self.provenance, start, end)

    def test_preserves_original_identity_experiment_and_exact_source_subset(self):
        original = copy.deepcopy((self.document, self.provenance))
        result = self.select()
        doc, provenance = result['document'], result['provenance']
        self.assertEqual(doc['manuscript']['paragraphs'], [p for p in self.document['manuscript']['paragraphs'] if p['page'] == 2])
        self.assertEqual([r['id'] for r in doc['references']], ['R2'])
        self.assertEqual(doc['experiment'], self.document['experiment'])
        self.assertEqual(provenance['page_count'], 3)
        self.assertEqual(provenance['sha256'], self.provenance['sha256'])
        self.assertEqual(doc['review_scope'], provenance['review_scope'])
        self.assertEqual(doc['review_scope']['reviewed_pages'], [2])
        self.assertEqual(doc['review_scope']['omitted_pages'], [1, 3])
        self.assertEqual(doc['review_scope']['source_document_hash'], self.provenance['sha256'])
        self.assertEqual(provenance['text_sources'], [s for s in self.provenance['text_sources'] if s['paragraph_id'] == 'PG2-P1'])
        validate_provenance(doc, provenance)
        doc['experiment']['test_rows'][0]['id'] = 'changed'
        self.assertEqual((self.document, self.provenance), original)

    def test_inclusive_bounds_and_full_range(self):
        result = self.select(1, 3)
        self.assertEqual(result['document']['manuscript']['paragraphs'], self.document['manuscript']['paragraphs'])
        self.assertEqual(result['document']['review_scope']['omitted_pages'], [])
        self.assertEqual(self.select(2, 3)['document']['review_scope']['reviewed_pages'], [2, 3])

    def test_invalid_pages_are_not_coerced_or_truncated(self):
        for start, end in [(True, 2), (1, False), (1., 2), ('1', 2), (0, 1), (3, 2), (1, 4), (None, 1)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                self.select(start, end)

    def test_scoped_or_incomplete_source_requires_full_reimport(self):
        result = self.select()
        with self.assertRaisesRegex(ValueError, '完整原 PDF'):
            select_document_pages(result['document'], result['provenance'], 1, 3)
        self.document['manuscript']['paragraphs'] = self.document['manuscript']['paragraphs'][2:]
        with self.assertRaisesRegex(ValueError, '完整 PDF'):
            self.select()

    def test_missing_normalization_tampered_raw_and_bad_locator_are_rejected(self):
        for change in ('no_sources', 'raw', 'locator', 'duplicate', 'reference'):
            doc, provenance = copy.deepcopy(self.document), copy.deepcopy(self.provenance)
            if change == 'no_sources': del provenance['text_sources']
            elif change == 'raw': provenance['text_sources'][0]['raw_text'] += 'tamper'
            elif change == 'locator': doc['manuscript']['paragraphs'][0]['locator']['page'] = 2
            elif change == 'duplicate': doc['manuscript']['paragraphs'][1]['id'] = doc['manuscript']['paragraphs'][0]['id']
            else: doc['references'][0]['paragraph_id'] = 'missing'
            with self.subTest(change=change), self.assertRaises(ValueError):
                select_document_pages(doc, provenance, 2, 2)

    def test_non_pdf_and_boolean_page_count_are_rejected(self):
        imported = ingest_document('paper.md', b'Title\n\nA bounded claim.')
        with self.assertRaises(ValueError):
            select_document_pages(imported['document'], imported['provenance'], 1, 1)
        self.provenance['page_count'] = True
        with self.assertRaises(ValueError): self.select(1, 1)

    def test_large_selected_text_is_preserved_for_downstream_guard(self):
        with patch('prototype.ingest._pdf_pages', return_value=['word ' * 12201, 'Small second page']):
            imported = ingest_document('long.pdf', b'%PDF-long')
        result = select_document_pages(imported['document'], imported['provenance'], 1, 1)
        self.assertGreater(len(result['document']['manuscript']['paragraphs'][0]['text']), 60000)
        from prototype.semantic_review import _document_snapshot, SemanticReviewError
        with self.assertRaises(SemanticReviewError) as caught:
            _document_snapshot(result['document'], [])
        self.assertEqual(caught.exception.code, 'input_limit')


if __name__ == '__main__': unittest.main()
