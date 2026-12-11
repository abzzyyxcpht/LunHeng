"""Offline transport tests: no unpublished manuscript is sent to Crossref."""
import unittest
from urllib.parse import unquote

try:
    from prototype import references
except ImportError:
    references = None

DOI = '10.1038/nature12373'
TITLE = 'Example scientific title'


def payload(doi=DOI, title=TITLE):
    return {'status': 200, 'body': {'status': 'ok', 'message': {
        'DOI': doi, 'title': [title], 'author': [{'given': 'A', 'family': 'Researcher'}],
        'published': {'date-parts': [[2020, 1, 1]]}}}}


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(references, 'DOI verification feature is not implemented')

    def run_check(self, reference=None, transport=None):
        doc = {'references': [reference or {'id': 'R1', 'doi': DOI, 'title': TITLE}],
               'manuscript': {'paragraphs': [{'id': 'P1', 'text': 'private text never sent'}]}}
        return references.check_references(doc, transport=transport or (lambda url, timeout: payload()))

    def test_normalizes_supported_doi_forms(self):
        for value in ('DOI: ' + DOI.upper(), 'https://doi.org/' + DOI, 'http://dx.doi.org/' + DOI, DOI + '.'):
            self.assertEqual(references.normalize_doi(value), DOI)

    def test_rejects_url_injection_and_bad_doi(self):
        for value in ('https://evil.test/' + DOI, 'file:///etc/passwd', '10.1/no', DOI + '\nHeader: attack',
                      'https://doi.org@evil.test/' + DOI, DOI + '?x=1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                references.normalize_doi(value)

    def test_match_contains_metadata_provenance_not_fulltext_verdict(self):
        check = self.run_check()['checks'][0]
        self.assertEqual(check['status'], 'metadata_match')
        self.assertEqual(check['support_status'], 'unverified')
        self.assertEqual(check['metadata']['year'], 2020)
        self.assertEqual(check['metadata']['authors'], ['A Researcher'])
        self.assertEqual(len(check['metadata_hash']), 64)
        self.assertTrue(check['checked_at'])
        self.assertTrue(check['source_url'].startswith('https://api.crossref.org/works/'))

    def test_title_mismatch_is_not_fulltext_claim(self):
        check = self.run_check({'id': 'R1', 'doi': DOI, 'title': 'Completely unrelated'})['checks'][0]
        self.assertEqual(check['status'], 'metadata_mismatch')
        self.assertEqual(check['support_status'], 'unverified')

    def test_no_title_matches_doi_only(self):
        check = self.run_check({'id': 'R1', 'doi': DOI})['checks'][0]
        self.assertEqual(check['status'], 'metadata_match')
        self.assertEqual(check['compared_fields'], ['doi'])

    def test_not_found_is_not_fabrication(self):
        check = self.run_check(transport=lambda u, t: {'status': 404, 'body': {}})['checks'][0]
        self.assertEqual(check['status'], 'not_found')
        self.assertEqual(check['support_status'], 'unverified')
        self.assertIn('不等于伪造', check['message'])

    def test_duplicate_dois_share_request_but_keep_separate_checks(self):
        calls = []
        def fetch(url, timeout):
            calls.append(url)
            return payload()
        result = references.check_references({'references': [
            {'id': 'R1', 'doi': DOI, 'title': TITLE},
            {'id': 'R2', 'doi': 'https://doi.org/' + DOI, 'title': 'Other'}]}, fetch)
        self.assertEqual(len(calls), 1)
        self.assertEqual([c['status'] for c in result['checks']], ['metadata_match', 'metadata_mismatch'])

    def test_only_encoded_doi_is_sent_to_fixed_origin(self):
        calls = []
        def fetch(url, timeout):
            calls.append((url, timeout))
            return payload()
        self.run_check(transport=fetch)
        self.assertEqual(calls[0][0], 'https://api.crossref.org/works/10.1038%2Fnature12373')
        self.assertLessEqual(calls[0][1], 8)
        self.assertNotIn('private', calls[0][0])

    def test_invalid_doi_never_calls_network(self):
        calls = []
        result = self.run_check({'id': 'R1', 'doi': 'bad'}, lambda *args: calls.append(args))
        self.assertEqual(calls, [])
        self.assertEqual(result['checks'][0]['status'], 'invalid')

    def test_429_retry_is_bounded(self):
        calls = []
        def fetch(*args):
            calls.append(args)
            return {'status': 429, 'body': {}}
        result = self.run_check(transport=fetch)
        self.assertEqual(result['checks'][0]['status'], 'unavailable')
        self.assertEqual(len(calls), 2)

    def test_timeout_retry_is_bounded(self):
        calls = []
        def fetch(*args):
            calls.append(args)
            raise TimeoutError('simulated timeout')
        self.assertEqual(self.run_check(transport=fetch)['checks'][0]['status'], 'unavailable')
        self.assertEqual(len(calls), 2)

    def test_retry_can_recover(self):
        responses = iter([{'status': 503, 'body': {}}, payload()])
        self.assertEqual(self.run_check(transport=lambda *args: next(responses))['checks'][0]['status'], 'metadata_match')

    def test_malformed_success_response_is_unavailable(self):
        for body in ('not json', {}, {'message': {'title': [TITLE]}}):
            with self.subTest(body=body):
                check = self.run_check(transport=lambda *args: {'status': 200, 'body': body})['checks'][0]
                self.assertEqual(check['status'], 'unavailable')

    def test_wrong_doi_response_is_mismatch(self):
        check = self.run_check(transport=lambda *args: payload(doi='10.1000/other'))['checks'][0]
        self.assertEqual(check['status'], 'metadata_mismatch')

    def test_year_mismatch_is_exposed(self):
        check = self.run_check({'id': 'R1', 'doi': DOI, 'year': 1999})['checks'][0]
        self.assertEqual(check['status'], 'metadata_mismatch')
        self.assertIn('year', check['mismatched_fields'])

    def test_malformed_author_list_cannot_crash_request(self):
        check = self.run_check({'id': 'R1', 'doi': DOI, 'authors': [None, 4]})['checks'][0]
        self.assertEqual(check['status'], 'metadata_mismatch')

    def test_balanced_parentheses_in_doi_are_preserved(self):
        doi = '10.1002/(sici)1099-0844(199912)17:4<290::aid-cbf849>3.0.co;2-p'
        # This conservative prototype rejects angle brackets, rather than treating them as HTML.
        with self.assertRaises(ValueError):
            references.normalize_doi(doi)
        self.assertEqual(references.normalize_doi('10.1000/example(2020)'), '10.1000/example(2020)')

    def test_maximum_twenty_unique_network_requests(self):
        calls = []
        def fetch(url, timeout):
            calls.append(url)
            return payload(doi=unquote(url.rsplit('/', 1)[-1]))
        result = references.check_references({'references': [
            {'id': f'R{i}', 'doi': f'10.1000/item{i}'} for i in range(25)]}, fetch)
        self.assertEqual(len(calls), 20)
        self.assertEqual(len(result['checks']), 25)
        self.assertEqual(result['checks'][-1]['status'], 'unavailable')
        self.assertTrue(result['warnings'])


if __name__ == '__main__':
    unittest.main()
