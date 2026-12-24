# Dispatch outcome — mddb-fleet-storage-review (disk pressure on idc02)

Card: `mddb-fleet-storage-review` · Worktree: `dispatch-wt-20261129-154842-disk-pressure-on-idc02-disk-au` · Date: 2026-11-29

## Result

idc02 root disk went **77% → 73%** (209G/290G, 81G free) — below the 75% disk-auto threshold — via a verified `-compact-db` swap of the mddb follower (14.79G → 5.51G, −8.6G net). Fleet-wide revision retention was applied online on all four writable/relevant instances; ~160k excess revisions deleted. The idc02 :11023 read replica was proven to have **zero consumers** and is recommended for removal (decision raised on the card).

## What was found

1. **Growth rate (task 1):** disk-trend.jsonl (4050 samples since 10-16) shows overall +2.79 GiB/day but **last-24h = −2.05 GiB/day** — the 18.3 GiB/day figure was the Nov 22–27 leader backfill storm (`ada-ha-bank-devin-handoff` 153k docs), not steady state. bbolt files never shrink on delete, so chronic write churn (~14 binlog entries/s peak) accumulates dead pages until compaction.
2. **Retention/compaction path (task 2):** `maxRevisions` caps only fire on new writes — `/v1/truncate {keepRevs}` does the retroactive trim in one bolt tx per collection and replicates via binlog. Byte reclaim needs offline `mddbd -compact-db` (bolt.Compact, self-verifies via child process) or export/import. Applied `maxRevisions=10` + truncate fleet-wide:
   - idc03 leader :11023 — revs **345,473 → 216,202 (−37%)**; worst offenders collapsed (home 21.7k→~0, projects-tony 19.1k→810, general 21.1k→2.2k, devin-tony 40.8k→17.9k under its existing 20-cap). Pre-existing 20/50 caps preserved.
   - idc03 ops :11026 — all 4 collections capped+truncated (heartbeats had 21.7k revs on 6 docs).
   - idc03 cms :11027 — 15 collections capped to 10, truncates run; existing 50-caps (ada-cms-pages, chaba-lessons, ada-cms-automation, ada-cms-pages-kk) verified **untouched**.
   - idc02 ops :11025 — 16 collections capped+truncated (revs 22.8k→19.8k).
3. **Replica verdict (task 3):** idc02 :11023 follower has **no consumers** — every unit env on idc02 (log-shipper, mddb-ops, gev-gemini, mddb-embed) points at idc03 `100.102.134.91`; no caddy route; MDDB_READ_URL retired; jobs pin the leader. It also carries non-binlogged stale residue (ada-cms-pages ~20.6k revs vs leader's 112). con01 warm follower + tony-dell stopped standby cover DR → recommend **remove or keep-stopped** (board request raised).
4. **Compaction executed (task 4):** follower `mddb.service` stopped 16:16, `mddbd -compact-db` produced verified 5.5G output, swapped via `podman unshare` (data dir owned by container uid), restarted 16:36 — replication caught up ~105k LSN backlog in ~4 min, `healthy:true`, `/v1/search` returns live docs, stats walk recomputing normally.

## Still open (board request `retention-applied-fleet-wide-maxrevision-7449b6`)

- **Leader :11023 (17.8G), cms :11027 (30G), ops :11026 (19G) still need compaction windows** — retention deleted the revs but bbolt files don't shrink; each needs stop→compact→swap (~30–90 min downtime).
- host-logs on :11026: 400,127 docs past retention; `deleteWhere` does ~55 docs/min (~120 h to drain) — needs export/reimport or a bulk-TTL/key-range path.
- ~30G stale idc02 artifacts (`~/.local/share/mddb-scratch-20261023` 22G + `mddb-restore-20261023` 8.2G) pending deletion approval.
- con01 follower shows `unhealthy`/lagging on the leader's replication status — pre-existing, worth a look.
- `mddb-restart.timer` failed 2026-11-29 05:00 (exit=125, fuse-overlay lstat on mddb-panel); `mddb-lab.service` masked-but-running 5d.

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-11-29-mddb-fleet-retention.yml` — full measurements, applied policy, compaction runbook notes, open items.
- Board request raised on the card with the three decisions (follower fate, compaction windows, stale-artifact deletion).

## How to verify

- `df -h /` on idc02 → 73%; `ls -la ~/.config/containers/mddb/data/` → single 5.5G `mddb.db`.
- `curl http://100.123.163.11:11023/v1/replication/status` → `healthy:true`.
- `curl http://100.102.134.91:11023/v1/stats` → `totalRevisions` ≈ 216k.

lessons:
- bbolt files never shrink on delete — retention (truncate/maxRevisions/deleteWhere) only stops growth; byte reclaim needs `mddbd -compact-db` (offline) or export/import swap.
- `maxRevisions` only trims on new writes; retroactive trim needs `POST /v1/truncate {collection, keepRevs}` — and it runs in ONE bolt tx per collection, so skip it on 700k-doc collections.
- `/v1/collection-config` (singular) sets config; `/v1/collection-configs` (plural) lists. mddb HTTP binds tailscale IPs, not localhost — `127.0.0.1` curls silently refuse.
- `-compact-db` output dir may be owned by container uid — swap files with `podman unshare mv`, not plain mv.
- `-compact-db` appears "stuck" ~2–3 min at the end — it's running a `-verify-db` child on the output; check `pstree` before assuming a hang.
