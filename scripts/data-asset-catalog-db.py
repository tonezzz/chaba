#!/usr/bin/env python3
"""data-asset-catalog-db.py — schema-level index of Chaba's database tier.

Card lab-database-catalog (follow-up to lab-data-asset-catalog /
OPS-1731): docs/ssot/generated/data-assets.yml catalogs stores at
path/API level; this sibling indexes the DATABASES inside them —
collections, tables, row counts, write freshness, canonical flags.

Answers:
  what DBs exist        -> databases[] (engine, location, status)
  what's inside         -> collections_or_tables[] per database
  which copy is truth   -> canonical_flag + replicas[] (verified
                           2026-12-19 — see CANONICAL_NOTES)
  what's fresh          -> last_write per collection/table where the
                           engine exposes it (mddb stats carries no
                           per-collection write ts -> null, honest)

Engines probed live (all read-only):
  mddb      GET {plane}/v1/stats — 5 planes (leader/ops/logs/cms/
            embed-replica); collection name + documentCount.
  postgres  `podman exec chaba-postgres-16 psql` (db-freshness-watchdog
            pattern) — pg_stat_user_tables row estimates, column hints,
            max(<ts_col>) last_write for populated tables.
  sqlite    sqlite3/python3 sqlite3 over local paths and ONE ssh
            python3 call per remote host (data-census.py pattern).
  jsonl     wc -l + mtime + first-line keys (schema hint).

Unreachable/retired engines are emitted as status=unreachable|
retired|missing entries — never silently dropped.

Usage:
  data-asset-catalog-db.py                # probe + write generated yml
  data-asset-catalog-db.py --no-probe     # offline shape only
  data-asset-catalog-db.py --out /tmp/x.yml --json

Env: MDDB_LEADER/MDDB_OPS/MDDB_LOGS/MDDB_CMS/MDDB_EMBED (plane URLs),
     PG_CONTAINER (default chaba-postgres-16),
     SSH_OPTS (default "-o BatchMode=yes -o ConnectTimeout=6").
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
OUT_YML = REPO / "docs/ssot/generated/data-assets-db.yml"

SSH_OPTS = os.environ.get("SSH_OPTS",
                          "-o BatchMode=yes -o ConnectTimeout=6").split()

# ---------------------------------------------------------------------
# MDDB planes — current 4-plane map + 1 retired (docs/kb/mddb-ops-split.md).
# :11023 leader/memory, :11025 ops (idc02), :11026 logs (idc03),
# :11027 content/CMS (idc03). :11028 embed replica RETIRED 2026-12-20
# (card mddb-embed-11028-retire-execution — prod already bge-m3 via
# embed-pool-shim; cold copy ~/backups/mddb-embed-11028-retired-20261220/).
# ---------------------------------------------------------------------

MDDB_PLANES = [
    {"id": "mddb-leader", "plane": "memory/primary",
     "url": os.environ.get("MDDB_LEADER",
                           "http://100.102.134.91:11023/v1"),
     "host": "idc03", "role": "leader",
     "note": "ada-ha-bank-*, devin-lesson-bank and misc semantic "
             "content; wr mode; THE canonical plane for its "
             "collections"},
    {"id": "mddb-cms", "plane": "content/CMS",
     "url": os.environ.get("MDDB_CMS",
                           "http://100.102.134.91:11027/v1"),
     "host": "idc03", "role": "leader",
     "note": "ada-cms-*, chaba-*, kb-*, documents, "
             "infrastructure-ssot, chaba-lessons; canonical plane"},
    {"id": "mddb-ops", "plane": "ops/telemetry",
     "url": os.environ.get("MDDB_OPS",
                           "http://100.123.163.11:11025/v1"),
     "host": "idc02", "role": "leader",
     "note": "ada-ha-events-*/actions-*/snapshots-*/recall-summary-*, "
             "ada-ha-scenario-reports, yomi-digest; no embeddings"},
    {"id": "mddb-logs", "plane": "logs",
     "url": os.environ.get("MDDB_LOGS",
                           "http://100.102.134.91:11026/v1"),
     "host": "idc03", "role": "leader",
     "note": "host-logs, device-telemetry, host-logs-state, "
             "ops-digests, ada-nest-heartbeats; no embeddings"},
    {"id": "mddb-embed-replica", "plane": "embed replica",
     "url": os.environ.get("MDDB_EMBED",
                           "http://100.123.163.11:11028/v1"),
     "host": "idc02", "role": "replica",
     "retired": "2026-12-20 (card mddb-embed-11028-retire-execution)",
     "note": "RETIRED 2026-12-20 — was live BGE embed-relevant subset of "
             ":11027; prod :11023 already serves bge-m3 dense via "
             "embed-pool-shim :11436 so the replica compared bge vs bge. "
             "Cold DB copy ~/backups/mddb-embed-11028-retired-20261220/ "
             "kept to ~2026-12-27."},
]

# ---------------------------------------------------------------------
# Postgres — chaba-postgres-16 quadlet on tony-dell (pgvector pg16).
# Databases: chaba (shared app store), trade (backtest, empty),
# postgres (system). Access via podman exec psql (watchdog pattern).
# ---------------------------------------------------------------------

PG_CONTAINER = os.environ.get("PG_CONTAINER", "chaba-postgres-16")

# ---------------------------------------------------------------------
# File/sqlite/jsonl stores. host 'local' = probed on the machine running
# this script; otherwise one ssh python3 call per host.
# canonical: 'canonical' | 'replica' | 'mirror' | None (single copy).
# ---------------------------------------------------------------------

FILE_STORES = [
    # --- bank-harvest (canonical tony-dell; macbook = stale replica) ---
    {"id": "bank-harvest-jsonl", "engine": "jsonl", "host": "local",
     "path": "~/bank-harvest", "canonical": "canonical",
     "canonical_note": "live writer host (jobs host=tony_dell); "
                       "tony-macbook ~/bank-harvest is a stale replica "
                       "(last write 2026-12-13 vs dell 2026-12-19)",
     "members": ["kasset_ledger.jsonl", "kasset_trades.jsonl",
                 "kasset_trades_gmail.jsonl", "gmail-bank.jsonl",
                 "manifest.jsonl", "cash_summary.json",
                 "kasset_summary.json", "state.json"],
     "write_jobs": ["bank-harvest", "kasset-trade-harvest",
                    "kasset-my-page", "kasset-nav-harvest"],
     "consumers": ["bank-alert-index", "kasset-recon",
                   "my_funds/my_portfolio pages", "portfolio digest"]},
    {"id": "bank-harvest-pdf-index", "engine": "sqlite", "host": "local",
     "path": "~/bank-harvest/pdf-index.db", "canonical": "canonical",
     "canonical_note": "same store as bank-harvest-jsonl; written by "
                       "bank-pdf-index.py (bank-harvest job)",
     "write_jobs": ["bank-harvest"], "consumers": ["bank-pdf-index"]},
    {"id": "bank-harvest-macbook-replica", "engine": "jsonl",
     "host": "tony-macbook", "path": "~/bank-harvest",
     "canonical": "replica",
     "canonical_note": "stale replica of tony-dell ~/bank-harvest — "
                       "not the writer; do not read for freshness",
     "members": ["kasset_ledger.jsonl", "cash_summary.json",
                 "kasset_summary.json"],
     "write_jobs": [], "consumers": []},

    # --- yomi LINE index (canonical idc03; dell copy stale) ---
    {"id": "yomi-search-index", "engine": "sqlite", "host": "idc03",
     "path": "~/.local/share/yomi/search-index.db",
     "canonical": "canonical",
     "canonical_note": "yomi-api + yomi-update-* jobs run on idc03; "
                       "tony-dell ~/.local/share/yomi/search-index.db "
                       "is a stale leftover (2026-10-13)",
     "write_jobs": ["yomi-update-all", "yomi-update-active"],
     "consumers": ["yomi MCP search_messages/collect_messages",
                   "yomi-mddb-digest"]},
    {"id": "yomi-search-index-dell-stale", "engine": "sqlite",
     "host": "local", "path": "~/.local/share/yomi/search-index.db",
     "canonical": "replica",
     "canonical_note": "stale leftover — canonical index lives on "
                       "idc03 (see yomi-search-index)",
     "write_jobs": [], "consumers": []},

    # --- gold-eval ledgers/state (canonical tony-dell) ---
    {"id": "gold-eval", "engine": "jsonl", "host": "local",
     "path": "~/gold-eval", "canonical": "canonical",
     "canonical_note": "all gold-*/set-paper jobs host=tony_dell; "
                       "tony-macbook ~/gold-eval holds only a partial "
                       "paper/ legacy copy",
     "members": ["trades.jsonl", "ylg_ledger.jsonl",
                 "ylg_email_events.jsonl", "gold_position.json",
                 "forecast/predictions.jsonl",
                 "forecast/resolutions.jsonl",
                 "forecast/set_trail_trades.jsonl",
                 "forecast/trail_shadow.jsonl",
                 "forecast/gold_trail_trades.jsonl",
                 "paper/ledger_*.csv"],
     "write_jobs": ["gold-thb-usd-lab", "gold-paper-trade",
                    "gold-watch", "gold-my-page", "gold-tg-report",
                    "gold-forecast-eval", "ylg-email-sync",
                    "set-paper-trade", "set-ord100-paper",
                    "set-factor-paper", "set-sector-paper",
                    "set-timing-overlay-paper", "set-lowvol-paper",
                    "set-market-expansion"],
     "consumers": ["forecast_report", "gold_report_watchdog",
                   "jump-hazard logs", "Telegram reports"]},
    {"id": "gold-eval-macbook-partial", "engine": "jsonl",
     "host": "tony-macbook", "path": "~/gold-eval",
     "canonical": "replica",
     "canonical_note": "partial legacy (paper/ only, 2026-12-12) — "
                       "canonical is tony-dell ~/gold-eval",
     "members": ["paper"], "write_jobs": [], "consumers": []},

    # --- news candidates pool (canonical idc03 served checkout) ---
    {"id": "news-candidates", "engine": "jsonl", "host": "idc03",
     "path": "~/CascadeProjects/chaba-tony-dell/experiments/"
             "fdi-sector-impact/data/news_candidates.jsonl",
     "canonical": "canonical",
     "canonical_note": "gitignored pool lives solely in the idc03 "
                       "SERVED checkout; board-api POST "
                       "/news-candidates appends here; "
                       "$DATA_DIR/fdi-sector-impact/data/ is a "
                       "read-only nightly mirror",
     "write_jobs": ["news-event-feeds", "board-api /news-candidates"],
     "consumers": ["GET /news-candidates", "news-event-study",
                   "news-sentiment-eval", "embed-lane-news"]},
    {"id": "news-candidates-state", "engine": "text-state",
     "host": "idc03",
     "path": "~/CascadeProjects/chaba-tony-dell/experiments/"
             "fdi-sector-impact/data/",
     "canonical": "canonical",
     "members": ["news_candidates_seen.txt",
                 "news_candidates_ingested.txt",
                 "news_candidates_promoted.txt",
                 "primary_source_seen.txt",
                 "news_es_summary_*.json",
                 "news_event_study_*.csv"],
     "write_jobs": ["news-event-feeds", "news-event-study",
                    "news-event-rescore"],
     "consumers": ["dedup/ingest pipeline"]},
    {"id": "news-candidates-mirror", "engine": "jsonl",
     "host": "local", "path": "~/CascadeProjects/chaba-data/"
             "fdi-sector-impact/data/news_candidates.jsonl",
     "canonical": "mirror",
     "canonical_note": "read-only nightly mirror of the idc03 "
                       "canonical pool (card ops-shared-data-tier)",
     "write_jobs": [], "consumers": ["dispatch worktrees ($DATA_DIR)"]},

    # --- fdi catalog jsonl (canonical idc03 served checkout) ---
    {"id": "fdi-event-catalog", "engine": "jsonl", "host": "idc03",
     "path": "~/CascadeProjects/chaba-tony-dell/experiments/"
             "fdi-sector-impact/catalog/",
     "canonical": "canonical",
     "members": ["events_us.jsonl", "events_th.jsonl",
                 "news_events_us.jsonl", "news_events_th.jsonl",
                 "macro_events_th.jsonl"],
     "write_jobs": ["news-event-feeds", "news-event-study",
                    "news-event-rescore", "wp-news-*"],
     "consumers": ["event-study scripts", "board-api reports"]},
    {"id": "fdi-event-catalog-mirror", "engine": "jsonl",
     "host": "local", "path": "~/CascadeProjects/chaba-data/"
             "fdi-sector-impact/catalog/",
     "canonical": "mirror",
     "canonical_note": "read-only nightly mirror of the idc03 "
                       "canonical catalog",
     "write_jobs": [], "consumers": ["dispatch worktrees ($DATA_DIR)"]},

    # --- experiment panel stores ---
    {"id": "fdi-set-stocks", "engine": "csv-panel-dir", "host": "idc03",
     "path": "~/CascadeProjects/chaba-tony-dell/experiments/"
             "fdi-sector-impact/data/set_stocks/",
     "canonical": "canonical",
     "canonical_note": "87 SET constituent panels; canonical in the "
                       "idc03 served checkout, mirrored to $DATA_DIR",
     "members": ["<TICKER>.csv x87"],
     "write_jobs": ["set-stock-screen", "set-universe-sweep",
                    "set-factsheet-harvest"],
     "consumers": ["set-*-paper jobs", "set-microstructure-study"]},
    {"id": "fdi-set-margin", "engine": "csv", "host": "local",
     "path": "~/CascadeProjects/chaba/experiments/"
             "fdi-sector-impact/data/",
     "canonical": "canonical",
     "canonical_note": "written by thai-assets-lab (host=tony_dell) "
                       "into the exec checkout; NOT on idc03 served "
                       "checkout and NOT in the $DATA_DIR tier — "
                       "single-copy store",
     "members": ["set_margin_credit_monthly.csv",
                 "set_margin_pledged_monthly.csv"],
     "write_jobs": ["thai-assets-lab"],
     "consumers": ["margin credit studies"]},
    {"id": "gold-set-stocks", "engine": "csv-panel-dir",
     "host": "local",
     "path": "~/CascadeProjects/chaba/experiments/"
             "gold-thb-usd-causality/data/",
     "canonical": "canonical",
     "canonical_note": "gold-lab canonical = tony-dell exec checkout "
                       "(DATA_TIER card ops-shared-data-tier); "
                       "set50_factsheets ~1.1G doc-store not in tier",
     "members": ["set50_stocks*/", "set100_stocks*/",
                 "set_pit_stocks*/", "xau_usd/", "usd_thb/",
                 "mai.csv", "set-foreign-trade.csv",
                 "jump_hazard_*", "set_intraday/"],
     "write_jobs": ["gold-thb-usd-lab", "set-intraday-collect",
                    "set-universe-sweep"],
     "consumers": ["gold/set paper jobs", "causality studies",
                   "$DATA_DIR mirror"]},
    {"id": "gold-data-mirror", "engine": "csv-panel-dir",
     "host": "local", "path": "~/CascadeProjects/chaba-data/"
             "gold-thb-usd-causality/data/",
     "canonical": "mirror",
     "canonical_note": "read-only nightly mirror of the tony-dell "
                       "exec checkout data dir",
     "write_jobs": [], "consumers": ["dispatch worktrees ($DATA_DIR)"]},

    # --- Home Assistant recorder sqlite DBs (per-host dev instances) ---
    {"id": "ha-sqlite-devnest", "engine": "sqlite", "host": "local",
     "path": "~/.config/devnest-ha/home-assistant_v2.db",
     "canonical": "canonical",
     "members": ["states", "recorder_runs"],
     "write_jobs": ["devnest-ha instance"], "consumers": ["HA"]},
    {"id": "ha-sqlite-kk", "engine": "sqlite", "host": "local",
     "path": "~/.config/kk-ha/home-assistant_v2.db",
     "canonical": "canonical",
     "members": ["states", "recorder_runs"],
     "write_jobs": ["kk-ha instance"], "consumers": ["HA"]},
    {"id": "ha-sqlite-mn-dev", "engine": "sqlite", "host": "local",
     "path": "~/.config/mn-ha-dev/home-assistant_v2.db",
     "canonical": "canonical",
     "members": ["states", "recorder_runs"],
     "write_jobs": ["mn-ha-dev instance"], "consumers": ["HA"]},
    {"id": "ha-sqlite-idc03", "engine": "sqlite", "host": "idc03",
     "path": "~/.config",
     "canonical": "canonical",
     "members": ["home-assistant/home-assistant_v2.db",
                 "kk-ha/home-assistant_v2.db"],
     "write_jobs": ["idc03 HA instances"], "consumers": ["HA"]},
    {"id": "authelia-db", "engine": "sqlite", "host": "local",
     "path": "~/.config/authelia/db.sqlite3",
     "canonical": "canonical",
     "members": ["authelia tables"],
     "write_jobs": ["authelia.service"], "consumers": ["authelia"]},

    # --- declared-but-missing / unreachable (listed, not silent) ---
    {"id": "event-news-links", "engine": "jsonl", "host": "idc03",
     "path": "(searched: idc03 served+exec checkouts, tony-dell "
             "exec checkout, $DATA_DIR)",
     "canonical": None, "status": "missing",
     "note": "card spec listed event_news_links.jsonl — not found "
             "anywhere 2026-12-19; likely renamed or never created. "
             "Nearest live artifacts: fdi catalog news_events_*.jsonl "
             "and news_candidates.jsonl",
     "write_jobs": [], "consumers": []},
    {"id": "open-notebook-surreal", "engine": "surrealdb",
     "host": "idc01", "path": "open-notebook stack + surreal volume",
     "canonical": None, "status": "unreachable",
     "note": "RETIRED 2026-10 (card open-notebook-retention): units "
             "stopped+disabled, archived to "
             "~/open-notebook-retire-archive; host idc01 itself "
             "unreachable 2026-12-19 (ssh+tcp timeout)",
     "write_jobs": [], "consumers": []},
    {"id": "mddb-follower-idc01", "engine": "mddb",
     "host": "idc01", "path": "mddb follower :11123 (warm-DR)",
     "canonical": "replica",
     "canonical_note": "read replica of mddb-leader :11023",
     "status": "unreachable",
     "note": "idc01 tailnet unreachable 2026-12-19 — DR follower "
             "down with the host",
     "write_jobs": [], "consumers": ["DR reads"]},
    {"id": "weaviate", "engine": "weaviate", "host": "tony-dell",
     "path": "http://tony-dell.taila0626a.ts.net:8084",
     "canonical": None, "status": "unreachable",
     "note": "weaviate.service is .parked on tony-dell; mcp-weaviate "
             "fronts it but the store is down — vector search "
             "degraded to MDDB embeddings",
     "write_jobs": ["weaviate-index (parked)"], "consumers": []},
    {"id": "postgres-mcp-profile", "engine": "postgres",
     "host": "tony-dell", "path": "postgres MCP @ 127.0.0.1:5432 "
                                 "+ tailnet 100.68.142.13:5432",
     "canonical": None, "status": "ok",
     "note": "FIXED 2026-12-30 (lab-data-assets-db-ops): env "
             "DATABASE_URL host 'tony-dell' resolved to 127.0.1.1 in "
             "tony-dell's own /etc/hosts while the quadlet binds only "
             "127.0.0.1/100.68.142.13 — pg_connect ECONNREFUSED. "
             "postgres-mcp-{ro,}.env repointed: tony-dell -> 127.0.0.1, "
             "tony-omen/tony-macbook -> 100.68.142.13; verified via "
             "run-postgres-mcp.sh MCP handshake pg_connection_status "
             "connected=true on tony-dell + tony-omen",
     "write_jobs": [], "consumers": ["postgres MCP tools"]},
]

# ---------------------------------------------------------------------
# probes
# ---------------------------------------------------------------------

def http_get_json(url: str, timeout: int = 15):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        return {"_error": f"{type(e).__name__}: {e}"}


def probe_mddb_planes(no_probe: bool):
    out = []
    for p in MDDB_PLANES:
        db = {"id": p["id"], "engine": "mddb", "plane": p["plane"],
              "location": {"host": p["host"], "endpoint": p["url"]},
              "canonical_flag": ("canonical" if p["role"] == "leader"
                                 else "replica"),
              "canonical_of": (None if p["role"] == "leader"
                               else "mddb-cms"),
              "write_jobs": ["mddb writers per collection "
                             "(ada-voice, chaba scripts)"],
              "consumers": ["mddb MCP (:9000 fronts :11023)",
                            "ada-voice backend", "chaba scripts"],
              "notes": p["note"],
              "collections_or_tables": []}
        if p.get("retired"):
            db["status"] = "retired"
            db["notes"] += f" | retired {p['retired']}"
        elif not no_probe:
            stats = http_get_json(p["url"].rstrip("/") + "/stats")
            if "_error" in stats:
                db["status"] = "unreachable"
                db["notes"] += f" | probe failed: {stats['_error']}"
            else:
                db["status"] = "ok"
                db["database_size_bytes"] = stats.get("databaseSize")
                db["mode"] = stats.get("mode")
                db["stats_computed_at"] = stats.get("statsComputedAt")
                cols = []
                for c in stats.get("collections") or []:
                    cols.append({
                        "name": c.get("name"),
                        "approx_rows": c.get("documentCount"),
                        "last_write": None,
                        "schema_hint": "bbolt doc store; meta-indexed "
                                       f"({c.get('metaIndexCount')} idx)",
                    })
                cols.sort(key=lambda c: -(c.get("approx_rows") or 0))
                db["collections_or_tables"] = cols
                db["total_documents"] = stats.get("totalDocuments")
                db["notes"] += (" | per-collection last_write not "
                                "exposed by /v1/stats")
        else:
            db["status"] = "unprobed"
        out.append(db)
    return out


def _pg(sql: str):
    p = subprocess.run(
        ["podman", "exec", PG_CONTAINER, "psql", "-U", "chaba",
         "-d", "chaba", "-tA", "-c", sql],
        capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:300])
    return p.stdout


def probe_postgres(no_probe: bool):
    db = {"id": "chaba-postgres", "engine": "postgres",
          "location": {"host": "tony-dell",
                       "endpoint": f"podman:{PG_CONTAINER} "
                                   "127.0.0.1:5432 + 100.68.142.13:5432"},
          "canonical_flag": "canonical",
          "canonical_of": None,
          "write_jobs": ["yomi (messages/conversations via "
                         "scripts/yomi/db.mjs)", "mcp-health "
                         "check_health (health_checks)",
                         "market_cot refresh", "gpu-queue",
                         "gold forecast_emit/resolve "
                         "(forecast_predictions/resolutions)",
                         "alerts writers"],
          "consumers": ["postgres MCP (currently misconfigured — "
                        "see postgres-mcp-profile)", "yomi-api",
                        "gpu-queue", "forecast_report",
                        "db-freshness-watchdog"],
          "notes": "pgvector pg16 quadlet; single canonical "
                   "instance. databases: chaba (app store), trade "
                   "(backtest — all tables empty), postgres (system)",
          "collections_or_tables": []}
    if no_probe:
        db["status"] = "unprobed"
        return db
    try:
        _pg("SELECT 1")
    except Exception as e:  # noqa: BLE001
        db["status"] = "unreachable"
        db["notes"] += f" | probe failed: {e}"
        return db
    db["status"] = "ok"
    # databases
    try:
        dbs = [l for l in _pg(
            "SELECT datname FROM pg_database WHERE NOT datistemplate"
        ).splitlines() if l.strip()]
        db["schemas_or_databases"] = dbs
    except Exception:  # noqa: BLE001
        pass
    # tables with row estimates + column hints + last_write
    try:
        rows = _pg(
            "SELECT schemaname, relname, n_live_tup FROM "
            "pg_stat_user_tables ORDER BY n_live_tup DESC")
        tables = []
        for line in rows.splitlines():
            parts = line.split("|")
            if len(parts) < 3:
                continue
            sch, rel, n = parts[0], parts[1], int(parts[2] or 0)
            hint = ""
            try:
                cols = _pg(
                    "SELECT string_agg(column_name, ',' ORDER BY "
                    "ordinal_position) FROM information_schema.columns"
                    f" WHERE table_schema='{sch}' AND table_name='{rel}'")
                names = [c for c in cols.strip().split(",") if c]
                hint = ",".join(names[:8]) + (
                    f" (+{len(names)-8} more)" if len(names) > 8 else "")
            except Exception:  # noqa: BLE001
                pass
            last = None
            if n > 0:
                for ts_col in ("created_at", "timestamp", "ts",
                               "updated_at", "recorded_at",
                               "last_message_time", "report_date"):
                    try:
                        v = _pg(
                            f"SELECT max({ts_col})::text FROM "
                            f"{sch}.{rel}").strip()
                        if v and v != "":
                            last = v
                            break
                    except Exception:  # noqa: BLE001
                        continue
            tables.append({"schema": sch, "name": rel,
                           "approx_rows": n, "last_write": last,
                           "schema_hint": hint})
        db["collections_or_tables"] = tables
    except Exception as e:  # noqa: BLE001
        db["notes"] += f" | table listing failed: {e}"
    return db


# --- file/sqlite/jsonl probes -------------------------------------

def _local_path(p: str) -> Path:
    return Path(os.path.expanduser(p)).expanduser()


def probe_local(store):
    """-> dict of member -> {rows|size, mtime} for local store."""
    base = _local_path(store["path"])
    res = {"exists": base.exists(), "members": {}}
    if not base.exists():
        res["error"] = "path missing"
        return res
    members = store.get("members") or []
    if store["engine"] in ("jsonl", "text-state", "csv"):
        # directory of jsonl/state files or a single file path
        if base.is_file():
            members = [base.name]
            base = base.parent
        elif base.is_dir() and not members:
            members = sorted(
                p.name for p in base.iterdir()
                if p.suffix in (".jsonl", ".json", ".txt", ".csv",
                                ".jsonl.gz") and p.is_file())[:60]
        for m in members:
            f = base / m
            if "*" in m:
                for g in sorted(base.glob(m)):
                    res["members"][g.name] = _file_stat(g)
                continue
            if f.exists():
                res["members"][m] = _file_stat(f)
    elif store["engine"] == "sqlite":
        if base.is_file():
            res["members"][base.name] = _sqlite_tables(base)
        else:
            for g in sorted(base.glob("*.db")) + \
                    sorted(base.glob("*.sqlite*")):
                res["members"][g.name] = _sqlite_tables(g)
    elif store["engine"] == "csv-panel-dir":
        if base.is_dir():
            files = [p for p in base.rglob("*") if p.is_file()]
            res["members"]["file_count"] = len(files)
            res["members"]["total_bytes"] = sum(
                p.stat().st_size for p in files[:5000])
            newest = max((p.stat().st_mtime for p in files),
                         default=None)
            if newest:
                res["members"]["newest_mtime"] = dt.datetime.fromtimestamp(
                    newest).isoformat(timespec="seconds")
    return res


def _file_stat(f: Path):
    st = f.stat()
    rows = None
    if f.suffix == ".jsonl":
        try:
            with open(f, "rb") as fh:
                rows = sum(1 for _ in fh)
        except Exception:  # noqa: BLE001
            pass
    return {"bytes": st.st_size, "mtime": dt.datetime.fromtimestamp(
        st.st_mtime).isoformat(timespec="seconds"), "rows": rows}


def _sqlite_tables(path: Path):
    out = {"path": str(path), "exists": path.exists()}
    if not path.exists():
        return out
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        tabs = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%'")]
        counts = {}
        for t in tabs:
            if t.endswith(("_fts", "_fts_data", "_fts_idx",
                           "_fts_docsize", "_fts_config")) or \
                    t.startswith(("messages_fts",)):
                continue
            try:
                counts[t] = con.execute(
                    f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            except Exception:  # noqa: BLE001
                pass
        con.close()
        out["tables"] = counts
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:200]
    return out


REMOTE_PROBE = r'''
import json, os, sqlite3, sys, datetime
stores = json.loads(sys.argv[1])
out = {}
for s in stores:
    sid = s["id"]; eng = s["engine"]; base = os.path.expanduser(s["path"])
    rec = {"exists": os.path.exists(base), "members": {}}
    if not rec["exists"]:
        out[sid] = rec; continue
    members = s.get("members") or []
    if eng in ("jsonl", "text-state", "csv"):
        if os.path.isfile(base):
            members = [os.path.basename(base)]; base = os.path.dirname(base)
        elif os.path.isdir(base) and not members:
            members = sorted(
                x for x in os.listdir(base)
                if x.endswith((".jsonl", ".json", ".txt", ".csv"))
                and os.path.isfile(os.path.join(base, x)))[:60]
        for m in members:
            if "*" in m:
                import glob
                for g in sorted(glob.glob(os.path.join(base, m))):
                    st = os.stat(g)
                    rows = None
                    if g.endswith(".jsonl"):
                        with open(g, "rb") as fh:
                            rows = sum(1 for _ in fh)
                    rec["members"][os.path.basename(g)] = {
                        "bytes": st.st_size,
                        "mtime": datetime.datetime.fromtimestamp(
                            st.st_mtime).isoformat(timespec="seconds"),
                        "rows": rows}
                continue
            f = os.path.join(base, m)
            if os.path.exists(f):
                st = os.stat(f)
                rows = None
                if f.endswith(".jsonl"):
                    with open(f, "rb") as fh:
                        rows = sum(1 for _ in fh)
                rec["members"][m] = {"bytes": st.st_size, "rows": rows,
                    "mtime": datetime.datetime.fromtimestamp(
                        st.st_mtime).isoformat(timespec="seconds")}
    elif eng == "sqlite":
        if members:
            paths = [os.path.join(base, m) for m in members]
        elif os.path.isfile(base):
            paths = [base]
        elif os.path.isdir(base):
            paths = [os.path.join(base, x) for x in os.listdir(base)
                     if x.endswith((".db", ".sqlite", ".sqlite3"))]
        else:
            paths = []
        for p in paths:
            try:
                con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                tabs = [r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%'")]
                counts = {}
                for t in tabs:
                    if "fts" in t: continue
                    try:
                        counts[t] = con.execute(
                            f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                    except Exception: pass
                con.close()
                rel = os.path.relpath(p, base) \
                    if os.path.isdir(base) else os.path.basename(p)
                rec["members"][rel] = {
                    "bytes": os.stat(p).st_size, "tables": counts,
                    "mtime": datetime.datetime.fromtimestamp(
                        os.stat(p).st_mtime).isoformat(
                            timespec="seconds")}
            except Exception as e:
                rec["members"][os.path.basename(p)] = {
                    "error": str(e)[:200]}
    elif eng == "csv-panel-dir":
        if os.path.isdir(base):
            n = 0; size = 0; newest = 0
            for root, _, files in os.walk(base):
                for fn in files:
                    fp = os.path.join(root, fn)
                    try:
                        st = os.stat(fp); n += 1; size += st.st_size
                        newest = max(newest, st.st_mtime)
                    except OSError: pass
            rec["members"]["file_count"] = n
            rec["members"]["total_bytes"] = size
            if newest:
                rec["members"]["newest_mtime"] = \
                    datetime.datetime.fromtimestamp(newest).isoformat(
                        timespec="seconds")
    out[sid] = rec
print(json.dumps(out))
'''


def probe_remote(host: str, stores: list):
    """One ssh python3 call per host -> {store_id: probe_result}."""
    payload = json.dumps([
        {"id": s["id"], "engine": s["engine"], "path": s["path"],
         "members": s.get("members") or []} for s in stores])
    # base64 the payload to survive quoting
    import base64
    b64 = base64.b64encode(REMOTE_PROBE.encode()).decode()
    arg = base64.b64encode(payload.encode()).decode()
    cmd = (["ssh"] + SSH_OPTS + [host,
           f"echo {arg} | base64 -d > /tmp/.dbcat-arg.json && "
           f"echo {b64} | base64 -d > /tmp/.dbcat-probe.py && "
           f"python3 /tmp/.dbcat-probe.py \"$(cat /tmp/.dbcat-arg.json)\""
           f"; rm -f /tmp/.dbcat-arg.json /tmp/.dbcat-probe.py"])
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=120)
        if p.returncode != 0:
            return {"_error": f"ssh rc={p.returncode}: "
                              f"{p.stderr.strip()[:200]}"}
        return json.loads(p.stdout.strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        return {"_error": f"{type(e).__name__}: {e}"}


def build_file_dbs(no_probe: bool):
    dbs = []
    by_host = {}
    for s in FILE_STORES:
        if s.get("status") in ("missing", "unreachable", "ok"):
            dbs.append({
                "id": s["id"], "engine": s["engine"],
                "status": s["status"],
                "location": {"host": s["host"], "path": s["path"]},
                "canonical_flag": s.get("canonical"),
                "canonical_of": None,
                "collections_or_tables": [],
                "write_jobs": s.get("write_jobs") or [],
                "consumers": s.get("consumers") or [],
                "notes": s.get("canonical_note") or "" +
                         (" | " + s["note"] if s.get("note") else ""),
            })
            continue
        by_host.setdefault(s["host"], []).append(s)
    remote_results = {}
    if not no_probe:
        hosts = [h for h in by_host if h != "local"]
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(probe_remote, h, by_host[h]): h
                    for h in hosts}
            for f in futs:
                h = futs[f]
                try:
                    remote_results[h] = f.result()
                except Exception as e:  # noqa: BLE001
                    remote_results[h] = {"_error": str(e)}
    for host, stores in by_host.items():
        if host == "local":
            results = {s["id"]: probe_local(s) for s in stores}
        else:
            results = remote_results.get(host) or {}
            if "_error" in results:
                for s in stores:
                    results[s["id"]] = {"error": results["_error"]}
        for s in stores:
            r = results.get(s["id"]) or {}
            db = {
                "id": s["id"], "engine": s["engine"],
                "status": ("ok" if r.get("exists") else
                           ("unreachable" if "error" in r and
                            "ssh" in str(r.get("error")) else
                            "missing")),
                "location": {"host": host, "path": s["path"]},
                "canonical_flag": s.get("canonical"),
                "canonical_of": None,
                "collections_or_tables": _members_to_tables(r),
                "write_jobs": s.get("write_jobs") or [],
                "consumers": s.get("consumers") or [],
                "notes": s.get("canonical_note") or "",
            }
            if r.get("error") and db["status"] != "unreachable":
                db["notes"] += f" | probe: {r['error']}"
            dbs.append(db)
    return dbs


def _members_to_tables(r: dict):
    tables = []
    for name, m in (r.get("members") or {}).items():
        if isinstance(m, dict) and "tables" in m:
            # sqlite file -> one entry per table
            for t, cnt in (m.get("tables") or {}).items():
                tables.append({"name": f"{name}:{t}",
                               "approx_rows": cnt,
                               "last_write": m.get("mtime"),
                               "schema_hint": "sqlite table"})
            if not m.get("tables"):
                tables.append({"name": name, "approx_rows": None,
                               "last_write": m.get("mtime"),
                               "schema_hint": "sqlite (no user tables)"})
        elif isinstance(m, dict):
            tables.append({"name": name,
                           "approx_rows": m.get("rows"),
                           "last_write": m.get("mtime"),
                           "schema_hint": f"{m.get('bytes', 0)} bytes"})
        else:
            tables.append({"name": name, "approx_rows": m,
                           "last_write": None,
                           "schema_hint": "count/bytes"})
    return tables


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-probe", action="store_true")
    ap.add_argument("--out", default=str(OUT_YML))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    databases = []
    databases += probe_mddb_planes(args.no_probe)
    databases.append(probe_postgres(args.no_probe))
    databases += build_file_dbs(args.no_probe)

    n_ok = sum(1 for d in databases if d.get("status") == "ok")
    n_unreach = sum(1 for d in databases
                    if d.get("status") in ("unreachable", "missing"))
    n_canon = sum(1 for d in databases
                  if d.get("canonical_flag") == "canonical")
    n_coll = sum(len(d.get("collections_or_tables") or [])
                 for d in databases)

    doc = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(
            timespec="seconds"),
        "generator": "scripts/data-asset-catalog-db.py",
        "card": "lab-database-catalog",
        "summary": {
            "databases": len(databases),
            "reachable": n_ok,
            "unreachable_or_missing": n_unreach,
            "canonical": n_canon,
            "collections_or_tables": n_coll,
        },
        "conventions": {
            "canonical_flag": "canonical = the writer/truth copy; "
                              "replica/mirror = read copies; null = "
                              "single copy or unresolved",
            "last_write": "engine-native freshest-write timestamp; "
                          "null where the engine doesn't expose it "
                          "(mddb /v1/stats has no per-collection ts)",
            "approx_rows": "engine estimate (pg n_live_tup) or exact "
                           "count (sqlite COUNT(*), jsonl wc -l)",
        },
        "databases": databases,
    }

    text = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False,
                          width=110)
    if args.json:
        print(json.dumps(doc, indent=1))
    else:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        print(f"wrote {out} — {len(databases)} databases, "
              f"{n_coll} collections/tables, {n_ok} reachable, "
              f"{n_unreach} unreachable/missing")


if __name__ == "__main__":
    main()
