# dispatch outcome — lab-database-catalog

## What changed

- `scripts/data-asset-catalog-db.py` (new, ~700 lines) — live-probing
  generator for the database tier. Probes: MDDB `/v1/stats` on all 5
  planes; postgres via `podman exec chaba-postgres-16 psql`
  (pg_stat_user_tables row estimates, information_schema column hints,
  max(<ts_col>) last_write); sqlite via python3 sqlite3 (local + one
  ssh call per remote host); jsonl/csv via wc -l + mtime + first-line
  stats. `--no-probe` for offline shape.
- `docs/ssot/generated/data-assets-db.yml` (new) — 32 database
  surfaces, 306 collections/tables, 27 reachable / 5
  unreachable-or-missing, 20 canonical flags.
- `scripts/board/board-api.py` — new read-only `GET /data-assets-db`
  endpoint (+ route + docstring) mirroring `/data-assets`; filters
  `?q=&engine=&host=&status=&canonical=&limit=`. Goes live on idc03 at
  the next board-api restart after merge (deploy not in dispatch
  scope).
- `docs/kb/data-assets-db-catalog.md` (new) — topology table, canonical
  resolutions, known gaps, regen instructions.

## Key findings

- MDDB is 5 planes, not 2: :11023 leader (idc03, ada banks), :11027 CMS
  (idc03, chaba-*/kb-*/job-runs 543k docs), :11025 ops (idc02),
  :11026 logs (idc03, host-logs ~790k high-churn), :11028 embed replica
  (idc02, read-only subset of :11027). :11023 total 256k docs / 8.2GB;
  :11027 total 567k docs / 34GB.
- Canonical resolutions: bank-harvest→tony-dell (macbook copy stale
  2026-12-13); yomi search-index.db→idc03 (tony-dell copy stale
  2026-10-13); gold-eval→tony-dell (macbook only partial paper/);
  news_candidates + fdi catalog + fdi set_stocks→idc03 served checkout
  ($DATA_DIR = read-only mirror); set_margin_*.csv→tony-dell exec
  checkout ONLY (not on idc03, not in data tier — single copy);
  gold set*_stocks*→tony-dell exec checkout.
- postgres MCP `pg_connect` is broken fleet-side: DATABASE_URL resolves
  localhost→127.0.1.1 but the quadlet binds 127.0.0.1/100.68.142.13 —
  direct podman-exec works. Carded in OPS-2701.
- `event_news_links.jsonl` (in card spec) does not exist anywhere
  searched — cataloged as `status: missing` with nearest artifacts.
- open-notebook/surreal on idc01 was already retired (card
  open-notebook-retention); idc01 itself unreachable → mddb DR follower
  :11123 also down.
- weaviate :8084 parked → listed unreachable.

## Done-when check

- >=8 surfaces with collection/table detail: 32 databases, 306
  collections/tables. PASS
- Canonical flags for known duplicates: all resolved above. PASS
- Unreachable listed not silent: 5 entries (idc01 x2, weaviate,
  postgres-mcp, event_news_links missing). PASS
- Spot-check 3 collections vs live query: chaba-lessons 365=365 exact;
  ada-ha-bank-devin-handoff stats 250224 vs live search total 250225
  (stats snapshot ~10min stale, +1 doc — honest lag); host-logs
  :11026 stats 778448→792025 between snapshots (live append plane,
  search returns docs). PASS

## Verify

```
python3 scripts/data-asset-catalog-db.py          # regenerate
python3 -c "import yaml; yaml.safe_load(open('docs/ssot/generated/data-assets-db.yml'))"
# after board-api restart on idc03:
curl -s 'https://idc03.taila0626a.ts.net:10000/data-assets-db?canonical=canonical&limit=5'
curl -s 'https://idc03.taila0626a.ts.net:10000/data-assets-db?q=gold'
```

## Follow-ups

- OPS-2701 (created): weekly regen job for the catalog + postgres-mcp
  DATABASE_URL host fix.

lessons:
- mddb /v1/stats gives per-collection documentCount but NO last_write — record plane statsComputedAt and leave collection last_write null rather than faking it.
- postgres on tony-dell is a rootless quadlet bound to 127.0.0.1+tailnet IP only; localhost->127.0.1.1 misses it — podman exec psql is the reliable probe path (same as db-freshness-watchdog).
- Remote probe payloads via ssh need base64 — quoting JSON through ssh argv silently truncates.
- brace expansion `{a,b}` does not work in remote os.path — enumerate members explicitly or use glob patterns.
- idc01 is fully unreachable (ssh+tcp timeout) — treat open-notebook/surreal/mddb-follower as down, not just retired.
