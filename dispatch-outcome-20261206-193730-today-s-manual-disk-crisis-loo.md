# Dispatch outcome — disk-response-playbooks (OPS-2013)

## What I found
Parts A and B of the card were already shipped earlier the same day and
merged upstream: `ansible/playbooks/disk-dig.yml` (PR #326, read-only
whale-hunt) and `ansible/playbooks/archive-offload.yml` (PR #327,
rclone copy -> check -> gated delete). This dispatch completed **part C**
plus the DONE-WHEN wiring.

## What changed (commit 7cc8b6ce09c on dispatch/20261206-193730-today-s-manual-disk-crisis-loo)

- `ansible/playbooks/disk-remediate.yml`
  - NEW: devin `sessions.db` handler — probes db+wal+shm bytes, `fuser`
    idle gate, then `PRAGMA wal_checkpoint(TRUNCATE)` + `VACUUM` via
    python3 sqlite3 under `timeout 900`. Double-gated: only runs when
    `disk_needs_fix` + `disk_remediate_apply` + not check-mode + db
    non-empty + no live holder + post-cleanup avail > db GiB +
    `disk_devin_vacuum_headroom_gib` (default 2). Re-probes df after.
  - NEW: root-owned escalation — `-e disk_escalate_card=<id>` posts a
    board-api `/comment` per host naming the root-owned count; without
    the var behavior is unchanged (count still in the assessment line).
  - Chrome SW CacheStorage sweep was already present (5 GiB cap, >7d
    entries) — verified, documented as recurring-by-design.
- `scripts/ada/disk-trend-watch.py` — disk-auto card `help` text now
  spells out the responder loop: disk-dig -> disk-remediate ->
  archive-offload.
- `docs/runbooks/disk-pressure-ansible-remediate.md` — new "responder
  loop" section with the three commands + gates; cleanup table gained
  Chrome-SW and sessions.db rows; related links updated.
- `docs/ssot/jobs/infrastructure/2026-12-06-disk-response-playbooks.yml`
  — job trail (context, shipped parts A/B/C, safety gates, verification).

## Verification
- `ansible-playbook --syntax-check playbooks/disk-remediate.yml` — clean.
- `--check --diff --limit con01 -c local` — 17 ok / 10 skipped / 0 failed;
  assessment line shows devin-db size, fuser state, root-owned count.
- Same with `-e disk_remediate_apply=true` under `--check` — all mutating
  tasks correctly skipped, no template errors in apply-path conditionals.
- VACUUM python snippet smoke-tested on a scratch sqlite3 db — OK.
- Card comms posted with the outcome.

## Notes / how to verify after merge
Run from the ansible controller (tony-dell) or any host with ssh keys:
`ansible-playbook -i inventory/hosts.yml playbooks/disk-remediate.yml
--check --diff --limit <host>` then apply with
`-e disk_remediate_apply=true [-e disk_escalate_card=<id>]`.
`disk-dig.yml --limit <host>` and `archive-offload.yml` are unchanged.

lessons:
- con01 cannot ssh to its own tailnet IP (publickey) — use `-c local`
  for self-probes or run from tony-dell; disk-dig already solves this
  via controller_self detection, disk-remediate does not.
- Ansible `when` list items can still hit undefined vars — give
  `| default(0)` on facts that only exist on the apply path
  (disk_avail_after_kib) or dry-runs error out.
- `fuser <file>` rc==0 means a process holds it; pair with a bytes>0
  probe so a missing db can't false-positive the in-use flag.
- disk-auto cards rewrite `help` on every upsert — updating
  disk-trend-watch.py propagates the new responder loop without
  touching existing cards.
