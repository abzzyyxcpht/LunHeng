"""Build independent, frozen synthetic PDF fixtures without a verifier call.

The facts and expectations come only from a previously hashed source JSON.
This tool deliberately never imports the counterevidence verifier.
"""
from __future__ import annotations

import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from prototype.ingest import ingest_document
from prototype.scope import select_document_pages
from prototype.semantic_review import review_semantics
from prototype.quality_review import apply_quality
from prototype.engine import review
from prototype.session_store import SessionStore

SOURCE = ROOT / 'prototype/data/counterevidence_holdout_v2_source.json'
SOURCE_FREEZE = ROOT / 'evidence/counterevidence_holdout_v2_source_freeze.json'
OUTPUT = ROOT / 'prototype/data/counterevidence_holdout_v2.json'
PDF_DIR = ROOT / 'prototype/data/counterevidence_holdout_v2_pdfs'
RECEIPT = ROOT / 'evidence/counterevidence_holdout_v2_freeze.json'

# Verbatim factual atoms fixed before the first retrieval or model evaluation.
# They assess source-quotation completeness, not a model's paraphrase wording.
ANSWER_ATOMS = {
    'H2-01': ['at least 0.78', 'at least 180 milliseconds'],
    'H2-02': ['BrineLift and procedure N7', '0.40 molar sodium chloride',
              '25 degrees Celsius', '35 minutes'],
    'H2-03': ['meter finishes acquiring a reading',
              'alert is committed to the dashboard store',
              'processing batch size of one meter reading'],
    'H2-04': ['canonical galaxy identifier GID',
              'after linking repeat-exposure aliases to that identifier',
              'zero galaxies occurred in both partitions'],
    'H2-05': ['stage A at 60 degrees Celsius', 'dwell of 20 minutes',
              'Immediately after stage A', 'stage B at 120 degrees Celsius',
              '60-minute dwell'],
    'H2-06': ['initialization key is the random seed', '13, 29, and 47',
              'arithmetic mean', 'sample standard deviation'],
}


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def wrap_line(text, width=516, font='Helvetica', size=10):
    lines, current = [], ''
    for word in text.split():
        trial = (current + ' ' + word).strip()
        if current and stringWidth(trial, font, size) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


def make_pdf(pages):
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=letter, invariant=1)
    pdf.setAuthor('LunHeng independent synthetic holdout')
    pdf.setTitle(pages[0].splitlines()[0])
    for page_text in pages:
        assert page_text.isascii(), 'Fixture PDF text must remain ASCII English.'
        block = pdf.beginText(48, 744)
        block.setFont('Helvetica', 10)
        block.setLeading(15)
        for original_line in page_text.splitlines():
            for line in wrap_line(original_line):
                block.textLine(line)
        pdf.drawText(block)
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def construct(case):
    identifier = case['case_id']
    filename = identifier + '.pdf'
    pdf_content = make_pdf(case['pages'])
    pdf_path = PDF_DIR / filename
    pdf_path.write_bytes(pdf_content)
    imported = ingest_document(filename, pdf_content)
    document, provenance = imported['document'], imported['provenance']
    assert provenance['extraction_method'] == 'pypdf-text-only'
    assert provenance['page_count'] == 3
    assert provenance['sha256'] == sha256(pdf_content)
    paragraphs = document['manuscript']['paragraphs']
    assert [p['id'] for p in paragraphs] == ['PG1-P1', 'PG2-P1', 'PG3-P1']
    assert [p['page'] for p in paragraphs] == [1, 2, 3]
    for actual, source in zip(paragraphs, case['pages']):
        assert ' '.join(actual['text'].split()) == ' '.join(source.split()), identifier
    scoped = select_document_pages(document, provenance, 1, 1)
    candidate = {key: value for key, value in case['candidate'].items()
                 if key != 'additional_quote'}
    candidate.update(severity='medium', paragraph_id='PG1-P1', fact_ids=[])
    candidate['evidence'] = [{'paragraph_id': 'PG1-P1', 'quote': candidate['quote'], 'role': 'claim'}]
    if case['candidate'].get('additional_quote'):
        candidate['evidence'].append({'paragraph_id': 'PG1-P1',
                                     'quote': case['candidate']['additional_quote'],
                                     'role': 'counterevidence'})
    injected = {'findings': [candidate], 'limitations': ['Synthetic offline candidate injection; no model was called.']}
    semantic = review_semantics(scoped['document'], [], client=lambda _system, _user: {
        'text': json.dumps(injected, ensure_ascii=False),
        'stop_reason': 'end_turn',
        'model': 'offline-hand-authored-holdout-v2',
        'usage': {},
        'elapsed_ms': 0,
    }, _strict_schema=True)
    assert not semantic['rejected_findings'], (identifier, semantic['rejected_findings'])
    assert len(semantic['findings']) == 1
    decisions = {'decisions': [
        {'candidate_id': item['id'], 'verdict': 'keep',
         'reason': 'Offline injected necessity fixture, not a real model judgment.'}
        for item in semantic['findings']
    ]}
    semantic = apply_quality(semantic, scoped['document'], [], client=lambda _system, _user: {
        'text': json.dumps(decisions, ensure_ascii=False),
        'stop_reason': 'end_turn', 'model': 'offline-hand-authored-holdout-v2',
        'usage': {}, 'elapsed_ms': 0, 'request_id': 'offline',
    })
    assert semantic['quality']['status'] == 'completed', (identifier, semantic['quality']['status'])
    checked = SessionStore.validate_payload({
        'review': review(scoped['document']), 'semantic': semantic,
        'provenance': scoped['provenance'], 'reference_checks': [],
    })
    assert checked['provenance']['sha256'] == provenance['sha256']
    assert checked['review']['input_snapshot']['review_scope']['source_document_hash'] == provenance['sha256']
    assert checked['review']['input_snapshot']['review_scope']['omitted_pages'] == [2, 3]
    assert semantic['findings'][0]['basis'] == ('material_gap' if case['eligible'] else 'direct_conflict')
    fixture = {
        'id': identifier,
        'title': case['topic'],
        'pdf_path': pdf_path.relative_to(ROOT).as_posix(),
        'pdf_sha256': provenance['sha256'],
        'session': checked,
        'full_source': {'document': document, 'provenance': provenance},
        'expected': {
            'verdict': case['expected_status'],
            'eligible': case['eligible'],
            'gold_paragraph_ids': case.get('required_gold_paragraphs', []),
            'required_answer_substrings': ANSWER_ATOMS.get(identifier, []),
            'decoy_type': case['phenomenon'],
            'candidate_must_remain_unchanged': True,
            'auto_closed': False,
            'reason': case['gold_reason'],
        },
    }
    if case.get('acceptable_statuses'):
        fixture['expected']['acceptable_verdicts'] = case['acceptable_statuses']
        fixture['expected']['contradictory_paragraph_ids'] = ['PG2-P1', 'PG3-P1']
    if 'required_gold_paragraphs' in case:
        assert case['expected_status'] == 'counterevidence_found'
        assert set(case['required_gold_paragraphs']) <= {'PG2-P1', 'PG3-P1'}
        fixture['expected']['required_gold_paragraphs'] = case['required_gold_paragraphs']
    return fixture


