"""Revision continuity adversaries. No network or model execution is involved."""
import copy
import hashlib
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from prototype.engine import digest, review, sample_input
from prototype.session_store import SessionStore
from prototype.revision import compute_revision, validate_revision
from prototype.audit_io import import_audit
from prototype.triage import append_decision


def snapshot(doc=None, semantic=None, refs=None, provenance=None):
    doc = sample_input() if doc is None else doc
    rules = review(doc)
    return SessionStore.validate_payload({'review': rules, 'history': [rules], 'semantic': semantic,
                                         'reference_checks': refs or [], 'triage': [], 'provenance': provenance})


def baseline_fixture(doc=None, provenance=None):
    doc = sample_input() if doc is None else doc
    items = []
    for paragraph in doc['manuscript']['paragraphs'][:2]:
        quote = paragraph['text'][:20]
        anchor = {'kind': 'paragraph', 'ref': paragraph['id'], 'paragraph_id': paragraph['id'],
                  'content_hash': hashlib.sha256(paragraph['text'].encode()).hexdigest(),
                  'quote_hash': hashlib.sha256(quote.encode()).hexdigest()}
        items.append({'paragraph_id': paragraph['id'], 'quote': quote,
                      'role': 'claim' if not items else 'context', 'source_anchor': anchor})
    candidate = {'id': 'semantic.revision-fixture', 'title': '离线测试意见', 'basis': 'material_gap',
                 'paragraph_id': items[0]['paragraph_id'], 'quote': items[0]['quote'],
                 'source_anchor': items[0]['source_anchor'], 'anchors': [item['source_anchor'] for item in items],
                 'evidence': items, 'assessment': 'keep'}
    semantic = {'input_hash': digest(doc), 'reference_checks_hash': digest([]), 'findings': [candidate]}
    result = snapshot(doc, semantic, provenance=provenance)
    result['triage'] = append_decision(doc, semantic, [], [], candidate['id'], 'accept', '历史作者决定，不能迁移为新结论。')
    return SessionStore.validate_payload(result)


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.baseline = baseline_fixture()
        self.doc = copy.deepcopy(self.baseline['review']['input_snapshot'])

    def compare(self, doc=None, **kwargs):
        return compute_revision(self.baseline, snapshot(self.doc if doc is None else doc, **kwargs))

    def test_same_material_keeps_decisions_as_history_without_auto_resolution(self):
        before = copy.deepcopy(self.baseline)
        first = self.compare()
        self.assertEqual(first, self.compare())
        self.assertEqual(self.baseline, before)
        self.assertEqual(first['summary']['unchanged'], 1)
        self.assertFalse(first['items'][0]['requires_recheck'])
        self.assertEqual(first['items'][0]['prior_decisions'], self.baseline['triage'])
        self.assertNotIn('resolved', json.dumps(first))

    def test_unique_same_paragraph_new_id_or_position_is_relocated(self):
        for mode in ('id', 'position'):
            doc = copy.deepcopy(self.doc)
            if mode == 'id': doc['manuscript']['paragraphs'][0]['id'] = 'moved'
            else: doc['manuscript']['paragraphs'].reverse()
            item = self.compare(doc)['items'][0]
            self.assertEqual(item['status'], 'relocated')
            self.assertTrue(item['requires_recheck'])

    def test_retained_quote_with_reversed_context_requires_recheck(self):
        self.doc['manuscript']['paragraphs'][0]['text'] += ' 上述主张仅为负面对照，不是本文结论。'
        item = self.compare()['items'][0]
        self.assertEqual(item['evidence'][0]['status'], 'context_changed')
        self.assertTrue(item['requires_recheck'])

    def test_duplicate_quote_elsewhere_is_ambiguous_even_when_old_id_exists(self):
        original = self.doc['manuscript']['paragraphs'][0]
        self.doc['manuscript']['paragraphs'].append({'id': 'duplicate', 'text': original['text']})
        mapped = self.compare()['items'][0]['evidence'][0]
        self.assertEqual((mapped['status'], mapped['match_count']), ('ambiguous', 2))

    def test_same_paragraph_duplicates_count_and_samples_are_bounded(self):
        quote = self.baseline['semantic']['findings'][0]['quote']
        self.doc['manuscript']['paragraphs'][0]['text'] = '\n'.join([quote] * 12)
        mapped = self.compare()['items'][0]['evidence'][0]
        self.assertEqual(mapped['match_count'], 12)
        self.assertEqual(len(mapped['matches']), 8)
        self.assertTrue(mapped['matches_truncated'])
        self.assertEqual(mapped['matches'][1]['start'], len(quote) + 1)

    def test_overlapping_occurrences_are_not_silently_unique(self):
        doc = copy.deepcopy(self.doc)
        doc['manuscript']['paragraphs'][0]['text'] = 'aaaaaaaa'
        baseline = baseline_fixture(doc)
        doc['manuscript']['paragraphs'][0]['text'] = 'aaaaaaaaa'
        item = compute_revision(baseline, snapshot(doc))['items'][0]['evidence'][0]
        self.assertEqual(item['match_count'], 2)

    def test_unicode_positions_are_explicit_and_end_exclusive(self):
        self.doc['manuscript']['paragraphs'][0]['text'] = '🔬 ' + self.doc['manuscript']['paragraphs'][0]['text']
        mapped = self.compare()['items'][0]['evidence'][0]
        match = mapped['matches'][0]
        self.assertEqual(mapped['position_unit'], 'unicode-code-points')
        self.assertEqual(match['start'], 2)
        self.assertEqual(self.doc['manuscript']['paragraphs'][0]['text'][match['start']:match['end']], mapped['original']['quote'])

    def test_deleted_primary_or_secondary_evidence_never_resolves(self):
        for index in (0, 1):
            doc = copy.deepcopy(self.doc)
            del doc['manuscript']['paragraphs'][index]
            item = self.compare(doc)['items'][0]
            self.assertEqual(item['status'], 'missing')
            self.assertEqual(item['evidence'][index]['status'], 'missing')
            self.assertTrue(item['requires_recheck'])

    def test_unquoted_context_change_still_requires_new_judgment(self):
        self.doc['manuscript']['paragraphs'][-1]['text'] += ' 新增限制说明。'
        report = self.compare()
        self.assertEqual(report['items'][0]['status'], 'unchanged')
        self.assertTrue(report['items'][0]['requires_recheck'])

    def test_rows_change_does_not_falsely_claim_text_changed(self):
        row = self.doc['experiment']['test_rows'][0]
        row['y_pred'] = 1 - row['y_pred']
        report = self.compare()
        self.assertTrue(report['dependencies_changed']['experiment'])
        self.assertTrue(report['dependencies_changed']['fact_values'])
        self.assertEqual(report['items'][0]['status'], 'unchanged')
        self.assertTrue(report['items'][0]['requires_recheck'])

    def test_same_calculations_changed_row_sources_are_distinguished(self):
        self.doc['experiment']['test_rows'].reverse()
        report = self.compare()
        self.assertFalse(report['dependencies_changed']['fact_values'])
        self.assertTrue(report['dependencies_changed']['fact_sources'])
        self.assertTrue(report['items'][0]['requires_recheck'])

    def test_reference_checks_or_provenance_only_change_requires_recheck(self):
        for kwargs, field in (({'refs': [{'status': 'unverified'}]}, 'reference_checks'),
                              ({'provenance': {'filename': 'new.txt', 'sha256': 'a'*64}}, 'provenance')):
            report = self.compare(**kwargs)
            self.assertFalse(report['dependencies_changed']['input'])
            self.assertTrue(report['dependencies_changed'][field])
            self.assertTrue(report['items'][0]['requires_recheck'])

    def test_current_model_and_triage_do_not_change_comparison_binding(self):
        blank = snapshot(self.doc)
        self.assertEqual(compute_revision(self.baseline, blank), compute_revision(self.baseline, self.baseline))

    def test_withheld_opinions_remain_withheld_and_have_no_migrated_decisions(self):
        baseline = copy.deepcopy(self.baseline)
        baseline['triage'] = []
        baseline['semantic']['withheld_findings'] = baseline['semantic']['findings']
        baseline['semantic']['findings'] = []
        report = compute_revision(baseline, snapshot(self.doc))
        self.assertEqual(report['summary']['withheld'], 1)
        self.assertEqual(report['items'][0]['source_group'], 'withheld')
        self.assertEqual(report['items'][0]['prior_decisions'], [])

    def test_legacy_primary_is_mapped_when_evidence_array_absent(self):
        baseline = copy.deepcopy(self.baseline)
        baseline['triage'] = []
        item = baseline['semantic']['findings'][0]
        item.pop('evidence'); item.pop('anchors')
        self.assertEqual(len(compute_revision(baseline, snapshot(self.doc))['items'][0]['evidence']), 1)

    def test_pending_baseline_and_completed_report_round_trip(self):
        current = snapshot(self.doc)
        for report in (None, self.compare()):
            payload = {**current, 'revision': {'baseline': self.baseline, 'report': report}}
            normalized = SessionStore.validate_payload(payload)
            audit = {'format': 'lunheng.audit.v5', 'reviews': normalized['history'],
                     **{key: normalized[key] for key in ('semantic', 'triage', 'reference_checks', 'provenance', 'revision')}}
            self.assertEqual(import_audit(audit), normalized)

    def test_top_level_null_revision_is_normalized_to_no_baseline(self):
        current = snapshot(self.doc)
        self.assertEqual(SessionStore.validate_payload({**current, 'revision': None}), current)
        audit = {'format': 'lunheng.audit.v5', 'reviews': current['history'],
                 **{key: current[key] for key in ('semantic', 'triage', 'reference_checks', 'provenance')},
                 'revision': None}
        self.assertEqual(import_audit(audit), current)

    def test_sqlite_get_recomputes_report_and_rejects_corrupted_saved_state(self):
        import sqlite3
        current = snapshot(self.doc)
        payload = {**current, 'revision': {'baseline': self.baseline, 'report': self.compare()}}
        with tempfile.TemporaryDirectory() as folder:
            store = SessionStore(Path(folder)/'sessions.db')
            sid = store.save(payload)
            self.assertEqual(store.get(sid)['revision']['report'], payload['revision']['report'])
            damaged = copy.deepcopy(payload)
            damaged['revision']['report']['items'][0]['requires_recheck'] = True
            with closing(sqlite3.connect(store.path)) as db:
                db.execute('UPDATE sessions SET payload=? WHERE id=?', (json.dumps(damaged), sid))
                db.commit()
            with self.assertRaisesRegex(ValueError, '修订影响报告'):
                store.get(sid)

    def test_combined_session_size_limit_includes_baseline(self):
        current = snapshot(self.doc)
        baseline = copy.deepcopy(self.baseline)
        # Finite metadata in a legacy semantic record is preserved by the archive.
        baseline['semantic']['legacy_note'] = 'x' * (3 * 1024 * 1024)
        baseline['triage'] = []
        current['semantic'] = copy.deepcopy(baseline['semantic'])
        SessionStore.validate_payload(baseline)
        SessionStore.validate_payload(current)
        with self.assertRaisesRegex(ValueError, '4 MiB'):
            SessionStore.validate_payload({**current, 'revision': {'baseline': baseline, 'report': None}})

    def test_forged_report_rejected_even_after_rehashing(self):
        report = self.compare()
        report['items'][0]['status'] = 'missing'
        report['report_hash'] = digest({key: value for key, value in report.items() if key != 'report_hash'})
        with self.assertRaises(ValueError): validate_revision({'baseline': self.baseline, 'report': report}, snapshot(self.doc))

    def test_old_target_or_modified_baseline_invalidates_report(self):
        report = self.compare()
        self.doc['manuscript']['title'] += ' revision'
        with self.assertRaises(ValueError): validate_revision({'baseline': self.baseline, 'report': report}, snapshot(self.doc))
        baseline = copy.deepcopy(self.baseline)
        baseline['triage'] = []
        with self.assertRaises(ValueError): validate_revision({'baseline': baseline, 'report': report}, snapshot())

    def test_nested_revision_and_unknown_revision_fields_are_rejected(self):
        for nested in (None, {'baseline': self.baseline, 'report': None}):
            with self.assertRaises(ValueError): compute_revision({**self.baseline, 'revision': nested}, snapshot(self.doc))
        with self.assertRaises(ValueError): SessionStore.validate_payload({**snapshot(self.doc), 'revision': {'baseline': self.baseline, 'report': None, 'trusted': True}})

    def test_v3_archive_is_usable_baseline_and_old_format_cannot_hide_revision(self):
        audit = json.loads((Path(__file__).resolve().parents[1] / 'data/v3_legacy_audit.json').read_text(encoding='utf-8'))
        baseline = import_audit(audit)
        self.assertTrue(compute_revision(baseline, baseline)['items'])
        audit['revision'] = {'baseline': self.baseline, 'report': None}
        with self.assertRaises(ValueError): import_audit(audit)

    def test_scope_omission_remains_unknown(self):
        from prototype.ingest import ingest_document
        from prototype.scope import select_document_pages
        with patch('prototype.ingest._pdf_pages', return_value=['First page context evidence.', 'Second page relevant evidence.', 'Last page additional evidence.']):
            original = ingest_document('paper.pdf', b'%PDF-independent-scope')
        baseline = baseline_fixture(original['document'], original['provenance'])
        selected = select_document_pages(original['document'], original['provenance'], 2, 3)
        report = compute_revision(baseline, snapshot(selected['document'], provenance=selected['provenance']))
        self.assertTrue(report['dependencies_changed']['review_scope'])
        self.assertTrue(report['scope']['omitted_pages_remain_unknown'])
        self.assertEqual(report['items'][0]['status'], 'missing')


