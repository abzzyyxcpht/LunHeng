"""Local author workflow HTTP helpers; actual orchestration lives in WorkSwarm."""
from threading import Lock
from prototype.engine import digest,validate_input
from prototype.provenance import validate_provenance

class WorkflowService:
    def __init__(self,storage_root,runner=None):
        if runner is None:
            from prototype.jiuwen_swarm import WorkSwarmRunner
            runner=WorkSwarmRunner(storage_root=storage_root)
        self.runner=runner
        self.lock=Lock()
        self.active=set()

    def submit(self,jobs,operation,data):
        if not isinstance(data,dict):raise ValueError('任务输入必须为对象')
        if operation=='start':
            if set(data)-{'input','provenance'} or 'input' not in data:raise ValueError('请提供当前稿件与来源')
            validate_input(data['input']);validate_provenance(data['input'],data.get('provenance'))
            key='start:'+digest(data)
            function=lambda:self.runner.start(data['input'],provenance=data.get('provenance'))
        elif operation=='respond':
            if set(data)-{'run_id','correlation_id','response','input','provenance'} or not {'run_id','correlation_id','response'}.issubset(data):raise ValueError('作者回应字段不完整')
            if not isinstance(data['response'],str) or not 1<=len(data['response'].strip())<=10000:raise ValueError('作者回应须为1至10000字')
            if 'input' in data:
                validate_input(data['input']);validate_provenance(data['input'],data.get('provenance'))
            prior=self.runner.get(data['run_id'])
            if prior['status']!='awaiting_author' or prior.get('pending',{}).get('correlation_id')!=data['correlation_id']:
                raise ValueError('此任务当前不等待该轮回应，请刷新状态')
            key='respond:'+data['run_id']
            function=lambda:self.runner.resume(data['run_id'],data['correlation_id'],data['response'],document=data.get('input'),provenance=data.get('provenance'))
        else:raise ValueError('未知任务操作')
        with self.lock:
            if key in self.active:raise ValueError('同一操作正在执行，请等待当前任务完成')
            self.active.add(key)
        def execute():
            try:return function()
            finally:
                with self.lock:self.active.discard(key)
        try:return jobs.submit(execute)
        except Exception:
            with self.lock:self.active.discard(key)
            raise
