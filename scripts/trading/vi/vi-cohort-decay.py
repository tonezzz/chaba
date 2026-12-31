#!/usr/bin/env python3
"""vi-cohort-decay.py — edge-exhaustion study: is the VI score's 2025 IC
decay a market-regime effect (recoverable) or structural factor death?

Card: edge-exhaust-vi-cohort-decay (OPS-2545). Builds entirely on the
PIT obs panel produced by scripts/trading/vi/vi-backtest.py
(docs/reports/vi-backtest-2026-12-13.json — score, 6 component ranks,
raw metrics, fwd_3/6/12m adjclose returns, equal-weight bench) plus:

  * docs/reports/vi-flags-backtest-2026-12-13.json — PIT forensic flags
    per (sym, score_date), joined by key.
  * SET index daily bars (experiments/gold-thb-usd-causality/data/
    set.csv — gitignored lab data; --set-csv or auto-detect).
  * US 10Y Treasury yield (^TNX, Yahoo chart; cached under
    data/vi-cohort-decay/ — gitignored).
  * BOT policy rate — official MPC decision table (BOT xlsx,
    retrieved 2026-12-15), embedded below as BOT_POLICY_DECISIONS.

Questions answered (card spec):
  1. IC by cohort quarter 2022-06 -> 2026-09 — gradual decay or a cliff?
  2. IC conditioned on regime: SET trend (200d SMA / 6m momentum),
     valuation regime (median universe earnings-yield / fcf-yield —
     P/IV proxy, see NOTE), rate environment (BOT policy rate, US 10Y).
  3. Component attribution: which of the 6 score components carried the
     pre-2025 edge and which died.
  4. Do forensic-flagged names underperform as predicted, per period?
  5. Verdict inputs for the report.

Usage:
    vi-cohort-decay.py                 # full run -> edge-exhaust report
    vi-cohort-decay.py --bt-json PATH  # alternate backtest obs panel
    vi-cohort-decay.py --no-fetch      # require cached us10y
"""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import importlib.util
import json
import math
import statistics
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "reports" / "edge-exhaust"
CACHE_DIR = ROOT / "data" / "vi-cohort-decay"
HORIZONS = (3, 6, 12)
MIN_PER_DATE = 8
COMPONENTS = ["profitability", "consistency", "balance_sheet",
              "moat", "owner", "valuation"]
# metrics worth a raw-level IC look (subset of METRIC_MAP keys)
TRACKED_METRICS = ["roe", "roic", "op_margin", "ni_frac_pos",
                   "net_debt_assets", "nd_ebitda", "int_coverage",
                   "capex_rev", "rd_rev", "intangibles_assets",
                   "nppe_assets", "div_yield_ttm", "div_consistency",
                   "earnings_yield", "fcf_yield", "pe", "pb"]

# BOT policy rate (1-day bilateral repo), official MPC decision table —
# xlsx "table-mpc-2026-5-5FWvBPSf.xlsx" fetched 2026-12-15 from
# https://www.bot.or.th/en/our-roles/monetary-policy/mpc-publication/
# policy-interest-rate.html . (decision_date, rate_pct) — rate applies
# from decision date until the next decision.
BOT_POLICY_DECISIONS = [
    ("2022-02-09", 0.50), ("2022-03-30", 0.50), ("2022-06-08", 0.50),
    ("2022-08-10", 0.75), ("2022-09-28", 1.00), ("2022-11-30", 1.25),
    ("2023-01-25", 1.50), ("2023-03-29", 1.75), ("2023-05-31", 2.00),
    ("2023-08-02", 2.25), ("2023-09-27", 2.50), ("2023-11-29", 2.50),
    ("2024-02-07", 2.50), ("2024-04-10", 2.50), ("2024-06-12", 2.50),
    ("2024-08-21", 2.50), ("2024-10-16", 2.25), ("2024-12-18", 2.25),
    ("2025-02-26", 2.00), ("2025-04-30", 1.75), ("2025-06-25", 1.75),
    ("2025-08-13", 1.50), ("2025-10-08", 1.50), ("2025-12-17", 1.25),
    ("2026-02-25", 1.00), ("2026-04-29", 1.00), ("2026-06-24", 1.00),
    ("2026-08-26", 1.00), ("2026-10-28", 1.00),
]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vb = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")


# ------------------------------------------------------------ data load --

def find_set_csv(explicit: str | None) -> Path | None:
    cands = []
    if explicit:
        cands.append(Path(explicit))
    cands += [
        ROOT / "data" / "set.csv",
        ROOT / "experiments" / "gold-thb-usd-causality" / "data" / "set.csv",
        Path.home() / "CascadeProjects" / "chaba" / "experiments"
        / "gold-thb-usd-causality" / "data" / "set.csv",
    ]
    for c in cands:
        if c.exists():
            return c
    return None


