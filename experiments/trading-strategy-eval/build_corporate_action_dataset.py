#!/usr/bin/env python3
"""Consolidate SET + Yahoo corporate-action harvests into the canonical
corporate-action/dividend dataset (card trading-corporate-action-total-return).

Sources (both gitignored caches under the gold-lab data dir):

  data/set50_factsheets/api/<T>/{stock_corpaction,stock_divhist}.json
      SET factsheet API — authoritative CA records (all caTypes) but
      shallow: history reaches back only to ~2021. Populated by
      live/fetch_set_bulk.py (SET50) and live/fetch_set_corporate_actions.py
      (SET100 + PIT universe).
  data/set_yahoo_events/<T>.json
      Yahoo chart events=div,splits — deep history (~listing) for cash
      dividends and share multipliers. Yahoo reports Thai stock
      dividends AS splits (e.g. COM7 2022-03-11 "2:1" == SET XD(ST)
      "1:1"). Populated by live/fetch_yahoo_events.py.

Merge/dedupe:
  * cash_dividend: SET wins; a Yahoo dividend is corroborating when an
    ex-date within +-7d carries an amount within 2%; unmatched Yahoo
    rows are kept with source="yahoo" (deep-history fill).
  * stock_dividend: SET XD(ST) wins over a Yahoo split on the same
    event (|date| <= 10d and share_mult within 1%); unmatched Yahoo
    splits kept with source="yahoo".
  * rights/warrant/meeting/other: SET API only (Yahoo has no such feed).

Output: one normalized JSONL row per event —

  {"ticker","kind","ca_type","xdate","record_date","payment_date",
   "dividend_thb","dividend_type","share_mult","rights_new_per_old",
   "price","benefit_type","rights_for","subsidiary_company","currency",
   "begin_operation","end_operation","source_of_dividend","remark",
   "endpoint","source","adjustable","adjust_note"}

kind mapping (drives the total-return builder):
  XD     -> cash_dividend      (dividend_thb = cash per share)
  XD(ST) -> stock_dividend     (share_mult = 1 + A/B for ratio "A : B")
  SPLIT  -> stock_dividend     (Yahoo; share_mult = numerator/denominator)
  XR     -> rights_issue       (rights_new_per_old = A/B @ price THB)
  XB     -> subsidiary_rights  (recorded; benefit value not computable
                                -> adjustable=false)
  XW     -> warrant            (recorded; adjustable=false)
  XM     -> meeting            (recorded; adjustable=false)
  other  -> other

Outputs:
  --out-jsonl    canonical dataset (default:
                 experiments/trading-strategy-eval/corporate-actions-v1.jsonl
                 — committed, versioned)
  --coverage-out coverage summary JSON (per-ticker event counts, source
                 mix, symbols with price series but no CA data).

Universe: --symbols-dir (price CSV dir, index rows excluded) or the
union of set50_stocks + set100_stocks + set_pit_stocks under --data.
"""
import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_API = DATA / "set50_factsheets" / "api"
DEFAULT_YAHOO = DATA / "set_yahoo_events"
DEFAULT_OUT = ROOT / "corporate-actions-v1.jsonl"

INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}
PANELS = ("set50_stocks", "set100_stocks", "set_pit_stocks")

KIND_BY_CATYPE = {
    "XD": "cash_dividend",
    "XD(ST)": "stock_dividend",
    "SPLIT": "stock_dividend",
    "XR": "rights_issue",
    "XB": "subsidiary_rights",
    "XW": "warrant",
    "XM": "meeting",
}


def d10(ts):
    """ISO datetime -> YYYY-MM-DD (None-safe)."""
    if not ts or not isinstance(ts, str):
        return None
    return ts[:10]


