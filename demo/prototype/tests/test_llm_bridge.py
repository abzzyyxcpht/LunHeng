"""Offline TDD checks for multi-protocol openJiuwen LLM bridge and secure DPAPI key storage."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import prototype  # noqa: F401
from prototype.key_store import mask_secret
from prototype.llm_bridge import (
    MODEL_PRESETS,
    build_openjiuwen_model_configs,
    detailed_model_status,
    normalize_model_config,
    save_local_model_config,
)
from prototype.model_adapter import ModelError, call_model


class LLMBridgeTests(unittest.TestCase):
    def test_accepts_openai_compatible_and_anthropic_protocols(self):
        cfg = normalize_model_config({
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': 'https://opencode.ai/zen/go',
            'model': 'deepseek-v4.1-flash',
        })
        self.assertEqual(cfg['protocol'], 'openai')
        self.assertEqual(cfg['model'], 'deepseek-v4.1-flash')
        self.assertEqual(cfg['base_url'], 'https://opencode.ai/zen/go')

        anth = normalize_model_config({
            'provider': 'MiniMax',
            'protocol': 'anthropic',
            'base_url': 'https://api.minimaxi.com/anthropic',
            'model': 'MiniMax-M3.1-Flash-Preview',
        })
        self.assertEqual(anth['protocol'], 'anthropic')

    def test_rejects_unknown_protocol_and_insecure_url(self):
        with self.assertRaises(ModelError) as ctx:
            normalize_model_config({'protocol': 'grpc', 'base_url': 'https://example.com', 'model': 'm'})
        self.assertEqual(ctx.exception.code, 'invalid_config')
        with self.assertRaises(ModelError):
            normalize_model_config({'protocol': 'openai', 'base_url': 'http://example.com', 'model': 'm'})
        with self.assertRaises(ModelError):
            normalize_model_config({
                'protocol': 'openai',
                'base_url': 'https://example.com',
                'model': 'm',
                'api_key': 'must-never-persist',
            })

    def test_local_override_does_not_modify_repo_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            override = Path(tmp) / 'model_config.json'
            saved = save_local_model_config({
                'provider': 'OpenAI-Compatible',
                'protocol': 'openai',
                'base_url': 'https://opencode.ai/zen/go',
                'model': 'deepseek-v4.1-flash',
            }, local_path=override)
            self.assertEqual(saved['model'], 'deepseek-v4.1-flash')
            loaded = normalize_model_config(local_path=override)
            self.assertEqual(loaded['base_url'], 'https://opencode.ai/zen/go')
            self.assertEqual(loaded['protocol'], 'openai')

    def test_builds_openjiuwen_model_configs_for_both_protocols(self):
        cfg = normalize_model_config({
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': 'https://opencode.ai/zen/go',
            'model': 'deepseek-v4.1-flash',
        })
        client_cfg, req_cfg = build_openjiuwen_model_configs(cfg, 'dummy-key')
        self.assertEqual(req_cfg.model_name, 'deepseek-v4.1-flash')
        self.assertEqual(client_cfg.max_retries, 0)
        self.assertEqual(client_cfg.api_base, 'https://opencode.ai/zen/go/v1')
        self.assertIn('x-opencode-session', client_cfg.custom_headers)

        ds = normalize_model_config({
            'provider': 'DeepSeek',
            'protocol': 'openai',
            'base_url': 'https://api.deepseek.com/v1',
            'model': 'deepseek-chat',
        })
        ds_client, _ = build_openjiuwen_model_configs(ds, 'dummy-key')
        self.assertEqual(ds_client.api_base, 'https://api.deepseek.com/v1')
        self.assertEqual(ds_client.custom_headers, {})

        anth = normalize_model_config({
            'provider': 'MiniMax',
            'protocol': 'anthropic',
            'base_url': 'https://api.minimaxi.com/anthropic',
            'model': 'MiniMax-M3.1-Flash-Preview',
        })
        anth_client, anth_req = build_openjiuwen_model_configs(anth, 'dummy-key')
        self.assertEqual(anth_req.model_name, 'MiniMax-M3.1-Flash-Preview')
        self.assertEqual(anth_client.max_retries, 0)
        self.assertGreaterEqual(len(MODEL_PRESETS), 4)

    def test_call_model_openai_protocol_delegates_to_openjiuwen_and_redacts_key(self):
        cfg = {
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': 'https://opencode.ai/zen/go',
            'model': 'deepseek-v4.1-flash',
        }
        fake_response = {
            'text': 'leak secret-token-123 here',
            'model': 'deepseek-v4.1-flash',
            'usage': {'input_tokens': 10, 'output_tokens': 5},
            'elapsed_ms': 42,
            'stop_reason': 'end_turn',
            'request_id': 'req-secret-token-123',
        }
        with mock.patch('prototype.model_adapter.invoke_via_openjiuwen', return_value=fake_response) as mocked:
            result = call_model('sys', 'usr', config=cfg, api_key='secret-token-123')
        mocked.assert_called_once()
        self.assertNotIn('secret-token-123', result['text'])
        self.assertIn('[REDACTED]', result['text'])
        self.assertNotIn('secret-token-123', result['request_id'])

    def test_mask_secret_never_exposes_full_key(self):
        self.assertEqual(mask_secret('demo_key_placeholder_1234567890ABC'), 'demo_k****ABC')
        self.assertEqual(mask_secret('short'), '****')
        self.assertIsNone(mask_secret(''))

    def test_detailed_status_does_not_decrypt_dpapi(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {'LUNHENG_API_KEY': ''}), \
                mock.patch('prototype.llm_bridge.key_is_configured', return_value=True), \
                mock.patch('prototype.key_store.get_api_key', side_effect=AssertionError('must not decrypt')):
            status = detailed_model_status(local_path=Path(tmp) / 'none.json')
        self.assertTrue(status['configured'])
        self.assertIn('presets', status)
        self.assertIn('protocol', status)


if __name__ == '__main__':
    unittest.main()
