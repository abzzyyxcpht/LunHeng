"""A real openJiuwen graph wraps the real model call and output evidence gate."""
import json
from prototype.engine import digest


async def run_semantic(doc, checks=None, client=None, quality_client=None):
    import asyncio
    from openjiuwen.core.workflow import Workflow, WorkflowCard, WorkflowComponent, Start, End, create_workflow_session
    from prototype.privacy_logging import configure_private_sdk_logging
    configure_private_sdk_logging()
    from prototype.semantic_review import review_semantics
    from prototype.computed_facts import compute_facts
    from prototype.quality_review import apply_quality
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

    class SemanticComponent(WorkflowComponent):
        async def invoke(self, inputs, session, context):
            if errors:
                return {'result': json.dumps({'error': 'computed-facts-failed'})}
            try:
                result = await asyncio.to_thread(review_semantics, json.loads(inputs['document']),
                    json.loads(inputs['checks']), client, json.loads(inputs['facts']))
            except Exception as exc:
                errors.append(exc)
                return {'result': json.dumps({'error': 'model-review-failed'})}
            trace.append({'component': 'semantic_reviewer', 'output_hash': digest(result)})
            return {'result': json.dumps(result, ensure_ascii=False)}

    class NecessityComponent(WorkflowComponent):
        async def invoke(self, inputs, session, context):
            if errors:
                return {'result': inputs['result']}
            result = await asyncio.to_thread(apply_quality, json.loads(inputs['result']),
                json.loads(inputs['document']), json.loads(inputs['checks']),
                quality_client if quality_client is not None else client)
            trace.append({'component': 'necessity_reviewer', 'output_hash': digest(result),
                          'status': result['quality']['status']})
            return {'result': json.dumps(result, ensure_ascii=False)}

    flow = Workflow(WorkflowCard(id='lunheng_semantic', version='4.0', name='论衡计算事实、原文约束与必要性复核'))
    flow.set_start_comp('start', Start(), inputs_schema={'document': '${document}', 'checks': '${checks}'})
    flow.add_workflow_comp('facts', FactsComponent(), inputs_schema={'document': '${start.document}'})
    flow.add_workflow_comp('semantic', SemanticComponent(), inputs_schema={
        'document': '${start.document}', 'checks': '${start.checks}', 'facts': '${facts.facts}'})
    flow.add_workflow_comp('necessity', NecessityComponent(), inputs_schema={
        'result': '${semantic.result}', 'document': '${start.document}', 'checks': '${start.checks}'})
    flow.set_end_comp('end', End(), inputs_schema={'result': '${necessity.result}'})
    flow.add_connection('start', 'facts')
    flow.add_connection('facts', 'semantic')
    flow.add_connection('semantic', 'necessity')
    flow.add_connection('necessity', 'end')
    response = await flow.invoke({'document': json.dumps(doc, ensure_ascii=False), 'checks': json.dumps(checks, ensure_ascii=False)}, create_workflow_session())
    if errors:
        raise errors[0]
    payload = response.result
    if 'output' in payload:
        payload = payload['output']
    result = json.loads(payload['result'])
    result['orchestration'] = {'engine': 'openjiuwen-workflow', 'trace': trace}
    return result
