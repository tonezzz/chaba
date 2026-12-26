# Dispatch outcome — ops-shared-data-tier (OPS-1742)

## What was built

A shared read-only data tier `~/CascadeProjects/chaba-data/` on every job
host, populated nightly by `chaba-data-sync.timer`, consumed by dispatch
sessions via `$DATA_DIR` — killing the recurring 5–20 min
"worktrees lack experiments/*/data" re-stage tax.

**Scope split vs OPS-1737** (stated in card comms): this card owns the
tier layout + consumer contract + `scripts/chaba-data-sync.sh`
(--delete MIRROR semantics — consumption cache). OPS-1737 keeps
`scripts/data-durability-sync.sh` + mn01 `~/data-durability/` (additive
backup replica, incl. confidential legs that must never reach dispatch
hosts). Same sources, different consumer — no file overlap.

## Deliverables (commit 60a3a8bdb71, branch dispatch/25691219-101430-...)

- `scripts/chaba-data-sync.sh` — self-contained pull-model sync. Legs:
  `fdi-sector-impact/{data,catalog}` ← idc03 served checkout (~35M),
  `gold-thb-usd-causality/data` ← tony-dell exec checkout (~390M,
  `set50_factsheets/` 1.1G doc-store excluded). Local-leg shortcut when
  the job host is canonical; per-leg df pre-flight; secrets deny-list;
  flock; --dry-run; status.json freshness surface; board-api alert.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `chaba-data-sync`
  fleet-shared job ×6 hosts (tony_dell 04:20, idc03 04:30, con01 04:40,
  mn01 04:50 after the 04:10 durability run, tony_omen 05:00, idc02
  05:10 +07), condition_path-guarded until chaba-repo-sync lands the
  script post-merge. `FLEET_SHARED_IDS` updated; 12 unit files rendered
  under `systemd/generated/<host>/`.
- Consumer contract: `devin-dispatch.sh` + `claude-dispatch.sh` export
  `DATA_DIR=~/CascadeProjects/chaba-data` via systemd-run --setenv when
  the tier exists; `dispatch_task.py` appends a compact `DATA_TIER`
  block to every chaba-repo dispatch prompt (layout, read-only rule,
  --data-arg vs worktree-symlink wiring, per-dataset freshness);
  runner-tooling.manifest.json pins updated (contract test passes).
- `docs/kb/shared-data-tier.md` runbook + `docs/ssot/jobs/ops/
  2026-12-19-shared-data-tier.yml` trail (primer-harvestable
  lessons/gotchas).

## Verified

- **Population:** all 6 job hosts populated — 419 MiB, 3 legs rc=0 each
  (tony-dell local run + staged `ssh bash -s` bootstrap on the other
  five). Spot-checked: `set_stocks/` = 87 panels, `mai.csv`,
  `usd_thb.csv`, `news_candidates.jsonl`, `set-foreign-trade.csv`,
  `set_pit_stocks/` all present on every host.
- **Timers:** `chaba-data-sync.timer` active+enabled on all 6 hosts
  (next elapse tonight ~04:2x–05:1x +07; units inert via
  ConditionPathExists until the script reaches each host's exec
  checkout post-merge — first real timer fire pending merge+sync, the
  staged runs already proved rc=0).
- **Consumer:** `DATA_DIR=/home/tony/CascadeProjects/chaba-data` confirmed
  live in `/proc/<devin-pid>/environ` of a real dispatch; dedicated
  verify dispatch `25691219-102407-verify-the-shared-data-tier-ca`
  exited 0 — read `usd_thb.csv` (real OHLC rows from 2014-11-07) and
  counted 87 set_stocks panels with ZERO re-staging; outcome doc in its
  worktree.
- **Prompt:** `build_task_text` emits DATA_TIER for repo=chaba, omits
  for other repos (tested).

## Notes / follow-ups

- `event_news_links.jsonl` and `moc_trade_monthly.csv` named in the spec
  do NOT exist on canonical (verified via data-assets.yml + live ls) —
  the whole fdi data-dir mirror covers them automatically if a producer
  ever writes them.
- idc02 root fs ~96% — per-leg df floors guard it; all legs fit anyway
  (419MiB).
- tony-dell `~/.local/bin/{devin-dispatch,claude-dispatch}` were
  hand-synced pre-merge for the verification run (same bytes the
  converge will install post-merge; temporary drift flag possible until
  merge lands the pins).
- The verify dispatch's own worktree/branch is merge-sweep's to close.

lessons:
- DATA_DIR is the tier ROOT — pass $DATA_DIR/<exp>/data to --data args; most experiments/*.py hardcode DATA=ROOT/"data" and need a worktree symlink (data/ is gitignored), the env var alone does not reach them.
- render-jobs.py rewrites ALL of a host's units — unrelated generated drift rode along; checkout strays before committing.
- runner-tooling.manifest.json pins sha256 of devin-dispatch.sh/claude-dispatch.sh — any edit to those scripts MUST update pins in the same commit (contract test enforces).
- Canonical-host local-leg trick: when leg canon == `hostname`, rsync from ~/$src with no ssh hop — idc03 mirrors fdi in place, tony-dell mirrors gold-lab.
- set50_factsheets/ is ~75% of the gold-lab data dir (1.1G doc-store) — excluded from the tier; fundamentals dispatches pull it live.
