#!/usr/bin/env python3
"""Series-break detector for the SET price panels (card
trading-corporate-action-total-return).

Distinguishes, per ticker, the three kinds of price-series silence the
missing-close policy (score_wave1 v3, MISSING_CLOSE_CARRY_LIMIT=60
benchmark rows) currently treats uniformly:

  tradable_halt   — gap <= carry limit: suspension/halt; the resumption
                    print is real and books normally (THAI 2021-04-16
                    -41% reopen is the canonical case — correctly a
                    traded print, NOT a break).
  series_break    — gap > carry limit AND evidence the pre/post prices
                    are not return-comparable: large boundary
                    discontinuity and/or a structural corporate action
                    (stock dividend, rights issue, other non-cash CA)
                    inside or beside the gap. THAI 2021-05-17 ->
                    2025-08-04 (3.32 -> 10.50, +216% across a
                    restructuring basis change) is the canonical case.
  long_suspension — gap > carry limit with NO basis evidence: still
                    unmarkable under v3 (>60 rows), but classified as
                    suspension/delist/feed-death rather than basis
                    break.

Extra signals:
  * tail_open — series ends > carry-limit rows before the benchmark end:
    feed_death_suspect when the symbol is still a PIT member at panel
    end (THCOM 2026-09-25), delisted_end when it is not.
  * jumps — consecutive REAL prints with |ret| >= JUMP_RET (default
    60%) — possible intra-series basis breaks (consolidation/reverse
    split that never halted). Corroborated when a structural CA event
    sits within +-5 days; otherwise flagged jump_unexplained for
    review. Informational only — never masks.

unmarkable_dates: benchmark dates strictly inside every gap classified
series_break (any length — this is the feed into the missing-close
policy: a <=60-row gap with strong basis evidence must NOT be carried
across). Consumers: score_wave1.py --series-breaks, build_total_return.py
--breaks.

Output: one JSON {"schema":"series-breaks/v1","panels":{<stocks_sub>:
{"benchmark":...,"tickers":{<T>:record}}}} — committed as a versioned
artifact; per-ticker detail stays in the same file (it is small).

Usage:
  uv run --no-project --with pandas --with numpy \
    python detect_series_breaks.py --data <gold-lab data dir> \
      --panels set50_stocks,set100_stocks,set_pit_stocks \
      --events corporate-actions-v1.jsonl \
      --pit-csv <data>/set_constituents_pit.csv \
      --out docs/reports/trading-strategy-eval/series-breaks-2026-12-15.json
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"

INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}
PANEL_BENCH = {
    "set50_stocks": "set50.csv",
    "set100_stocks": "set100.csv",
    "set_pit_stocks": "set100.csv",
}
CARRY_LIMIT = 60          # == score_wave1.MISSING_CLOSE_CARRY_LIMIT
JUMP_RET = 0.60           # |close-to-close ret| flag threshold
BREAK_RATIO = 0.50        # |boundary ret| that alone implies basis break
CA_WINDOW_DAYS = 10       # structural CA within gap +- this = evidence
JUMP_CA_DAYS = 5
# share_mult this far from 1 counts as structural evidence
STRUCT_MULT_MIN = 0.02


def load_bench(data_dir, bench_csv):
    p = Path(data_dir) / bench_csv
    if not p.exists():
        return None
    b = pd.read_csv(p, parse_dates=["date"])
    return pd.DatetimeIndex(pd.to_datetime(b["date"]).sort_values())


def load_events(path):
    per_t = defaultdict(list)
    if not path or not Path(path).exists():
        return per_t
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            per_t[r["ticker"].upper()].append(r)
    return per_t


def structural_events(events, lo, hi):
    """CA events in [lo,hi] that can change the share/price basis."""
    out = []
    for e in events:
        xd = e.get("xdate")
        if not xd:
            continue
        try:
            d = pd.Timestamp(xd)
        except (TypeError, ValueError):
            continue
        if not (lo - pd.Timedelta(days=CA_WINDOW_DAYS) <= d
                <= hi + pd.Timedelta(days=CA_WINDOW_DAYS)):
            continue
        k = e.get("kind")
        strong = False
        if k == "stock_dividend":
            m = e.get("share_mult")
            strong = bool(m) and abs(float(m) - 1.0) >= STRUCT_MULT_MIN
        elif k == "rights_issue":
            strong = bool(e.get("rights_new_per_old"))
        elif k in ("subsidiary_rights", "warrant", "other"):
            strong = False
        if strong or k in ("stock_dividend", "rights_issue"):
            out.append({"kind": k, "ca_type": e.get("ca_type"),
                        "xdate": xd, "source": e.get("source"),
                        "strong": strong})
    return out


def detect_ticker(dates, closes, cal, events, pit_member_end,
                  bench_end, carry_limit=CARRY_LIMIT):
    """One ticker -> break record."""
    rec = {"gaps": [], "tail": None, "jumps": [],
           "unmarkable_dates": []}
    n = len(dates)
    if n == 0:
        return rec
    valid = np.isfinite(closes) & (closes > 0)
    if not valid.any():
        return rec
    vidx = np.where(valid)[0]
    vdates = pd.DatetimeIndex(dates[vidx])
    vclose = closes[vidx]

    # interior gaps: runs of bench days with no print, bounded by prints
    if cal is not None:
        for i in range(1, n):
            prev, cur = vdates[i - 1], vdates[i]
            inside = cal[(cal > prev) & (cal < cur)]
            if len(inside) == 0:
                continue
            gap_rows = len(inside)
            c_before = float(vclose[i - 1])
            c_after = float(vclose[i])
            boundary_ret = (c_after / c_before - 1.0) \
                if c_before > 0 else np.nan
            ca = structural_events(events, prev, cur)
            strong_ca = [c for c in ca if c["strong"]]
            if strong_ca:
                # structural basis change inside/near the gap — the
                # pre/post prices are not return-comparable at ANY gap
                # length (a halt spanning a stock-dividend/rights x-date
                # resumes on the new basis).
                klass = "series_break"
            elif gap_rows <= carry_limit:
                klass = "short_gap"
            elif (np.isfinite(boundary_ret)
                    and abs(boundary_ret) >= BREAK_RATIO):
                klass = "series_break"
            elif ca:
                klass = "basis_break_candidate"
            else:
                klass = "long_suspension"
            gap = {
                "gap_start": str(prev.date()),
                "gap_end": str(cur.date()),
                "first_bench_day": str(inside[0].date()),
                "last_bench_day": str(inside[-1].date()),
                "n_bench_rows": int(gap_rows),
                "class": klass,
                "close_before": round(c_before, 6),
                "close_after": round(c_after, 6),
                "boundary_ret_pct": round(float(boundary_ret) * 100, 2)
                if np.isfinite(boundary_ret) else None,
                "ca_events": ca,
            }
            rec["gaps"].append(gap)
            if klass == "series_break":
                rec["unmarkable_dates"].extend(
                    str(x.date()) for x in inside)
        # tail: last print -> bench end
        if bench_end is not None and len(vdates):
            tail_inside = cal[cal > vdates[-1]]
            if len(tail_inside) > carry_limit:
                rec["tail"] = {
                    "last_print": str(vdates[-1].date()),
                    "bench_end": str(bench_end.date()),
                    "n_bench_rows": int(len(tail_inside)),
                    "class": ("feed_death_suspect"
                              if pit_member_end else "delisted_end"),
                }
    else:
        # no benchmark: fall back to own-calendar gaps > 90 days
        for i in range(1, n):
            delta = (vdates[i] - vdates[i - 1]).days
            if delta > 90:
                rec["gaps"].append({
                    "gap_start": str(vdates[i - 1].date()),
                    "gap_end": str(vdates[i].date()),
                    "n_bench_rows": None,
                    "class": "long_date_gap_no_bench",
                    "close_before": float(vclose[i - 1]),
                    "close_after": float(vclose[i]),
                    "boundary_ret_pct": round(
                        float(vclose[i] / vclose[i - 1] - 1) * 100, 2),
                    "ca_events": structural_events(events,
                                                   vdates[i - 1],
                                                   vdates[i]),
                })

    # jumps between consecutive real prints
    for i in range(1, n):
        r = float(vclose[i] / vclose[i - 1] - 1.0)
        if abs(r) >= JUMP_RET:
            ca = structural_events(
                events, vdates[i - 1] - pd.Timedelta(days=JUMP_CA_DAYS),
                vdates[i] + pd.Timedelta(days=JUMP_CA_DAYS))
            rec["jumps"].append({
                "date": str(vdates[i].date()),
                "prev_date": str(vdates[i - 1].date()),
                "ret_pct": round(r * 100, 2),
                "close": float(vclose[i]),
                "class": ("jump_ca_corroborated" if ca
                          else "jump_unexplained"),
                "ca_events": ca,
            })
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--panels", default="set50_stocks,set100_stocks,"
                                          "set_pit_stocks")
    ap.add_argument("--events", default=str(
        ROOT / "corporate-actions-v1.jsonl"))
    ap.add_argument("--pit-csv", default=None,
                    help="set_constituents_pit.csv for feed-death vs "
                         "delist classification")
    ap.add_argument("--carry-limit", type=int, default=CARRY_LIMIT)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    events = load_events(args.events)

    # PIT membership for tail classification: members_on(index,date)
    sys.path.insert(0, str(ROOT.parent
                           / "gold-thb-usd-causality" / "live"))
    member_cache = {}

    def member_on(index, ds):
        key = (index, ds)
        if key not in member_cache:
            try:
                import set_constituents as sc
                member_cache[key] = set(sc.members_on(
                    index, ds, path=args.pit_csv))
            except Exception:
                member_cache[key] = set()
        return member_cache[key]

    panels_out = {}
    for panel in [p.strip() for p in args.panels.split(",") if p.strip()]:
        bench_csv = PANEL_BENCH.get(panel, "set100.csv")
        cal = load_bench(args.data, bench_csv)
        bench_end = cal[-1] if cal is not None and len(cal) else None
        src = Path(args.data) / panel
        tickers = {}
        if not src.is_dir():
            continue
        for fp in sorted(src.glob("*.csv")):
            t = fp.stem.upper()
            if t in INDEX_TICKERS:
                continue
            df = pd.read_csv(fp)
            df["date"] = pd.to_datetime(df["date"])
            df = df.sort_values("date")
            closes = pd.to_numeric(df["close"], errors="coerce").values
            dates = df["date"].values
            # tail classification: still a member of EITHER index?
            pit_end = False
            if args.pit_csv and bench_end is not None:
                ds = str(bench_end.date())
                pit_end = t in member_on("SET100", ds) \
                    or t in member_on("SET50", ds)
            rec = detect_ticker(dates, closes, cal, events.get(t, []),
                                pit_end, bench_end,
                                carry_limit=args.carry_limit)
            if rec["gaps"] or rec["tail"] or rec["jumps"]:
                tickers[t] = rec
        klass_counts = Counter()
        for t, r in tickers.items():
            for g in r["gaps"]:
                klass_counts[g["class"]] += 1
            if r["tail"]:
                klass_counts["tail_" + r["tail"]["class"]] += 1
            for j in r["jumps"]:
                klass_counts["jump_" + j["class"]] += 1
        stock_files = [p for p in src.glob("*.csv")
                       if p.stem.upper() not in INDEX_TICKERS]
        panels_out[panel] = {
            "benchmark": bench_csv,
            "n_tickers_scanned": len(stock_files),
            "n_tickers_with_findings": len(tickers),
            "class_counts": dict(klass_counts),
            "tickers": tickers,
        }
        print(f"[{panel}] findings={len(tickers)} {dict(klass_counts)}",
              file=sys.stderr)

    out = {
        "schema": "series-breaks/v1",
        "generated_by": "detect_series_breaks.py",
        "carry_limit_rows": args.carry_limit,
        "jump_ret_threshold": JUMP_RET,
        "break_ratio_threshold": BREAK_RATIO,
        "ca_window_days": CA_WINDOW_DAYS,
        "panels": panels_out,
    }
    op = Path(args.out)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(json.dumps(out, indent=2, default=str) + "\n")
    print(json.dumps({"wrote": str(op),
                      "panels": {p: v["class_counts"]
                                 for p, v in panels_out.items()}},
                     indent=2))


if __name__ == "__main__":
    main()
