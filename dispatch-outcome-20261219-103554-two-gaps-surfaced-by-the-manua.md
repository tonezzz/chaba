# Dispatch outcome — mddb-cms compaction ops gaps (wedge-watchdog warmup + lane gate)

Card: `mddb-cms-compaction-ops-gaps-wedge-watch-8a66ff`
Branch: `dispatch/20261219-103554-two-gaps-surfaced-by-the-manua` (commit `30b60a77f73`, not pushed)

## What changed

**Gap 1 — wedge-watchdog warmup false-positive: FIXED.**
`scripts/mddb/cms-wedge-watchdog.py` now computes a WARMUP signal each run
and suppresses the alert-post, auto-restart, and milestone-ping actions
while it holds. Probe failures still increment `consecutive_failures`, so
a genuinely broken post-warmup service restarts on the first failing run
after warmup ends — zero added detection latency. Two signals, either
sufficient:

- unit age < `MDDB_CMS_WARMUP_GRACE_S` (default 900s) via
  `systemctl --user show` start timestamps — `ExecMainStartTimestampUSec`
  on newer systemd, `ExecMainStartTimestampMonotonic` + `/proc/uptime`
  on systemd 255 (verified absent on con01), formatted
  `ExecMainStartTimestamp` as last resort. Covers the pre-route-
  registration window where every `/v1/*` 404s while `/health` already
  200s — the exact 2026-12-19 incident shape.
- `/v1/vector-stats` still reporting index progress (`indexProgress`
  non-empty and/or `vectorIndex.ready==false`/`vectorIndex.progress`),
  bounded by `MDDB_CMS_WARMUP_MAX_S` (default 5400s) so a stuck loader
  cannot suppress restart forever. Covers long rebuilds past the grace
  (checkpoint-less banks rebuild 45-60min). `queue_stats()` was
  generalized to `vector_stats()` returning full JSON; queue-block
  semantics unchanged. `state.warming` + `--check` expose the signal.

Also updated: `docs/ssot/infrastructure/ssot.jobs.yml` job note/env list,
`docs/ssot/generated/jobs.tony_dell.yml` catalog regen (picked up
pre-existing `set-lowvol-paper` drift only — idc03 catalog unchanged,
notes aren't cataloged), and job trail
`docs/ssot/jobs/mddb/2026-12-19-cms-wedge-watchdog-warmup-grace.yml`.
`render-jobs.py --host idc03` produced zero unit diff — live pickup is
automatic via chaba-repo-sync on idc03 after merge; no reinstall needed.

**Gap 2 — compact lane gate: ALREADY FIXED upstream, verified.**
Card `mddb-scheduled-compaction` (commit `9a80ffd5c1d`, verified live
2026-12-18 — trail `docs/ssot/jobs/infrastructure/2026-12-18-mddb-scheduled-compaction.yml`)
implemented exactly the spec's preferred fix: headroom gate + pre-swap
assert now bound **1.2x estimated live size** (`max(last compact-to
baseline, 40% of file)`) instead of 1.2x file size; kill-switch
`~/var/chaba/mddb-compact.off`; `-e mddb_compact_force=true` bypasses
only the size/bloat trigger; cms baseline seeded from the manual compact
(`live_bytes=10,286,186,496`). The "permanently unreachable" 104G
requirement is gone — next cms run needs ~est-live headroom only. No
further change needed.

## Verification (drill on con01)

Stub `:18081` (`/health` 200, `/v1/add` 404, vector-stats with
`indexProgress`) + transient `warmup-drill.service` + isolated state +
dead BOARD_API:

- Runs 1-4, unit age ~10s < grace: `consecutive_failures` counted 1→4,
  `WARMUP — unit up Ns < warmup grace 900s` printed, **zero**
  alert/restart — incident shape reproduced and suppressed.
- Unit stopped (ExecMain* empty → age None), stub still reporting
  `indexProgress`: `WARMUP — vector index load in progress` — stats
  signal works with no unit age.
- Stub flipped to no-indexProgress + `GRACE_S=5`: warmup lifted, fails
  ≥ RESTART_AFTER → alert attempted + **restart gate fired** (rc=5 only
  because the transient unit was GC'd on con01).
- Healthy stub: rc=0, `--check` shows `warming:null` + new fields.
- `py_compile` OK; `render-jobs.py --check` OK (535 jobs);
  `ssot.jobs.yml` parses; `render-jobs --host idc03` zero diff.

## How to verify after merge

- `python3 scripts/mddb/cms-wedge-watchdog.py --check` on idc03 shows
  `warmup_grace_s`/`warmup_max_s`.
- Next mddb-cms restart/compact: watchdog journal shows `WARMUP — …
  alert/restart suppressed` instead of AUTO-RESTART during warmup.
- Compact lane: next scheduled cms run (Mon) evaluates the est-live
  headroom gate; result JSON lands in `reports/mddb-compact/`.

lessons:
- systemd 255 has NO `ExecMainStartTimestampUSec` — use
  `ExecMainStartTimestampMonotonic` + `/proc/uptime` or the formatted
  `ExecMainStartTimestamp`; verify `systemctl show -p` on the target's
  systemd version before relying on a property name.
- mddb warmup has TWO phases: pre-route-registration (every `/v1/*`
  404s, stats unreachable — only unit age sees it) and vector-index
  load (routes up, `/v1/vector-stats` reports `indexProgress` /
  `vectorIndex.ready=false`). A complete warmup guard needs both.
- A transient `systemd-run --user` unit drills unit-age-gated watchdog
  logic on any host with a user bus; `stop()` GCs it so ExecMain* reads
  empty (age None) — handy for testing the no-age fallback.
