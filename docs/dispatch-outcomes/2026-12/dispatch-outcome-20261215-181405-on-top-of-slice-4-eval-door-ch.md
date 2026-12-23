# Dispatch outcome — skill-gym slice 5: sealed OOS window

Card: `skill-gym-slice5-sealed-oos` (parent `trading-skill-gym-tools-for-clawbot-herm-2eef71` / DEV-2430).
Branch: `dispatch/20261215-181405-on-top-of-slice-4-eval-door-ch`, commit `133ade27e94` (not pushed — dispatch close-out handles it).

## What changed

- `scripts/vi-evaluate.py` — sealed-window split. `SEAL_QUARTERS=8`;
  `default_sealed_from()` puts the boundary at the first of the last 8
  quarterly score dates (**2024-12-31**; tuning window = 10 dates
  2022-06-30..2024-09-30, sealed = 8 dates ..2026-09-30).
  `--sealed-from YYYY-MM-DD` overrides but can only move the boundary
  EARLIER — a later date would unseal the holdout and is ignored with a
  warning. `--sealed` forces the sealed pass; it also auto-enables when
  `/proc/self/cgroup` contains `vi-eval-refresh.service`, so the monthly
  job seals with zero ExecStart/ssot.jobs.yml changes. The tuning report
  (`docs/reports/vi-eval-<date>.{json,md}`) is committed as before and
  now carries a `sealed_window` block + a header note; the sealed pass
  writes `data/vi-eval/sealed/sealed-<date>.json` (gitignored — can
  never reach origin) and appends `data/vi-eval/sealed-audit.jsonl`
  (host/user/via/git_head/window/partial/artifact; failures audited
  too, never block the commit chain). `--sealed` is skipped under
  `--limit` smoke runs; `--strategy` subsets mark `partial: true`.
- `scripts/vi-skill-eval.py` — screen + walk-forward now run on tuning
  dates only (previously the screen's last-10 window overlapped the
  sealed tail — that leak is closed). `acceptance.sealed_oos` reads the
  newest non-partial local sealed artifact via `vie.sealed_oos_status()`;
  bar = screen bar on the sealed window (n_obs>=MIN_OBS @3m, no
  INSUFFICIENT-DATA, positive 3m IC). New verdicts: `accepted` (DSR>=0.95
  AND sealed pass AND sufficient), `sealed-fail`, `oos-pending`;
  `accepted` is only reachable on the job host. Also fixed: top-level
  `accepted` was unset on the walk-forward path.
- `scripts/vi-eval-feedback.py` — board comments now mention only the
  sealed artifact filename ("job-local, not published"), never numbers.
- `docs/kb/skill-gym.md` — "Sealed window protocol" section + updated
  acceptance gate/verdict list.
- `docs/ssot/jobs/trading/2026-12-15-vi-eval-sealed-oos.yml` — runbook.
- `docs/ssot/infrastructure/ssot.jobs.yml` — vi-eval-refresh `note:`
  only (not rendered into units → no jobs-render drift).

## Enforcement model (spec: "file-permission or convention + audit log")

Convention + audit log + structural containment: the only sanctioned
writer is `vi-eval-refresh.service` (cgroup auto-detect; `--sealed` on
the job host is the audited debug path). Verdicts live under gitignored
`data/` so they cannot be committed/pushed — dispatch/dev sessions
structurally cannot see them; every write is audit-logged so off-job
`--sealed` use is visible (`job_cgroup:false`).

## Verified

- `py_compile` all three scripts; SSOT pre-commit validation passed.
- `--limit 8` smoke run: `tuning=10 sealed=8 (from=2024-12-31)
  sealed_mode=False`; report JSON `score_dates` ends 2024-09-30 with
  `sealed_window.dates` = the 8 sealed quarter-ends; MD header note.
- `--sealed --limit 8`: sealed pass correctly skipped, no artifact.
- `--sealed-from 2099-01-01`: ignored with warning (unseal blocked).
- Synthetic artifact round-trip: `write_sealed_artifact` +
  `sealed_oos_status` → pass/fail/pending correct; audit line written;
  `data/` confirmed gitignored (`git status` clean).
- `build_verdict` matrix: accepted / sealed-fail / oos-pending /
  rejected / insufficient-data all correct.

## Not done / notes

- First REAL sealed verdict lands with the 2026-12-16 07:30 monthly run
  (or `python3 scripts/vi-evaluate.py --sealed` in `~/CascadeProjects/chaba`
  on tony-dell). Until then `sealed_oos.status` is "pending" everywhere.
- The first post-change monthly report diffs against full-window
  vi-eval-2026-12-14.json → expect one material-delta board comment
  (window shrank 18→10 dates); transition noise, documented in runbook.
- ansible `vi-eval-run.yml` apply intentionally does not seal.
- No job-card install evidence needed: no ssot.jobs.yml exec/unit
  changes (note field only, not rendered).

lessons:
- - The eval door's screen window (last-10 score dates) silently
    overlapped the sealed tail — sealing must be applied inside
    vi-skill-eval.py too, not just vi-evaluate.py.
- - /proc/self/cgroup unit-name match is a zero-config way to make a
    systemd job the sole writer of an artifact — no ExecStart or secret
    needed; pair with an audit log for the convention half.
- - gitignored data/ is the right home for "job-local, never published"
    verdicts in this repo — anything under docs/reports/ gets committed
    by vi-eval-commit.sh's pathspec.
- - SSOT job docs require `title:` (plus subtitle/icon/decision.*);
    plain-YAML list items must not contain colons.
