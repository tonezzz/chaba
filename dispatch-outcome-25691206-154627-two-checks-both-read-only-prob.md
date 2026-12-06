# Dispatch outcome — embed-upstream-health-watch (attempt 2: conflict resolution)

Card: `embed-upstream-health-watch` (MEM-1887). Attempt 1 built the full
spec-faithful implementation on `dispatch/20261206-150156-two-checks-both-read-only-prob`
but merge-sweep couldn't land it — add/add conflicts on the four generated
systemd units, because master had meanwhile committed a simpler stopgap
(`fced6d1c9c8`, scripts under `scripts/embed/` + `scripts/audit/`, exit-code
d alerting). Tony answered the merge-conflict request: "resolve — let devin
resolve the conflict and land it".

## What this run did

Merged `origin/dispatch/20261206-150156-two-checks-both-read-only-prob`
into this dispatch branch and resolved toward the dispatch implementation,
which is the spec-faithful one:

- `scripts/ops/embed-upstream-watch.py` (new, 342 lines) — per-PRIMARY-upstream
  probe of embed-pool-shim `/health` on idc03 every 15min: wins==0 over a
  ring window (traffic-floored, counter-reset-guarded), last_ms > 3x primary
  median, dead==true while host:port still accepts TCP. Findings -> deduped
  board-api `/inbox` (12h/condition), exit 0 on completed check (OPS-0581).
- `scripts/ops/nvidia-driver-drift.py` (new, 377 lines) — on tony_omen every
  30min: `/proc/driver/nvidia/version` module vs modal dpkg userspace version,
  userspace-split, module-not-loaded, `/var/run/reboot-required` gated on
  nvidia/kernel packages. nvidia-smi probe is detail-only. -> /inbox deduped
  24h. Fleet-safe no-op on non-GPU hosts.
- `tests/ops/test_embed_upstream_watch.py` + `test_nvidia_driver_drift.py`
  — 20 tests, all passing.
- `docs/ssot/jobs/monitoring/2026-12-06-embed-upstream-health-watch.yml` —
  trail doc (decision record, env knobs, verification, followups).
- `scripts/ada/embed-probe.py` — verified bugfix carried from attempt 1:
  `EMBED_SHIM_HEALTH_URL`/`EMBED_SHIM_ADDR` defaults 127.0.0.1:11436 ->
  100.102.134.91:11436 (the shim binds tailnet only; loopback default left
  `shim_degraded` stuck true, suppressing `_kick_reindex`).

## Conflict resolution details

- `docs/ssot/infrastructure/ssot.jobs.yml` auto-merged into DUPLICATE job
  entries (master's stopgap entries at EOF + branch's entries near the ops
  watches). Removed master's two entries; kept the branch's (scripts/ops
  paths, correct env names, 30min cadence + persistent for nvidia-drift).
- Deleted superseded stopgap scripts `scripts/embed/embed-upstream-watch.py`
  and `scripts/audit/nvidia-driver-drift.py` (no remaining references).
- Regenerated `systemd/generated/` via `scripts/render-jobs.py` — resolved
  the 4 add/add conflicts with rendered truth. `render-jobs.py --check`:
  OK, 356 jobs / 8 hosts.
- The merge also picked up pre-existing render drift the branch corrected:
  previously-undeclared rendered pairs now committed for idc02
  `mddb-ops-growth-check`, idc03 `hotmail-mail-archive`,
  `mddb-backup-offload`, `socket-census-audit`, and the
  `gold-thb-usd-lab.service` exec fix (`.html` -> `.wikitext` — master's
  ssot.jobs.yml already declared wikitext; the committed unit was stale).
  Verified each is declared in ssot.jobs.yml; without them
  `render-jobs.py --check` fails.

## Verification

- `python3 scripts/render-jobs.py --check` -> OK 356 jobs, 8 hosts.
- `pytest tests/ops/test_embed_upstream_watch.py
  tests/ops/test_nvidia_driver_drift.py` -> 20 passed.
- `pytest tests/ops/` -> 288 passed, 2 failed — both in
  `test_embed_pool_render.py`, PRE-EXISTING on clean master (verified by
  stash + rerun): ssot.embed-pool.yml moved idc02 to the defer tier but the
  test still expects it in `EMBED_POOL_UPSTREAMS`. Unrelated to this card.
- Live smoke (read-only, `--no-alert`, state redirected to /tmp):
  `embed-upstream-watch.py` -> "ok — 1 primary upstream(s) checked, 0
  finding(s)" against the real shim (pool currently: 1 primary tony-omen,
  2 deferred). `nvidia-driver-drift.py` on tony-dell -> "no nvidia driver
  on this host — nothing to check", rc 0.

## Followups (from the trail doc, still open)

- Install units on hosts post-merge:
  `render-jobs.py --host idc03 --ids embed-upstream-watch --install` and
  `--host tony_omen --ids nvidia-driver-drift --install` (or next batch
  render+install sweep). Until installed, whichever variant is live on the
  hosts keeps running — both are read-only probes, so the gap is benign.
- If master's stopgap units were already installed on idc03/tony_omen, they
  point at the now-deleted `scripts/embed|audit/` paths — repo sync will
  drop those files, `ConditionPathExists` will skip the units, and the next
  install sweep replaces them with the scripts/ops units. Expected
  transient, self-healing via job-health-sweep visibility.
- `test_embed_pool_render.py` 2 failures = stale expectations vs
  ssot.embed-pool.yml defer-tier membership — worth a small fix card.

lessons:
- Same card can land twice: master had a stopgap commit AND the dispatch branch had the spec version — merge produced duplicate ssot.jobs.yml job ids (same id+host twice) that auto-merge does NOT flag; always re-check for dup ids after merging job-manifest changes, per-host dup ids are normal but same-host dup ids are not.
- `git stash` during a resolved-but-uncommitted merge silently drops MERGE_HEAD and unstages everything — verify `git status` shows the merge before stashing; popping restores content but not the second parent (content-equivalent for dispatch merges, but surprising).
- render-jobs.py --check is the ground truth for systemd/generated/: run it after ANY ssot.jobs.yml merge — it also surfaces pre-existing drift (missing declared units, stale exec strings) that should ride along.
- embed-pool-shim /health `upstreams`/`defer_upstreams` membership changes over time (idc02 moved to defer; pool now 1 primary + 2 defer) — watches keyed on the PRIMARY list only are correct; don't hardcode expected upstream counts in checks or tests.