class RevisionApiTests(unittest.TestCase):
    def setUp(self):
        from prototype.server import create_server
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(0, db_path=Path(self.tmp.name)/'sessions.db')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/api/revision'

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.tmp.cleanup()

    def post(self, data, origin=None):
        headers = {'Content-Type': 'application/json'}
        if origin: headers['Origin'] = origin
        request = urllib.request.Request(self.url, data=json.dumps(data).encode(), headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=8) as response: return response.status, json.load(response)
        except urllib.error.HTTPError as error: return error.code, json.load(error)

    def test_api_is_pure_and_never_creates_job_or_session(self):
        with patch.object(self.server.jobs, 'submit', side_effect=AssertionError('Forbidden model task')):
            status, data = self.post({'baseline': baseline_fixture(), 'current': snapshot()})
        self.assertEqual(status, 200)
        self.assertEqual(data['schema_version'], 'lunheng.revision.v1')
        self.assertEqual(self.server.jobs.jobs, {})
        self.assertEqual(self.server.session_store.list(), [])

    def test_invalid_extra_missing_corrupt_and_foreign_inputs_are_rejected(self):
        valid = {'baseline': baseline_fixture(), 'current': snapshot()}
        self.assertEqual(self.post(valid, 'https://foreign.invalid')[0], 403)
        damaged = copy.deepcopy(valid)
        damaged['baseline']['review']['input_snapshot']['manuscript']['title'] = 'corrupt'
        for data in ({}, {**valid, 'consent': True}, damaged):
            self.assertEqual(self.post(data)[0], 400)

    def test_corrupted_sqlite_get_is_rejected_with_http_error(self):
        import sqlite3
        baseline = baseline_fixture()
        current = snapshot()
        payload = {**current, 'revision': {'baseline': baseline, 'report': compute_revision(baseline, current)}}
        sid = self.server.session_store.save(payload)
        payload['revision']['report']['items'][0]['status'] = 'forged'
        with closing(sqlite3.connect(self.server.session_store.path)) as db:
            db.execute('UPDATE sessions SET payload=? WHERE id=?', (json.dumps(payload), sid))
            db.commit()
        request = urllib.request.Request(self.url.replace('/api/revision', '/api/sessions/'+sid))
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(error.exception.code, 400)


if __name__ == '__main__': unittest.main()
