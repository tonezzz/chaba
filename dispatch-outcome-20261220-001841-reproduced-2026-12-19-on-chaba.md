# dispatch outcome — executor-contract-tests-lane-gate-isolation

## What changed

`tests/board/test_executor_contract.py` only (+83/-14). The root cause:
`runner-agent.py` defaults `API` to the LIVE idc03 board-api
(`https://idc03.taila0626a.ts.net:10000`), so `start_task`'s devin
dispatch path called the real `/devin-lane` fleet semaphore
(`devin_lane_acquire` → `_devin_lane_post`). Two test classes exercised
that path without a stub:

- `KkMacExecutorContractTest` — the kk_mac try-first fallback tests
  (`test_start_ineligible_falls_back_in_claim`,
  `test_start_unservable_goes_next_lane`) fall through to the devin
  dispatch spawn, which acquires a fleet lease.
- `ClaudeExecutorContractTest.test_devin_path_unchanged` — the devin
  pin takes the same `dispatch_bin == DISPATCH` gate (claude-dispatch
  units skip it, which is why only this one claude test failed).

`StartTaskContractTest` and `ClaudeAutoRouteContractTest` already
stubbed `devin_lane_acquire`; `KanbanDispatchContractTest` already set
`DEVIN_LANE_ON = False`.

## Live-state dependencies found (audit) and how each is stubbed

| Dependency | Live state read | Where reachable | Stub |
|---|---|---|---|
| `/devin-lane` semaphore (`devin_lane_acquire/release/presence/status` via `_devin_lane_post`) | POST to live board-api; a real fleet hold/cap denies the claim | `start_task` devin path (`dispatch_bin == DISPATCH`); also `claim_pass`/`finish_pass` (not exercised here) | `m.DEVIN_LANE_ON = False` in setUp of `KkMacExecutorContractTest`, `ClaudeExecutorContractTest`, `ClaudeAutoRouteContractTest`, `StartTaskContractTest` — covers ALL lane ops, not just acquire; existing per-test `devin_lane_acquire` lambdas kept |
| `kk_mac_probe()` | live heartbeat/MDDB probe via `kk_mac_admission.snapshot()`, 60s `_KK_PROBE` cache | `claimable`/`executor_defer_reason` for `executor=kk_mac_local` when the lane isn't servable locally | default `m.kk_mac_probe = lambda: {"eligible": False}` in `KkMacExecutorContractTest.setUp`; the two tests needing "live elsewhere" already override per-test |
| `dt_module()` → `dispatch_task.build_task_text` | lesson primer = full docs/ssot rescan + MDDB fetch (this is why one test took ~37s) | every `start_task` devin-path test | `m.dt_module = lambda: None` (spec+RAILS fallback) in `StartTaskContractTest`, `KkMacExecutorContractTest`, `ClaudeExecutorContractTest` (`ClaudeAutoRouteContractTest` already had it) |
| `task_runtime()` | host capability probe (systemd vs launchd), cached `_RT`; a launchd/macOS host takes different claimable/start branches | `claimable`/`executor_defer_reason`/`start_task` on every class exercising them | `m.task_runtime = lambda: "systemd"` in `ClaimableContractTest`, `UnstagedOpencodeHoldTest`, `SelfStaleGateTest`, `StartTaskContractTest`, `KkMacExecutorContractTest`, `ClaudeExecutorContractTest`, `ClaudeAutoRouteContractTest` (`KkMacLaneTimeoutTest` already had it) |
| `api()` | live board-api GET/POST (comment writes are real comms) | `start_task` comment paths (auto-claude fallback, kk_mac decline, model-drop) | `m.api = lambda *a, **k: {}` in `StartTaskContractTest`, `ClaudeExecutorContractTest` (kk/auto-route classes already stubbed it) |
| `claude_lane_ready()` → `claude_auth_ok()` | shells out to `claude auth status` (live binary probe, 60s cache) | only for `executor_source` auto-routed claude cards | `m.claude_lane_ready = lambda: False` in `ClaudeExecutorContractTest` (defense; unreachable for declared pins). `ClaudeAutoRouteContractTest` already stubs it |
| `_paid_spend_today()` → `lane_gate.load_ledger()` | live metrics ledger at `~/.local/state/opencode-lane/metrics.jsonl` | `prepare_profile_dispatch` for paid dispatches (`_paid_dispatch` + `paid_approved`), `_paid_frontier_defer` | `mock.patch.object(mod, "_paid_spend_today", return_value=0.0)` in `test_paid_frontier_admits_declared_s1_canary` — previously read the real ledger and would flake whenever the host's daily paid spend ≥ `PAID_FRONTIER_DAILY_CAP_USD` ($10). The cap-gate test already mocked it |

