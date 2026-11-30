# MDDB prune / distill / compact — standard procedure

Established 2026-10-26 (MEM-0871) after the ops-bank 18.9G→321M + main-bank 8.8G→3.3G
reduction. This is the reference for any "mddb is too big" work.

## The storage model — know which layer you're cutting

1. **Live documents** — what `/v1/search` returns. Cut by delete/delete-batch/delete-collection/truncate.
2. **Revisions** — every write keeps N revs per doc (unbounded without `maxRevisions`). Cut logically by `/v1/truncate`; prevented by collection-config `maxRevisions`.
3. **Vectors + index** — per-doc embedding chunks; rebuilt only via the embed queue (async).
4. **bbolt freelist** — deleted pages are marked free and REUSED, but the file never shrinks.
   Reclaim requires a physical rebuild (paths B or C below).
5. **Freelist-on-disk** — `MDDB_FREELIST_SYNC=true` persists the freelist on commit.
   Without it every open re-walks every page (the 45-min restart bug).

## Guard stack (keep it armed, always)

- `prune-old-docs.timer` on idc03 — daily 09:30, `scripts/ada/prune-old-docs.py`.
  Policy: ops `host-logs` >3d (`ts`; was 14d — 14d ≈ 530k docs broke the
  ~250k `/v1/search` paging limit and silently disabled the sweep, MEM-0871
  2026-11-07), `ada-ha-events-*`/`ada-ha-snapshots-*` >30d.
  OPS_COLLECTIONS routes host-logs to `MDDB_OPS_URL`; everything else hits the leader :11023.
- `maxRevisions` per collection (`PUT /v1/collection-config`) — ops 3/10/5, cms 5, embed 3, main 20.
- `mddb-restart.timer` Sun 05:00 — all 5 containers (bounds RSS; restarts are seconds now).
- `MDDB_FREELIST_SYNC=true` on every quadlet.

## Procedure A — retention sweep (logical prune)

Run on idc03: `python3 scripts/ada/prune-old-docs.py [--dry-run]`

- Pages collections 5k at a time, delete-batches expired keys.
- Limit: on very large collections (~250k+ docs) `/v1/search` paging hits the server's ~50s
  request deadline — enumeration fails entirely (see path B escape hatch).
- For a collection that is entirely garbage (e.g. unbounded telemetry), prefer
  `POST /v1/delete-collection {"collection": "<name>"}` — one call.
  WARNING: it deletes EVERY doc including policy-keepers; on a ~260k-doc collection it ran
  in a single tx that OOM-killed mddb-ops (2.5G peak) — the drop still committed.
  Run during low load; expect the service to restart.

## Procedure B — export → fresh-db rebuild (telemetry / no-vector banks only)

Drops vectors, so ONLY for banks with no embeddings (ops).

1. `POST /v1/export {"collection":"<c>"}` → JSONL (key/lang/meta/contentMd per line) per collection.
2. Fresh scratch mddbd on an empty dir (`-v /tmp/x:/app/data:U`, port 11088) — opens instantly.
3. Re-add via `POST /v1/add {collection,key,lang,contentMd,meta}` (~80/s).
4. Verify counts on scratch stats vs export.
5. `systemctl --user stop mddb-<bank>`; `podman unshare sh -c 'mv mddb.db mddb.db.pre && mv <fresh> mddb.db'`;
   start; verify health+stats+producer write path; delete `.pre`.
