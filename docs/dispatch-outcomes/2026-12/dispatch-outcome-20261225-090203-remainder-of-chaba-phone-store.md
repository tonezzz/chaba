# Dispatch outcome — chaba-phone-store-forward-spec-gap (attempt 4)

## Result: Termux side fully verified live (incl. real SIGKILL mid-queue); app side staged + published, install blocked on Tony

Attempt 3 left two uncovered items. This dispatch closed item 1's
hardening, ran the entire VERIFY matrix against the live Termux nest-agent
(outage flush, controlled outage, kill-mid-queue — all with on-card
evidence), found+fixed+deployed a real spool bug, and staged the app-side
verify as far as possible without physical access: a vc75 build carrying
the outbox is built AND published to the phone's self-update channel.

## What changed (this worktree)

- `scripts/host/chaba-phone/nest_outbox.py` (+35 lines): multi-instance
  safety — `_sync()` adopts on-disk spool lines unknown to the running
  process before every `_rewrite()`/`_flush_pass()` (sorted by
  `created_at`), `_drop()` tombstones ids the process removed
  (flush-pop/coalesce/cap-evict) so they can never resurrect. Found live:
  a hand/second-instance enqueue during a controlled outage was silently
  wiped by the agent's next `_rewrite()`. Deployed to `~/nest_outbox.py`
  on-device (backup `.bak-20261225`), agent respawned.
- `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-store-forward-spec-gap-r4.yml`
  — attempt-4 trail: device state, test logs, vc75 build/publish record,
  app-side runbook.

Commit: `86c5ac59eef` on `dispatch/20261225-090203-remainder-of-chaba-phone-store`.

## VERIFY evidence (all on card `chaba-phone-store-forward-spec-gap` comms)

Termux nest-agent side — DONE, airtight:

- Real outage (bonus, pre-existing): heartbeat queued during the ~1h
  airplane outage 2026-12-24 flushed on reconnect — `~/outbox.jsonl`
  was 0 lines at check time; spool survival proven by the event itself.
- Controlled wifi outage r2 ~09:31–09:33: `termux-wifi-enable false` →
  board-event enqueued via second `Outbox()` instance → wifi restored →
  running agent adopted it via `_sync()` → flushed → `/comment` landed
  on card 09:33.
- Kill-mid-queue v2 ~09:50: wifi off → 2 board-events spooled (depth 3)
  → `kill -9` on the real agent pid (`~/nest-agent.pid`) → svc.sh
  auto-respawned (PID 32198) → wifi on 09:50:46 → spool drained to 0,
  markers `kill-mid-queue-v2 1/2`,`2/2` landed on card 09:51 IN ORDER.
  Nothing lost — file-spool + `_load()` on boot + ordered flush under
  SIGKILL, end to end.
- (09:45 first pass flushed 3 markers in order too, but the kill hit the
  svc.sh wrapper via pgrep-substring — v2 used the pidfile and is the
  real kill proof.)

App (native) side — STAGED, not installed:

- vc75 `0.9.75+6def495` = outbox cherry-picked onto
  `fix/app-update-survival-persona` tip (the current production line:
  installed cae6776 + WorkManager keepalive + specialUse FGS), built on
  tony-omen `~/chaba-phone-outbox-current`, branch
  `verify/20261225-outbox-on-persona`.
- PUBLISHED to the self-update channel —
  `https://idc03.taila0626a.ts.net:8447/chaba-phone/version.json` now
  serves vc75 (sha256 `49ea9f35…7054`, verified by fetch).
- NOT on the phone: installed build is still pre-outbox `0.9.72+cae6776`.
  Install needs one of: (a) Tony taps Install in the app's update UI,
  or (b) wireless debugging enabled so `adb install` works.
- adb is currently dead: port 39805 accepts TCP but the TLS handshake
  never completes (`adb connect` → device `offline`, fresh server same
  result; watchdog's cached endpoint 41165 refused; mDNS empty). Most
  likely wireless debugging is OFF — only an on-device toggle fixes it.
- Board request `chaba-phone-outbox-verify-needs-the-phon-9326cb`
  (09:22) asks Tony to pick the path; no answer yet at session end.
- Once installed, remaining verify = the literal spec steps (airplane
  mode + phone-cmd status/location + kill mid-queue). Runbook in the
  r4 trail yml; wifi-out via `termux-wifi-enable` is the proven
  connectivity-loss primitive (no `svc`/`am`/`termux-am` in Termux).

## Board state

- Progress + evidence posted to `chaba-phone-store-forward-spec-gap`
  comms (09:03, 09:35, plus verify markers).
- Handoff note posted to child card
  `chaba-phone-store-forward-spec-gap-spec-gap` with full state +
  pointers so its own dispatch can finish the app half.
- Request `…-9326cb` open: wireless-debugging toggle (full adb verify)
  vs channel tap install — recommended option marked.

spec_coverage:
  - item: "ALSO evaluate porting to nest-agent.py (Termux side) — same JSONL-spool pattern is ~30 lines; prevents heartbeat gaps when only Termux is alive"
    status: done
    note: "Live on device since 2026-12-24 (b22db2e51eb canonical copy in master); this session hardened it (_sync/_tombstones multi-instance fix, commit 86c5ac59eef) and proved it under real outage + SIGKILL."
  - item: "VERIFY: enable airplane mode, trigger phone-cmd status + location, disable airplane mode -> queued items flush in order; kill app mid-queue -> nothing lost"
    status: partial
    note: "Termux half DONE with on-card evidence (outage spool->ordered flush 09:33; SIGKILL mid-queue -> respawn -> ordered flush 09:51; real 2026-12-24 airplane outage flushed). App half STAGED: vc75 outbox build published to update channel, awaiting install (adb TLS dead — wireless debugging likely off; request 9326cb pending Tony)."

lessons:
  - "pgrep -f '<pattern>' matches the svc.sh WRAPPER too (its cmdline embeds the child command) — kill by ~/nest-agent.pid, never by pgrep substring; killing the wrapper orphans the agent with no respawn."
  - "nest_outbox was single-instance-safe only: a second Outbox()/hand-appended spool line was silently clobbered by the running agent's next _rewrite — _sync() adoption + _tombstones fix deployed; any future multi-writer to outbox.jsonl is now safe."
  - "phone-watchdog caches adb endpoints but wireless-debugging TLS port rotates and the phone can be adb-deaf for days (ep=none in log) — do not assume adb; check ~/nest-agent.pid + svc.sh supervision state via ssh first."
  - "termux-wifi-enable false is a clean connectivity-loss primitive on this phone (no cellular fallback — data_state disconnected); ~25s settle is enough before enqueueing."
  - "The update channel (idc03:8447/chaba-phone/version.json) is a viable install path that needs only a tap — publishing a verify APK there beats adb when wireless debugging is off."
