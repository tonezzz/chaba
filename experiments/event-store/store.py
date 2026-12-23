#!/usr/bin/env python3
"""Canonical event store — unified schema + dedupe + query
(card ops-event-research-framework, OPS-2705; design chat 2026-12-19).

Layout:
  experiments/event-store/
    events/<class>.jsonl   COMMITTED canonical shards — one file per
                           taxonomy class. Single-writer-per-class:
                           only that class's harvester/importer appends,
                           so shards never merge-conflict across classes.
    data/                  GITIGNORED auxiliary (raw pool snapshots,
                           harvest caches) — never committed.

Record schema (one JSON object per line):
  id              "ev-" + sha1(dedupe key)[:12] — stable, computed
  class           taxonomy class slug (docs/ssot/event-taxonomy.yml)
  subtype         optional finer grain (e.g. moc_trade_monthly,
                  new_category_launch, hot_conflict)
  ann_date        YYYY-MM-DD — when the event became publicly knowable.
                  NULL when the source only carries an effective date.
  effective_date  YYYY-MM-DD — when the event takes effect (ex-date,
                  effective review date, policy start). NULL if n/a.
                  PIT RULE: ann_date and effective_date are SEPARATE
                  fields, never conflated (learned: MOC print 25d
                  stale, NVDR latest-day-only). A study MUST pick its
                  anchor explicitly via pipeline config `anchor:`.
  entity          primary entity: ticker | basket | sector | country |
                  asset (e.g. XAUUSD). NULL allowed for class-level
                  events.
  entities        optional list — full entity set (baskets, tickers,
                  countries_exposed, affected_names...)
  direction       expected sign hint: bullish|bearish|neutral|
                  inbound|outbound|benefit-tag|n/a — free-ish, kept
                  verbatim from source
  source          provenance URL or feed name
  confidence      high|medium|low — curated catalog=high, PIT filing
                  rows=medium, raw pool=low
  card_ref        kanban card id or OPS ref that owns/produced it
  first_seen      YYYY-MM-DD the row entered the store
  market          th|us|global|multi (optional)
  title           optional headline/name
  meta            optional dict — source-specific extras preserved
                  verbatim (surprise, flags, baskets, severity...)

Dedupe key: (class, entity, ann_date or effective_date or "nodate",
source-hash) where source-hash = sha1(source or title)[:10]. Appends
skip existing ids; re-imports are idempotent.

Concurrency: harvesters are the ONLY writers and own one class each.
Studies are READ-mostly — use query()/iter_events(), never append.

Run:
  python3 experiments/event-store/store.py stats
  python3 experiments/event-store/store.py query --class macro_moc_trade
  python3 experiments/event-store/store.py append --json '{...}'
"""
import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
EVENTS = ROOT / "events"
DATA = ROOT / "data"

SCHEMA_FIELDS = ["id", "class", "subtype", "ann_date", "effective_date",
                 "entity", "entities", "direction", "source",
                 "confidence", "card_ref", "first_seen", "market",
                 "title", "meta"]
CONFIDENCE = {"high", "medium", "low"}


def _norm(v):
    return "" if v is None else str(v).strip()


def src_hash(rec):
    s = _norm(rec.get("source")) or _norm(rec.get("title")) or _norm(
        json.dumps(rec.get("meta") or {}, sort_keys=True))
    return hashlib.sha1(s.encode()).hexdigest()[:10]


def dedupe_date(rec):
    return (_norm(rec.get("ann_date")) or _norm(rec.get("effective_date"))
            or "nodate")


def event_id(rec):
    key = "|".join([_norm(rec.get("class")), _norm(rec.get("entity")),
                    dedupe_date(rec), src_hash(rec)])
    return "ev-" + hashlib.sha1(key.encode()).hexdigest()[:12]


def normalize(rec, *, today=None):
    """Fill defaults + compute id. Raises ValueError on bad rows."""
    out = {k: rec.get(k) for k in SCHEMA_FIELDS if k in rec}
    if not _norm(out.get("class")):
        raise ValueError("record missing 'class'")
    for d in ("ann_date", "effective_date"):
        v = _norm(out.get(d))
        if v:
            # validate YYYY-MM-DD shape
            date.fromisoformat(v)
            out[d] = v
        else:
            out[d] = None
    out["entities"] = out.get("entities") or []
    out["meta"] = out.get("meta") or {}
    out["confidence"] = out.get("confidence") or "medium"
    if out["confidence"] not in CONFIDENCE:
        raise ValueError(f"bad confidence {out['confidence']!r}")
    out["first_seen"] = _norm(out.get("first_seen")) or \
        (today or date.today().isoformat())
    if not _norm(out.get("id")):
        out["id"] = event_id(out)
    return out


