# dispatch-outcome — ada-scenario-smoke-failure-loop-burning-fe82b2 (ADA-2059)

## What was found

The smoke suite was the victim, not the disease. Since 2026-12-06 ~15:35
(post omen driver-fix reboot) ada-dev's **entire text chain was dead**:
OpenRouter `:free` daily cap, the OR paid key at its $30/$30 hard limit
("does not reset"), and Gemini free-key quota — every turn ended in
LiteLLM 429/400 → empty transcript → `fail (2 runs)` for all ~47 smoke
scenarios, ~2h per hourly fire.

The ExecCondition provider gate could not see it: the copy deployed on
idc03 (`~/.local/share/ada-scenario-runner/scenario-provider-gate.py`,
staged 2026-11-25) has `--live-url` remote mode that probes only HTTP
reachability and skips the journal quota probe (no local journal for a
remote backend). That remote mode never merged to master — 12 days of
deployed/repo drift.

GPU burn had two engines: (a) every failing turn walked the whole
LiteLLM fallback chain onto omen's ollama legs, and (b) a runaway
`scripts/bench-edu-manage.py --lanes clawbot hermes --ollama-model
hermes3:8b --ollama-timeout 300` (idc02 pid 285595, opencode session
`ansible-symmetric-timeout`, ~3.5h) streaming direct `/api/chat` to
omen:11434 — hermes3:8b cannot fit the 4GB GTX 1650, so ~4tok/s
CPU-offload + 300s timeouts + retries produced the bulk of the 21k
HTTP 400s and constant load/evict thrash (bge-m3 starved).

## What changed (commit ac83c56a954, branch dispatch/25691207-164954-ada-scenario-smoke-failure-loo)

- `scripts/ada/scenario-provider-gate.py`
  - Ported `--live-url` remote-provider mode into the repo version
    (check_remote_alive, remote branch in main) — closes the drift.
  - New `check_rest_canary()`: ONE `POST /v1/chat/completions`
    (max_tokens=16, 55s timeout) through the env file's
    `ADA_GEMINI_REST_BASE_URL` + `ADA_GEMINI_REST_API_KEY`, model =
    `--canary-model` → `ADA_TEXT_MODEL` → `or-free-nemotron-nano`.
    Dead chain → verdict `upstream-dead` → `skip-quota` report docs,
    zero sessions opened. Missing REST env → `skip`, never gates.
- `stacks/services/ada-scenario-runner/install.sh` — stages the gate +
  `chaba_event.py` into `~/.local/share/ada-scenario-runner/` so future
  deploys refresh the staged copy instead of drifting.
- `tests/ada/test_scenario_provider_gate.py` — 8 new tests (remote
  alive, canary ok/http-error/timeout/skip, remote verdict chain);
  17/17 pass.
- `docs/ssot/jobs/ada/2026-12-07-ada-scenario-smoke-upstream-dead-canary.yml`
  — full investigation trail.

## Ops actions taken

- Killed idc02 pid 285595 (runaway hermes3:8b bench). Reversible —
  results only write at end; rerun with llama3.2:3b/qwen3:0.6b.
- Verified omen after kill: GPU 0% util, 62MiB VRAM (was ~2.6GiB used,
  constant evictions).
- Filed follow-up card ADA-2065 (ada-voice empty-transcript
  classification, bench model-fit guard, LiteLLM chain review).

## Verification

- `pytest tests/ada/test_scenario_provider_gate.py` — 17 passed.
- Live `--dry-run` on idc03 with the smoke ExecCondition args against
  the real chain: `upstream-dead — REST text lane cannot serve
  or-free-nemotron-nano — chat probe HTTP 429 ...free-models-per-day-
  high-balance`, exit 1 → next hourly fire (once deployed) records
  skip-quota on all smoke scenarios instead of fail×2.

## NOT deployed (dispatch scope)

To activate: merge to master, then on idc03 run
`stacks/services/ada-scenario-runner/install.sh` (or manually
`install -m0755 scripts/ada/scenario-provider-gate.py
~/.local/share/ada-scenario-runner/`). The currently-running smoke
container still uses the old staged gate until then.

Residual (needs Tony/time, carded): OR paid key $30/$30 exhausted —
replace key or stay free-only; provider recovery itself is external
(OR :free daily cap resets; Gemini quota recovers).

lessons:
- Remote-mode ExecCondition gates that skip the journal quota probe need a live upstream canary — HTTP reachability of the backend says nothing about provider-chain health.
- Staged deploy copies drift silently: idc03's gate had --live-url for 12 days while master didn't; install.sh must own every staged file.
- Bench scripts need model-fit guards — hermes3:8b on a 4GB GTX 1650 CPU-offloads to ~4tok/s and turns one bench run into a 20k-request retry storm.
- Empty-transcript scenario failures classify as plain 'fail', so provider-wide outages never trip the quota/infra sentinel — classification gaps turn outages into multi-hour burn loops.
