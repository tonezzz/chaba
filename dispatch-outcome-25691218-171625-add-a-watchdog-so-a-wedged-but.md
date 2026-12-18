# Dispatch outcome — openchamber wedge watchdog (ADA-2606)

Card: `openchamber-ada-ocb-wedged-silently-add-e659b5`
Branch: `dispatch/25691218-171625-add-a-watchdog-so-a-wedged-but` (2 commits, not pushed)

## What changed

- `scripts/openchamber/wedge-watchdog.py` (new) — probe
  `http://127.0.0.1:3000/health` (8s curl timeout), track consecutive
  failures in `~/.local/state/openchamber-wedge-watchdog/state.json`,
  post a deduped alert to board-api card `openchamber-wedge-alert` at 2
  failures, and `systemctl --user restart openchamber.service` at 3 —
  gated by `openchamber-update.service` active/activating defer, 20min
  cooldown, 6/day cap, activating/reloading skip; post-restart 60s
  health poll + RECOVERED. Adapted from
  `scripts/mddb/cms-wedge-watchdog.py` (same contract).
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job
  `openchamber-wedge-watchdog` (host idc02, systemd dispatch, every
  2min, timeout 8m, emit_run, `BOARD_API=https://idc03.taila0626a.ts.net:10000`
  — idc02 has no local :8787 listener).
- `systemd/generated/idc02/openchamber-wedge-watchdog.{service,timer}`
  — rendered via `scripts/render-jobs.py --host idc02`.
- `docs/ssot/jobs/infrastructure/2026-12-18-openchamber-wedge-watchdog.yml`
  — trail doc (decision, drill evidence, rollback, followups).

Option (b) — wiring openchamber's internal `[lifecycle]` health-check
signal into a restart — was rejected: that signal lives inside
`@openchamber/web` node_modules behind the managed models.status patch
flow and would need re-patching every monthly `openchamber-update.service`
run; the external probe is patch-free and catches the whole "HTTP hung"
class.

## Installed + verified live on idc02 (ahead of merge)

- Script scp'd to `idc02:~/CascadeProjects/chaba/scripts/openchamber/`
  (untracked until merge; git-safe-pull aside-moves colliding untracked
  files — sha256 identical to the committed file).
- Units scp'd byte-identical (sha256-verified) to
  `~/.config/systemd/user/`, daemon-reload, `enable --now`.
- `openchamber-wedge-watchdog.timer` active, 2min `OnUnitActiveSec`
  cadence; first natural run rc=0, job-emit → MDDB.

**Wedge drill (card's verify step):** `kill -STOP` on the serve MainPID
(node `cli.js serve`, pid 1092839) at ~17:23 +07 — process alive,
`/health` curl timed out (rc=28), the exact incident signature.

- 17:24 fail#1 → 17:26 fail#2 `WEDGE SUSPECTED` alert posted to
  `openchamber-wedge-alert` → 17:28 fail#3 `AUTO-RESTART` issued
  `systemctl --user restart openchamber.service` (~5min STOP→restart).
- New MainPID 17:28:16; `/health` 200 within the 60s post-restart poll
  (`openCodeRunning=true`, `isOpenCodeReady=true`, new opencode child
  port). `POST-RESTART OK` comment landed; state reset,
  `restarts_today=1`. Edge `ada-ocb.surf-thailand.com` answering after
  recovery. Full episode log on card `openchamber-wedge-alert`
  (column=review).

## Done-when gap note

This card has **no `auto_done_when`/`done_when` install-evidence
checks** — the job-card template gap noted in the dispatch rails. The
units ARE installed and the timer IS active on idc02 (verified above),
so `service_active:openchamber-wedge-watchdog.timer@idc02`-style checks
would pass today; kanban-act holds in review until merge-sweep merges
the branch. First service run rc=0 already observed.

## How to verify

- `ssh idc02 'systemctl --user list-timers openchamber-wedge-watchdog.timer'`
- `ssh idc02 'journalctl --user -u openchamber-wedge-watchdog.service -n 20'`
- Card `openchamber-wedge-alert` holds the drill episode comments.
- Repo: `python3 scripts/render-jobs.py --check` → OK 518 jobs.

lessons:
- [openchamber-wedge-watchdog] idc02 has NO board-api on 127.0.0.1:8787 — that listener is idc03-local; non-idc03 watchdog jobs must pin BOARD_API=https://idc03.taila0626a.ts.net:10000 (the cms-wedge env copied verbatim would have silently failed every alert).
- [openchamber-wedge-watchdog] `systemctl --user restart` on a SIGSTOPped process did NOT wait out the 90s TimeoutStopSec — systemd killed it promptly (<1s observed); a truly SIGTERM-ignoring wedge may still take up to TimeoutStopSec, covered by the 150s restart subproc timeout.
- [openchamber-wedge-watchdog] Dispatch-verified installs ahead of merge work cleanly: scp script+units to the exec checkout/host, git-safe-pull aside-moves the untracked script when the tracked file lands (sha256-identical so zero drift).
