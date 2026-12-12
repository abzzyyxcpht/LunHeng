"""Small bounded job runner for explicit model calls; errors never include requests."""
import copy
import json
from contextvars import copy_context
from pathlib import Path
import threading
import time
import uuid


class JobManager:
    def __init__(self, capacity=2, state_path=None):
        self.capacity = capacity
        self.jobs = {}
        self.lock = threading.Lock()
        self.state_path = Path(state_path) if state_path is not None else None
        self.persistence_failed = False
        if self.state_path is not None:
            self._restore_interrupted()

    def _restore_interrupted(self):
        try:
            data = json.loads(self.state_path.read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            return
        records = data.get('jobs') if isinstance(data, dict) else []
        if not isinstance(records, list):
            return
        for item in records:
            if not isinstance(item, dict) or item.get('state') not in ('queued', 'running'):
                continue
            job_id = item.get('job_id')
            if not isinstance(job_id, str) or not job_id:
                continue
            self.jobs[job_id] = {'job_id': job_id, 'state': 'interrupted',
                                 'created_at': item.get('created_at'),
                                 'error': '本地服务已重启，本次模型任务已中断；请重新发起。未生成成功结果。',
                                 'error_code': 'interrupted'}

    def _persist_locked(self):
        if self.state_path is None:
            return
        records = []
        for item in self.jobs.values():
            records.append({key: value for key, value in item.items()
                            if key in ('job_id', 'state', 'created_at', 'error', 'error_code')})
        temporary = self.state_path.with_suffix(self.state_path.suffix + '.tmp')
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps({'schema': 'lunheng.jobs.v1', 'jobs': records},
                                            ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.state_path)
        except OSError:
            self.persistence_failed = True
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def submit(self, function, *args):
        with self.lock:
            active = sum(j['state'] in ('queued', 'running') for j in self.jobs.values())
            if active >= self.capacity:
                raise ValueError('已有模型任务在运行，请等待完成后再发起')
            if len(self.jobs) >= 32:
                finished = [k for k, v in self.jobs.items() if v['state'] in ('completed', 'failed')]
                for key in finished[:16]:
                    del self.jobs[key]
            job_id = uuid.uuid4().hex
            self.jobs[job_id] = {'job_id': job_id, 'state': 'queued', 'created_at': time.time()}
            self._persist_locked()
        def run():
            with self.lock:
                self.jobs[job_id]['state'] = 'running'
                self._persist_locked()
            try:
                result = function(*args)
                with self.lock:
                    self.jobs[job_id].update(state='completed', result=result)
                    self._persist_locked()
            except Exception as exc:
                code = getattr(exc, 'code', 'review_failed')
                safe = {'not_configured': '模型未配置，请运行本机配置脚本。',
                        'authentication_failed': '模型鉴权失败，请检查本机凭据。',
                        'timeout': '模型服务超时，未生成成功报告。',
                        'rate_limited': '模型服务限流，请稍后重试。',
                        'credential_error': '本机加密凭据无法读取，请重新运行配置脚本。',
                        'output_truncated': '模型达到输出预算，未采纳不完整的审查结果。',
                        'invalid_claim_output': '模型没有返回符合格式的数值主张，本次抽取未保存。',
                        'input_limit': '输入材料超过本轮模型审查上限，请缩小材料范围。'}.get(code, '模型审查未完成，请检查服务配置或材料格式。')
                with self.lock:
                    usage = getattr(exc, 'usage', {})
                    allowed = ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')
                    usage = {k: v for k, v in usage.items() if k in allowed and type(v) is int and v >= 0} if isinstance(usage, dict) else {}
                    elapsed = getattr(exc, 'elapsed_ms', None)
                    self.jobs[job_id].update(state='failed', error=safe, error_code=code,
                                            usage=usage, elapsed_ms=elapsed if type(elapsed) is int and elapsed >= 0 else None)
                    self._persist_locked()
        context = copy_context()
        threading.Thread(target=context.run, args=(run,), daemon=True, name='lunheng-model-job').start()
        return {'job_id': job_id, 'state': 'queued'}

    def get(self, job_id):
        with self.lock:
            item = self.jobs.get(job_id)
            if item and self.persistence_failed:
                item = {**item, 'recovery': 'unavailable'}
            return copy.deepcopy(item) if item else None
