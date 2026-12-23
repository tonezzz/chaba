"""Chirp-direction expansion (OPS-2735 follow-ups).

A) Cross-asset lead-lag NETWORK scan — the coherent-integration analogue.
   Pairwise corr at lags -5..+5 across the daily panel; circular-shift
   null on the best lag per ordered pair.

B) Monday anomaly decomposition — overnight (prev close -> open) vs
   intraday (open -> close) components, plus a 2020+ recency check.

Caveat: daily closes are non-synchronous across exchanges (SET ~16:30
ICT, US ~04:00-05:00 ICT next day, Europe ~18:00-19:00 ICT) so
"lead-lag" at daily horizon mixes timezone mechanics with real
predictability. Reported as hypothesis generation.

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/expand_scan.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "gold-thb-usd-causality" / "data"
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
rng = np.random.default_rng(20261219)
N_NULL = 500
MAX_LAG = 5

PANEL = {
    "set": "set.csv", "set50": "set50.csv", "xau": "xau_usd.csv",
    "usdtthb": "usd_thb.csv", "usdeur": "usd_eur.csv", "mai": "mai.csv",
}


def load(fname, col="close"):
    df = pd.read_csv(DATA / fname, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    return df[col].astype(float) if col in df else None


def logret(s):
    return np.log(s / s.shift(1)).dropna()


# ---------------------------------------------------------------- A. network
def lag_corr(a, b, lag):
    """corr(a[t], b[t+lag]); lag>0 => a leads b."""
    if lag >= 0:
        x, y = a.values[:-lag or None], b.values[lag:]
    else:
        x, y = a.values[-lag:], b.values[:lag]
    m = min(len(x), len(y))
    x, y = x[:m], y[:m]
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 100:
        return np.nan
    return float(np.corrcoef(x[ok], y[ok])[0, 1])


def pair_scan(a, b):
    corrs = {l: lag_corr(a, b, l) for l in range(-MAX_LAG, MAX_LAG + 1)}
    best_lag = max(corrs, key=lambda l: abs(corrs[l]))
    obs = corrs[best_lag]
    # null: circular shift of b, recompute best-lag corr
    null = np.empty(N_NULL)
    nb = len(b)
    bv = b.values
    for i in range(N_NULL):
        rb = pd.Series(np.roll(bv, rng.integers(1, nb)), index=b.index)
        null[i] = lag_corr(a, rb, best_lag)
    p = float((np.abs(null) >= abs(obs)).mean())
    return {"best_lag": best_lag, "corr": round(obs, 4),
            "p": round(p, 4),
            "null_p95": round(float(np.quantile(np.abs(null), 0.95)), 4),
            "corrs": {str(k): round(v, 4) for k, v in corrs.items()}}


def network():
    series = {}
    for name, f in PANEL.items():
        try:
            s = load(f)
            if s is not None and len(s) > 500:
                series[name] = logret(s)
        except Exception:
            pass
    names = list(series)
    rets = pd.concat(series, axis=1).dropna()
    print("aligned panel:", len(rets), "rows,", names,
          rets.index.min().date(), "->", rets.index.max().date())
    out = {"n": int(len(rets)), "pairs": {}}
    for i, a in enumerate(names):
        for b in names:
            if a == b:
                continue
            key = f"{a}_leads_{b}"
            out["pairs"][key] = pair_scan(rets[a], rets[b])
            print(key, out["pairs"][key]["best_lag"],
                  out["pairs"][key]["corr"], "p=", out["pairs"][key]["p"],
                  flush=True)
    return out


# ---------------------------------------------------------------- B. Monday decomp
def monday_decomp():
    df = pd.read_csv(DATA / "set.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    df["overnight"] = np.log(df["open"] / df["close"].shift(1))
    df["intraday"] = np.log(df["close"] / df["open"])
    df["dow"] = df.index.day_of_week
    df = df.dropna(subset=["overnight", "intraday"])

    def cell_means(sub):
        g = sub.groupby("dow")[["overnight", "intraday"]].mean() * 1e4
        return {int(d): {"overnight_bps": round(r.overnight, 1),
                         "intraday_bps": round(r.intraday, 1),
                         "n": int((sub.dow == d).sum())}
                for d, r in g.iterrows()}

    full = cell_means(df)
    recent = cell_means(df[df.index >= "2020-01-01"])
    # where does Monday's -18bps live?
    mon = df[df.dow == 0]
    oth = df[df.dow != 0]
    verdict = {
        "monday_overnight_bps": round(mon.overnight.mean() * 1e4, 1),
        "monday_intraday_bps": round(mon.intraday.mean() * 1e4, 1),
        "other_overnight_bps": round(oth.overnight.mean() * 1e4, 1),
        "other_intraday_bps": round(oth.intraday.mean() * 1e4, 1),
    }
    # simple t on the difference-in-differences (intraday mon vs oth)
    from math import sqrt
    def tdiff(a, b):
        return (a.mean() - b.mean()) / sqrt(a.var(ddof=1)/len(a) +
                                           b.var(ddof=1)/len(b))
    verdict["mon_minus_oth_intraday_t"] = round(tdiff(mon.intraday, oth.intraday), 2)
    verdict["mon_minus_oth_overnight_t"] = round(tdiff(mon.overnight, oth.overnight), 2)
    return {"by_dow_full": full, "by_dow_2020plus": recent,
            "monday_decomposition": verdict}


def main():
    report = {"A_network": network(), "B_monday": monday_decomp()}
    (OUT / "expand_scan_results.json").write_text(json.dumps(report, indent=2))
    print("\n== Monday decomposition ==")
    print(json.dumps(report["B_monday"]["monday_decomposition"], indent=1))
    print("\n== Network: strongest |corr| pairs ==")
    pairs = report["A_network"]["pairs"]
    top = sorted(pairs.items(), key=lambda kv: -abs(kv[1]["corr"]))[:15]
    for k, v in top:
        print(f"  {k}: lag={v['best_lag']} corr={v['corr']} p={v['p']}")


if __name__ == "__main__":
    main()
