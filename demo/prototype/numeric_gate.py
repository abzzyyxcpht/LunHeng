"""Conservative checks for explicit equations and proposed accuracy replacements.

This is deliberately narrow: prose arithmetic and all other model judgments
still require human review. A reproduced provider error motivated this gate.
"""
import re

NUMBER = r'(?:\d+(?:\.\d+)?|\.\d+)'
EQUATION = re.compile(rf'({NUMBER})\s*[/÷]\s*({NUMBER})\s*[=＝]\s*({NUMBER})\s*(%|％)?')
CORRECTION = re.compile(rf'(?:更正为|修正为|改为|调整为|修改为)\s*({NUMBER})\s*[%％]')


def _rounding_tolerance(number_text):
    decimals=len(number_text.split('.',1)[1]) if '.' in number_text else 0
    return .5 * 10 ** (-decimals) + 1e-9


def check_numeric_candidate(candidate, doc):
    reason = candidate['reason']
    action = candidate['suggested_action']
    accuracy_context = bool(re.search(r'准确率|accuracy', candidate['title'] + reason + action, re.I))
    rows = doc.get('experiment', {}).get('test_rows', [])
    valid_rows = isinstance(rows, list) and rows and all(isinstance(row, dict) and all(type(row.get(key)) is int and row[key] in (0,1) for key in ('y_true','y_pred')) for row in rows)
    correct = sum(row['y_true'] == row['y_pred'] for row in rows) if valid_rows else None
    for sentence in re.split(r'[。\n;；]', reason + '\n' + action):
        # Do not mistake an explicitly criticized equation for an endorsement.
        if re.search(r'错误|不成立|不是|并非|wrong|incorrect', sentence, re.I):
            continue
        for match in EQUATION.finditer(sentence):
            numerator, denominator, value = map(float, match.group(1, 2, 3))
            if denominator == 0 or abs(numerator / denominator * (100 if match.group(4) else 1) - value) > _rounding_tolerance(match.group(3)):
                return '模型候选包含不成立的除法算式，已阻断；请以可复算记录为准。'
            if valid_rows and accuracy_context and denominator == len(rows) and numerator != correct:
                return '模型候选的正确样本数与逐行复算不一致，已阻断。'
    if valid_rows and accuracy_context:
        actual = correct / len(rows) * 100
        for match in CORRECTION.finditer(action):
            if abs(float(match.group(1)) - actual) > _rounding_tolerance(match.group(1)):
                return '模型建议更正的准确率与逐行复算值不一致，已阻断。'
    return None
