#!/usr/bin/env python3
"""contract_store.py — contract_events catalog store (SQLite + JSONL export).

Card contract-intelligence-pipeline-governmen-b10102 (OPS-2449).
Tony directive 2026-12-14: systematically catalog government bids,
contract awards, and material disclosures; match them to the names he
watches; aggregate sector-level contract activity for the
industry-linkage thesis (OPS-2446/2447).

Storage:
  <CONTRACT_INTEL_HOME>/contract_events.db   SQLite (WAL), canonical
  <CONTRACT_INTEL_HOME>/contract_events.jsonl flat export (regenerated
      by export_jsonl(); convenience for grep/jq and downstream cards
      like the FDI-project card which consumes this catalog)

CONTRACT_INTEL_HOME defaults to <repo>/data/contract-intel/ (gitignored
runtime data — the catalog is host state, not source). Override with
the env var for tests.

Event schema (one row per contract-relevant announcement):
  event_id        sha1(dedupe_key)[:16] — stable row id
  dedupe_key      sha1(date|type|issuer|value_thb|source_url) per spec —
                  idempotent upsert key
  event_date      ISO date the event was announced/effective
  type            bid_notice | award | material_disclosure |
                  program_announcement | news_context
  issuer          company symbol (.BK) or agency/organization name
  agency          issuing agency for gov events (often == issuer)
  sector_tags     JSON list of taxonomy tags (construction, property,
                  industrial, energy, transport, healthcare, it,
                  finance, consumer, materials, agri, other)
  value_thb       contract/project value in THB (float, NULL if unknown)
  bidders         JSON list of bidder names (award detail when known)
  winner          winning contractor name (award events)
  related_symbols JSON list of .BK symbols this event touches
  headline        short title/announcement text
  project_type    free-form project class (building, road, factory,
                  hospital, mall, ...) — feeds the FDI card's
                  project_types extension
  stage           procurement stage when known (tor|invite|award|news)
  lifecycle       announced|approved|under_construction|commissioned|
                  cancelled — FDI-card compatible, NULL for pure bids
  source          collector id (govradar|set_news|rss_*)
  source_name     human label (e.g. "GovRadar/e-GP", "SET news",
                  "The Standard RSS")
  source_url      canonical URL of the announcement
  raw_ref         source-native id (gov-radar project id, SET news id,
                  RSS guid/link)
  raw_json        full raw payload for audit/re-parse
  first_seen      ISO ts first collected
  last_seen       ISO ts last upserted

Usage:
  python3 contract_store.py init
  python3 contract_store.py stats
  python3 contract_store.py export [path]
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOME = Path(os.environ.get(
    "CONTRACT_INTEL_HOME",
    str(ROOT / "data" / "contract-intel"))).expanduser()
DB_PATH = HOME / "contract_events.db"
JSONL_PATH = HOME / "contract_events.jsonl"

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id        TEXT PRIMARY KEY,
    dedupe_key      TEXT NOT NULL UNIQUE,
    event_date      TEXT,
    type            TEXT NOT NULL,
    issuer          TEXT,
    agency          TEXT,
    sector_tags     TEXT NOT NULL DEFAULT '[]',
    value_thb       REAL,
    bidders         TEXT NOT NULL DEFAULT '[]',
    winner          TEXT,
    related_symbols TEXT NOT NULL DEFAULT '[]',
    headline        TEXT,
    project_type    TEXT,
    stage           TEXT,
    lifecycle       TEXT,
    source          TEXT NOT NULL,
    source_name     TEXT,
    source_url      TEXT,
    raw_ref         TEXT,
    raw_json        TEXT,
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(type);
CREATE INDEX IF NOT EXISTS idx_events_source ON events(source);
"""