def load_set_index(path: Path) -> tuple[list[int], list[float]]:
    """(epoch_ts, close) sorted daily from set.csv (date,open,...,close)."""
    ts, closes = [], []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            d = row.get("date")
            c = row.get("close")
            if not d or not c:
                continue
            try:
                t = int(datetime.fromisoformat(d).replace(
                    tzinfo=timezone.utc).timestamp())
                closes.append(float(c))
                ts.append(t)
            except (ValueError, TypeError):
                continue
    order = sorted(range(len(ts)), key=lambda i: ts[i])
    return [ts[i] for i in order], [closes[i] for i in order]


def set_features(ts: list[int], closes: list[float], sd: str
                 ) -> dict:
    """SET trend state at score date: close, 200d SMA distance, 6m/12m mom."""
    t0 = vb._ts(sd)
    i = bisect.bisect_right(ts, t0) - 1
    if i < 0:
        return {}
    close = closes[i]
    sma200 = (sum(closes[i - 199:i + 1]) / 200.0) if i >= 199 else None
    i6 = bisect.bisect_right(ts, t0 - 183 * 86400) - 1
    i12 = bisect.bisect_right(ts, t0 - 366 * 86400) - 1
    mom6 = (close / closes[i6] - 1.0) if i6 >= 0 and closes[i6] else None
    mom12 = (close / closes[i12] - 1.0) if i12 >= 0 and closes[i12] else None
    return {"set_close": close, "set_sma200": sma200,
            "set_vs_sma200": (close / sma200 - 1.0) if sma200 else None,
            "set_mom6m": mom6, "set_mom12m": mom12}


def fetch_us10y(refresh: bool) -> list[tuple[int, float]]:
    """Daily ^TNX closes (percent). Cached in data/vi-cohort-decay/."""
    path = CACHE_DIR / "us10y.json"
    if path.exists() and not refresh:
        try:
            blob = json.loads(path.read_text())
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(blob["fetched_at"])).days
            if age <= 30:
                return [(int(t), float(c)) for t, c in blob["series"]]
            print(f"us10y cache stale ({age}d) — refetching",
                  file=sys.stderr)
        except (OSError, json.JSONDecodeError, KeyError, TypeError,
                ValueError):
            pass
    now = int(time.time())
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           "%5ETNX?period1=1640000000"
           f"&period2={now}&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    d = json.load(urllib.request.urlopen(req, timeout=30))
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    series = [(int(t), float(c)) for t, c in zip(ts, closes) if c]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"series": series,
                                "fetched_at": datetime.now(
                                    timezone.utc).isoformat(),
                                "source": "yahoo ^TNX"}))
    return series


def series_at(series: list[tuple[int, float]], sd: str) -> float | None:
    ts = [t for t, _ in series]
    i = bisect.bisect_right(ts, vb._ts(sd)) - 1
    return series[i][1] if i >= 0 else None


def bot_rate_at(sd: str) -> float | None:
    d = sd
    rate = None
    for dd, r in BOT_POLICY_DECISIONS:
        if dd <= d:
            rate = r
        else:
            break
    return rate


def bot_rate_delta(sd: str, months_back: int = 6) -> float | None:
    """Policy rate now minus rate ~`months_back` months earlier."""
    import datetime as _dt
    y, m = int(sd[:4]), int(sd[5:7]) - months_back
    while m <= 0:
        m += 12
        y -= 1
    past = f"{y:04d}-{m:02d}-{sd[8:10]}"
    a, b = bot_rate_at(sd), bot_rate_at(past)
    return (a - b) if (a is not None and b is not None) else None


# ---------------------------------------------------------------- stats --

def _spearman(xs, ys):
    return vb._spearman(list(xs), list(ys))


def per_date_ic(obs: list[dict], value_key: str, fwd_key: str,
                min_n: int = MIN_PER_DATE) -> list[tuple[str, float, int]]:
    """[(date, spearman, n)] for obs rows; value_key may be 'score', a
    metric name, or 'comp:<name>' for a nested components entry."""
    def val(o):
        if value_key.startswith("comp:"):
            return (o.get("components") or {}).get(value_key[5:])
        return o.get(value_key)

    by_date: dict[str, list] = defaultdict(list)
    for o in obs:
        v = val(o)
        f = o.get(fwd_key) if not fwd_key.startswith("xs:") else None
        if fwd_key.startswith("xs:"):
            mo = fwd_key[3:]
            fv, bv = o.get(f"fwd_{mo}"), o.get(f"bench_{mo}")
            f = (fv - bv) if isinstance(fv, (int, float)) \
                and isinstance(bv, (int, float)) else None
        if isinstance(v, (int, float)) and math.isfinite(v) \
                and isinstance(f, (int, float)) and math.isfinite(f):
            by_date[o["date"]].append((v, f))
    out = []
    for d in sorted(by_date):
        rows = by_date[d]
        if len(rows) < min_n:
            continue
        s = _spearman([r[0] for r in rows], [r[1] for r in rows])
        if s is not None:
            out.append((d, s, len(rows)))
    return out


