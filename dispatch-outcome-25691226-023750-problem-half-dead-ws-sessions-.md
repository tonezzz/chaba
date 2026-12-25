# Dispatch outcome — ada-voice-zombie-session-reaper-kill-ws-f21998 (attempt 2)

## Task

Kill half-dead `/ws` sessions that linger for hours: both directions
silent past a threshold -> clean ws close so normal teardown runs
(pending-notify drain, conversation `session_reaped` event). Verified
problem 2026-12-25 on ada-ha-ada: sessions e5f114d911 + 47802e7762 sat
'connected' with zero live audio while deferred-notify spammed
"send_client_content' on NoneType" every ~15s until a service restart.

## Repo note

Dispatch meta says `repo: chaba`, but the code lives in **ada-voice**.
Followed precedent: `./ada-voice-wt` inside this worktree is a worktree
of `~/CascadeProjects/ada-voice` on branch
`dispatch/25691226-023750-problem-half-dead-ws-sessions-`, commit
**`c92fdd3c`** on top of `origin/main` `c5b6c39c`. `git push` and
`deploy-ada.sh` are dispatch-guard BLOCKED — the branch is local-only;
merge-sweep/operator must merge into ada-voice `main` before deploy.

## What happened this attempt

Attempt 1 (con01, 20261225-193316) did the full implementation and
attached `reaper-051c228.patch.txt` to the card, then died to a
provider rate-limit before close-out (exit=1, dirty-worktree guard
flagged 1 uncommitted file). This attempt recovered that patch,
re-verified every anchor against current `origin/main` (all present —
`_text_only`, `provider_ref`, `closed`, `_live_sessions`,
`notify_parked` wall-clock `ts`, provider flags `_turn_open` /
`_response_active` /
`_tools_in_flight` / `_live_input_transcript`), applied via `git am`
(clean, no fuzz), reviewed the merged result in context, amended the
job doc's deploy/verification sections to reflect attempt 2, and
re-ran all gates on tony-dell's real `.venv` (py3.14).

## What changed (ada-voice-wt @ c92fdd3c)

