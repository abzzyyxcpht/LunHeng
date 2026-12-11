"""A real openJiuwen graph runs the four-role expert panel and binds its facts.

The graph is ``facts -> panel -> end``. The facts node recomputes the
deterministic fact bundle and the panel node re-checks that the panel used the
same bundle, so a divergent calculation is caught inside the workflow instead
of being reported as a reviewed opinion.
"""
import json

from prototype.engine import digest


async def run_expert_panel_workflow(doc, client=None, cross_client=None):
    """Run the expert panel inside a real openJiuwen workflow graph.

    ``client`` and ``cross_client`` are the same injectable callables the
    direct path accepts, so the graph can be exercised offline. The returned
    envelope carries the same ``orchestration`` record the semantic layer uses.
    """
    import asyncio
    from openjiuwen.core.workflow import Workflow, WorkflowCard, WorkflowComponent, Start, End, create_workflow_session
    from prototype.privacy_logging import configure_private_sdk_logging
    configure_private_sdk_logging()
    from prototype.computed_facts import compute_facts
    from prototype.expert_panel import run_expert_panel
    trace = []
    errors = []

    class FactsComponent(WorkflowComponent):
        async def invoke(self, inputs, session, context):
            try:
                facts = await asyncio.to_thread(compute_facts, json.loads(inputs['document']))
            except Exception as exc:
                errors.append(exc)
                return {'facts': '{}'}
            trace.append({'component': 'computed_facts', 'output_hash': digest(facts),
                          'facts_hash': facts['facts_hash']})
            return {'facts': json.dumps(facts, ensure_ascii=False)}

    class PanelComponent(WorkflowComponent):
        async def invoke(self, inputs, session, context):
            if errors:
                return {'result': json.dumps({'error': 'computed-facts-failed'})}
            try:
                result = await asyncio.to_thread(run_expert_panel, json.loads(inputs['document']),
                                                 client, cross_client)
            except Exception as exc:
                errors.append(exc)
                return {'result': json.dumps({'error': 'expert-panel-failed'})}
            expected = json.loads(inputs['facts']).get('facts_hash')
            if expected and result.get('facts_hash') != expected:
                errors.append(ValueError('expert-panel facts mismatch'))
                return {'result': json.dumps({'error': 'expert-panel-facts-mismatch'})}
            trace.append({'component': 'expert_panel', 'output_hash': digest(result),
                          'status': result['status']})
            return {'result': json.dumps(result, ensure_ascii=False)}

    flow = Workflow(WorkflowCard(id='lunheng_expert_panel', version='1.0',
                                 name='论衡计算事实与多角色专家评审团'))
    flow.set_start_comp('start', Start(), inputs_schema={'document': '${document}'})
    flow.add_workflow_comp('facts', FactsComponent(), inputs_schema={'document': '${start.document}'})
    flow.add_workflow_comp('panel', PanelComponent(), inputs_schema={
        'document': '${start.document}', 'facts': '${facts.facts}'})
    flow.set_end_comp('end', End(), inputs_schema={'result': '${panel.result}'})
    flow.add_connection('start', 'facts')
    flow.add_connection('facts', 'panel')
    flow.add_connection('panel', 'end')
    response = await flow.invoke({'document': json.dumps(doc, ensure_ascii=False)},
                                 create_workflow_session())
    if errors:
        raise errors[0]
    payload = response.result
    if 'output' in payload:
        payload = payload['output']
    result = json.loads(payload['result'])
    result['orchestration'] = {'engine': 'openjiuwen-workflow', 'trace': trace}
    return result