def ic_summary(series: list[tuple[str, float, int]]) -> dict:
    vals = [v for _, v, _ in series]
    if not vals:
        return {"n_dates": 0}
    sd = statistics.stdev(vals) if len(vals) > 1 else None
    mean = statistics.mean(vals)
    return {
        "n_dates": len(vals),
        "n_obs_min": min(n for _, _, n in series),
        "mean": mean,
        "median": statistics.median(vals),
        "frac_pos": sum(1 for v in vals if v > 0) / len(vals),
        "t": (mean / (sd / math.sqrt(len(vals)))) if sd else None,
        "series": [{"date": d, "ic": round(v, 4), "n": n}
                   for d, v, n in series],
    }


def rolling_mean(series: list[tuple[str, float, int]], w: int = 4
                 ) -> list[dict]:
    out = []
    for i in range(len(series)):
        lo = max(0, i - w + 1)
        vals = [v for _, v, _ in series[lo:i + 1]]
        out.append({"date": series[i][0],
                    "ic": round(series[i][1], 4),
                    "roll": round(statistics.mean(vals), 4)})
    return out


def changepoint_scan(series: list[tuple[str, float, int]]) -> dict:
    """Best two-segment split of the per-date IC series by |t| of the
    difference in means (approximate — overlapping windows)."""
    vals = [(d, v) for d, v, _ in series]
    best = None
    for i in range(3, len(vals) - 3):
        a = [v for _, v in vals[:i]]
        b = [v for _, v in vals[i:]]
        ma, mb = statistics.mean(a), statistics.mean(b)
        va = statistics.stdev(a) if len(a) > 1 else 0.0
        vb_ = statistics.stdev(b) if len(b) > 1 else 0.0
        se = math.sqrt(va * va / len(a) + vb_ * vb_ / len(b))
        t = abs(ma - mb) / se if se > 0 else 0.0
        if best is None or t > best["t"]:
            best = {"split_before": vals[i][0],
                    "pre_mean": ma, "post_mean": mb,
                    "pre_n": len(a), "post_n": len(b), "t": t}
    return best or {}


def excess_stats(rows: list[dict], fwd_key: str) -> dict:
    """Raw mean, excess (vs per-date bench) mean, raw hit rate — same
    conventions as vi-flags-backtest._stats."""
    bk = "bench_" + fwd_key.split("_")[1]
    vals, exc = [], []
    for o in rows:
        f, b = o.get(fwd_key), o.get(bk)
        if isinstance(f, (int, float)) and isinstance(b, (int, float)):
            vals.append(f)
            exc.append(f - b)
    if not vals:
        return {"n": 0}
    return {"n": len(vals), "mean": statistics.mean(vals),
            "excess_mean": statistics.mean(exc),
            "hit_rate": sum(1 for v in vals if v > 0) / len(vals)}