6. Window cost: docs written between export and swap are absent (producers' cursors keep moving; raw sources like journald persist anyway).

## Procedure C — offline bbolt compact (vector-safe, any bank)

The only path that shrinks the file while preserving EVERYTHING (docs, revs, vectors, index).
`/v1/backup` and `/v1/restore` are FILE-LEVEL copies — they do NOT compact (verified 2026-10-26).

```bash
systemctl --user stop mddb-<bank>
podman run --rm -v ~/.config/containers/mddb-<bank>/data:/work:U \
  docker.io/golang:1.23-bookworm bash -c \
  "go install go.etcd.io/bbolt/cmd/bbolt@v1.4.3 >/dev/null 2>&1; \
   /go/bin/bbolt compact -o /work/mddb-compact.db /work/mddb.db"
podman unshare sh -c "cd ~/.config/containers/mddb-<bank>/data && \
  mv mddb.db mddb.db.pre-compact && mv mddb-compact.db mddb.db"
systemctl --user start mddb-<bank>
# verify: /health, /v1/stats doc counts, a vector-search with real scores — then:
podman unshare rm ~/.config/containers/mddb-<bank>/data/mddb.db.pre-compact
```

- ~10-15 min for an 8.8G db on idc03's loaded SSD. Downtime = the whole sequence.
- Rollback: `.pre-compact` file stays until verified.
- bbolt@v1.4.3 because latest needs go>=1.25; the 1.23-bookworm image is already pulled on idc03.
- Verified 2026-11-24 (idc03 mddb-ops, 76G -> 6.2G): after restart, `/v1/stats` stayed
  `statsPending` with empty collections for many minutes — NOT data loss. Verify with
  `POST /v1/search {"collection":"<name>","query":"","limit":1,"offset":0}` and compare a
  returned document id to the live bank (device-telemetry and host-logs both matched).
- The compacted `.db` and `.pre-compact` are subuid-owned (100999) after a `:U` mount:
  plain `rm` fails `Permission denied`; use `podman unshare rm -f` (already in the command
  above). A large bbolt compact can outlive an SSH session — run it detached or reattach
  before the swap; do not re-trigger it.

## Procedure D — bulk-expiry drain via export + delete-batch (host-logs scale)

For collections where the expired set is a large fraction of the collection
(host-logs: ~500k expired of ~750k, 2026-11-30), `deleteWhere` is the wrong
tool — it re-evaluates the meta filter over the whole collection per call
(~110s fixed) ≈ 55 docs/min ≈ 120h to drain, and even at steady state
(~84k docs/day expiry on host-logs) it cannot keep up.

1. `POST /v1/export {"collection":"host-logs","format":"ndjson"}` — one
   streaming pass, ~45s for 750k docs / 373MB even on the loaded ops
   instance (well under the 120s `MDDB_HTTP_WRITE_TIMEOUT`).
2. Filter client-side on `meta.ts < cutoff`; collect `{"key","lang"}`.
   Do NOT try a key-range delete: shipper keys are
   `hostlog/<host>/<rt_us[-12:]>-<hash8>` and rt is truncated to 12 digits
   (~11.6-day wrap), so expired and live keys interleave.
3. `POST /v1/delete-batch` in chunks of ~1000 docs (~50 docs/s measured;
   chunk=5000 was slower per-doc — single big tx). Idempotent: `notFound`
   is counted, not failed, so re-runs and mid-drain docs are safe.

Implemented as `sweep_bulk` in `scripts/ada/prune-old-docs.py` (BULK =
{"host-logs"}) — the daily 09:30 sweep now drains host-logs this way.
Standalone helper: `scripts/ada/host-logs-drain.py` (keys/delete phases,
for manual drains against an export file).

For a one-shot drain while the service is otherwise busy, the same path
works against an OFFLINE copy: `podman unshare cp` the data-dir `mddb.db`
to scratch, run `mddbd` on `127.0.0.1:<port>` against the copy, export +
extract keys there (idle instance = fast, zero prod load), then
`delete-batch` the keys against the live API.

## Distillation guidance

- Raw telemetry (host-logs) is a SEARCH INDEX, not an archive — journald keeps originals per host.
  Digests (`logs-report.py` chain) already capture the signal; distill before deleting only if
  you need >retention-window queryability of raw lines.
- Memory banks are the opposite: never distill ada-*-bank collections — the raw docs ARE the memory.

## Gotchas that cost us hours — read before improvising

- `/v1/stats` is unanswerable on big/loaded dbs (>5min). Use `/v1/vector-stats`, file sizes, dry-runs.
- `/v1/backup` writes to the container's `/app/backups/` = EPHEMERAL overlay layer; verify pass can
  take 2h on a big db and the result may be discarded if the client disconnects. `podman cp` files out.
- Files in data dirs are container-uid owned — every file op goes through `podman unshare`.
- A copied live `mddb.db` opens fine on a scratch instance (recovers to last committed tx) — useful
  for offline enumeration when the live API can't page a huge collection.
- "copied/written" ≠ "indexed" — `embedded_documents == total_documents` is the only done signal.
