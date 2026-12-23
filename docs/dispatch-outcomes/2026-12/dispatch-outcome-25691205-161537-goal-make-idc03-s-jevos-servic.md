# Dispatch outcome — jevos-authority-flip-idc03-prep

## What changed

- **idc03 jevos.service rebound to tailnet**: ExecStart changed from
  `jev serve` (127.0.0.1-only) to
  `jev serve --host 100.102.134.91 --port 8017 --threads 2` — idc02 flag
  parity exactly as carded.
- **Root cause of "ansible-managed" claim**: the live unit header said
  `Managed by chaba/ansible (jevos-service.yml)`, but that playbook was
  created in a 2026-11-26 dispatch and never merged to master — the unit
  was live-only drift. Recreated it:
  - `ansible/playbooks/jevos-service.yml` (copy + daemon-reload + enable,
    never restarts — same shape as idc02-jev-services.yml)
  - `ansible/files/idc03/user-units/jevos.service`
  - registered in `scripts/ops/converge-check.py` CONVERGES
- **Applied via governed path**: `ansible-run.sh playbooks/jevos-service.yml
  --limit idc03 -e jevos_service_apply=true -e card_id=...` then
  `unit-lifecycle.yml` restart (both gated, ledgered, board-api commented).
- **SSOT**: `ssot.audit.hosts.yml` idc03 jevos note updated;
  evidence at `docs/ssot/jobs/infrastructure/2026-12-05-jevos-idc03-authority-prep.yml`.
- Commit `efd0891b494` on `dispatch/25691205-161537-goal-make-idc03-s-jevos-servic`
  (not pushed — dispatch merge contract).

## Result / verification

- `curl http://100.102.134.91:8017/health` from tony-dell → **200 ready**,
  model jevos-v5 (was connection-refused before).
- Real `/v1/systemone` lane_state POST to **both** instances →
  byte-identical answers (`free_lane`, conf 0.4331935643215075).
- `lane-classify-probe.py --limit 5` parity: both n=5 errors=0,
  acc=0.0, mean_conf=0.3497; idc03 p50 7.2s vs idc02 p50 13.3s.
- Unit: active/running, NRestarts=0, journal shows
  `listening on http://100.102.134.91:8017`, ready in 14.3s.
- **Zero consumer impact**: JEVOS default still idc02:8017; both
  instances serving — dual-run soak started ~16:20 +07. idc02 remains
  authoritative; consumer flip belongs to the gated follow-up card
  `jevos-consumer-flip-idc03` after >=24h soak.

## Rollback

Restore ExecStart to `jev serve`, daemon-reload, unit-lifecycle restart —
localhost binding restored, no consumer impact.

lessons:
- A unit file header claiming "Managed by chaba/ansible (X.yml)" is not
  proof the playbook exists — jevos-service.yml was never merged; always
  `git log --all -- <playbook>` before trusting the header.
- `systemctl --user` works directly over SSH ansible runs on these hosts
  (linger/user manager) — no XDG_RUNTIME_DIR gymnastics needed in
  playbooks, though unit-lifecycle.yml handles it anyway.
- ansible-run.sh resolves REPO from the worktree it lives in, so a
  dispatch worktree can run its own just-created playbooks against the
  fleet — no need to wait for merge.
- jev /v1/systemone answers are deterministic per model — identical
  payloads on idc02+idc03 returned byte-identical probabilities, which
  makes dual-run parity checks trivial.
