"""V3 snapshots must retain the generation/necessity projection at API boundaries."""
import copy
import hashlib
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock

from prototype.engine import digest, review, sample_input
from prototype.quality_review import apply_quality
from prototype.semantic_review import review_semantics
from prototype.server import create_server
from prototype.session_store import SessionStore
from prototype.tests.test_quality import quality_response
from prototype.tests.test_semantic_v3 import candidate, response
from prototype.tests.test_triage import fixture
from prototype.triage import append_decision, validate_semantic_binding


class SemanticBindingTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        items = [candidate(self.doc, category='claim_scope', basis='optional_suggestion'),
                 candidate(self.doc, category='methods', basis='direct_conflict'),
                 candidate(self.doc, category='reporting')]
        self.primary = review_semantics(self.doc, client=Mock(return_value=response(items)))
        self.decisions = [{'candidate_id': item['id'], 'verdict': verdict, 'reason': 'Offline necessity fixture.'}
                          for item, verdict in zip(self.primary['findings'], ('keep', 'downgrade', 'abstain'))]
        self.result = apply_quality(self.primary, self.doc,
                                    client=Mock(return_value=quality_response(self.decisions)))

    def validate(self, result):
        validate_semantic_binding(self.doc, result, [])

    def promoted(self):
        result = copy.deepcopy(self.result)
        item = result['withheld_findings'].pop()
        item.update(assessment='keep', basis='direct_conflict')
        result['findings'].append(item)
        return result, item['id']

    def test_genuine_completed_failed_skipped_and_legacy_snapshots_pass(self):
        self.validate(self.result)
        failed = apply_quality(self.primary, self.doc, client=Mock(side_effect=RuntimeError('offline')))
        self.validate(failed)
        empty = review_semantics(self.doc, client=Mock(return_value=response([])))
        skipped = apply_quality(empty, self.doc, client=Mock(side_effect=AssertionError('No call expected')))
        self.validate(skipped)
        doc, legacy = fixture()
        validate_semantic_binding(doc, legacy, [])

    def test_generated_source_hash_detects_id_content_and_basis_edits(self):
        for field, value in [('id', 'semantic.changed'), ('reason', 'Changed reason'),
                             ('basis', 'direct_conflict'), ('source_candidate_hash', '0' * 64)]:
            result = copy.deepcopy(self.result)
            result['generated_findings'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(result)

    def test_final_findings_are_exact_downgrade_only_projections(self):
        for field, value in [('basis', 'direct_conflict'), ('reason', 'Changed reason'),
                             ('assessment', 'abstain'), ('assessment_reason', 'Changed reason'),
                             ('original_basis', 'material_gap'), ('extra', 'not generated')]:
            result = copy.deepcopy(self.result)
            result['findings'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(result)

    def test_withheld_promotion_and_duplicate_across_groups_are_rejected(self):
        promoted, _ = self.promoted()
        duplicated = copy.deepcopy(self.result)
        duplicated['findings'].append(copy.deepcopy(duplicated['withheld_findings'][0]))
        for index, result in enumerate((promoted, duplicated)):
            with self.subTest(variant=index), self.assertRaises(ValueError):
                self.validate(result)

    def test_removing_schema_marker_does_not_hide_v3_source_hashes(self):
        forged, _ = self.promoted()
        del forged['schema_version']
        with self.assertRaises(ValueError):
            self.validate(forged)

    def test_coordinated_quality_and_projection_edit_keeps_original_raw_response_binding(self):
        result = copy.deepcopy(self.result)
        result['quality']['decisions'][0]['reason'] = 'Rewritten decision.'
        result['findings'][0]['assessment_reason'] = 'Rewritten decision.'
        with self.assertRaises(ValueError):
            self.validate(result)

    def test_nested_exact_primary_and_evidence_quotes_remain_valid(self):
        doc, legacy = fixture()
        paragraph = doc['manuscript']['paragraphs'][0]['text']
        for quote in (paragraph[:10], paragraph):
            result = copy.deepcopy(legacy)
            finding = result['findings'][0]
            anchor = {**finding['source_anchor'], 'quote_hash': hashlib.sha256(quote.encode()).hexdigest()}
            finding['evidence'][0].update(quote=quote, source_anchor=anchor)
            finding['anchors'] = [anchor]
            with self.subTest(evidence_length=len(quote)):
                validate_semantic_binding(doc, result, [])

    def test_disjoint_quotes_in_the_same_paragraph_do_not_cover_primary(self):
        doc, legacy = fixture()
        paragraph = doc['manuscript']['paragraphs'][0]['text']
        quote = paragraph[-8:]
        finding = legacy['findings'][0]
        anchor = {**finding['source_anchor'], 'quote_hash': hashlib.sha256(quote.encode()).hexdigest()}
        finding['evidence'][0].update(quote=quote, source_anchor=anchor)
        finding['anchors'] = [anchor]
        with self.assertRaises(ValueError):
            validate_semantic_binding(doc, legacy, [])

    def test_quality_material_and_candidate_hashes_are_bound(self):
        for field in ('input_hash', 'reference_checks_hash', 'candidates_hash', 'review_input_hash'):
            result = copy.deepcopy(self.result)
            result['quality'][field] = '0' * 64
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(result)

    def test_quality_decisions_are_complete_unique_and_constrained(self):
        variants = [self.decisions[:-1], self.decisions + [self.decisions[0]],
                    [self.decisions[0], self.decisions[0], self.decisions[2]],
                    [{**self.decisions[0], 'candidate_id': 'missing'}, *self.decisions[1:]],
                    [{**self.decisions[0], 'verdict': 'verified'}, *self.decisions[1:]],
                    [{**self.decisions[0], 'quote': 'new quote'}, *self.decisions[1:]]]
        for decisions in variants:
            result = copy.deepcopy(self.result)
            result['quality']['decisions'] = decisions
            with self.subTest(decisions=decisions), self.assertRaises(ValueError):
                self.validate(result)

    def test_failed_quality_cannot_be_mislabeled_or_carry_partial_decisions(self):
        failed = apply_quality(self.primary, self.doc, client=Mock(side_effect=RuntimeError('offline')))
        for edit in ('assessment', 'decisions', 'status', 'withheld'):
            result = copy.deepcopy(failed)
            if edit == 'assessment':
                result['findings'][0]['assessment'] = 'keep'
            elif edit == 'decisions':
                result['quality']['decisions'] = self.decisions
            elif edit == 'status':
                result['status'] = 'completed'
            else:
                result['withheld_findings'].append(result['findings'].pop())
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.validate(result)

    def test_missing_or_skipped_quality_cannot_hide_generated_candidates(self):
        for quality in (None, {'status': 'skipped', 'reason': 'no_candidates', 'decisions': [], 'usage': {}}):
            result = copy.deepcopy(self.result)
            result['quality'] = quality
            with self.subTest(quality=quality), self.assertRaises(ValueError):
                self.validate(result)

    def test_genuine_v3_triage_and_session_roundtrip(self):
        fid = self.result['findings'][0]['id']
        events = append_decision(self.doc, self.result, [], [], fid, 'defer', 'Check with author.')
        with tempfile.TemporaryDirectory() as folder:
            store = SessionStore(Path(folder) / 'sessions.db')
            sid = store.save({'review': review(self.doc), 'semantic': self.result, 'triage': events})
            self.assertEqual(store.get(sid)['triage'], events)

    def test_session_store_rejects_forged_projection_without_existing_triage(self):
        forged, _ = self.promoted()
        with tempfile.TemporaryDirectory() as folder:
            store = SessionStore(Path(folder) / 'sessions.db')
            with self.assertRaises(ValueError):
                store.save({'review': review(self.doc), 'semantic': forged, 'triage': []})

    def test_http_rejects_forged_withheld_candidate_in_triage_and_save(self):
        forged, fid = self.promoted()
        with tempfile.TemporaryDirectory() as folder:
            server = create_server(0, db_path=Path(folder) / 'sessions.db')
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                bodies = {'triage': {'input': self.doc, 'semantic': forged, 'triage': [],
                                     'candidate_id': fid, 'action': 'accept', 'note': 'Confirming.'},
                          'sessions': {'review': review(self.doc), 'semantic': forged, 'triage': []}}
                for route, body in bodies.items():
                    request = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/{route}',
                        data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
                    try:
                        with urllib.request.urlopen(request, timeout=5) as result:
                            status = result.status
                    except urllib.error.HTTPError as error:
                        status = error.code
                        self.assertIn('error', json.load(error))
                    with self.subTest(route=route):
                        self.assertEqual(status, 400)
                self.assertEqual(server.jobs.jobs, {})
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == '__main__':
    unittest.main()
