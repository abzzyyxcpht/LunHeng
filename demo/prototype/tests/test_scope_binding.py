import copy
import unittest
from unittest.mock import patch
from prototype.ingest import ingest_document
from prototype.provenance import validate_provenance
from prototype.engine import digest,review
from prototype.session_store import SessionStore

class ScopeBindingTests(unittest.TestCase):
    def setUp(self):
        with patch('prototype.ingest._pdf_pages',return_value=['First page with enough words.','Second page with other content.','Third page is omitted.']):
            source=ingest_document('pages.pdf',b'%PDF-fixture')
        self.doc=copy.deepcopy(source['document']);self.prov=copy.deepcopy(source['provenance'])
        source_hash=self.prov['sha256']
        self.doc['manuscript']['paragraphs']=self.doc['manuscript']['paragraphs'][:2]
        self.prov['text_sources']=self.prov['text_sources'][:2]
        self.prov['paragraph_count']=2
        scope={'kind':'pdf-page-range','start_page':1,'end_page':2,'total_pages':3,
               'reviewed_pages':[1,2],'omitted_pages':[3],'source_document_hash':source_hash}
        self.doc['review_scope']=copy.deepcopy(scope);self.prov['review_scope']=copy.deepcopy(scope)
    def test_matching_scope_is_validated(self):
        validate_provenance(self.doc,self.prov)
        SessionStore.validate_payload({'review':review(self.doc),'provenance':self.prov})
    def test_forged_coverage_or_range_is_rejected(self):
        for changes in ({'reviewed_pages':[1,2,3]},{'omitted_pages':[]},{'start_page':False},{'total_pages':2},{'end_page':1},{'source_document_hash':'x'},{'source_document_hash':'f'*64}):
            doc=copy.deepcopy(self.doc);prov=copy.deepcopy(self.prov)
            doc['review_scope'].update(changes);prov['review_scope'].update(changes)
            with self.subTest(changes=changes),self.assertRaises(ValueError):validate_provenance(doc,prov)
    def test_one_sided_scope_and_missing_provenance_rejected(self):
        prov=copy.deepcopy(self.prov);del prov['review_scope']
        with self.assertRaises(ValueError):validate_provenance(self.doc,prov)
        with self.assertRaises(ValueError):validate_provenance(self.doc,None)
        doc=copy.deepcopy(self.doc);del doc['review_scope']
        with self.assertRaises(ValueError):validate_provenance(doc,self.prov)
    def test_paragraph_outside_range_or_page_locator_mismatch_rejected(self):
        for field in ('page','locator'):
            doc=copy.deepcopy(self.doc)
            if field=='page':doc['manuscript']['paragraphs'][0]['page']=3
            else:doc['manuscript']['paragraphs'][0]['locator']['page']=3
            with self.assertRaises(ValueError):validate_provenance(doc,self.prov)
    def test_model_scope_validation_does_not_require_raw_sidecar(self):
        try:from prototype.scope_validation import validate_review_scope
        except ImportError:self.fail('Review scope validation is not implemented')
        validate_review_scope(self.doc)
        altered=copy.deepcopy(self.doc);altered['review_scope']['omitted_pages']=[]
        with self.assertRaises(ValueError):validate_review_scope(altered)

if __name__=='__main__':unittest.main()
