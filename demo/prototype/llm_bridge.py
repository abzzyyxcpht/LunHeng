# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Multi-protocol LLM bridge built directly on openjiuwen.core.foundation.llm.

Supports OpenAI-compatible endpoints (Huawei Cloud ModelArts MaaS, DeepSeek,
DashScope/Qwen, OpenCode Zen, SiliconFlow, OpenRouter, custom HTTPS gateways)
and Anthropic-compatible endpoints (MiniMax, Claude) with zero retries, strict
URL validation, DPAPI/env credential isolation, and mandatory secret redaction.
"""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit
import uuid

from .key_store import KeyStoreError, get_api_key, key_is_configured, key_mask_hint

CONFIG_PATH = Path(__file__).resolve().parent.parent / 'config' / 'model.json'
LOCAL_CONFIG_PATH = Path(__file__).resolve().parent.parent / '.local' / 'model_config.json'
request_config_path = ContextVar('lunheng_request_model_config_path', default=None)

SUPPORTED_PROTOCOLS = ('openai', 'anthropic')
DEFAULT_CONFIG = {
    'provider': 'MiniMax',
    'protocol': 'anthropic',
    'base_url': 'https://api.minimaxi.com/anthropic',
    'model': 'MiniMax-M3.1-Flash-Preview',
    'max_tokens': 8192,
    'effort': 'medium',
    'timeout_seconds': 120,
}

MODEL_PRESETS = (
    {
        'id': 'deepseek-zen',
        'label': 'DeepSeek V4.1 Flash（OpenAI 兼容）',
        'provider': 'OpenAI-Compatible',
        'protocol': 'openai',
        'base_url': 'https://opencode.ai/zen/go/v1',
        'model': 'deepseek-v4.1-flash',
        'note': '高速推理与工具调用，兼容 openJiuwen OpenAIModelClient',
    },
    {
        'id': 'modelarts-maas',
        'label': '华为云 ModelArts MaaS',
        'provider': 'ModelArts',
        'protocol': 'openai',
        'base_url': 'https://api.modelarts-maas.com/v1',
        'model': 'deepseek-v3',
        'note': '华为云官方模型服务，原生对应 openJiuwen ProviderType.ModelArts',
    },
    {
        'id': 'deepseek-official',
        'label': 'DeepSeek 官方 API',
        'provider': 'DeepSeek',
        'protocol': 'openai',
        'base_url': 'https://api.deepseek.com/v1',
        'model': 'deepseek-chat',
        'note': '原生对应 openJiuwen ProviderType.DeepSeek',
    },
    {
        'id': 'dashscope-qwen',
        'label': '通义千问 DashScope',
        'provider': 'DashScope',
        'protocol': 'openai',
        'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'model': 'qwen-plus',
        'note': '原生对应 openJiuwen ProviderType.DashScope',
    },
    {
        'id': 'minimax-anthropic',
        'label': 'MiniMax（Anthropic 协议）',
        'provider': 'MiniMax',
        'protocol': 'anthropic',
        'base_url': 'https://api.minimaxi.com/anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'note': '初赛兼容基线，原生对应 openJiuwen AnthropicModelClient',
    },
)

MAX_PROMPT_CHARS = 100_000
MAX_RESPONSE_CHARS = 60_000


class ModelError(RuntimeError):
    def __init__(self, code, message, *, usage=None, elapsed_ms=None, diagnostic=None):
        super().__init__(message)
        self.code = code
        self.usage = usage or {}
        self.elapsed_ms = elapsed_ms
        # Numeric status only; never expose raw exception text, response body,
        # request headers, URLs or a provider credential through diagnostics.
        self.diagnostic = diagnostic or {}


def _load_file_config(local_path: Path | None = None) -> dict:
    override = local_path if local_path is not None else request_config_path.get() or LOCAL_CONFIG_PATH
    try:
        if override and override.is_file():
            return json.loads(override.read_text(encoding='utf-8-sig'))
        if CONFIG_PATH.is_file():
            return json.loads(CONFIG_PATH.read_text(encoding='utf-8-sig'))
        return {}
    except (ValueError, OSError):
        raise ModelError('invalid_config', '模型公开配置无法读取。') from None


def normalize_model_config(config: dict | None = None, *, local_path: Path | None = None) -> dict:
    """Validate public model configuration without touching credentials."""
    supplied = _load_file_config(local_path) if config is None else config
    allowed = set(DEFAULT_CONFIG) | {'allow_localhost_http'}
    if not isinstance(supplied, dict) or set(supplied) - allowed:
        raise ModelError('invalid_config', '模型配置只能包含公开的受支持字段；密钥须单独配置。')
    result = {**DEFAULT_CONFIG, **supplied}
    protocol = str(result.get('protocol', '')).strip().lower()
    if protocol not in SUPPORTED_PROTOCOLS:
        raise ModelError('invalid_config', '仅支持 openai（OpenAI 兼容）或 anthropic 协议。')
    result['protocol'] = protocol
    provider = result.get('provider')
    if not isinstance(provider, str) or not provider.strip() or len(provider.strip()) > 64:
        raise ModelError('invalid_config', '模型服务商名称无效。')
    result['provider'] = provider.strip()
    if not isinstance(result['model'], str) or not result['model'].strip() or len(result['model']) > 128:
        raise ModelError('invalid_config', '模型名称无效。')
    result['model'] = result['model'].strip()
    if (type(result['max_tokens']) is not int or not 256 <= result['max_tokens'] <= 32768
            or result['effort'] not in ('low', 'medium', 'high', 'xhigh', 'max')
            or type(result['timeout_seconds']) not in (int, float)
            or not 1 <= result['timeout_seconds'] <= 180
            or type(result.get('allow_localhost_http', False)) is not bool):
        raise ModelError('invalid_config', '模型预算或超时配置无效。')
    base_url = result['base_url']
    try:
        if not isinstance(base_url, str) or any(c.isspace() or ord(c) < 32 for c in base_url) or '\\' in base_url:
            raise ValueError
        parsed = urlsplit(base_url)
        local_http = (parsed.scheme == 'http' and result.get('allow_localhost_http') is True
                      and parsed.hostname in ('localhost', '127.0.0.1', '::1'))
        if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or '?' in base_url or '#' in base_url
                or (parsed.scheme != 'https' and not local_http)):
            raise ValueError
        _ = parsed.port
    except (ValueError, TypeError):
        raise ModelError('invalid_config', '模型地址须为无用户凭据、查询串或片段的 HTTPS 地址。') from None
    result['base_url'] = base_url.rstrip('/')
    return result


def save_local_model_config(config: dict, *, local_path: Path | None = None) -> dict:
    """Persist public model settings into local override file (never repo defaults, never keys)."""
    normalized = normalize_model_config(config)
    public = {key: normalized[key] for key in DEFAULT_CONFIG}
    if normalized.get('allow_localhost_http'):
        public['allow_localhost_http'] = True
    target = LOCAL_CONFIG_PATH if local_path is None else local_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps(public, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return public


def resolve_openjiuwen_provider(provider: str, protocol: str):
    """Map public provider/protocol to a native openjiuwen ProviderType."""
    from openjiuwen.core.foundation.llm import ProviderType

    lookup = {
        'openai': ProviderType.OpenAI,
        'openai-compatible': ProviderType.OpenAI,
        'deepseek': ProviderType.DeepSeek,
        'modelarts': ProviderType.ModelArts,
        'dashscope': ProviderType.DashScope,
        'siliconflow': ProviderType.SiliconFlow,
        'openrouter': ProviderType.OpenRouter,
        'moonshot': ProviderType.Moonshot,
        'volcengine': ProviderType.VolcEngine,
        'zhipu': ProviderType.Zhipu,
        'qianfan': ProviderType.Qianfan,
        'minimax': ProviderType.MiniMax if protocol == 'anthropic' else ProviderType.OpenAI,
        'anthropic': ProviderType.Anthropic,
    }
    key = provider.strip().lower()
    if protocol == 'anthropic':
        return ProviderType.Anthropic if key not in ('minimax',) else ProviderType.Anthropic
    return lookup.get(key, ProviderType.OpenAI)


def resolve_effective_endpoint(base_url: str, protocol: str) -> tuple[str, dict[str, str]]:
    """Resolve provider-specific OpenAI-compatible path and required routing headers."""
    cleaned = str(base_url or '').rstrip('/')
    headers: dict[str, str] = {}
    parsed = urlsplit(cleaned)
    host = (parsed.hostname or '').lower()
    if protocol == 'openai' and (host == 'opencode.ai' or host.endswith('.opencode.ai')):
        if parsed.path.rstrip('/') == '/zen/go':
            cleaned = f'{cleaned}/v1'
        headers['x-opencode-session'] = f'lunheng-{uuid.uuid4().hex[:12]}'
    return cleaned, headers


def build_openjiuwen_model_configs(settings: dict, api_key: str, *, max_tokens: int | None = None):
    """Build native openjiuwen ModelClientConfig & ModelRequestConfig."""
    from openjiuwen.core.foundation.llm import LLMApiMode, ModelClientConfig, ModelRequestConfig
    from prototype.privacy_logging import configure_private_sdk_logging

    configure_private_sdk_logging()
    provider_enum = resolve_openjiuwen_provider(settings['provider'], settings['protocol'])
    api_mode = (LLMApiMode.AnthropicMessages
                if settings['protocol'] == 'anthropic'
                else LLMApiMode.ChatCompletions)
    api_base, custom_headers = resolve_effective_endpoint(settings['base_url'], settings['protocol'])
    client_cfg = ModelClientConfig(
        client_provider=provider_enum,
        api_key=api_key,
        api_base=api_base,
        timeout=float(settings['timeout_seconds']),
        max_retries=0,
        verify_ssl=not bool(settings.get('allow_localhost_http', False)),
        use_shared_llm_http_client=False,
        custom_headers=custom_headers,
        api_mode=api_mode,
    )
    req_cfg = ModelRequestConfig(
        model_name=settings['model'],
        max_tokens=int(max_tokens or settings['max_tokens']),
        temperature=0.2,
    )
    return client_cfg, req_cfg


def _run_coro(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Run inside a clean worker thread when invoked from an existing event loop.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _extract_usage(response) -> dict:
    usage = getattr(response, 'usage_metadata', None)
    if usage is None and isinstance(response, dict):
        usage = response.get('usage')
    if usage is None:
        return {}
    result = {}
    for key in ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'):
        value = usage.get(key) if isinstance(usage, dict) else getattr(usage, key, None)
        if type(value) is int and value >= 0:
            result[key] = value
    if not result:
        prompt_t = usage.get('prompt_tokens') if isinstance(usage, dict) else getattr(usage, 'prompt_tokens', None)
        comp_t = usage.get('completion_tokens') if isinstance(usage, dict) else getattr(usage, 'completion_tokens', None)
        if type(prompt_t) is int and prompt_t >= 0:
            result['input_tokens'] = prompt_t
        if type(comp_t) is int and comp_t >= 0:
            result['output_tokens'] = comp_t
    return result


def _normalize_stop_reason(raw) -> str:
    value = str(raw or '').strip().lower()
    if value in ('', 'stop', 'end_turn', 'completed'):
        return 'end_turn'
    if value in ('length', 'max_tokens'):
        return 'max_tokens'
    return value


def _classify_exception(exc: Exception, elapsed_ms: int) -> ModelError:
    text = f'{type(exc).__name__} {exc}'.lower()
    status = getattr(exc, 'status_code', None)
    if status is None and hasattr(exc, 'response'):
        status = getattr(exc.response, 'status_code', None)
    if isinstance(exc, TimeoutError) or 'timeout' in text or status == 408:
        code, message = 'timeout', '模型请求超时；未自动重试，请自行决定是否再次提交。'
    elif status == 402 or 'insufficient_balance' in text or 'insufficient balance' in text:
        code, message = 'insufficient_balance', '模型账户余额不足（HTTP 402），属外部账户余额阻塞而非协议错误；请充值或切换模型服务。'
    elif status in (401, 403) or 'auth' in text or 'unauthorized' in text:
        code, message = 'authentication_failed', '模型鉴权失败，请检查本地密钥及模型访问权限。'
    elif status == 429 or 'rate' in text:
        code, message = 'rate_limited', '模型服务限流；未自动重试。'
    else:
        code, message = 'request_failed', '模型请求失败；请检查服务地址、协议、账户权限与模型名称。'
    diagnostic = {'kind': code}
    if type(status) is int and 100 <= status <= 599:
        diagnostic['http_status'] = status
    return ModelError(code, message, elapsed_ms=elapsed_ms, diagnostic=diagnostic)


def invoke_via_openjiuwen(system: str, user: str, settings: dict, api_key: str, *, max_tokens: int | None = None) -> dict:
    """Execute one single-turn completion via openjiuwen.core.foundation.llm.Model."""
    from openjiuwen.core.foundation.llm import Model, SystemMessage, UserMessage

    client_cfg, req_cfg = build_openjiuwen_model_configs(settings, api_key, max_tokens=max_tokens)
    started = time.perf_counter()

    async def _call():
        model = Model(model_client_config=client_cfg, model_config=req_cfg)
        return await model.invoke([
            SystemMessage(content=system),
            UserMessage(content=user),
        ])

    try:
        response = _run_coro(_call())
    except ModelError:
        raise
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        raise _classify_exception(exc, elapsed_ms) from None

    elapsed_ms = round((time.perf_counter() - started) * 1000)
    usage = _extract_usage(response)
    raw_meta = getattr(response, 'response_metadata', None) or {}
    finish_reason = (raw_meta.get('finish_reason') or raw_meta.get('stop_reason')
                     or getattr(response, 'finish_reason', None) or 'end_turn')
    stop_reason = _normalize_stop_reason(finish_reason)
    if stop_reason == 'max_tokens':
        raise ModelError('output_truncated', '模型达到输出预算；未把截断结果作为完整审查。',
                         usage=usage, elapsed_ms=elapsed_ms)
    if stop_reason != 'end_turn':
        raise ModelError('incomplete_output', '模型未完成正常文本回答，结果未采纳。',
                         usage=usage, elapsed_ms=elapsed_ms)
    text = getattr(response, 'content', '')
    if not isinstance(text, str) or not text.strip():
        raise ModelError('empty_output', '模型没有返回可审查的最终文本。',
                         usage=usage, elapsed_ms=elapsed_ms)
    if len(text) > MAX_RESPONSE_CHARS:
        raise ModelError('output_limit', '模型最终文本超过本地上限；未截断采纳。',
                         usage=usage, elapsed_ms=elapsed_ms)
    req_id = raw_meta.get('id') or raw_meta.get('request_id') or getattr(response, 'id', None)
    return {
        'text': text.replace(api_key, '[REDACTED]'),
        'model': str(raw_meta.get('model') or settings['model']),
        'usage': usage,
        'elapsed_ms': elapsed_ms,
        'stop_reason': stop_reason,
        'request_id': str(req_id).replace(api_key, '[REDACTED]')[:256] if req_id else None,
        'sdk': 'openjiuwen.core.foundation.llm',
    }


def detailed_model_status(*, local_path: Path | None = None) -> dict:
    """Return extended model configuration status for UI settings without decrypting DPAPI."""
    cfg = normalize_model_config(local_path=local_path)
    override = LOCAL_CONFIG_PATH if local_path is None else local_path
    return {
        'provider': cfg['provider'],
        'protocol': cfg['protocol'],
        'base_url': cfg['base_url'],
        'model': cfg['model'],
        'max_tokens': cfg['max_tokens'],
        'timeout_seconds': cfg['timeout_seconds'],
        'configured': key_is_configured(),
        'environment_key': bool(os.environ.get('LUNHENG_API_KEY', '').strip()),
        'key_mask': key_mask_hint(),
        'source': 'local_override' if (override and override.is_file()) else 'repo_default',
        'sdk': 'openjiuwen.core.foundation.llm',
        'presets': list(MODEL_PRESETS),
    }


def test_model_connection(config: dict | None = None, api_key: str | None = None) -> dict:
    """Perform a single lightweight connectivity probe via openJiuwen LLM."""
    settings = normalize_model_config(config)
    try:
        key = api_key if api_key is not None else get_api_key()
    except KeyStoreError:
        raise ModelError('credential_error', '本地模型凭据不可用，请重新配置。') from None
    if not isinstance(key, str) or not key.strip():
        raise ModelError('not_configured', '尚未配置模型 API 密钥。')
    probe_settings = {**settings, 'timeout_seconds': min(float(settings['timeout_seconds']), 25.0)}
    result = invoke_via_openjiuwen(
        'You are a connectivity health probe. Reply with exact word: OK',
        'ping',
        probe_settings,
        key.strip(),
        max_tokens=256,
    )
    return {
        'ok': True,
        'provider': settings['provider'],
        'protocol': settings['protocol'],
        'model': result['model'],
        'elapsed_ms': result['elapsed_ms'],
        'usage': result['usage'],
        'sdk': result.get('sdk', 'openjiuwen.core.foundation.llm'),
    }
