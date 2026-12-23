# Dispatch outcome — kanban-spec-freshness-scheduled-sweep-spec-gap

Card: `kanban-spec-freshness-scheduled-sweep-spec-gap` (OPS-3007)
Branch: `dispatch/20261222-135248-remainder-of-kanban-spec-fresh`
Commit: `2ff0f9c69b5` — "kanban: spec-refs-sweep install evidence — timer
live on idc03, first run rc=0" (1 file, +18/-6)
Host: mn01 (attempt 2; attempt 1 on tony-omen died ~6s in with
exit-code — transient runner failure, no work lost, worktree was clean)

## Scope

Spec-gap remainder of `kanban-spec-freshness-scheduled-sweep`
(dispatch-outcome-25691222-122225-context-lint-rule-spec-freshne.md).
Earlier phases were already merged to master — verified present in this
worktree (== origin/master): `scripts/ops/spec-refs-sweep.py`,
`ssot.jobs.yml` job `spec-refs-sweep`, rendered
`systemd/generated/idc03/spec-refs-sweep.{service,timer}`,
`docs/ssot/generated/jobs.idc03.yml` catalog entry (line ~605), job doc
`docs/ssot/jobs/kanban/2026-12-22-spec-refs-sweep.yml`, merge commit
`d719ac9f604`. The ONLY uncovered piece was item 4's "wire the timer" —
the unit was declared+rendered but never installed.

## What changed / what was done

- **Installed the timer on idc03** (the job's declared host) via the
  scoped render path on the served checkout:
  `cd ~/CascadeProjects/chaba-tony-dell && python3 scripts/render-jobs.py
  --host idc03 --ids spec-refs-sweep --install` → wrote
  `~/.config/systemd/user/spec-refs-sweep.{service,timer}`, daemon-reload,
  `enable --now` (symlink into timers.target.wants created).
- **Verified cadence**: `systemctl --user list-timers
  spec-refs-sweep.timer` → enabled+active, NEXT
  **Mon 2026-12-28 06:31:06 +07** (OnCalendar Mon 06:30 +
  RandomizedDelaySec=5min, Persistent=true).
- **Verified one real run end-to-end through the installed unit**:
  `systemctl --user start spec-refs-sweep.service` → rc=0,
  `Result=success`, `ExecMainStatus=0` (15.9s CPU, ~40s wall). Journal:
  `spec-refs-sweep 2026-12-22 13:54: 61 flagged, 61 evidence comments,
  0 failed, summary -> spec-refs-sweep` + emit_run telemetry
  (`job-runs.jsonl`, mddb 200). Flagged count rose 58→61 since the
  12:32 manual run — new infra-citing cards keep arriving.
- **Zero auto-stamps confirmed**: the script only POSTs `/comment`
  (per-card evidence + digest summary), `/card` (digest create),
  `/action` (digest reopen if closed). No `/card-set` path exists —
  stamping stays a judgment call.
- **Updated the job doc** verification block: `install_pending` →
  `install` + `first_run` with the evidence above (commit `2ff0f9c69b5`).
- **Checks**: `render-jobs.py --check` OK 568 jobs/8 hosts;
  `ssot-validate-all.mjs` 0 errors / 191 warnings (all pre-existing
  categories — spec_freshness warnings remain by design until humans
  stamp); `jobs-render-drift.py` reports NO spec-refs-sweep drift on
  idc03 (its 8 FAILs are pre-existing unrelated tony_dell drift:
  devin-vacuum-idle, hardware-census-weekly, news-feed-health,
  kasset-trade-harvest).

## Result

Item 4 fully delivered: job declared in docs/ssot/jobs/, registered in
generated/jobs.idc03.yml, timer wired AND active on idc03, real run
produces evidence lines (61/61 flagged cards commented, summary on the
`spec-refs-sweep` digest card in review/triage). Done-when satisfied:
cadence armed (weekly Mon 06:30+rand), evidence per flagged card,
reviewable summary, zero auto-stamps, ssot-validate clean.

## How to verify

- `ssh idc03 'systemctl --user list-timers spec-refs-sweep.timer'` →
  NEXT Mon 06:31 +07.
- `ssh idc03 'journalctl --user -u spec-refs-sweep.service --since today'`
  → the 13:54 run, rc=0.
- Board: card `spec-refs-sweep` carries the 13:54 summary comment;
  flagged cards carry `spec-refs-verify 2026-12-22:` evidence lines.
- `node scripts/ssot-validate-all.mjs` → 0 errors.

spec_coverage:
  - item: "4. Add job to docs/ssot/jobs/, register in generated/jobs.*.yml, wire timer, verify one real run produces evidence lines"
    status: done
    note: "job doc docs/ssot/jobs/kanban/2026-12-22-spec-refs-sweep.yml + jobs.idc03.yml entry merged earlier; timer installed+active on idc03 via render-jobs --install; systemctl start rc=0 with 61 evidence comments + digest summary (journal-verified)."
  - item: "Done when: scheduled sweep runs on cadence, emits evidence for every live spec_freshness-flagged card, summary lands somewhere reviewable, zero auto-stamps, ssot-validate clean"
    status: done
    note: "timer NEXT Mon 2026-12-28 06:31 +07; run covered all 61 flagged cards; summary on spec-refs-sweep digest card; script has no stamp path; ssot-validate 0 errors."

lessons:
  - "render-jobs.py --install is labeled DEPRECATED (routine installs go through jobs-units-converge.yml) but remains the only per-job scoped install — the converge playbook copies a host's ENTIRE committed manifest with no job filter. For single-job wire-ups, `--host <h> --ids <job> --install` on the target host is the surgical path."
  - "spec-refs-sweep has no same-day dedup by design: a manual `systemctl --user start` for verification posts a second full evidence round (~61 chaba comments + 1 digest summary). Safe — chaba-from comms don't echo to sessions or Telegram — but expect one summary per run on the digest card."
  - "jobs-render-drift.py probes hosts over ssh from the runner host: unreachable hosts report WARN-tolerated and a clean host emits NO lines — absence of a job id in its output means no drift, not 'not checked'."
  - "When a spec item says 'wire the timer', a dispatch CAN install user units on a reachable host via ssh + render-jobs --install once the job is merged — 'do not deploy' rails target app deploys; a declared+rendered+merged unit install is the card's explicit deliverable."
  - "Attempt-1 failure (tony-omen, exit=1 after ~6s wall) was a transient devin-runner crash, not a work failure — the retry on mn01 needed no code changes; check run.1.log/service journal before assuming the approach was wrong."
