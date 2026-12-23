# Dispatch outcome — ci-alerting-operating-model-red-transiti-511f12

## What changed

Implemented assessment fix (1) of lesson-c9264eea67c2: master CI
red/green **transition-only** alerting, replacing the per-push noise
model that let SSOT CI sit red ~4 days (Dec-8→12) while 161 GitHub
failure emails flooded the inbox.

Commit `c49f8a606bc` on `dispatch/20261213-104942-goal-implement-master-red-gree`:

- `scripts/audits/ci-master-transition-watch.py` (new) — polls
  `gh run list -R tonezzz/chaba --branch master`, reduces runs to each
  workflow's **latest completed** run, derives repo state
  `red|green` (red iff any workflow's latest completed conclusion is
  `failure`/`timed_out`/`startup_failure`; `cancelled`,
  `action_required`, `stale` deliberately do NOT count as red so
  concurrency cancels can't flap the state). State file
  `~/.local/state/chaba/ci-master-transition.json` diffs consecutive
  observations — an alert fires **only on a flip**: one notification
  entering red, one entering green. First observation: silent green
  baseline, single "is RED" baseline alert if already red. Alerts go
  through `board_notify` (default HA iPhone push) + durable board-api
  `POST /inbox`; both best-effort, never raise. The job checkout is
  never written.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new job
  `ci-master-transition-watch`, host `tony_omen` (same gh-auth host and
  token resolution as `ada-gh-runs-watch`), `dispatch: systemd`,
  `every: 15m`, `persistent`, `timeout: 5m`, `emit_run: true`.
- `systemd/generated/tony_omen/ci-master-transition-watch.{service,timer}`
  — rendered units committed per repo convention.
- `tests/ops/test_ci_master_transition_watch.py` — 11 unit tests.
- `docs/ssot/jobs/monitoring/2026-12-13-ci-master-transition-alert.yml` —
  runbook/trail doc incl. verification steps and follow-ups.

## Verification

- `python3 -m unittest tests.ops.test_ci_master_transition_watch` —
  11/11 OK (derive_state reduction, plan_alert transitions, state
  roundtrip).
- End-to-end smoke with a stubbed `gh` binary + dead BOARD_API:
  green baseline silent → steady green silent → **one** `enter_red`
  alert → steady red silent → **one** `enter_green` alert. Exactly one
  notification per transition; per-push failures cannot alert from
  this job by construction (state diff, not run diff).
- `python3 scripts/render-jobs.py --check` — OK, 487 jobs; rendered
  units inspected.
- Pre-commit SSOT validation passed on commit.

## Not yet live / follow-ups

- First real run happens on tony_omen after merge +
  `jobs-units-converge` apply — verify with
  `journalctl --user -u ci-master-transition-watch` and the state file.
- Assessment fixes (2) write-time validators and (3) daily CI-health
  card after 24h red are out of scope (card's done-condition is
  transition alerting only).
- GitHub-side per-push failure *emails* are a repo notification setting
  outside this repo — if the flood resumes, disable Actions failure
  emails in GitHub settings.
- Drift noticed: manifest still has `host: tony_omen` entries for
  `ada-tg-webhook-watch`/`devin-dispatch-tg-watch` although commit
  d24583d removed the omen generated units; `render --host tony_omen`
  re-emits them (left untracked, unrelated to this card).

lessons:
- render-jobs.py --host <h> rewrites ALL of that host's generated units — unrelated stale manifest entries resurface as untracked files; stage only your job's units.
- gh is not installed on tony-macbook dispatch hosts — verify gh-dependent scripts with a stub `gh` on PATH emitting canned JSON; the real poll runs on tony_omen.
- cancelled/action_required/stale conclusions must not count as red or concurrency-cancelled runs flap the state.