EVENT_TYPES = {"bid_notice", "award", "material_disclosure",
               "program_announcement", "news_context"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dedupe_key(ev: dict) -> str:
    """Spec key: (date, type, issuer, value, source_url)."""
    parts = [
        str(ev.get("event_date") or ""),
        str(ev.get("type") or ""),
        str(ev.get("issuer") or "").strip().lower(),
        "" if ev.get("value_thb") is None else f"{float(ev['value_thb']):.0f}",
        str(ev.get("source_url") or "").strip().lower(),
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def event_id(key: str) -> str:
    return key[:16]


def connect() -> sqlite3.Connection:
    HOME.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(SCHEMA)
    return conn


def _j(v) -> str:
    return json.dumps(v if v is not None else [], ensure_ascii=False)


def _jl(s: str):
    try:
        v = json.loads(s or "[]")
        return v if isinstance(v, list) else []
    except Exception:
        return []


def upsert(conn: sqlite3.Connection, ev: dict) -> str:
    """Insert or merge one event. Returns 'new'|'merged'.

    Merge policy: scalar fields are filled when the existing row is
    empty and the incoming value is non-empty (winner/bidders/headline
    enrich over time); JSON list fields union; value_thb keeps the
    max-known non-null; last_seen always bumps.
    """
    if ev.get("type") not in EVENT_TYPES:
        raise ValueError(f"bad event type {ev.get('type')!r}")
    key = dedupe_key(ev)
    eid = event_id(key)
    ts = now_iso()
    row = {
        "event_id": eid,
        "dedupe_key": key,
        "event_date": ev.get("event_date"),
        "type": ev.get("type"),
        "issuer": ev.get("issuer"),
        "agency": ev.get("agency"),
        "sector_tags": _j(ev.get("sector_tags") or []),
        "value_thb": ev.get("value_thb"),
        "bidders": _j(ev.get("bidders") or []),
        "winner": ev.get("winner"),
        "related_symbols": _j(ev.get("related_symbols") or []),
        "headline": ev.get("headline"),
        "project_type": ev.get("project_type"),
        "stage": ev.get("stage"),
        "lifecycle": ev.get("lifecycle"),
        "source": ev.get("source"),
        "source_name": ev.get("source_name"),
        "source_url": ev.get("source_url"),
        "raw_ref": ev.get("raw_ref"),
        "raw_json": json.dumps(ev.get("raw") or {}, ensure_ascii=False),
        "first_seen": ts,
        "last_seen": ts,
    }
    cur = conn.execute(
        "SELECT * FROM events WHERE dedupe_key=?", (key,))
    old = cur.fetchone()
    if old is None:
        cols = ",".join(row)
        conn.execute(
            f"INSERT INTO events ({cols}) VALUES ({','.join('?' * len(row))})",
            tuple(row.values()))
        conn.commit()
        return "new"
    # merge into existing
    names = [d[0] for d in cur.description]
    old_d = dict(zip(names, old))
    merged = dict(old_d)
    merged["last_seen"] = ts
    for f in ("event_date", "issuer", "agency", "headline", "project_type",
              "stage", "lifecycle", "source_name", "source_url",
              "raw_ref"):
        if not merged.get(f) and row.get(f):
            merged[f] = row[f]
    for f in ("winner",):
        if not merged.get(f) and row.get(f):
            merged[f] = row[f]
        elif row.get(f):
            merged[f] = row[f]  # latest award info wins
    for f in ("sector_tags", "bidders", "related_symbols"):
        a, b = _jl(merged.get(f)), _jl(row.get(f))
        merged[f] = _j(list(dict.fromkeys(a + b)))
    va, vb = merged.get("value_thb"), row.get("value_thb")
    if vb is not None and (va is None or vb > va):
        merged["value_thb"] = vb
    conn.execute(
        "UPDATE events SET " + ",".join(f"{k}=?" for k in merged)
        + " WHERE dedupe_key=?",
        tuple(merged.values()) + (key,))
    conn.commit()
    return "merged"


def iter_events(conn: sqlite3.Connection, since: str | None = None,
                types: set | None = None):
    q = "SELECT * FROM events"
    cond, args = [], []
    if since:
        cond.append("event_date >= ?")
        args.append(since)
    if types:
        cond.append("type IN (%s)" % ",".join("?" * len(types)))
        args.extend(sorted(types))
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY event_date DESC, value_thb DESC"
    cur = conn.execute(q, args)
    names = [d[0] for d in cur.description]
    for r in cur.fetchall():
        d = dict(zip(names, r))
        for f in ("sector_tags", "bidders", "related_symbols"):
            d[f] = _jl(d.get(f))
        try:
            d["raw"] = json.loads(d.get("raw_json") or "{}")
        except Exception:
            d["raw"] = {}
        yield d


def export_jsonl(path: Path | str | None = None) -> int:
    path = Path(path) if path else JSONL_PATH
    conn = connect()
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for ev in iter_events(conn):
            ev.pop("raw_json", None)
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
            n += 1
    conn.close()
    return n


def stats(conn: sqlite3.Connection) -> dict:
    out = {"total": 0, "by_type": {}, "by_source": {},
           "first_date": None, "last_date": None,
           "total_value_thb": 0.0}
    for r in conn.execute(
            "SELECT type, COUNT(*), COALESCE(SUM(value_thb),0) "
            "FROM events GROUP BY type"):
        out["by_type"][r[0]] = {"n": r[1], "value_thb": r[2]}
        out["total"] += r[1]
        out["total_value_thb"] += r[2] or 0
    for r in conn.execute(
            "SELECT source, COUNT(*) FROM events GROUP BY source"):
        out["by_source"][r[0]] = r[1]
    r = conn.execute(
        "SELECT MIN(event_date), MAX(event_date) FROM events").fetchone()
    out["first_date"], out["last_date"] = r
    return out


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    conn = connect()
    if cmd == "init":
        print(f"initialized {DB_PATH}")
    elif cmd == "stats":
        print(json.dumps(stats(conn), indent=1, ensure_ascii=False))
    elif cmd == "export":
        p = sys.argv[2] if len(sys.argv) > 2 else None
        print(f"exported {export_jsonl(p)} events -> {p or JSONL_PATH}")
    else:
        sys.exit(f"unknown cmd {cmd}")
    conn.close()


if __name__ == "__main__":
    main()