def shard_path(cls):
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in cls)
    return EVENTS / f"{safe}.jsonl"


def _iter_file(path):
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue


def iter_events(*classes, include_data=False):
    """Yield normalized store records. classes empty = all shards."""
    paths = []
    if classes:
        paths = [shard_path(c) for c in classes]
    else:
        paths = sorted(EVENTS.glob("*.jsonl"))
    if include_data:
        paths += sorted(DATA.glob("*.jsonl"))
    for p in paths:
        for rec in _iter_file(p):
            yield rec


_ID_CACHE = {}


def existing_ids(cls):
    """Ids already in the class shard. Cached per process — shards are
    append-mostly so a stale read within one run is fine (append()
    adds to the cache as it writes)."""
    if cls not in _ID_CACHE:
        _ID_CACHE[cls] = {r.get("id") for r in _iter_file(shard_path(cls))
                          if r.get("id")}
    return _ID_CACHE[cls]


def append(rec, *, dry_run=False):
    """Append one record to its class shard, dedupe by id.
    Returns (record, appended_bool)."""
    rec = normalize(rec)
    ids = existing_ids(rec["class"])
    if rec["id"] in ids:
        return rec, False
    if not dry_run:
        EVENTS.mkdir(parents=True, exist_ok=True)
        with open(shard_path(rec["class"]), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        ids.add(rec["id"])
    return rec, True


def append_many(records, *, dry_run=False):
    added = skipped = 0
    for rec in records:
        try:
            _, did = append(rec, dry_run=dry_run)
        except ValueError as e:
            print(f"  ! skip bad record: {e}", file=sys.stderr)
            skipped += 1
            continue
        added += did
        skipped += (not did)
    return added, skipped


def query(*, cls=None, subtype=None, entity=None, since=None, until=None,
          market=None, text=None, include_data=False, limit=None):
    out = []
    for r in iter_events(*( [cls] if cls else [] ),
                         include_data=include_data):
        if cls and r.get("class") != cls:
            continue
        if subtype and r.get("subtype") != subtype:
            continue
        if entity and entity not in ([r.get("entity")] +
                                     list(r.get("entities") or [])):
            continue
        if market and r.get("market") not in (None, market):
            continue
        if since or until:
            d = dedupe_date(r)
            if since and d != "nodate" and d < since:
                continue
            if until and d != "nodate" and d > until:
                continue
        if text:
            blob = json.dumps(r, ensure_ascii=False).lower()
            if text.lower() not in blob:
                continue
        out.append(r)
        if limit and len(out) >= limit:
            break
    return out


def stats():
    rows = []
    for p in sorted(EVENTS.glob("*.jsonl")):
        n = 0
        dates = []
        srcs = set()
        for r in _iter_file(p):
            n += 1
            d = dedupe_date(r)
            if d != "nodate":
                dates.append(d)
            if r.get("source"):
                srcs.add(r["source"])
        rows.append({"class": p.stem, "n_events": n,
                     "first": min(dates) if dates else None,
                     "last": max(dates) if dates else None,
                     "n_sources": len(srcs)})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("stats", help="per-class counts")
    s = sub.add_parser("classes", help="list class shards")

    q = sub.add_parser("query", help="filter events -> jsonl stdout")
    q.add_argument("--class", dest="cls")
    q.add_argument("--subtype")
    q.add_argument("--entity")
    q.add_argument("--since")
    q.add_argument("--until")
    q.add_argument("--market")
    q.add_argument("--text")
    q.add_argument("--include-data", action="store_true")
    q.add_argument("--limit", type=int)

    a = sub.add_parser("append", help="append one record (--json)")
    a.add_argument("--json", required=True)
    a.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()
    if args.cmd == "stats":
        for r in stats():
            print(f"{r['class']:28s} n={r['n_events']:6d} "
                  f"{r['first'] or '-'}..{r['last'] or '-'} "
                  f"srcs={r['n_sources']}")
    elif args.cmd == "classes":
        for r in stats():
            print(r["class"])
    elif args.cmd == "query":
        for r in query(cls=args.cls, subtype=args.subtype,
                       entity=args.entity, since=args.since,
                       until=args.until, market=args.market,
                       text=args.text, include_data=args.include_data,
                       limit=args.limit):
            print(json.dumps(r, ensure_ascii=False))
    elif args.cmd == "append":
        rec, did = append(json.loads(args.json), dry_run=args.dry_run)
        print(f"{'added' if did else 'dup'} {rec['id']} "
              f"class={rec['class']} date={dedupe_date(rec)}")


if __name__ == "__main__":
    main()
