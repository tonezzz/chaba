# Dispatch outcome — emergency-watchdog-autonomous-local-thre-941ad9 (OPS-1798)

Card: `emergency-watchdog-autonomous-local-thre-941ad9` — autonomous
emergency response: the piece emergency-brake (OPS-1796) can't cover.
Host responds to itself when SSH/ansible is unreachable, load too high
to answer, or nobody watching. Builds on OPS-1796 + OPS-1726 governance
classes + OPS-1636 net-wedge watchdog.

Branch: `dispatch/20261205-132037-autonomous-emergency-response-`
(commit `26a8a1b5242`, NOT pushed — per dispatch rules)

## What changed

- `scripts/ops/emergency-watchdog.py` (new, 0755) — per-host local
  watchdog. Triggers with 3-check hysteresis: load1 > 4×online-CPU,
  MemAvailable < 5%, / or /home > 90%, mddb-stall (idc03 only: POST
  /v1/add to mddb-ops :11026 > 30s, fixed-key upsert → 1 doc). Responses:
  alert FIRST (board-api /inbox + auto-card `emergency-watchdog` comm,
  leads response by one cycle) → brake-batch (stop active batch-class
  user units) → brake-inference additionally on load/mddb-stall →
  disk-only cleanup (journal vacuum, podman prune, uv/pip cache). NEVER:
  datastore/gateway/interactive classes, no rm, no network restarts.
  Per-trigger 30min cooldown in state file; `--dry-run` and `--status`.
  Log: `~/var/log/emergency-watchdog.log`; state:
  `~/.local/state/emergency-watchdog/state.json`.
- `scripts/systemd-governance.py` — new `--class-units --host <h>` mode
  emitting `{user:{class:[units]}}` so brake lists and weight classes
  share one SSOT (job_fleet covers every enabled ssot.jobs systemd job).
- `ansible/playbooks/emergency-watchdog.yml` (new) — converges script +
  units JSON + user service/timer (every 2min) on `systemd_governed`
  (7 Linux hosts; macOS/kk-mac not in group). Apply-gated on
  `emergency_watchdog_apply`; header documents stopped-unit semantics
  and the v1 system-unit gap (tony-dell ollama).
- `scripts/ops/converge-check.py` — 7 CONVERGES pairs + playbook added
  to DIGEST_ONLY_PLAYBOOKS: drift detected + consult-advised, never
  auto-applied (it can stop services).
- `docs/ssot/jobs/infrastructure/2026-12-05-emergency-watchdog.yml` —
  runbook: triggers, responses, safety, deploy/rollback, verification.

## Verified (all evidence in card comms)

- `ansible-playbook playbooks/emergency-watchdog.yml --limit idc03
  -e emergency_watchdog_apply=true --check --diff` (from con01, minimal
  inventory — no vault needed): changed=4 (script, units JSON,
  service, timer), failed=0.
- Live `--dry-run`/`--status` on idc03: load1=5.27 vs threshold 16
  (4 cores ×4 — spec's "~48" assumed 12 cores; actual per-core math
  verified correct, NOT tripped), MemAvailable 34.7%, disk 72%,
  mddb-stall probe /v1/add answered 0.4s.
- Board alert path: real POST /inbox → focus-inbox file
  `2026-12-05-133007-emergency-watchdog.yml` confirmed on idc03 served
  checkout.
- Episode state machine exercised locally (forced trigger, dead
  BOARD_API, empty unit lists): streak 3 → alert, streak 4 →
  brake-batch+brake-inference, streak 5 → cooldown-blocked. NOTHING
  was stopped on any host.
- `pytest tests/ops/test_converge_check.py`: 44 passed.

## How to verify / deploy

```
python3 scripts/systemd-governance.py --check
python3 scripts/systemd-governance.py --class-units --host idc03
# post-merge, on controller (tony-dell):
scripts/ansible-run.sh playbooks/emergency-watchdog.yml \
  --limit idc03 -e emergency_watchdog_apply=true
# on host: ~/.local/bin/emergency-watchdog.py --dry-run / --status
```

## Notes / gaps

- NOT deployed — worktree only; apply is a post-merge manual step
  (DIGEST_ONLY in converge-check by design).
- v1 gap: system-scope units (tony-dell ollama.service) unreachable
  from a user timer — documented in playbook header + runbook.
- ssot.jobs.yml entry intentionally skipped per spec ("prefer a
  dedicated playbook since it's safety infra").

lessons:
- con01 has no ansible/vault — playbook --check ran fine with
  `pip install --user ansible-core` + ANSIBLE_VAULT_PASSWORD_FILE=<dummy>
  + a minimal inventory (ansible_host as tailnet IP fails host-key;
  bare hostname uses ~/.ssh/config alias).
- `systemctl --user` over ssh needs XDG_RUNTIME_DIR=/run/user/$(id -u)
  or the script's own fallback — both playbook and watchdog set it.
- Card spec math was off ("4x-core=~48" assumed 12 cores; idc03 has 4
  → threshold 16) — per-core-count implementation made the intent
  (normal load must not trip) correct anyway; worth flagging in review.
