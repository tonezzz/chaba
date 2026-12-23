#!/usr/bin/env python3
"""Consolidate Wayback SET company-page harvest into VI research panels.

Reads data/set50_factsheets/snaps/<T>/<lang>__<page>__<ts>.json written by
live/fetch_set_factsheets_wayback.py and emits:

  data/set50_factsheets/valuation_panel.jsonl
      one row per (ticker, asOfDate): point-in-time valuation from
      factsheet highlightData — PE/PB/divYield/mcap/EV/EBITDA/turnover.
      Deduped: same asOfDate keeps latest snapshot_ts.

  data/set50_factsheets/fundamentals_panel.jsonl
      one row per (ticker, stmt, period_end): account-level financial
      statements from financial-statement/latest/* captures. Each capture
      carries the latest filed period AS OF crawl date; assembling captures
      across time rebuilds the filing timeline. Deduped by period_end —
      later snapshot wins (restatements/audit upgrades).

  data/set50_factsheets/timeline/<T>.json
      per-company bundle: valuation rows, fundamentals rows, latest
      profile/company-profile/major-shareholders payloads.

Run on tony-dell (or anywhere with the harvest):
  python3 consolidate_set_factsheets.py [--tickers AOT,PTT]
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SNAPS = ROOT / "data" / "set50_factsheets" / "snaps"
OUT = ROOT / "data" / "set50_factsheets"
TIMELINE = OUT / "timeline"

VAL_FIELDS = ("asOfDate", "symbol", "price", "peRatio", "pbRatio",
              "dividendYield", "paidupCapital", "marketCap", "ev",
              "ebitda", "evToEbitdaRatio", "ytdTurnoverRatio",
              "ytdAverageValue", "yearHighPrice", "yearHighDate",
              "yearLowPrice", "yearLowDate")
STMTS = ("balanceSheet", "incomeStatement", "cashFlow")
STATIC_PAGES = ("company-profile/", "major-shareholders")


def load_snaps(tickers=None):
    for f in sorted(SNAPS.glob("*/*.json")):
        try:
            rec = json.loads(f.read_text())
        except Exception:  # noqa: BLE001
            continue
        if rec.get("status") != "ok":
            continue
        t = rec.get("ticker")
        if tickers and t not in tickers:
            continue
        yield rec


def accounts_of(stmt):
    """Flatten accounts list -> {code: {name, amount, level, format}}."""
    out = {}
    for a in stmt.get("accounts") or []:
        code = a.get("accountCode")
        if code:
            out[code] = {
                "name": a.get("accountName"),
                "amount": a.get("amount"),
                "adjusted": a.get("adjusted"),
                "level": a.get("level"),
                "divider": a.get("divider"),
                "format": a.get("format"),
            }
    return out


def consolidate(tickers=None):
    # valuation: (ticker, asOfDate) -> best row
    val = {}
    # fundamentals: (ticker, stmt, endDate) -> best row
    fun = {}
    # static pages: (ticker, page) -> latest non-empty quote.stock snapshot
    static = {}
    timelines = defaultdict(lambda: {"valuation": [], "fundamentals": [],
                                     "static": {}})

    for rec in load_snaps(tickers):
        t, page = rec["ticker"], rec["page"]
        ts = rec["snapshot_ts"]
        q = rec.get("quote") or {}

        if page == "factsheet":
            hd = ((q.get("factsheet") or {}).get("highlightData")) or {}
            asof = hd.get("asOfDate")
            if not asof:
                continue
            row = {"ticker": t, "lang": rec["lang"],
                   "snapshot_ts": ts, "page": page}
            for k in VAL_FIELDS:
                row[k] = hd.get(k)
            prof = ((q.get("factsheet") or {}).get("profile")) or {}
            if prof:
                row["profile"] = prof
            key = (t, asof)
            if key not in val or ts > val[key]["snapshot_ts"]:
                val[key] = row
            timelines[t]["valuation"].append(row)

        elif page.startswith("financial-statement/"):
            fin = q.get("financial") or {}
            if not isinstance(fin, dict):
                continue
            for stmt in STMTS:
                s = fin.get(stmt) or {}
                end = s.get("endDate")
                if not end:
                    continue
                row = {
                    "ticker": t, "lang": rec["lang"], "page": page,
                    "stmt": stmt, "snapshot_ts": ts,
                    "period": {k: s.get(k) for k in
                               ("quarter", "year", "beginDate", "endDate",
                                "fsType", "fsTypeDescription", "status",
                                "accountFormId", "downloadUrl")},
                    "accounts": accounts_of(s),
                }
                key = (t, stmt, end)
                if key not in fun or ts > fun[key]["snapshot_ts"]:
                    fun[key] = row
                timelines[t]["fundamentals"].append(row)

        elif page.startswith(STATIC_PAGES):
            stock = {k: v for k, v in q.items() if k != "info"}
            if not any(stock.values()):
                continue
            key = (t, page)
            cur = static.get(key)
            if cur is None or ts > cur[0]:
                static[key] = (ts, {"lang": rec["lang"],
                                    "snapshot_ts": ts, "page": page,
                                    "stock": stock})
            timelines[t]["static"][page] = {
                "lang": rec["lang"], "snapshot_ts": ts, "stock": stock}

    # write panels
    val_rows = sorted(val.values(),
                      key=lambda r: (r["ticker"], r["asOfDate"] or ""))
    with (OUT / "valuation_panel.jsonl").open("w") as f:
        for r in val_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    fun_rows = sorted(fun.values(),
                      key=lambda r: (r["ticker"], r["stmt"],
                                     r["period"].get("endDate") or ""))
    with (OUT / "fundamentals_panel.jsonl").open("w") as f:
        for r in fun_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # timeline bundles (deduped views)
    TIMELINE.mkdir(parents=True, exist_ok=True)
    all_t = sorted(set(timelines) |
                   {t for t, _, _ in fun} | {t for t, _ in val})
    for t in all_t:
        tl = timelines[t]
        # dedupe valuation by asOfDate
        vseen = {}
        for r in tl["valuation"]:
            k = r.get("asOfDate")
            if k and (k not in vseen or
                      r["snapshot_ts"] > vseen[k]["snapshot_ts"]):
                vseen[k] = r
        fseen = {}
        for r in tl["fundamentals"]:
            k = (r["stmt"], (r["period"].get("endDate")))
            if k[1] and (k not in fseen or
                         r["snapshot_ts"] > fseen[k]["snapshot_ts"]):
                fseen[k] = r
        bundle = {
            "ticker": t,
            "valuation": sorted(vseen.values(),
                                key=lambda r: r["asOfDate"]),
            "fundamentals": sorted(fseen.values(),
                                   key=lambda r: (
                                       r["period"].get("endDate") or "",
                                       r["stmt"])),
            "static": tl["static"],
        }
        (TIMELINE / f"{t}.json").write_text(
            json.dumps(bundle, ensure_ascii=False))

    print(f"valuation rows: {len(val_rows)} "
          f"({len({r['ticker'] for r in val_rows})} tickers)")
    print(f"fundamentals rows: {len(fun_rows)} "
          f"({len({r['ticker'] for r in fun_rows})} tickers)")
    print(f"static pages: {len(static)}")
    print(f"timelines -> {TIMELINE}")


def main():
    args = sys.argv[1:]
    tickers = None
    if "--tickers" in args:
        tickers = set(args[args.index("--tickers") + 1]
                      .replace(",", " ").split())
    consolidate(tickers)


if __name__ == "__main__":
    main()