def main():
    frozen = read_json(SOURCE_FREEZE)
    assert sha256(SOURCE.read_bytes()) == frozen['source_sha256'], 'Frozen facts were modified.'
    source = read_json(SOURCE)
    assert source['demo_case_id'] == 'H2-01'
    assert [c['case_id'] for c in source['cases']] == [f'H2-{i:02d}' for i in range(1, 14)]
    assert sum(c['eligible'] for c in source['cases']) == 12
    assert sum(c['expected_status'] == 'counterevidence_found' for c in source['cases']) == 6
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    cases = [construct(case) for case in source['cases']]
    dataset = {
        'schema': 'lunheng.counterevidence.holdout.v2',
        'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
        'independence': source['independence_contract'],
        'source_kind': 'synthetic-generated-three-page-English-PDF',
        'planned_eligible_cases': 12,
        'positive_cases': 6,
        'negative_cases': 6,
        'ineligible_controls': 1,
        'provider_calls_during_generation': 0,
        'source_specification_sha256': frozen['source_sha256'],
        'demo_case_id': source['demo_case_id'],
        'construction': 'Independent hand-authored synthetic cases; real 3-page PDFs; pypdf ingestion; physical page-1 review scope; validated offline generation and keep-necessity injections; no provider or counterevidence verifier call.',
        'limitations': [
            'Thirteen synthetic documents do not estimate general scientific-paper performance.',
            'Questions and expected decisions were authored from these synthetic facts, not independently annotated real manuscripts.',
            'English PDF text and one extracted paragraph per page isolate evidence relations from complex layout extraction.',
            'Strict preferred-verdict accuracy and permissive contradiction-safe accuracy must be distinguished.',
        ],
        'cases': cases,
    }
    write_json(OUTPUT, dataset)
    receipt = {
        'dataset_path': OUTPUT.relative_to(ROOT).as_posix(),
        'dataset_sha256': sha256(OUTPUT.read_bytes()),
        'source_specification_sha256': frozen['source_sha256'],
        'design_sha256': frozen['design_sha256'],
        'generator_path': Path(__file__).relative_to(ROOT).as_posix(),
        'generator_sha256': sha256(Path(__file__).read_bytes()),
        'demo_case_id': 'H2-01',
        'case_count': len(cases),
        'eligible_count': sum(c['expected']['eligible'] for c in cases),
        'positive_count': sum(c['expected']['verdict'] == 'counterevidence_found' for c in cases),
        'negative_count': sum(c['expected']['eligible'] and c['expected']['verdict'] != 'counterevidence_found' for c in cases),
        'ineligible_count': sum(not c['expected']['eligible'] for c in cases),
        'pdf_count': len(cases),
        'pdf_page_count': 39,
        'validation': 'All PDFs extracted exactly, all 13 scoped sessions validated, source bindings and gold omitted-page IDs checked.',
        'provider_api_calls': 0,
        'counterevidence_verifier_calls': 0,
        'offline_injection_stages': ['review_semantics: authored candidate', 'apply_quality: authored keep decision'],
        'core_files_changed': [],
        'pdf_sha256': {c['pdf_path']: c['pdf_sha256'] for c in cases},
    }
    write_json(RECEIPT, receipt)
    print(json.dumps({key: value for key, value in receipt.items() if key != 'pdf_sha256'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
