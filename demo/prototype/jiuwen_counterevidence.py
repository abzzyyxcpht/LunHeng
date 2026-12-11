"""Actual openJiuwen retrieval -> bounded adjudication graph."""
import json
from prototype.engine import digest


async def run_counterevidence(session, full_source, client=None):
    import asyncio
    from openjiuwen.core.workflow import Workflow, WorkflowCard, WorkflowComponent, Start, End, create_workflow_session
    from prototype.privacy_logging import configure_private_sdk_logging
    from prototype.counterevidence import build_counterevidence_pack, adjudicate_counterevidence_pack
    configure_private_sdk_logging()
    trace, errors = [], []

    class RetrievalComponent(WorkflowComponent):
        async def invoke(self, inputs, workflow_session, context):
            try:
                pack = await asyncio.to_thread(build_counterevidence_pack,
                    json.loads(inputs['session']), json.loads(inputs['full_source']))
                trace.append({'component': 'counterevidence_retrieval', 'output_hash': digest(pack)})
                return {'pack': json.dumps(pack, ensure_ascii=False)}
            except Exception as exc:
                errors.append(exc)
                return {'pack': '{}'}

    class AdjudicationComponent(WorkflowComponent):
        async def invoke(self, inputs, workflow_session, context):
            if errors:
                return {'result': '{}'}
            try:
                result = await asyncio.to_thread(adjudicate_counterevidence_pack, json.loads(inputs['pack']), client)
                trace.append({'component': 'counterevidence_adjudication', 'output_hash': digest(result), 'status': result['status']})
                return {'result': json.dumps(result, ensure_ascii=False)}
            except Exception as exc:
                errors.append(exc)
                return {'result': '{}'}

    flow = Workflow(WorkflowCard(id='lunheng_counterevidence', version='5.0', name='论衡范围外反证检索与复核'))
    flow.set_start_comp('start', Start(), inputs_schema={'session': '${session}', 'full_source': '${full_source}'})
    flow.add_workflow_comp('retrieval', RetrievalComponent(), inputs_schema={'session': '${start.session}', 'full_source': '${start.full_source}'})
    flow.add_workflow_comp('adjudication', AdjudicationComponent(), inputs_schema={'pack': '${retrieval.pack}'})
    flow.set_end_comp('end', End(), inputs_schema={'result': '${adjudication.result}'})
    flow.add_connection('start', 'retrieval')
    flow.add_connection('retrieval', 'adjudication')
    flow.add_connection('adjudication', 'end')
    response = await flow.invoke({'session': json.dumps(session, ensure_ascii=False),
                                  'full_source': json.dumps(full_source, ensure_ascii=False)}, create_workflow_session())
    if errors:
        raise errors[0]
    payload = response.result
    if 'output' in payload:
        payload = payload['output']
    result = json.loads(payload['result'])
    result['orchestration'] = {'engine': 'openjiuwen-workflow', 'trace': trace}
    return result
