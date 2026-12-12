"""Unified model adapter supporting openJiuwen OpenAI-compatible & Anthropic SDK protocols.

Preserves backward compatibility with MiniMax Anthropic tests and DPAPI key isolation,
while enabling Huawei Cloud ModelArts MaaS, DeepSeek, DashScope/Qwen and any
OpenAI-compatible HTTPS gateway via openjiuwen.core.foundation.llm.
"""
from __future__ import annotations

import time

try:
    from anthropic import Anthropic, DefaultHttpxClient, APITimeoutError, AuthenticationError, RateLimitError
except ImportError:
    Anthropic = DefaultHttpxClient = None
    APITimeoutError = AuthenticationError = RateLimitError = None

from .key_store import KeyStoreError, get_api_key, key_is_configured
from .llm_bridge import (
    CONFIG_PATH,
    DEFAULT_CONFIG,
    MAX_PROMPT_CHARS,
    MAX_RESPONSE_CHARS,
    ModelError,
    invoke_via_openjiuwen,
    normalize_model_config,
)


def _configuration(config=None):
    settings = normalize_model_config(config)
    # Preserve original 4096 minimum check for Anthropic MiniMax configs while
    # allowing lighter budgets for OpenAI-compatible health/agent calls.
    if settings['protocol'] == 'anthropic' and settings['max_tokens'] < 4096:
        raise ModelError('invalid_config', '模型预算或超时配置无效。')
    return settings


def model_status():
    config = _configuration()
    return {**{name: config[name] for name in ('provider', 'model', 'base_url', 'protocol')},
            'configured': key_is_configured()}


def _field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


def _usage(response):
    usage = _field(response, 'usage', {})
    return {key: _field(usage, key) for key in ('input_tokens', 'output_tokens',
            'cache_creation_input_tokens', 'cache_read_input_tokens')
            if type(_field(usage, key)) is int and _field(usage, key) >= 0}


def _call_anthropic(system: str, user: str, settings: dict, key: str):
    if Anthropic is None or DefaultHttpxClient is None:
        raise ModelError('missing_sdk', '缺少官方 anthropic SDK，请运行 V2 依赖安装脚本。')

    started = time.perf_counter()
    transport = None
    try:
        # Disable environment proxies and redirect following so auth never migrates
        # to a Location target. No transport or SDK retry can repeat a paid request.
        transport = DefaultHttpxClient(follow_redirects=False, trust_env=False,
                                      timeout=settings['timeout_seconds'])
        client = Anthropic(api_key=key, base_url=settings['base_url'],
                           max_retries=0, timeout=settings['timeout_seconds'], http_client=transport)
        response = client.messages.create(
            model=settings['model'], max_tokens=settings['max_tokens'],
            output_config={'effort': settings['effort']}, system=system,
            messages=[{'role': 'user', 'content': [{'type': 'text', 'text': user}]}],
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        usage = _usage(response)
        stop_reason = _field(response, 'stop_reason')
        if stop_reason == 'max_tokens':
            raise ModelError('output_truncated', '模型达到输出预算；未把截断结果作为完整审查。',
                             usage=usage, elapsed_ms=elapsed_ms)
        if stop_reason != 'end_turn':
            raise ModelError('incomplete_output', '模型未完成正常文本回答，结果未采纳。',
                             usage=usage, elapsed_ms=elapsed_ms)
        text = '\n'.join(_field(block, 'text', '') for block in _field(response, 'content', [])
                         if _field(block, 'type') == 'text' and isinstance(_field(block, 'text'), str))
        if not text.strip():
            raise ModelError('empty_output', '模型没有返回可审查的最终文本。', usage=usage, elapsed_ms=elapsed_ms)
        if len(text) > MAX_RESPONSE_CHARS:
            raise ModelError('output_limit', '模型最终文本超过本地上限；未截断采纳。', usage=usage, elapsed_ms=elapsed_ms)
        request_id = _field(response, '_request_id') or _field(response, 'id')
        return {'text': text.replace(key, '[REDACTED]'), 'model': settings['model'],
                'usage': usage, 'elapsed_ms': elapsed_ms, 'stop_reason': stop_reason,
                'request_id': str(request_id).replace(key, '[REDACTED]')[:256] if request_id else None}
    except ModelError:
        raise
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        if isinstance(exc, TimeoutError) or (APITimeoutError and isinstance(exc, APITimeoutError)):
            code, message = 'timeout', '模型请求超时；未自动重试，请自行决定是否再次提交。'
        elif AuthenticationError and isinstance(exc, AuthenticationError):
            code, message = 'authentication_failed', '模型鉴权失败，请检查本地密钥及模型访问权限。'
        elif RateLimitError and isinstance(exc, RateLimitError):
            code, message = 'rate_limited', '模型服务限流；未自动重试。'
        else:
            code, message = 'request_failed', '模型请求失败；请检查服务可用性、账户权限和公开配置。'
        status = getattr(exc, 'status_code', None)
        diagnostic = {'kind': code}
        if type(status) is int and 100 <= status <= 599:
            diagnostic['http_status'] = status
        raise ModelError(code, message, elapsed_ms=elapsed_ms, diagnostic=diagnostic) from None
    finally:
        if transport is not None:
            transport.close()


def call_model(system: str, user: str, config: dict | None = None, api_key: str | None = None):
    """Return final text/usage or raise ModelError containing only safe diagnostics."""
    settings = _configuration(config)
    if not isinstance(system, str) or not isinstance(user, str) or not system.strip() or not user.strip():
        raise ModelError('invalid_input', '模型提示必须是非空字符串。')
    if len(system) + len(user) > MAX_PROMPT_CHARS:
        raise ModelError('input_limit', '模型输入超过本地长度上限；未截断，也未发送请求。')
    try:
        key = api_key if api_key is not None else get_api_key()
    except KeyStoreError:
        raise ModelError('credential_error', '本地模型凭据不可用，请重新配置。') from None
    if not isinstance(key, str) or not key.strip():
        raise ModelError('not_configured', '尚未配置模型 API 密钥；请在工作台设置中配置或设置 LUNHENG_API_KEY。')
    key = key.strip()
    if settings['protocol'] == 'openai':
        result = invoke_via_openjiuwen(system, user, settings, key)
        result['text'] = str(result.get('text', '')).replace(key, '[REDACTED]')
        if result.get('request_id'):
            result['request_id'] = str(result['request_id']).replace(key, '[REDACTED]')[:256]
        return result
    return _call_anthropic(system, user, settings, key)