- `pwa_server.py` — `SESSION_IDLE_REAP_S` env (default 900, 0
  disables) + `_SESSION_REAPER_TICK_S=2.0`; `speech_state` gains
  monotonic `client_frame_at` (stamped on ANY inbound ws message in
  `browser_to_provider`, timeouts don't count) and `provider_event_at`
  (stamped on ANY provider event in `pump()`); `_idle_reap_blocker()`
  guards pending user turns (fresh `pending_at`), mid-utterance
  transcripts, open/active provider turns, in-flight tool calls, and
  fresh notifies (queued `_notify_queued_at` or parked `notify_parked`
  — both recency-based so a stuck queue on a corpse ages out instead of
  pinning the session); `_session_idle_reaper()` sibling task spawned
  per non-text session closes ws 1001 after a bounded (2s) `session_reaped`
  text frame; `closed.set()` runs the standard finally teardown.
- `backend/realtime_provider.py` — `_notify_queued_at` monotonic stamp
  on both notify enqueue paths + restamp on `_carry_pending_notifications`
  provider swap.
- `.env.example` — `ADA_SESSION_IDLE_REAP_S` documented.
- `tests/test_session_idle_reaper.py` — 16 tests: spec trio (idle->
  close 1001 + `session_reaped` event + client heads-up frame; recent
  PCM survives; pending-turn survives) plus stale-pending reap,
  provider-activity reset, every blocker guard, disabled=0, hung-send
  bounded close.
- `docs/ssot/jobs/ada/2026-12-25-zombie-session-reaper.yml` — job doc
  (design rationale, deploy state, lessons).

## Verification (tony-dell, `~/CascadeProjects/ada-voice/.venv`)

- `pytest tests/test_session_idle_reaper.py` — **16/16 pass**.
- `pytest test_notify_durability + test_text_lane_routing +
  test_dead_turn + reaper` — **57/57 pass**.
- `scripts/tool-lint.py` — clean (68 pre-existing warnings).
- Full `pytest tests/ -x -q` — **2275 passed, 5 skipped, 33 subtests,
  267s** — completely green, no flakes this run.
- `py_compile` clean on all touched files.
- NOT verified live: push + `deploy-ada.sh idc03` are guard-blocked;
  deploy gate re-runs the full suite on idc03 before restart anyway.

## Remaining (post-merge ops)

1. Merge `dispatch/25691226-023750-problem-half-dead-ws-sessions-`
   (c92fdd3c) into ada-voice `main`; run `scripts/deploy-ada.sh` on
   idc03 per repo AGENTS.md (drain + gates + restart built in).
2. Optional: set `ADA_SESSION_IDLE_REAP_S` per-unit if 900s default is
   wrong for a lane; 0 disables.
3. Watch journal for `idle reaped` warnings + `session_reaped`
   conversation events after deploy.

spec_coverage:
  - item: "Reaper in pwa_server.py session loop near stall_watchdog"
    status: done
    note: "_session_idle_reaper spawned as sibling task in the tasks set next to stall_watchdog (pwa_server.py ~L2454), non-text sessions only"
  - item: "Track per-session last-activity monotonic (client PCM frame, provider audio/event)"
    status: done
    note: "speech_state.client_frame_at on any inbound ws message; provider_event_at on any provider event in pump()"
  - item: "Close when BOTH directions silent > ADA_SESSION_IDLE_REAP_S (default 900, 0 disables)"
    status: done
    note: "module env constant; reaper requires client_idle>idle_s AND provider_idle>idle_s"
  - item: "Not in armed/pending state; clean close 1000/1001 so teardown runs (pending-notify drain, log_event 'session_reaped')"
    status: done
    note: "close code 1001 after bounded session_reaped frame; closed.set() runs standard finally; conversation.log_event('session_reaped') emitted"
  - item: "Must NOT reap pending user turns, active tool calls, recent notify in flight — check speech_state/provider turn flags"
    status: done
    note: "_idle_reap_blocker: fresh pending_at, _live_input_transcript, _turn_open, _response_active, _tools_in_flight, fresh _notify_queued_at, fresh notify_parked"
  - item: "Distinguish stepped-away from corpse — require no inbound client frames for the window"
    status: done
    note: "client_frame_at stamps on every inbound frame incl. text control; PWA streams PCM while page alive so frame-gap = suspended/gone client"
  - item: "Tests: idle past threshold closed; recent PCM survives; pending-turn survives"
    status: done
    note: "tests/test_session_idle_reaper.py 16 tests, all spec cases + edge guards; 16/16 pass"
  - item: "Deploy per AGENTS.md (tool-lint + pytest + deploy-ada.sh idc03)"
    status: partial
    note: "tool-lint clean + full pytest green (2275) locally; push+deploy guard-blocked — branch c92fdd3c awaits merge-sweep/operator"

lessons:
  - dispatch meta can say repo=chaba for ada-voice cards — precedent is ./ada-voice-wt worktree of ~/CascadeProjects/ada-voice inside the dispatch worktree; the branch ref survives worktree reaping, the commit is the deliverable.
  - git push AND deploy-ada.sh are both dispatch-guard blocked — deliver the local branch + outcome doc; merge-sweep/operator lands it.
  - A prior attempt's format-patch attachment on the card is a complete recoverable artifact — git am applies it cleanly onto moved origin/main when anchors still match; always re-verify anchors and re-run gates rather than trusting the patch blind.
  - Blocking a reaper on 'pending queue non-empty' makes zombies unkillable — the stuck queue IS the symptom; recency stamps (_notify_queued_at) distinguish in-flight from corpse.
  - upstream_dead() returns False when provider._session is None — a provider that dropped its session is invisible to stall_watchdog's zombie path; bidirectional-silence reaping covers that shape.
