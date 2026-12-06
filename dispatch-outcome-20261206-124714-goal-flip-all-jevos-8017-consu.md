# Dispatch outcome — jevos-consumer-flip-idc03 (OPS-1827), attempt 2

## What happened

Attempt 1 (tony-dell, 10:57-12:17) executed the **entire live flip** —
board-api.env, 5 runner-agent drop-ins, kanban-dispatch + jev-lane-probe
units on idc03, idc02 jevos + probe retired — and committed the repo side
as `dispatch/25691206-105745-goal-flip-all-jevos-8017-consu` (4 commits,
pushed to origin). It died before merge: merge-sweep found no live
session/worktree and the card's `action.sweep.conflict_sig` recorded
`2129af0a4765|docs/ssot/infrastructure/ssot.jobs.yml`. Tony answered the
board request "resolve — let devin resolve the conflict and land it";
this attempt (con01) did exactly that.

## Changes (this session)

- Merged `origin/dispatch/25691206-105745-...` into
  `dispatch/20261206-124714-...` (merge commit e9c88477cb8).
- **Conflict 1 — `ssot.jobs.yml` jev-lane-probe DUPLICATE:** master had
  gained a second `jev-lane-probe` entry earlier today — timer-catalog-
  audit codified the live idc03 unit (installed by attempt 1) as a new
  manifest entry with a stale 20m timeout, while attempt 1's branch had
  retargeted the original idc02 entry in place. Resolved to ONE canonical
  entry: host idc03, timeout 45m, `env.JEVOS_URL=http://100.102.134.91:8017`,
  note records the dedup. Duplicate-id manifest entries would have
  confused render-jobs/drift-audit.
- **Conflict 2 — `kanban-dispatch` env:** kept BOTH `KANBAN_MAX_LOAD_PC=0.7`
  (OPS-1859, landed on master today) and `JEVOS_URL` (this card).
- Re-rendered `systemd/generated/idc03/{kanban-dispatch.service,
  jev-lane-probe.service,jev-lane-probe.timer}` from the resolved manifest
  (TimeoutStartSec=2700, both env vars present) and scp-installed to
  idc03 + daemon-reload — live units now match the merged manifest
  exactly, including OPS-1859's load-gate env that was manifest-declared
  but not yet installed live.
- Removed unrelated render byproducts (`mddb-backup-offload.*` idc03,
  `mddb-ops-growth-check.*` idc02 — declared jobs whose generated units
  were never committed; pre-existing drift, not this card's scope).

## Live state re-verified (all attempt-1 work confirmed intact)

- idc03 jevos :8017 `/health` 200 ready, jevos-v5 fingerprint d6c9958f,
  NRestarts=0, ~640-710MB vs 1.6G cap.
- idc02 `jevos.service` inactive+disabled (unit file + ~/jev-bench kept
  ~7d warm rollback); `jev-lane-probe.timer` disabled+inactive; :8017
  refuses connections.
- `JEVOS_URL=http://100.102.134.91:8017` live in: board-api process
  environ (idc03, :8787 health ok), all 5 runner-agent `jev-lane.conf`
  units (idc03/idc02/tony-omen/tony-dell/mn01 — `systemctl show`
  verified; runner-agent is timer-activated oneshot so `inactive` between
  polls is normal), kanban-dispatch unit env.
- Repo defaults: zero remaining `100.123.163.11:8017` pins in scripts/;
  all other hits are historical docs/cards. lane-corpus-build/probe/
  card-triage inherit `dispatch_repos.JEVOS` — no edit needed.
- **Surface proof post-flip:** card `idc03-load-gate-and-sampler-check`
  stamped `lane_source: jevos` at 12:44 — a real kw-miss card classified
  through idc03:8017 after the flip. Lane-source mix since 11:30 is
  normal (kw-dominated, one fallback→devin, one jevos) — no fallback spike.
- Manual probe spot-check (--limit 5, load ~5): 0 errors, p50 4.3s.

## Watch item (carried from attempt 1, NOT a rollback trigger)

Hourly probe stats on idc03 (`~/.local/state/jev/lane-probe.jsonl`):
- 11:48 run (load ~14): errors=38/84 — 30s per-case timeouts on the
  largest-payload tail.
- 12:36 run: errors=64/84, p50 10.7s — heavier contention window.
- Calm repro + 13:00-run trend is the signal. Errors are load-correlated
  timeouts, not jevos faults; production classify_lane shares the 30s
  timeout → heavy cards degrade to fallback→devin (safe, cost-only).
  Per the evidence doc: if errors stay >~5% sustained, follow-up on
  classify timeout or jevos threads — do NOT re-enable idc02 (it was
  flapping at the 2G ceiling). Candidate follow-up card if the trend
  persists: raise probe/classify timeout or pin jevos CPU affinity on
  idc03.

## Rollback

Unchanged: stateless — `systemctl --user enable --now jevos.service` on
idc02 + repoint `JEVOS_URL` to `http://100.123.163.11:8017` (env files +
manifest env + one-line code defaults). No data migration.

## How to verify

- `git log origin/master` — merge commit + attempt-1's 4 commits land.
- `ssh idc03 'systemctl --user show kanban-dispatch.service -p Environment'`
  → JEV_LANE=1 KANBAN_MAX_LOAD_PC=0.7 JEVOS_URL=…:8017.
- `ssh idc03 'tail -3 ~/.local/state/jev/lane-probe.jsonl'` — hourly stats.
- Card comms on jevos-consumer-flip-idc03 have the full trail; evidence
  doc: `docs/ssot/jobs/infrastructure/2026-12-06-jevos-consumer-flip.yml`.

lessons:
- Dispatch branches pushed to origin but never merged are recoverable —
  `git fetch` + merge the `dispatch/<old-session>` branch instead of
  re-doing the work; check `action.sweep.conflict_sig` on the card for
  exactly which file conflicted.
- Live-installed job units get codified by timer-catalog-audit as NEW
  manifest entries — when merging a retarget that predates the codify,
  expect duplicate `id:` entries; keep one canonical entry and note the
  dedup.
- `systemctl --user show -p Environment` on a oneshot timer job reflects
  the LAST run's env; verify drop-in edits any time, but unit-file env
  changes only apply on next activation (kanban-dispatch every 2min).
- render-jobs.py regenerates ALL of a host's units — unrelated declared
  jobs with uncommitted generated files appear as untracked byproducts;
  don't let them ride into your card's diff.
