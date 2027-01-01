# Dispatch outcome — tfex-options-chain-collect-spec-gap (remainder, gen=1)

Card: `tfex-options-chain-collect-spec-gap` · Branch: `dispatch/25691226-043121-remainder-of-tfex-options-chai` · Verify-only pass, no code changes.

## What was verified

The single uncovered item — **"job declared + merged"** — is already satisfied on master:

- `docs/ssot/infrastructure/ssot.jobs.yml:7275` — job `tfex-options-collect`, host `tony_dell`,
  `on_calendar '*-*-* 18:40:00'` ICT (inside the spec's 17:45–18:45 window, after ~18:30 close),
  `persistent: true`, `timeout: 10m`, `emit_run: true`.
- Merge landed via auto-merge `d0f1e2e441d` at 2026-12-25 21:48; collector commit `6da9b81172e`
  is an ancestor of this worktree's HEAD (master @ 2026-12-26 04:24).
- Committed artifacts all present: `systemd/generated/tony_dell/tfex-options-collect.{service,timer}`,
  `docs/ssot/generated/jobs.tony_dell.yml` catalog entry (line 623),
  `experiments/trading-strategy-eval/collect_tfex_options.py`,
  `docs/ssot/jobs/trading/2026-12-25-tfex-options-collector.yml` trail doc.
- `render-jobs.py --check` OK (581 jobs, 8 hosts); `jobs-render-drift.py --repo-only` 7 ok / 0 fail.
- Exec checkout `~/CascadeProjects/chaba` on tony-dell already carries the script (chaba-repo-sync,
  15-min cadence).

## Live install state (tony-dell, checked 2026-12-26 ~04:40 ICT)

- `~/.config/systemd/user/tfex-options-collect.{service,timer}` — **not yet installed**.
- `ansible-playbook jobs-units-converge.yml --limit tony-dell -e jobs_units_apply=true
  -e jobs_units_prune=true --check --diff` (run from `~/CascadeProjects/chaba/ansible`): play is
  clean (rc=0) and detects exactly the 2 new unit files as copy-drift — the designed
  converge-check auto-apply path (OPS-2320 new-unit autocapply) covers this.
- **Risk flagged on the parent card:** the same --check run shows 5 monotonic `every:` timers
  wedged (`chaba-render-memory`, `takeout-nest-pack-worker`, `kk-mac-model-status`,
  `ops-percussion`, `nest-queue-health` — `NextElapseUSecMonotonic=infinity`, the blind spot the
  2026-12-24 re-arm contract targets). Their re-arm uses `systemd state=restarted`, which
  `module_safe` rejects — so `classify_apply` will likely mark the whole
  `jobs-units-converge.yml@tony-dell` drift digest-only at the ~07:17 ICT converge-check run and
  the tfex timer may NOT install before tonight's 18:40 ICT first fire. Manual apply
  (`jobs_units_apply=true`, no --check) installs the unit AND re-arms the wedged timers.
- First scheduled fire remains **2026-12-26 18:40 ICT**; the collector's first run performs the
  ~450-series backfill (~6 min, inside the 10m timeout) — parent dispatch already verified a full
  live backfill in its worktree (27,652 option rows + 1,380 futures rows, 0 errors).

## spec_coverage

- item: "job declared + merged"
  status: done
  note: declared in ssot.jobs.yml (tony_dell, 18:40 ICT, persistent, 10m, emit_run); merged to
    master via d0f1e2e441d — verified ancestor-of-HEAD + all generated artifacts committed.
    (Parent card's other spec items were marked done by dispatch 25691225-212258; this remainder
    covers only the declared gap.)

## Lessons

- Spec-gap remainder whose only uncovered item is "X merged" resolves verify-only when the
  auto-merge already landed — check `git merge-base --is-ancestor` + generated artifacts before
  writing any code.
- jobs-units-converge auto-apply is all-or-nothing per playbook@host: unrelated wedged-timer
  re-arms (`systemd state=restarted` — not whitelist-safe) will block installation of brand-new
  merged units on the same host until a manual apply runs.
