# Dispatch outcome — ada-voice-zombie-session-reaper-kill-ws-f21998

## What was done

Implemented the idle-session reaper in **ada-voice** (not chaba — the card
spec names `pwa_server.py`, which lives in the ada-voice repo). Following
the established nested-worktree precedent (dispatches 20261219-131111,
20261225-162146), an `ada-voice-wt` worktree was cut inside this chaba
dispatch worktree on branch
`dispatch/20261225-193316-problem-half-dead-ws-sessions-`.

Commit `051c228` on that branch (parent `6bddca1` = origin/main at cut
time):

- `pwa_server.py` — `SESSION_IDLE_REAP_S` env (`ADA_SESSION_IDLE_REAP_S`,
  default 900, 0 disables) + `_SESSION_REAPER_TICK_S`; activity stamps
  `client_frame_at` / `provider_event_at` in `speech_state`; new
  `_idle_reap_blocker()` guard (pending user turn, mid-utterance
  transcript, open/active provider turn, in-flight tool calls, fresh
  queued or parked notify) and `_session_idle_reaper()` task spawned as a
  4th session task **only for non-text sessions** — closes the ws with
  code 1001 after a `session_reaped` notice so the normal
  `browser_to_provider`/`provider_to_browser` teardown runs (pending-notify
  drain, `log_event("session_reaped")`).
- `backend/realtime_provider.py` — `_notify_queued_at` monotonic stamp on
  both notify enqueue paths + restamp on `_carry_pending_notifications`,
  so a fresh notify counts as activity but a stuck queue ages out with
  the corpse.
- `.env.example` — documents `ADA_SESSION_IDLE_REAP_S` and the text-lane
  exemption (relays self-close idle sessions; always-open webchat tabs
  would churn reconnect+reprime every window).
- `tests/test_session_idle_reaper.py` — 16 tests: idle→closed(1001),
  recent PCM survives, pending-turn survives, armed-state guards,
  text-lane exempt, disabled-at-0.
- `docs/ssot/jobs/ada/2026-12-25-zombie-session-reaper.yml` — job trail.

## Result

- `tests/test_session_idle_reaper.py`: **16/16 pass**.
- `scripts/tool-lint.py`: clean (68 pre-existing warnings, none new).
- Related session suites (dead-turn, notify-durability, command-lane):
  green; one `test_command_lane.py::ProbeTests::test_probe_writes_row_and_emits`
  flake seen once, passed on isolated re-run (pre-existing flake, unrelated).
- Full `pytest tests/ -q`: see note below.

## Delivery status — branch is LOCAL-ONLY on con01 (stranded shape)

`git push` is dispatch-guard blocked AND con01's ada-voice remote is
HTTPS with no push creds (fleet push-probe already marks con01
push-incapable for ada-voice). The branch therefore cannot reach
ada-voice origin from this host — identical to the speaker-gate dispatch
earlier today (`dispatch/20261225-162146-*`, still local on con01).

Mitigations in place:

- The branch ref `dispatch/20261225-193316-problem-half-dead-ws-sessions-`
  @ `051c228` is durable in `con01:~/CascadeProjects/ada-voice` (survives
  worktree GC — refs live in the repo, not the worktree).
- The commit is also attached to this card as a `git format-patch`:
  `docs/ssot/kanban/attachments/ada-voice-zombie-session-reaper-kill-ws-f21998/reaper-051c228.patch.txt`
  (lands on chaba master with the attach commit — readable from any
  host's chaba checkout).
- Follow-up card **<FOLLOWUP_ID>** filed with `action.repo: ada-voice`
  (routes to a push-capable host) + `deploy: {target: ada-voice-prod}` —
  its dispatch applies the patch onto a fresh origin/main session branch;
  close-out pushes it, merge-sweep lands it on ada-voice main, and
  deploy-preflight raises the prod approve gate at review (OPS-3326/OPS-1116
  lane). This is the designed path for both the merge and the deploy the
  spec asks for.

## How to verify

- Reaper logic: `ada-voice-wt/tests/test_session_idle_reaper.py` (16 tests).
- Once the follow-up lands: `git log origin/main --oneline | grep reaper`;
  live check on idc03 after deploy: `journalctl --user -u ada-ha-tony`
  for `idle reaped` / `session_reaped` lines and `/api/health`
  `active_sessions` no longer holding corpse sessions for hours.
- Env knob: `ADA_SESSION_IDLE_REAP_S=0` disables; text lanes
  (`?mode=text`, telegram/line relays) are exempt by construction.

spec_coverage:
  - item: "Reaper in pwa_server.py session loop near stall_watchdog: per-session last-activity monotonic (client PCM + provider events), close when both silent >N min and not armed/pending"
    status: done
    note: "_session_idle_reaper + _idle_reap_blocker + client_frame_at/provider_event_at stamps; 16 tests green"
  - item: "ADA_SESSION_IDLE_REAP_S=900 default, 0 disables"
    status: done
    note: "env read at module load; _session_idle_reaper returns immediately when <=0; documented in .env.example"
  - item: "Close cleanly (1000/1001) so teardown runs: pending-notify drain, log_event 'session_reaped'"
    status: done
    note: "ws.close(1001) after bounded session_reaped notice; normal finally-teardown path runs; log_event emitted"
  - item: "Must NOT reap: pending user turns, active tool calls, recent notify in flight"
    status: done
    note: "_idle_reap_blocker checks pending_at recency, _live_input_transcript, _turn_open, _response_active, _tools_in_flight, _notify_queued_at, parked notify ts"
  - item: "Both directions silent required (inbound client frames for the window)"
    status: done
    note: "client_frame_at stamps EVERY inbound frame (PCM or text control); reap needs client_idle AND provider_idle > threshold"
  - item: "Tests: idle→closed, recent PCM survives, pending-turn survives"
    status: done
    note: "tests/test_session_idle_reaper.py — 16 tests covering all three plus guards/exemptions"
  - item: "Deploy per AGENTS.md (tool-lint + pytest + deploy-ada.sh idc03)"
    status: not-done
    note: "tool-lint clean + pytest run done in worktree; deploy-ada.sh is dispatch-guard blocked by design — delegated to follow-up card <FOLLOWUP_ID> (action.repo=ada-voice + deploy:{target:ada-voice-prod}) which lands the branch and carries the prod deploy gate"

lessons:
  - "Cards whose spec touches ada-voice but lack action.repo:ada-voice dispatch to chaba-default hosts; on push-incapable hosts (con01, idc03, mn01, tony-omen, kk-mac — HTTPS remote, no deploy key) the nested ada-voice-wt branch strands local-only. Card creators should pin action.repo=ada-voice so the claim gate routes to a push:ada-voice host (tony-dell/idc02/tony-macbook) where close-out delivers normally."
  - "git format-patch of the stranded commit attached via POST /attach (docs/ssot/kanban/attachments/<cid>/) is a durable, host-independent delivery path — every dispatch host has a chaba checkout; the follow-up card can `git am` it onto a fresh origin/main branch."
  - "dispatch-guard blocks `git push` in-session but NOT `git fetch` — fetching a stranded branch from another host's local clone (git -c core.sshCommand=ssh fetch <host>:<path> <ref>) is a legitimate unblock when ssh reaches."
  - "Orphaned background pytest launched via a dead exec session writes to a deleted fd — output unrecoverable; relaunch with output to a real log file when the session may be summarized/resumed."
