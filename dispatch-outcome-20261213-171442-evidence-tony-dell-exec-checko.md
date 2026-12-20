# dispatch outcome — lab-usd-thb-stale-since-1206 (attempt 3, zombie-claim restart)

## Verdict: no-op — work already delivered and verified by attempt 2

This session is an OPS-1071 zombie-claim restart of
`devin-task-20261213-165252-evidence-tony-dell-exec-checko`. The prior
session completed the full task; merge-sweep merged its branch
(`ed3b3f17` → origin/master, verified 17:08) and auto-closed the card
(`column: done`, `action.status: done`, `verified: true`). The restart
was triggered because the runner's claim response was lost, not because
work remained.

## Independent re-verification this session (2026-12-13 ~17:20 +07)

- `git merge-base --is-ancestor ed3b3f17 HEAD` → true; HEAD ==
  `origin/master` (`06b2fdc3e48`). The CSV-refresh commit
  `fe1ce787013` ("lab data: refresh usd_thb/usd_eur through 2026-12-11 +
  repo-sync-recover runbook") is in history.
- Deliverables present in tree:
  `docs/ssot/jobs/lab/2026-12-13-usd-thb-stale-repo-sync-recover.yml`
  (full runbook) and
  `dispatch-outcome-20261213-165252-evidence-tony-dell-exec-checko.md`.
- Live tony-dell exec checkout (`ssh tony-dell-m2m`,
  `~/CascadeProjects/chaba`):
  - `usd_thb.csv` last row **2026-12-11** (34.07 close) — latest FX
    trading day (Fri; today is Sun).
  - `usd_eur.csv`, `xau_usd.csv`, `aligned.csv`, `returns.csv` all end
    **2026-12-11**.
  - Checkout at `4a2aa1a159d`; data CSVs show ` M` vs that HEAD —
    expected: committed snapshot there predates `fe1ce787013`; the next
    chaba-repo-sync pull (15-min cadence) lands on the fresh baseline
    and the diff goes clean. No action needed.
- Follow-up durable-fix card exists in backlog:
  `lab-job-output-csvs-vs-repo-sync-recover` (options A/B/C, rec B).
  Duplicate `repo-sync-recover-wip-rescue-reverts-tra-d05a83` also in
  backlog covering the same fix — flagged on the card for Tony to dedupe.

## Root cause (recap, from attempt 2 — confirmed consistent with live state)

Not a THB source lag, fetch failure, or parsing bug. Yahoo `THB=X` was
current through 2026-12-11 all along (journal: `added=0` at 06:33).
`experiments/gold-thb-usd-causality/data/*.csv` are git-TRACKED job
outputs mutated daily by collect.py → exec checkout perpetually
wip-behind → Sunday 07:00 ansible `repo-sync-recover` rescued WIP to
`rescue/tony-dell-wip-1797120121` and reset master to the last committed
snapshot (ended 2026-12-06). Recurrence expected until the durable fix
card lands.

## How to verify

- `ssh tony-dell-m2m 'tail -2 ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/usd_thb.csv'`
  → 2026-12-11 row.
- `git log --oneline -3 -- experiments/gold-thb-usd-causality/data/usd_thb.csv`
  → `fe1ce787013` refresh commit on master.
- Card `lab-usd-thb-stale-since-1206` is `done`/verified.

lessons:
- Zombie-claim restarts (OPS-1071) can re-dispatch an already-merged card — first check `git merge-base --is-ancestor <prior-merge-sha> HEAD` and the card's `column`/`verified` before redoing work; the right finish is verify + 'no-op:' comms.
- board-api `/cards?id=<id>` returns `[]` for unknown ids — search the full `/cards` dump by title fragment instead (SYS-#### display numbers are not API ids).
- After a repo-sync-recover reset, the exec checkout's `git status` shows the fresh job-output CSVs as ` M` vs the stale HEAD — that is the known pre-pull state, not new dirt; it self-cleans on the next repo-sync pull once origin carries the fresh baseline.
