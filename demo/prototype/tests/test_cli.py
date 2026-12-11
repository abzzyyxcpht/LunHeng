"""Command-line acceptance: the same kernel as the workbench, honest exit codes, real chains."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from prototype import cli
from prototype.engine import digest

# Records: 12 test rows of which 4 are correct (33.3%), 1 training row.
ROWS = ('id,split,y_true,y_pred\n'
        + ''.join(f'T{i:03d},test,1,{1 if i % 3 == 0 else 0}\n' for i in range(1, 13))
        + 'R001,train,1,1\n')
# A prose conflict: 17 versus 19 records, and 70.6% versus 66.7%.
FIXTURE = ('# 演示稿件\n\n测试集共有 17 条记录，正文摘要称测试集包含 19 条记录。\n'
           '测试集准确率为 70.6%；后文写测试集准确率为 66.7%。\n'
           '本材料为合成演示，数字为人为构造。\n')
# The fixed prose: both counts are 12, both accuracies 33% (compatible with 4 of 12 at 0 decimals).
FIXED = FIXTURE.replace('19 条', '12 条').replace('17 条', '12 条').replace('70.6%', '33%').replace('66.7%', '33%')


def run(argv, stdin_text=None):
    out, err = io.StringIO(), io.StringIO()
    stdin = mock.patch.object(sys, 'stdin', io.TextIOWrapper(io.BytesIO(b'' if stdin_text is None else stdin_text.encode('utf-8'))))
    with stdin, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lunheng-cli-')))
        (self.folder / 'paper.md').write_text(FIXTURE, encoding='utf-8')
        (self.folder / 'rows.csv').write_text(ROWS, encoding='utf-8')
        self.md = str(self.folder / 'paper.md')

    def test_model_excerpts_round_trip_offline_and_drop_on_revision(self):
        from prototype.audit_io import import_audit
        from prototype.claim_extraction import extract_claims
        from prototype.engine import sample_input
        from prototype.session_store import SessionStore
        doc = sample_input()
        quote = '🧪 <b>本次准确率为 95.00%。</b>'
        doc['manuscript']['paragraphs'][2]['text'] = quote
        doc['experiment']['reported_accuracy'] = 1.0
        response = {'model': 'offline-fixture', 'stop_reason': 'end_turn', 'text': json.dumps({'claims': [
            {'quote': quote, 'value_text': '95.00%'}, {'quote': '文中没有这句话', 'value_text':'97%'}]})}
        excerpt = extract_claims(doc, 'P3', client=lambda *_: response)
        self.assertEqual((len(excerpt['claims']), excerpt['rejected_count']), (1, 1))
        manuscript = self.folder / 'manuscript.json'
        manuscript.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        source = self.folder / 'extraction.json'
        source.write_text(json.dumps(excerpt, ensure_ascii=False), encoding='utf-8')
        audit, again, report = (self.folder / name for name in ['audit.json', 'again.json', 'report.html'])
        code, _, err = run(['check', str(manuscript), '--claim-extractions', str(source), '--audit', str(audit),
                            '--html', str(report), '--no-git'])
        self.assertEqual((code, err), (cli.EXIT_CONFIRMED, ''))
        text = report.read_text(encoding='utf-8')
        self.assertIn('95.00%', text)
        self.assertIn('&lt;b&gt;', text)
        self.assertIn('拒收 1 条', text)
        self.assertNotIn('文中没有这句话', text)
        package = json.loads(audit.read_text(encoding='utf-8'))
        session = import_audit(package)
        self.assertEqual(session['claim_extractions'], [excerpt])
        db = SessionStore(self.folder / 'sessions.sqlite3')
        self.assertEqual(db.get(db.save(session))['claim_extractions'], [excerpt])
        self.assertNotIn('claim_extractions', session['review'])
        self.assertIn('1 段', run(['verify', str(audit)])[1])
        self.assertEqual(run(['recheck', str(manuscript), '--previous', str(audit), '--audit', str(again), '--no-git'])[0], code)
        self.assertEqual(json.loads(again.read_text(encoding='utf-8'))['claim_extractions'], [excerpt])
        doc['manuscript']['paragraphs'][2]['text'] = quote.replace('95.00%', '91.00%')
        manuscript.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        _, out, _ = run(['recheck', str(manuscript), '--previous', str(audit), '--audit', str(again), '--force', '--no-git'])
        self.assertIn('上一版的模型数值摘录', out)
        self.assertFalse(json.loads(again.read_text(encoding='utf-8')).get('claim_extractions'))
        self.assertEqual(run(['check', str(manuscript), '--claim-extractions', str(source), '--no-git'])[0], cli.EXIT_USAGE)
        with self.assertRaises(ValueError):
            import_audit({**package, 'claim_extractions': [excerpt, excerpt]})
        package['claim_extractions'][0]['claims'][0]['value_text'] = '97%'
        audit.write_text(json.dumps(package, ensure_ascii=False), encoding='utf-8')
        code, out, _ = run(['verify', str(audit)])
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertNotIn('校验通过', out)

    def test_a_conflict_exits_one_and_names_the_ticket(self):
        code, out, _ = run(['check', self.md, '--csv', str(self.folder / 'rows.csv'), '--no-git'])
        self.assertEqual(code, cli.EXIT_CONFIRMED)
        self.assertIn('ledger.count_conflict.sample.test', out)
        self.assertIn('已确认', out)
        self.assertIn('模型调用 0 次', out)

    def test_outputs_are_written_and_reopen_in_the_workbench(self):
        audit, report = self.folder / 'a.json', self.folder / 'r.md'
        run(['check', self.md, '--audit', str(audit), '--markdown', str(report), '--force'])
        self.assertTrue(audit.is_file() and report.is_file())
        code, out, _ = run(['verify', str(audit)])
        self.assertEqual((code, '校验通过' in out), (cli.EXIT_CLEAN, True))
        from prototype.audit_io import import_audit
        payload = json.loads(audit.read_text(encoding='utf-8'))
        self.assertEqual(import_audit(payload)['review']['input_hash'],
                         digest(payload['reviews'][-1]['input_snapshot']))

    def test_a_real_fix_closes_the_ticket_through_the_saved_chain(self):
        audit = self.folder / 'a.json'
        run(['check', self.md, '--csv', str(self.folder / 'rows.csv'), '--audit', str(audit), '--force'])
        (self.folder / 'paper.md').write_text(FIXED, encoding='utf-8')
        code, out, _ = run(['recheck', self.md, '--csv', str(self.folder / 'rows.csv'),
                            '--previous', str(audit), '--response', '更正样本量与准确率。'])
        self.assertEqual((code, '本轮关闭' in out), (cli.EXIT_CLEAN, True))
        second = self.folder / 'b.json'
        run(['recheck', self.md, '--csv', str(self.folder / 'rows.csv'),
             '--previous', str(audit), '--audit', str(second), '--force'])
        code, out, _ = run(['verify', str(second)])
        self.assertEqual((code, '2 个版本' in out), (cli.EXIT_CLEAN, True))

    def test_a_tampered_record_fails_verification(self):
        audit = self.folder / 'a.json'
        run(['check', self.md, '--audit', str(audit), '--force'])
        payload = json.loads(audit.read_text(encoding='utf-8')
                             .replace('ledger.count_conflict.sample.test', 'ledger.count_conflict.sample.TRAIN'))
        (self.folder / 'bad.json').write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        code, out, _ = run(['verify', str(self.folder / 'bad.json')])
        self.assertEqual((code, '校验不通过' in out), (cli.EXIT_CONFIRMED, True))

    def test_report_reproduces_both_revision_reports_from_the_audit_alone(self):
        audit, revised = self.folder / 'first.json', self.folder / 'second.json'
        html, md = self.folder / 'first-render.html', self.folder / 'first-render.md'
        self.assertEqual(run(['check', self.md, '--audit', str(audit), '--no-git'])[0], cli.EXIT_CONFIRMED)
        Path(self.md).write_text(FIXED, encoding='utf-8')
        run(['recheck', self.md, '--previous', str(audit), '--response', '统一两处样本数。',
             '--audit', str(revised), '--html', str(html), '--markdown', str(md), '--no-git'])
        Path(self.md).unlink()
        result = self.folder / 'replayed.html'
        code, _, err = run(['report', str(revised), '--html', str(result)])
        self.assertEqual((code, err), (cli.EXIT_CLEAN, ''))
        self.assertEqual(result.read_bytes(), html.read_bytes())
        code, text, err = run(['report', str(revised)])
        self.assertEqual((code, text, err), (cli.EXIT_CLEAN, md.read_text(encoding='utf-8'), ''))
        self.assertIn('统一两处样本数。', text)
        piped = subprocess.run([sys.executable, '-B', '-m', 'prototype.cli', 'report', str(revised)],
                               cwd=Path(__file__).resolve().parents[2], capture_output=True,
                               env={**os.environ, 'PYTHONIOENCODING': 'ascii'})
        self.assertEqual(piped.returncode, 0, piped.stderr)
        self.assertTrue(piped.stdout == md.read_bytes(), 'Piped Markdown must match the UTF-8 report file.')

    def test_report_from_a_download_preserves_attachments_and_leaves_invalid_input_alone(self):
        from prototype.audit_io import export_saved_audit, import_audit
        from prototype.report_export import build_author_report
        from prototype.session_store import SessionStore
        example = Path(__file__).resolve().parents[2] / 'examples' / '数值主张摘录_离线演示.json'
        store = SessionStore(self.folder / 'saved.sqlite3')
        sid = store.save(import_audit(json.loads(example.read_text(encoding='utf-8-sig'))))
        package = export_saved_audit(store, sid)
        downloaded, output = self.folder / 'download.json', self.folder / 'report.md'
        downloaded.write_text(json.dumps(package), encoding='utf-8')
        self.assertEqual(run(['report', str(downloaded), '--markdown', str(output)])[0], cli.EXIT_CLEAN)
        expected = build_author_report(store.get(sid))['markdown']
        self.assertIn('95%', expected)
        self.assertEqual(output.read_text(encoding='utf-8'), expected)
        before = downloaded.read_bytes()
        self.assertEqual(run(['report', str(downloaded), '--html', str(downloaded), '--force'])[0], cli.EXIT_USAGE)
        self.assertEqual(downloaded.read_bytes(), before)
        package['reviews'][-1]['input_snapshot']['manuscript']['title'] = '改动后的标题'
        downloaded.write_text(json.dumps(package), encoding='utf-8')
        self.assertEqual(run(['report', str(downloaded), '--markdown', str(output), '--force'])[0], cli.EXIT_USAGE)
        self.assertEqual(output.read_text(encoding='utf-8'), expected)

    def test_writing_refuses_to_overwrite_without_force(self):
        target = self.folder / 'a.json'
        run(['check', self.md, '--audit', str(target)])
        before = target.read_text(encoding='utf-8')
        code, _, err = run(['check', self.md, '--audit', str(target)])
        self.assertEqual((code, '未覆盖' in err, target.read_text(encoding='utf-8') == before),
                         (cli.EXIT_USAGE, True, True))

    def test_git_binding_states(self):
        if cli.git_binding([Path(__file__)]) is None:
            self.skipTest('git 不可用或当前位置不在仓库内')
        repo = self.folder / 'repo'
        repo.mkdir()
        manuscript = repo / 'paper.md'
        manuscript.write_text(FIXTURE, encoding='utf-8')

        def git(*arguments):
            done = subprocess.run(['git', '-C', str(repo), *arguments], capture_output=True, text=True,
                                  encoding='utf-8', errors='replace')
            self.assertEqual(done.returncode, 0, done.stderr)
        git('init')
        git('add', 'paper.md')
        git('-c', 'user.email=t@l', '-c', 'user.name=t', 'commit', '-qm', 'v1')
        bound = cli.git_binding([manuscript])
        self.assertIsNotNone(bound)
        self.assertIn(len(bound['commit']), (40, 64))
        self.assertFalse(bound['uncommitted_changes'])
        manuscript.write_text(FIXED, encoding='utf-8')
        self.assertTrue(cli.git_binding([manuscript])['uncommitted_changes'])
        outside = self.folder / 'outside.md'
        outside.write_text(FIXTURE, encoding='utf-8')
        # A file whose folder is not a repository leaves the record unbound.
        self.assertIsNone(cli.git_binding([outside]))
        _, out, _ = run(['check', str(manuscript)])
        self.assertIn('Git：', out)
        _, out, _ = run(['check', str(manuscript), '--no-git'])
        self.assertNotIn('Git：', out)

    def test_stdin_and_structured_json(self):
        code, out, _ = run(['check', '-', '--stdin-name', 'paper.md'], stdin_text=FIXTURE)
        self.assertEqual((code, 'ledger.metric_conflict.accuracy.test' in out), (cli.EXIT_CONFIRMED, True))
        audit = self.folder / 'a.json'
        run(['check', self.md, '--audit', str(audit), '--force'])
        document = json.loads(audit.read_text(encoding='utf-8'))['reviews'][-1]['input_snapshot']
        (self.folder / 'doc.json').write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
        code, out, _ = run(['check', str(self.folder / 'doc.json'), '--no-git'])
        self.assertEqual((code, '已确认' in out), (cli.EXIT_CONFIRMED, True))

    def test_latex_tables_are_checked_and_a_revision_closes_them(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        audit = self.folder / 'tex.json'
        code, out, _ = run(['check', str(data / 'latex_showcase.tex'), '--audit', str(audit), '--no-git'])
        self.assertEqual(code, cli.EXIT_CONFIRMED)
        self.assertIn('表 2 · XNet (ours) · Accuracy Test · “91.4”', out)
        self.assertIn('ledger.table_partition.t1.cifar-10', out)
        code, out, _ = run(['recheck', str(data / 'latex_showcase_revised.tex'), '--previous', str(audit), '--no-git'])
        self.assertEqual(code, cli.EXIT_CLEAN)
        self.assertIn('本轮关闭 4 项', out)

    def test_real_source_project_cli_and_report_keep_file_line_sources(self):
        root = Path(__file__).resolve().parents[1] / 'data/real_sources/dev/2105-03011'
        first, second = self.folder / 'first.json', self.folder / 'second.json'
        code, out, _ = run(['check', str(root / 'mutated.zip'), '--audit', str(first), '--no-git'])
        self.assertEqual(code, cli.EXIT_CONFIRMED)
        self.assertIn('lh_audit_probe.tex:2', out)
        self.assertIn('lh_audit_probe.tex:10', out)
        code, out, _ = run(['recheck', str(root / 'repaired.zip'), '--previous', str(first),
                            '--response', '修复合成探针。', '--audit', str(second), '--no-git'])
        self.assertEqual((code, '本轮关闭 1 项' in out), (cli.EXIT_CLEAN, True))
        self.assertEqual(run(['verify', str(second)])[0], cli.EXIT_CLEAN)
        code, report, _ = run(['report', str(second)])
        self.assertEqual(code, cli.EXIT_CLEAN)
        self.assertIn('lh\\_audit\\_probe.tex', report)
        self.assertIn('第 2 行', report)
        self.assertIn('第 10 行', report)
        self.assertNotIn('lh\\_audit\\_probe.tex · 源文件第 4–13 行', report)

    def test_word_sample_round_trips_with_cell_positions_and_revision_evidence(self):
        examples = Path(__file__).resolve().parents[2] / 'examples'
        original, revised = self.folder / 'original.json', self.folder / 'revised.json'
        code, out, _ = run(['check', str(examples / 'XNet_初稿.docx'), '--audit', str(original), '--no-git'])
        self.assertEqual(code, cli.EXIT_CONFIRMED)
        self.assertIn('Word 第 1 张表 · 第 3 行第 2 列', out)
        self.assertIn('Word 第 3 段', out)
        code, out, _ = run(['recheck', str(examples / 'XNet_修订稿.docx'), '--previous', str(original),
                            '--response', '已校对摘要。', '--audit', str(revised), '--no-git'])
        self.assertEqual(code, cli.EXIT_CLEAN)
        self.assertIn('本轮关闭 1 项', out)
        self.assertEqual(run(['verify', str(revised)])[0], cli.EXIT_CLEAN)
        code, report, _ = run(['report', str(revised)])
        self.assertEqual(code, cli.EXIT_CLEAN)
        for text in ('已校对摘要。', 'Word 第 3 段', 'Word 第 1 张表 · 第 3 行第 2 列', '92.4%', '91.4%'):
            self.assertIn(text, report)
        self.assertNotIn('物理页 1', report)


if __name__ == '__main__':
    unittest.main()
