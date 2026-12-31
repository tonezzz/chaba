---
title: Devin & OpenCode Usage-Limit Governance
description: Verified root causes, shipped P0/P1/P2 pacing controls, rollback knobs, and open follow-ups preventing Devin quota exhaustion and OpenCode/LiteLLM billing lockouts.
tags: [devin, opencode, litellm, quota, rate-limit, pacing, governance]
created: 2026-12-28
updated: 2026-12-31
category: operations
status: verified
related: [board-api-write-door.md, wiki-panel-ui-standard.md, ansible-fleet-change-procedure.md]
search_keywords: [devin quota, opencode free lane, litellm phantom billing, daily completed cap, devin brake, aihub-credit-usage-sweep, verify-opencode-models, LITELLM_KEY_DEVNEST]
---

# Devin & OpenCode Usage-Limit Governance

Canonical operational runbook for preventing Devin Pro quota exhaustion, thundering-herd `/devin-lane` claim storms, and OpenCode/LiteLLM budget lockouts.

## 1. Executive Summary & Dec 25 Root Causes

On 2026-12-25, both Devin and OpenCode hit hard usage limits simultaneously:

1. **Devin Pro quota burnout & brake thrashing:** The `$15/mo` Pro plan weekly quota jumped `0% -> 100%` in ~47 hours (Dec 20–22, ~135 sessions/week ≈ 19/day), leaving `-$0.28` remaining on-demand balance (`$3.83` on-demand usage recorded). Fixed 30-minute brakes expired before quota reset, causing `/devin-lane` claim storms (`1,197` claims Dec 25, `4,263` Dec 26, `6,454` Dec 27, `2,784` Dec 28).
2. **LiteLLM phantom billing lockout:** Unpriced `*-free` Gemini deployments in `stacks/idc02/litellm/config.yaml` accrued `$40.34` of phantom spend, locking out `ocb` (`$10.0035/$10`) and pushing `litellm-proxy-budget` to `$116.35/$120`. Dec 26–28 also surfaced `$0.2221` residual billing from unzeroed cache/reasoning token costs on free Gemini legs.
3. **5-host hourly verify probe storm:** `opencode-models-verify` probed all routes independently from 5 hosts every hour under the `ada-sec1286` key.

### Live Baseline Snapshot (2026-12-29)

- **Devin usage (`2026-12-29T07:43:03Z`):** Daily `0%` (resets in 17m), Weekly `0%` (resets in 5d), on-demand `$3.83`, remaining balance `-$0.28`.
- **`/devin-lane` throughput:** `cap=3`, `effective_cap=3`. After P1 backoff shipped, Dec 29 claims dropped to `228` (**83 completed**, 1 failed, 13 RL, 8,209s hold) — still 4× higher than the sustainable ~19–20/day pace, confirming the need for P2 daily/weekly pacing.
- **LiteLLM DB (`idc02`, Dec 29):** `devnest=$0.0000/$20` (unused before P2), `litellm-probe=$0.0049/$2`, `ada-sec1286=$1.9157/$30`, `ocb=$5.7683/$50`, `chaba=$19.6767/$40`, `litellm-proxy-budget=$80.2897/$120`.

## 2. Shipped Controls (P0, P1, P2)

### P0 — Billing Unblock (`7364993833c`, merged 2026-12-25)

- Zero-priced 23 free-tier deployments (`input_cost_per_token: 0`, `output_cost_per_token: 0`) in `stacks/idc02/litellm/config.yaml` and documented policy in `docs/ssot/infrastructure/ssot.llm-gateway.yml` (`ocb` cap already raised `$10 -> $50`).
- Deployed to `idc02` via `playbooks/litellm-idc02-migration.yml` and restarted `litellm.service` via `playbooks/unit-lifecycle.yml`.
- Reconciled Dec phantom spend via LiteLLM Admin API: `ocb` `$10.5235 -> $3.2639/$50`, `litellm-proxy-budget` `$117.2375 -> $76.8989/$120`. Verified live `gemini-3.5-flash-lite-free` probe billed `$0`.

### P1 — Probe Consolidation, Key Isolation & Escalating Brakes (`164cdc2bea7`, merged 2026-12-28)

