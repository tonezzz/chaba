# NestCode Stage-1 `pc` CLI smoke report (`OPS-3891` Phase 1)

Date: 2027-01-01 · Module: `scripts/nestcode/stage1_pc.py` · Tests: `tests/nestcode/test_stage1_pc.py` (`9 passed in 0.13s`)
Backend: LiteLLM (`gemini-3.5-flash-lite-free`, free tier, `$0`) · Timeout: `25s` · Context budget: `4096 B`

## Results (5/5 `ok`, native `json_schema`)

| Ref | Card ID | `ok` | Mode | Context files | Context B | Latency | Tokens (in/out) |
|---|---|---|---|---|---:|---:|---:|
| `SYS-3737` | `aihub-eval-js-wedged-tab-auto-recovery-f-d762aa` | `true` | `json_schema` | `scripts/lib/settrade_api.py` (1) | 4095 | 2158 ms | 1751 / 216 |
| `KNB-3881` | `colab-pack-kanban-triage-scorer` | `true` | `json_schema` | *(none)* (0) | 0 | 1742 ms | 417 / 244 |
| `BEN-3079` | `conformance-lib-bench-ungated-staging` | `true` | `json_schema` | *(none)* (0) | 0 | 1323 ms | 416 / 168 |
| `OPS-3787` | `deploy-phoneapp-py-live-vitals-status-js-092889` | `true` | `json_schema` | `scripts/host/chaba-phone/phoneapp.py`, `scripts/chaba/fleet-status.py` (2) | 4096 | 1987 ms | 1750 / 289 |
| `OPS-3891` | `nestcode-pc-primer-canary` | `true` | `json_schema` | `scripts/nestcode/stage1_pc.py`, `evals/nestcode/run_eval.py` (2) | 4096 | 1787 ms | 2407 / 199 |

- **Parse / structured-output rate:** **5/5 (100%)** using native `response_format: json_schema` (no HTTP 400 fallback needed).
- **Latency:** `1.32–2.16 s` per card (well under the `15 s` fail-open runner budget).
- **Token volume:** `416–2407` prompt tokens, `168–289` completion tokens.

## Excerpts (symbol grounding check)

- **`OPS-3891`** (grounded in `stage1_pc.py` + `run_eval.py`):
  > `4. Extract relevant file paths from the specification and any touched paths using extract_code_paths.`
  > `5. Build a bounded repository context outline using build_repo_context with max_bytes=4096.`
- **`SYS-3737`** (grounded in `settrade_api.py` only):
  > `2. Locate scripts/ops/aihub-cmd.py where eval_js execution or remote command dispatch handles the browser bridge response.`
  > `5. Automatically trigger a tab reload ... 6. Retry the eval_js payload exactly once after the reload completes successfully.`
- **`OPS-3787`** (grounded in `phoneapp.py` + `fleet-status.py`):
  > `4. Ensure the playbook scp-transfers and sha256-verifies the canonical scripts/host/chaba-phone/phoneapp.py, restarts via svc.sh, and polls port 8000.`
  > `6. Run scripts/chaba/fleet-status.py --check to confirm the phone line shows status.json is less than 1 minute old...`

## Observations for Phase 2 (`runner-agent.py` canary)

1. **Per-file context cap recommended:** On `SYS-3737`, the first file in `touched_paths` (`scripts/lib/settrade_api.py`) consumed 4095/4096 bytes and starved `scripts/ops/aihub-cmd.py` (the primary target). Adding a per-file cap (e.g. `~1500 B`) or prioritizing files explicitly named in `spec` over `touched_paths` will keep multi-file tasks balanced.
2. **Coding-card eligibility filter matters:** `BEN-3079` and `OPS-3787` are primarily Ansible/ops cards whose specs happen to cite `.py` files — Phase 2/3 gating (`task_class == "repo_fix"` + code extension, excluding `ansible/`/`docs/`/`ssot/`) avoids spending Stage-1 calls on non-code dispatches.
3. **Minor wording drift on `OPS-3891`:** Step 7 wrote `json_object response format` while the live call used `json_schema` (expected — the card spec predated our implementation choice). The advisory anti-anchoring header covers this.
