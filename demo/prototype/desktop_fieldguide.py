"""Short, offline working references for the manuscript and agent workflows."""
from html import unescape
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen


GUIDES = {
    '数字与表格': (
        '先在工单中记下方法、划分、指标和单位，再切换两个证据位置。XNet Word 稿例的摘要是 92.4%，表 1 的 XNet 行是 91.4%。\n'
        '找到原实验记录，判断应该改哪一处。更正摘要后提交修订稿，核查该工单是否关闭，另三项材料缺口是否仍保留。\n'
        '若数值来自不同测试集或不同模型，在正文和表头写清比较范围。不要为了关闭工单而把两个本来不同的数改成相同。'),
    '划分与复算': (
        '把预测 CSV 和稿件放在同一次初审中。先核对 train/test 样本标识，再用测试集真实标签和预测标签复算准确率。\n'
        '缺少逐行记录时，保留待核实。发现样本交叉时，检查身份或主体是否重叠，重新设计划分并执行实验，再提交新的测试记录。\n'
        '保留修改前后的分母、样本清单和报告精度。重新计算产生的新结果应和旧版本一起留在审计历史中。'),
    '主张与引文': (
        '选定一句待核查的结论，分别写下研究对象、实验条件和作者主张的适用范围。把它与方法段、结果段逐处对照。\n'
        '使用 /检索 或文献数据库找到题名和 DOI，再查原论文的方法、结果及局限。书目登记只能帮助识别文献，引用关系需要读原文。\n'
        '记录足以反驳当前解释的证据。遇到作者自己尚未验证的场景，可缩小结论或将其列为待验证问题。'),
    '作者回应': (
        '按原工单逐项写回应，说明改了哪一版的哪一段、表格或实验记录。只提交解释时，规则能复算的矛盾仍会保留。\n'
        '在「作者任务」发起真实 SwarmFlow，等任务进入等待作者状态，关闭再打开即可从任务列表恢复。提交更正后的材料和回应。\n'
        '最终核对已解决、仍待核实和新增问题。导出双版本审计 JSON，并给合作者一份 HTML 或 Markdown 作者报告。'),
    '角色协作': (
        '从设置添加或编辑子智能体的名称与职责。角色可分别负责统计复算、论证边界和作者回应。用 /协作 加入明确问题。\n'
        '发送前逐条查看将发给模型的内容。每个角色独立作答，建议中应标明对应证据、仍缺什么以及下一步如何核实。\n'
        '把分歧带回工单核对，工单状态仍由稿件、实验记录和可复算规则决定。'),
}
ROLES = [
    {'name':'统计复核员', 'value':'检查分母、实验单位、独立划分、报告精度与不确定性。逐项区分可复算的数值与仍需数据的问题。'},
    {'name':'反证读者', 'value':'逐条核对主张的适用范围，为每项判断给出原文依据和可能推翻判断的材料。'},
    {'name':'作者编辑', 'value':'为每张工单给出作者可执行的修订方案，保留真实数据、方向和限制，提出可核验的验收条件。'},
]


def search_literature(query):
    query = query.strip()
    if not query or len(query) > 256:
        raise ValueError('请输入 1 至 256 字的题名、关键词或 DOI。')
    params = urlencode({'query.bibliographic':query, 'rows':5, 'select':'title,author,published,DOI'})
    request = Request('https://api.crossref.org/works?' + params, headers={
        'Accept':'application/json', 'User-Agent':'LunHeng-Desktop/1.0 (bibliographic search)'})
    with urlopen(request,timeout=12) as response:
        data=json.load(response)
    rows=[]
    for item in data['message']['items']:
        title=(item.get('title') or [''])[0]
        doi=item.get('DOI')
        if not title or not doi:
            continue
        dates=item.get('published',{}).get('date-parts') or [[]]
        year=str(dates[0][0]) if dates and dates[0] else '年份未登记'
        authors=[a.get('family') or a.get('name') for a in item.get('author',[])[:3]]
        who='、'.join(a for a in authors if a)
        rows.append(f"{len(rows)+1}. {unescape(title)}\n{year}　{who}\nhttps://doi.org/{doi}")
    return ('Crossref 书目检索 · '+query+'\n\n'+'\n\n'.join(rows) if rows else 'Crossref 未返回可展示的题名和 DOI。')