- **Single active prober + 6h slow cache:** `scripts/devnest/verify-opencode-models.py` added per-`(base, mid)` deduplication, `--from-mddb <host>` consumer mode, and `VERIFY_SLOW_INTERVAL_S=21600` for quota-scarce/paid/failing routes. `idc02` probes actively (`--probe-all-routes`); `con01`, `idc03`, `tony-dell`, and `tony-omen` consume from MDDB (`ssot.jobs.yml` + regenerated systemd units, converged via `playbooks/jobs-units-converge.yml`).
- **Dedicated probe key & zeroed cache/reasoning costs:** Minted `litellm-probe` (`$2/30d`, declared in `ssot.llm-gateway.yml`, stored in `idc02:~/.config/secrets/litellm-probe.env`). Zeroed `cache_read_input_token_cost`, `cache_creation_input_token_cost`, and `output_cost_per_reasoning_token` across all 18 free Gemini legs.
- **Quota-aware fleet brake & backoff:** `board-api.py` `/brake` added `source="quota"` (max 7d TTL, protected from overwrite by shorter runner rate-limit arms) and `escalate=True` scaling (`1800 -> 3600 -> 7200s` within 4h). `aihub-credit-usage-sweep.py` fixed negative balance parsing (`-$0.28 -> -0.28`), added reset-window parsing (`daily_reset_s` / `weekly_reset_s`), and added fail-open `_sync_devin_brake`. `runner-agent.py` added `claim-rejects.json` backoff (900s, invalidated on `updated` change) and passed `escalate: True` to `/brake`.

### P2 — Two-Layer Devin Pacing & `devnest` Key Default (2026-12-29)

- **Soft quota pacing (`scripts/ops/aihub-credit-usage-sweep.py`):** Added `DEVIN_PACE_DAILY_CAP_PCT` (default `25`) and `DEVIN_PACE_WEEKLY_RESERVE_PCT` (default `80`). When `remaining_balance_usd` is `None` or `<= 0`, `_sync_devin_brake` arms `source="quota"` brakes in priority order: `weekly_quota_100` -> `weekly_reserve_pace` -> `daily_quota_100` -> `daily_pace`, using reset-window TTLs (`>= 1800s`, fail-open).
- **Hard daily completed-session cap (`scripts/board/board-api.py`):** Added `BOARD_API_DEVIN_DAILY_COMPLETED_CAP` (`DEVIN_LANE_DAILY_COMPLETED_CAP`, default `0` = disabled) and `_seconds_until_ict_midnight(now_ts)`. `_devin_lane_gate` denies new acquires with `reason="daily_cap"` and `retry_after_s` until next 00:00 ICT once today's `completed >= cap` (checked after `rate_limit_hold` and `stagger`, before global `cap`). Increments `denied_daily_cap` and exposes `daily_completed_cap` + `today_completed` in `status`/`check`.
- **Ansible convergence (`idc03`):** Declared `board_api_devin_daily_cap: 20` in `ansible/inventory/host_vars/idc03/vars.yml`, rendered via `ansible/playbooks/templates/board-api-devin-cap.conf.j2`, and added `XDG_RUNTIME_DIR: /run/user/1000` plus read-only reporting of both env vars in `ansible/playbooks/board-api-devin-cap.yml`.
- **Automated OpenCode key routing (`scripts/board/runner-agent.py`):** In `launch_profile_dispatch`, empty `action.llm_key_alias` now defaults to `DEVNEST` with shell fallback `${LITELLM_KEY_DEVNEST:-${LITELLM_KEY_ADA:-}}` so hosts without `LITELLM_KEY_DEVNEST` do not break. Explicit aliases remain strict. `tools.runner_agent.sha256` bumped in `scripts/devin/runner-tooling.manifest.json`.

### Already-Live Dec 28–29 Improvements (Do Not Redo)

- `litellm-router-fallbacks-for-raw-paid-ge-4e2ece` merged (`e2cbe549`) and closed `done` (2026-12-28).
- `OPENCODE_STAGED_LANE_HOSTS` covers all 5 hosts (`idc02,con01,mn01,tony-omen,tony-dell`) with `OPENCODE_LANES=1`.
- `agent-local` is already `disabled: False` in `opencode.json` across all 5 hosts (`opencode-free-lane-default-model-dead` failed on `claude` executor exit=1, not `agent-local`).

## 3. Verification Commands & Rollback Knobs

### Verification

```bash
# Check live /devin-lane gate & daily pacing counters
curl -sS -X POST https://idc03.taila0626a.ts.net:10000/devin-lane \
  -H 'Content-Type: application/json' \
  -d '{"op":"status","host":"tony-dell"}' | jq '{cap,effective_cap,inflight,daily_completed_cap,today_completed,would_deny,brake}'

# Check board-api health
curl -sS https://idc03.taila0626a.ts.net:10000/health

# Dry-run Ansible check for idc03 devin-cap drop-in
cd ~/CascadeProjects/chaba && scripts/ansible-run.sh playbooks/board-api-devin-cap.yml --check --diff --limit idc03

# Unit test suite
pytest -q tests/ops/test_aihub_credit_usage_sweep.py tests/board/test_devin_lane_gate.py \
  tests/board/test_fleet_rate_limit_brake.py tests/board/test_runner_tooling_contract.py
```

### Rollback Knobs

