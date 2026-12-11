import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from prototype.engine import review
from prototype.ingest import ingest_document
from prototype.session_store import SessionStore

class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        with patch('prototype.ingest._pdf_pages',return_value=['A public title\n\nEvidence from the measured synthetic records is fully\nreported in the methods.']):
            self.imported=ingest_document('paper.pdf',b'%PDF-test-fixture')
        self.doc=self.imported['document'];self.provenance=self.imported['provenance']
        self.temp=tempfile.TemporaryDirectory();self.store=SessionStore(Path(self.temp.name)/'data.db')
    def tearDown(self):self.temp.cleanup()
    def payload(self,provenance=None):
        return {'review':review(self.doc),'provenance':self.provenance if provenance is None else provenance}
    def test_raw_pdf_text_and_edits_survive_save_restore(self):
        sid=self.store.save(self.payload())
        self.assertEqual(self.store.get(sid)['provenance'],self.provenance)
    def test_tampered_raw_text_hash_or_edits_are_rejected(self):
        for field,value in [('raw_text','fabricated text'),('raw_sha256','0'*64),('normalized_sha256','1'*64),('normalization_edits',[])]:
            p=copy.deepcopy(self.provenance)
            p['text_sources'][-1][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):self.store.save(self.payload(p))
    def test_missing_or_duplicate_source_paragraph_rejected(self):
        for sources in (self.provenance['text_sources'][:-1],self.provenance['text_sources']+[self.provenance['text_sources'][0]]):
            p=copy.deepcopy(self.provenance);p['text_sources']=sources
            with self.assertRaises(ValueError):self.store.save(self.payload(p))
    def test_changed_current_text_cannot_reuse_old_provenance(self):
        self.doc['manuscript']['paragraphs'][-1]['text']+=' Changed.'
        with self.assertRaises(ValueError):self.store.save(self.payload())
    def test_non_pdf_legacy_provenance_and_no_provenance_are_supported(self):
        imported=ingest_document('note.md',b'# Title\n\nA bounded claim.')
        sid=self.store.save({'review':review(imported['document']),'provenance':imported['provenance']})
        self.assertEqual(self.store.get(sid)['provenance'],imported['provenance'])
        self.store.save({'review':review(imported['document'])})

if __name__=='__main__':unittest.main()
