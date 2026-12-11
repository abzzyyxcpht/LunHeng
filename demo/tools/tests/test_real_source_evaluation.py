"""真实源稿评测协议的最小可复现行为。"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from tools.evaluate_real_sources import evaluate


MAIN = ('\\documentclass{article}\n\\usepackage{booktabs}\n\\title{Fixture}\n'
        '\\begin{document}\n\\input{sections/abstract}\n\\input{tables/results}\n\\end{document}\n')
ABSTRACT = ('We present XNet, a lightweight attention block.\n'
            'On CIFAR-10, XNet reaches 92.4\\% test accuracy in our experiments.\n')
TABLE = ('\\begin{table}\n\\caption{Accuracy (\\%) on CIFAR-10.}\n'
         '\\begin{tabular}{lc}\n\\toprule\nMethod & Test accuracy \\\\\n\\midrule\n'
         'XNet (ours) & 92.4 \\\\\n\\bottomrule\n\\end{tabular}\n\\end{table}\n')


def archive(value):
    stream = io.BytesIO()
    with ZipFile(stream, 'w', compression=ZIP_DEFLATED) as bundle:
        for path, text in {
            'main.tex': MAIN,
            'sections/abstract.tex': ABSTRACT,
            'tables/results.tex': TABLE.replace('92.4 \\', value + ' \\'),
        }.items():
            bundle.writestr(path, text.encode())
    return stream.getvalue()


class RealSourceEvaluationTests(unittest.TestCase):
    def make_corpus(self, root, *, original_value='92.4', repaired_value='92.4'):
        original = root / 'original.zip'
        mutated = root / 'mutated.zip'
        repaired = root / 'repaired.zip'
        original.write_bytes(archive(original_value))
        mutated.write_bytes(archive('91.4'))
        repaired.write_bytes(archive(repaired_value))
        manifest = {
            'schema': 'lunheng.real-sources.v1',
            'protocol': 'real-source-audit-v2',
            'papers': [{
                'id': 'fixture', 'cohort': 'dev', 'original': 'original.zip', 'mutated': 'mutated.zip',
                'repaired': 'repaired.zip',
                'finding_id': 'ledger.table_conflict.accuracy.test.xnet',
                'expected_locations': [
                    {'source_path': 'sections/abstract.tex', 'quote': '92.4', 'line_start': 2},
                    {'source_path': 'tables/results.tex', 'quote': '92.4', 'line_start': 7},
                ],
                'mutation': {'source_path': 'tables/results.tex', 'from': '92.4', 'to': '91.4'},
            }],
        }
        path = root / 'manifest.json'
        path.write_text(json.dumps(manifest), encoding='utf-8')
        return path

    def test_direct_script_entry_has_project_on_path(self):
        script = Path(__file__).resolve().parents[1] / 'evaluate_real_sources.py'
        result = subprocess.run([sys.executable, str(script), '--help'], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def test_real_engine_scores_detection_location_closure_and_determinism(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest = self.make_corpus(root)
            output = root / 'result.json'
            freeze = root / 'freeze.json'
            result = evaluate(('dev',), output, freeze, manifest=manifest)
            expected = {
                'papers': 1, 'import_success_rate': 1.0, 'location_coverage_rate': 1.0,
                'target_detection_rate': 1.0, 'localization_hit_rate': 1.0,
                'correct_close_rate': 1.0, 'determinism_rate': 1.0,
                'unmodified_confirmed_findings': 0, 'provider_calls': 0,
                'cell_source_coverage_rate': 1.0,
            }
            for key, value in expected.items():
                self.assertEqual(result['metrics'][key], value, key)
            self.assertGreater(result['metrics']['wallclock_ms_per_paper'], 0)
            self.assertTrue(output.is_file() and freeze.is_file())
            self.assertFalse(result['tuning_on_frozen_set'])
            self.assertEqual(result['network']['blocked_attempts'], 0)
            self.assertIn('prototype/latex_project.py', result['freeze']['source_sha256'])
            with self.assertRaises(FileExistsError):
                evaluate(('dev',), output, freeze, manifest=manifest)

    def test_repaired_copy_not_unmodified_original_drives_closure_and_location(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest = self.make_corpus(root, original_value='90.0', repaired_value='92.4')
            result = evaluate(('dev',), root / 'result.json', root / 'freeze.json', manifest=manifest)
            self.assertEqual(result['metrics']['correct_close_rate'], 1.0)
            self.assertEqual(result['metrics']['location_coverage_rate'], 1.0)
            self.assertEqual(result['metrics']['unmodified_confirmed_findings'], 1)

    def test_one_damaged_project_is_counted_without_hiding_healthy_result(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest_path = self.make_corpus(root)
            (root / 'damaged.zip').write_bytes(b'not-a-zip')
            document = json.loads(manifest_path.read_text(encoding='utf-8'))
            healthy = document['papers'][0]
            document['papers'].append({**healthy, 'id': 'damaged', 'original': 'damaged.zip'})
            manifest_path.write_text(json.dumps(document), encoding='utf-8')
            result = evaluate(('dev',), root / 'result.json', root / 'freeze.json', manifest=manifest_path)
            self.assertEqual(result['metrics']['papers'], 2)
            self.assertEqual(result['metrics']['import_success_rate'], 0.5)
            self.assertEqual(result['metrics']['target_detection_rate'], 0.5)
            damaged = next(case for case in result['cases'] if case['id'] == 'damaged')
            self.assertFalse(damaged['imported'])
            self.assertIn('error', damaged)

    def test_wrong_line_and_unresolved_or_untyped_targets_do_not_score(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest_path = self.make_corpus(root)
            document = json.loads(manifest_path.read_text(encoding='utf-8'))
            document['papers'][0]['expected_locations'][0]['line_start'] = 999
            document['papers'][0]['expected_locations'][1]['role'] = 'not-a-real-role'
            document['papers'][0]['mutation']['line_start'] = 999
            manifest_path.write_text(json.dumps(document), encoding='utf-8')
            result = evaluate(('dev',), root / 'result.json', root / 'freeze.json', manifest=manifest_path)
            self.assertEqual(result['metrics']['location_coverage_rate'], 0.0)
            self.assertEqual(result['metrics']['localization_hit_rate'], 0.0)
            self.assertEqual(result['metrics']['correct_close_rate'], 0.0)

    def test_freeze_covers_transport_and_holdout_requires_existing_freeze(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest_path = self.make_corpus(root)
            document = json.loads(manifest_path.read_text(encoding='utf-8'))
            document['papers'][0]['cohort'] = 'holdout'
            manifest_path.write_text(json.dumps(document), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '冻结'):
                evaluate(('holdout',), root / 'result.json', root / 'missing.json', manifest=manifest_path)
            from tools.evaluate_real_sources import create_freeze
            freeze = root / 'freeze.json'
            create_freeze(('holdout',), freeze, manifest=manifest_path)
            frozen = json.loads(freeze.read_text(encoding='utf-8'))
            self.assertIn('prototype/json_values.py', frozen['source_sha256'])
            self.assertIn('python', frozen['runtime'])

    def test_execution_history_links_prior_outputs_without_overwriting(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest = self.make_corpus(root)
            freeze = root / 'freeze.json'
            evaluate(('dev',), root / 'first.json', freeze, manifest=manifest)
            second = evaluate(('dev',), root / 'second.json', freeze, manifest=manifest)
            self.assertEqual(len(second['execution_history']), 1)
            self.assertEqual(second['execution_history'][0]['file'], 'first.json')
            self.assertEqual(len(second['execution_history'][0]['sha256']), 64)

    def test_frozen_manifest_change_is_rejected(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            manifest = self.make_corpus(root)
            freeze = root / 'freeze.json'
            evaluate(('dev',), root / 'first.json', freeze, manifest=manifest)
            document = json.loads(manifest.read_text(encoding='utf-8'))
            document['papers'][0]['id'] = 'changed-after-freeze'
            manifest.write_text(json.dumps(document), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '冻结'):
                evaluate(('dev',), root / 'second.json', freeze, manifest=manifest)
            self.assertFalse((root / 'second.json').exists())


if __name__ == '__main__':
    unittest.main()