| Control | Disable / Rollback | Effect |
|---|---|---|
| Daily completed-session cap | Set `board_api_devin_daily_cap: 0` in `ansible/inventory/host_vars/idc03/vars.yml`, converge `board-api-devin-cap.yml`, restart `chaba-board-api.service` | Unlimited daily completions; keeps concurrency `cap=3` |
| Entire `/devin-lane` gate | `BOARD_API_DEVIN_GATE=0` on `chaba-board-api.service` | Always grants acquire; continues recording stats |
| Soft quota pacing (daily/weekly) | `DEVIN_PACE_DAILY_CAP_PCT=0` / `DEVIN_PACE_WEEKLY_RESERVE_PCT=0` in `aihub-credit-usage-sweep` env | Falls back to hard `100%` quota brakes only |
| Active quota brake | `POST /brake {"host":"tony","clear_all":true}` | Clears active fleet brake immediately |
| `devnest` key default | Set explicit `action.llm_key_alias: "ada"` on a card or revert `launch_profile_dispatch` | Routes profile runs back to `LITELLM_KEY_ADA` |

### Dec 30 Live Verification & `devnest` Rollout

- **Pacing live on `idc03`:** `daily_completed_cap=20`, `today_completed=69`, `would_deny="daily_cap"`, `denied_daily_cap=4476` observed live 2026-12-30.
- **`devnest` key rotated & deployed to all 6 runner hosts:** Orphaned `$0` token removed; fresh `$20/30d` unrestricted `devnest` token deployed to `~/.config/secrets/litellm-devnest.env` (`0600`) across `idc02`, `idc03`, `tony-dell`, `con01`, `tony-omen`, `mn01`, declared in `host_vars/*/vars.yml`, and encrypted into each host's `vault.yml`.
- **Unified OpenCode key resolution:** `_opencode_key_shell()` in `scripts/board/runner-agent.py` now serves both staged (`launch_profile_dispatch`) and non-staged OpenCode launchers — empty `llm_key_alias` defaults to `LITELLM_KEY_DEVNEST` with `ADA -> CHABA -> LITELLM_KEY` fallback; explicit aliases remain strict.

### Dec 31 Cap-Denial Backoff & `day_cap` Reconciliation

- **Server (`scripts/board/board-api.py`):** Added `BOARD_API_DEVIN_DAY_CAP` (`60` on `idc03` via `board_api_devin_day_cap` in `host_vars/idc03/vars.yml`, 3× safety ceiling over `daily_completed_cap=20`, enforced on `claims + adopted` for new acquires only; `refresh`/`presence` exempt), deterministic jittered `cap` retry hint (`BOARD_API_DEVIN_CAP_RETRY_S` default `60` + `[0, 30)s` per-host offset), `day_cap`/`day_used` fields on `status`/`check`/`acquire`, and per-actor counters (`claims_by_owner`, `claims_by_host`, `denied_by_owner`).
- **Clients (`scripts/board/runner-agent.py`, `scripts/board/kanban-dispatch.py`):** Added local denial caching (`devin-lane-cache.json` / `/tmp/kanban-dispatch-devin-lane-*.json`, capped at `300s`) and a `60s` `status` debounce floor in `kanban-dispatch.py` to stop the `183k/day` denied-poll storm while `daily_cap` or `cap` is active. Grants and `cap` releases clear the cache immediately; `rate_limit_hold`/`stagger` cache entries clear early if the fleet brake disappears.

## 4. Open Follow-Ups

1. ~~**Triage/close cards:**~~ **Done (2026-12-30):** `budget-watch-ocb`, `opencode-free-lane-default-model-dead`, `devin-lane-provider-informed-escalating-cd0d37`, and `litellm-verify-probe-key-budget-ada-sec1286` are all `column=done, status=done`.
2. ~~**Provision `LITELLM_KEY_DEVNEST` on remaining runners:**~~ **Done (2026-12-30):** Rotated unused `devnest` token, deployed `~/.config/secrets/litellm-devnest.env` to all 6 runner hosts (`idc02`, `idc03`, `tony-dell`, `con01`, `tony-omen`, `mn01`), declared/vault-seeded across all 6 `host_vars`, and unified the secondary default in `runner-agent.py` via `_opencode_key_shell()`.
3. **Tune pacing thresholds (Dec 30 – Jan 1):** Observe `today_completed`, `denied_daily_cap`, and Devin weekly quota burn across 3 days. Adjust `board_api_devin_daily_cap` (`20`), `DEVIN_PACE_DAILY_CAP_PCT` (`25`), and `DEVIN_PACE_WEEKLY_RESERVE_PCT` (`80`) based on actual weekly reset headroom.
4. ~~**Plan decision:**~~ **Decided (2026-12-31):** **No Devin on-demand top-up** — operate strictly inside the Pro `$15/mo` included quota. `eval_devin_usage()` in `scripts/ops/aihub-credit-usage-sweep.py` still parses `remaining_balance_usd` for `_sync_devin_brake`, but no longer fires 12h `crit` focus-inbox alerts on negative on-demand balance (`DEVIN_ALERT_ON_DEMAND_BALANCE=0` default; set `=1` to re-enable). All 7 runners (including `tony-macbook`) now run the denial-caching `runner-agent`.
