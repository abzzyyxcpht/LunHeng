# V8 Round 4 — Upstream Contribution Assessment & Live PR Verification

- **Verification Timestamp (UTC)**: `2026-12-17T15:03:41Z`
- **Verification Mode**: Fresh read-only GitHub REST API check (`0` write operations; no remote push, no PR creation/merge, no CLA signing or bypass)
- **Installed SDK Baseline**: `openjiuwen 0.1.19.post2` (`demo/.venv`), `workswarm 0.2.7` (`demo/.workswarm-venv`)
- **Upstream Target Evaluated**: `openJiuwen-ai/agent-core` (default branch `develop`) & `openJiuwen-ai/jiuwenswarm` (default branch `develop`)

---

## 1. Fresh Live Status of Existing Upstream PRs & Repos (Read-Only)

> **Critical Round 4 Correction vs Round 3 Cache**: Round 3 previously reported PR #3731 and PR #3729 as CLA `pending_signature (not_signed)` because its HTML check matched an older duplicate `CLAassistant` comment (`2026-12-11T15:16:59Z`). Fresh Round 4 inspection of BOTH GitHub commit status (`license/cla`) AND the latest edited `CLAassistant` comment (`2026-12-13T04:06:17Z`) confirms that **CLA IS ALREADY SIGNED (`success`) on both PR #3731 and PR #3729**, AND reveals that **PR #3729 has already been superseded by merged PR #3753**.

| Upstream Target | Current Live State | Mergeable / Conflicts | CLA Status (Commit Status + Comments) | CI & Maintainer / Bot Review Status | Recommended Author Action |
|---|---|---|---|---|---|
| `openJiuwen-ai/agent-core` **PR #3731**<br>`fix(logging): support configurable console_stream (stdout/stderr) in DefaultLogger` | **`OPEN`** (`draft=False`, `merged=False`)<br>head: `29a8cfdf7368` (`2026-12-13T04:31:42Z`) | `mergeable=True`, `mergeable_state="blocked"`<br>labels: `["ci-failed"]` | **`SIGNED` (`license/cla` = `success`, updated `2026-12-13T04:31:52Z`)**;<br>Comment #1 updated `2026-12-13T04:06:17Z`: *"All committers have signed the CLA."* (Comment #2 is a stale `2026-12-11` unedited duplicate.) | Commit 1 (`ddcb0df2`) passed all checks incl. UT; `openjiuwen-collaboration-bot[bot]` flagged 1×P2 (`console_stream` missing from `build_default_logger_config` / `_DEFAULT_ALLOWED_ROOT_KEYS`) + 2×P3. Author pushed Commit 2 (`29a8cfdf`) fixing `config_provider.py` & `constant.py`: static/ruff/banned-words/anti-poisoning/OSS-compliance/issue-link/PR-size all **PASSED**, **`UT测试` FAILED** (`unit_test_report.html` run `4423`). No human maintainer comments yet. | **Keep open & repair UT**: Inspect CI UT report `4423`, fix failing unit test on `fix/logging-console-stderr-stream`, and push manually after author review. |
| `openJiuwen-ai/agent-core` **PR #3729**<br>`fix(common/clients): migrate Pydantic v1 inner class Config to ConfigDict` | **`OPEN`** (`draft=False`, `merged=False`)<br>head: `3fe9b0e65544` (`2026-12-11T15:08:12Z`) | **`mergeable=False`**, **`mergeable_state="dirty"`**<br>labels: `["ci-failed", "conflicted"]` | **`SIGNED` (`license/cla` = `success`, updated `2026-12-13T04:06:16Z`)**;<br>Comment #1 updated `2026-12-13T04:06:17Z`: *"All committers have signed the CLA."* | Bot code review: `✅ 未发现问题`; static/ruff/compliance passed, `UT测试` failed (`4422`). **Now has merge conflicts because PR #3753 already merged the exact same migration into `develop`.** | **DO NOT duplicate, rebase, or push!** Manually close PR #3729 noting it is superseded by merged PR #3753. |
| `openJiuwen-ai/agent-core` **PR #3753**<br>`fix(common): migrate ConnectorPoolConfig and SessionConfig to Pydantic v2 ConfigDict` | **`CLOSED` & `MERGED`** (`merged_at=2026-12-13T09:03:06Z`)<br>merge commit: `3bf99eda6497` | Merged to `develop`<br>labels: `["ci-successful", "merged", "check-successful", "sync-managed"]` | Synced from GitCode `!4420` by `openjiuwen-sync-bot[bot]`; `/lgtm` & `/approve` by `@birfied` (`2026-12-13T09:02:50Z`). | All CI checks + UT (`4420`) **PASSED**; migrated `openjiuwen/core/common/clients/connector_pool.py`, `openjiuwen/core/common/clients/http_client.py`, plus `tests/unit_tests/core/common/clients/test_config_pydantic_v2.py`. | **Confirms PR #3729 is superseded** — verified upstream fix already landed in `develop`. |
| `openJiuwen-ai/jiuwenswarm` | Active repo (`default_branch="develop"`, `license="Apache-2.0"`, 7,018 stars, Python pkg `workswarm`) | — | No root/docs `CONTRIBUTING.md` (`HTTP 404`); contributor & test guidelines live in `AGENTS.md`, `TESTING.md`, `CODEREVIEWER`, `COMMITTER`, and `.gitcode/PULL_REQUEST_TEMPLATE*.md`. | Directory layout exposes clear reusable extension points: `connectors/`, `jiuwenswarm/extensions_v2/`, `examples/extensions_v2/`, `sdks/{python,typescript}/`, and Swarm Skills Hub (`https://swarmskills.openjiuwen.com/`). | Suitable future target for standardized connectors or `extensions_v2` templates after explicit author review & CLA verification. |

