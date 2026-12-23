# Dispatch outcome — ada-scenario-suite-classify-empty-transc-f44475

Follow-ups from `ada-scenario-smoke-failure-loop-burning-fe82b2`
(2026-12-07 LiteLLM 429/400 cascade). All three items done; commits on
two dispatch branches, nothing pushed, nothing deployed.

## 1. ada-voice — empty-transcript provider outages → infra

Repo: `~/CascadeProjects/ada-voice-wt-20261208-205922-follow-ups`,
branch `dispatch/20261208-205922-follow-ups-from-ada-scenario-s`,
commit `cb0d288` (3 files, +176/-5).

- `scripts/scenario-live.py`: new `provider_dead_signals(events)`
  collects upstream-outage evidence — `live_reconnecting`,
  `live_budget_hold`, `live_stalled`, `response_interrupted` **with a
  reason** (the text provider's all-legs-failed terminal event; Live
  barge-in carries no reason), `error` events, and `connection_closed`
  (mid-turn ws drop). New `_silent_turn(events)`: no
  transcript/completion/tool/error events at all. `user_transcript`
  (input echo) deliberately does NOT count — a dead chain can still
  transcribe the prompt.
- In `main()`'s turn loop: a **failed** Ada-kind turn
  (text/audio/speech/upload/reconnect — driver turns
  gev_bridge/vcast_display/http_check excluded) carrying those signals
  prints `PROVIDER-DEAD:` and breaks; after results are written the run
  exits **3 (infra)** instead of 1. Also hardened: reason-carrying
  `response_interrupted` counts as turn completion (stops burning the
  settle timeout), `ensure_ws` catches generic connect exceptions,
  reconnect-turn connect failure returns 3, and `upload_error` turns
  can't false-positive as silent.
- `scripts/scenario-report.py`: `PROVIDER_DEAD_RE` matches the marker
  on rc-1 output as a fallback → `infra` + outage streak (rc 3 already
  mapped to infra). Two consecutive quota/infra results still trip the
  skip-quota sentinel — which is what was missing: plain `fail` never
  tripped it.
- `tests/test_scenario_live_harness.py`: +4 tests (text-mode signal,
  live-mode signals, healthy/barge-in negative, connection_closed,
  silent-turn incl. user_transcript exclusion). **11/11 pass**
  (run standalone — no pytest/websockets on this host; websockets
  stubbed for import only).

Effect: during a total provider outage the first dead turn aborts the
scenario as infra; the sentinel trips after 2 and the rest of the tier
records `skip-quota` — the ~2h × all-scenarios burn per fire is gone.

## 2. chaba — bench-edu-manage.py runaway guards

Repo: this worktree, branch
`dispatch/20261208-205922-follow-ups-from-ada-scenario-s`, commit
`61406ae0cdd` (+170/-1 across two files).

`scripts/bench-edu-manage.py` (+162):

- `ollama_preflight(root, model, min_toks)` — runs before any
  ollama-backed lane (hermes, clawbot `--clawbot-ollama`; lanes are
  detected by `base == OLLAMA_URL + "/v1"`, so gateway-routed hermes is
  correctly skipped). Checks: `/api/version` reachability → model
  presence in `/api/tags` (a missing model 4xxs every call) → `/api/ps`
  VRAM-share report when resident → timed `/api/generate`
  (`num_predict: 24`) measuring `eval_count/eval_duration` tok/s —
  same formula as `scripts/bench-hermes.py`. Below the floor → exit 2
  with a message pointing at llama3.2:3b/qwen3:0.6b.
- New flags: `--ollama-min-toks` (default **8.0**, 0 disables),
  `--no-ollama-preflight`, `--max-duration <s>` (0 = no cap; on expiry
  each lane stops at its next task boundary, remaining lanes/reps are
  skipped, partial results still written, `agg["duration_cap"]` stamped).
- Verified live against this host's ollama 0.40.18: `qwen3:4b` measured
  **6.0 tok/s → correctly FAILed the floor**; `hermes3:8b` absent →
  model-not-found FAIL; dead port → unreachable FAIL. `py_compile` +
  `--help` clean.

`stacks/idc02/litellm/config.yaml` (+8/-1): `router_settings.
allowed_fails: 2` already circuit-breaks dead legs, but
`cooldown_time: 60 → 300` — a 60s cooldown re-parked every dead leg
~once a minute, so each turn during a sustained outage still walked the
whole chain. 300s parks them ~5x longer; recovered legs re-enter on
next expiry. **idc02 is the canonical live config** — idc03's copy is
marked STALE rollback (gateway moved idc03→idc02 2026-12-06, MEM-1879);
the card's file path was correct.

## 3. LiteLLM fallback-chain review (optional)

Done as part of item 2's commit — findings:

- Fallback chains are already carefully ordered ($0-first per class,
  documented 2026-12-04) with dict-pinned `disable_fallbacks: true`
  legs preventing recursive expansion, and `ollama-llama3.2` deliberately
  dead-last (~4 tok/s CPU).
- The gap was cooldown duration, not missing circuit-breaking → bumped
  to 300s (above). No legs trimmed: the dead-last ollama/colab legs are
  intentional last resorts; removing them would turn "slow answer" into
  "no answer" for $0-only key classes.

## Verification summary

- ada-voice: `py_compile` clean; 11/11 harness tests pass.
- chaba: `py_compile` clean; preflight exercised live (3 scenarios);
  litellm YAML parses; pre-commit SSOT validation passed.
- Not pushed, not deployed — ada-voice rides the normal
dell→origin→`deploy-ada.sh` flow; litellm config deploys via the idc02
stack path whenever ops picks it up.

## Deliverable locations

- ada-voice commit `cb0d288` on
  `dispatch/20261208-205922-follow-ups-from-ada-scenario-s`
  (`~/CascadeProjects/ada-voice-wt-20261208-205922-follow-ups`)
- chaba commits `61406ae0cdd` + `a176136fe56` on
  `dispatch/20261208-205922-follow-ups-from-ada-scenario-s` (this
  worktree)
- SSOT trail: `docs/ssot/jobs/ada/2026-12-08-scenario-provider-dead-classify.yml`

lessons:
- LiteLLM already has a circuit breaker (router_settings
  allowed_fails/cooldown_time) — during a sustained outage the cooldown
  *duration* decides how often dead legs re-enter rotation, not its
  existence.
- scenario-live ws events include `user_transcript` (input echo) —
  counting it as "provider answered" would blind the silent-turn
  detector to exactly the outage it exists to catch.
- bench ollama preflight can measure real eval tok/s via
  /api/generate `eval_count`/`eval_duration` (same formula as
  bench-hermes.py) — no static VRAM/model-size table needed.
- `stacks/idc02/litellm/config.yaml` is canonical; the idc03 copy is a
  marked-stale rollback — deploy.sh there must not run without syncing.
