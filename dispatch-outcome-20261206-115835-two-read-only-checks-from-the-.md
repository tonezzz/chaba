# Dispatch outcome — idc03-load-gate-and-sampler-check (OPS-1859)

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — added `KANBAN_MAX_LOAD_PC: '0.7'`
  to the `kanban-dispatch` job env (+ note explaining the sync obligation
  with ansible host_vars idc03 `runner_max_load_pc`).
- `systemd/generated/**` — full `scripts/render-jobs.py` re-render. Besides
  the new env line this picked up **pre-existing manifest→generated drift**
  on idc02/idc03/mn01/tony_dell/tony_omen (env_file/timeout edits plus
  never-rendered declared jobs: idc03 `jev-lane-probe`,
  `litellm-liveliness-guard`, `memory-recall-ablation`,
  `quadlet-catalog-audit`, `secrets-slot-audit`; idc02 `trip-wiki-refresh`).
- `docs/ssot/jobs/infrastructure/2026-12-06-load-gate-sampler-check.yml` —
  evidence doc with the full verdict map.

## Findings

1. **Runner load gate: NOT bypassed.** idc03 runs two claim paths, both
   gated. `runner-agent.service` (RUNNER_MAX_LOAD_PC=0.7, per-class:
   heavy/script/remote) logged "gated claims only … allowed=remote+script"
   on every pass 10:50–11:14+07; its only claim all day was a
   `kk_mac_local` remote-executor card (exempt by design — runs off-host).
   `kanban-dispatch.service` (KANBAN_MAX_LOAD_PC, default 1.0) logged
   "load gate … not claiming" on all 176 passes since 06:00. The ~11:01
   sessions cited (OPS-1827/OPS-1832) were claimed and started on
   **tony-dell**, whose own load was within gate — the gate is per-host by
   design. The review conflated fleet claims with idc03-local claims.

2. **Residual gap found + fixed in SSOT:** `kanban-dispatch` uses a
   different env var (`KANBAN_MAX_LOAD_PC`, default 1.0) that ansible
   `runner-cap.yml` never sets — its effective gate was 1.0 vs the declared
   0.7. In the 0.7–1.0 load/core band it would have claimed heavyweight
   devin sessions while runner-agent deferred. Fixed by wiring the env in
   ssot.jobs.yml (trivially scoped). **Pending:** live idc03 unit still
   runs the 1.0 default until `render-jobs.py --host idc03 --install` runs
   on idc03 (local-only; not deployed from this dispatch).

3. **Host-loads sampler: FRESH, no card needed.** `chaba-host-loads` on
   idc02 fires every 5min; last run 11:59:22+07 SUCCESS, output installed
   to both web-srv and stacks/web data dirs; 9 hosts sampled, 7 reachable
   (kk-mac, michael-ha unreachable — recorded in meta as expected).

## Verification

- `python3 -m pytest tests/ops/test_render_jobs.py` — 35 passed
  (GeneratedTree was already failing on master from the pre-existing
  drift; now green).
- Live evidence: journalctl excerpts for both units on idc03 (in the
  evidence doc), `systemctl --user list-timers` + file mtimes on idc02.
- To verify the pending deploy: on idc03,
  `systemctl --user cat kanban-dispatch.service | grep KANBAN_MAX_LOAD_PC`
  after `render-jobs.py --host idc03 --install`.

lessons:
- idc03 has TWO independent card-claim paths (runner-agent ~1min +
  kanban-dispatch 2min) with SEPARATE load-gate env vars
  (RUNNER_MAX_LOAD_PC vs KANBAN_MAX_LOAD_PC) — ansible runner-cap vars
  only reach runner-agent; checking one gate does not cover the other.
- runner-agent exempts remote-executor claims (kk_mac_local etc.) from the
  load gate by design (REMOTE_MAX_LOAD_PC default 0) — a claim during high
  host load is not automatically a gate bypass; check the executor class.
- `python3 scripts/render-jobs.py` with no --host re-renders ALL hosts —
  it also repairs pre-existing manifest→generated drift, which can make a
  "one-line" SSOT fix produce a wide systemd/generated diff (correct, but
  expect it).
- The ~11:01 "dispatches on loaded idc03" were actually tony-dell claims —
  card comms (`<host> claimed` / `started devin-task-… on <host>`) are the
  ground truth for WHERE a session ran, not which host was loaded.
