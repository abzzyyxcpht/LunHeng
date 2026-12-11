"""Real openJiuwen Workflow graph. Nodes run reproducible evidence checks.

No LLM is impersonated: custom WorkflowComponent classes execute the audit.
The optional SDK is imported only when this adapter is explicitly requested.
"""
import copy
import json

from openjiuwen.core.workflow import Workflow, WorkflowCard, WorkflowComponent, Start, End, create_workflow_session
from prototype.privacy_logging import configure_private_sdk_logging

configure_private_sdk_logging()
from prototype.engine import (ROLE_NAMES, audit_role, assemble_review, rebuttal, validate_input,
                              verify_review, validate_rebuttal, digest, _role_input)


class EvidenceRoleComponent(WorkflowComponent):
    def __init__(self, role, trace, reuse=None):
        super().__init__()
        self.role, self.trace, self.reuse = role, trace, reuse

    async def invoke(self, inputs, session, context):
        if self.reuse is not None:
            output = copy.deepcopy(self.reuse)
            action = 'reuse-unchanged-evidence'
        else:
            output = audit_role(self.role, json.loads(inputs['document_json']))
            action = 'execute-evidence-check'
        self.trace.append({'component': self.role, 'action': action, 'output_hash': digest(output)})
        # SDK state paths interpret dots in dict keys. JSON preserves literal IDs.
        return {'result_json': json.dumps(output, ensure_ascii=False)}


class EvidenceChairComponent(WorkflowComponent):
    def __init__(self, trace, previous=None, response=''):
        super().__init__()
        self.trace, self.previous, self.response = trace, previous, response

    async def invoke(self, inputs, session, context):
        roles = [json.loads(inputs[role]) for role in ROLE_NAMES]
        document = json.loads(inputs['document_json'])
        if self.previous is None:
            result = assemble_review(document, roles, 'openjiuwen-workflow')
        else:
            result = rebuttal(self.previous, document, self.response, _roles=roles, _mode='openjiuwen-workflow')
        self.trace.append({'component': 'chair', 'action': 'merge-structured-evidence', 'output_hash': result['integrity']['result_hash']})
        return {'review_json': json.dumps(result, ensure_ascii=False)}


async def _execute(doc, previous=None, response='', trace=None):
    validate_input(doc)
    if previous is not None and not verify_review(previous):
        raise ValueError('历史审计包完整性校验失败')
    trace = [] if trace is None else trace
    flow = Workflow(WorkflowCard(id='lunheng_evidence_audit', version='1.0', name='论衡投稿前证据审计'))
    flow.set_start_comp('start', Start(), inputs_schema={'document_json': '${document_json}'})
    previous_roles = {r['id']: r for r in previous['roles']} if previous else {}
    for role in ROLE_NAMES:
        # A review sealed before a role existed cannot supply it, so that role is computed.
        reuse = None
        if previous and role in previous_roles and digest(_role_input(role, doc)) == digest(_role_input(role, previous['input_snapshot'])):
            reuse = previous_roles[role]
        flow.add_workflow_comp(role, EvidenceRoleComponent(role, trace, reuse), inputs_schema={'document_json': '${start.document_json}'})
        flow.add_connection('start', role)
    chair_inputs = {'document_json': '${start.document_json}'}
    chair_inputs.update({role: '${' + role + '.result_json}' for role in ROLE_NAMES})
    flow.add_workflow_comp('chair', EvidenceChairComponent(trace, previous, response), wait_for_all=True, inputs_schema=chair_inputs)
    for role in ROLE_NAMES:
        flow.add_connection(role, 'chair')
    flow.set_end_comp('end', End(), inputs_schema={'review_json': '${chair.review_json}'})
    flow.add_connection('chair', 'end')
    output = await flow.invoke({'document_json': json.dumps(doc, ensure_ascii=False)}, create_workflow_session())
    payload = output.result
    if 'output' in payload:
        payload = payload['output']
    result = json.loads(payload['review_json'])
    if not verify_review(result):
        raise RuntimeError('SDK 工作流输出完整性校验失败')
    return result


async def run_review(doc, *, trace=None):
    return await _execute(doc, trace=trace)


async def run_rebuttal(previous, doc=None, response='', *, trace=None):
    validate_rebuttal(previous, response)
    return await _execute(copy.deepcopy(previous['input_snapshot'] if doc is None else doc), previous, response, trace)
