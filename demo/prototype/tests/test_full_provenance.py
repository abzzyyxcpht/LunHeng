"""Portable full-PDF coverage must agree with its retained physical pages."""
import copy
import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from prototype.audit_io import import_audit
from prototype.engine import review
from prototype.ingest import ingest_document
from prototype.provenance import validate_provenance
from prototype.scope import select_document_pages


class FullProvenanceTests(unittest.TestCase):
    def setUp(self):
        guards = ExitStack()
        self.addCleanup(guards.close)
        for target in ('socket.socket.connect', 'socket.create_connection',
                       'prototype.key_store.get_api_key', 'prototype.key_store.key_is_configured',
                       'prototype.model_adapter.get_api_key', 'prototype.model_adapter.key_is_configured',
                       'prototype.model_adapter.call_model', 'prototype.semantic_review.call_model',
                       'prototype.quality_review.call_model'):
            guards.enter_context(patch(target, side_effect=AssertionError('Offline provenance test only')))
        with patch('prototype.ingest._pdf_pages', return_value=[
                'First physical page title.\n\nAnother first-page paragraph.',
                'Second physical page contents.', 'Third physical page contents.']):
            self.imported = ingest_document('three-pages.pdf', b'%PDF-offline-fixture')

    def audit(self, imported=None):
        source = self.imported if imported is None else imported
        return {'format': 'lunheng.audit.v4', 'reviews': [review(source['document'])],
                'provenance': copy.deepcopy(source['provenance'])}

    def test_changed_page_count_is_rejected_without_changing_review_hashes(self):
        audit = self.audit()
        original_reviews = copy.deepcopy(audit['reviews'])
        audit['provenance']['page_count'] = 99
        with self.assertRaises(ValueError):
            import_audit(audit)
        self.assertEqual(audit['reviews'], original_reviews)

    def test_page_and_paragraph_counts_require_exact_integer_counts(self):
        for field, values in (('page_count', (True, 3.0, 0, 2, 101)),
                              ('paragraph_count', (True, 4.0, 0, 99))):
            for value in values:
                audit = self.audit()
                audit['provenance'][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    import_audit(audit)

    def test_full_pdf_metadata_requires_physical_pdf_extraction(self):
        for field, value in (('media_type', 'text/plain'), ('page_semantics', 'logical-single-page'),
                              ('extraction_method', 'unknown')):
            audit = self.audit()
            audit['provenance'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                import_audit(audit)

    def test_page_and_locator_types_and_locations_are_checked(self):
        changes = [('page', True), ('page', 1.0), ('page', 4), ('page', 2),
                   ('locator', None), ('locator.page', True), ('locator.page', 1.0),
                   ('locator.page', 2), ('locator.kind', 'text-line'),
                   ('locator.paragraph', True), ('locator.paragraph', 0),
                   ('locator.paragraph', 1.0)]
        for field, value in changes:
            source = copy.deepcopy(self.imported)
            paragraph = source['document']['manuscript']['paragraphs'][0]
            if field.startswith('locator.'):
                paragraph['locator'][field.split('.')[1]] = value
            else:
                paragraph[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                import_audit(self.audit(source))

    def test_duplicate_paragraph_ids_and_physical_locations_are_rejected(self):
        doc = copy.deepcopy(self.imported['document'])
        doc['manuscript']['paragraphs'].append(copy.deepcopy(doc['manuscript']['paragraphs'][0]))
        with self.assertRaises(ValueError):
            validate_provenance(doc, self.imported['provenance'])
        source = copy.deepcopy(self.imported)
        source['document']['manuscript']['paragraphs'][1]['locator']['paragraph'] = 1
        with self.assertRaises(ValueError):
            import_audit(self.audit(source))

    def test_full_pdf_and_scoped_pdf_roundtrip_keep_source_records(self):
        for source in (self.imported, select_document_pages(
                self.imported['document'], self.imported['provenance'], 2, 2)):
            restored = import_audit(self.audit(source))
            self.assertEqual(restored['provenance'], source['provenance'])
            self.assertEqual(restored['review']['input_snapshot'], source['document'])

    def test_normalized_material_cannot_drop_sidecars_to_bypass_coverage_validation(self):
        audit = self.audit()
        audit['provenance']['page_count'] = 99
        audit['provenance'].pop('text_sources')
        audit['provenance'].pop('normalization_method')
        with self.assertRaises(ValueError):
            import_audit(audit)

    def test_real_v3_archive_and_legacy_source_record_remain_compatible(self):
        path = Path(__file__).resolve().parents[1] / 'data/v3_legacy_audit.json'
        restored = import_audit(json.loads(path.read_text(encoding='utf-8')))
        self.assertEqual(restored['semantic']['schema_version'], 'lunheng.semantic.v3')
        source = copy.deepcopy(self.imported)
        for paragraph in source['document']['manuscript']['paragraphs']:
            for field in ('normalization_method', 'raw_sha256', 'normalized_sha256'):
                paragraph['locator'].pop(field)
        legacy = self.audit(source)
        for field in ('text_sources', 'normalization_method'):
            legacy['provenance'].pop(field)
        self.assertEqual(import_audit(legacy)['provenance'], legacy['provenance'])

    def test_legacy_pdf_cannot_change_page_count_without_material_change(self):
        source = copy.deepcopy(self.imported)
        for paragraph in source['document']['manuscript']['paragraphs']:
            for field in ('normalization_method','raw_sha256','normalized_sha256'):
                paragraph['locator'].pop(field)
        archive = self.audit(source)
        archive['provenance'].pop('text_sources');archive['provenance'].pop('normalization_method')
        archive['provenance']['page_count']=99
        with self.assertRaises(ValueError):import_audit(archive)


if __name__ == '__main__':
    unittest.main()
