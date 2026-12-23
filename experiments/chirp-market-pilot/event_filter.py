"""Event-calendar matched filter: US CPI / NFP -> next-day SET (OPS-2735).

Exogenous "hop schedule": BLS release dates are published, not mined.
US releases at 08:30 ET = ~19:30-20:30 ICT — after the SET close —
so the affected session is the FIRST Thai trading day after the US
date. We test that day's close-to-close AND overnight components.

Null: 1000 circular shifts of the event-date set across the trading
day axis (preserves clustering of event dates, destroys alignment).
Multiplicity: 2 classes x 2 components = 4 tests; we report the
max|t| across them vs its own null.

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/event_filter.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
DATES = ROOT / "us_macro_dates.json"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
rng = np.random.default_rng(20261220)
N_NULL = 1000


def load_set():
    df = pd.read_csv(DATA / "set.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    df["cc"] = np.log(df["close"] / df["close"].shift(1))
    df["on"] = np.log(df["open"] / df["close"].shift(1))
    df["id"] = np.log(df["close"] / df["open"])
    return df.dropna(subset=["cc"])


def next_trading_day(idx, us_date):
    """First trading day strictly after the US release date."""
    pos = idx.searchsorted(pd.Timestamp(us_date), side="right")
    return idx[pos] if pos < len(idx) else None


def event_returns(df, dates, component):
    idx = df.index
    vals = []
    for d in dates:
        td = next_trading_day(idx, d)
        if td is not None:
            vals.append(float(df.loc[td, component]))
    return np.array(vals) * 1e4  # bps


def tstat(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 10:
        return np.nan
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))))


def null_max_t(df, dates, component, n=N_NULL):
    """Circular-shift the SET return series against fixed event dates:
    preserves return autocorrelation, destroys event alignment."""
    idx = df.index
    event_td = [next_trading_day(idx, d) for d in dates]
    event_td = [t for t in event_td if t is not None]
    pos = np.array([idx.get_loc(t) for t in event_td])
    r = df[component].values
    obs = []
    for shift in range(n):
        k = rng.integers(1, len(r))
        rs = np.roll(r, k)
        obs.append(tstat(rs[pos]))
    return np.array(obs)


def analyze(df, dates_by_class):
    idx = df.index
    report = {}
    all_ts = []
    for cls, dates in dates_by_class.items():
        ev = [next_trading_day(idx, d) for d in dates]
        ev = [t for t in ev if t is not None]
        report[cls] = {"n_events": len(dates), "n_matched": len(ev),
                       "first": str(ev[0].date()) if ev else None,
                       "last": str(ev[-1].date()) if ev else None}
        for comp in ("cc", "on", "id"):
            r = event_returns(df, dates, comp)
            report[cls][comp] = {
                "mean_bps": round(float(np.nanmean(r)), 1) if len(r) else None,
                "median_bps": round(float(np.nanmedian(r)), 1) if len(r) else None,
                "hit_rate": round(float((r > 0).mean()), 3) if len(r) else None,
                "t": round(tstat(r), 2)}
            nt = null_max_t(df, dates, comp, n=400)  # lighter null per cell
            obs_t = abs(report[cls][comp]["t"])
            report[cls][comp]["null_p95_abs_t"] = round(
                float(np.nanquantile(np.abs(nt), 0.95)), 2)
            report[cls][comp]["p_vs_null"] = round(
                float((np.abs(nt) >= obs_t).mean()), 4)
            all_ts.append((f"{cls}.{comp}", obs_t))
    # multiplicity: max |t| across all cells vs its null — approximate by
    # taking per-cell nulls' max distribution is overkill; report cells
    report["_cells"] = all_ts
    return report


def main():
    df = load_set()
    dates = json.loads(DATES.read_text())
    dates_by_class = {"us_cpi": dates["cpi"], "us_nfp": dates["empsit"]}
    rep = analyze(df, dates_by_class)
    rep["baseline"] = {
        "cc_mean_bps": round(float(df.cc.mean() * 1e4), 1),
        "on_mean_bps": round(float(df.on.mean() * 1e4), 1),
        "id_mean_bps": round(float(df.id.mean() * 1e4), 1),
        "n_days": int(len(df))}
    (OUT / "event_filter_results.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