def num(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_ratio(ratio):
    """'A : B' -> (A, B) floats; None on failure."""
    if not isinstance(ratio, str) or ":" not in ratio:
        return None
    a, b = ratio.split(":", 1)
    try:
        return float(a), float(b)
    except ValueError:
        return None


def base_event(ticker, kind, ca_type, xdate, endpoint, source):
    return {
        "ticker": ticker, "kind": kind, "ca_type": ca_type,
        "xdate": xdate, "record_date": None, "payment_date": None,
        "dividend_thb": None, "dividend_type": None,
        "share_mult": None, "rights_new_per_old": None,
        "price": None, "benefit_type": None, "rights_for": None,
        "subsidiary_company": None, "currency": None,
        "begin_operation": None, "end_operation": None,
        "source_of_dividend": None, "remark": None,
        "endpoint": endpoint, "source": source,
        "adjustable": False, "adjust_note": None,
    }


def finish_adjustable(r):
    """Set adjustable/adjust_note from the normalized fields."""
    k = r["kind"]
    if k == "cash_dividend":
        if r["dividend_thb"] and r["dividend_thb"] > 0 and r["xdate"]:
            r["adjustable"] = True
        else:
            r["adjustable"] = False
            r["adjust_note"] = "no cash amount (pending/blank)"
    elif k == "stock_dividend":
        m = r.get("share_mult")
        if m and m > 0 and abs(m - 1.0) > 1e-9 and r["xdate"]:
            r["adjustable"] = True
        else:
            r["adjustable"] = False
            r["adjust_note"] = "no usable share multiplier"
    elif k == "rights_issue":
        rr, pr = r.get("rights_new_per_old"), r.get("price")
        if rr and rr > 0 and pr and pr > 0 and r["xdate"]:
            r["adjustable"] = True
        else:
            r["adjustable"] = False
            r["adjust_note"] = "missing ratio or subscription price"
    else:
        r["adjustable"] = False
        r["adjust_note"] = {
            "subsidiary_rights": "benefit value needs subsidiary price",
            "warrant": "detachable warrant value not modeled",
            "meeting": "not a value event",
            "other": "unrecognized ca_type",
        }.get(k, "not adjustable")
    return r


def normalize_set(ticker, e, endpoint):
    ct = e.get("caType") or e.get("type") or ""
    kind = KIND_BY_CATYPE.get(ct, "other")
    div = num(e.get("dividend"))
    if div is None:
        dp = e.get("dividendPayment")
        if isinstance(dp, str) and ":" not in dp:
            div = num(dp)
    r = base_event(ticker, kind, ct or None, d10(e.get("xdate")),
                   endpoint, "set_api")
    r.update({
        "record_date": d10(e.get("recordDate")),
        "payment_date": d10(e.get("paymentDate")),
        "dividend_thb": div,
        "dividend_type": e.get("dividendType"),
        "price": num(e.get("price")),
        "benefit_type": e.get("benefitType"),
        "rights_for": e.get("rightsFor"),
        "subsidiary_company": e.get("subsidiaryCompany"),
        "currency": e.get("currency"),
        "begin_operation": d10(e.get("beginOperation")),
        "end_operation": d10(e.get("endOperation")),
        "source_of_dividend": e.get("sourceOfDividend"),
        "remark": e.get("remark") or None,
    })
    ratio = e.get("ratio") if isinstance(e.get("ratio"), str) else None
    if kind == "stock_dividend":
        ab = parse_ratio(ratio)
        # SET "A : B" = A existing shares entitled to B new shares
        # (verified vs prices: DOHOME "5:1" 2022 = +20% stock div;
        #  THREL "61:1" = +1.6%; COM7 "1:1" == Yahoo split 2:1).
        # -> new_per_old = B/A, share_mult = 1 + B/A.
        if ab and ab[0]:
            r["share_mult"] = 1.0 + ab[1] / ab[0]
    elif kind == "rights_issue":
        ab = parse_ratio(ratio)
        if ab and ab[0]:
            r["rights_new_per_old"] = ab[1] / ab[0]
    return finish_adjustable(r)


def normalize_yahoo_div(ticker, d):
    r = base_event(ticker, "cash_dividend", "YD", d.get("date"),
                   "yahoo_dividends", "yahoo")
    r["dividend_thb"] = num(d.get("amount"))
    r["currency"] = "THB"
    return finish_adjustable(r)


def normalize_yahoo_split(ticker, s):
    r = base_event(ticker, "stock_dividend", "SPLIT", s.get("date"),
                   "yahoo_splits", "yahoo")
    num_, den = num(s.get("numerator")), num(s.get("denominator"))
    if num_ and den:
        r["share_mult"] = num_ / den
    return finish_adjustable(r)


def load_set_api(api_dir):
    """ticker -> (events, n_endpoint_files, seen)."""
    per_t = defaultdict(list)
    n_files = 0
    seen = set()
    for tdir in sorted(Path(api_dir).iterdir()):
        if not tdir.is_dir():
            continue
        ticker = tdir.name.upper()
        ticker_seen = False
        dedup = set()
        for slug in ("stock_corpaction", "stock_divhist"):
            fp = tdir / (slug + ".json")
            if not fp.exists():
                continue
            ticker_seen = True
            try:
                raw = fp.read_text().strip()
            except OSError:
                continue
            if not raw or raw in ("[]", "null", "{}"):
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, list):
                continue
            n_files += 1
            for e in data:
                if not isinstance(e, dict):
                    continue
                r = normalize_set(ticker, e, slug)
                k = (r["kind"], r.get("xdate"), r.get("dividend_thb"),
                     r.get("share_mult"), r.get("rights_new_per_old"),
                     r.get("price"))
                if k in dedup:
                    continue
                dedup.add(k)
                per_t[ticker].append(r)
        if ticker_seen:
            seen.add(ticker)
    return per_t, n_files, seen


