# Dispatch outcome — fs-catalog phase-2 (AUD-1800 / card fs-catalog-phase-2-system-dirs-var-opt-e-0ca2c0)

## What changed

Commit `8a52862b802` on `dispatch/20261205-133530-fs-catalog-phase-2-extend-home` (not pushed).

New sibling of home-catalog/process-catalog — same collector → playbook → ssot.jobs.yml → reports/ pattern:

- `scripts/ops/fs-catalog.py` — per-host read-only collector:
  - depth-1 children of `/etc /var /opt /srv /usr/local /root` + every `/home/<user>`
  - depth-2 children of `/var/{lib,log,cache,tmp}` and `/opt` grandchildren (single `du -d2 /var` pass feeds both levels)
  - depth-3 children of `~/.config/{containers,systemd,secrets,dell-lane-configs,mn-ha-dev}` + `~/.cache` top-10 per home user — harvested from ONE `du -d3 <home>` pass per home (no extra traversals, no full-depth recursion)
  - `/var/tmp` age histogram (<1d/1-7d/7-30d/30-90d/>90d file+byte buckets)
  - `df -B1 -PT` filesystem usage per host
  - `tier` per entry: `declared-data | cache | app-data | residue-candidate | unknown`
- `scripts/ops/fs-catalog-report.py` — controller consolidation: upgrades `tier` to `declared-data` when a path matches data paths DECLARED in repo SSOT (`ssot.storage.yml`, `ssot.cleanup.yml` protected_paths, `ssot.gdrive-roots.yml`; `~` expands to any `/home/<user>` or `/root`) — repo declarations beat name heuristics, so idc03's 86G `.config/containers` podman storage stays never-touch. Computes per-host stats (disk %, cataloged bytes, bytes-by-tier, residue candidates, disks ≥80%), week-over-week per-path deltas + disk-% drift, writes `latest.json` + `<host>-<date>.json` + `digest-<date>.md`, appends `stats.jsonl`, optional `--board` upsert to `ada-cms-pages/fs-catalog`.
- `ansible/playbooks/fs-catalog.yml` — `all:!macos:!disabled`, same controller self-detect as process-catalog; collector task escalates via `become` (`fs_become`, default true) for `/root` + restricted `/var/lib`; play stays `become:false` so report tasks never escalate. `--check` runs collector, skips consolidation.
- `docs/ssot/infrastructure/ssot.jobs.yml` — weekly job `fs-catalog` (idc02, Sun 07:15 Asia/Bangkok, board_notify=true, timeout 30m) + rendered `systemd/generated/idc02/fs-catalog.{service,timer}`.
- `docs/ssot/jobs/ops/2026-12-05-fs-catalog.yml` — job trail doc.

## Result / verification

- Collector live on con01 (unprivileged): 18.4s, 7 roots, `/home/tony` 31 depth-1 entries, depth-2 populated for all four `/var` targets, whales for `.config/{containers,systemd}` + `.cache` top-10, df parsed.
- Report script end-to-end on the real con01 raw doc: `latest.json`, dated host file, digest, `stats.jsonl` line all written; 19 SSOT declared paths extracted; tier refine + stats + digest verified.
- `render-jobs.py --host idc02 --check` → OK (235 jobs); playbook `--syntax-check` → OK.
- NOT run fleet-wide: con01 lacks `~/.config/secrets/ansible-vault-password` (vaulted host_vars), so the playbook only runs from the real controller (idc02). First live run = weekly timer after merge + `render-jobs.py --host idc02 --ids fs-catalog --install`.

## How to verify after merge

1. On idc02: `cd ~/CascadeProjects/chaba && git pull` (via chaba-repo-sync), then `python3 scripts/render-jobs.py --host idc02 --ids fs-catalog --install`.
2. Manual run: `cd ansible && ansible-playbook playbooks/fs-catalog.yml -e board_notify=true` (or `--limit idc03` first).
3. Check `reports/fs-catalog/latest.json` + `digest-<date>.md` on idc02 and the `fs-catalog` board report; `stats.jsonl` gets one line per run for week-over-week deltas.

## Follow-ups

- Phase-2 tidy consumes `tier`; SSOT declared-path coverage is thin (19 paths) — growing `ssot.storage.yml` widens the never-touch net.
- omen `/var/tmp` 3.4G age-profile is the first real histogram test — check the digest after the first fleet run.

lessons:
- du -dN traversal cost is independent of N — harvest deeper levels from one pass instead of re-scanning (du -d3 <home> yields depth-1 + whale children free).
- ansible.cfg `vault_password_file` is mandatory even for --syntax-check-adjacent runs; non-controller hosts without ~/.config/secrets/ansible-vault-password cannot run inventory playbooks at all.
- df -B1 -PT column order is fs type size used avail pct mount — no fstype column under plain -P.
- find -printf returns rc=1 on permission-denied dirs with empty stdout — treat as zeroed+note, not missing.
