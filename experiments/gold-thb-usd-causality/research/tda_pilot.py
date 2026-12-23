#!/usr/bin/env python3
"""signal-geom-tda-pilot — TDA crash early-warning screen (OPS-2576, card signal-geom-tda-pilot).

Rolling Takens embedding of daily log returns (SET, XAU-THB, XAU-USD)
-> Vietoris-Rips persistent homology (ripser) -> H0/H1 summary stats +
persistence-landscape Lp norms -> expanding-percentile alarm ->
lead time vs episode max-drawdown onset + false-alarm rate vs a
realized-volatility baseline.

Window 250 returns, step 5d. Embedding variants (m,tau): primary (4,2),
robustness (3,1) and (5,3) — fixed grid inside the spec's d=3-5, tau=1-5.

Usage:
  python3 tda_pilot.py --data <lab-data-dir> --out ../../docs/reports/edge-exhaust
Requires: numpy, pandas, ripser (persim optional — landscape norms are
computed inline).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from ripser import ripser

WIN, STEP = 250, 5
VARIANTS = [(4, 2), (3, 1), (5, 3)]  # (embedding dim m, delay tau); (4,2) primary
MIN_RANK_OBS = 40          # expanding-rank min window-ends (~200d of ends)
ALARM_Q = 0.90             # expanding percentile alarm threshold
LEAD_LOOKBACK_D = 250      # alarms up to 250d before onset count
EP_PAD_D = 30              # pad episode zones for FAR accounting

# Episode search windows -> max drawdown inside is computed from prices.
EPISODES = {
    "set": [
        ("gfc-2008", "2008-01-01", "2009-06-30"),
        ("china-2015-16", "2015-06-01", "2016-06-30"),
        ("covid-2020", "2020-01-01", "2020-06-30"),
        ("bear-2022", "2021-09-01", "2023-12-31"),
    ],
    "xau_thb": [
        ("taper-2013", "2012-06-01", "2015-12-31"),
        ("covid-2020", "2020-01-01", "2020-08-31"),
        ("bear-2022", "2022-01-01", "2023-06-30"),
    ],
    "xau_usd": [
        ("taper-2013", "2012-06-01", "2015-12-31"),
        ("covid-2020", "2020-01-01", "2020-08-31"),
        ("bear-2022", "2022-01-01", "2023-06-30"),
    ],
}


def embed(x, m, tau):
    """Delay embedding rows [x_i..x_{i+(m-1)tau}] stride tau (lyapunov_screen.py)."""
    return np.lib.stride_tricks.sliding_window_view(x, (m - 1) * tau + 1)[:, ::tau]


def landscape_norms(dgm, ks=(1, 2), ps=(1, 2), ngrid=150):
    """Persistence-landscape Lp norms for diagram dgm (b,d finite pairs).

    Tent_i(t) = min(t-b_i, d_i-t) on [b_i,d_i]; Lambda_k = k-th largest tent.
    Returns dict like {'l1_lp1':..., 'l1_lp2':..., 'l2_lp1':..., 'l2_lp2':...}.
    """
    d = dgm[np.isfinite(dgm[:, 1]) & (dgm[:, 1] > dgm[:, 0])]
    out = {f"l{k}_lp{p}": 0.0 for k in ks for p in ps}
    if len(d) == 0:
        return out
    lo, hi = d[:, 0].min(), d[:, 1].max()
    if hi <= lo:
        return out
    t = np.linspace(lo, hi, ngrid)
    tents = np.zeros((len(d), ngrid))
    for i, (b, dd) in enumerate(d):
        mid = 0.5 * (b + dd)
        half = 0.5 * (dd - b)
        tents[i] = np.clip(half - np.abs(t - mid), 0.0, None)
    tents.sort(axis=0)          # ascending; k-th largest = row -k
    dt = (hi - lo) / (ngrid - 1)
    for k in ks:
        lam = tents[-k] if len(d) >= k else np.zeros(ngrid)
        for p in ps:
            out[f"l{k}_lp{p}"] = float((np.sum(lam**p) * dt) ** (1.0 / p))
    return out


def window_features(ret, m, tau):
    """One rolling-window pass -> per-window-end feature rows."""
    n = len(ret)
    ends = range(WIN - 1, n)          # return index of window end
    rows = []
    dates = ret.index
    for e in ends[::STEP]:
        w = ret.values[e - WIN + 1:e + 1]
        w = (w - w.mean()) / (w.std() + 1e-12)
        pts = embed(w, m, tau)
        dgms = ripser(pts, maxdim=1)["dgms"]
        h0, h1 = dgms[0], dgms[1] if len(dgms) > 1 else np.empty((0, 2))
        h0f = h0[np.isfinite(h0[:, 1])]
        h1f = h1[np.isfinite(h1[:, 1]) & (h1[:, 1] > h1[:, 0])]
        pers0 = h0f[:, 1] - h0f[:, 0]
        pers1 = h1f[:, 1] - h1f[:, 0] if len(h1f) else np.array([])
        row = {
            "date": dates[e],
            "n_pts": len(pts),
            "h0_n": len(pers0), "h0_pers_total": float(pers0.sum()),
            "h0_pers_max": float(pers0.max()) if len(pers0) else 0.0,
            "h1_n": len(pers1),
            "h1_pers_total": float(pers1.sum()) if len(pers1) else 0.0,
            "h1_pers_max": float(pers1.max()) if len(pers1) else 0.0,
            "h1_pers_mean": float(pers1.mean()) if len(pers1) else 0.0,
        }
        if len(pers1) > 1:
            p = pers1 / pers1.sum()
            row["h1_entropy"] = float(-(p * np.log(p)).sum() / np.log(len(p)))
        else:
            row["h1_entropy"] = 0.0
        row.update(landscape_norms(h1f))
        rows.append(row)
    return pd.DataFrame(rows)


def expanding_rank(s, min_obs=MIN_RANK_OBS):
    """Causal expanding percentile rank in [0,1]; NaN until min_obs."""
    import bisect
    out = np.full(len(s), np.nan)
    hist = []                       # sorted list of past values
    for i, v in enumerate(s.values):
        if not np.isfinite(v):
            continue
        if len(hist) >= min_obs:
            out[i] = bisect.bisect_right(hist, v) / len(hist)
        bisect.insort(hist, v)
    return pd.Series(out, index=s.index)


def max_drawdown(px, lo, hi):
    """Max drawdown of price series px restricted to [lo,hi]; returns dict."""
    seg = px.loc[lo:hi].dropna()
    if len(seg) < 2:
        return None
    peak = seg.cummax()
    dd = seg / peak - 1.0
    trough_i = dd.index[int(np.argmin(dd.values))]
    trough = seg.loc[trough_i]
    onset = seg.loc[:trough_i].idxmax()   # peak price before trough
    return {"onset": str(onset.date()), "trough": str(trough_i.date()),
            "dd_pct": float(dd.loc[trough_i] * 100),
            "peak_px": float(seg.loc[onset]), "trough_px": float(trough)}


def alarm_runs(alarm):
    """Lengths (in window-ends) of consecutive True runs."""
    runs, cur = [], 0
    for a in alarm:
        if a:
            cur += 1
        else:
            if cur:
                runs.append(cur)
            cur = 0
    if cur:
        runs.append(cur)
    return runs


def score(F, episodes):
    """Score feature CSV F against episode drawdowns + vol baseline."""
    rank_feat_cols = [c for c in F.columns if c.endswith("__rank") and c != "rv20__rank"]
    results = []
    for (name, var), g in F.groupby(["series", "variant"]):
        g = g.sort_values("date").reset_index(drop=True)
        eps = episodes[name]
        zones = []
        for ep in eps:
            zones.append((pd.Timestamp(ep["onset"]) - pd.Timedelta(days=EP_PAD_D),
                          pd.Timestamp(ep["trough"]) + pd.Timedelta(days=EP_PAD_D)))
        in_zone = np.zeros(len(g), bool)
        dates = g["date"].values.astype("datetime64[ns]")
        for z0, z1 in zones:
            in_zone |= (dates >= np.datetime64(z0)) & (dates <= np.datetime64(z1))

        for fc in rank_feat_cols:
            base = fc.replace("__rank", "")
            if base == "h0_n":
                continue                     # degenerate: constant per variant
            alarm = (g[fc] >= ALARM_Q).fillna(False).values
            out = ~in_zone & np.isfinite(g[fc].values)
            far = float(alarm[out].mean()) if out.sum() else np.nan
            vol_out = ~in_zone & np.isfinite(g["rv20__rank"].values)
            far_vol = float(g["alarm_rv20"].values[vol_out].mean()) if vol_out.sum() else np.nan

            # redundancy vs vol: spearman of ranks on overlapping obs
            both = np.isfinite(g[fc].values) & np.isfinite(g["rv20__rank"].values)
            rho = float(pd.Series(g[fc].values[both]).corr(
                pd.Series(g["rv20__rank"].values[both]), method="spearman")) if both.sum() > 30 else np.nan

            runs = alarm_runs(alarm)
            run_med_d = float(np.median(runs) * STEP) if runs else 0.0
            run_max_d = float(max(runs) * STEP) if runs else 0.0

            ep_rows = []
            for ep in eps:
                onset = pd.Timestamp(ep["onset"])
                trough = pd.Timestamp(ep["trough"])
                dts = g["date"]
                pre = (dts >= onset - pd.Timedelta(days=LEAD_LOOKBACK_D)) & (dts < onset)
                during = (dts >= onset) & (dts <= trough)
                pre_idx = np.where(pre.values & alarm)[0]
                dur_idx = np.where(during.values & alarm)[0]
                pre_lead = int((onset - dts.iloc[pre_idx[0]]).days) if len(pre_idx) else None
                ep_rows.append({
                    "episode": ep["id"], "dd_pct": ep["dd_pct"],
                    "onset": ep["onset"], "trough": ep["trough"],
                    "pre_alarm": bool(len(pre_idx)),
                    "pre_lead_d": pre_lead,
                    "n_pre": int(len(pre_idx)),
                    "dur_alarm": bool(len(dur_idx)),
                    "n_dur": int(len(dur_idx)),
                })
            hits = [e for e in ep_rows if e["pre_alarm"]]
            leads = [e["pre_lead_d"] for e in hits]
            results.append({
                "series": name, "variant": var, "feature": base,
                "far": far, "far_rv20": far_vol, "rho_rv20": rho,
                "run_med_d": run_med_d, "run_max_d": run_max_d,
                "n_episodes": len(eps), "n_pre_hit": len(hits),
                "pre_lead_med_d": float(np.median(leads)) if leads else None,
                "episodes": ep_rows,
            })
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--score-only", action="store_true",
                    help="re-score existing features CSV instead of recomputing PH")
    args = ap.parse_args()
    data, outdir = Path(args.data), Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    tag = "tda-pilot-2026-12-18"
    feat_path = outdir / f"{tag}-features.csv.gz"

    # ---- load series -----------------------------------------------------
    px = {}
    s = pd.read_csv(data / "set.csv", parse_dates=["date"]).set_index("date")["close"].astype(float).sort_index()
    px["set"] = s
    xau = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"]).set_index("date")["close"].astype(float).sort_index()
    px["xau_usd"] = xau
    thb = pd.read_csv(data / "usd_thb_extended.csv", parse_dates=["date"]).set_index("date")["close"].astype(float).sort_index()
    px["xau_thb"] = (xau * thb).dropna().sort_index()

    if args.score_only:
        F = pd.read_csv(feat_path, parse_dates=["date"])
    else:
        all_feat = []
        for name, p in px.items():
            ret = np.log(p).diff().dropna()
            ret.index = pd.DatetimeIndex(ret.index).normalize()
            # realized-vol baseline: 20d rolling std of returns
            rv20 = ret.rolling(20).std()

            for m, tau in VARIANTS:
                feat = window_features(ret, m, tau)
                feat.insert(0, "variant", f"m{m}_t{tau}")
                feat.insert(0, "series", name)
                # expanding ranks for every numeric feature + vol baseline
                for c in [c for c in feat.columns if c.startswith(("h0_", "h1_", "l1_", "l2_"))]:
                    feat[f"{c}__rank"] = expanding_rank(feat[c]).values
                # vol baseline rank aligned on return dates -> map to window ends
                rv_rank = expanding_rank(rv20)
                rv_at_end = rv_rank.reindex(feat["date"]).values
                feat["rv20__rank"] = rv_at_end
                feat["alarm_rv20"] = (feat["rv20__rank"] >= ALARM_Q).astype(float)
                all_feat.append(feat)

        F = pd.concat(all_feat, ignore_index=True)
        F["date"] = pd.to_datetime(F["date"])
        F.to_csv(feat_path, index=False, compression="gzip")

    # ---- episodes ---------------------------------------------------------
    episodes = {}
    for name, p in px.items():
        eps = []
        for ep, lo, hi in EPISODES[name]:
            dd = max_drawdown(p, lo, hi)
            if dd:
                dd["id"] = ep
                eps.append(dd)
        episodes[name] = eps

    # ---- scoring ----------------------------------------------------------
    results = score(F, episodes)

    summary = {"params": {"win": WIN, "step": STEP, "variants": VARIANTS,
                          "alarm_q": ALARM_Q, "min_rank_obs": MIN_RANK_OBS,
                          "lead_lookback_d": LEAD_LOOKBACK_D,
                          "ep_pad_d": EP_PAD_D},
               "episodes": episodes, "results": results}
    with open(outdir / f"{tag}.json", "w") as f:
        json.dump(summary, f, indent=2, default=str)

    # ---- console rollup ----------------------------------------------------
    print(f"features rows: {len(F)}  -> {feat_path}")
    prim = [r for r in results if r["variant"] == "m4_t2"]
    for r in sorted(prim, key=lambda r: (r["series"], -r["n_pre_hit"])):
        print(f"{r['series']:8s} {r['feature']:16s} pre_hit {r['n_pre_hit']}/{r['n_episodes']} "
              f"FAR {r['far']:.3f} (vol {r['far_rv20']:.3f}) rho {r['rho_rv20']:+.2f} "
              f"run_med {r['run_med_d']:.0f}d lead_med {r['pre_lead_med_d']}")


if __name__ == "__main__":
    main()
