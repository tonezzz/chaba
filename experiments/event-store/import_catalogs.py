#!/usr/bin/env python3
"""One-shot migration: existing per-study catalogs -> canonical
event store (card ops-event-research-framework, OPS-2705).

Reads the committed per-study catalog files + corporate-actions +
the (gitignored) news pool, maps each to the unified store schema,
and appends to experiments/event-store/events/<class>.jsonl via
store.append() — dedupe-keyed, so re-runs are idempotent and the
per-study files are NEVER modified or broken.

PIT mapping rules applied:
  - announcement-style sources (date = press/filing/news date)
      -> ann_date=date, effective_date=null
  - corporate-actions-v1.jsonl carries ONLY xdate (ex-date)
      -> ann_date=null, effective_date=xdate, confidence=medium,
         meta.date_note explains the announcement-vs-ex gap.

Pool import (--include-pool) writes the unreviewed candidate pool
to experiments/event-store/data/news_pool.jsonl (GITIGNORED — it is
harvest staging, ~10k rows, not curated events).

Run:
  python3 experiments/event-store/import_catalogs.py [--dry-run]
  python3 experiments/event-store/import_catalogs.py --include-pool
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
import store  # noqa: E402

FDI = REPO / "experiments" / "fdi-sector-impact"
CAT = FDI / "catalog"
TODAY = "2026-12-19"


def _j(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def map_fdi(e, market):
    return {
        "class": "fdi_project_announcement",
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": e.get("target_sector"),
        "entities": list(e.get("sector_tags") or []),
        "direction": e.get("direction"),
        "source": e.get("source"),
        "confidence": "high",
        "card_ref": "OPS-2460",
        "first_seen": TODAY,
        "market": market,
        "title": f"{e.get('investor','?')} -> {e.get('target_country','?')} "
                 f"{e.get('target_sector','?')} ({e.get('lifecycle','?')})",
        "meta": {k: e.get(k) for k in
                 ("project_type", "investor", "investor_home_country",
                  "target_country", "value", "value_ccy", "value_thb",
                  "jobs_projected", "location", "lifecycle",
                  "first_of_kind", "chain_position", "sector_tags",
                  "note") if k in e},
    }


def map_macro(e):
    return {
        "class": "macro_moc_trade",
        "subtype": e.get("event_class"),
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": "TH",
        "entities": list(e.get("baskets") or []),
        "direction": e.get("direction"),
        "source": e.get("source"),
        "confidence": "high",
        "card_ref": "OPS-2642",
        "first_seen": TODAY,
        "market": "th",
        "title": e.get("headline"),
        "meta": {k: e.get(k) for k in
                 ("event_class", "kind", "approx", "data_month",
                  "actual", "consensus", "surprise", "flags",
                  "baskets", "note") if k in e},
    }


def map_news(e, market):
    baskets = list(e.get("baskets") or [])
    entity = baskets[0] if baskets else "TH" if market == "th" else "US"
    return {
        "class": "news_event",
        "subtype": e.get("event_type"),
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": entity,
        "entities": baskets + [t for t in (e.get("sector_tags") or [])
                               if t not in baskets],
        "direction": e.get("direction"),
        "source": e.get("source"),
        "confidence": "high",
        "card_ref": "OPS-2596",
        "first_seen": TODAY,
        "market": market,
        "title": e.get("headline"),
        "meta": {k: e.get(k) for k in
                 ("event_type", "dir_map", "sector_tags", "baskets",
                  "promoted_from", "note") if k in e},
    }


def map_tech(e):
    affected = [a.get("ticker") for a in (e.get("affected_companies") or [])
                if isinstance(a, dict) and a.get("ticker")]
    return {
        "class": "tech_shock",
        "subtype": e.get("class"),
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": e.get("announcer_ticker") or e.get("company"),
        "entities": affected + list(e.get("affected_sectors") or []),
        "direction": None,
        "source": e.get("source"),
        "confidence": "high",
        "card_ref": "OPS-2490",
        "first_seen": TODAY,
        "market": "us",
        "title": f"{e.get('company','?')}: {e.get('product','?')}",
        "meta": {k: e.get(k) for k in
                 ("company", "product", "tech_type", "class",
                  "first_of_kind", "affected_companies",
                  "affected_sectors", "note") if k in e},
    }


def map_geo(e):
    geo = e.get("geography") or {}
    country = geo.get("country")
    entity = country[0] if isinstance(country, list) and country \
        else country or geo.get("region")
    return {
        "class": "geopolitical_risk",
        "subtype": e.get("type"),
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": entity,
        "entities": list(e.get("countries_exposed") or []) +
                    list(e.get("sectors") or []),
        "direction": None,
        "source": e.get("source_url"),
        "confidence": "high",
        "card_ref": "OPS-2667",
        "first_seen": TODAY,
        "market": "global",
        "title": e.get("title"),
        "meta": {k: e.get(k) for k in
                 ("type", "severity", "geography", "sectors",
                  "countries_exposed", "catalog_id", "note") if k in e},
    }


def map_health(e):
    return {
        "class": "health_event",
        "subtype": e.get("subtype") or e.get("type"),
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": e.get("geography"),
        "entities": list(e.get("affected_names") or []) +
                    list(e.get("affected_sectors") or []),
        "direction": None,
        "source": (e.get("source") or "").split(";")[0].strip(),
        "confidence": "high",
        "card_ref": "OPS-2608",
        "first_seen": TODAY,
        "market": "th",
        "title": f"{e.get('type','?')}/{e.get('subtype','?')} "
                 f"{e.get('geography','?')}",
        "meta": {k: e.get(k) for k in
                 ("type", "subtype", "severity", "geography",
                  "affected_sectors", "affected_names", "cases_approx",
                  "note") if k in e},
    }


def map_protest(e):
    return {
        "class": "political_protest",
        "subtype": e.get("type"),
        "ann_date": e.get("date"),
        "effective_date": None,
        "entity": "TH",
        "entities": list(e.get("sectors") or []),
        "direction": None,
        "source": e.get("source_url"),
        "confidence": "high",
        "card_ref": None,
        "first_seen": TODAY,
        "market": "th",
        "title": e.get("title"),
        "meta": {k: e.get(k) for k in
                 ("type", "severity", "sectors", "catalog_id", "note")
                 if k in e},
    }


def map_political_csv(row):
    return {
        "class": "political_event",
        "subtype": row.get("type"),
        "ann_date": row.get("date"),
        "effective_date": None,
        "entity": "TH",
        "entities": [],
        "direction": row.get("benefit"),
        "source": "experiments/political-alignment/catalog/"
                  "political-events.csv",
        "confidence": "high",
        "card_ref": "OPS-2704",
        "first_seen": TODAY,
        "market": "th",
        "title": row.get("label"),
        "meta": {k: row.get(k) for k in
                 ("id", "label", "type", "benefit", "confidence",
                  "note") if k in row},
    }


CA_CLASS = {"cash_dividend": "dividend_declaration",
            "stock_dividend": "dividend_declaration",
            "rights_issue": "rights_issue",
            "warrant": "rights_issue",
            "subsidiary_rights": "rights_issue",
            "meeting": "shareholder_meeting"}


def map_corp_action(e):
    cls = CA_CLASS.get(e.get("kind"))
    if not cls:
        return None
    return {
        "class": cls,
        "subtype": e.get("kind"),
        "ann_date": None,           # PIT: only xdate known
        "effective_date": e.get("xdate"),
        "entity": e.get("ticker"),
        "entities": [e["ticker"]] if e.get("ticker") else [],
        "direction": None,
        "source": e.get("endpoint") or e.get("source"),
        "confidence": "medium",
        "card_ref": "OPS-2609",
        "first_seen": TODAY,
        "market": "th",
        "title": f"{e.get('ticker')} {e.get('kind')} "
                 f"{e.get('xdate')}",
        "meta": {k: e.get(k) for k in
                 ("kind", "ca_type", "record_date", "payment_date",
                  "dividend_thb", "dividend_type", "share_mult",
                  "rights_new_per_old", "price", "benefit_type",
                  "rights_for", "subsidiary_company", "currency",
                  "remark", "source", "endpoint") if k in e} | {
            "date_note": "xdate=ex/effective date only; declaration "
                         "precedes it — pre-xdate drift windows are "
                         "contaminated (PIT rule)"},
    }


def map_pool(rec):
    """Unreviewed harvest candidate -> news_pool data shard (gitignored).
    id is cid-derived for stable dedupe vs the pool itself."""
    import hashlib
    cid = rec.get("cid") or hashlib.sha1(
        f"{rec.get('market','')}|{rec.get('title','')}"
        .encode()).hexdigest()[:12]
    date = (rec.get("pub") or "")[:10] or (rec.get("fetched_at") or "")[:10]
    tick = rec.get("ticker_hint") or []
    return {
        "id": "pool-" + str(cid),
        "class": "news_pool",
        "subtype": rec.get("feed"),
        "ann_date": date or None,
        "effective_date": None,
        "entity": tick[0] if tick else rec.get("feed"),
        "entities": list(tick),
        "direction": None,
        "source": rec.get("url") or rec.get("source"),
        "confidence": "low",
        "card_ref": "OPS-2607",
        "first_seen": TODAY,
        "market": rec.get("market"),
        "title": rec.get("title"),
        "meta": {k: rec.get(k) for k in
                 ("cid", "feed", "tags_hint", "ticker_hint", "pub",
                  "fetched_at", "state") if k in rec},
    }


# (label, path-or-callable, record iterator, mapper)
JOBS = [
    ("fdi_th", CAT / "events_th.jsonl", _j, lambda e: map_fdi(e, "TH")),
    ("fdi_us", CAT / "events_us.jsonl", _j, lambda e: map_fdi(e, "US")),
    ("macro_th", CAT / "macro_events_th.jsonl", _j, map_macro),
    ("news_th", CAT / "news_events_th.jsonl", _j,
     lambda e: map_news(e, "th")),
    ("news_us", CAT / "news_events_us.jsonl", _j,
     lambda e: map_news(e, "us")),
    ("tech_shock", REPO / "experiments" / "tech-shock-events" / "catalog"
     / "events.jsonl", _j, map_tech),
    ("geopolitical", REPO / "experiments" / "geopolitical-risk-events"
     / "catalog" / "events.jsonl", _j, map_geo),
    ("health", REPO / "experiments" / "health-events" / "catalog"
     / "events.jsonl", _j, map_health),
    ("protest", REPO / "experiments" / "thai-protest-events" / "catalog"
     / "events.jsonl", _j, map_protest),
    ("political_csv", REPO / "experiments" / "political-alignment"
     / "catalog" / "political-events.csv",
     lambda p: list(csv.DictReader(open(p, encoding="utf-8"))),
     map_political_csv),
    ("corp_actions", REPO / "experiments" / "trading-strategy-eval"
     / "corporate-actions-v1.jsonl", _j, map_corp_action),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--include-pool", action="store_true",
                    help="also snapshot the unreviewed news pool into "
                         "data/news_pool.jsonl (gitignored)")
    ap.add_argument("--pool", default=None,
                    help="path to news_candidates.jsonl "
                         "(default: $DATA_DIR/fdi-sector-impact/data/"
                         "news_candidates.jsonl)")
    args = ap.parse_args()

    total_add = total_skip = 0
    for label, path, loader, mapper in JOBS:
        if not path.exists():
            print(f"{label:14s} MISSING {path}")
            continue
        added = skipped = mapped = 0
        for raw in loader(path):
            rec = mapper(raw)
            if rec is None:
                skipped += 1
                continue
            mapped += 1
            try:
                _, did = store.append(rec, dry_run=args.dry_run)
            except ValueError as e:
                print(f"  ! {label}: {e}")
                skipped += 1
                continue
            added += did
            skipped += (not did)
        total_add += added
        total_skip += skipped
        print(f"{label:14s} mapped={mapped:5d} added={added:5d} "
              f"dup/bad={skipped}")

    if args.include_pool:
        import os
        pool = Path(args.pool) if args.pool else Path(os.environ.get(
            "DATA_DIR", str(Path.home() / "CascadeProjects/chaba-data"))) \
            / "fdi-sector-impact" / "data" / "news_candidates.jsonl"
        if not pool.exists():
            print(f"pool           MISSING {pool}")
        else:
            store.DATA.mkdir(parents=True, exist_ok=True)
            out = store.DATA / "news_pool.jsonl"
            seen = set()
            if out.exists():
                seen = {json.loads(l).get("id")
                        for l in open(out) if l.strip()}
            n_in = n_add = n_bad = 0
            mode = "a" if out.exists() else "w"
            with open(out, mode, encoding="utf-8") as f:
                for line in open(pool, encoding="utf-8"):
                    line = line.strip()
                    if not line:
                        continue
                    n_in += 1
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        n_bad += 1
                        continue
                    m = map_pool(rec)
                    if m["id"] in seen:
                        continue
                    seen.add(m["id"])
                    n_add += 1
                    if not args.dry_run:
                        f.write(json.dumps(m, ensure_ascii=False) + "\n")
            print(f"{'pool':14s} in={n_in} added={n_add} bad={n_bad} "
                  f"-> {out}")
            total_add += n_add

    print(f"TOTAL added={total_add} skipped/dup={total_skip}"
          + (" (dry-run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
