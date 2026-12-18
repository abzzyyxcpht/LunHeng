# Upstream PR Draft (Local Only — Awaiting User Review & Authorization)

> **STATUS**: `LOCAL_DRAFT_ONLY` — **NOT pushed, NOT opened on GitHub, NOT merged.**  
> Before pushing any branch or opening a PR, the repository owner must review the diff, confirm target branch `openJiuwen-ai/agent-core:develop`, and verify CLA status manually.

---

## Proposed PR Metadata

- **Target Repository**: `openJiuwen-ai/agent-core`
- **Base Branch**: `develop`
- **Suggested Head Branch**: `feat/core-tool-budget-audit-rail`
- **PR Title**: `feat(rail): add lightweight ToolBudgetAuditRail for allowlist, per-tool budget caps, and secret-redacted auditing`
- **License**: `Apache-2.0` (matches `openJiuwen-ai/agent-core`)

---

## Proposed PR Description

### Motivation

`openjiuwen.core.single_agent.rail` currently ships `AgentRail` (base class) and `ModelBackupRail`, while higher-level security rails in `openjiuwen.harness.rails.security` depend on `DeepAgent`, `agent_shield`, and interactive `ConfirmInterruptRail` prompts.

Developers embedding lightweight headless `ReActAgent` / `BaseAgent` instances in CI pipelines, batch workers, MCP servers, or API backends frequently need three general-purpose safeguards with zero external dependencies:

1. **Deterministic Tool Access Control**: static `allowed_tools` / `denied_tools` enforcement in `before_tool_call` (with `denied_tools` taking precedence) that cleanly short-circuits via `ctx.request_force_finish(...)`.
2. **Per-Invocation Call Budgets**: hard caps on total tool calls (`max_total_calls`) and per-tool call counts (`per_tool_limits`) to prevent runaway tool-call loops, with automatic reset on `before_invoke`.
3. **Secret-Redacted Tool Audit Trail**: structured chronological `ToolAuditEntry` telemetry (`seq`, `tool_name`, `status`, `reason`, `args_summary`, `result_summary`, `elapsed_ms`, `react_iteration`) synced to `ctx.extra["tool_budget_audit"]`, with configurable literal + regex credential redaction (and opt-in in-place `tool_result` redaction).

### Minimal Diff Summary

Full unified diff is stored locally at [`tool_budget_audit_upstream.patch`](tool_budget_audit_upstream.patch):

| File | Change | Summary |
|---|---|---|
| `openjiuwen/core/single_agent/rail/tool_budget_audit.py` | **Added** | `ToolBudgetAuditConfig`, `ToolAuditEntry`, `ToolBudgetAuditRail(AgentRail)` using only Python stdlib + `openjiuwen.core.single_agent.rail.base`. Handles `@rail` `finally` semantics cleanly so force-finished blocked calls are never double-logged in `after_tool_call`. |
| `openjiuwen/core/single_agent/rail/__init__.py` | **Modified (+8 lines)** | Re-exports `ToolAuditEntry`, `ToolBudgetAuditConfig`, `ToolBudgetAuditRail` in `__all__`. |
| `tests/unit_tests/core/single_agent/rail/test_tool_budget_audit_rail.py` | **Added** | Unit tests covering hook registration, config validation, allowlist/denylist precedence, per-tool & total budget enforcement through real `AgentCallbackManager` + `@rail`, secret redaction (args, opt-in result, exceptions), and per-invoke reset. |

### Backward Compatibility & Risk

- **100% opt-in**: Zero behavior change for agents that do not register `ToolBudgetAuditRail`.
- **Zero new dependencies**: Pure Python standard library (`dataclasses`, `json`, `re`, `time`, `typing`) + existing `openjiuwen.core.single_agent.rail.base`.
- **No overlap with existing upstream PRs**: Does not touch logging (PR #3731) or `clients` Pydantic configs (merged PR #3753).

---

## Local Verification Evidence (Live Against `openjiuwen 0.1.19.post2`)

Command executed locally (zero LLM calls, zero network calls):

```powershell
python -B -m pytest -p no:cacheprovider -v release/V8-Round4/upstream_contributions/test_upstream_candidate.py
```

Observed output (`Python 3.13.9`, `pytest 9.1.1`, `openjiuwen 0.1.19.post2`):

```text
release/V8-Round4/upstream_contributions/test_upstream_candidate.py::test_inherits_agent_rail_and_only_registers_overridden_hooks PASSED [ 25%]
release/V8-Round4/upstream_contributions/test_upstream_candidate.py::test_config_validation_rejects_invalid_limits PASSED [ 50%]
release/V8-Round4/upstream_contributions/test_upstream_candidate.py::test_allowlist_denylist_and_per_tool_total_budgets_via_real_rail_decorator PASSED [ 75%]
release/V8-Round4/upstream_contributions/test_upstream_candidate.py::test_secret_redaction_and_exception_audit_and_invoke_reset PASSED [100%]
======================== 4 passed, 5 warnings in 6.38s ========================
```

*(Note: The 5 deprecation warnings emitted during import come from pre-existing `openjiuwen 0.1.19.post2` package code — two of which were fixed upstream in merged PR #3753 — not from `ToolBudgetAuditRail`.)*

---

## Author Review, CLA & Manual Push Checklist (Human Action Required)

- [ ] **Code & Scope Review**: Author confirms `tool_budget_audit.py` contains zero LunHeng business code and meets `openJiuwen-ai/agent-core` `AGENTS.md` / `ruff` style conventions.
- [ ] **Apply to Clean Upstream Clone**: Clone/update fork of `openJiuwen-ai/agent-core` on `develop`, create branch `feat/core-tool-budget-audit-rail`, apply `tool_budget_audit_upstream.patch`, and run upstream `ruff` + `pytest tests/unit_tests/core/single_agent/rail/test_tool_budget_audit_rail.py`.
- [ ] **Open Linked Issue First** *(required by `openJiuwen-ai/agent-core` `issue关联检查` CI gate)*: Create a matching feature issue on `openJiuwen-ai/agent-core` and reference `Closes #<issue>` in the PR body.
- [ ] **Manual Push & PR Creation**: Author explicitly pushes branch from their fork and opens the PR on GitHub (`openJiuwen-ai/agent-core`).
- [ ] **CLA Verification**: Confirm `license/cla` check turns green (`abzzyyxcpht` has already signed the CLA on `openJiuwen-ai/agent-core` as verified on PR #3731 on `2026-12-13T04:31:52Z`; ensure commit email matches the verified GitHub email).
- [ ] **Separate Hygiene on Existing PRs**:
  - **PR #3731**: Inspect CI UT report `4423` (`https://openjiuwen-ci.obs.cn-north-4.myhuaweicloud.com/agent-core/ut/4423/unit_test_report.html`), fix the failing unit test, and push manually.
  - **PR #3729**: **Do NOT push or rebase** — manually close PR #3729 as superseded by merged PR #3753 (`merge_commit_sha: 3bf99eda6497`).