def load_yahoo(ydir):
    """ticker -> list of normalized yahoo events."""
    per_t = defaultdict(list)
    n_files = 0
    for fp in sorted(Path(ydir).glob("*.json")):
        try:
            d = json.loads(fp.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        t = (d.get("symbol") or fp.stem).upper()
        n_files += 1
        for dv in d.get("dividends") or []:
            per_t[t].append(normalize_yahoo_div(t, dv))
        for sp in d.get("splits") or []:
            per_t[t].append(normalize_yahoo_split(t, sp))
    return per_t, n_files


def d(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def merge_events(set_events, yahoo_events):
    """Merge yahoo events into set events with corroboration dedupe.

    Returns merged list; SET-sourced events win on conflicts and get
    source='set_api+yahoo' when a matching yahoo event exists.
    """
    merged = list(set_events)
    used = [False] * len(yahoo_events)
    for r in merged:
        rd = d(r.get("xdate"))
        for i, y in enumerate(yahoo_events):
            if used[i] or y["kind"] != r["kind"]:
                continue
            yd = d(y.get("xdate"))
            if rd is None or yd is None or abs((rd - yd).days) > 10:
                continue
            if r["kind"] == "cash_dividend":
                a, b = r.get("dividend_thb"), y.get("dividend_thb")
                if a and b and abs(a - b) <= max(0.02, 0.02 * abs(a)):
                    used[i] = True
                    r["source"] = "set_api+yahoo"
                    break
            elif r["kind"] == "stock_dividend":
                a, b = r.get("share_mult"), y.get("share_mult")
                if a and b and abs(a - b) <= 0.01 * max(a, b):
                    used[i] = True
                    r["source"] = "set_api+yahoo"
                    break
    for i, y in enumerate(yahoo_events):
        if not used[i]:
            merged.append(y)
    return merged


def universe_symbols(data_dir, args):
    if args.symbols_file:
        return {ln.strip().upper() for ln in
                Path(args.symbols_file).read_text().splitlines()
                if ln.strip() and not ln.startswith("#")
                and ln.strip().upper() not in INDEX_TICKERS}
    syms = set()
    panels = args.panels.split(",") if args.panels else list(PANELS)
    for sub in panels:
        d = Path(data_dir) / sub
        if not d.is_dir():
            continue
        for p in d.glob("*.csv"):
            t = p.stem.upper()
            if t not in INDEX_TICKERS:
                syms.add(t)
    return syms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA),
                    help="gold-lab data dir (api + yahoo caches + panels)")
    ap.add_argument("--api-dir", default=None)
    ap.add_argument("--yahoo-dir", default=None)
    ap.add_argument("--symbols-dir", default=None)
    ap.add_argument("--symbols-file", default=None)
    ap.add_argument("--panels", default=None)
    ap.add_argument("--out-jsonl", default=str(DEFAULT_OUT))
    ap.add_argument("--coverage-out", default=None)
    ap.add_argument("--include-out-of-universe", action="store_true")
    args = ap.parse_args()

    api_dir = Path(args.api_dir) if args.api_dir else \
        Path(args.data) / "set50_factsheets" / "api"
    ydir = Path(args.yahoo_dir) if args.yahoo_dir else \
        Path(args.data) / "set_yahoo_events"

    set_per_t, n_api_files, api_seen = load_set_api(api_dir)
    yh_per_t, n_yh_files = (load_yahoo(ydir)
                           if ydir.is_dir() else ({}, 0))

    if args.symbols_dir:
        syms = {p.stem.upper() for p in Path(args.symbols_dir).glob("*.csv")
                if p.stem.upper() not in INDEX_TICKERS}
    else:
        syms = universe_symbols(args.data, args)

    all_t = set(set_per_t) | set(yh_per_t)
    keep = all_t if args.include_out_of_universe else (syms & all_t)

    out_path = Path(args.out_jsonl)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_rows = 0
    kind_counts = Counter()
    src_counts = Counter()
    xdates = []
    per_symbol = {}
    with open(out_path, "w") as f:
        for t in sorted(keep):
            merged = merge_events(set_per_t.get(t, []),
                                  yh_per_t.get(t, []))
            merged.sort(key=lambda r: (r.get("xdate") or "",
                                       r["kind"], r.get("ca_type") or ""))
            rows_out = []
            for r in merged:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                n_rows += 1
                kind_counts[r["kind"]] += 1
                src_counts[r["source"]] += 1
                if r.get("xdate"):
                    xdates.append(r["xdate"])
                rows_out.append(r)
            per_symbol[t] = {
                "n_events": len(rows_out),
                "kinds": dict(Counter(r["kind"] for r in rows_out)),
                "sources": dict(Counter(r["source"] for r in rows_out)),
                "n_adjustable": sum(1 for r in rows_out if r["adjustable"]),
                "first_xdate": min((r["xdate"] for r in rows_out
                                    if r.get("xdate")), default=None),
                "last_xdate": max((r["xdate"] for r in rows_out
                                   if r.get("xdate")), default=None),
            }

    with_data = set(per_symbol)
    harvested_empty = sorted((syms & api_seen) - with_data
                             - (syms & set(yh_per_t)))
    not_harvested = sorted(syms - api_seen - set(yh_per_t))
    coverage = {
        "generated_by": "build_corporate_action_dataset.py",
        "api_dir": str(api_dir), "yahoo_dir": str(ydir),
        "endpoint_files_parsed": n_api_files,
        "yahoo_files_parsed": n_yh_files,
        "universe_symbols": len(syms),
        "symbols_with_ca_data": len(with_data),
        "symbols_harvested_but_no_events": harvested_empty,
        "symbols_without_ca_data": not_harvested,
        "symbols_with_api_but_outside_universe":
            sorted((set(set_per_t) | set(yh_per_t)) - syms)
            if not args.include_out_of_universe else [],
        "events_total": n_rows,
        "events_by_kind": dict(kind_counts),
        "events_by_source": dict(src_counts),
        "xdate_range": [min(xdates), max(xdates)] if xdates else None,
        "per_symbol": per_symbol,
    }
    cov_text = json.dumps(coverage, indent=2, ensure_ascii=False) + "\n"
    if args.coverage_out:
        Path(args.coverage_out).write_text(cov_text)
    print(json.dumps({k: v for k, v in coverage.items()
                      if k not in ("per_symbol",
                                   "symbols_without_ca_data",
                                   "symbols_harvested_but_no_events")},
                     indent=2, ensure_ascii=False))
    print(f"harvested-but-empty ({len(harvested_empty)}): "
          + ",".join(harvested_empty[:40]))
    print(f"no ca data ({len(not_harvested)}): "
          + ",".join(not_harvested[:60]))


if __name__ == "__main__":
    main()
