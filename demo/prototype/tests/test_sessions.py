import copy
import hashlib
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from prototype.engine import review, rebuttal, sample_input, sample_revision, digest, verify_review
from prototype.session_store import SessionStore
from prototype.expert_panel import run_expert_panel
from prototype.tests.test_expert_panel import build_table, fake_client, one_role_each
from prototype.references import check_references
from prototype.tests.test_references import DOI, TITLE, payload as metadata_response
from prototype.tests.test_triage import fixture as semantic_fixture


class SessionStoreTests(unittest.TestCase):
    def setUp(self):
        temp_root = Path(__file__).resolve().parents[2] / 'build' / 'tests'
        temp_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temp_root)
        self.path = Path(self.temp.name) / 'sessions.sqlite3'
        self.store = SessionStore(self.path)
        self.review = review(sample_input())

    def tearDown(self):
        self.temp.cleanup()

    def test_round_trip_survives_new_store(self):
        sid = self.store.save({'review': self.review})
        loaded = SessionStore(self.path).get(sid)
        self.assertEqual(loaded['review'], self.review)
        self.assertEqual(loaded['history'], [self.review])
        self.assertEqual(self.store.list()[0]['id'], sid)

    def test_blank_title_is_findable_in_new_and_older_library_records(self):
        paper = sample_input()
        paper['manuscript']['title'] = ' \t　'
        saved = review(paper)
        sid = self.store.save({'review': saved})
        self.assertEqual(self.store.list()[0]['title'], '未命名稿件')
        with self.store._connect() as db:
            db.execute('UPDATE sessions SET title=? WHERE id=?', (paper['manuscript']['title'], sid))
        self.assertEqual(self.store.list()[0]['title'], '未命名稿件')
        self.assertEqual(self.store.get(sid)['review'], saved)

    def test_complete_two_version_history_survives_restart(self):
        latest = rebuttal(self.review, sample_revision(), '补交记录并修订主张')
        history = [self.review, latest]
        sid = self.store.save({'review': latest, 'history': history})
        loaded = SessionStore(self.path).get(sid)
        self.assertEqual(loaded['history'], history)
        self.assertEqual(loaded['review'], latest)
        self.assertEqual(loaded['history'][0]['input_snapshot'], sample_input())
        self.assertEqual(loaded['history'][1]['input_snapshot'], sample_revision())
        self.assertNotEqual(loaded['history'][0]['input_hash'], loaded['history'][1]['input_hash'])

    def test_rejects_individually_valid_but_disconnected_history(self):
        other_first = review(sample_revision())
        other_latest = rebuttal(other_first, sample_input(), '另一个审查链')
        self.assertTrue(verify_review(self.review))
        self.assertTrue(verify_review(other_latest))
        with self.assertRaisesRegex(ValueError, '事件链'):
            self.store.save({'review': other_latest, 'history': [self.review, other_latest]})

    def test_rejects_history_with_a_different_latest_review(self):
        latest = rebuttal(self.review, sample_revision(), '第一份回应')
        other_latest = rebuttal(self.review, sample_revision(), '另一份回应')
        self.assertEqual(latest['input_hash'], other_latest['input_hash'])
        with self.assertRaisesRegex(ValueError, '末版'):
            self.store.save({'review': latest, 'history': [self.review, other_latest]})

    def test_rejects_history_in_reverse_version_order(self):
        latest = rebuttal(self.review, sample_revision())
        with self.assertRaisesRegex(ValueError, '递增'):
            self.store.save({'review': self.review, 'history': [latest, self.review]})

    def test_rejects_duplicate_history_versions(self):
        with self.assertRaisesRegex(ValueError, '递增'):
            self.store.save({'review': self.review, 'history': [self.review, self.review]})

    def test_independent_review_chains_keep_all_snapshots(self):
        first_latest = rebuttal(self.review, sample_revision(), '第一轮修订')
        second_doc = sample_input()
        second_doc['case_id'] = 'second-independent-review'
        second_initial = review(second_doc)
        second_latest = rebuttal(second_initial, sample_revision(), '第二轮修订')
        history = [self.review, first_latest, second_initial, second_latest]
        sid = self.store.save({'review': second_latest, 'history': history})
        loaded = SessionStore(self.path).get(sid)
        self.assertEqual(loaded['history'], history)
        self.assertEqual([item['version'] for item in loaded['history']], [1, 2, 1, 2])

    def test_rejects_old_genesis_reused_after_another_chain(self):
        first_latest = rebuttal(self.review, sample_revision())
        second_doc = sample_input()
        second_doc['case_id'] = 'second-independent-review'
        second_initial = review(second_doc)
        second_latest = rebuttal(second_initial, sample_revision())
        history = [self.review, first_latest, second_initial, second_latest, self.review]
        with self.assertRaisesRegex(ValueError, '起始事件.*重复'):
            self.store.save({'review': self.review, 'history': history})

    def test_rejects_tampered_historical_snapshot(self):
        latest = rebuttal(self.review, sample_revision())
        tampered = copy.deepcopy(self.review)
        tampered['input_snapshot']['manuscript']['paragraphs'][0]['text'] = '篡改初始证据'
        with self.assertRaisesRegex(ValueError, '历史审查记录校验失败'):
            self.store.save({'review': latest, 'history': [tampered, latest]})

    def test_history_requires_a_nonempty_array(self):
        for history in (None, [], {}, 'history'):
            with self.subTest(history=history), self.assertRaisesRegex(ValueError, '历史.*数组'):
                self.store.save({'review': self.review, 'history': history})

    def test_history_rejects_more_than_fifty_versions(self):
        with self.assertRaisesRegex(ValueError, '50'):
            self.store.save({'review': self.review, 'history': [self.review] * 51})

    def test_fifty_valid_versions_can_be_saved(self):
        history = [self.review]
        for version in range(2, 51):
            history.append(rebuttal(history[-1], response=f'第{version}版补充说明'))
        sid = self.store.save({'review': history[-1], 'history': history})
        self.assertEqual(len(self.store.get(sid)['history']), 50)

    def test_four_mib_limit_includes_all_historical_snapshots(self):
        initial_doc = sample_input()
        initial_doc['supplement'] = 'x' * (2 * 1024 * 1024)
        initial = review(initial_doc)
        latest = rebuttal(initial, sample_revision(), '删除大型附件后的版本')
        # The latest snapshot is small; an oversized first snapshot remains part
        # of history and must still count toward the single-session size limit.
        oversized_history = [initial, latest]
        extra = 'x' * (2 * 1024 * 1024)
        with self.assertRaisesRegex(ValueError, '4 MiB'):
            self.store.save({'review': latest, 'history': oversized_history,
                             'reference_checks': [{'evidence_note': extra}]})

    def test_rejects_tampered_review(self):
        damaged = copy.deepcopy(self.review)
        damaged['summary']['confirmed'] = 0
        with self.assertRaises(ValueError):
            self.store.save({'review': damaged})

    def test_rejects_semantic_from_other_material(self):
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'semantic': {'input_hash': '0' * 64, 'findings': []}})

    def test_saves_bound_semantic(self):
        semantic = {'input_hash': self.review['input_hash'], 'reference_checks_hash': digest([]), 'findings': [], 'status': 'completed'}
        sid = self.store.save({'review': self.review, 'semantic': semantic})
        self.assertEqual(self.store.get(sid)['semantic'], semantic)

    def test_rejects_forged_withheld_quote_and_nested_evidence(self):
        doc, original = semantic_fixture()
        for group in ('findings', 'withheld_findings'):
            semantic = copy.deepcopy(original)
            candidate = copy.deepcopy(semantic['findings'][0])
            candidate['quote'] = 'not-in-manuscript'
            semantic[group] = [candidate]
            with self.subTest(group=group, kind='main-quote'):
                with self.assertRaisesRegex(ValueError, '原文定位'):
                    self.store.save({'review': review(doc), 'semantic': semantic})
        semantic = copy.deepcopy(original)
        candidate = semantic['findings'][0]
        candidate['evidence'] = [{'paragraph_id': candidate['paragraph_id'], 'quote': 'not-in-manuscript'}]
        with self.assertRaisesRegex(ValueError, '原文定位'):
            self.store.save({'review': review(doc), 'semantic': semantic})

    def test_unknown_id_is_missing(self):
        self.assertIsNone(self.store.get('a' * 32))

    def test_concurrent_saves_and_delete_at_capacity_use_one_transaction_per_write(self):
        seed = self.store.save({'review': self.review})
        with self.store._connect() as db:
            db.executemany('INSERT INTO sessions SELECT ?,title,version,saved_at,payload FROM sessions WHERE id=?',
                           ((f'{i:032x}', seed) for i in range(998)))
        barrier = threading.Barrier(8)

        def write(delete):
            barrier.wait(timeout=10)
            if delete:
                self.assertTrue(self.store.delete('0' * 32))
                return 0
            try:
                self.store.save({'review': self.review})
                return 1
            except ValueError as error:
                self.assertIn('1000', str(error))
                return 0

        with ThreadPoolExecutor(max_workers=8) as pool:
            written = sum(pool.map(write, [False] * 7 + [True]))
        with self.store._connect() as db:
            count, = db.execute('SELECT COUNT(*) FROM sessions').fetchone()
        self.assertIn(written, (1, 2))
        self.assertEqual(count, 998 + written)
        if count == 999:
            self.store.save({'review': self.review})
        with self.assertRaisesRegex(ValueError, '1000'):
            self.store.save({'review': self.review})
        self.assertTrue(self.store.delete(seed))
        self.assertIsNotNone(self.store.get(self.store.save({'review': self.review})))

    def test_path_like_id_rejected(self):
        with self.assertRaises(ValueError):
            self.store.get('../../credentials')

    def test_different_sessions_keep_independent_snapshots(self):
        a = self.store.save({'review': self.review})
        b = self.store.save({'review': self.review})
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.store.list()), 2)

    def test_rejects_unknown_top_level_payload(self):
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'api_key': 'must-not-be-saved'})

    def test_rejects_stale_reference_binding(self):
        semantic = {'input_hash': self.review['input_hash'], 'reference_checks_hash': digest([]), 'findings': []}
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'semantic': semantic, 'reference_checks': [{'doi': 'changed'}]})

    def reference_fixture(self):
        doc = sample_input()
        doc['references'] = [{'id': 'R1', 'paragraph_id': 'P1', 'doi': DOI, 'title': TITLE}]
        checks = check_references(doc, transport=lambda *args: metadata_response())
        return doc, checks

    def test_reference_results_cannot_follow_an_edited_citation(self):
        doc, checks = self.reference_fixture()
        for field, value in (('id', 'R2'), ('doi', '10.1000/other'),
                             ('title', 'Another paper'), ('paragraph_id', 'P2')):
            with self.subTest(field=field):
                changed = copy.deepcopy(doc)
                changed['references'][0][field] = value
                with self.assertRaisesRegex(ValueError, '引文'):
                    self.store.save({'review': review(changed), 'reference_checks': checks})
        self.assertEqual(self.store.list(), [])

    def test_reference_query_identity_and_id_aliases_must_agree(self):
        doc, checks = self.reference_fixture()
        for field, value in (('id', 'R2'), ('reference_id', 'R2'),
                             ('doi', '10.1000/other'), ('supplied_doi', '10.1000/other'),
                             ('source_url', 'https://api.crossref.org/works/10.1000%2Fother')):
            with self.subTest(field=field):
                edited = copy.deepcopy(checks)
                edited['checks'][0][field] = value
                with self.assertRaisesRegex(ValueError, '引文'):
                    self.store.save({'review': review(doc), 'reference_checks': edited})
        self.assertEqual(self.store.list(), [])

    def test_reference_identity_is_checked_even_in_sparse_legacy_results(self):
        doc, _ = self.reference_fixture()
        for check in ({'id': 'unknown'}, {'reference_id': 'unknown'},
                      {'doi': '10.1000/other'}, {'supplied_doi': '10.1000/other'},
                      {'source_url': 'https://api.crossref.org/works/10.1000%2Fother'}):
            with self.subTest(check=check), self.assertRaisesRegex(ValueError, '引文'):
                self.store.save({'review': review(doc), 'reference_checks': [check]})
        self.assertEqual(self.store.list(), [])

    def test_reference_elements_and_envelopes_are_validated_before_save(self):
        for refs in ([None], ['R1'], [[]], {'checks': None}, {'summary': {}}):
            with self.subTest(refs=refs), self.assertRaisesRegex(ValueError, '引文'):
                self.store.save({'review': self.review, 'reference_checks': refs})
        self.assertEqual(self.store.list(), [])

    def test_reference_equivalent_dois_and_sparse_history_remain_compatible(self):
        doc, checks = self.reference_fixture()
        doc['references'][0]['doi'] = 'https://doi.org/' + DOI.upper()
        variants = [checks, checks['checks'], [{'id': 'R1', 'status': 'metadata_match'}],
                    [{'doi': DOI}], [{'status': 'unverified'}]]
        from prototype.report_export import build_author_report
        from prototype.audit_io import import_audit
        for refs in variants:
            with self.subTest(refs=refs):
                before = copy.deepcopy(refs)
                audit = {'reviews': [review(doc)], 'reference_checks': refs}
                session = import_audit(audit)
                sid = self.store.save(session)
                loaded = SessionStore(self.path).get(sid)
                expected = refs['checks'] if isinstance(refs, dict) else refs
                self.assertEqual(loaded['reference_checks'], expected)
                self.assertIn('引文登记核验', build_author_report(loaded)['markdown'])
                self.assertEqual(refs, before)

    def test_reference_provider_mismatch_and_failed_queries_are_valid_records(self):
        doc, _ = self.reference_fixture()
        responses = [metadata_response(doi='10.1000/provider-returned-other'),
                     metadata_response(doi=DOI.replace('nature', 'nature-')),
                     metadata_response(title='Different registered title'),
                     {'status': 404, 'body': {}}, {'status': 403, 'body': {}}]
        for response in responses:
            with self.subTest(response=response):
                checks = check_references(doc, transport=lambda *args: response)
                sid = self.store.save({'review': review(doc), 'reference_checks': checks})
                self.assertEqual(self.store.get(sid)['reference_checks'], checks['checks'])
        doc['references'][0]['doi'] = 'invalid original DOI'
        checks = check_references(doc, transport=lambda *args: self.fail('No query expected'))
        sid = self.store.save({'review': review(doc), 'reference_checks': checks})
        self.assertEqual(self.store.get(sid)['reference_checks'][0]['status'], 'invalid')

    def test_legacy_rejected_findings_must_be_an_array_of_records(self):
        for rejected in (None, {}, 'rejected', [None], [[]], ['bad']):
            with self.subTest(rejected=rejected):
                semantic = {'input_hash': self.review['input_hash'],
                            'reference_checks_hash': digest([]), 'findings': [],
                            'rejected_findings': rejected}
                with self.assertRaisesRegex(ValueError, '模型'):
                    self.store.save({'review': self.review, 'semantic': semantic})
        self.assertEqual(self.store.list(), [])

    def test_legacy_display_fields_cannot_break_saved_reports(self):
        doc, original = semantic_fixture()
        changes = [((), 'status', {}), (('findings', 0), 'basis', []),
                   (('findings', 0), 'assessment', {}),
                   (('findings', 0), 'assessment_reason', {'reason': 'bad'}),
                   ((), 'rejected_findings', [{'index': 0, 'reason': ['bad']}])]
        for path, field, value in changes:
            with self.subTest(path=path, field=field):
                semantic = copy.deepcopy(original)
                target = semantic
                for key in path:
                    target = target[key]
                target[field] = value
                with self.assertRaisesRegex(ValueError, '模型'):
                    self.store.save({'review': review(doc), 'semantic': semantic})
        self.assertEqual(self.store.list(), [])

    def test_valid_legacy_rejections_survive_import_restart_and_export(self):
        from prototype.audit_io import import_audit
        from prototype.report_export import build_author_report
        doc, semantic = semantic_fixture()
        semantic['rejected_findings'] = [{'index': 0, 'code': 'quote_not_found',
                                          'reason': 'Legacy rejection retained.'}]
        archive = {'reviews': [review(doc)], 'semantic': semantic}
        sid = self.store.save(import_audit(archive))
        loaded = SessionStore(self.path).get(sid)
        self.assertEqual(loaded['semantic'], semantic)
        report = build_author_report(loaded)
        self.assertEqual(report['summary']['semantic_rejected'], 1)
        self.assertIn('Legacy rejection retained.', report['html'])

    def test_legacy_withheld_identity_is_validated_before_save(self):
        doc, original = semantic_fixture()
        candidate = original['findings'][0]
        for withheld in ({}, {**candidate, 'id': []}, {**candidate, 'paragraph_id': []}):
            with self.subTest(withheld=withheld):
                semantic = {**original, 'withheld_findings': [withheld]}
                with self.assertRaises(ValueError):
                    self.store.save({'review': review(doc), 'semantic': semantic})
        self.assertEqual(self.store.list(), [])

    def test_legacy_evidence_quote_is_validated_before_save(self):
        doc, original = semantic_fixture()
        source = original['findings'][0]['evidence'][0]
        for group in ('findings', 'withheld_findings'):
            for evidence in ({'quote': None}, {**source, 'quote': None},
                             {**source, 'quote': []}, {**source, 'paragraph_id': []}):
                with self.subTest(group=group, evidence=evidence):
                    candidate = {**original['findings'][0], 'evidence': [evidence]}
                    # The primary quote/anchor remain valid; only the auxiliary
                    # evidence is malformed. Rejection must precede INSERT.
                    semantic = {**original, group: [candidate]}
                    with self.assertRaises(ValueError):
                        self.store.save({'review': review(doc), 'semantic': semantic})
        self.assertEqual(self.store.list(), [])

    def test_rejects_invented_quote_even_with_matching_input(self):
        semantic = {'input_hash': self.review['input_hash'], 'reference_checks_hash': digest([]),
                    'findings': [{'paragraph_id': 'P2', 'quote': 'invented words not in this paper', 'source_anchor': {}}]}
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'semantic': semantic})

    def test_rejects_anchor_with_different_paragraph_id(self):
        paragraph = self.review['input_snapshot']['manuscript']['paragraphs'][1]
        quote = paragraph['text']
        semantic = {'input_hash': self.review['input_hash'], 'reference_checks_hash': digest([]),
                    'findings': [{'paragraph_id': paragraph['id'], 'quote': quote,
                                  'source_anchor': {'kind': 'paragraph', 'ref': 'P999', 'paragraph_id': 'P999',
                                    'content_hash': hashlib.sha256(quote.encode()).hexdigest(),
                                    'quote_hash': hashlib.sha256(quote.encode()).hexdigest()}}]}
        with self.assertRaises(ValueError):
            self.store.save({'review': self.review, 'semantic': semantic})

    def test_rejects_stale_panel_projection_even_when_raw_outputs_still_replay(self):
        blind = one_role_each()
        blind['statistics'] = '{invalid'
        panel = run_expert_panel(sample_input(), client=fake_client(build_table(blind)))
        self.assertEqual(panel['status'], 'partial')
        changes = [
            (('status',), 'completed'),
            (('roles', 1, 'status'), 'completed'),
            (('roles', 1, 'blind', 'status'), 'completed'),
            (('roles', 0, 'blind', 'findings'), []),
            (('roles', 0, 'name'), '过期角色名称'),
            (('roles', 0, 'cross_exam', 'responses'), []),
        ]
        for path, value in changes:
            with self.subTest(path=path):
                edited = copy.deepcopy(panel)
                target = edited
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaisesRegex(ValueError, '评审团'):
                    self.store.save({'review': self.review, 'expert_panel': edited})
        self.assertEqual(self.store.list(), [])

    def test_valid_partial_panel_survives_restart_without_a_model(self):
        blind = one_role_each()
        blind['statistics'] = '{invalid'
        panel = run_expert_panel(sample_input(), client=fake_client(build_table(blind)))
        with patch('prototype.expert_panel.call_model', side_effect=AssertionError('model forbidden')):
            sid = self.store.save({'review': self.review, 'expert_panel': panel})
            loaded = SessionStore(self.path).get(sid)
        self.assertEqual(loaded['expert_panel'], panel)
        self.assertEqual(loaded['expert_panel']['status'], 'partial')


if __name__ == '__main__':
    unittest.main()
