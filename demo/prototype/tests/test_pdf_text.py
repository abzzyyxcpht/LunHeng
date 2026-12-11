"""Deterministic PDF normalization with an exact reversible extraction record."""
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from prototype import ingest


class PdfTextTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('prototype.pdf_text'), 'PDF canonicalization is missing')
        self.pdf = importlib.import_module('prototype.pdf_text')

    def test_public_pdf_titles_match_the_printed_title_without_changing_frozen_page_evidence(self):
        folder = Path(__file__).resolve().parents[1] / 'data' / 'public_papers'
        for stem, title in (
            ('2021.naacl-main.365', 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers'),
            ('2020.emnlp-main.609', 'Fact or Fiction: Verifying Scientific Claims'),
        ):
            with self.subTest(paper=stem):
                path = folder / (stem + '.pdf')
                imported = ingest.ingest_document(path.name, path.read_bytes())
                frozen = json.loads((folder / (stem + '.normalized.imported.json')).read_text(encoding='utf-8-sig'))
                self.assertTrue(frozen['document']['manuscript']['title'].startswith('Proceedings'))
                self.assertEqual(imported['document']['manuscript']['title'], title)
                frozen['document']['manuscript']['title'] = title
                self.assertEqual(imported['document'], frozen['document'])
                self.assertEqual(imported['provenance'], frozen['provenance'])
                self.assertIn('/Title', ' '.join(imported['warnings']))

    def test_metadata_title_requires_readable_complete_header_lines(self):
        self.assertEqual(ingest._matched_pdf_title('试验结果与分析', '论文集\n试验结果\n与分析\n作者'), '试验结果与分析')
        for title, page in [
            ('Unrelated Paper', 'Proceedings\nActual Title\nAuthor'),
            ('poster', 'A research poster for readers'),
            ('Untitled Document 2', 'Proceedings\nUntitled Document 2'),
            ('manuscript.pdf', 'Proceedings\nmanuscript.pdf'),
            ('broken\ufffdtitle', 'Proceedings\nbroken\ufffdtitle'),
            ('body heading', 'Proceedings\nAbstract\nbody heading'),
            ('', 'Conference report'),
            (None, 'Conference report'),
        ]:
            with self.subTest(title=title):
                self.assertIsNone(ingest._matched_pdf_title(title, page))

    def test_supplemental_pdf_rebuilds_the_exact_full_source_for_each_scoped_title(self):
        from prototype import counterevidence, counterevidence_v1
        from prototype.audit_io import import_audit
        from prototype.engine import digest, review
        from prototype.scope import select_document_pages
        data = Path(__file__).resolve().parents[1] / 'data'
        pdf = data / 'public_papers/2020.emnlp-main.609.pdf'
        raw = pdf.read_bytes()
        frozen = json.loads(pdf.with_suffix('.normalized.imported.json').read_text(encoding='utf-8-sig'))
        modern = ingest.ingest_document(pdf.name, raw)
        prior = import_audit(json.loads((data / 'v4_public_replay_audit.json').read_text(encoding='utf-8-sig')))
        prior_base = {k: prior[k] for k in ('review','history','semantic','triage','reference_checks','provenance')}
        scope = select_document_pages(modern['document'], modern['provenance'], 1, 10)
        modern_base = {'review': review(scope['document']), 'provenance': scope['provenance']}
        for base, expected in ((prior_base, frozen), (modern_base, modern)):
            doc = base['review']['input_snapshot']
            binding = {'sha256': doc['review_scope']['source_document_hash'], 'title': doc['manuscript']['title']}
            result = ingest.ingest_document(pdf.name, raw, reviewed_pdf=binding)
            source = {k: result[k] for k in ('document', 'provenance')}
            self.assertEqual(source, {k: expected[k] for k in source})
            for variant in (counterevidence, counterevidence_v1):
                self.assertEqual(variant.build_counterevidence_pack(base, source)['full_source_hash'], digest(source))
                other = modern if base is prior_base else frozen
                with self.assertRaisesRegex(ValueError, '标题'):
                    variant.build_counterevidence_pack(base, {k: other[k] for k in source})

    def test_supplemental_pdf_refuses_foreign_bytes_and_arbitrary_titles(self):
        pdf = Path(__file__).resolve().parents[1] / 'data/public_papers/2021.naacl-main.365.pdf'
        raw = pdf.read_bytes()
        with patch.object(ingest, '_pdf_pages', side_effect=AssertionError('mismatch should precede parsing')):
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                ingest.ingest_document(pdf.name, raw, reviewed_pdf={'sha256': '0' * 64, 'title': 'Paper'})
        with self.assertRaisesRegex(ValueError, '标题'):
            ingest.ingest_document(pdf.name, raw, reviewed_pdf={'sha256': hashlib.sha256(raw).hexdigest(),
                                                                'title': 'An arbitrary title'})

    def test_prose_wraps_and_horizontal_whitespace_are_canonicalized(self):
        raw = 'This is a complete sentence about\nordinary prose with a single\u00a0space.\nThe next sentence is also present.'
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        self.assertEqual(normalized, 'This is a complete sentence about ordinary prose with a single space. The next sentence is also present.')
        self.assertEqual(self.pdf.apply_normalization_edits(raw, edits), normalized)

    def test_explicit_ligatures_expand_without_unicode_math_compatibility_fold(self):
        raw = 'The oﬃce ﬁle has ﬂowers, ﬀ, ﬄ, ﬅ and ﬆ; x² ≤ 10−5 and ½ remain.'
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        self.assertEqual(normalized, 'The office file has flowers, ff, ffl, st and st; x² ≤ 10−5 and ½ remain.')
        self.assertEqual(self.pdf.restore_pdf_text(normalized, edits), raw)

    def test_witnessed_linewrap_word_is_joined_without_general_spell_correction(self):
        raw = 'This experiment measures classification performance.\nWe compare the classi-\nfication results across both conditions.'
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        self.assertIn('compare the classification results', normalized)
        self.assertTrue(any(edit['kind'] == 'witnessed-dehyphenation' for edit in edits))
        self.assertEqual(self.pdf.restore_pdf_text(normalized, edits), raw)

    def test_unknown_and_genuine_hyphens_are_preserved(self):
        raw = ('Our information-seeking task has genuine compounds.\n'
               'This is an information-\nseeking task described by the authors.\n'
               'Our observations are un-\nderperforming according to this account.')
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        self.assertIn('information-seeking task', normalized)
        self.assertIn('un-derperforming', normalized)
        self.assertNotIn('informationseeking', normalized)
        self.assertEqual(self.pdf.restore_pdf_text(normalized, edits), raw)

    def test_semantic_hyphen_ambiguity_stays_even_with_joined_witness(self):
        raw = ('They resign during this comparison of choices.\n'
               'We ask the authors to re-\nsign the corrected research agreement.')
        normalized, _ = self.pdf.normalize_pdf_text(raw)
        self.assertIn('authors to re-sign', normalized)
        self.assertNotIn('authors to resign', normalized)

    def test_numbers_tables_columns_and_headings_keep_boundaries(self):
        raw = ('1 Introduction\nWe discuss these model results in prose.\n'
               'Model\tF1\tAccuracy\nA\t27.5\t95%\n'
               'Left column   Right column\n10-\n20\n'
               'x² = 4\ny = 5\n2 Methods')
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        self.assertIn('1 Introduction\n', normalized)
        self.assertIn('Model\tF1\tAccuracy\nA\t27.5\t95%', normalized)
        self.assertIn('Left column   Right column\n10-\n20', normalized)
        self.assertIn('x² = 4\ny = 5\n2 Methods', normalized)
        self.assertEqual(self.pdf.restore_pdf_text(normalized, edits), raw)

    def test_edit_application_rejects_tamper_overlap_and_out_of_bounds(self):
        raw = 'This ﬁle contains enough words\nto form a normal paragraph.'
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        bad_sets = [[{**edits[0], 'before': 'wrong'}], [{**edits[0], 'start': -1}],
                    [edits[0], edits[0]], [{**edits[0], 'end': len(raw) + 1}]]
        for malformed in bad_sets:
            with self.subTest(edits=malformed), self.assertRaises(ValueError):
                self.pdf.apply_normalization_edits(raw, malformed)
        with self.assertRaises(ValueError):
            self.pdf.restore_pdf_text('corrupted', edits)

    def test_pdf_import_keeps_first_line_title_and_physical_locator(self):
        raw = 'First line title\nThe body has ordinary line\nbreaks and ﬁle text.\n\nA second paragraph is present.'
        with patch.object(ingest, '_pdf_pages', return_value=[raw]):
            result = ingest.ingest_document('example.pdf', b'%PDF-offline-fixture')
        doc, prov = result['document'], result['provenance']
        self.assertEqual(doc['manuscript']['title'], 'First line title')
        self.assertEqual(prov['sha256'], hashlib.sha256(b'%PDF-offline-fixture').hexdigest())
        self.assertEqual(len(prov['text_sources']), 2)
        for paragraph, source in zip(doc['manuscript']['paragraphs'], prov['text_sources']):
            self.assertEqual(source['paragraph_id'], paragraph['id'])
            self.assertEqual(source['raw_sha256'], hashlib.sha256(source['raw_text'].encode()).hexdigest())
            self.assertEqual(source['normalized_sha256'], hashlib.sha256(paragraph['text'].encode()).hexdigest())
            self.assertEqual(self.pdf.apply_normalization_edits(source['raw_text'], source['normalization_edits']), paragraph['text'])
            self.assertEqual(self.pdf.restore_pdf_text(paragraph['text'], source['normalization_edits']), source['raw_text'])
            self.assertEqual(paragraph['locator']['normalization_method'], self.pdf.NORMALIZATION_METHOD)
            self.assertEqual(paragraph['locator']['raw_sha256'], source['raw_sha256'])
            self.assertEqual(paragraph['locator']['page'], 1)
            self.assertNotIn('raw_text', paragraph)
        self.assertEqual(doc['manuscript']['paragraphs'][0]['locator']['line_start'], 1)
        self.assertEqual(doc['manuscript']['paragraphs'][0]['locator']['line_end'], 3)
        self.assertEqual(doc['manuscript']['paragraphs'][1]['locator']['line_start'], 5)
        self.assertTrue(any('规范化' in warning and '原 PDF' in warning for warning in result['warnings']))

    def test_txt_markdown_remain_unmodified_and_have_no_pdf_sidecar(self):
        raw = '# Title\n\nKeep ﬁle and line-\nbreaks\tunchanged.'
        for extension in ('md', 'txt'):
            with self.subTest(extension=extension):
                result = ingest.ingest_document('source.' + extension, raw.encode())
                self.assertEqual(result['document']['manuscript']['paragraphs'][1]['text'], 'Keep ﬁle and line-\nbreaks\tunchanged.')
                self.assertNotIn('text_sources', result['provenance'])

    def test_normalization_is_idempotent_and_offsets_are_unicode_characters(self):
        raw = '研究 ﬁle shows ordinary results\nwith another sentence explaining them.'
        normalized, edits = self.pdf.normalize_pdf_text(raw)
        self.assertEqual(self.pdf.normalize_pdf_text(normalized)[0], normalized)
        for edit in edits:
            self.assertEqual(raw[edit['start']:edit['end']], edit['before'])
        self.assertEqual(self.pdf.restore_pdf_text(normalized, edits), raw)

    def test_limits_and_malformed_edit_metadata_are_rejected(self):
        for value in (None, 12, 'x' * 100001):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                self.pdf.normalize_pdf_text(value)
        _, edits = self.pdf.normalize_pdf_text('ﬁ')
        for change in ({'start': True}, {'kind': []}, {'after': 12}, {'extra': 'ignored'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.pdf.apply_normalization_edits('ﬁ', [{**edits[0], **change}])

    def test_real_public_pdf_preserves_all_raw_paragraphs_and_roundtrips(self):
        root = Path(__file__).resolve().parents[2]
        path = root / 'prototype/data/public_papers/2021.naacl-main.365.pdf'
        if not path.is_file():
            self.skipTest('Optional public development PDF is absent')
        body = path.read_bytes()
        result = ingest.ingest_document(path.name, body)
        original_pages = ingest._pdf_pages(body)
        raw = [p for page, text in enumerate(original_pages, 1) for p in ingest._paragraphs(text, page, True)]
        self.assertEqual(len(original_pages), 12)
        self.assertEqual(len(raw), len(result['provenance']['text_sources']))
        for original, paragraph, source in zip(raw, result['document']['manuscript']['paragraphs'], result['provenance']['text_sources']):
            self.assertEqual(source['raw_text'], original['text'])
            self.assertEqual(self.pdf.restore_pdf_text(paragraph['text'], source['normalization_edits']), original['text'])
            self.assertEqual(self.pdf.normalize_pdf_text(paragraph['text'])[0], paragraph['text'])
        self.assertEqual(path.read_bytes(), body)

    def test_normalized_input_still_uses_exact_model_quote_gate(self):
        from prototype.semantic_review import review_semantics
        raw = 'A title\n\nThe research ﬁle contains ordinary prose\nwith a continuation on the next line.'
        with patch.object(ingest, '_pdf_pages', return_value=[raw]):
            doc = ingest.ingest_document('paper.pdf', b'%PDF-offline')['document']
        paragraph = doc['manuscript']['paragraphs'][1]
        candidate = {'title': 'Source position test', 'severity': 'low', 'paragraph_id': paragraph['id'],
                     'quote': paragraph['text'], 'reason': 'Offline exact-quote boundary test.',
                     'suggested_action': 'Check the original PDF.', 'category': 'other'}
        def client(*_):
            return {'text': json.dumps({'findings': [candidate], 'limitations': []}),
                    'stop_reason': 'end_turn', 'usage': {}, 'elapsed_ms': 0}
        self.assertEqual(len(review_semantics(doc, client=client)['findings']), 1)
        candidate['quote'] = paragraph['text'].replace('ordinary prose', 'invented evidence')
        result = review_semantics(doc, client=client)
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['rejected_findings'][0]['code'], 'quote_not_found')


if __name__ == '__main__':
    unittest.main()
