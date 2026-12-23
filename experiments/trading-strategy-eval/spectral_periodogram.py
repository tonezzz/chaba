#!/usr/bin/env python3
"""spectral_periodogram.py — FFT periodogram stability probe (card
lab-spectral-stability-probe-set50-gold).

Cheap feasibility probe for FFT-for-trading: do dominant spectral
periods exist in daily returns, and are they STABLE across sub-periods?
If cycles are not stable the whole idea dies cheaply.

Method
------
Per series: simple daily returns -> demean -> Hann taper -> one-sided
periodogram. Power is normalized so each bin's share sums to 1 over
the one-sided spectrum (fraction of total return variance per bin),
which makes peak shares comparable across windows of different
length. Bin k has frequency k/N cycles/trading-day, period N/k
trading days (~5 trading days ~ 1 calendar week, ~21 ~ 1 month).

Rayleigh resolution: df = 1/N cycles/day, so the period resolution at
period P is dP ~ P^2/N trading days. Peaks closer than ~1 Rayleigh
width are not independently resolvable; the picker enforces a 5-bin
(~4-bin Hann mainlobe + margin) minimum separation and we flag any
reported period with dP/P > 0.25 as poorly resolved.

Peak picking: local maxima of the normalized periodogram, greedily
taken in power order with min separation. Top-5 reported with period
(trading days, ~weeks, ~months), power share (% of variance), and
Rayleigh width.

White-noise benchmark: under iid returns each bin share is ~
Exp(mean 1/M), M = N/2-1 bins; the expected largest share is
~ln(M)/M. Reported peaks are compared against 3x that level. Caveat:
returns are NOT white (volatility clustering piles power into low
frequencies) — the benchmark is a floor, not a proof of a cycle.

Stability: the full-sample top-5 periods are re-searched inside
consecutive ~5y (or ~3y for the short series) windows and split
halves. A period "reappears" in a window if a picked peak lies within
tol = max(8%, 1.5*P/N_win) relative period distance AND the window
has >= 4 full cycles of that period (P <= N_win/4). Power persistence
is the median over windows of (window share at the matched peak) /
(full-sample share at that period), plus the share-at-bin series.

Series
------
  SET50        set50.csv close, 2001-09 -> 2026-12 (~25y)
  GOLDTHB-LONG xau_usd_spliced x usd_thb_extended, 1991 -> 2026-12
               (Perth+GC=F splice; usd_thb_extended has documented
               bad ticks pre-2003 — see data/SEAM.md and
               set-flat-regime-defensive-2026-12-18.md)
  GOLDTHB-CLEAN xau_usd x usd_thb, 2014-11 -> 2026-12 (GC=F-revised
               gold, repaired FX) — robustness leg.

Usage:
    python3 experiments/trading-strategy-eval/spectral_periodogram.py \
        --data-dir experiments/gold-thb-usd-causality/data \
        --out-json docs/reports/spectral-stability-2026-12-19.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

TD_PER_WEEK = 5.0
TD_PER_MONTH = 21.0
MIN_SEP_BINS = 5          # ~Hann mainlobe (4 bins) + margin
N_PEAKS = 5
WN_BENCH_MULT = 3.0
MIN_CYCLE_PERIOD_TD = 10.0   # ~2 weeks: below this is microstructure/noise
# per-series window length (trading days): ~5y for long series, ~3y for
# the 12y clean gold-THB leg so it still gets >=4 windows
WIN_TD = {"SET50": 1250, "GOLDTHB-LONG": 1250, "GOLDTHB-CLEAN": 750}
# variance-share bands in trading-day period
BANDS_TD = [(2, 5), (5, 10), (10, 21), (21, 63), (63, 126),
            (126, 252), (252, 1e9)]


# ------------------------------------------------------------ data --

def _close(csv_path, col="close"):
    df = pd.read_csv(csv_path, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df[col].astype(float)


def load_series(data_dir):
    d = Path(data_dir)
    out = {}

    out["SET50"] = _close(d / "set50.csv")

    x = _close(d / "xau_usd_spliced.csv")
    t = _close(d / "usd_thb_extended.csv")
    j = pd.concat([x.rename("x"), t.rename("t")], axis=1,
                  join="inner", sort=False).dropna()
    out["GOLDTHB-LONG"] = j["x"] * j["t"]

    x2 = _close(d / "xau_usd.csv")
    t2 = _close(d / "usd_thb.csv")
    j2 = pd.concat([x2.rename("x"), t2.rename("t")], axis=1,
                   join="inner", sort=False).dropna()
    out["GOLDTHB-CLEAN"] = j2["x"] * j2["t"]

    return {k: v.sort_index() for k, v in out.items()}


def to_returns(close):
    """Simple returns on consecutive bars + calendar-gap flag."""
    r = close.pct_change().dropna()
    gap = close.index.to_series().diff().dt.days
    gap = gap.reindex(r.index)
    return r, gap


# -------------------------------------------------------- periodogram --

def periodogram(returns):
    """Hann-tapered, demeaned, one-sided periodogram.

    Returns (periods_td, shares, meta). shares[k] = fraction of total
    variance in bin k (sums to ~1 over k=1..N/2-1).
    """
    x = np.asarray(returns, dtype=float)
    x = x - x.mean()
    n = len(x)
    w = np.hanning(n)
    y = x * w
    Y = np.fft.rfft(y)
    p2 = np.abs(Y) ** 2
    # one-sided power, interior bins doubled; normalize to unit sum
    power = p2.copy()
    power[1:-1] *= 2.0
    if n % 2 == 0:
        power[-1] = p2[-1]          # Nyquist not doubled
    total = power[1:].sum()         # exclude DC
    shares = power / total
    k = np.arange(len(shares))
    with np.errstate(divide="ignore"):
        periods = n / k
    periods[0] = np.inf
    meta = {"n": n, "span_td": n,
            "df_cyc_per_td": 1.0 / n,
            "n_bins": len(shares) - 1,
            "wn_expected_max_share": float(np.log(len(shares) - 1)
                                           / (len(shares) - 1))}
    return periods, shares, meta


def pick_peaks_bins(N, shares, n_peaks=N_PEAKS, min_period_td=None):
    """shares indexed by bin k=0..M (k=0 is DC). Returns list of dicts.

    min_period_td: ignore peaks shorter than this many trading days
    (the <~2wk region is bid/ask-bounce and nonsynchronous-trading
    noise, not tradeable cycles).
    """
    m = len(shares) - 1               # last valid one-sided bin index
    cand = []
    for k in range(2, m):
        P = N / k
        if min_period_td is not None and P < min_period_td:
            continue
        if shares[k] > shares[k - 1] and shares[k] >= shares[k + 1]:
            cand.append(k)
    cand.sort(key=lambda k: -shares[k])
    picked = []
    for k in cand:
        if all(abs(k - p) >= MIN_SEP_BINS for p in picked):
            picked.append(k)
        if len(picked) >= n_peaks:
            break
    out = []
    for k in picked:
        P = N / k                       # period in trading days
        rayleigh_dP = P * P / N         # ~P^2/N trading days
        share = float(shares[k])
        M = len(shares) - 1             # one-sided bin count
        # white-noise exceedance prob: under iid returns each bin share
        # ~ Exp(mean 1/M); P(any of M bins > share) ~ 1-exp(-M e^{-M s})
        wn_p = float(1.0 - np.exp(-M * np.exp(-share * M)))
        out.append({
            "wn_exceed_prob": wn_p,
            "bin": int(k),
            "freq_cyc_per_td": k / N,
            "period_td": P,
            "period_weeks": P / TD_PER_WEEK,
            "period_months": P / TD_PER_MONTH,
            "share": float(shares[k]),
            "share_pct": float(shares[k] * 100.0),
            "rayleigh_dP_td": float(rayleigh_dP),
            "rayleigh_rel": float(rayleigh_dP / P),
            "poorly_resolved": bool(rayleigh_dP / P > 0.25),
        })
    return out


def band_shares(N, shares):
    """Fraction of total variance per trading-day-period band, with the
    flat-spectrum (white-noise) expectation for the same bandwidth."""
    M = len(shares) - 1               # one-sided bin count
    out = []
    for lo, hi in BANDS_TD:
        # bin k has period N/k; band lo<=P<hi  <=>  N/hi < k <= N/lo
        k_lo = int(np.floor(N / hi)) + 1
        k_hi = int(np.ceil(N / lo))
        k_lo = max(k_lo, 1)
        k_hi = min(k_hi, len(shares) - 1)
        n_bins = max(k_hi - k_lo + 1, 0)
        out.append({"band_td": [lo, None if hi > 1e8 else hi],
                    "n_bins": int(n_bins),
                    "share": float(shares[k_lo:k_hi + 1].sum()),
                    "expected_flat": n_bins / M if M else None})
    return out


def analyze_window(returns, label):
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    periods, shares, meta = periodogram(r)
    N = meta["n"]
    peaks_all = pick_peaks_bins(N, shares)
    peaks_cyc = pick_peaks_bins(N, shares,
                                min_period_td=MIN_CYCLE_PERIOD_TD)
    return {"label": label, "meta": meta,
            "peaks_all": peaks_all, "peaks_cyc": peaks_cyc,
            "bands": band_shares(N, shares),
            "shares_arr": shares}


# ---------------------------------------------------------- stability --

def make_windows(returns, target_td=1250, min_td=500):
    """Consecutive ~target_td-bar windows; returns (label, subseries)."""
    r = returns.sort_index()
    n = len(r)
    wins = []
    start = 0
    while start < n:
        end = min(start + target_td, n)
        if end - start >= min_td:
            sub = r.iloc[start:end]
            label = f"{sub.index[0].date()}..{sub.index[-1].date()}"
            wins.append((label, sub))
        start = end
    return wins


def match_period(P_full, P_win, N_win):
    """Relative-distance match with Rayleigh-aware tolerance."""
    tol = max(0.08, 1.5 * P_full / N_win)
    return abs(P_win - P_full) / P_full <= tol, tol


def stability(full_peaks, windows, peak_key="peaks_cyc"):
    """For each full-sample top peak, check reappearance in windows.

    windows: list of dicts {label, shares, n, peaks_all, peaks_cyc}.
    Reappearance means the period shows up in the window's own top-5
    under the same filter as the full-sample pick.
    """
    results = []
    for fp in full_peaks:
        P = fp["period_td"]
        rows = []
        for w in windows:
            wN = w["n"]
            wshares = w["shares"]
            # assessable only if >=4 cycles fit in the window
            if P > wN / 4.0:
                rows.append({"window": w["label"], "assessable": False})
                continue
            k = int(round(wN / P))
            k = min(max(k, 2), len(wshares) - 2)
            P_at = wN / k
            _ok, tol = match_period(P, P_at, wN)
            hit = next((pk for pk in w[peak_key]
                        if abs(pk["period_td"] - P) / P <= tol), None)
            rows.append({
                "window": w["label"], "assessable": True,
                "matched": hit is not None,
                "power_at_bin_share": float(wshares[k]),
                "nearest_peak_period": (hit or {}).get("period_td"),
                "nearest_peak_share": (hit or {}).get("share"),
            })
        assess = [r for r in rows if r["assessable"]]
        matched = [r for r in assess if r["matched"]]
        # power persistence: window share at nearest bin / full share
        ratios = []
        for r in assess:
            fs = fp["share"]
            if fs > 0 and r["power_at_bin_share"] > 0:
                ratios.append(r["power_at_bin_share"] / fs)
        results.append({
            "period_td": P,
            "full_share_pct": fp["share_pct"],
            "wn_exceed_prob": fp.get("wn_exceed_prob"),
            "n_assessable": len(assess),
            "n_matched": len(matched),
            "reappear_rate": (len(matched) / len(assess)
                              if assess else None),
            "median_power_ratio": (float(np.median(ratios))
                                   if ratios else None),
            "windows": rows,
        })
    return results


def verdict_for(stab_results):
    """Verdict per card: stable-cycles / unstable / inconclusive.

    A period only counts if it clears the white-noise floor
    (wn_exceed_prob < 0.10 — i.e. fewer than ~10% of pure-noise
    realizations would put ANY bin that high). Periods that don't
    clear the floor are noise spikes regardless of reappearance.
    """
    sig = [s for s in stab_results
           if s.get("wn_exceed_prob") is not None
           and s["wn_exceed_prob"] < 0.10]
    if not sig:
        return "unstable"           # no significant periodicity at all
    strong = [s for s in sig
              if s["reappear_rate"] is not None
              and s["reappear_rate"] >= 0.6]
    if len(strong) >= 3:
        med = [s["median_power_ratio"] for s in strong
               if s["median_power_ratio"]]
        if med and 0.4 <= float(np.median(med)) <= 2.5:
            return "stable-cycles"
        return "inconclusive"
    if len(strong) <= 1:
        return "unstable"
    return "inconclusive"


# ------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--win-td", type=int, default=1250,
                    help="window length in trading days (~5y)")
    args = ap.parse_args()

    series = load_series(args.data_dir)
    report = {"generated": "2026-12-19", "card":
              "lab-spectral-stability-probe-set50-gold",
              "method": {"window": "hann", "detrend": "demean",
                         "min_sep_bins": MIN_SEP_BINS,
                         "n_peaks": N_PEAKS,
                         "wn_bench_mult": WN_BENCH_MULT},
              "series": {}}

    for name, close in series.items():
        rets, gap = to_returns(close)
        # flag calendar-gap returns (>5d between bars) and huge prints
        big_gap = gap[gap > 5]
        outl = rets[rets.abs() > 0.15]
        full = analyze_window(rets, "full")
        win_td = WIN_TD.get(name, args.win_td)
        windows = []
        for label, sub in make_windows(rets, target_td=win_td):
            wa = analyze_window(sub, label)
            windows.append({"label": wa["label"],
                            "shares": wa["shares_arr"],
                            "n": wa["meta"]["n"],
                            "bands": wa["bands"],
                            "peaks_all": wa["peaks_all"],
                            "peaks_cyc": wa["peaks_cyc"]})
        stab = stability(full["peaks_cyc"], windows, "peaks_cyc")
        stab_all = stability(full["peaks_all"], windows, "peaks_all")
        verdict = verdict_for(stab)

        report["series"][name] = {
            "first": str(close.index[0].date()),
            "last": str(close.index[-1].date()),
            "n_bars": int(len(close)),
            "n_returns": int(len(rets)),
            "ret_std": float(rets.std()),
            "n_gap_returns_gt5d": int(len(big_gap)),
            "gap_return_dates": [str(d.date()) for d in big_gap.index],
            "n_absret_gt15pct": int(len(outl)),
            "absret_gt15pct": {str(d.date()): float(v)
                               for d, v in outl.items()},
            "full_meta": full["meta"],
            "top5_all": full["peaks_all"],
            "top5_cycle_ge10td": full["peaks_cyc"],
            "band_shares": full["bands"],
            "wn_expected_max_share_pct":
                full["meta"]["wn_expected_max_share"] * 100.0,
            "windows": [{"label": w["label"], "n": w["n"],
                         "bands": w["bands"],
                         "top5_all": w["peaks_all"],
                         "top5_cycle": w["peaks_cyc"]}
                        for w in windows],
            "stability_cycle": stab,
            "stability_all": stab_all,
            "verdict": verdict,
        }

    txt = json.dumps(report, indent=1)
    if args.out_json:
        Path(args.out_json).write_text(txt)
    # console summary
    for name, s in report["series"].items():
        print(f"\n=== {name}  {s['first']} -> {s['last']} "
              f"n={s['n_returns']}  verdict={s['verdict']}")
        print(f"    ret_std={s['ret_std']:.4f} "
              f"gap>5d={s['n_gap_returns_gt5d']} "
              f"|r|>15%={s['n_absret_gt15pct']} "
              f"WNmax={s['wn_expected_max_share_pct']:.3f}%")
        print("    bands(td): " + " ".join(
            f"{b['band_td'][0]}-{b['band_td'][1] or 'inf'}:"
            f"{b['share']*100:.1f}%" for b in s["band_shares"]))
        for tag, peaks in (("all", s["top5_all"]),
                           ("cyc>=10td", s["top5_cycle_ge10td"])):
            print(f"    top5[{tag}]:")
            for p in peaks:
                print(f"      P={p['period_td']:8.1f}td "
                      f"({p['period_weeks']:5.1f}w/{p['period_months']:4.1f}m) "
                      f"share={p['share_pct']:6.3f}% "
                      f"rayl={p['rayleigh_rel']:.2f}"
                      f"{' *poorly-resolved' if p['poorly_resolved'] else ''}")
        for st in s["stability_cycle"]:
            print(f"    stab-cyc P={st['period_td']:8.1f}td "
                  f"reappear={st['reappear_rate']} "
                  f"med_powratio={st['median_power_ratio']} "
                  f"({st['n_matched']}/{st['n_assessable']})")


if __name__ == "__main__":
    main()
