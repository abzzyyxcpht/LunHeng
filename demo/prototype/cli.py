"""Command line for the deterministic checks: a terminal, a script, a hook or CI.

    python -m prototype.cli check paper.md --csv predictions.csv --reported-accuracy 95.3
    python -m prototype.cli recheck paper.md --previous last-audit.json
    python -m prototype.cli verify audit.json
    python -m prototype.cli report audit.json --html author.html
    python -m prototype.cli check paper.tex --audit audit.json   # LaTeX: tables checked against prose
    python -m prototype.cli check paper.zip --audit audit.json   # Safe multi-file LaTeX project

The same kernel the workbench runs, without a browser: no model, no network. ``check`` exits 1
when a ticket is confirmed, so a hook or a CI job can act on it, and 2 when the input is unusable.
An audit written with ``--audit`` opens in the workbench through "导入审计 JSON".

A manuscript that lives in a Git repository is bound to the commit it was read at. The binding
says what Git reported when the check ran; it is not a signature and it does not prove that the
committed text is the text that was reviewed when the file has uncommitted changes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .audit_io import import_audit
from .engine import rebuttal, review, verify_review
from .ingest import ingest_document, parse_experiment_csv
from .provenance import word_location
from .report_export import build_author_report

FORMAT = 'lunheng.audit.v5'
PROJECT = '论衡 LunHeng'
TEAM = '不爱吃冻梨'
SCOPE = '规则审计；CLI 只运行确定性规则；哈希仅证明记录内部一致，不是第三方存证'
EXIT_CLEAN, EXIT_CONFIRMED, EXIT_USAGE = 0, 1, 2
STATUS = {'confirmed': '已确认', 'unverified': '待核实', 'resolved': '已解决'}
ORDER = ('confirmed', 'unverified', 'resolved')
GIT_TIMEOUT = 15


def git_binding(paths):
    """What Git says about the files that were read, or None outside a repository.

    Git is started with fixed arguments and no shell. Only the directory of the files and the
    files themselves are ever passed to it, and a Git that is missing, slow or unwritable leaves
    the record unbound instead of failing the check.
    """
    git = shutil.which('git')
    if not git:
        return None
    folders = sorted({path.resolve().parent for path in paths if path is not None}, key=str)
    if not folders:
        return None

    def ask(folder, *arguments):
        done = subprocess.run([git, '--no-optional-locks', '-C', str(folder), *arguments],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=GIT_TIMEOUT)
        return done.stdout.strip() if done.returncode == 0 else None

    try:
        roots = [ask(folder, 'rev-parse', '--show-toplevel') for folder in folders]
        root = next((item for item in roots if item), None)
        if root is None:
            return None
        head = ask(Path(root), 'rev-parse', 'HEAD')
        if not head:
            return None
        changed = []
        for path in paths:
            if path is None:
                continue
            status = ask(path.resolve().parent, 'status', '--porcelain', '--', str(path.resolve()))
            changed.append(bool(status))
        relative = []
        for path in paths:
            if path is None:
                continue
            try:
                relative.append(path.resolve().relative_to(Path(root)).as_posix())
            except ValueError:
                relative.append(None)
        binding = {'kind': 'git', 'commit': head, 'branch': ask(Path(root), 'rev-parse', '--abbrev-ref', 'HEAD'),
                   'remote': ask(Path(root), 'remote', 'get-url', 'origin'), 'paths': relative,
                   'uncommitted_changes': any(changed)}
        return {key: value for key, value in binding.items() if value is not None}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _percent(text):
    """A percentage as typed, kept with the number of decimals the author wrote."""
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        raise ValueError('--reported-accuracy 必须是 0 到 100 之间的数字，例如 95.3') from None
    if not value.is_finite() or not 0 <= value <= 100:
        raise ValueError('--reported-accuracy 必须是 0 到 100 之间的数字，例如 95.3')
    decimals = max(0, -value.as_tuple().exponent)
    return {'reported_accuracy': float(value / 100), 'reported_accuracy_decimals': decimals}


def load_document(source, options):
    """Return (document, provenance, warnings) for a manuscript file, a structured JSON, or stdin."""
    name = options.stdin_name if source == '-' else source
    content = sys.stdin.buffer.read() if source == '-' else Path(source).read_bytes()
    if name.lower().endswith('.json'):
        try:
            document = json.loads(content.decode('utf-8-sig'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f'{name} 不是可读取的 UTF-8 JSON：{exc}') from None
        if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
            raise ValueError(f'{name} 必须是结构化稿件：一个含 manuscript 与 experiment 的 JSON 对象')
        provenance = {'filename': name, 'sha256': hashlib.sha256(content).hexdigest(),
                      'media_type': 'application/json', 'extraction_method': 'structured-json'}
    else:
        taken = ingest_document(Path(name).name, content)
        document, provenance = taken['document'], taken['provenance']
        options.warnings.extend(taken['warnings'])
    experiment = document.setdefault('experiment', {})
    if options.csv:
        parsed = parse_experiment_csv(Path(options.csv).read_text(encoding='utf-8-sig'))
        experiment.update(parsed['experiment'])
        options.warnings.extend(parsed['warnings'])
    if options.reported_accuracy is not None:
        experiment.update(_percent(options.reported_accuracy))
    if options.claim_scope:
        document['manuscript']['claim_scope'] = options.claim_scope
    if options.sites:
        experiment['sites'] = [item.strip() for item in options.sites.split(',') if item.strip()]
    return document, provenance


def _write(path, text, force, label):
    """Write an output file, never over an existing one unless told to."""
    try:
        with path.open('w' if force else 'x', encoding='utf-8', newline='\n') as output:
            output.write(text)
    except FileExistsError:
        raise ValueError(f'{label} 已存在，未覆盖：{path}。加 --force 才会替换。') from None


def _audit(reviews, provenance, extractions):
    package = {'format': FORMAT, 'project': PROJECT, 'team': TEAM, 'scope': SCOPE, 'reviews': reviews,
               'reference_checks': [], 'semantic': None, 'triage': [], 'provenance': provenance}
    if extractions:
        package['claim_extractions'] = extractions
    return package


def _read_extractions(path):
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if isinstance(value, dict) and 'reviews' in value:
        return import_audit(value).get('claim_extractions', [])
    if isinstance(value, dict):
        return [value]
    if not isinstance(value, list):
        raise ValueError('--claim-extractions 需要单段摘录对象、摘录数组或含摘录的审计包')
    return value


def _show(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def format_review(result, provenance=None):
    paragraphs = {p['id']: p for p in result['input_snapshot']['manuscript'].get('paragraphs', [])}

    def anchor_label(anchor):
        label = anchor.get('label') or anchor.get('ref') or ''
        paragraph = paragraphs.get(anchor.get('paragraph_id') or anchor.get('ref'), {})
        location = word_location(paragraph, anchor.get('start'), anchor.get('end'))
        if anchor.get('source_path'):
            start, end = anchor.get('source_line_start'), anchor.get('source_line_end')
            lines = str(start) if start == end else f'{start}–{end}'
            location = f"{anchor['source_path']}:{lines}"
        return f'{location}（{label}）' if location and label else location or label

    lines = [f"材料：{result['input_snapshot'].get('manuscript', {}).get('title') or '未命名稿件'}",
             f"结果：已确认 {result['summary']['confirmed']} · 待核实 {result['summary']['unverified']}"
             f" · 已解决 {result['summary']['resolved']} → {result['summary']['decision']}"]
    if provenance and provenance.get('repository'):
        bound = provenance['repository']
        state = ' · 文件有未提交的修改' if bound.get('uncommitted_changes') else ' · 文件与提交一致'
        where = bound.get('remote') or '本地仓库'
        lines.append(f"Git：{where} · 提交 {bound['commit'][:12]} · 分支 {bound.get('branch', '未知')}{state}")
    lines.append('')
    if not result['findings']:
        lines.append('规则未生成工单。这只表示当前规则没有发现问题，不代表研究结论已经验证。')
    for status in ORDER:
        for item in result['findings']:
            if item['status'] != status:
                continue
            lines.append(f"[{STATUS[status]}] {item['id']} · {item['severity']}")
            lines.append(f"  {item['title']}")
            if item['status'] == 'resolved':
                lines.append(f"  {item.get('resolution') or ''}")
            else:
                lines.append(f"  {item['detail']}")
            evidence = '；'.join(f"{entry.get('label', '')} {_show(entry.get('value'))}" for entry in item.get('evidence', []))
            if evidence:
                lines.append(f"  证据：{evidence}")
            anchors = ' · '.join(dict.fromkeys(anchor_label(entry) for entry in item.get('anchors', [])))
            if anchors:
                lines.append(f"  位置：{anchors}")
            lines.append(f"  下一步：{item['action']}")
            lines.append('')
    head = result['integrity']['chain_head']
    lines.append(f"记录链：SHA-256 · {len(result['events'])} 个事件 · 链头 {head[:16]}…")
    lines.append('边界：规则只覆盖能读出的材料；哈希只证明记录内部一致，不是第三方存证；模型调用 0 次。')
    return '\n'.join(lines)


def format_recheck(result):
    reply = result['rebuttal']
    roles = {item['id']: item['name'] for item in result['roles']}
    lines = ['材料已变化。' if reply['changed'] else '材料未变化：只记录了作者说明，没有任何问题因此关闭。',
             '重新检查：' + ('、'.join(roles[role] for role in reply['changed_roles']) or '无，沿用未变化的检查结果')]
    closed = reply['closed_ids']
    lines.append(f"本轮关闭 {len(closed)} 项" + ('：' + '、'.join(closed) if closed else ''))
    remaining = [item for item in result['findings'] if item['status'] in ('confirmed', 'unverified')]
    lines.append(f"仍需处理 {len(remaining)} 项" + ('：' + '、'.join(f"{item['id']}（{STATUS[item['status']]}）" for item in remaining) if remaining else ''))
    lines.append(f"结果：已确认 {result['summary']['confirmed']} · 待核实 {result['summary']['unverified']}"
                 f" · 已解决 {result['summary']['resolved']} → {result['summary']['decision']}")
    if remaining:
        lines.append('')
        lines.extend(format_review(result).splitlines()[2:])
    return '\n'.join(lines)


def format_verify(history):
    broken = sum(not verify_review(item) for item in history)
    if broken:
        return (f"记录链校验不通过：{broken} 个版本的哈希与内容不一致。"
                '这份记录在生成后被改动过，或不是由本工具生成。')
    links = sum(len(item['events']) for item in history)
    return f"记录链校验通过：{len(history)} 个版本，{links} 个事件，逐环重算一致。这只说明记录内部一致，不是第三方存证。"


def _inputs(parser):
    parser.add_argument('source', help='稿件：Word（.docx）、LaTeX（.tex/.zip）、Markdown、TXT、文字型 PDF 或结构化 JSON；- 表示从标准输入读取')
    parser.add_argument('--csv', help='逐行预测 CSV，表头为 id,split,y_true,y_pred')
    parser.add_argument('--reported-accuracy', help='稿件报告的准确率，按原稿的写法给出，例如 95.3')
    parser.add_argument('--claim-scope', choices=('local', 'global', 'unspecified'), help='结论适用范围')
    parser.add_argument('--sites', help='样本来源站点，多个用逗号分隔')
    parser.add_argument('--no-git', action='store_true', help='不读取 Git 信息，即使稿件在仓库里')
    parser.add_argument('--stdin-name', default='stdin.md', help='从标准输入读取时，用于判断格式和来源记录的文件名')
    parser.add_argument('--json', type=Path, help='把本次核查记录写成 JSON')
    parser.add_argument('--audit', type=Path, help='写成审计包，可在工作台“复审记录”中导入')
    parser.add_argument('--claim-extractions', type=Path, help='从 JSON 载入已有的模型数值摘录，离线核对原文并写入审计包和作者报告')
    parser.add_argument('--html', type=Path, help='写成作者报告（HTML，可打印）')
    parser.add_argument('--markdown', type=Path, help='写成作者报告（Markdown）')
    parser.add_argument('--force', action='store_true', help='允许覆盖已存在的输出文件')


def build_parser():
    parser = argparse.ArgumentParser(prog='python -m prototype.cli', description=__doc__.split('\n\n')[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    checked = commands.add_parser('check', help='对稿件做一次本机规则核查')
    _inputs(checked)
    again = commands.add_parser('recheck', help='按上次记录，对改过的稿件做定向复核')
    again.add_argument('--previous', type=Path, required=True, help='上一次用 --audit 保存的审计包')
    again.add_argument('--response', default='', help='作者对上一轮问题的说明，只记录，不关闭问题')
    _inputs(again)
    checked = commands.add_parser('verify', help='校验审计包的哈希链')
    checked.add_argument('audit', type=Path)
    report = commands.add_parser('report', help='从已有审计包还原作者报告，默认在终端输出 Markdown')
    report.add_argument('audit', type=Path, help='工作台下载或命令行保存的审计 JSON')
    target = report.add_mutually_exclusive_group()
    target.add_argument('--html', type=Path, help='保存可离线阅读和打印的 HTML 报告')
    target.add_argument('--markdown', type=Path, help='保存 Markdown 报告')
    report.add_argument('--force', action='store_true', help='允许覆盖已有报告')
    ready = commands.add_parser('readiness', help='执行 12 维投稿前合规就绪检查与科研一致性网络分析（纯离线确定性）')
    _inputs(ready)
    v7_fig = commands.add_parser('v7-figures', help='V7 多模态科研图表提取、结构识别与数值一致性核查（纯离线）')
    v7_fig.add_argument('source', help='论文 ZIP / PDF / DOCX / 独立图表文件（PNG/JPG/TIFF/SVG）')
    v7_fig.add_argument('--json', type=Path, help='写出多模态分析 JSON 报告')
    v7_fig.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v7_cp = commands.add_parser('v7-cross-paper', help='V7 跨论文全文引文证据支持度与条件范围核验')
    _inputs(v7_cp)
    v7_cp.add_argument('--allow-network', action='store_true', help='显式允许访问白名单开放全文（默认纯离线）')
    v7_dq = commands.add_parser('v7-deep-quality', help='V7 深层科研质量审查（结论强度、统计边界、8 维复现缺口）')
    _inputs(v7_dq)
    v7_sec = commands.add_parser('v7-security', help='执行 V7 12 项多模态与跨文献安全合规自检')
    v7_sec.add_argument('--json', type=Path, help='写出安全自检 JSON 报告')
    v7_sec.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_or = commands.add_parser('v8-open-verify', help='V8 开放科研数据溯源检索与许可核验（默认纯离线缓存/快照）')
    v8_or.add_argument('identifier', help='DOI、arXiv ID、PMCID 或 OpenAlex W-ID')
    v8_or.add_argument('--provider', default=None, help='可选指定提供方：crossref/arxiv/pmc_oa/openalex/local_authorized')
    v8_or.add_argument('--allow-network', action='store_true', help='显式允许按白名单访问开放学术 API（默认纯离线）')
    v8_or.add_argument('--json', type=Path, help='写出开放科研溯源 JSON 报告')
    v8_or.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_fig = commands.add_parser('v8-figures-v2', help='V8 多模态科研图表 V2 结构识别、5 级数值溯源与 5 段联合推理')
    v8_fig.add_argument('source', help='V8 图表路径（SVG/PNG/JPEG/PDF/TIFF）或 V8 样例编号（如 MMV2-03）')
    v8_fig.add_argument('--portable-stdlib', action='store_true', help='强制使用纯标准库轻量便携光栅解析器')
    v8_fig.add_argument('--json', type=Path, help='写出 V8 多模态 V2 JSON 报告')
    v8_fig.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_net = commands.add_parser('v8-evidence-network', help='V8 跨论文科学证据网络 V2（8 层实体、6 类非朴素冲突、7 信号独立性）')
    v8_net.add_argument('--preset', default='V8-CPN-14', help='V8 多论文网络场景编号（默认 V8-CPN-14）')
    v8_net.add_argument('--conflict-only', action='store_true', help='仅筛选存在分歧/冲突的证据节点')
    v8_net.add_argument('--json', type=Path, help='写出 V8 跨论文网络 JSON 报告')
    v8_net.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_bm = commands.add_parser('v8-benchmark', help='运行 V8 独立分层基准（Round 1 44 例 / Round 2 36 例 / 全量 80 例）')
    v8_bm.add_argument('--suite', choices=('all', 'round1', 'round2', 'all_v8', 'open_research', 'multimodal_v2', 'cross_paper_v2', 'quality_v2', 'expert_collab_v2'), default='all', help='选择要执行的 V8 评测套件')
    v8_bm.add_argument('--json', type=Path, help='写出 V8 基准 JSON 报告')
    v8_bm.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_qa = commands.add_parser('v8-quality-analyze', help='V8 Round 2 深层科研质量智能分析（5 大学科规则包 + 11 项研究设计 + A/B/C 统计 + 6 级主张 + 10 维评估）')
    v8_qa.add_argument('source', nargs='?', default=None, help='稿件路径（MD/TXT/TEX/DOCX/PDF/JSON），省略则使用内置示例稿')
    v8_qa.add_argument('--discipline', default=None, help='可选指定学科：biomedical/clinical/engineering_cs/physical_chem_materials/social_psych')
    v8_qa.add_argument('--study-type', default=None, help='可选指定研究类型')
    v8_qa.add_argument('--json', type=Path, help='写出质量分析 JSON 报告')
    v8_qa.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_qr = commands.add_parser('v8-quality-report', help='V8 Round 2 生成结构化与 Markdown 科研质量报告')
    v8_qr.add_argument('source', nargs='?', default=None, help='稿件路径，省略则使用内置示例稿')
    v8_qr.add_argument('--discipline', default=None, help='可选指定学科')
    v8_qr.add_argument('--markdown', type=Path, help='写出 Markdown 报告')
    v8_qr.add_argument('--json', type=Path, help='写出完整 JSON 报告')
    v8_qr.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_qrules = commands.add_parser('v8-quality-rules', help='查看 V8 Round 2 五大学科版本化规则包、冲突诊断与候选规则区')
    v8_qrules.add_argument('--discipline', default=None, help='按学科筛选规则')
    v8_qrules.add_argument('--candidates', action='store_true', help='同时输出待审签候选规则列表')
    v8_qrules.add_argument('--json', type=Path, help='写出规则清单 JSON')
    v8_qrules.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_er = commands.add_parser('v8-expert-route', help='V8 Round 2 动态专家路由与 Kahn DAG 编排计划')
    v8_er.add_argument('--question', default='评估该稿件的统计一致性、研究设计与结论边界风险', help='研究核查问题')
    v8_er.add_argument('--issue', default='存在显著性过度断言与样本量统计疑点', help='具体核查议题')
    v8_er.add_argument('--discipline', default='clinical', help='所属学科')
    v8_er.add_argument('--risk', default='high', choices=('low', 'medium', 'high', 'critical'), help='风险等级')
    v8_er.add_argument('--json', type=Path, help='写出专家路由计划 JSON')
    v8_er.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_ex = commands.add_parser('v8-expert-review', help='V8 Round 2 执行多专家协作审查、独立反证与非多数投票冲突裁决')
    v8_ex.add_argument('source', nargs='?', default=None, help='稿件路径，省略则使用内置示例稿')
    v8_ex.add_argument('--issue', default='核查稿件统计推断、结论边界与方法局限性', help='核查议题')
    v8_ex.add_argument('--discipline', default='clinical', help='所属学科')
    v8_ex.add_argument('--risk', default='high', choices=('low', 'medium', 'high', 'critical'), help='风险等级')
    v8_ex.add_argument('--json', type=Path, help='写出专家协作结果 JSON')
    v8_ex.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_cr = commands.add_parser('v8-counter-review', help='V8 Round 2 五阶段独立反证机制与反伪独立性审计')
    v8_cr.add_argument('source', nargs='?', default=None, help='稿件路径，省略则使用内置示例稿')
    v8_cr.add_argument('--issue', default='针对高风险科研结论执行独立反证检索与伪独立性核查', help='反证议题')
    v8_cr.add_argument('--discipline', default='clinical', help='所属学科')
    v8_cr.add_argument('--risk', default='high', choices=('low', 'medium', 'high', 'critical'), help='风险等级')
    v8_cr.add_argument('--json', type=Path, help='写出独立反证结果 JSON')
    v8_cr.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_et = commands.add_parser('v8-expert-trace', help='查看 V8 Round 2 专家执行轨迹、预算边界与真实模型可用状态')
    v8_et.add_argument('--run-id', default=None, help='可选指定单次 run_id')
    v8_et.add_argument('--budget', action='store_true', help='同时输出真实模型可用性与成本遥测')
    v8_et.add_argument('--json', type=Path, help='写出轨迹与预算 JSON')
    v8_et.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_b3 = commands.add_parser('v8-benchmark-v3', help='执行 V8 Round 3 真实工作流 + 12 对抗场景基准与主动错误分析（全离线）')
    v8_b3.add_argument('--include-error-analysis', action='store_true', help='同时执行 12 项主动错误分析探针')
    v8_b3.add_argument('--json', type=Path, help='写出 Benchmark V3 评测 JSON')
    v8_b3.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_te = commands.add_parser('v8-trace-explorer', help='对真实公开论文或本地稿件生成 V8 Round 3 Agent 可审计执行轨迹与效率报告')
    v8_te.add_argument('source', nargs='?', default='qasper_2021', help='公开论文 ID（qasper_2021/scifact_2020）或稿件路径')
    v8_te.add_argument('--discipline', default=None, help='可选指定学科规则包')
    v8_te.add_argument('--json', type=Path, help='写出 Agent 轨迹 JSON')
    v8_te.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_d12 = commands.add_parser('v8-demo-12act', help='运行 V8 Round 3 12 幕真实公开论文（QASPER CC BY 4.0）端到端演示')
    v8_d12.add_argument('--mode', default='normal_offline_deterministic', choices=('normal_offline_deterministic', 'network_degraded', 'model_unavailable_402', 'fault_recovery_wal'), help='运行与容灾模式')
    v8_d12.add_argument('--paper', default='qasper_2021', choices=('qasper_2021', 'scifact_2020'), help='真实 CC BY 4.0 公开论文')
    v8_d12.add_argument('--json', type=Path, help='写出 12 幕演示回执 JSON')
    v8_d12.add_argument('--markdown', type=Path, help='写出 12 幕可审计 Markdown 报告')
    v8_d12.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_tk = commands.add_parser('v8-tasks', help='V8 Round 4 长期科研任务中心（9 态严格生命周期、WAL 恢复、主动跟进、治理经验）')
    v8_tk.add_argument('--action', default='list', choices=('list', 'create', 'followups', 'experience'), help='任务中心操作')
    v8_tk.add_argument('--project-id', default='cli_v8_round4', help='项目 ID（严格隔离）')
    v8_tk.add_argument('--paper', default='qasper_2021', choices=('qasper_2021', 'scifact_2020'), help='创建任务时使用的公开论文')
    v8_tk.add_argument('--goal', default='执行科研质量分析、多专家独立反证与工单同步', help='任务目标')
    v8_tk.add_argument('--auto-execute', action='store_true', help='创建后立即运行至等待人工确认节点')
    v8_tk.add_argument('--json', type=Path, help='写出任务中心 JSON')
    v8_tk.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_mr = commands.add_parser('v8-model-eval', help='V8 Round 4 异构模型适配契约、诚实就绪探针与 10 类真实故障降级验证')
    v8_mr.add_argument('--mode', default='full', choices=('full', 'readiness', 'degradation_only'), help='运行模式')
    v8_mr.add_argument('--json', type=Path, help='写出模型评测与降级回执 JSON')
    v8_mr.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    v8_b4 = commands.add_parser('v8-benchmark-v4', help='执行 V8 Round 4 Benchmark V4（12 EA 回归 + 10 新增难题 + V3 对比，全离线）')
    v8_b4.add_argument('--json', type=Path, help='写出 Benchmark V4 JSON')
    v8_b4.add_argument('--force', action='store_true', help='允许覆盖已有输出')
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    options = build_parser().parse_args(argv)
    options.warnings = []
    try:
        if options.command == 'report':
            audit = json.loads(options.audit.read_text(encoding='utf-8-sig'))
            report = build_author_report(import_audit(audit))
            output = options.html or options.markdown
            if output is None:
                if not sys.stdout.isatty() and hasattr(sys.stdout, 'reconfigure'):
                    sys.stdout.reconfigure(encoding='utf-8', newline='\n')
                sys.stdout.write(report['markdown'])
            else:
                if output.exists() and output.samefile(options.audit):
                    raise ValueError('报告输出路径与输入审计包相同，请另选文件名。')
                _write(output, report['html' if options.html else 'markdown'], options.force, '作者报告')
                print(f'已写出 作者报告：{output}')
            return EXIT_CLEAN
        if options.command == 'verify':
            audit = json.loads(options.audit.read_text(encoding='utf-8-sig'))
            if not isinstance(audit, dict) or not isinstance(audit.get('reviews'), list) or not audit['reviews']:
                raise ValueError('审计包必须包含 1 至 50 个历史审查版本（reviews）')
            if not all(verify_review(item) for item in audit['reviews']):
                print(format_verify(audit['reviews']))
                return EXIT_CONFIRMED
            session = import_audit(audit)
            print(format_verify(audit['reviews']))
            if session.get('claim_extractions'):
                print(f"模型数值摘录：已对照本版原文校验 {len(session['claim_extractions'])} 段。")
            return EXIT_CLEAN
        if options.command == 'v7-security':
            from .v7_security_compliance import run_v7_security_audit
            sec = run_v7_security_audit()
            print(f"论衡 V7 安全合规自检：{sec['passed_checks']}/{sec['total_checks']} 通过（all_passed={sec['all_passed']}）")
            if options.json:
                _write(options.json, json.dumps(sec, ensure_ascii=False, indent=2), options.force, 'V7 安全自检 JSON')
                print(f'已写出 V7 安全报告：{options.json}')
            return EXIT_CLEAN if sec['all_passed'] else EXIT_CONFIRMED
        if options.command == 'v8-open-verify':
            from .open_research_provenance import SecurityPolicyError
            from .v8_api_bridge import handle_v8_open_research_fetch
            try:
                res = handle_v8_open_research_fetch({
                    'identifier': options.identifier,
                    'provider': options.provider,
                    'allow_network': bool(options.allow_network),
                })
            except SecurityPolicyError as exc:
                print(f'安全策略拦截：{exc}', file=sys.stderr)
                return EXIT_CONFIRMED
            rec = res['record']
            prov = res['provenance']
            print(
                f"论衡 V8 开放科研溯源：{rec.get('canonical_id')} [{rec.get('provider')}] "
                f"状态={rec.get('fetch_status')} · 权限={prov.get('access_level')} · 许可={prov.get('license')} "
                f"· 可全文核验={prov.get('can_verify_fulltext')} · 审计链={res['audit_chain'].get('valid')}"
            )
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 开放科研溯源 JSON')
                print(f'已写出 V8 开放科研溯源报告：{options.json}')
            return EXIT_CLEAN if rec.get('fetch_status') not in ('security_blocked',) else EXIT_CONFIRMED
        if options.command == 'v8-figures-v2':
            from .multimodal_figure_v2 import analyze_figure_v2, assert_provenance_invariants
            from .v8_api_bridge import handle_v8_figures_v2_analyze
            src = str(options.source)
            src_path = Path(src)
            if src_path.is_file():
                fig = analyze_figure_v2(
                    src_path,
                    filename=src_path.name,
                    force_portable_stdlib=bool(options.portable_stdlib),
                )
                violations: list[str] = []
                try:
                    assert_provenance_invariants(fig)
                except ValueError as exc:
                    violations.append(str(exc))
                res = {'figures': [fig], 'provenance_invariant_audit': {'passed': not violations, 'violations': violations}}
            else:
                payload = {'force_portable_stdlib': bool(options.portable_stdlib)}
                if src.upper().startswith('MMV2-'):
                    payload['case_id'] = src
                else:
                    payload['fixture_filename'] = src
                res = handle_v8_figures_v2_analyze(payload)
            figs = res.get('figures') or []
            f0 = figs[0] if figs else {}
            print(
                f"论衡 V8 多模态图表 V2：{f0.get('filename') or src} · 类型={f0.get('chart_type')} "
                f"· 状态={f0.get('recognition_status')} · 运行模式={f0.get('runtime_mode')} "
                f"· 溯源不变量通过={res['provenance_invariant_audit']['passed']}"
            )
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 多模态图表 V2 JSON')
                print(f'已写出 V8 多模态 V2 报告：{options.json}')
            return EXIT_CLEAN if res['provenance_invariant_audit']['passed'] else EXIT_CONFIRMED
        if options.command == 'v8-evidence-network':
            from .v8_api_bridge import handle_v8_evidence_network_v2
            res = handle_v8_evidence_network_v2({
                'case_id': options.preset,
                'conflict_only': bool(options.conflict_only),
            })
            summ = res.get('summary') or {}
            indep = res.get('independence_analysis') or {}
            eff = indep.get('effective_independent_sources') or {}
            print(
                f"论衡 V8 跨论文证据网络 V2：{res.get('source_label')} · "
                f"节点={summ.get('total_nodes', 0)} · 边={summ.get('total_edges', 0)} · "
                f"冲突归因={summ.get('conflict_count', 0)} · 版本漂移={summ.get('version_shift_count', 0)} · "
                f"有效独立源={eff.get('display', 'n/a')}"
            )
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 跨论文证据网络 JSON')
                print(f'已写出 V8 跨论文证据网络报告：{options.json}')
            return EXIT_CLEAN
        if options.command == 'v8-benchmark':
            from .v8_api_bridge import handle_v8_benchmarks_run
            res = handle_v8_benchmarks_run({'suite': options.suite})
            all_ok = True
            for sid, block in (res.get('results') or {}).items():
                sm = block.get('summary') or {}
                ok = bool(sm.get('all_passed', False))
                all_ok = all_ok and ok
                print(f"  - [{sid}] {sm.get('passed_cases', 0)}/{sm.get('total_cases', 0)} PASS (pass_rate={sm.get('pass_rate')})")
            print(f"论衡 V8 独立分层基准执行完成：suite={options.suite} · 耗时={res.get('elapsed_ms')} ms · all_passed={all_ok}")
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 分层基准 JSON')
                print(f'已写出 V8 分层基准报告：{options.json}')
            return EXIT_CLEAN if all_ok else EXIT_CONFIRMED
        if options.command in ('v8-quality-analyze', 'v8-quality-report', 'v8-quality-rules', 'v8-expert-route', 'v8-expert-review', 'v8-counter-review', 'v8-expert-trace'):
            from .engine import sample_input
            from . import v8_api_bridge as v8b

            def _load_opt_doc(src_arg):
                if not src_arg:
                    return sample_input()
                p = Path(src_arg)
                if p.suffix.lower() == '.json' and p.is_file():
                    raw = json.loads(p.read_text(encoding='utf-8-sig'))
                    if isinstance(raw, dict) and isinstance(raw.get('manuscript'), dict):
                        return raw
                ns = argparse.Namespace(csv=None, title=None, stdin_name=p.name, warnings=[])
                doc_loaded, _ = load_document(str(src_arg), ns)
                return doc_loaded

            if options.command == 'v8-quality-analyze':
                doc = _load_opt_doc(options.source)
                res = v8b.handle_v8_quality_analyze({
                    'document': doc,
                    'discipline': options.discipline,
                    'study_type': options.study_type,
                })
                rs = res.get('rule_summary') or {}
                dims = (res.get('quality_dimensions') or {}).get('dimensions') or []
                print(
                    f"论衡 V8 深层科研质量分析 V2：学科={res.get('discipline')} · 研究类型={res.get('study_type')} · "
                    f"规则={rs.get('total_active_rules', 0)}（风险={rs.get('risk_detected_count', 0)} / 未报告={rs.get('not_reported_count', 0)}）· "
                    f"维度={len(dims)} · 耗时={res.get('elapsed_ms')} ms"
                )
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 质量分析 JSON')
                    print(f'已写出 V8 质量分析报告：{options.json}')
                return EXIT_CLEAN
            if options.command == 'v8-quality-report':
                doc = _load_opt_doc(options.source)
                res = v8b.handle_v8_quality_report({'document': doc, 'discipline': options.discipline})
                md = res.get('markdown') or ''
                if options.markdown:
                    _write(options.markdown, md, options.force, 'V8 质量 Markdown 报告')
                    print(f'已写出 V8 质量 Markdown 报告：{options.markdown}')
                elif not options.json:
                    print(md)
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 质量报告 JSON')
                    print(f'已写出 V8 质量报告 JSON：{options.json}')
                return EXIT_CLEAN
            if options.command == 'v8-quality-rules':
                res = v8b.handle_v8_quality_rules_get({'discipline': options.discipline})
                if options.candidates:
                    res['candidates_detail'] = v8b.handle_v8_quality_candidates_get({'discipline': options.discipline})
                print(
                    f"论衡 V8 学科规则体系：{len(res.get('disciplines') or [])} 大学科 · "
                    f"活跃规则={res.get('total_rules', 0)} · 冲突={len(res.get('conflicts') or [])} · "
                    f"候选区={res.get('candidate_count', 0)}"
                )
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 规则清单 JSON')
                    print(f'已写出 V8 规则清单：{options.json}')
                return EXIT_CLEAN
            if options.command == 'v8-expert-route':
                res = v8b.handle_v8_experts_route({
                    'research_question': options.question,
                    'issue': options.issue,
                    'discipline': options.discipline,
                    'risk_level': options.risk,
                })
                ep = res.get('execution_plan') or {}
                dv = ep.get('dag_validation') or res.get('dag_validation') or {}
                print(
                    f"论衡 V8 动态专家路由：模式={ep.get('execution_mode', 'n/a')} · "
                    f"选中专家={','.join(res.get('selected_experts') or [])} · "
                    f"反证升级={res.get('counter_review_triggered')} · 环检测={dv.get('valid')}"
                )
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 专家路由 JSON')
                    print(f'已写出 V8 专家路由计划：{options.json}')
                return EXIT_CLEAN
            if options.command == 'v8-expert-review':
                doc = _load_opt_doc(options.source)
                res = v8b.handle_v8_experts_execute({
                    'document': doc,
                    'research_question': options.issue,
                    'issue': options.issue,
                    'discipline': options.discipline,
                    'risk_level': options.risk,
                })
                adj = res.get('adjudication') or {}
                print(
                    f"论衡 V8 动态专家协作：run_id={res.get('run_id')} · 状态={res.get('status')} · "
                    f"执行专家={len(res.get('expert_outputs') or [])} · "
                    f"独立性={res.get('independence_label_zh', 'n/a')} · "
                    f"裁决={adj.get('status', adj.get('adjudication_status', 'n/a'))}（多数投票={adj.get('majority_vote_used')}）"
                )
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 专家协作 JSON')
                    print(f'已写出 V8 专家协作报告：{options.json}')
                return EXIT_CLEAN
            if options.command == 'v8-counter-review':
                doc = _load_opt_doc(options.source)
                res = v8b.handle_v8_experts_counter_review({
                    'document': doc,
                    'research_question': options.issue,
                    'discipline': options.discipline,
                    'risk_level': options.risk,
                })
                indep = res.get('independence_audit') or {}
                print(
                    f"论衡 V8 五阶段独立反证：阶段={len(res.get('stages') or [])} · "
                    f"反证结论={res.get('final_stance', res.get('verdict', 'n/a'))} · "
                    f"独立性判定={indep.get('independence_label_zh', res.get('independence_label_zh', 'n/a'))}"
                )
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 独立反证 JSON')
                    print(f'已写出 V8 独立反证报告：{options.json}')
                return EXIT_CLEAN
            if options.command == 'v8-expert-trace':
                res = v8b.handle_v8_experts_traces({'run_id': options.run_id})
                if options.budget:
                    res['budget_and_model_status'] = v8b.handle_v8_experts_budget({'probe_workswarm': '0'})
                print(
                    f"论衡 V8 专家轨迹追踪：记录数={res.get('total_runs', 1 if res.get('found') else 0)} · "
                    f"注册专家契约={len(res.get('contracts') or {})}"
                )
                if options.json:
                    _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 专家轨迹 JSON')
                    print(f'已写出 V8 专家轨迹报告：{options.json}')
                return EXIT_CLEAN
        if options.command == 'v8-benchmark-v3':
            from .v8_api_bridge import handle_v8_benchmarks_v3_run
            res = handle_v8_benchmarks_v3_run({'include_error_analysis': bool(options.include_error_analysis), 'write_receipt': False})
            wf = res.get('overall') or {}
            adv = res.get('adversarial_12') or {}
            comb = res.get('combined_all') or {}
            print(
                f"论衡 V8 Round 3 Benchmark V3：工作流={wf.get('passed_cases')}/{wf.get('total_cases')} · "
                f"对抗 12={adv.get('passed_cases')}/{adv.get('total_cases')} · "
                f"Combined P={comb.get('precision')} R={comb.get('recall')} F1={comb.get('f1')} FPR={comb.get('fpr')}"
            )
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 Round 3 Benchmark V3 JSON')
                print(f'已写出 Benchmark V3 报告：{options.json}')
            return EXIT_CLEAN
        if options.command == 'v8-trace-explorer':
            from . import v8_api_bridge as v8b
            src = str(options.source or 'qasper_2021')
            if src in ('qasper_2021', 'scifact_2020', 'qasper', 'scifact'):
                loaded = v8b.handle_v8_workspace_public_papers({'paper_id': src})
                doc = loaded['document']
            else:
                doc, _ = load_document(src, options)
            pipe = v8b.handle_v8_workspace_pipeline({'stage': 'analyze', 'project_id': 'cli_trace_explorer', 'document': doc, 'discipline': options.discipline})
            trace = v8b.handle_v8_trace_explorer({
                'project_id': 'cli_trace_explorer',
                'quality_result': pipe.get('quality_analysis'),
                'expert_result': pipe.get('expert_collaboration'),
                'tickets': pipe.get('tickets'),
                'readiness_result': pipe.get('submission_readiness'),
            })
            mt = trace.get('model_telemetry') or {}
            dag = trace.get('dag_dependencies') or {}
            print(
                f"论衡 V8 Round 3 Agent 轨迹浏览器：trace_id={trace.get('trace_id')} · "
                f"DAG 无环={dag.get('cycle_free')} · 工具调用={len((trace.get('tool_calls') or {}).get('invocations') or [])} · "
                f"模型状态={mt.get('model_call_status')} (tokens={mt.get('actual_tokens')}, cost={mt.get('actual_cost_usd')})"
            )
            if options.json:
                _write(options.json, json.dumps(trace, ensure_ascii=False, indent=2), options.force, 'V8 Round 3 Agent 轨迹 JSON')
                print(f'已写出 Agent 轨迹报告：{options.json}')
            return EXIT_CLEAN
        if options.command == 'v8-demo-12act':
            from .v8_api_bridge import handle_v8_trace_demo_12act
            res = handle_v8_trace_demo_12act({'mode': options.mode, 'paper_id': options.paper, 'run_efficiency_audit': True})
            print(
                f"论衡 V8 Round 3 12 幕真实演示：mode={res.get('execution_mode')} · "
                f"{res.get('passed_acts')}/{res.get('total_acts')} PASS · "
                f"session={res.get('session_id')} · 耗时={res.get('elapsed_ms')} ms · "
                f"模型={res.get('actual_model_status')}"
            )
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 Round 3 12 幕演示 JSON')
                print(f'已写出 12 幕演示 JSON：{options.json}')
            if options.markdown:
                _write(options.markdown, res.get('final_report_markdown') or '', options.force, 'V8 Round 3 12 幕演示报告')
                print(f'已写出 12 幕演示报告：{options.markdown}')
            return EXIT_CLEAN if res.get('all_acts_passed') else EXIT_CONFIRMED
        if options.command == 'v8-tasks':
            from . import v8_api_bridge as v8b
            if options.action == 'create':
                paper = v8b.handle_v8_workspace_public_papers({'paper_id': options.paper})
                res = v8b.handle_v8_tasks_post({
                    'action': 'create',
                    'project_id': options.project_id,
                    'goal': options.goal,
                    'document': paper['document'],
                    'discipline': 'auto',
                    'manuscript_key': options.paper,
                    'auto_execute': bool(options.auto_execute),
                })
                tk = res.get('task') or {}
                print(f"论衡 V8 Round 4 长期任务中心：已创建 task_id={tk.get('task_id')} · 状态={tk.get('status')} · 审计链={res.get('audit_chain', {}).get('valid')}")
            elif options.action == 'followups':
                res = v8b.handle_v8_tasks_followups({'project_id': options.project_id})
                print(f"论衡 V8 Round 4 主动跟进：项目={options.project_id} · 待跟进提醒={len(res.get('followups') or [])} 条（纯状态驱动，0 虚假后台任务）")
            elif options.action == 'experience':
                res = v8b.handle_v8_tasks_experience_get({'project_id': options.project_id})
                print(f"论衡 V8 Round 4 受治理经验中心：项目={options.project_id} · 经验={res.get('decision_memory_count', 0)} · 候选规则={res.get('candidate_rule_count', 0)}")
            else:
                res = v8b.handle_v8_tasks_get({'project_id': options.project_id})
                print(f"论衡 V8 Round 4 长期任务中心：项目={options.project_id} · 任务数={len(res.get('tasks') or [])} · 主动跟进={len((res.get('followups') or {}).get('followups') or [])} · 审计链={res.get('audit_chain', {}).get('valid')}")
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 Round 4 任务中心 JSON')
                print(f'已写出任务中心 JSON：{options.json}')
            return EXIT_CLEAN
        if options.command == 'v8-model-eval':
            from . import v8_api_bridge as v8b
            if options.mode == 'readiness':
                res = v8b.handle_v8_model_resilience_get()
                lr = res.get('live_readiness') or {}
                print(f"论衡 V8 Round 4 模型就绪状态：{lr.get('online_comparative_eval_status')} · 就绪供应商={lr.get('distinct_configured_providers_count', 0)}")
            else:
                res = v8b.handle_v8_model_resilience_run({'mode': options.mode})
                deg = res.get('degradation_scenarios') if isinstance(res.get('degradation_scenarios'), dict) else res
                print(f"论衡 V8 Round 4 模型降级验证：overall_ok={res.get('overall_ok', deg.get('all_passed'))} · 10 场景={deg.get('passed_scenarios')}/{deg.get('total_scenarios')}")
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 Round 4 模型评测 JSON')
                print(f'已写出模型评测 JSON：{options.json}')
            return EXIT_CLEAN
        if options.command == 'v8-benchmark-v4':
            from .v8_api_bridge import handle_v8_benchmarks_v4_run
            res = handle_v8_benchmarks_v4_run({'write_receipt': False})
            ov = res.get('v4_combined_all') or {}
            ea = res.get('ea_remediation_12') or {}
            nh = res.get('v4_new_hard_cases') or {}
            print(
                f"论衡 V8 Round 4 Benchmark V4：总计={ov.get('passed_cases')}/{ov.get('total_cases')} · "
                f"EA 回归={ea.get('passed_cases')}/{ea.get('total_cases')} · "
                f"新增难题={nh.get('passed_cases')}/{nh.get('total_cases')} · "
                f"F1={ov.get('f1')} · FPR={ov.get('fpr')}"
            )
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V8 Round 4 Benchmark V4 JSON')
                print(f'已写出 Benchmark V4 JSON：{options.json}')
            return EXIT_CLEAN
        if options.command == 'v7-figures':
            from .multimodal_figure_engine import analyze_manuscript_figures, extract_figures_from_source
            src_path = Path(options.source)
            extracted = extract_figures_from_source(src_path)
            res = analyze_manuscript_figures({'manuscript': {'title': src_path.name, 'paragraphs': []}, 'experiment': {}}, figures=extracted.get('figures') or [])
            figs = res.get('figures') or []
            print(f"论衡 V7 多模态科研图表分析：{src_path.name} · 提取 {len(figs)} 幅图表")
            for f in figs[:10]:
                rec = f.get('recognition') or {}
                print(f"  - {f.get('figure_id')} [{f.get('format')}] type={rec.get('chart_type')} status={rec.get('recognition_status')}")
            if options.json:
                _write(options.json, json.dumps(res, ensure_ascii=False, indent=2), options.force, 'V7 多模态图表 JSON')
                print(f'已写出 V7 图表报告：{options.json}')
            return EXIT_CLEAN
        document, provenance = load_document(options.source, options)
        paths = [None if options.source == '-' else Path(options.source),
                 Path(options.csv) if options.csv else None]
        if not options.no_git:
            provenance['repository'] = git_binding(paths)
        extractions = []
        if options.command == 'v7-cross-paper':
            from .cross_paper_evidence import verify_cross_paper_citations
            cp = verify_cross_paper_citations(document, allow_network=bool(options.allow_network))
            print(f"论衡 V7 跨论文全文证据核验：提取 {cp['total_claims_extracted']} 条引文主张 · 核验 {cp['total_verifications']} 条 · 结论分布 {cp['verdict_summary']}")
            if options.json:
                _write(options.json, json.dumps(cp, ensure_ascii=False, indent=2), options.force, 'V7 跨论文核验 JSON')
                print(f'已写出 V7 跨论文报告：{options.json}')
            return EXIT_CONFIRMED if (cp.get('verdict_summary') or {}).get('contradicted', 0) > 0 else EXIT_CLEAN
        if options.command == 'v7-deep-quality':
            from .deep_quality_engine import run_deep_quality_audit
            dq = run_deep_quality_audit(document, review=review(document))
            cs_risks = (dq.get('claim_strength') or {}).get('risks') or []
            print(f"论衡 V7 深层科研质量审查：{dq.get('manuscript_title')} · 结论强度风险 {len(cs_risks)} 项 · 自动改写={dq.get('auto_rewrite_applied')}")
            if options.json:
                _write(options.json, json.dumps(dq, ensure_ascii=False, indent=2), options.force, 'V7 深层质量 JSON')
                print(f'已写出 V7 深层质量报告：{options.json}')
            return EXIT_CONFIRMED if cs_risks else EXIT_CLEAN
        if options.command == 'readiness':
            from .consistency_network import analyze_consistency_network
            from .submission_readiness import evaluate_submission_readiness
            result = review(document)
            readiness = evaluate_submission_readiness(document, result)
            network = analyze_consistency_network(document, result)
            bundle = {'readiness': readiness, 'consistency_network': network}
            s = readiness['summary']
            print(f"论衡 V5 投稿就绪检查：{readiness['manuscript_title']} · 通过 {s['pass_count']}/{s['checked_total']} · 待修订 {s['attention_count']} · 未检出声明 {s['missing_declaration_count']}")
            print(f"科研一致性网络：{len(network['sections'])} 个章节 · {len(network['claim_matrix'])} 条主张 · {len(network['impact_network']['nodes'])} 节点 / {len(network['impact_network']['edges'])} 边")
            if options.json:
                _write(options.json, json.dumps(bundle, ensure_ascii=False, indent=2), options.force, 'V5 投稿就绪与一致性网络 JSON')
                print(f'已写出 V5 报告 JSON：{options.json}')
            if options.markdown:
                _write(options.markdown, readiness['markdown_checklist'], options.force, '投稿就绪清单 Markdown')
                print(f'已写出 投稿就绪清单：{options.markdown}')
            return EXIT_CONFIRMED if result['summary']['confirmed'] else EXIT_CLEAN
        if options.command == 'check':
            result, reviews = review(document), None
            text = format_review(result, provenance)
        else:
            previous = import_audit(json.loads(options.previous.read_text(encoding='utf-8-sig')))
            result = rebuttal(previous['review'], document, options.response)
            reviews = previous['history']
            text = format_recheck(result)
            prior_extractions = previous.get('claim_extractions', [])
            if result['input_hash'] == previous['review']['input_hash']:
                extractions = prior_extractions
            elif prior_extractions:
                options.warnings.append('材料已变化，上一版的模型数值摘录仅保留在原审计包中。')
        if options.claim_extractions:
            extractions = _read_extractions(options.claim_extractions)
        reviews = (reviews or []) + [result]
        package = _audit(reviews, provenance, extractions)
        session = import_audit(package)
        for warning in options.warnings:
            print(f'提示：{warning}')
        print(text)
        if extractions:
            print(f"模型数值摘录：已对照本版原文校验 {len(extractions)} 段。")
        outputs = [(options.json, json.dumps(result, ensure_ascii=False, indent=2), '核查记录'),
                   (options.audit, json.dumps(package, ensure_ascii=False, indent=2), '审计包')]
        if options.html or options.markdown:
            report = build_author_report(session)
            outputs += [(options.html, report['html'], '作者报告'), (options.markdown, report['markdown'], '作者报告')]
        for path, content, label in outputs:
            if path:
                _write(path, content, options.force, label)
                print(f'已写出 {label}：{path}')
        return EXIT_CONFIRMED if result['summary']['confirmed'] else EXIT_CLEAN
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'错误：{exc}', file=sys.stderr)
        return EXIT_USAGE


if __name__ == '__main__':
    raise SystemExit(main())
