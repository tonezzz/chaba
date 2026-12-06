# Dispatch outcome — idc02-embed-units-governance-class (OPS-1863)

## What changed

- `docs/ssot/infrastructure/ssot.systemd-governance.yml` — idc02 `units:` now
  declares `mddb-embed: batch` and `weaviate-embedding: batch` (CPUWeight=50,
  IOWeight=50 via `99-cpu-deprioritize.conf`); stale `open-jev: inference`
  entry removed (unit retired inactive+disabled on idc02, relocated to con01
  per OPS-1828).
- Applied on idc02 via `scripts/ansible-run.sh playbooks/systemd-governance.yml
  --limit idc02 -e systemd_governance_apply=true -e card_id=idc02-embed-units-governance-class`
  (ok=6 changed=3 failed=0; user daemon-reload fired). Preflight `--check
  --diff` first; post-apply re-check is `changed=0` (idempotent).
- Host cleanup: deleted orphaned managed drop-in
  `~/.config/systemd/user/open-jev.service.d/99-cpu-priority.conf` on idc02 —
  the playbook only writes drop-ins, never removes them, so dropping the YAML
  entry alone would have left drift.
- First full converge also wrote batch drop-ins for the idc02 `job_fleet`
  (declared `job_fleet: batch`) — expected one-time catch-up, same semantics
  as the idc03 note in the file.

## Verified on idc02 (via ansible ad-hoc, runuser tony + user bus)

- `mddb-embed.service`: CPUWeight=50, IOWeight=50, active
- `weaviate-embedding.service`: CPUWeight=50, IOWeight=50, active
- `ollama.service`: CPUWeight=400 (unchanged), active
- `mddb-ops.service`: CPUWeight=2000 (unchanged), active
- `99-cpu-deprioritize.conf` present in both `.service.d/` dirs;
  `open-jev.service.d/` absent.
- Load still ~16/14/12 — expected; weights reprioritize under contention,
  the embed backlog still drains. No units were killed or restarted.

## Classification rationale

mddb-embed is the embed-backlog drain (write-side queue worker); query-time
embeddings go through ollama/embed-pool-shim (inference class, untouched).
weaviate-embedding serves the weaviate indexer; its MiniLM embeddings are
sub-second even at weight 50, and CPUWeight only bites under contention —
batch per card spec, no inference carve-out needed.

## Deliverables

- Evidence: `docs/ssot/jobs/infrastructure/2026-12-06-idc02-embed-governance.yml`
- Commit: `9184b7d1f7c` on `dispatch/25691206-115752-from-the-2026-12-06-load-revie`
- Ansible run ledger: `~/.local/state/chaba/ansible-runs.jsonl` (+ board-api
  comment auto-posted by ansible-run.sh)

lessons:
- systemd-governance playbook writes drop-ins but never removes them — retiring a unit from ssot.systemd-governance.yml requires manual host cleanup or the managed drop-in becomes orphan drift.
- ansible ad-hoc on idc02 connects as root; `systemctl --user` needs `runuser -u tony -- env XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus`.
