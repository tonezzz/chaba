#!/usr/bin/env python3
"""Build total-return (TR) price-series variants for the SET panels
(card trading-corporate-action-total-return).

Reads the canonical corporate-action dataset
(experiments/trading-strategy-eval/corporate-actions-v1.jsonl, built by
build_corporate_action_dataset.py) plus the raw siamchart stock CSVs and
writes, per panel, a SIBLING directory <panel>_tr/ whose CSVs keep every
original column and add `tr_close` — a backward-adjusted close whose
day-over-day returns are total returns (cash dividends, stock
dividends/splits, rights issues).

Adjustment model (per contiguous series segment — see BREAK_GAP_ROWS):

  * cash_dividend  D THB/share on ex-date s:
        wealth_after = C_s + D            -> pre-factor C_s/(C_s + D)
  * stock_dividend share_mult m (SET XD(ST) "A:B" -> m = 1+A/B;
        Yahoo split num:den -> m = num/den):
        wealth_after = C_s * m            -> pre-factor 1/m
  * rights_issue   R new shares/old @ subscription price P_s (XR):
        wealth_after = (1+R)*C_s - R*P_s  (assume full subscription)
        applied only when P_s < C_s (in-the-money); otherwise skipped
        and counted. pre-factor = C_s / wealth_after.
  * Events sharing an ex-date are bucketed: wealth_after =
        C_s * prod(share_mults) + sum(cash) + rights_incremental
      (approximation documented in the report).

  tr_close_t = close_t * prod(pre_factor_e for events e with
                              ex_date_e > t, same segment)
  i.e. the LAST valid close equals the raw close (back-adjustment), and
  every earlier price is scaled down by the cumulative value of
  distributions it preceded.

Segments: the raw series is split wherever consecutive valid closes are
more than BREAK_GAP_ROWS benchmark rows apart (same 60-row convention
as score_wave1.MISSING_CLOSE_CARRY_LIMIT — delist/relist basis breaks,
feed death) or at explicit break dates from --breaks (detect_series_
breaks.py output). Adjustments never propagate across a segment
boundary: post-break prices are a new basis (THAI 2021->2025 is the
canonical case).

Coverage honesty: tickers with no adjustable events get tr_close ==
close. Tickers whose CA data is missing entirely are listed per panel
in the build summary (tickers_without_ca_events) so consumers can see
exactly which names are unadjusted.

Outputs:
  <data>/<panel>_tr/<T>.csv     original columns + tr_close
  <data>/<panel>_tr_build.json  per-panel build summary (gitignored)
  --summary-out                 optional committed summary JSON

Usage:
  uv run --no-project --with pandas --with numpy \
    python build_total_return.py --data <gold-lab data dir> \
      --events corporate-actions-v1.jsonl \
      --summary-out <report-dir>/total-return-build-<date>.json
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_EVENTS = ROOT / "corporate-actions-v1.jsonl"

INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}
PANELS = ("set50_stocks", "set100_stocks", "set_pit_stocks")
# benchmark calendar per panel (same trading days where they overlap;
# set100.csv is the widest SET calendar)
PANEL_BENCH = {
    "set50_stocks": "set50.csv",
    "set100_stocks": "set100.csv",
    "set_pit_stocks": "set100.csv",
}
TR_SUFFIX = "_tr"
BREAK_GAP_ROWS = 60  # == sw.MISSING_CLOSE_CARRY_LIMIT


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
            if r.get("adjustable") and r.get("xdate"):
                per_t[r["ticker"].upper()].append(r)
    return per_t


def bench_index(data_dir, bench_csv):
    p = Path(data_dir) / bench_csv
    if not p.exists():
        return None
    b = pd.read_csv(p, parse_dates=["date"])
    return pd.DatetimeIndex(pd.to_datetime(b["date"]).sort_values())


def segment_ranges(vdates, cal, break_dates=None):
    """Return list of (lo, hi) index ranges splitting vdates wherever
    consecutive valid closes are > BREAK_GAP_ROWS benchmark rows apart
    or an explicit detector break date falls between them."""
    n = len(vdates)
    if n <= 1:
        return [(0, n)]
    brk = sorted(pd.Timestamp(b) for b in (break_dates or []))
    ranges = []
    lo = 0
    for i in range(1, n):
        prev, cur = vdates[i - 1], vdates[i]
        gap_rows = int(((cal > prev) & (cal < cur)).sum()) \
            if cal is not None else 0
        has_brk = any(prev < b < cur for b in brk)
        if gap_rows > BREAK_GAP_ROWS or has_brk:
            ranges.append((lo, i))
            lo = i
    ranges.append((lo, n))
    return ranges


def compute_segment_tr(dates, closes, events, cal, break_dates=None,
                       stats=None):
    """tr_close aligned to `dates` (NaN where close invalid)."""
    n = len(dates)
    tr = np.full(n, np.nan)
    valid = np.isfinite(closes) & (closes > 0)
    if not valid.any():
        return tr
    vidx = np.where(valid)[0]
    vdates = pd.DatetimeIndex(dates[vidx])
    vclose = closes[vidx]

    for lo, hi in segment_ranges(vdates, cal, break_dates):
        sdates = vdates[lo:hi]
        sclose = vclose[lo:hi]
        # bucket adjustable events by effective ex-date in segment;
        # events dated before the segment's first print (xd <= first
        # date -> j == 0) have nothing to adjust here — the first print
        # already reflects the post-event basis — and events dated past
        # the last print belong to a later segment.
        buckets = defaultdict(list)
        for e in events:
            xd = pd.Timestamp(e["xdate"])
            j = int(sdates.searchsorted(xd))
            if j <= 0 or j >= len(sdates):
                continue
            ex = sdates[j]
            buckets[ex].append(e)
        pre = {}
        notes = defaultdict(int)
        for ex, evs in buckets.items():
            i_ex = int(sdates.searchsorted(ex))
            c_s = float(sclose[i_ex])
            cash = 0.0
            mult = 1.0
            rights_terms = []
            saw_unadjustable = False
            for e in evs:
                k = e["kind"]
                if k == "cash_dividend":
                    cash += float(e.get("dividend_thb") or 0.0)
                elif k == "stock_dividend":
                    m = e.get("share_mult")
                    if m:
                        mult *= float(m)
                elif k == "rights_issue":
                    rights_terms.append(e)
                else:
                    saw_unadjustable = True
            wealth_after = c_s * mult + cash
            for e in rights_terms:
                R = float(e.get("rights_new_per_old") or 0.0)
                P = float(e.get("price") or 0.0)
                if R <= 0 or P <= 0:
                    notes["rights_missing_terms"] += 1
                    continue
                if P >= c_s:
                    notes["rights_out_of_money_skipped"] += 1
                    continue
                w = (1.0 + R) * c_s - R * P
                base_w = c_s * mult + cash
                incr = w - c_s  # rights incremental vs 1 old share
                if base_w + incr <= 0:
                    notes["rights_nonpositive_skipped"] += 1
                    continue
                wealth_after += incr
                notes["rights_applied"] += 1
            if wealth_after <= 0:
                notes["nonpositive_wealth_skipped"] += 1
                continue
            f = c_s / wealth_after
            if not np.isfinite(f) or f <= 0 or f > 10:
                notes["extreme_factor_skipped"] += 1
                continue
            pre[ex] = f
            notes["events_applied"] += len(evs)
            if saw_unadjustable:
                notes["unadjustable_kinds_in_bucket"] += 1
        if stats is not None:
            for k, v in notes.items():
                stats[k] = stats.get(k, 0) + v
        adj = np.ones(hi - lo)
        if pre:
            for ex, f in pre.items():
                j = int(sdates.searchsorted(ex))
                adj[:j] *= f  # j >= 1 guaranteed by bucket filter
        tr[vidx[lo:hi]] = sclose * adj
    return tr


def extract_break_dates(break_map, panel):
    """Normalize --breaks input to {ticker: [dates]} for this panel.

    Accepts the detect_series_breaks.json shape
    {"panels": {panel: {"tickers": {T: {"unmarkable_dates": [...]}}}}}
    or a flat {T: {...}} map.
    """
    if not break_map:
        return {}
    node = break_map
    if "panels" in break_map and isinstance(break_map["panels"], dict):
        node = break_map["panels"].get(panel) or {}
        if "tickers" in node:
            node = node["tickers"]
    elif panel in break_map and isinstance(break_map[panel], dict):
        node = break_map[panel]
        if "tickers" in node:
            node = node["tickers"]
    out = {}
    for t, tv in node.items():
        if not isinstance(tv, dict):
            continue
        ud = tv.get("unmarkable_dates") or []
        if ud:
            out[t.upper()] = [pd.Timestamp(x) for x in ud]
    return out


def build_panel(data_dir, panel, events, cal, break_map, stats):
    src = Path(data_dir) / panel
    dst = Path(data_dir) / (panel + TR_SUFFIX)
    dst.mkdir(parents=True, exist_ok=True)
    bmap = extract_break_dates(break_map, panel)
    n_files = n_with_events = 0
    no_ca = []
    applied_events = 0
    for fp in sorted(src.glob("*.csv")):
        t = fp.stem.upper()
        if t in INDEX_TICKERS:
            continue
        df = pd.read_csv(fp)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").reset_index(drop=True)
        dates = df["date"].values
        closes = pd.to_numeric(df["close"], errors="coerce").values
        evs = events.get(t, [])
        st = {}
        tr = compute_segment_tr(dates, closes, evs, cal,
                                bmap.get(t), stats=st)
        for k, v in st.items():
            stats[k] = stats.get(k, 0) + v
        applied_events += st.get("events_applied", 0)
        if not evs:
            no_ca.append(t)
        else:
            n_with_events += 1
        df["tr_close"] = np.round(tr, 6)
        df.to_csv(dst / fp.name, index=False)
        n_files += 1
    return {"panel": panel, "out_dir": str(dst), "files": n_files,
            "tickers_with_events": n_with_events,
            "events_applied": applied_events,
            "tickers_without_ca_events": sorted(no_ca)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--events", default=str(DEFAULT_EVENTS))
    ap.add_argument("--panels", default=",".join(PANELS))
    ap.add_argument("--breaks", default=None,
                    help="optional detect_series_breaks.json — adds "
                         "detector break dates as extra segment cuts")
    ap.add_argument("--summary-out", default=None)
    args = ap.parse_args()

    events = load_events(args.events)
    panels = [p.strip() for p in args.panels.split(",") if p.strip()]

    break_map = None
    if args.breaks and Path(args.breaks).exists():
        break_map = json.loads(Path(args.breaks).read_text())

    summaries = []
    stats = {}
    for panel in panels:
        cal = bench_index(args.data, PANEL_BENCH.get(panel, "set100.csv"))
        s = build_panel(args.data, panel, events, cal, break_map, stats)
        summaries.append(s)
        print(f"[{panel}] files={s['files']} "
              f"with_events={s['tickers_with_events']} "
              f"applied={s['events_applied']} "
              f"no_ca={len(s['tickers_without_ca_events'])}",
              file=sys.stderr)

    out = {
        "generated_by": "build_total_return.py",
        "events_file": args.events,
        "n_events_loaded": sum(len(v) for v in events.values()),
        "n_tickers_with_events": len(events),
        "tr_suffix": TR_SUFFIX,
        "break_gap_rows": BREAK_GAP_ROWS,
        "adjustment_notes": [
            "cash_dividend: wealth_after = C_ex + div; pre-factor C_ex/(C_ex+div)",
            "stock_dividend: wealth_after = C_ex*share_mult; pre-factor 1/mult",
            "rights_issue: wealth_after = (1+R)*C_ex - R*P_sub, applied only when P_sub < C_ex (in-the-money); otherwise skipped+counted",
            "same-ex-date buckets: wealth_after = C_ex*prod(mult)+sum(cash)+rights_incremental",
            "adjustments never cross segment boundaries (gap > 60 bench rows or detector break date)",
            "XB/XW/XM/other events are recorded but not adjusted",
            "benchmark indices remain price-return; only stock legs are TR-adjusted",
        ],
        "event_stats": stats,
        "panels": [{k: v for k, v in s.items()
                    if k != "tickers_without_ca_events"}
                   | {"n_tickers_without_ca_events":
                      len(s["tickers_without_ca_events"])}
                   for s in summaries],
        "no_ca_symbols": {
            s["panel"]: s["tickers_without_ca_events"] for s in summaries},
    }
    text = json.dumps(out, indent=2, default=str) + "\n"
    for s in summaries:
        p = Path(args.data) / (s["panel"] + TR_SUFFIX + "_build.json")
        p.write_text(text)
    if args.summary_out:
        Path(args.summary_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.summary_out).write_text(text)
    print(json.dumps({"panels": out["panels"],
                      "event_stats": stats}, indent=2, default=str))


if __name__ == "__main__":
    main()
