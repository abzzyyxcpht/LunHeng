"""下载并规范化开放许可论文源包，生成明确标注的 AuditProbe 评测副本。"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype.latex_project import _member_path, load_latex_project

DESTINATION = ROOT / 'prototype/data/real_sources'
PROBE_PATH = 'lh_audit_probe.tex'
PROBE = '''% Synthetic evaluation probe; not a claim from the source paper.
On CIFAR-10, AuditProbe reaches 92.4\\% test accuracy in the controlled fixture.

\\begin{table}
\\caption{Accuracy (\\%) on CIFAR-10. Synthetic audit probe.}
\\begin{tabular}{lc}
\\toprule
Method & Test accuracy \\\\
\\midrule
AuditProbe (ours) & VALUE \\\\
\\bottomrule
\\end{tabular}
\\end{table}
'''


def _paper(ident, title, authors, cohort, license_name='CC BY 4.0'):
    return {
        'id': ident.split('.')[0] + '-' + ident.split('.')[1].split('v')[0], 'arxiv': ident,
        'title': title, 'authors': authors, 'cohort': cohort,
        'license': license_name,
        'license_url': 'https://creativecommons.org/licenses/' + ('by-sa' if 'SA' in license_name else 'by') + '/4.0/',
    }


PAPERS = [
    _paper('2105.03011v1', 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
           ['Pradeep Dasigi', 'Kyle Lo', 'Iz Beltagy', 'Arman Cohan', 'Noah A. Smith', 'Matt Gardner'], 'dev'),
    _paper('2306.12587v2', 'ARIES: A Corpus of Scientific Paper Edits Made in Response to Peer Reviews',
           ["Mike D'Arcy", 'Alexis Ross', 'Erin Bransom', 'Bailey Kuehl', 'Jonathan Bragg', 'Tom Hope', 'Doug Downey'], 'dev'),
    _paper('2409.13740v2', 'Language agents achieve superhuman synthesis of scientific knowledge',
           ['Michael D. Skarlinski', 'Sam Cox', 'Jon M. Laurent', 'James D. Braza', 'Michaela Hinks',
            'Michael J. Hammerling', 'Manvitha Ponnapati', 'Samuel G. Rodrigues', 'Andrew D. White'],
           'dev', 'CC BY-SA 4.0'),
    _paper('2401.04259v1', 'MARG: Multi-Agent Review Generation for Scientific Papers',
           ["Mike D'Arcy", 'Tom Hope', 'Larry Birnbaum', 'Doug Downey'], 'dev'),
    _paper('2004.14974v6', 'Fact or Fiction: Verifying Scientific Claims',
           ['David Wadden', 'Shanchuan Lin', 'Kyle Lo', 'Lucy Lu Wang', 'Madeleine van Zuylen',
            'Arman Cohan', 'Hannaneh Hajishirzi'], 'holdout'),
    _paper('2403.00241v2', 'CASIMIR: A Corpus of Scientific Articles enhanced with Multiple Author-Integrated Revisions',
           ['Leane Jourdan', 'Florian Boudin', 'Nicolas Hernandez', 'Richard Dufour'], 'holdout'),
    _paper('2406.16253v3', 'LLMs Assist NLP Researchers: Critique Paper (Meta-)Reviewing',
           ['Jiangshu Du', 'Yibo Wang', 'Wenting Zhao', 'Zhongfen Deng', 'Shuaiqi Liu', 'Renze Lou',
            'Henry Peng Zou', 'Pranav Narayanan Venkit', 'Nan Zhang', 'Mukund Srinath', 'Haoran Ranran Zhang',
            'Vipul Gupta', 'Yinghui Li', 'Tao Li', 'Fei Wang', 'Qin Liu', 'Tianlin Liu', 'Pengzhi Gao',
            'Congying Xia', 'Chen Xing', 'Jiayang Cheng', 'Zhaowei Wang', 'Ying Su', 'Raj Sanjay Shah',
            'Ruohao Guo', 'Jing Gu', 'Haoran Li', 'Kangda Wei', 'Zihao Wang', 'Lu Cheng',
            'Surangika Ranathunga', 'Meng Fang', 'Jie Fu', 'Fei Liu', 'Ruihong Huang',
            'Eduardo Blanco', 'Yixin Cao', 'Rui Zhang', 'Philip S. Yu', 'Wenpeng Yin'], 'holdout'),
    _paper('2211.06651v2', 'NLPeer: A Unified Resource for the Computational Study of Peer Review',
           ['Nils Dycke', 'Ilia Kuznetsov', 'Iryna Gurevych'], 'holdout'),
]


def normalize_source(content):
    """把 arXiv tar/zip 转为安全 ZIP，并用真实工程读取器验收。"""
    if content.startswith(b'PK'):
        load_latex_project('paper.zip', content)
        return content
    try:
        source = tarfile.open(fileobj=io.BytesIO(content), mode='r:*')
    except tarfile.TarError as exc:
        raise ValueError('公开源包既不是 ZIP 也不是可读取的 tar。') from exc
    with source:
        output = io.BytesIO()
        with ZipFile(output, 'w', compression=ZIP_DEFLATED) as bundle:
            seen = set()
            total = 0
            try:
                members = source.getmembers()
            except tarfile.TarError as exc:
                raise ValueError('公开源包的成员目录或声明大小损坏。') from exc
            for member in members:
                if member.isdir():
                    continue
                if not member.isfile():
                    raise ValueError('公开源包不得包含链接、设备或其他非普通文件。')
                if len(seen) >= 256 or member.size < 0:
                    raise ValueError('公开源包的文件数或声明大小无效。')
                total += member.size
                if total > 64 * 1024 * 1024 or member.size / max(1, len(content)) > 100:
                    raise ValueError('公开源包解压大小或压缩比超过安全限制。')
                name = _member_path(member.name)
                if name.casefold() in seen:
                    raise ValueError('公开源包存在重复路径。')
                seen.add(name.casefold())
                stream = source.extractfile(member)
                data = stream.read(member.size + 1)
                if len(data) != member.size:
                    raise ValueError('公开源包成员的实际大小与声明不一致。')
                bundle.writestr(name, data)
        normalized = output.getvalue()
    load_latex_project('paper.zip', normalized)
    return normalized


def inject_probe(original, *, defective):
    """在真实工程副本末尾加入唯一探针；原始 ZIP 字节不变。"""
    project = load_latex_project('paper.zip', original)
    output = io.BytesIO()
    with ZipFile(io.BytesIO(original)) as source, ZipFile(output, 'w', compression=ZIP_DEFLATED) as target:
        for info in source.infolist():
            if info.is_dir():
                continue
            data = source.read(info)
            if info.filename == project['main']:
                text = data.decode('utf-8-sig')
                marker = '\\end{document}'
                if text.count(marker) != 1:
                    raise ValueError('主文件须有唯一 document 结束标记。')
                text = text.replace(marker, '\\input{' + PROBE_PATH.removesuffix('.tex') + '}\n' + marker)
                data = text.encode('utf-8')
            target.writestr(info, data)
        target.writestr(PROBE_PATH, PROBE.replace('VALUE', '91.4' if defective else '92.4').encode())
    result = output.getvalue()
    load_latex_project('paper.zip', result)
    return result


def _download(record):
    ident = record['arxiv']
    url = 'https://arxiv.org/e-print/' + ident
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise ValueError('公开源包超过 10 MiB 限制：' + ident)
    return data


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare_corpus(root, *, records=PAPERS, downloader=_download, resume=False):
    """生成三套工程；resume 只复用通过真实读取器校验的已有文件。"""
    root = Path(root)
    if root.exists() and not resume:
        raise FileExistsError('真实源稿目录已存在，拒绝覆盖：' + str(root))
    if not records:
        raise ValueError('至少需要一个许可明确的论文记录。')
    root.mkdir(parents=True, exist_ok=True)
    entries = []
    for record in records:
        if record['license'] not in ('CC BY 4.0', 'CC BY-SA 4.0'):
            raise ValueError('候选论文没有明确允许本用途的 CC 许可：' + record['id'])
        base = f"{record['cohort']}/{record['id']}"
        original_path = root / base / 'original.zip'
        if resume and original_path.is_file():
            original = normalize_source(original_path.read_bytes())
        else:
            print('下载真实源稿：' + record['arxiv'], flush=True)
            original = normalize_source(downloader(record))
        mutated_path = root / base / 'mutated.zip'
        repaired_path = root / base / 'repaired.zip'
        defective = (normalize_source(mutated_path.read_bytes()) if resume and mutated_path.is_file()
                     else inject_probe(original, defective=True))
        repaired = (normalize_source(repaired_path.read_bytes()) if resume and repaired_path.is_file()
                    else inject_probe(original, defective=False))
        for name, data in (('original.zip', original), ('mutated.zip', defective), ('repaired.zip', repaired)):
            path = root / base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if resume and path.is_file():
                continue
            with path.open('xb') as stream:
                stream.write(data)
        print('已生成：' + record['id'], flush=True)
        entries.append({
            **record,
            'source_url': 'https://arxiv.org/e-print/' + record['arxiv'],
            'publication_url': 'https://arxiv.org/abs/' + record['arxiv'],
            'license_basis': 'arXiv 摘要页的公开许可链接；逐篇许可 URL 见本记录。',
            'original': base + '/original.zip', 'mutated': base + '/mutated.zip', 'repaired': base + '/repaired.zip',
            'finding_id': 'ledger.table_conflict.accuracy.test.auditprobe',
            'expected_locations': [
                {'source_path': PROBE_PATH, 'quote': '92.4', 'line_start': 2,
                 'role': 'metric_value', 'metric': 'accuracy', 'split': 'test'},
                {'source_path': PROBE_PATH, 'quote': '92.4', 'line_start': 10,
                 'role': 'metric_value', 'metric': 'accuracy', 'split': 'test'},
            ],
            'mutation': {'source_path': PROBE_PATH, 'from': '92.4', 'to': '91.4', 'line_start': 10},
            'sha256': {'original': _sha(original), 'mutated': _sha(defective), 'repaired': _sha(repaired)},
            'modifications': ('original.zip 只做容器规范化；mutated.zip/repaired.zip 在主文件末尾加入明确合成的 '
                              'AuditProbe 正文和表格，分别使用 91.4 与 92.4。探针不是原论文主张。'),
        })
    manifest = {
        'schema': 'lunheng.real-sources.v1', 'protocol': 'real-source-audit-v2',
        'papers': entries,
        'excluded_candidates': [
            {'arxiv': '2210.15067', 'reason': 'CC BY-NC-SA 4.0，为避免比赛使用场景争议不纳入。'},
            {'arxiv': '2010.06119', 'reason': '仅 arXiv 非独占授权，未据此制作衍生评测副本。'},
            {'arxiv': '2307.05492', 'reason': '仅 arXiv 非独占授权，未纳入。'},
        ],
        'limitations': ['探针检出/关闭指标只描述加入真实工程副本中的合成冲突，不是自然缺陷检出率。'],
    }
    (root / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    attribution = ['# 真实源稿来源与许可', '',
                   '每篇论文的来源、作者、许可和 SHA-256 同时见 `manifest.json`。原论文不随附任何自然错误标签。', '']
    for paper in entries:
        attribution.extend([
            f"## {paper['title']}", '',
            '作者：' + '、'.join(paper['authors']), '',
            f"来源：{paper['publication_url']}", '',
            f"许可：{paper['license']} — {paper['license_url']}", '',
            '改动：' + paper['modifications'], '',
        ])
    (root / 'ATTRIBUTION.md').write_text('\n'.join(attribution), encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DESTINATION)
    parser.add_argument('--resume', action='store_true', help='校验并复用已有文件，只补齐缺失语料与清单')
    args = parser.parse_args()
    result = prepare_corpus(args.output.resolve(), resume=args.resume)
    print(json.dumps({'papers': len(result['papers']),
                      'dev': sum(p['cohort'] == 'dev' for p in result['papers']),
                      'holdout': sum(p['cohort'] == 'holdout' for p in result['papers'])}, ensure_ascii=False))
