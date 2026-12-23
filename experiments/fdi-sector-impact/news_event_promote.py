#!/usr/bin/env python3
"""Review + promote CLI for news-event candidates (OPS-2607).

The candidate pool (data/news_candidates.jsonl, written by
news_event_feeds.py) is reviewed here or via board-api
GET /news-candidates; promotion appends a catalog/news_events_{mkt}.jsonl
row through news_event_store.promote() — the SAME code path the
board-api POST /news-event endpoint uses, so CLI and one-click API
promotes produce identical catalog rows.

Usage:
  python3 news_event_promote.py list [--market th|us] [--state STATE]
          [--since YYYY-MM-DD] [--limit N] [--json]
  python3 news_event_promote.py show <cid>
  python3 news_event_promote.py promote <cid> [--market M]
          [--direction bullish|bearish|neutral] [--baskets A,B]
          [--date YYYY-MM-DD] [--event-type T] [--note TEXT]
          [--headline TEXT] [--source URL] [--sector-tags a,b]
          [--dir-map '{"GLD":"bearish"}'] [--dry-run]
  python3 news_event_promote.py dismiss <cid>

STATE: unreviewed (default) | promoted | dismissed | all
Direction defaults to 'neutral' (placeholder — sign_hit won't score);
baskets default to the candidate's ticker_hint. Both are meant to be
human-confirmed at promote time — pass them explicitly for scored events.

After promoting, rerun the study for CARs:
  .venv/bin/python news_event_study.py <market>
(or let the news-event-study timer do it on its next run).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_event_store as nes


def _csv(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _kv(s):
    return json.loads(s) if s else {}


def cmd_list(args):
    st = args[args.index("--state") + 1] if "--state" in args else \
        "unreviewed"
    market = args[args.index("--market") + 1] if "--market" in args \
        else ""
    since = args[args.index("--since") + 1] if "--since" in args else ""
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args \
        else 50
    view = nes.candidates_view(market=market, state=st, since=since,
                               limit=limit)
    if "--json" in args:
        print(json.dumps(view, ensure_ascii=False, indent=1))
        return
    print(f"{view['total']} candidates (state={st}"
          + (f", market={market}" if market else "") + ")")
    for c in view["candidates"]:
        hint = ",".join(c["ticker_hint"] or c["tags_hint"])
        print(f"  {c['cid']} [{c['market']}/{c['feed']}] {c['date']} "
              f"{c['title'][:80]}" + (f"  <{hint}>" if hint else ""))


def cmd_show(cid):
    rec = nes.find_candidate(cid)
    if rec is None:
        sys.exit(f"unknown cid {cid}")
    rec["cid"] = nes.cid_of(rec)
    rec["state"] = nes.state_map().get(rec["cid"], "unreviewed")
    print(json.dumps(rec, ensure_ascii=False, indent=1))


def _opt(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def cmd_promote(cid, args):
    kw = {}
    for flag, key, cast in (
            ("--market", "market", str),
            ("--direction", "direction", str),
            ("--date", "date", str),
            ("--event-type", "event_type", str),
            ("--note", "note", str),
            ("--headline", "headline", str),
            ("--source", "source", str)):
        v = _opt(args, flag)
        if v is not None:
            kw[key] = v
    if "--baskets" in args:
        kw["baskets"] = _csv(_opt(args, "--baskets"))
    if "--sector-tags" in args:
        kw["sector_tags"] = _csv(_opt(args, "--sector-tags"))
    if "--dir-map" in args:
        kw["dir_map"] = _kv(_opt(args, "--dir-map"))
    if "--dry-run" in args:
        rec = nes.find_candidate(cid)
        if rec is None:
            sys.exit(f"unknown cid {cid}")
        row = nes.build_catalog_row(
            rec, market=kw.pop("market", "") or rec.get("market", ""),
            **kw)
        print(json.dumps(row, ensure_ascii=False, indent=1))
        print("(dry-run — nothing written)")
        return
    row, path = nes.promote(cid, **kw)
    print(f"promoted {cid} -> {row['id']}")
    print(f"  appended {path}")
    print(f"  date={row['date']} direction={row['direction']} "
          f"baskets={row['baskets']} tags={row['sector_tags']}")
    print("next: .venv/bin/python news_event_study.py "
          f"{row['id'].split('-')[0]}  (or wait for the "
          "news-event-study timer)")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = args[0], args[1:]
    if cmd == "list":
        cmd_list(rest)
    elif cmd == "show" and rest:
        cmd_show(rest[0])
    elif cmd == "promote" and rest:
        cmd_promote(rest[0], rest[1:])
    elif cmd == "dismiss" and rest:
        nes.dismiss(rest[0])
        print(f"dismissed {rest[0]}")
    else:
        sys.exit(f"bad args — try: {__doc__.splitlines()[6]}")


if __name__ == "__main__":
    main()
