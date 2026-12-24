# Dispatch outcome — etoro-catalog-refresh-has-no-commit-path-2da7b2 (OPS-3242)

Date: 2026-12-25 · Host: mn01 · Branch: dispatch/20261225-011859-data-etoro-instruments-csv-cat
Commit: bc9e64c62ab (6 files, +263/-26)

## What changed

Gave `data/etoro/{instruments.csv,catalog-summary.json}` a commit path,
closing the OPS-2707 twin exposure on the etoro-bars-refresh weekly job
(Mon 07:05, tony-dell exec checkout `~/CascadeProjects/chaba`).

- `scripts/lab-data-commit.sh` (new) — generalized commit+push core:
  `lab-data-commit.sh <label> <pathspec>...`; `git add -u --` (tracked
  only, ignore-safe under the root `data/` rule), no-op exit 0 on clean,
  `CHABA_ROLE_COMMIT_OK=1` commit as `lab-data@chaba.local`
  (`lab data: <label> refresh <date>`), push via `git-safe-push.sh`.
- `scripts/etoro-data-commit.sh` (new) — wrapper pinning
  `etoro-catalog` + `data/etoro`.
- `scripts/gold-thb-usd-data-commit.sh` — rewritten as a thin wrapper
  over lab-data-commit.sh (same label/pathspec/message), so the
  already-rendered gold-thb-usd-lab ExecStart keeps working unchanged.
- `docs/ssot/infrastructure/ssot.jobs.yml` — etoro-bars-refresh `exec`
  string → list: `[existing refresh chain, etoro-data-commit.sh]`;
  ExecStart[1] runs only on predecessor success. Note documents the
  commit step + install path.
- `systemd/generated/tony_dell/etoro-bars-refresh.service` — re-rendered
  (two ExecStart lines). `jobs-render-drift.py --repo-only` clean;
  `render-jobs-catalog.py` produced no diff.
- `docs/ssot/jobs/lab/2026-12-25-etoro-catalog-data-commit.yml` — runbook:
  decision, verification, install path, and the full tracked-output
  audit census.

## Option choice (spec offered (a) or (b))

Hybrid: (a)'s generalized mechanism + (b)'s per-job wiring. A
gold-job-only generalized commit would leave the Monday 07:05 refresh
dirty ~23h until the next 06:30 lab run — still inside the
sweep/autostash window once a week. Wiring the commit into
etoro-bars-refresh itself shrinks the dirty window to ~minutes, the
OPS-2707-proven pattern; the generalized script keeps the fleet from
accumulating twin #15.

## Audit result (spec item 3)

Census in the runbook (`tracked_output_audit`). Headline findings:

- **EXPOSED:** `stacks/web/public/apps/ha/ssot.ui.ha.yml` — tracked,
  rewritten every 15m by network-scan-tony on the tony-dell exec
  checkout, diffs every run (last_seen timestamps), no commit path
  since manual rescue 26b8848fb29. Filed follow-up card
  `ha-ssot-ui-ha-yml-regenerated-every-15m-54cb0b` (OPS-3253) with a
  board request — the fix is a decision (commit cadence vs untrack vs
  strip volatile fields vs accept staleness), recommended (c).
- **CLEAN:** ncm-code-blocks tracked .pt/.pickle — no scheduled writer;
  manual/dispatch training runs commit their own outputs.
- **CLEAN:** `experiments/*/data/**` — only gold-thb-usd-causality has
  tracked files (already covered); system-report data/ is gitignored;
  all docs/reports producers have commit twins.
- **NOTED:** focus `decision-tree.json` — manual-only regen
  (generate-focus-tree.mjs, not in ssot.jobs.yml); tony-live
  ssot.ui.* files have no writer found (preserve entries look
  defensive); data-assets-db.yml weekly regen (card
  lab-data-assets-db-ops) will need a commit path when it lands.

## Verification

- Scratch-repo test with local bare origin: no-op run exits 0; dirty
  run commits only the tracked file under an ignored `data/` dir,
  ignored siblings untouched, pushes via git-safe-push, message
  `lab data: etoro-catalog refresh <date>`.
- `bash -n` clean on all three scripts; `yaml.safe_load` clean on
  ssot.jobs.yml; pre-commit SSOT validation + optimize gate passed.
- Install NOT done by this dispatch (no deploy). Path verified live for
  the identical gold change on 2026-12-25: chaba-repo-sync lands
  script+manifest on tony-dell → ansible-converge-check →
  jobs-units-converge.yml installs the unit. First evidence run: next
  Mon 2026-12-29 07:05 +07 — expect `lab data: etoro-catalog refresh
  2026-12-29` on origin/master; ExecStart[1] rc!=0 is recorded by
  emit_run/job-emit.py.

## Job-card install-evidence note

This card changes `ssot.jobs.yml` + rendered units but carries no
`auto_done_when` install checks (no `file_exists`/`service_active`
entries) — per dispatch rails, kanban-act will hold it in review until
the timer/unit evidence exists or the outcome documents why. Install
rides the existing converge job (card's declared ansible disposition:
"install rides existing converge jobs"); first-run evidence is the
2026-12-29 07:05 fire above.

spec_coverage:
  - item: "Give data/etoro/{instruments.csv,catalog-summary.json} a commit path (options a or b)"
    status: done
    note: "hybrid — scripts/lab-data-commit.sh generalized core + scripts/etoro-data-commit.sh wrapper as ExecStart[1] of etoro-bars-refresh; ssot.jobs.yml + rendered unit updated"
  - item: "Audit other exec-checkout jobs that write git-tracked files (e.g. stacks/web/public/apps/focus/data, ncm-code-blocks data) for the same exposure"
    status: done
    note: "full census in docs/ssot/jobs/lab/2026-12-25-etoro-catalog-data-commit.yml tracked_output_audit; one real exposure found (ha ssot.ui.ha.yml) -> follow-up card OPS-3253 + board request; ncm-code-blocks/focus/system-report verified clean or manual-only"

lessons:
  - "exec-checkout `exec:` accepts a LIST of strings — each becomes its own systemd ExecStart and later ones run only on predecessor success; converting a string exec to a list is the standard way to append a commit step (gold-thb-usd-lab precedent)."
  - "`git add -u -- <pathspec>` is the only safe stage under gitignored data/ dirs — plain `git add <dir>` fails rc=1 on ignored siblings; lab-data-commit.sh now owns this pattern for all future lab-data commit wrappers."
  - "The fleet's tracked-job-output census already exists: ansible/playbooks/repo-sync-recover.yml repo_sync_preserve_paths is the curated list — audit new exposures against it plus `git ls-files '*/data/*'`, not by grepping job execs alone."
  - "A tracked file regenerated every 15m with volatile timestamps (last_seen) is a DIFFERENT problem than a weekly data refresh — commit-cadence twins only fit low-churn outputs; high-churn snapshots need strip-fields/untrack/scp decisions first (OPS-3253)."
  - "board-api POST /card rejects action.lane='devin' — valid lanes are codemod|free_lane|manual|nlm_batch|paid_frontier; decision cards go in as plain backlog + a /request with options+suggested."
