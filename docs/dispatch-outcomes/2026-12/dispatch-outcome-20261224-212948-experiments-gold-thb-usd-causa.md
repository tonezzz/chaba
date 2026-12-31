# Dispatch outcome — gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27

Card: `gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27` (OPS-2707)
Dispatch: `20261224-212948-experiments-gold-thb-usd-causa` on idc02
Commit: `9c767863463` on `dispatch/20261224-212948-experiments-gold-thb-usd-causa`

## What changed

- **`scripts/gold-thb-usd-data-commit.sh`** (new, +x) — commits and pushes
  git-tracked changes under `experiments/gold-thb-usd-causality/data/`:
  `git add -u -- <dir>` (plain `git add <dir>` FAILS rc=1 under the root
  `.gitignore` `data/` rule when the dir also holds ~390MB of ignored
  panels — verified live), no-op exit when clean, `CHABA_ROLE_COMMIT_OK=1`
  commit as `lab-data@chaba.local`, push via `scripts/git-safe-push.sh`.
  Modelled on `set-anomaly-scan-commit.sh` / `trl-sweep-commit.sh`.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** —
  - `gold-thb-usd-lab`: `exec:` string → list; the commit script is
    `ExecStart[1]`, running minutes after the collect/analyze chain
    (which ends `|| true`, so ~always rc=0). Note documents the commit
    step + canonical-freshness host.
  - `global-index-bars`: tail step added —
    `fetch_global_indexes_wave2.py --only bovespa,msci_em,ftse` daily.
    These gitignored wave-2 predictor CSVs previously refreshed only
    monthly inside `set-timing-overlay-paper` (*-*-02) — the last fetch
    was a manual run 2026-12-14 ~20:38, next scheduled 2027-01-02. That
    is the whole msci_em/ftse "collector gap".
- **`systemd/generated/tony_dell/{gold-thb-usd-lab,global-index-bars}.service`**
  re-rendered via `scripts/render-jobs.py --host tony_dell`
  (`--check` OK, 576 jobs).
- **`docs/ssot/jobs/lab/2026-12-24-gold-lab-data-commit.yml`** — decision
  record + install notes.
- **`docs/kb/shared-data-tier.md`** — new section documenting the
  tracked-vs-gitignored split inside the gold-lab leg and the
  canonical-freshness host (tony-dell exec checkout).

## Root cause (deeper than the card suspected)

The refreshed CSVs were not merely uncommitted — the dirty window was a
**loss surface**, verified live on tony-dell:

1. `git-safe-pull` autostash-pop conflicts resolve contested paths to
   HEAD and keep the stash side as `<path>.local-conflict-<ts>` — five
   sidecars inside `data/` (12-10, 12-14, 12-19) plus a retained
   `autostash` entry (stash@{1}) still holding a full refresh.
2. On 2026-12-24 ~07:54 the stale-checkout sweep (card
   `ansible-stale-checkouts`, Tony-approved `stash-u-ff` on all 6 exec
   checkouts) ran `git stash push -u` on tony-dell — `stash@{0}
   "stale-checkout sweep 2026-12-24"` captured the week's accumulated
   data refresh (usd_thb/xau_usd/usd_eur/predictions/scored_window/
   rosters + etoro). Files reverted to HEAD; collect.py's dedupe will
   rebuild the rows on the next run, so nothing is permanently lost —
   but the stash entries should NOT be popped onto the clean tree.

Committing minutes after collection shrinks the vulnerable window from
days to ~minutes.

## Verification done

- `render-jobs.py --check`: OK 576 jobs; units diff-reviewed (ExecStart[1]
  present, wave2 tail step present).
- Commit-script mechanics exercised in this worktree: `git add -u` +
  `git diff --cached --quiet` + `git commit -- <path>` produced a commit
  containing ONLY `data/SEAM.md` — other dirty files untouched (test
  commit reverted afterwards).
- Live probes on tony-dell via ssh: file tails, `git status`/`ls-files -v`
  (no skip-worktree bits), stash list, journal for gold-thb-usd-lab /
  chaba-repo-sync / set-timing-overlay-paper timers.

## NOT done / pending

- **Unit install on tony-dell** — this dispatch does not deploy. Post-merge
  flow per precedent: chaba-repo-sync lands script+manifest, then
  `render-jobs.py --host tony_dell --install` (or jobs-units-converge
  playbook). First-run evidence: next `gold-thb-usd-lab` fire ~06:30+07 —
  expect a `lab data: gold-thb-usd-causality refresh <date>` commit on
  origin/master and clean `git status` on `data/` afterwards. This card
  has no `auto_done_when` install checks; kanban-act should hold it in
  review until the timer actually runs the new ExecStart[1].
- **stash@{0}/stash@{1}/`.local-conflict-*` cleanup on tony-dell** —
  preserved for the owner; collectors refetch so rows rebuild. Do not
  pop onto the clean tree.

## Follow-ups filed

- OPS-3242 `etoro-catalog-refresh-has-no-commit-path-2da7b2` (queued,
  spec_verified stamped): `data/etoro/` tracked files have the identical
  no-commit-path exposure (weekly etoro-bars-refresh on the same exec
  checkout); also asks for an audit of other exec-checkout tracked-data
  writers.

spec_coverage:
  - item: "(a) lab job commits data/ on a cadence from the exec checkout via CHABA_ROLE_COMMIT_OK=1 scoped to data/ paths only"
    status: partial
    note: "Repo-side complete: commit script + ExecStart[1] wiring + rendered units committed (9c767863463). Goes live only after merge -> tony-dell repo-sync -> jobs-units install; first-run evidence is tomorrow's ~06:45 commit on origin/master. Dispatch does not deploy."
  - item: "(b) move lab data to a shared store (MDDB/SSOT-adjacent or a data branch)"
    status: not-done
    note: "Alternative rejected by Tony's 2026-12-23 decision — option (a) approved instead; no action taken or needed."
  - item: "(c) at minimum document the canonical-freshness host in ssot.jobs.yml so analysts check tony-dell first"
    status: done
    note: "gold-thb-usd-lab note now names tony-dell exec ~/CascadeProjects/chaba as canonical-freshest + $DATA_DIR tier path; same contract added to docs/kb/shared-data-tier.md."
  - item: "check why msci_em/ftse collectors stopped 12-11/12-14 on tony-dell"
    status: done
    note: "Diagnosis: gitignored wave-2 predictors refreshed only monthly by set-timing-overlay-paper (last manual fetch 12-14, next Jan-2) — not a failure. Fix shipped in same commit: global-index-bars now fetches bovespa/msci_em/ftse daily."

lessons:
  - "git add <dir> fails rc=1 ('paths are ignored') when a .gitignore rule covers the dir but tracked files live inside — use git add -u -- <dir> for tracked-only staging in commit scripts."
  - "Exec-checkout dirty tracked files are a loss surface, not just staleness: git-safe-pull autostash-pop conflicts reset contested paths to HEAD (.local-conflict-* sidecars) and stale-checkout sweeps git-stash -u them — commit job outputs minutes after they are produced."
  - "gitignored experiment data never reaches git checkouts at all — the chaba-data-sync tier mirror ($DATA_DIR) is its only freshness path; check git check-ignore before assuming a CSV is 'tracked but stale'."
  - "systemd oneshot exec: lists run sequentially and later ExecStart lines run only on predecessor rc=0 — the established commit-after-job pattern (vi-paper/set-anomaly-scan twins)."
