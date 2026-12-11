"""原生桌面质量全景与证据链，复用桌面桥接的只读投影。"""
from __future__ import annotations

import tkinter as tk

from . import desktop_widgets as ui
from .desktop_bridge import dispatch

ORIGINS = {'deterministic': '确定性规则', 'model': '模型辅助', 'author': '作者决定'}
CHECKLIST = {'done': '已核对', 'attention': '待处理', 'confirm': '作者确认', 'not_required': '暂不需要'}


class QualityView:
    def __init__(self, app, host, on_close=None):
        self.app = app
        self.host = host
        self.on_close = on_close
        self.section = 'quality'
        for child in host.winfo_children():
            child.destroy()
        self.toolbar = ui.frame(host, bg=ui.PAPER)
        self.toolbar.pack(fill='x', padx=18, pady=(14, 6))
        ui.button(self.toolbar, '质量总览', lambda: self.show('quality'), app.fonts(10), width=0,
                  name='quality_overview').pack(side='left')
        ui.button(self.toolbar, '完整证据链', lambda: self.show('chain'), app.fonts(10), width=0,
                  name='quality_open_chain').pack(side='left', padx=6)
        ui.button(self.toolbar, '返回稿件核查', self.close, app.fonts(10), kind='quiet', width=0).pack(side='left', padx=6)
        self.scroller = ui.Scroller(host)
        self.body = self.scroller.body
        self.data = {}
        if app.session:
            try:
                request = {'data_dir': app.data_dir, 'id': app.session['id']}
                self.data['insights'] = dispatch({**request, 'op': 'insights'})
                self.data['chain'] = dispatch({**request, 'op': 'evidence_chain'})
            except (ValueError, KeyError, OSError) as exc:
                self.data['error'] = str(exc)
        self.show('quality')

    def close(self):
        if self.on_close:
            self.on_close()
        else:
            self.host.destroy()

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()

    def heading(self, title, detail):
        ui.label(self.body, title, self.app.fonts(21, bold=True, family='serif'), wrap=True).pack(
            fill='x', padx=22, pady=(14, 3))
        ui.label(self.body, detail, self.app.fonts(10), color=ui.MUTED, wrap=True).pack(
            fill='x', padx=22, pady=(0, 12))

    def show(self, section):
        self.section = section
        self.clear()
        if not self.app.session:
            self.heading('质量与证据', '当前还没有已保存的核查结果。')
            ui.label(self.body, '先完成稿件初审。本页只读取真实会话，不生成示例分数。',
                     self.app.fonts(11), color=ui.MUTED, wrap=True).pack(fill='x', padx=22, pady=20)
            return
        if self.data.get('error'):
            self.heading('质量与证据', '读取失败，当前会话未被修改。')
            ui.label(self.body, self.data['error'], self.app.fonts(10), color=ui.RED, wrap=True).pack(
                fill='x', padx=22, pady=12)
            return
        self.show_chain() if section == 'chain' else self.show_quality()

    def show_quality(self):
        data = self.data['insights']
        findings, evidence = data['findings'], data['evidence']
        self.heading(self.app.session.get('title') or '当前稿件',
                     f"审查 v{data['versions']['review_version']} · 只读质量全景，不是论文综合评分。")
        stats = ui.frame(self.body, name='quality_stats')
        stats.pack(fill='x', padx=22, pady=(0, 12))
        values = [('工单总数', findings['total']), ('高风险未决', findings['high_open']),
                  ('作者确认', data['progress']['pending_author']),
                  ('规则覆盖', f"{data['coverage']['executed_roles']} / {data['coverage']['expected_roles']}")]
        rows = []
        for row_index in range(2):
            row = ui.frame(stats)
            row.pack(fill='x', pady=4)
            rows.append(row)
        for index, (title, value) in enumerate(values):
            box = ui.card(rows[index // 2])
            box.pack(side='left', fill='both', expand=True, padx=4)
            ui.label(box, str(value), self.app.fonts(19, bold=True, family='serif'),
                     color=ui.RED if title == '高风险未决' and value else ui.INK).pack(anchor='w', padx=12, pady=(10, 2))
            ui.label(box, title, self.app.fonts(9), color=ui.MUTED).pack(anchor='w', padx=12, pady=(0, 10))

        coverage = ui.card(self.body)
        coverage.pack(fill='x', padx=22, pady=8)
        ui.label(coverage, '五类规则执行记录', self.app.fonts(12, bold=True)).pack(anchor='w', padx=16, pady=(14, 8))
        for role in data['coverage']['roles']:
            row = ui.frame(coverage, bg=ui.CARD)
            row.pack(fill='x', padx=16, pady=3)
            ui.label(row, role['name'], self.app.fonts(10, bold=True)).pack(anchor='w')
            ui.label(row, f"{role['checks_total']} 项检查 · {role['open_findings']} 张未决"
                     if role['status'] == 'executed' else '旧记录未提供',
                     self.app.fonts(9), color=ui.MUTED).pack(anchor='w', pady=(2, 0))
        ui.label(coverage, '缺角色记录不能推定已检查；规则通过也不证明科学结论。',
                 self.app.fonts(9), color=ui.MUTED, wrap=True).pack(fill='x', padx=16, pady=(8, 14))

        checklist = ui.card(self.body)
        checklist.pack(fill='x', padx=22, pady=8)
        ui.label(checklist, '投稿准备清单', self.app.fonts(12, bold=True)).pack(anchor='w', padx=16, pady=(14, 2))
        ui.label(checklist, '由真实核查状态派生，不代表期刊录用标准。', self.app.fonts(9),
                 color=ui.MUTED).pack(anchor='w', padx=16, pady=(0, 8))
        for item in data['submission_checklist']:
            row = ui.frame(checklist, bg=ui.CARD)
            row.pack(fill='x', padx=16, pady=4)
            ui.label(row, CHECKLIST.get(item['status'], item['status']), self.app.fonts(9),
                     color=ui.RED if item['status'] == 'attention' else ui.MUTED).pack(side='top', anchor='w')
            ui.label(row, item['title'] + ' · ' + item['detail'], self.app.fonts(10, bold=True), wrap=True).pack(
                fill='x', pady=2)
            ui.label(row, item['action'], self.app.fonts(9), color=ui.MUTED, wrap=True).pack(fill='x')
        ui.frame(checklist, bg=ui.CARD, height=10).pack()

    def show_chain(self):
        data = self.data['chain']
        self.heading('完整证据链', '确定性事实、模型建议与作者决定分开呈现；缺锚点记录明确标为证据不足。')
        counts = data['counts']
        ui.label(self.body, f"{counts['deterministic']} 规则 · {counts['model']} 模型 · {counts['author']} 作者 · {counts['unbound']} 证据不足",
                 self.app.fonts(10), color=ui.MUTED).pack(anchor='w', padx=22, pady=(0, 8))
        recheck = data['recheck']
        if recheck['performed']:
            box = ui.card(self.body)
            box.pack(fill='x', padx=22, pady=8)
            ui.label(box, '本次定向复核', self.app.fonts(11, bold=True)).pack(anchor='w', padx=14, pady=(12, 4))
            ui.label(box, '实际重算：' + ('、'.join(recheck['changed_roles']) or '未记录'), self.app.fonts(10), wrap=True).pack(fill='x', padx=14)
            ui.label(box, '沿用原角色结果（未重算）：' + ('、'.join(recheck['retained_roles']) or '无'),
                     self.app.fonts(10), wrap=True).pack(fill='x', padx=14, pady=3)
            ui.label(box, f"原未决 {recheck['denominator']} · 关闭 {len(recheck['closed_ids'])} · 仍需处理 {len(recheck['unresolved_after'])}",
                     self.app.fonts(9), color=ui.MUTED).pack(anchor='w', padx=14, pady=(2, 12))
        primary = [node for node in data['nodes'] if node['kind'] in
                   ('finding', 'model_candidate', 'panel_finding', 'counterevidence', 'author_decision')]
        for index, node in enumerate(primary):
            box = ui.card(self.body, name='chain_node_' + str(index))
            box.pack(fill='x', padx=22, pady=5)
            ui.label(box, ORIGINS.get(node['origin'], node['origin']) + ' · ' + (node.get('status') or '未记录'),
                     self.app.fonts(9), color=ui.RED if node['origin'] == 'model' else ui.MUTED).pack(
                anchor='w', padx=14, pady=(12, 3))
            ui.label(box, node['title'], self.app.fonts(11, bold=True), wrap=True).pack(fill='x', padx=14)
            if node.get('detail'):
                ui.label(box, node['detail'], self.app.fonts(10), color=ui.MUTED, wrap=True).pack(fill='x', padx=14, pady=3)
            if node.get('evidence_status') == 'unbound':
                ui.label(box, '证据不足：没有可解析锚点。', self.app.fonts(9), color=ui.RED).pack(anchor='w', padx=14)
            if node['kind'] == 'finding':
                ui.button(box, '回到这张工单', lambda ident=node['id']: self.locate(ident),
                          self.app.fonts(9), kind='quiet', width=0).pack(anchor='w', padx=8, pady=(2, 6))
            else:
                ui.frame(box, bg=ui.CARD, height=8).pack()

    def locate(self, node_id):
        finding_id = node_id.removeprefix('finding:')
        index = next((i for i, item in enumerate(self.app.session.get('findings', []))
                      if item.get('id') == finding_id), None)
        if index is None:
            self.app.status.set('当前会话中未找到这张工单')
            return
        self.app.filter = 'all'
        self.app.finding = index
        self.app.anchor = 0
        self.close()
        self.app.navigate('review')


def open_quality(app, host, on_close=None):
    """打开或刷新主窗口内的质量与证据页面。"""
    return QualityView(app, host, on_close=on_close)
