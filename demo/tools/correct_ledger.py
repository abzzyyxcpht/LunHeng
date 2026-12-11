"""Recompute the frozen-measurement ledger of a finished summary file.

The ledger is built by scanning the shipped artefacts, so it can only be final
after the run's own summary exists. An earlier harness version computed it
before writing the summary, which left the current run's ledger row carrying
the previous run's timestamp. This script applies the harness's own ledger
function to an existing summary and records the correction in the file, so the
artefact states what was corrected and why.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from evaluate_end_to_end import frozen_measurement_ledger  # noqa: E402


def correct(path: Path):
    document = json.loads(path.read_text(encoding='utf-8'))
    before = document.get('frozen_measurement_ledger') or {}
    rows = frozen_measurement_ledger()
    document['frozen_measurement_ledger'] = {
        'rule': before.get('rule', ''),
        'frozen_set_executions_recorded_including_this_one': len(rows),
        'executions': rows,
        'correction': {
            'corrected_at_utc': document.get('completed_at_utc'),
            'what': ('The ledger row for this file previously carried the previous run\'s '
                     'timestamp and source hashes, because the harness computed the ledger '
                     'before writing this summary. The row is recomputed from the artefacts '
                     'on disk and now carries this run\'s own start time and hashes.'),
            'why': ('The ledger is the artefact a reviewer counts frozen-cohort executions '
                    'from, so each row must describe the run that produced that file.'),
            'unchanged': ('No measurement, case, label, metric, prompt or threshold was '
                          'changed. The per-case attempt files carry the real per-case '
                          'timestamps and are shipped next to this summary.'),
            'row_count_before': before.get('frozen_set_executions_recorded_including_this_one'),
            'row_count_after': len(rows),
        },
    }
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding='utf-8')
    return len(rows)


def main():
    targets = [Path(arg) if Path(arg).is_absolute() else ROOT / arg for arg in sys.argv[1:]]
    if not targets:
        targets = [ROOT / 'evidence/e2e_panel_all_validation.json',
                   ROOT / 'evidence/e2e_semantic_all_validation.json',
                   ROOT / 'evidence/e2e_deterministic_all_validation.json']
    for path in targets:
        if not path.exists():
            print('skip (absent):', path.name)
            continue
        count = correct(path)
        print(f'corrected ledger: {path.name} -> {count} executions')


if __name__ == '__main__':
    main()
