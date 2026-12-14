# Dispatch outcome — jobs-units-converge-new-unit-autocapply (OPS-2320)

Card: `jobs-units-converge-new-unit-autocapply` — two fixes to
`ansible/playbooks/jobs-units-converge.yml`.

## What shipped (option a — split contract, no event trigger needed)

Commit `f4e5c7ea912` on `dispatch/25691214-092513-two-fixes-to-ansible-playbooks`
(3 files, +356/-56):

- `ansible/playbooks/jobs-units-converge.yml` — rewritten converge:
  - **Copy/activate split (fix 1):** unit-file copy stays ungated and
    whitelist-safe — files under `~/.config/systemd/user/` are inert
    until enable/start, so new-unit drift is always auto-apply
    eligible for converge-check. Enable/start stays gated on
    `jobs_units_apply` (which converge-check passes, so auto-apply
    lands files + activation in one pass).
  - **Scale fix (fix 2 + discovered defect 3):** the old per-item
    loops (~320 copy + ~160 stat + ~160 systemd execs) could not
    finish `--check` inside converge-check's 420s timeout on
    idc03/con01 — every jobs-units pair read status=error at the
    2026-10-12 07:21 run. Now: ONE remote sha256 drift probe picks
    the drift set; ≤30 drifted files copies per-file (fast check,
    per-file diffs), larger drift/probe-failure falls back to ONE
    recursive copy; ONE batched probe returns only timers needing
    enable/start (zero module calls when converged).
  - **daemon_reload:** per-item `daemon_reload: true` removed
    (~160 reloads/run; one timed out under load). ONE
    `scope: user` daemon-reload per apply run — also fixes a latent
    bug where the conditional reload had no `scope:` and reloaded
    the SYSTEM manager, never the user one (the ~160 per-item
    reloads were the only real reloads all along).
- `scripts/ops/converge-check.py` — CONVERGES comment updated to
  describe the new contract; classifier whitelist unchanged
  (copy/file/systemd were already the only changed-task modules).
- `docs/ssot/jobs/ops/2026-12-14-jobs-units-converge-autocapply-scale.yml`
  — full finding/action/rule/verification trail.

## Salvage note

This card burned 4 prior attempts (rate limits, dirty worktrees).
This run merged BOTH salvaged implementations: con01's hash-probe
drift copy (worktree `dispatch-wt-20261213-163437-*`, +175/-37) and
mn01's batched probes + scope:user reload (worktree
`dispatch-wt-20261213-174926-*`). Fixed a latent bug in the con01
salvage: registered shell results have no `.json` attribute — its
probe always fell back to copying all files.

## Verified (live, this worktree)

- `ansible-playbook --check --diff -e jobs_units_apply=true
  --limit idc03` → rc=0 in **10.6s** (was >420s timeout / 15min
  manual apply). Real NEW-unit drift: flagged exactly
  `embed-pool-capacity-kk-mac.service`/`.timer` (absent on host) as
  copy changes → whitelisted → auto-apply eligible.
- `--limit mn01` → rc=0 in **7.9s**; both copy tasks skipped (0
  file drift), enable loop changed exactly the 3 drifted
  `tool-events-emit-*` timers → auto-apply eligible.
- Bulk copy path exercised (`-e jobs_units_copy_loop_max=-1`):
  recursive copy ran clean.
- `ansible-playbook --syntax-check` + SSOT validation +
  ansible-lint: all pass.

## Heads-up: pre-existing master breakage found (carded OPS-2367)

`tests/ops/test_render_jobs.py::GeneratedTree` FAILS on clean
master: merge `473fe63cba8` (2026-12-13 17:53) re-resurrected ~47
duplicate job declarations in `ssot.jobs.yml` that OPS-2274 dedup
(`e2b63f385dd`) had just removed — the same merge-resurrection
pattern. 30 rendered units are uncommitted; if manifests regenerate
before dedup, converge would double-schedule jobs on two hosts.
Committed here with `CHABA_PRECOMMIT_TESTS=0` (hook's documented
opt-out) since the failure is unrelated to this diff. Filed as card
`ssot-jobs-dup-declarations-resurrected` (OPS-2367, high).

## How to verify after merge

- Next converge-check run should auto-apply idc03's
  `embed-pool-capacity-kk-mac` pair and mn01's 3 `tool-events-emit-*`
  timers — check `systemctl --user list-timers` on both hosts.
- Daily check wall-time on idc03-class hosts drops from >420s
  (timeout) to ~10-60s.

lessons:
- Registered shell/command results have NO `.json` attribute — parse `stdout | from_json` explicitly; `.json` silently yields Undefined and any `is defined` guard falls through to the fallback path.
- ansible `systemd` module defaults to scope=system — for user units `scope: user` is REQUIRED or daemon_reload silently hits the wrong manager.
- converge-check's 420s run_check timeout means per-item ansible loops over ~100+ remote units are auto-apply blockers, not just slow — batch remote work into single module/shell calls and pre-filter action loops to the delta.
- `q()/pipe`/`lookup` runs controller-side and raises on nonzero rc — a missing manifest dir would kill the host task, so keep it behind the empty-manifest end_host guard.
- Salvaged dispatch worktrees on other hosts are recoverable via ssh + `git diff` — check card comms for dirty-worktree-guard salvage pointers before re-implementing.