Audited but NOT live-state (no stub needed):

- `_staged_lane_defer` → `lane_gate.admit`/`load_stage` reads
  `~/.local/state/opencode-lane/stage.json`, but only fires for
  `executor=opencode` defer checks whose `lane_envelope.target_host`
  matches HOST — every test envelope is `{"id": "env-1"}` (no
  target_host → early return) or the whole `oc_profiles_module` is
  faked. Latent only.
- `fleet_brake_*`/`ratelimit_blocked*` — claim_pass/verdict_pass only;
  this file never calls those passes.
- `classify_lane`, `lane_model`, `model_provider`,
  `model_valid_for_executor`, `card_profile`, `kk_mac_contract_ok`,
  `executor_auto`, `_lane_envelope_conflict` — pure table/file logic.
- `self_stale_reason` — dev-run (`__file__` outside `~/.local/bin`)
  is never stale by design.
- `push_capable`/`push_guard_reason`/`_repo_checkout` — already stubbed
  or read-only config (`repos.conf`, ssot repo files).
- `finish_kk_mac_lane`/`finish_opencode_lane`/`finish_profile_dispatch`
  — file-only under stubbed HOME; no api/lane calls.
- `nlm_available`, `claude_bin`, `opencode_needs_standalone` —
  unreachable (no nlm_batch cards; claude probe covered above).

## Verification

- Reproduced first: `test_devin_path_unchanged` FAILED pre-fix with
  `devin-lane gate: fleet devin concurrency cap reached`.
- The fleet gate is STILL actively denying right now —
  `/devin-lane status` shows `gate:true, inflight:3/3,
  would_deny:"cap"` plus a live fleet brake hold
  (`until` ≈ +30min, sig RateLimit by tony-macbook). The green run
  below happened during that hold — no simulated state needed.
- `python3 -m unittest tests.board.test_executor_contract` →
  **144 tests, OK, 4.0s** (the dt_module stub also removed the ~37s
  live primer scan per devin-path test).
- The 3 originally failing tests pass individually in 0.04s.

## spec_coverage

```yaml
spec_coverage:
  - item: "find where the lane gate state is read in the dispatch/start path"
    status: done
    note: "runner-agent.py start_task -> devin_lane_acquire -> _devin_lane_post POST {API}/devin-lane; API defaults to live idc03 board-api"
  - item: "inject a fixture/stub in the test setUp so tests are hermetic regardless of live fleet holds"
    status: done
    note: "DEVIN_LANE_ON=False module-attr stub in every class that can reach the gate (covers acquire/release/presence/status)"
  - item: "apply to ALL tests in test_executor_contract.py that can hit the gate, not just the 3 observed"
    status: done
    note: "all start_task/claimable-exercising classes audited + stubbed; table above"
  - item: "audit the file for other live-state reads (rate limits, host capability probes, ollama reachability)"
    status: done
    note: "found+stubbed: kk_mac_probe (MDDB), dt_module primer (MDDB), task_runtime (host), api() (live POST), claude_lane_ready (subprocess), _paid_spend_today (live ledger); fleet_brake/_staged_lane_defer audited unreachable"
  - item: "the 3 tests pass during an active fleet hold (verify by simulating a hold state if possible)"
    status: done
    note: "real hold+cap active during verification — /devin-lane status would_deny=cap, acquire denied; suite green"
  - item: "unittest tests.board.test_executor_contract is green"
    status: done
    note: "144 tests OK in 4.0s"
  - item: "a comment on the card names every live-state dependency found and how each is stubbed"
    status: done
    note: "posted to card comms; full table in this doc"
```

lessons:

- runner-agent.py's `API` defaults to the LIVE idc03 board-api — any
  runner-agent function that calls `api()`/`_devin_lane_post()` from a
  test hits production unless stubbed; `DEVIN_LANE_ON=False` is the
  broad kill-switch (all lane ops), `devin_lane_acquire` lambda only
  covers acquire.
- `start_task`'s devin path also runs `dt_module().build_task_text` —
  the lesson primer rescans docs/ssot + MDDB (~37s/test); stub
  `dt_module = lambda: None` for speed AND hermeticity.
- `task_runtime()` caches the host runtime — without a stub,
  claimable/start_task tests diverge on launchd (macOS) runners.
- `prepare_profile_dispatch` for paid-frontier cards reads the live
  lane metrics ledger via `_paid_spend_today` — mock it or a host
  over the daily cap flakes admission tests.
- `kk_mac_probe` is a live MDDB/heartbeat probe behind a 60s module
  cache — default-stub it in setUp; per-test overrides still win.
