"""Chirp / matched-filter pilot on daily market data (OPS-2735).

Voyager lesson: a signal buried under the noise floor becomes visible only
when correlated against a *known structure* (the hop schedule). Markets have
no shared code, so the "schedule" must be hypothesized: calendar cycles,
cross-asset lead-lag, periodic folding.

Tests:
  A. Synthetic validation — inject a weak scheduled pattern into Gaussian
     noise at the same volatility as SET daily returns; show raw SNR < 1
     but matched filter recovers it (z >> 5). Proves the machinery.
  B. Calendar matched filters on SET index: day-of-week and turn-of-month.
  C. Periodic folding (the pulsar-astronomy analogue of chirp search):
     fold daily returns at periods 2..120 days, score folded profiles vs
     a circular-shift null.
  D. Cross-asset lead-lag matched filter: XAU/USD and USD/THB returns vs
     SET returns at lags -5..+5, empirical p from circular shifts.

Run:
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/chirp-market-pilot/pilot.py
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
N_SHUFFLE = 1000


def load_daily(fname, close_col="close"):
    df = pd.read_csv(DATA / fname, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    return df[close_col].astype(float)


def log_returns(s):
    return np.log(s / s.shift(1)).dropna()


def tstat(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 3 or x.std(ddof=1) == 0:
        return np.nan
    return x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))


def circ_shift_null(x, y, stat_fn, n=N_SHUFFLE):
    """Empirical p-value: circularly shift y (preserves autocorr) and
    recompute stat. Returns (observed, p95_null, p_value)."""
    obs = stat_fn(x, y)
    null = np.empty(n)
    n_ = len(y)
    for i in range(n):
        k = rng.integers(1, n_)
        null[i] = stat_fn(x, np.roll(y, k))
    p = float((np.abs(null) >= abs(obs)).mean())
    return float(obs), float(np.quantile(np.abs(null), 0.95)), p


# ---------------------------------------------------------------- A. synthetic
def synth_chirp_demo():
    """A 'chirp' analog for daily data: a deterministic schedule — every
    7th day carries +mu, all other days pure noise. mu chosen so the
    unconditional mean is undetectable (t<2) but the matched filter
    (comparing scheduled vs unscheduled days) is overwhelming."""
    n = 6500
    sigma = 0.0105  # ~ SET daily vol
    period = 7
    mu = 0.004      # +40bps on schedule days; unconditional mean ~5.7bps
    sched = np.zeros(n, bool)
    sched[::period] = True
    noise = rng.normal(0, sigma, n)
    r = noise + sched * mu

    # naive: is the whole series' mean nonzero?
    naive_t = tstat(r)
    # matched filter: scheduled vs unscheduled
    a, b = r[sched], r[~sched]
    diff = a.mean() - b.mean()
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    mf_t = diff / se
    # scan periods 2..30 — best matched filter anywhere
    best = []
    for p in range(2, 31):
        m = np.zeros(n, bool)
        m[::p] = True
        aa, bb = r[m], r[~m]
        se_p = np.sqrt(aa.var(ddof=1) / len(aa) + bb.var(ddof=1) / len(bb))
        best.append((p, (aa.mean() - bb.mean()) / se_p))
    best.sort(key=lambda t: -abs(t[1]))
    return {
        "n": n, "period": period, "mu_bps": mu * 1e4,
        "unconditional_mean_t": round(naive_t, 2),
        "matched_filter_t_at_true_period": round(mf_t, 1),
        "matched_filter_t_at_wrong_periods_top3":
            [(p, round(t, 1)) for p, t in best[:3]],
        "snr_per_event_db": round(20 * np.log10(mu / sigma), 1),
    }


# ---------------------------------------------------------------- B. calendar
def calendar_filters(r):
    r = r.copy()
    r.index = pd.DatetimeIndex(r.index)
    dow = r.groupby(r.index.day_of_week)
    dow_tab = pd.DataFrame({
        "n": dow.size(),
        "mean_bps": dow.mean() * 1e4,
        "t": dow.apply(lambda x: tstat(x.values)),
    })
    # turn-of-month: last 1 and first 1 trading day of each month
    df = pd.DataFrame({"r": r})
    df["ym"] = df.index.to_period("M")
    df["dom"] = df.groupby("ym").cumcount()
    df["ndays"] = df.groupby("ym")["r"].transform("size")
    tom_first = df[df["dom"] == 0]["r"]
    tom_last = df[df["dom"] == df["ndays"] - 1]["r"]
    return {
        "day_of_week": dow_tab.round(2).to_dict("index"),
        "turn_of_month_first_day": {
            "n": int(len(tom_first)), "mean_bps": round(tom_first.mean() * 1e4, 2),
            "t": round(tstat(tom_first.values), 2)},
        "turn_of_month_last_day": {
            "n": int(len(tom_last)), "mean_bps": round(tom_last.mean() * 1e4, 2),
            "t": round(tstat(tom_last.values), 2)},
        "all_days_mean_bps": round(r.mean() * 1e4, 2),
    }


# ---------------------------------------------------------------- C. folding
def fold_scan(r, periods=range(2, 121)):
    """Epoch folding: for each candidate period p, average returns into p
    phase bins; score = max |bin mean| / SE under circular-shift null."""
    x = np.asarray(r, float)
    n = len(x)
    sig = x.std(ddof=1)
    results = []
    # precompute null once per period is expensive; use analytic SE and a
    # modest null for the top candidates only.
    scored = []
    for p in periods:
        if p >= n // 10:
            break
        k = n // p
        phase = np.arange(n) % p
        sums = np.bincount(phase, weights=x, minlength=p)
        cnts = np.bincount(phase, minlength=p)
        means = sums / cnts
        # score: peak bin deviation in units of per-bin SE
        se = sig / np.sqrt(cnts.mean())
        z = np.abs(means - x.mean()).max() / se
        scored.append((p, float(z), float(means.max() * 1e4),
                       float(means.min() * 1e4)))
    scored.sort(key=lambda t: -t[1])
    # null for top 10 periods via circular shift of phase assignment
    nulls = []
    for p, z_obs, *_ in scored[:10]:
        null = np.empty(N_SHUFFLE)
        for i in range(N_SHUFFLE):
            k = rng.integers(1, n)
            xs = np.roll(x, k)
            phase = np.arange(n) % p
            sums = np.bincount(phase, weights=xs, minlength=p)
            cnts = np.bincount(phase, minlength=p)
            means = sums / cnts
            se = sig / np.sqrt(cnts.mean())
            null[i] = np.abs(means - xs.mean()).max() / se
        pval = float((null >= z_obs).mean())
        nulls.append({"period": p, "z": round(z_obs, 2),
                      "p_value": pval,
                      "null_p95": round(float(np.quantile(null, 0.95)), 2)})
    return {"top_periods": scored[:10], "with_null": nulls}


# ---------------------------------------------------------------- D. lead-lag
def leadlag(r_a, r_b, max_lag=5):
    """corr(r_a[t], r_b[t+lag]) — lag>0 means a leads b."""
    out = {}
    for lag in range(-max_lag, max_lag + 1):
        if lag >= 0:
            a, b = r_a.values[:-lag or None], r_b.values[lag:]
        else:
            a, b = r_a.values[-lag:], r_b.values[:lag]
        m = min(len(a), len(b))
        a, b = a[:m], b[:m]
        ok = np.isfinite(a) & np.isfinite(b)
        c = float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 30 else np.nan
        out[lag] = round(c, 4)
    return out


def leadlag_null(r_a, r_b, lag, n=N_SHUFFLE):
    obs = leadlag(r_a, r_b, max_lag=lag)[lag]
    null = np.empty(n)
    nb = len(r_b)
    for i in range(n):
        k = rng.integers(1, nb)
        rb = pd.Series(np.roll(r_b.values, k), index=r_b.index)
        null[i] = leadlag(r_a, rb, max_lag=lag)[lag]
    p = float((np.abs(null) >= abs(obs)).mean())
    return obs, float(np.quantile(np.abs(null), 0.95)), p


def main():
    setp = load_daily("set.csv")
    xau = load_daily("xau_usd.csv")
    thb = load_daily("usd_thb.csv")
    set50 = load_daily("set50.csv")

    r_set = log_returns(setp)
    r_xau = log_returns(xau)
    r_thb = log_returns(thb)
    r_50 = log_returns(set50)

    # align on common trading dates
    common = r_set.index.intersection(r_xau.index).intersection(r_thb.index)
    r_set_a = r_set.loc[common]
    r_xau_a = r_xau.loc[common]
    r_thb_a = r_thb.loc[common]

    report = {"data": {
        "set_rows": int(len(r_set)), "set_range": [str(r_set.index[0].date()),
        str(r_set.index[-1].date())],
        "aligned_rows": int(len(common)),
        "set_daily_vol_bps": round(r_set.std() * 1e4, 1),
    }}

    report["A_synthetic_chirp"] = synth_chirp_demo()
    report["B_calendar_SET"] = calendar_filters(r_set)
    report["B_calendar_SET50"] = calendar_filters(r_50)
    report["C_period_fold_SET"] = fold_scan(r_set_a.values)

    ll_xau = leadlag(r_xau_a, r_set_a)
    ll_thb = leadlag(r_thb_a, r_set_a)
    # null only at the observed-best lag for each pair
    best_xau_lag = max(ll_xau, key=lambda k: abs(ll_xau[k]))
    best_thb_lag = max(ll_thb, key=lambda k: abs(ll_thb[k]))
    nx = leadlag_null(r_xau_a, r_set_a, best_xau_lag)
    nt = leadlag_null(r_thb_a, r_set_a, best_thb_lag)
    report["D_leadlag"] = {
        "xau_vs_set": {"corrs_by_lag": ll_xau,
                       "best_lag": best_xau_lag, "best_corr": ll_xau[best_xau_lag],
                       "null_p95": round(nx[1], 4), "p_value": round(nx[2], 4)},
        "usdt_thb_vs_set": {"corrs_by_lag": ll_thb,
                            "best_lag": best_thb_lag,
                            "best_corr": ll_thb[best_thb_lag],
                            "null_p95": round(nt[1], 4), "p_value": round(nt[2], 4)},
    }

    out_json = OUT / "pilot_results.json"
    out_json.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
