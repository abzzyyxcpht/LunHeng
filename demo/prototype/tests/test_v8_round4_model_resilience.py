# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive pytest suite for LunHeng V8 Round 4 Model Resilience & Online Eval Readiness.

Verifies:
  - Part B1: Multi-provider adapter contracts (`llm_bridge`, `model_adapter`, `v7_model_eval`,
    `ResilientModelGatewayV4`), error taxonomy, privacy consent gate, PII redaction,
    bounded retry, honest null accounting, and append-only SHA-256 audit logging.
  - Part B2: Safe secret-free live model readiness check (`detailed_model_status()` only,
    ZERO DPAPI decryption, ZERO spending), `Pending External API Credentials` handling,
    HTTP 402 `external_billing_blocked_402` classification, and exact 11 comparative metrics.
  - Part B3: All 10 mandatory reliable degradation scenarios against real LunHeng engines
    (`engine.review`, `scientific_quality_v2`, `expert_collaboration_v2`, `ticket_workflow_v2`,
    `jiuwen_rails.VerbatimEvidenceRail`) + loopback fault-injection stub.
  - Receipt integrity & zero secret leaks in `release/V8-Round4/validation/v8-round4-model-eval-receipt.json`.
"""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import mock

import pytest

DEMO_ROOT = Path(__file__).resolve().parents[2]
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

RECEIPT_PATH = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'validation' / 'v8-round4-model-eval-receipt.json'

from prototype.engine import sample_input  # noqa: E402
from prototype.llm_bridge import ModelError  # noqa: E402
from prototype.model_resilience_v4 import (  # noqa: E402
    COMPARATIVE_EVAL_METRICS_11,
    DEGRADATION_SCENARIO_IDS_10,
    EXECUTION_SOURCES,
    PENDING_CREDENTIALS_STATUS,
    SCHEMA_MODEL_RESILIENCE_V4,
    ModelAuditLoggerV4,
    ResilientModelGatewayV4,
    _LOOPBACK_TEST_PLACEHOLDER,
    _sha256_json,
    audit_model_adapter_contracts,
    classify_model_error_v4,
    probe_live_model_eval_readiness,
    run_10_degradation_scenarios_v4,
    run_v8_round4_model_eval_suite,
    scan_receipt_for_secret_leaks,
)


@pytest.fixture(scope='module')
def degradation_suite_result() -> dict:
    return run_10_degradation_scenarios_v4()


# ---------------------------------------------------------------------------
# Part B1 — Multi-Provider Adapter Contract Verification
# ---------------------------------------------------------------------------

def test_b1_adapter_contracts_pass_all_dimensions():
    result = audit_model_adapter_contracts()
    assert result['ok'] is True
    assert result['passed_checks'] == result['total_checks']
    assert result['total_checks'] == 9
    assert result['execution_source'] == 'local_offline_rules'
    assert result['presets_audited'] >= 5
    assert result['profiles_audited'] >= 7
    for name, check in result['checks'].items():
        assert check['passed'] is True, f'Contract check failed: {name} -> {check}'


def test_b1_error_taxonomy_classifies_all_codes_honestly():
    cases = [
        (401, None, 'auth_failed_401', False, True, False),
        (402, 'insufficient_balance', 'external_billing_blocked_402', False, True, False),
        (403, None, 'permission_denied_403', False, True, False),
        (429, 'rate_limited', 'rate_limited_429', False, True, True),
        (500, None, 'upstream_server_error_5xx', False, True, True),
        (503, None, 'upstream_server_error_5xx', False, True, True),
        (408, 'timeout', 'timeout', False, True, False),
        (None, 'network_unreachable', 'network_unreachable', False, True, False),
        (None, 'malformed_payload', 'malformed_payload', True, False, False),
        (None, 'empty_response', 'empty_response', True, False, False),
    ]
    for status, code, expected_cat, cap_fail, ext_blocker, retryable in cases:
        res = classify_model_error_v4(http_status=status, error_code=code)
        assert res['error_category'] == expected_cat
        assert res['is_model_capability_failure'] is cap_fail
        assert res['is_external_blocker'] is ext_blocker
        assert res['retryable'] is retryable

    # ModelError with insufficient_balance MUST map to external_billing_blocked_402
    me_402 = ModelError('insufficient_balance', 'balance low', diagnostic={'kind': 'insufficient_balance', 'http_status': 402})
    c402 = classify_model_error_v4(me_402)
    assert c402['error_category'] == 'external_billing_blocked_402'
    assert c402['is_model_capability_failure'] is False
    assert c402['retryable'] is False


def test_b1_sqlite_audit_logger_immutability_and_hash_chain(tmp_path: Path):
    db_file = tmp_path / 'audit_chain.sqlite3'
    logger = ModelAuditLoggerV4(db_file)
    e1 = logger.append(
        execution_source='local_offline_rules',
        provider='Local',
        protocol='openai',
        model='none',
        action='check_1',
        status='ok',
        error_category=None,
        http_status=None,
        attempts=0,
        retries_used=0,
        prompt_text='prompt-1',
        response_text='resp-1',
        actual_tokens=None,
        actual_cost_usd=None,
        privacy_consent_verified=False,
    )
    e2 = logger.append(
        execution_source='controlled_fault_injection_test',
        provider='OpenAI-Compatible',
        protocol='openai',
        model='stub-model',
        action='check_2',
        status='completed_degraded',
        error_category='external_billing_blocked_402',
        http_status=402,
        attempts=1,
        retries_used=0,
        prompt_text='prompt-2',
        response_text='',
        actual_tokens=None,
        actual_cost_usd=None,
        privacy_consent_verified=True,
    )
    assert e2['prev_hash'] == e1['entry_hash']
    chain = logger.verify_chain()
    assert chain['valid'] is True
    assert chain['checked'] == 2

    # SQLite BEFORE UPDATE / BEFORE DELETE triggers MUST abort tampering
    conn = sqlite3.connect(db_file)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("UPDATE v8r4_model_audit_log SET status = 'tampered' WHERE seq = 1")
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM v8r4_model_audit_log WHERE seq = 1")
    finally:
        conn.close()


def test_b1_gateway_enforces_privacy_gate_and_loopback_isolation():
    gw = ResilientModelGatewayV4(max_retries=0, sleep_fn=lambda _: None)
    doc = sample_input()

    # Privacy consent gate blocks outbound call when allow_external_transmission=False
    blocked = gw.invoke_structured_json(
        config={
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': 'http://127.0.0.1:9/v1',
            'model': 'stub-model',
            'allow_localhost_http': True,
        },
        system_prompt='sys',
        document=doc,
        allow_external_transmission=False,
        execution_source='controlled_fault_injection_test',
    )
    assert blocked['ok'] is False
    assert blocked['status'] == 'blocked_privacy_consent_required'
    assert blocked['error_category'] == 'privacy_consent_required'
    assert blocked['actual_tokens'] is None
    assert blocked['actual_cost_usd'] is None

    # Controlled fault injection refuses non-loopback external HTTPS URLs
    with pytest.raises(PermissionError):
        gw.invoke_structured_json(
            config={
                'provider': 'DeepSeek',
                'protocol': 'openai',
                'base_url': 'https://api.deepseek.com/v1',
                'model': 'deepseek-chat',
            },
            system_prompt='sys',
            document=doc,
            allow_external_transmission=True,
            execution_source='controlled_fault_injection_test',
        )

    # Unbudgeted live_online_call is also refused by test gateway
    with pytest.raises(PermissionError):
        gw.invoke_structured_json(
            config={
                'provider': 'DeepSeek',
                'protocol': 'openai',
                'base_url': 'https://api.deepseek.com/v1',
                'model': 'deepseek-chat',
            },
            system_prompt='sys',
            document=doc,
            allow_external_transmission=True,
            execution_source='live_online_call',
        )


# ---------------------------------------------------------------------------
# Part B2 — Honest Live Multi-Model Availability Check
# ---------------------------------------------------------------------------

def test_b2_live_readiness_never_decrypts_dpapi_or_spends_money():
    with mock.patch('prototype.key_store.get_api_key', side_effect=AssertionError('MUST NEVER DECRYPT DPAPI')):
        readiness = probe_live_model_eval_readiness()

    assert readiness['execution_source'] == 'local_offline_rules'
    assert readiness['live_network_calls_made'] == 0
    assert readiness['money_spent_usd'] == 0.0
    assert readiness['actual_tokens'] is None
    assert readiness['actual_cost_usd'] is None
    assert readiness['online_comparative_eval_status'] == PENDING_CREDENTIALS_STATUS
    assert readiness['ready_for_multi_model_comparison'] is False
    assert readiness['comparative_metrics_count'] == 11
    assert readiness['historical_reference']['execution_source'] == 'historical_eval'

    # Every provider row MUST have honest null for all 11 comparative metrics
    expected_metric_ids = [m['metric_id'] for m in COMPARATIVE_EVAL_METRICS_11]
    assert len(expected_metric_ids) == 11
    for prov_row in readiness['comparative_metrics_values'].values():
        assert prov_row['execution_source'] == 'live_online_call'
        assert list(prov_row['metrics'].keys()) == expected_metric_ids
        assert all(v is None for v in prov_row['metrics'].values())

    assert scan_receipt_for_secret_leaks(readiness)['clean'] is True


def test_b2_single_provider_http_402_classified_external_billing_blocked_and_pending():
    fake_status = {
        'provider': 'MiniMax',
        'protocol': 'anthropic',
        'base_url': 'https://api.minimaxi.com/anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'max_tokens': 8192,
        'timeout_seconds': 120,
        'configured': True,
        'environment_key': False,
        'key_mask': 'DPAPI (本机受保护密钥)',
        'source': 'repo_default',
        'sdk': 'openjiuwen.core.foundation.llm',
    }
    fake_profiles = [
        {
            'profile_id': 'minimax_flash_single_medium',
            'provider': 'MiniMax',
            'protocol': 'anthropic',
            'base_url': 'https://api.minimaxi.com/anthropic',
            'model': 'MiniMax-M3.1-Flash-Preview',
            'env_var': 'LUNHENG_API_KEY',
            'configured': True,
            'credential_hint': 'DPAPI (本机受保护密钥)',
        },
        {
            'profile_id': 'deepseek_chat',
            'provider': 'DeepSeek',
            'protocol': 'openai',
            'base_url': 'https://api.deepseek.com/v1',
            'model': 'deepseek-chat',
            'env_var': 'DEEPSEEK_API_KEY',
            'configured': False,
            'credential_hint': 'unconfigured',
        },
    ]

    def _stub_402_probe(_provider_entry: dict) -> dict:
        return {'ok': False, 'http_status': 402, 'error_code': 'insufficient_balance'}

    with (
        mock.patch('prototype.model_resilience_v4.detailed_model_status', return_value=fake_status),
        mock.patch('prototype.model_resilience_v4.list_model_profiles', return_value=fake_profiles),
    ):
        res = probe_live_model_eval_readiness(live_probe_fn=_stub_402_probe, allow_live_probe=True)

    assert res['online_comparative_eval_status'] == PENDING_CREDENTIALS_STATUS
    assert res['ready_for_multi_model_comparison'] is False
    assert res['billing_blocked_providers_402'] == ['MiniMax']
    mm_entry = next(p for p in res['provider_matrix'] if p['provider'] == 'MiniMax')
    assert mm_entry['live_billing_status'] == 'external_billing_blocked_402'
    assert mm_entry['is_model_capability_failure'] is False
    assert res['comparative_metrics_values']['MiniMax']['eval_status'] == 'external_billing_blocked_402'
    assert all(v is None for v in res['comparative_metrics_values']['MiniMax']['metrics'].values())


def test_b2_zero_providers_configured_reports_pending_credentials():
    fake_status = {
        'provider': 'MiniMax',
        'protocol': 'anthropic',
        'base_url': 'https://api.minimaxi.com/anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'max_tokens': 8192,
        'timeout_seconds': 120,
        'configured': False,
        'environment_key': False,
        'key_mask': None,
        'source': 'repo_default',
        'sdk': 'openjiuwen.core.foundation.llm',
    }
    fake_profiles = [
        {
            'profile_id': 'deepseek_chat',
            'provider': 'DeepSeek',
            'protocol': 'openai',
            'base_url': 'https://api.deepseek.com/v1',
            'model': 'deepseek-chat',
            'env_var': 'DEEPSEEK_API_KEY',
            'configured': False,
            'credential_hint': 'unconfigured',
        },
    ]
    with (
        mock.patch('prototype.model_resilience_v4.detailed_model_status', return_value=fake_status),
        mock.patch('prototype.model_resilience_v4.list_model_profiles', return_value=fake_profiles),
    ):
        res = probe_live_model_eval_readiness()

    assert res['online_comparative_eval_status'] == PENDING_CREDENTIALS_STATUS
    assert res['distinct_configured_providers_count'] == 0
    assert res['distinct_funded_providers_count'] == 0


def test_b2_exact_11_comparative_metrics_schema_complete():
    metric_ids = [m['metric_id'] for m in COMPARATIVE_EVAL_METRICS_11]
    assert metric_ids == [
        'task_completion_rate',
        'evidence_citation_accuracy',
        'verbatim_quote_hit_rate',
        'uncertainty_expression_quality',
        'erroneous_suggestion_rate',
        'counter_evidence_detection',
        'mean_latency_ms',
        'p95_latency_ms',
        'actual_tokens',
        'actual_cost_usd',
        'timeout_failure_rate',
    ]


# ---------------------------------------------------------------------------
# Part B3 — All 10 Mandatory Reliable Degradation Scenarios
# ---------------------------------------------------------------------------

def test_b3_all_10_scenarios_present_and_passed(degradation_suite_result: dict):
    assert degradation_suite_result['ok'] is True
    assert degradation_suite_result['passed_scenarios'] == 10
    assert degradation_suite_result['total_scenarios'] == 10
    assert degradation_suite_result['execution_source'] == 'controlled_fault_injection_test'
    assert degradation_suite_result['deterministic_track_source'] == 'local_offline_rules'
    assert tuple(degradation_suite_result['scenario_order']) == DEGRADATION_SCENARIO_IDS_10
    assert degradation_suite_result['audit_verification']['model_audit_chain_valid'] is True
    assert degradation_suite_result['audit_verification']['ticket_audit_chain_valid'] is True


def test_b3_scenario_01_model_normal_grounded(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['model_normal_grounded']
    assert sc['passed'] is True
    assert sc['execution_source'] == 'controlled_fault_injection_test'
    assert sc['status'] == 'completed_candidate_only'
    assert sc['ticket_status_after'] == 'Awaiting Author'
    assert sc['verified_citations_count'] >= 2
    assert sc['rejected_citations_count'] == 0
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None


def test_b3_scenario_02_model_timeout_and_wal_resume(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['model_timeout']
    assert sc['passed'] is True
    assert sc['error_category'] == 'timeout'
    assert sc['status'] == 'completed_degraded'
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None
    assert sc['deterministic_findings_preserved'] is True
    assert sc['wal_resumed_steps_reused'] >= 1
    assert sc['audit_chain_valid'] is True


def test_b3_scenario_03_http_402_billing_not_capability_failure(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['http_402_billing']
    assert sc['passed'] is True
    assert sc['error_category'] == 'external_billing_blocked_402'
    assert sc['http_status'] == 402
    assert sc['is_model_capability_failure'] is False
    assert sc['status'] == 'completed_degraded'
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None
    assert sc['assertions']['no_wasteful_retry_on_402'] is True


def test_b3_scenario_04_http_429_rate_limit_bounded_retry_fallback(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['http_429_rate_limit']
    assert sc['passed'] is True
    assert sc['error_category'] == 'rate_limited_429'
    assert sc['http_status'] == 429
    assert sc['retries_used'] == 2
    assert sc['attempts'] == 3
    assert sc['retry_after_seconds'] == 2.0
    assert sc['status'] == 'completed_degraded'
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None
    assert sc['deterministic_findings_preserved'] is True


def test_b3_scenario_05_http_500_server_error_audit_intact(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['http_500_server_error']
    assert sc['passed'] is True
    assert sc['error_category'] == 'upstream_server_error_5xx'
    assert sc['http_status'] == 500
    assert sc['status'] == 'completed_degraded'
    assert sc['deterministic_findings_preserved'] is True
    assert sc['audit_chain_valid'] is True
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None


def test_b3_scenario_06_network_disconnected_zero_crash(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['network_disconnected']
    assert sc['passed'] is True
    assert sc['error_category'] == 'network_unreachable'
    assert sc['status'] == 'completed_degraded'
    assert sc['deterministic_findings_preserved'] is True
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None


def test_b3_scenario_07_malformed_response_json_uncorrupted_tickets(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['malformed_response_json']
    assert sc['passed'] is True
    assert sc['error_category'] == 'malformed_payload'
    assert sc['sub_checks']['broken_json'] == 'malformed_payload'
    assert sc['sub_checks']['wrong_schema'] == 'malformed_payload'
    assert sc['deterministic_findings_preserved'] is True
    assert sc['audit_chain_valid'] is True
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None


def test_b3_scenario_08_empty_model_response_uncertainty_notice(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['empty_model_response']
    assert sc['passed'] is True
    assert sc['error_category'] == 'empty_response'
    assert sc['sub_checks']['empty_content'] == 'empty_response'
    assert sc['sub_checks']['empty_choices'] == 'empty_response'
    assert sc['deterministic_findings_preserved'] is True
    assert sc['assertions']['honest_uncertainty_notice_emitted'] is True
    assert sc['actual_tokens'] is None
    assert sc['actual_cost_usd'] is None


def test_b3_scenario_09_evidence_lacking_output_span_unbound(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['evidence_lacking_output']
    assert sc['passed'] is True
    assert sc['error_category'] == 'span_unbound'
    assert sc['promoted_fabricated_quotes'] == 0
    assert sc['quarantined_quotes_count'] == 2
    assert 'span_unbound' in sc['rejected_reason_codes']
    assert 'unknown_paragraph' in sc['rejected_reason_codes']
    assert sc['assertions']['verify_verbatim_quote_v2_marks_span_unbound'] is True


def test_b3_scenario_10_model_conflicts_epistemic_403_and_wal_zero_duplicates(degradation_suite_result: dict):
    sc = degradation_suite_result['scenarios']['model_conflicts_with_deterministic_rules']
    assert sc['passed'] is True
    assert sc['http_status'] == 403
    assert sc['epistemic_error_code'] == 'model_cannot_close_ticket'
    assert sc['ticket_status_after'] == 'Awaiting Author'
    assert sc['deterministic_findings_preserved'] is True
    assert sc['audit_chain_valid'] is True
    assert sc['wal_idempotent_replay'] is True
    assert sc['wal_duplicate_executions'] == 0
    assert len(sc['authority_warnings']) >= 1


# ---------------------------------------------------------------------------
# End-to-End Receipt Integrity & Zero-Secret-Leak Verification
# ---------------------------------------------------------------------------

def test_secret_scanner_detects_synthetic_leaks_and_passes_clean_receipt():
    dirty_key_val = {'note': 'leaked sk-1234567890abcdef123456'}
    assert scan_receipt_for_secret_leaks(dirty_key_val)['clean'] is False

    dirty_field = {'api_key': 'some-unmasked-value'}
    assert scan_receipt_for_secret_leaks(dirty_field)['clean'] is False

    dirty_placeholder = {'trace': _LOOPBACK_TEST_PLACEHOLDER}
    assert scan_receipt_for_secret_leaks(dirty_placeholder)['clean'] is False

    clean_payload = {
        'key_mask': 'DPAPI (本机受保护密钥)',
        'api_key': '[REDACTED]',
        'receipt_sha256': 'a' * 64,
    }
    assert scan_receipt_for_secret_leaks(clean_payload)['clean'] is True


def test_full_suite_and_persisted_receipt_integrity():
    suite_receipt = run_v8_round4_model_eval_suite()
    assert suite_receipt['schema'] == SCHEMA_MODEL_RESILIENCE_V4
    assert suite_receipt['overall_ok'] is True
    assert suite_receipt['secret_leak_scan']['clean'] is True
    assert tuple(suite_receipt['execution_source_separation']['canonical_sources']) == EXECUTION_SOURCES
    assert suite_receipt['execution_source_separation']['fabricated_live_results'] is False
    assert suite_receipt['execution_source_separation']['money_spent_usd'] == 0.0

    # Verify SHA-256 receipt integrity hash matches body without `integrity`
    body_without_integrity = {k: v for k, v in suite_receipt.items() if k != 'integrity'}
    assert suite_receipt['integrity']['receipt_sha256'] == _sha256_json(body_without_integrity)

    # Also verify persisted receipt file on disk (generated by tools/run_v8_round4_model_eval.py)
    assert RECEIPT_PATH.is_file(), f'Expected receipt file at {RECEIPT_PATH}'
    persisted = json.loads(RECEIPT_PATH.read_text(encoding='utf-8'))
    assert persisted['schema'] == SCHEMA_MODEL_RESILIENCE_V4
    assert persisted['overall_ok'] is True
    assert persisted['online_comparative_eval_status'] == PENDING_CREDENTIALS_STATUS
    assert persisted['part_b1_adapter_contracts']['ok'] is True
    assert persisted['part_b3_degradation_scenarios']['passed_scenarios'] == 10
    assert persisted['part_b3_degradation_scenarios']['total_scenarios'] == 10
    assert scan_receipt_for_secret_leaks(persisted)['clean'] is True
    persisted_body = {k: v for k, v in persisted.items() if k != 'integrity'}
    assert persisted['integrity']['receipt_sha256'] == _sha256_json(persisted_body)