# ------------------------------------------------------------------ main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bt-json", default="")
    ap.add_argument("--flags-json", default="")
    ap.add_argument("--eval-json", default="")
    ap.add_argument("--set-csv", default="")
    ap.add_argument("--refresh", action="store_true",
                    help="refetch ^TNX even if cached")
    ap.add_argument("--no-fetch", action="store_true",
                    help="fail if us10y cache missing")
    ap.add_argument("--out-prefix", default="vi-cohort-decay")
    args = ap.parse_args()

    bt_path = Path(args.bt_json) if args.bt_json else \
        ROOT / "docs" / "reports" / "vi-backtest-2026-12-13.json"
    flags_path = Path(args.flags_json) if args.flags_json else \
        ROOT / "docs" / "reports" / "vi-flags-backtest-2026-12-13.json"
    eval_path = Path(args.eval_json) if args.eval_json else \
        ROOT / "docs" / "reports" / "vi-eval-2026-12-14.json"

    bt = json.loads(bt_path.read_text())
    obs_all = bt["obs"]
    obs = [o for o in obs_all if o.get("region") == "TH"]
    dates = sorted({o["date"] for o in obs})
    print(f"obs: {len(obs)} TH rows, {len(dates)} score dates "
          f"({dates[0]}..{dates[-1]})", flush=True)

    # ---------------- regime context per score date --------------------
    set_path = find_set_csv(args.set_csv or None)
    set_ts = set_cl = None
    set_meta = {"path": None}
    if set_path:
        set_ts, set_cl = load_set_index(set_path)
        set_meta = {"path": str(set_path),
                    "sha256": hashlib.sha256(
                        set_path.read_bytes()).hexdigest()[:16],
                    "n_bars": len(set_ts),
                    "last_date": datetime.fromtimestamp(
                        set_ts[-1], tz=timezone.utc).strftime("%Y-%m-%d")}
        print(f"SET index: {set_path} ({len(set_ts)} bars, "
              f"through {set_meta['last_date']})", flush=True)
    else:
        print("WARN: no set.csv found — trend regime skipped", flush=True)

    if args.no_fetch and not (CACHE_DIR / "us10y.json").exists():
        raise SystemExit("us10y cache missing and --no-fetch set")
    try:
        us10y = fetch_us10y(args.refresh)
        print(f"US10Y: {len(us10y)} daily closes "
              f"({datetime.fromtimestamp(us10y[0][0], tz=timezone.utc):%Y-%m-%d}"
              f"..{datetime.fromtimestamp(us10y[-1][0], tz=timezone.utc):%Y-%m-%d})",
              flush=True)
    except Exception as e:  # noqa: BLE001
        us10y = []
        print(f"WARN: us10y fetch failed ({e}) — rate regime partial",
              flush=True)

    # per-date valuation medians across scored TH names
    val_by_date: dict[str, dict] = {}
    for d in dates:
        rows = [o for o in obs if o["date"] == d]
        def med(key, positive_only=False):
            vals = [o[key] for o in rows
                    if isinstance(o.get(key), (int, float))
                    and (not positive_only or o[key] > 0)]
            return statistics.median(vals) if vals else None
        val_by_date[d] = {
            "med_earnings_yield": med("earnings_yield"),
            "med_fcf_yield": med("fcf_yield"),
            "med_pe": med("pe", positive_only=True),
            "med_pb": med("pb", positive_only=True),
            "med_div_yield": med("div_yield_ttm"),
            "n": len(rows),
        }
    # cheap/rich split at median of medians (across dates with data)
    ey_series = [(d, val_by_date[d]["med_earnings_yield"]) for d in dates
                 if val_by_date[d]["med_earnings_yield"] is not None]
    ey_sorted = sorted(v for _, v in ey_series)
    ey_cut = ey_sorted[len(ey_sorted) // 2] if ey_sorted else None

    regime: dict[str, dict] = {}
    for d in dates:
        r = dict(val_by_date[d])
        r["bot_rate"] = bot_rate_at(d)
        r["bot_delta_6m"] = bot_rate_delta(d)
        if us10y:
            r["us10y"] = series_at(us10y, d)
        if set_ts:
            r.update(set_features(set_ts, set_cl, d))
        regime[d] = r

    # ---------------- 1. IC by cohort quarter --------------------------
    ic = {str(mo): per_date_ic(obs, "score", f"fwd_{mo}")
          for mo in HORIZONS}
    # excess-return IC: signal = score, target = fwd minus same-date
    # equal-weight bench (paired per obs)
    ic_excess = {str(mo): per_date_ic(obs, "score", f"xs:{mo}")
                 for mo in HORIZONS}

    # ---------------- 2. regime-conditioned IC ------------------------
    def bucket(name, fn):
        """fn(date)->bucket label; per-bucket IC summaries @12m and @6m."""
        out = {}
        for mo in ("12", "6"):
            series = ic[mo]
            groups: dict[str, list] = defaultdict(list)
            for d, v, n in series:
                groups[fn(d)].append((d, v, n))
            out[f"ic{mo}"] = {k: ic_summary(rows)
                              for k, rows in sorted(groups.items())}
        return {"var": name, "buckets": out}

    def med_split(vals_by_date, dates_with_ic):
        """median of the per-date values restricted to IC dates."""
        vv = sorted(v for d, v in vals_by_date.items() if d in dates_with_ic
                    and v is not None)
        return vv[len(vv) // 2] if vv else None

    ic_dates = {d for d, _, _ in ic["12"]}
    regime_cuts = {
        "med_earnings_yield": med_split(
            {d: regime[d]["med_earnings_yield"] for d in dates}, ic_dates),
        "med_pb": med_split({d: regime[d]["med_pb"] for d in dates},
                            ic_dates),
        "us10y": med_split({d: regime[d].get("us10y") for d in dates},
                           ic_dates),
    }
    # equal-weight TH bench 12m return per date (market direction regime)
    bench12 = {}
    for d in dates:
        vals = [o["bench_12"] for o in obs
                if o["date"] == d
                and isinstance(o.get("bench_12"), (int, float))]
        if vals:
            bench12[d] = statistics.mean(vals)

    def _bench_sign(d: str, mo: int) -> str:
        vals = [o.get(f"bench_{mo}") for o in obs if o["date"] == d]
        vals = [v for v in vals if isinstance(v, (int, float))]
        if not vals:
            return "no-bench"
        return "up-mkt" if statistics.mean(vals) > 0 else "down-mkt"

    regime_results = [
        bucket("set_vs_sma200",
               lambda d: ("above" if (regime[d].get("set_vs_sma200") or 0) > 0
                          else "below")),
        bucket("set_mom6m",
               lambda d: ("pos" if (regime[d].get("set_mom6m") or 0) > 0
                          else "neg")),
        bucket("set_mom12m",
               lambda d: ("pos" if (regime[d].get("set_mom12m") or 0) > 0
                          else "neg")),
        bucket("med_ey_cheapness",
               lambda d: ("cheap" if (regime[d]["med_earnings_yield"] or 0)
                          >= (regime_cuts["med_earnings_yield"] or 0)
                          else "rich")),
        bucket("med_pb_cheapness",
               lambda d: ("cheap" if (regime[d]["med_pb"] or 9e9)
                          <= (regime_cuts["med_pb"] or 0)
                          else "rich")),
        bucket("us10y_level",
               lambda d: ("high" if (regime[d].get("us10y") or 0)
                          >= (regime_cuts["us10y"] or 0) else "low")),
        bucket("bot_delta_6m",
               lambda d: ("easing" if (regime[d].get("bot_delta_6m") or 0) < 0
                          else "tight/hold"
                          if (regime[d].get("bot_delta_6m") or 0) > 0
                          else "flat")),
        bucket("bot_level",
               lambda d: ("<=1.75" if (regime[d].get("bot_rate") or 9) <= 1.75
                          else ">1.75")),
        bucket("bench12m_sign",
               lambda d: ("up-mkt" if (bench12.get(d) or 0) > 0
                          else "down-mkt" if d in bench12
                          else "no-fwd12")),
        bucket("bench6m_sign",
               lambda d: _bench_sign(d, 6)),
    ]

    # ---------------- 3. component attribution ------------------------
    comp_ic = {}
    for comp in COMPONENTS:
        comp_ic[comp] = {
            "12": per_date_ic(obs, f"comp:{comp}", "fwd_12"),
            "6": per_date_ic(obs, f"comp:{comp}", "fwd_6"),
            "3": per_date_ic(obs, f"comp:{comp}", "fwd_3"),
        }
    # period split: pre-2025 = score dates < 2025-01-01
    def period_of(d):
        return "pre2025" if d < "2025-01-01" else "y2025+"

    comp_by_period = {}
    for comp in COMPONENTS:
        for mo in ("12", "6", "3"):
            groups: dict[str, list] = defaultdict(list)
            for d, v, n in comp_ic[comp][mo]:
                groups[period_of(d)].append((d, v, n))
            comp_by_period[f"{comp}@{mo}m"] = {
                k: ic_summary(v) for k, v in groups.items()}

    # total-score IC by period (the headline decay measure)
    ic_by_period = {}
    for mo in ("12", "6", "3"):
        groups: dict[str, list] = defaultdict(list)
        for d, v, n in ic[mo]:
            groups[period_of(d)].append((d, v, n))
        ic_by_period[mo] = {k: ic_summary(v) for k, v in groups.items()}

    # raw metric ICs by period (12m) — which raw drivers died
    metric_ic_period = {}
    for m in TRACKED_METRICS:
        ser = per_date_ic(obs, m, "fwd_12")
        groups: dict[str, list] = defaultdict(list)
        for d, v, n in ser:
            groups[period_of(d)].append((d, v, n))
        metric_ic_period[m] = {k: ic_summary(v) for k, v in groups.items()}

    # ---------------- 4. forensic flags -------------------------------
    flags = {"available": False}
    if flags_path.exists():
        fd = json.loads(flags_path.read_text())
        frows = {(r["sym"], r["date"]): r for r in fd["rows"]}
        joined = []
        for o in obs:
            fr = frows.get((o["sym"], o["date"]))
            if fr is None:
                continue
            row = dict(o)
            row["flag_count"] = fr.get("flag_count", 0)
            row["worst_severity"] = fr.get("worst_severity", "none")
            row["_flagged"] = (fr.get("flag_count") or 0) >= 1
            joined.append(row)
        flags["available"] = True
        flags["n_joined"] = len(joined)

        def flag_group(rows, key):
            groups: dict[str, list] = defaultdict(list)
            for r in rows:
                groups[key(r)].append(r)
            return {str(k): {h: excess_stats(v, h)
                             for h in ("fwd_12", "fwd_6")}
                    for k, v in sorted(groups.items(), key=lambda kv: str(kv[0]))}

        flags["by_flagged"] = flag_group(
            joined, lambda r: "flagged" if r["_flagged"] else "clean")
        flags["by_period_flagged"] = {}
        for per in ("pre2025", "y2025+"):
            sub = [r for r in joined if period_of(r["date"]) == per]
            flags["by_period_flagged"][per] = flag_group(
                sub, lambda r: "flagged" if r["_flagged"] else "clean")
        flags["by_period_severity"] = {}
        for per in ("pre2025", "y2025+"):
            sub = [r for r in joined if period_of(r["date"]) == per]
            flags["by_period_severity"][per] = flag_group(
                sub, lambda r: r["worst_severity"])
        # top-score half per date (gating question)
        by_date: dict[str, list] = defaultdict(list)
        for r in joined:
            if isinstance(r.get("score"), (int, float)):
                by_date[r["date"]].append(r)
        top = []
        for d, rs in by_date.items():
            rs.sort(key=lambda r: r["score"], reverse=True)
            top.extend(rs[: max(1, len(rs) // 2)])
        flags["top_half"] = {
            "overall": {h: excess_stats(top, h)
                        for h in ("fwd_12", "fwd_6")},
            "by_period": {},
        }
        for per in ("pre2025", "y2025+"):
            sub = [r for r in top if period_of(r["date"]) == per]
            flags["top_half"]["by_period"][per] = flag_group(
                sub, lambda r: "flagged" if r["_flagged"] else "clean")
        # per-flag dose by period (fwd_12 excess)
        FLAG_NAMES = [k[5:] for k in joined[0] if k.startswith("flag_")
                      ] if joined else []
        # flag_<name> fields live on flags rows, not obs — rebuild:
        frows_by_key = frows
        per_flag = {}
        for fn in ["accruals_gap", "fcf_conversion", "wc_drift",
                   "div_coverage", "leverage_trend", "earnings_volatility"]:
            groups: dict[str, list] = defaultdict(list)
            for r in joined:
                fr = frows_by_key.get((r["sym"], r["date"])) or {}
                isf = bool(fr.get(f"flag_{fn}"))
                groups[(period_of(r["date"]),
                        "flag" if isf else "clean")].append(r)
            per_flag[fn] = {
                f"{per}|{g}": {"fwd_12": excess_stats(v, "fwd_12")}
                for (per, g), v in sorted(groups.items())}
        flags["per_flag_period"] = per_flag

    # ---------------- assemble payload --------------------------------
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "inputs": {
            "bt_json": str(bt_path),
            "bt_generated": bt.get("generated_at"),
            "flags_json": str(flags_path) if flags_path.exists() else None,
            "set_csv": set_meta,
            "us10y": {"n": len(us10y),
                      "last": us10y[-1][1] if us10y else None},
            "bot_rate_source": "BOT MPC decision table xlsx "
                               "(fetched 2026-12-15)",
        },
        "n_obs_th": len(obs), "dates": dates,
        "regime_cuts": regime_cuts,
        "regime_by_date": regime,
        "ic_by_horizon": {mo: ic_summary(ic[mo]) for mo in ic},
        "ic_by_period": ic_by_period,
        "ic_excess_by_horizon": {mo: ic_summary(ic_excess[mo])
                                 for mo in ic_excess},
        "ic12_rolling4": rolling_mean(ic["12"], 4),
        "changepoint_ic12": changepoint_scan(ic["12"]),
        "changepoint_ic6": changepoint_scan(ic["6"]),
        "regime_conditioned_ic12": regime_results,
        "component_ic": {c: {mo: ic_summary(comp_ic[c][mo])
                             for mo in ("12", "6", "3")}
                         for c in COMPONENTS},
        "component_ic_by_period": comp_by_period,
        "metric_ic_by_period_12m": metric_ic_period,
        "flags": flags,
        # raw per-date ICs for the report tables
        "per_date_ic12": ic["12"],
        "per_date_ic6": ic["6"],
        "per_date_ic3": ic["3"],
        "per_date_component_ic12": {
            c: comp_ic[c]["12"] for c in COMPONENTS},
        "per_date_component_ic6": {
            c: comp_ic[c]["6"] for c in COMPONENTS},
        "per_date_component_ic3": {
            c: comp_ic[c]["3"] for c in COMPONENTS},
        "verdict": VERDICT_MD,
    }

    stamp = datetime.now().strftime("%Y-%m-%d")
    json_path = REPORT_DIR / f"{args.out_prefix}-{stamp}.json"
    md_path = REPORT_DIR / f"{args.out_prefix}-{stamp}.md"
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, indent=1, default=str))
    write_markdown(md_path, payload)
    print(f"wrote {json_path}\nwrote {md_path}")
    return 0


# ------------------------------------------------------------- markdown --

VERDICT_MD = (
    "**Structural decay of the composite score — recommend a scoring "
    "change (drop the dead quality pillars), not retirement.**\n\n"
    "- **Cliff, not gradual.** IC12 was positive on all 11 pre-2025 "
    "score dates (mean +0.217, weakest +0.08), then +0.15 / -0.05 / "
    "+0.08 on the three 2025 cohorts; at 6m the 2025-12 and 2026-03 "
    "dates are negative (-0.07, -0.03). Best two-segment split sits "
    "at entries from ~2025-06 onward (6m |t|=2.5; 12m weaker, only "
    "4 post-split dates).\n"
    "- **No market regime separates it.** IC is statistically "
    "indistinguishable above/below the SET 200d, on positive vs "
    "negative 6m index momentum, in cheap vs rich valuation regimes "
    "(median earnings-yield or P/B), in up vs down 6m markets, and "
    "across US10Y levels. The only separator — BOT policy rate "
    "<=1.75% / 6m easing — is calendar-collinear with the post-2024 "
    "sample (the cutting cycle began 2024-10), so 'regime-conditional "
    "vs structural' is not identifiable from these 18 dates alone.\n"
    "- **Component attribution resolves the ambiguity.** The decay "
    "is entirely the quality pillars: valuation IC12 0.209->0.245, "
    "owner/dividends 0.226->0.220, balance_sheet 0.145->0.176 — all "
    "held or improved through 2025+ — while profitability "
    "0.017->-0.175, moat 0.024->-0.219 and consistency ~0->-0.10 "
    "collapsed. The composite fell because 3 of 6 components turned "
    "actively harmful and diluted a still-working value/dividend "
    "core.\n"
    "- **Cross-check (vi-eval-2026-12-14):** vi-v1-no-quality IC12 "
    "2025 = +0.29 with +13.3% net excess CAGR (best risk-adjusted "
    "row), dividend-owner +0.22, valuation-only +0.28 — while the "
    "composite vi-v1 prints +0.06. The edge did not die; it "
    "concentrated.\n"
    "- **Forensic flags do not predict underperformance.** Flagged "
    "names beat clean names on excess returns in BOTH periods — "
    "2025+: flagged +12.4% vs clean +2.6% (top-score half +23.9% vs "
    "+6.9%). Flags concentrate in the cheap/distressed cohort that "
    "is doing the work — do not use them as a gate.\n"
    "- **Recommendation:** adopt the no-quality weighting "
    "(balance_sheet + owner + valuation; vi-v1-no-quality spec) for "
    "the paper-trade score, or zero-weight profitability/"
    "consistency/moat pending re-validation. Retirement path only "
    "if the surviving core also decays: kill criterion = 2 "
    "consecutive quarterly refreshes with core-sleeve IC <= 0 at "
    "6m/12m.\n"
)


def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def _pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%"


def write_markdown(path: Path, p: dict) -> None:
    L = []
    L.append(f"# VI cohort-decay study — regime vs structural "
             f"({p['generated_at'][:10]})\n")
    L.append(f"TH obs panel: {p['n_obs_th']} scored name-dates over "
             f"{len(p['dates'])} quarterly score dates "
             f"({p['dates'][0]}..{p['dates'][-1]}), PIT fundamentals "
             f"(150d lag) from `vi-backtest.py`. Score->forward-return "
             f"Spearman per date; regimes from SET index bars, universe "
             f"valuation medians, BOT policy rate and US 10Y (^TNX).\n")
    L.append("Machine-readable companion: "
             f"`{path.with_suffix('.json').name}`. Generator: "
             "`scripts/trading/vi/vi-cohort-decay.py`.\n")

    # ---- per-date IC table ----
    L.append("## 1. IC by cohort quarter (score -> fwd return, TH)\n")
    L.append("| score date | n | IC 3m | IC 6m | IC 12m | SET vs 200d | "
             "SET 6m mom | med EY | US10Y | BOT rate |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    ic3 = {d: v for d, v, n in p["per_date_ic3"]}
    ic6 = {d: v for d, v, n in p["per_date_ic6"]}
    ic12 = {d: v for d, v, n in p["per_date_ic12"]}
    nn12 = {d: n for d, v, n in p["per_date_ic12"]}
    for d in p["dates"]:
        r = p["regime_by_date"].get(d) or {}
        L.append(
            f"| {d} | {nn12.get(d, '—')} | {_f(ic3.get(d))} | "
            f"{_f(ic6.get(d))} | {_f(ic12.get(d))} | "
            f"{_pct(r.get('set_vs_sma200'))} | {_pct(r.get('set_mom6m'))} | "
            f"{_f(r.get('med_earnings_yield'), 3)} | "
            f"{_f(r.get('us10y'), 2)} | {_f(r.get('bot_rate'), 2)} |")
    s12 = p["ic_by_horizon"]["12"]
    L.append(f"\n12m: mean {_f(s12.get('mean'))} over "
             f"{s12.get('n_dates')} dates, frac+ "
             f"{_pct(s12.get('frac_pos'))}, t={_f(s12.get('t'), 1)}. "
             f"Excess-return IC (fwd minus equal-weight bench): mean "
             f"{_f(p['ic_excess_by_horizon']['12'].get('mean'))}.\n")
    ibp = p.get("ic_by_period") or {}
    L.append("\nTotal-score IC by period (mean per-date Spearman):\n")
    L.append("| horizon | pre-2025 | 2025+ |")
    L.append("|---|---|---|")
    for mo in ("12", "6", "3"):
        per = ibp.get(mo) or {}
        a = (per.get("pre2025") or {}).get("mean")
        b = (per.get("y2025+") or {}).get("mean")
        na = (per.get("pre2025") or {}).get("n_dates", "—")
        nb = (per.get("y2025+") or {}).get("n_dates", "—")
        L.append(f"| {mo}m | {_f(a)} (n={na}) | {_f(b)} (n={nb}) |")
    cp = p.get("changepoint_ic12") or {}
    if cp:
        L.append(f"Best two-segment split of the 12m IC series: before "
                 f"{cp.get('split_before')} (mean {_f(cp.get('pre_mean'))}, "
                 f"n={cp.get('pre_n')}) vs after (mean "
                 f"{_f(cp.get('post_mean'))}, n={cp.get('post_n')}), "
                 f"|t|={_f(cp.get('t'), 2)}.\n")

    # ---- regime conditioned ----
    L.append("\n## 2. IC conditioned on regime\n")
    L.append("| regime var | bucket | IC12 dates | IC12 mean | IC12 frac+ | "
             "IC6 dates | IC6 mean | IC6 frac+ |")
    L.append("|---|---|---|---|---|---|---|---|")
    for rc in p["regime_conditioned_ic12"]:
        keys = sorted(set((rc.get("buckets") or {}).get("ic12", {}))
                      | set((rc.get("buckets") or {}).get("ic6", {})))
        for b in keys:
            s12 = ((rc.get("buckets") or {}).get("ic12") or {}).get(b) or {}
            s6 = ((rc.get("buckets") or {}).get("ic6") or {}).get(b) or {}
            if not s12.get("n_dates") and not s6.get("n_dates"):
                continue
            L.append(f"| {rc['var']} | {b} | {s12.get('n_dates','—')} | "
                     f"{_f(s12.get('mean'))} | {_pct(s12.get('frac_pos'))} | "
                     f"{s6.get('n_dates','—')} | {_f(s6.get('mean'))} | "
                     f"{_pct(s6.get('frac_pos'))} |")

    # ---- component attribution ----
    L.append("\n## 3. Component attribution — mean per-date IC vs fwd "
             "return\n")
    L.append("| component | IC12 pre | IC12 2025+ | IC6 pre | IC6 2025+ | "
             "IC3 pre | IC3 2025+ |")
    L.append("|---|---|---|---|---|---|---|")
    for comp in COMPONENTS:
        cb = p["component_ic_by_period"]
        cells = []
        for mo in ("12", "6", "3"):
            for per in ("pre2025", "y2025+"):
                s = (cb.get(f"{comp}@{mo}m") or {}).get(per) or {}
                cells.append(f"{_f(s.get('mean'))} (n={s.get('n_dates','—')})")
        L.append(f"| {comp} | " + " | ".join(cells) + " |")
    L.append("\nRaw-metric IC12 by period (mean per-date Spearman):\n")
    L.append("| metric | pre-2025 | 2025+ |")
    L.append("|---|---|---|")
    for m, per in (p.get("metric_ic_by_period_12m") or {}).items():
        a = (per.get("pre2025") or {}).get("mean")
        b = (per.get("y2025+") or {}).get("mean")
        if a is None and b is None:
            continue
        L.append(f"| {m} | {_f(a)} | {_f(b)} |")

    # per-date component IC table (compact)
    comp_lookup = {c: {d: v for d, v, _ in p["per_date_component_ic12"][c]}
                   for c in COMPONENTS}
    L.append("\nPer-date component IC (12m):\n")
    hdr = "| date | " + " | ".join(COMPONENTS) + " | total |"
    L.append(hdr)
    L.append("|---|" + "---|" * (len(COMPONENTS) + 1))
    for d, v, n in p["per_date_ic12"]:
        cells = [(f"{comp_lookup[c][d]:+.2f}" if d in comp_lookup[c]
                  else "—") for c in COMPONENTS]
        L.append(f"| {d} | " + " | ".join(cells) + f" | {v:+.2f} |")

    # ---- flags ----
    fl = p.get("flags") or {}
    if fl.get("available"):
        L.append("\n## 4. Forensic flags vs forward returns\n")
        L.append(f"Joined {fl.get('n_joined')} obs. Excess = fwd minus "
                 "equal-weight TH bench, paired per obs.\n")
        L.append("| period | group | n | fwd12 mean | fwd12 excess | "
                 "hit | fwd6 excess |")
        L.append("|---|---|---|---|---|---|---|")
        for per, gs in (fl.get("by_period_flagged") or {}).items():
            for g, hs in gs.items():
                s12, s6 = hs.get("fwd_12") or {}, hs.get("fwd_6") or {}
                L.append(f"| {per} | {g} | {s12.get('n','—')} | "
                         f"{_pct(s12.get('mean'))} | "
                         f"{_pct(s12.get('excess_mean'))} | "
                         f"{_pct(s12.get('hit_rate'))} | "
                         f"{_pct(s6.get('excess_mean'))} |")
        th = fl.get("top_half") or {}
        L.append("\nTop-score half per date (gating question):\n")
        L.append("| period | group | n | fwd12 excess |")
        L.append("|---|---|---|---|")
        for per, gs in ((th.get("by_period") or {}).items()):
            for g, hs in gs.items():
                s12 = (hs.get("fwd_12") or {})
                L.append(f"| {per} | {g} | {s12.get('n','—')} | "
                         f"{_pct(s12.get('excess_mean'))} |")

    # ---- verdict (authored analysis for this study) ----
    L.append("\n## 5. Verdict\n")
    L.append(VERDICT_MD)

    L.append("\n## Caveats\n"
             "- Same inherited biases as vi-backtest: survivorship universe, "
             "Yahoo as-reported fundamentals, overlapping forward windows "
             "(per-date IC t-stats optimistic; treat means + sign counts "
             "as primary).\n"
             "- 'med_ey_cheapness' splits dates at the median of per-date "
             "median earnings yield — a valuation-regime proxy, not a "
             "traded P/IV (IV is not in the obs panel).\n"
             "- BOT policy rate and US10Y are slow-moving; with ~14 IC "
             "dates the regime buckets hold only ~7 dates each — "
             "directional evidence, not proof.\n"
             "- 2026 score dates have no 12m forward yet; the '2025+' "
             "bucket at 12m is 3 dates (2025-03/06/09). 6m horizon "
             "extends coverage to 2026-03.\n")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
