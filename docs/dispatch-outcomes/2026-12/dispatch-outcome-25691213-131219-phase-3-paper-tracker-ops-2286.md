# Dispatch outcome — vi-paper quarterly refresh job (OPS-2286 / KNB-2294)

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — new job `vi-paper-refresh`:
  host `tony_dell`, `dispatch: systemd`, `emit_run: true`,
  `on_calendar: '*-02,05,08,11-15 05:30:00 Asia/Bangkok'` (~6.5 weeks
  after each quarter close — the PIT-fundamentals window), `persistent:
  true`, `timeout: 45m`, cwd/exec on `%h/CascadeProjects/chaba`.
  ExecStart chain: `vi-paper.py refresh` then `vi-paper-commit.sh`.
- `scripts/vi-paper-commit.sh` (new) — pathspec-scoped commit of
  `docs/reports/vi-paper-*` (`CHABA_ROLE_COMMIT_OK=1` exec-role escape,
  secrets-vault-sync.py precedent) + `git-safe-push.sh` push. Exits 0
  when nothing changed.
- `systemd/generated/tony_dell/vi-paper-refresh.{service,timer}` —
  rendered units committed.
- `docs/ssot/jobs/analysis/2026-12-13-vi-paper-refresh-job.yml` —
  runbook (timing rationale, host choice, verification, caveats).
- `scripts/vi-paper.py` unchanged — no `--job/`/`--quiet` flag needed;
  progress output is fine for journald.

## Result

- Units installed on tony_dell (`render-jobs.py --host tony_dell
  --ids vi-paper-refresh --install`); timer armed, next elapse
  2027-02-15 05:35 +07.
- Real verification: `systemctl --user start vi-paper-refresh.service`
  ran the full chain — refresh rc=0 in ~2min (gate rule fired, 6 TH
  names, kill=alive), commit `d6701bdb362` "vi-paper: quarterly refresh
  2026-12-13" pushed to origin/master (git-safe-push attempt 2 after one
  upstream race — the retry path working as designed). Produces
  `docs/reports/vi-paper-2026-12-13.{md,json}` + ledger update.
- emit_run hook recorded rc=0 to job-runs.jsonl + MDDB.

## Key finding (host pivot)

Spec suggested "exec checkout host that runs vi-* jobs or tony_dell".
First iteration targeted idc03 served checkout (kanban-commit persists
writes) — but tracing kanban-commit.sh showed GENERATED_RE sweeps only
`docs/reports/education-maintenance/` + `lesson-audit/`, NOT
`vi-paper-*`; idc03 units were removed and its dirty verify-files
restored. tony_dell exec + job-side commit/push is the correct design
and matches the spec fallback.

## How to verify

- `systemctl --user list-timers vi-paper-refresh.timer` on tony-dell.
- `git log origin/master -- docs/reports/vi-paper-ledger.json` —
  quarterly "vi-paper: quarterly refresh <date>" commits.
- `journalctl --user -u vi-paper-refresh.service` after each run.

## lessons:

- kanban-commit's GENERATED_RE under docs/reports/ covers ONLY
  education-maintenance/ + lesson-audit/ — any other job writing
  committed docs/reports files must commit+push itself
  (secrets-vault-sync.py pattern: CHABA_ROLE_COMMIT_OK=1 +
  git-safe-push.sh) or its updates are silently dropped.
- git pathspec commit (`git commit -- 'docs/reports/vi-paper-*'`)
  includes newly `git add`ed files — verified; safe way to scope a
  job commit on a dirty shared checkout.
- render-jobs `--install` is local-only; for remote hosts ship
  scripts/render-jobs.py + ssot.jobs.yml to /tmp preserving layout and
  run `--host <key> --ids <id> --install` over ssh (re-confirmed on
  idc03, then removed when the job moved to tony_dell — local install
  is trivial when the target IS this host).
- `systemd-analyze calendar` validates OnCalendar strings incl.
  comma-month expressions like `*-02,05,08,11-15` and `Asia/Bangkok`
  suffixes before committing ssot.jobs.yml.
