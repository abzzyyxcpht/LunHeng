"""用决赛实机截图与机器可读证据重建 12 页答辩 PPT。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw
from win32com.client import DispatchEx

if __package__:
    from tools.build_first_release_materials import ROOT, box, note, picture, rgb, table, text
else:
    from build_first_release_materials import ROOT, box, note, picture, rgb, table, text

PAPER, INK, MUTED, ACCENT, MARK = 'FCFAF6', '201C17', '625A50', '5B3A62', 'A33A22'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def final_soak():
    data = read(ROOT / 'evidence/click-stability/after/soak-30min-final.json')
    if (data.get('requested_seconds', 0) < 1800
            or data.get('elapsed_seconds', 0) < data.get('requested_seconds', 0)
            or len(set(data.get('judges', []))) < 2 or data.get('errors')
            or not data.get('launcher_alive_at_end')):
        raise ValueError('没有通过 30 分钟门槛的最终稳定性记录')
    return data


def build(base):
    base = Path(base)
    shots = base / 'desktop-evidence'
    out = base / 'materials'
    out.mkdir(parents=True, exist_ok=True)
    recording = read(shots / 'desktop-recording.json')
    dev = read(ROOT / 'evidence/real_sources/dev_v2_final.json')
    holdout = read(ROOT / 'evidence/real_sources/holdout_final.json')
    soak = final_soak()

    memory_samples = sum(isinstance(item.get('launcher_working_set_bytes'), int)
                         for item in soak.get('memory_samples', []))
    if recording['dimensions'] != [1920, 1080] or not recording.get('real_project_revision_closed'):
        raise ValueError('缺少当前真实源稿的 1080P 实机记录。')

    ppt = DispatchEx('PowerPoint.Application')
    doc = None
    try:
        doc = ppt.Presentations.Open(str(ROOT / 'submission_source/official_template.pptx'), True, True, False)
        while doc.Slides.Count:
            doc.Slides(doc.Slides.Count).Delete()

        def page(title=None, subtitle=None):
            index = doc.Slides.Count + 1
            slide = doc.Slides.Add(index, 12)
            slide.HeadersFooters.SlideNumber.Visible = False
            slide.FollowMasterBackground = slide.DisplayMasterShapes = False
            slide.Background.Fill.ForeColor.RGB = rgb(PAPER)
            box(slide, 42, 20, 48, 3, ACCENT)
            if title:
                text(slide, title, 42, 28, 870, 50, 28, INK, True)
            if subtitle:
                text(slide, subtitle, 43, 79, 866, 34, 15, MUTED)
            box(slide, 40, 502, 880, 1, 'DCD3C4')
            text(slide, '论衡 / 不爱吃冻梨队 / 2026-12', 42, 509, 500, 17, 9, MUTED)
            text(slide, str(index), 892, 509, 25, 17, 9, MUTED)
            return slide

        def bullets(slide, rows, x=54, y=145, width=850, size=20, gap=64, height=52):
            for offset, row in enumerate(rows):
                top = y + offset * gap
                box(slide, x, top + 14, 14, 2, ACCENT)
                text(slide, row, x + 24, top, width - 24, height, size, INK)

        slide = page()
        box(slide, 42, 151, 4, 178, ACCENT)
        text(slide, 'openJiuwen 智能体创新大赛 / 科研方向', 55, 52, 850, 34, 16, MUTED)
        text(slide, '论衡 LunHeng', 58, 153, 640, 88, 50, INK, True)
        text(slide, '先找证据，再建议改稿', 58, 255, 640, 52, 29, ACCENT, True)
        text(slide, '真实多文件源稿 · 确定性核查 · 作者在环恢复', 58, 323, 650, 40, 20, INK)
        text(slide, '稿件  /  证据  /  修订  /  复核', 58, 385, 610, 32, 15, MUTED)
        text(slide, '不爱吃冻梨队 · 科研方向', 58, 439, 610, 30, 16, INK)
        box(slide, 738, 160, 142, 142, 'F0EBE4')
        picture(slide, ROOT / 'prototype/web/lunheng-seal.png', 755, 177, 108, 108)
        text(slide, '科研作者投稿前自查 Agent 工作台', 710, 327, 205, 64, 16, MUTED)
        note(slide, '不爱吃冻梨队。作品不替代同行评审，不作录用或科学诚信结论。')

        slide = page('作者真正需要核对的是同一个数字的两处来源', '从真实源稿到证据、修订和可重放报告，而不是一段无法复算的模型意见。')
        picture(slide, shots / '02-证据.png', 42, 128, 595, 337)
        bullets(slide, ['正文与表格分别保留逐字来源', '程序比较能确定的事实，模型只给候选', '作者提交修订后，原任务恢复并定向复核'], 670, 153, 252, 17)
        note(slide, 'Word、单文件 TeX、多文件 ZIP、Markdown、文字 PDF 和实验 CSV 使用同一核查内核。')

        slide = page('真实论文源工程：读取引用，而不是要求作者先手工合并', 'QASPER 固定版本 2105.03011v1；探针为明确标注的合成内容。')
        picture(slide, shots / '02-证据.png', 40, 127, 620, 350)
        bullets(slide, ['10 个实际引用源文件、92 个段落、6 张表格', '来源文件 + 文件哈希 + 行范围 + 单元格', '缺文件、循环、路径穿越和异常压缩均原子拒绝'], 692, 146, 225, 17)
        note(slide, 'AuditProbe 不是 QASPER 作者的主张；探针指标不等于自然缺陷检出率。')

        slide = page('同一内核，由 openJiuwen 承担真实执行与恢复', '生态组件在核心链路中运行，不是文档装饰。')
        stages = [('材料导入', '安全 ZIP / 引用图'), ('Core 并行图', '五类确定性角色'),
                  ('SwarmFlow', 'human + journal / WAL'), ('作者交付', '审计链 / HTML / CLI')]
        for index, (title, detail) in enumerate(stages):
            x = 45 + index * 225
            box(slide, x, 180, 195, 120, 'EEE9DF')
            text(slide, title, x + 13, 199, 170, 31, 19, ACCENT, True)
            text(slide, detail, x + 13, 242, 170, 45, 15, INK)
            if index < 3:
                text(slide, '→', x + 198, 220, 25, 35, 25, MUTED, True)
        bullets(slide, ['Core 0.1.19.post2：实际 Workflow 图', 'WorkSwarm 0.2.7：人工暂停、重启恢复、定向复核', '两个 Core 环境隔离；模型调用为 0'], 60, 335, 835, 17)
        note(slide, '未部署 WorkSwarm Web，不宣称已接入长期记忆、Agent Studio 或官方检索。')

        slide = page('从原稿到修复：只关闭材料真正支持关闭的问题', '同一工单保留两版证据；口头解释不等于解决。')
        picture(slide, shots / '03-修订.png', 39, 127, 610, 350)
        picture(slide, shots / '02-证据.png', 664, 127, 254, 350)
        note(slide, '真实源稿场景中，AuditProbe 91.4 与 92.4 的冲突在修复副本提交后关闭；其他待核实事项保留。')

        slide = page('真实工程 + 独立冻结协议：报告分母，也报告失败', '原版只称未修改对照；缺陷/修复来自明确标注的合成探针副本。')
        table(slide, ['指标', '开发组（v2）', '冻结组（v1，保留）'], [
            ('导入 / 定位 / 探针检出', '4 / 4', '4 / 4'),
            ('修复关闭 / 重复一致', '4 / 4', '4 / 4'),
            ('模型调用', '0', '0'),
            ('原版已确认工单', '0', '1（疑似规则误报，已复核）'),
        ], [360, 190, 330], y=147, height=190)
        bullets(slide, ['首次开发组仅 3/4：MARG 触发旧 100000 字符限制', '工程预算调整后复测为 4/4；v2 单元格来源覆盖率 ' + f"{dev['metrics']['cell_source_coverage_rate']:.2%}", '冻结组保留 v1 结果，未重测；不为指标调参或改写历史记录'], 58, 350, 840, 15, gap=48, height=38)
        note(slide, '自然缺陷检出率、真实作者收益和独立专家质量评价仍无证据。')

        slide = page('冻结组的一处原稿工单，被如实保留为疑似误报', 'CASIMIR / lrec-coling2024-example.tex:368。')
        text(slide, '3,733', 72, 143, 240, 78, 48, MARK, True)
        text(slide, '10% large test', 76, 225, 235, 35, 19, INK)
        text(slide, '1,062', 370, 143, 240, 78, 48, MARK, True)
        text(slide, '3% small test', 375, 225, 235, 35, 19, INK)
        text(slide, '≠', 649, 155, 80, 70, 45, MUTED, True)
        text(slide, '不是同一划分的两个样本量', 714, 169, 190, 75, 20, INK, True)
        bullets(slide, ['当前规则遗漏 large / small 规模修饰', '工程复核不把它表述成原论文错误', '后续修复需要新的独立语料，不能改写本轮冻结结果'], 60, 323, 830, 18)
        note(slide, '这条限制同时进入技术文档和 Skill 使用边界。')

        slide = page('把核心能力沉淀为可独立调用的 Skill / MCP', '资产复用同一内核，不复制算法，不需要桌面 UI 或模型凭据。')
        bullets(slide, ['根级 SKILL.md + PNG 图标 + Apache-2.0 许可', '最小合成示例 + 真实 QASPER 工程 + 独立验证脚本', 'CLI：缺陷退出 1 → 修复关闭 1 → 审计校验通过', 'FastMCP 与桌面 MCP：非法输入后存活，结果逐字段一致'], 57, 137, 850, 18)
        box(slide, 55, 410, 850, 48, 'EFE8DD')
        text(slide, '尚未发布 Agentic Hub；未提交上游 issue / PR。', 73, 423, 815, 30, 18, ACCENT, True)
        note(slide, '官方 develop 当前未复现旧 retrieval 导入问题，因此不制造社区贡献链接。')

        slide = page('最终 Windows 成品接受持续活动验收', '不是把窗口静置 30 分钟；两名隔离评委配置轮流执行真实操作。')
        text(slide, f"{soak['elapsed_seconds'] / 60:.1f} 分钟", 55, 142, 350, 80, 45, ACCENT, True)
        text(slide, f"{soak['cycles']} 轮", 415, 142, 200, 80, 45, ACCENT, True)
        text(slide, f"{len(soak['errors'])} 个失败", 645, 142, 250, 80, 45, ACCENT, True)
        bullets(slide, ['导入、核查、修订、报告、审计和真实源稿 CLI 循环执行', '实际启动最终 EXE，并记录启动器存活；有效内存采样 ' + str(memory_samples) + ' 次', f"视频：{recording['dimensions'][0]}×{recording['dimensions'][1]}，{recording['seconds']:.1f} 秒，完整解码"], 58, 282, 840, 18)
        text(slide, '回归验证  /  后端 767  ·  工具 116  ·  浏览器九组 177  ·  浏览器错误 0', 58, 468, 840, 22, 13, MUTED)
        note(slide, '机器可读证据：evidence/click-stability/after/soak-30min-final.json 与最终根目录演示视频。')

        slide = page('评委可以从桌面、Web、CLI 或独立 Agent 开始', '正式材料包只含规定材料；源代码通过个人公开仓库提供。')
        table(slide, ['入口', '核心体验'], [
            ('Windows 桌面', '真实源稿 → 证据 → 修订 → 恢复 → 报告'),
            ('本地 Web / CLI', '同一内核、审计校验、CI 退出码'),
            ('Skill / MCP', '独立目录真实调用，无桌面或模型凭据'),
        ], [230, 650], y=145, height=145)
        bullets(slide, ['Python 3.11–3.13；应用与 WorkSwarm 双环境隔离', '示例数据、许可、已知限制和故障处理随部署文档提供', '个人仓库地址在正式打包前必须实际可访问'], 55, 330, 845, 17)
        note(slide, '不把项目源码 ZIP 夹带进官方作品包，不以本地路径冒充在线体验。')

        slide = page('边界写进产品、报告和生态资产', '当前能力的诚实范围。')
        bullets(slide, ['不支持扫描 OCR、通用 PDF 表格理解或复杂统计推断', '模型候选与确定性工单分开；同源多角色不等于独立专家', '哈希是包内一致性，不是外部签名或可信时间戳', '没有真实作者收益、独立专家效果或获奖保证'], 57, 138, 850, 18)
        note(slide, '这些限制不隐藏在附录，而是评委体验与 Skill 调用时都能看到。')

        slide = page('论衡：让每一条修改建议都能回到证据', '不爱吃冻梨队 · 科研方向')
        text(slide, '真实源稿', 70, 165, 230, 50, 29, ACCENT, True)
        text(slide, '确定核查', 365, 165, 230, 50, 29, ACCENT, True)
        text(slide, '作者在环', 660, 165, 230, 50, 29, ACCENT, True)
        text(slide, '可定位', 70, 231, 230, 37, 20, INK)
        text(slide, '可恢复', 365, 231, 230, 37, 20, INK)
        text(slide, '可复用', 660, 231, 230, 37, 20, INK)
        text(slide, '感谢评审，欢迎提问。', 55, 371, 850, 50, 28, INK, True)
        note(slide, '源码由 AI 辅助开发，团队对源码、实验口径和全部表述负责。')

        doc.SaveAs(str(out / 'defense.pptx'), 24)
        doc.SaveAs(str(out / 'defense.pdf'), 32)
        rendered = shots / 'final-slides'
        rendered.mkdir(parents=True, exist_ok=True)
        for old in rendered.glob('slide-*.png'):
            old.unlink()
        slide_count = doc.Slides.Count
        for index, current in enumerate(doc.Slides, 1):
            current.Export(str(rendered / f'slide-{index:02d}.png'), 'PNG', 960, 540)
    finally:
        if doc is not None:
            doc.Close()
        ppt.Quit()

    if slide_count != 12:
        raise ValueError('答辩页数不是 12。')
    thumbs = []
    for index in range(slide_count):
        with Image.open(rendered / f'slide-{index + 1:02d}.png') as source:
            image = source.convert('RGB')
            image.thumbnail((440, 250))
            thumbs.append(image)
    board = Image.new('RGB', (1320, 1080), '#e9e6e0')
    draw = ImageDraw.Draw(board)
    for index, image in enumerate(thumbs):
        x, y = (index % 3) * 440, (index // 3) * 270
        board.paste(image, (x, y))
        draw.text((x + 8, y + 250), f'{index + 1} / 12', fill='black')
    board.save(shots / 'final-ppt-review.jpg')
    print(out / 'defense.pptx')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=ROOT / '.local/final-release')
    args = parser.parse_args()
    build(args.base.resolve())
