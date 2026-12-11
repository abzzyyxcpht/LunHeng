"""MiniMax via the official Anthropic SDK, with no retries or reasoning retention.

This is a single-turn text adapter. MiniMax-M3.1 always thinks; only final text
blocks are returned. The API key is never added to the prompt or public status.
"""
from __future__ import annotations

import json
from pathlib import Path
import time
from urllib.parse import urlsplit

try:
    from anthropic import Anthropic, DefaultHttpxClient, APITimeoutError, AuthenticationError, RateLimitError
except ImportError:
    Anthropic = DefaultHttpxClient = None
    APITimeoutError = AuthenticationError = RateLimitError = None

from .key_store import KeyStoreError, get_api_key, key_is_configured

CONFIG_PATH = Path(__file__).resolve().parent.parent / 'config' / 'model.json'
DEFAULT_CONFIG = {
    'provider': 'MiniMax', 'protocol': 'anthropic',
    'base_url': 'https://api.minimaxi.com/anthropic',
    'model': 'MiniMax-M3.1-Flash-Preview',
    'max_tokens': 8192, 'effort': 'medium', 'timeout_seconds': 120,
}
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


def _configuration(config=None):
    if config is None:
        try:
            supplied = json.loads(CONFIG_PATH.read_text(encoding='utf-8-sig')) if CONFIG_PATH.exists() else {}
        except (ValueError, OSError):
            raise ModelError('invalid_config', '模型公开配置无法读取。') from None
    else:
        supplied = config
    allowed = set(DEFAULT_CONFIG) | {'allow_localhost_http'}
    if not isinstance(supplied, dict) or set(supplied) - allowed:
        raise ModelError('invalid_config', '模型配置只能包含公开的受支持字段；密钥须单独配置。')
    result = {**DEFAULT_CONFIG, **supplied}
    if result['provider'] != 'MiniMax' or result['protocol'] != 'anthropic':
        raise ModelError('invalid_config', '此适配器仅支持 MiniMax 的 Anthropic 兼容协议。')
    if not isinstance(result['model'], str) or not result['model'].strip() or len(result['model']) > 128:
        raise ModelError('invalid_config', '模型名称无效。')
    if (type(result['max_tokens']) is not int or not 4096 <= result['max_tokens'] <= 16384
            or result['effort'] not in ('low', 'medium', 'high', 'xhigh', 'max')
            or type(result['timeout_seconds']) not in (int, float)
            or not 1 <= result['timeout_seconds'] <= 120
            or type(result.get('allow_localhost_http', False)) is not bool):
        raise ModelError('invalid_config', '模型预算或超时配置无效。')
    base_url = result['base_url']
    try:
        if not isinstance(base_url, str) or any(c.isspace() or ord(c) < 32 for c in base_url) or '\\' in base_url:
            raise ValueError
        parsed = urlsplit(base_url)
        # Test HTTP is explicit and limited to literal loopback names/addresses.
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
        raise ModelError('not_configured', '尚未配置 MiniMax 密钥；请设置 LUNHENG_API_KEY 或运行 tools/configure_model.ps1。')
    key = key.strip()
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