---

## 2. Candidate Selection & Upstream Duplicate Audit

### Selected Candidate: `ToolBudgetAuditRail` in `openjiuwen.core.single_agent.rail`

- **Target Upstream Repository**: `openJiuwen-ai/agent-core` (branch `develop`)
- **Proposed Files**:
  1. `openjiuwen/core/single_agent/rail/tool_budget_audit.py` (new, ~277 lines, pure Python stdlib + `openjiuwen.core.single_agent.rail.base`)
  2. `openjiuwen/core/single_agent/rail/__init__.py` (+8 lines public re-export)
  3. `tests/unit_tests/core/single_agent/rail/test_tool_budget_audit_rail.py` (new unit tests)

### Why This Candidate Was Chosen (Real Gap, Minimal, Zero Duplication)

1. **Duplicate Check on `openJiuwen-ai/agent-core@develop` (Verified `2026-12-17T15:07Z`)**:
   - `openjiuwen/core/single_agent/rail/` currently contains ONLY `__init__.py`, `base.py`, and `model_backup.py` (`ModelBackupRail`).
   - GitHub code search across `openJiuwen-ai/agent-core` for `ToolBudget`, `AuditRail`, and `CitationGrounding` all returned **`0` matches**.
   - `openjiuwen/harness/rails/tool_call_resilience_rail.py` only retries transient tool exceptions (`ON_TOOL_EXCEPTION`); it does NOT enforce tool allowlists/denylists, per-tool call caps, total call budgets, or secret-redacted audit logs.
   - `openjiuwen/harness/rails/security/tool_security_rail.py` (`PermissionInterruptRail`) belongs to the heavyweight `DeepAgent` harness layer (`agent_shield` + interactive `ConfirmInterruptRail` UI prompts), NOT headless `openjiuwen.core.single_agent` (`ReActAgent` / `BaseAgent`) pipelines.
   - Recent commit `c6d6994d13` (`feat(core): McpServerConfig support config allowed_tools`) filters MCP server tool discovery only; it does not enforce runtime call budgets, per-tool caps, denylists, or cross-tool redacted auditing for local + MCP tools.
   - Does **NOT** overlap with PR #3731 (`DefaultLogger` console stream) or merged PR #3753 (Pydantic `ConfigDict`).
2. **Real Engineering Value for All `openjiuwen.core` Users**:
   - Any headless `ReActAgent` / `BaseAgent` running in CI, batch workers, MCP servers, or enterprise APIs needs deterministic protection against runaway tool loops, unauthorized tool calls, and credential leakage in tool audit logs.
   - Correctly handles a subtle `@rail` decorator contract in `openjiuwen/core/single_agent/rail/base.py`: when `before_tool_call` triggers `ctx.request_force_finish(...)`, the decorator skips the tool body **but still runs `finally: await ctx.fire(AFTER_TOOL_CALL)`**. `ToolBudgetAuditRail` tracks an `_active_calls` stack so blocked calls are NEVER double-recorded as `"ok"` in `after_tool_call`.
3. **Strict Scope Boundary (Zero LunHeng Business Code)**:
   - Contains **0** references to LunHeng, academic peer review, manuscripts, LaTeX, citations, or any competition-specific schemas.
   - 100% generic, Apache-2.0 licensed, zero new third-party dependencies, opt-in only (zero impact on agents that do not register `ToolBudgetAuditRail`).

---

## 3. Local Artifacts Ready for Author Review (Zero Remote Writes)

All files remain strictly local under `release/V8-Round4/upstream_contributions/`:
- `tool_budget_audit.py` — standalone implementation matching the proposed upstream module
- `test_upstream_candidate.py` — self-contained pytest suite executed directly against installed `openjiuwen 0.1.19.post2`
- `tool_budget_audit_upstream.patch` — clean minimal unified diff against `openJiuwen-ai/agent-core@develop`
- `UPSTREAM_CONTRIBUTION_ASSESSMENT.md` — this assessment & fresh live upstream audit
- `PR_DRAFT_READY_FOR_USER_REVIEW.md` — ready-to-review PR body + manual push & CLA checklist awaiting explicit user authorization
