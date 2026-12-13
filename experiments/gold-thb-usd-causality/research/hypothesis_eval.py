#!/usr/bin/env python3
"""Hypothesis eval for the gold/THB/USD lab (OPS-2049, integrated
as hypothesis_eval.py by OPS-2050).

Reads lab data/ only — intraday bars come from collect_intraday.py
(gc_f_1h, thb_x_1h, thb_x_15m, dxy_1h), daily from collect.py
(xau_usd, usd_thb, dxy). Writes results/results.json.

A: intraday mean reversion — P(USD/THB closes >=0.10 lower within 24-72h |
   bar high touches 34.00-34.05 while 5d XAU return >= 0). Episode-clustered.
B: decoupled FCD+limit vs instant THB conversion on 5d-XAU->+3% dates.
   First-passage limit fill (realistic) + literal-formula + hold-to-end.
   Partial windows flagged, not silently dropped.
C: VAR/Granger on dln(XAU), dln(DXY), dln(USD/THB) — daily full history
   plus session-split (Asia/London/NY/Late UTC) on 1h bars.

Run:  .venv/bin/python hypothesis_eval.py   (from the lab dir)
"""
import json
from datetime import date as _date
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).parent.parent / "data"
OUT = Path(__file__).parent.parent / "results"

BAND_LO, BAND_HI = 34.00, 34.05
DROP_THB = 0.10
XAU_5D_MIN = 0.03
EPISODE_GAP_H = 24  # events closer than this = same episode

SESSIONS = {"asia": (0, 7), "london": (7, 12), "ny": (12, 21), "late": (21, 24)}


def load_daily():
    xau = pd.read_csv(LAB / "xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
    thb = pd.read_csv(LAB / "usd_thb.csv", parse_dates=["date"]).set_index("date")
    dxy = pd.read_csv(LAB / "dxy.csv", parse_dates=["date"])
    dxy = dxy.set_index("date")["close"].sort_index()
    dxy = dxy[~dxy.index.duplicated(keep="last")]
    return xau.sort_index(), thb.sort_index(), dxy.sort_index()


def load_bars(fname, base=None):
    df = pd.read_csv((base or LAB) / fname)
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.set_index("ts").sort_index()


def dstr(x):
    return str(x.date()) if hasattr(x, "date") else str(x)[:10]


def xau_5d_ret_prev(xau, day):
    s = xau[xau.index < pd.Timestamp(day)]
    if len(s) < 6:
        return np.nan
    return s.iloc[-1] / s.iloc[-6] - 1


# ---------------------------------------------------------------- A
def cluster_episodes(ts_list, gap_h=EPISODE_GAP_H):
    """Keep first ts of each cluster (gap > gap_h starts new episode)."""
    out = []
    last = None
    for ts in sorted(ts_list):
        if last is None or (ts - last).total_seconds() > gap_h * 3600:
            out.append(ts)
        last = ts
    return out


def hyp_a(xau):
    bars = load_bars("thb_x_1h.csv")[["open", "high", "low", "close"]].dropna()
    closes = bars["close"]

    def outcome_at(ts, ref_close):
        """-> (hit, t_hit_h, min_close) for drop of DROP_THB within (24,72]h."""
        t0 = ts + pd.Timedelta(hours=24)
        t1 = ts + pd.Timedelta(hours=72)
        win = closes[(closes.index > t0) & (closes.index <= t1)]
        if len(win) < 10:
            return None
        below = win[win <= ref_close - DROP_THB]
        hit = len(below) > 0
        tth = (below.index[0] - ts).total_seconds() / 3600 if hit else None
        return hit, (round(tth, 1) if tth else None), round(float(win.min()), 4)

    def eval_set(events, label):
        rows = []
        for ts in events:
            r = bars.loc[ts]
            x5 = xau_5d_ret_prev(xau, ts.date())
            cond = (not np.isnan(x5)) and x5 >= 0
            oc = outcome_at(ts, r["close"])
            if oc is None:
                continue
            hit, tth, mn = oc
            rows.append(dict(ts=str(ts), date=dstr(ts), hour=ts.hour,
                             xau5=round(x5, 4) if not np.isnan(x5) else None,
                             cond=cond, close=round(float(r["close"]), 4),
                             high=round(float(r["high"]), 4),
                             hit=hit, t_hit_h=tth, min_win=mn))
        n = len(rows)
        nc = sum(r["cond"] for r in rows)
        nh = sum(r["hit"] for r in rows)
        chc = [r["hit"] for r in rows if r["cond"]]
        uch = [r["hit"] for r in rows if not r["cond"]]
        # Fisher exact: cond vs uncond hit rates
        try:
            from scipy.stats import fisher_exact
            tab = [[sum(chc), len(chc) - sum(chc)],
                   [sum(uch), len(uch) - sum(uch)]]
            _, p_f = fisher_exact(tab)
        except Exception:
            p_f = None
        return dict(label=label, n=n, n_cond=nc,
                    p_hit=round(nh / n, 3) if n else None,
                    p_hit_cond=round(float(np.mean(chc)), 3) if chc else None,
                    p_hit_uncond=round(float(np.mean(uch)), 3) if uch else None,
                    fisher_p=round(float(p_f), 4) if p_f is not None else None,
                    rows=rows)

    # episode-clustered events: first bar of each band-touch episode
    band_ts = bars.index[(bars["high"] >= BAND_LO) & (bars["high"] <= BAND_HI)]
    any_ts = bars.index[bars["high"] >= BAND_LO]
    ep_band = cluster_episodes(band_ts)
    ep_any = cluster_episodes(any_ts)

    # unconditional baseline, episode-clustered too (every 24h sample point)
    sample_ts = bars.index[::24]
    base_rows = []
    for ts in sample_ts:
        r = bars.loc[ts]
        oc = outcome_at(ts, r["close"])
        if oc:
            base_rows.append(oc[0])

    return {
        "band_episodes": eval_set(ep_band, "high in [34.00,34.05]"),
        "any_touch_episodes": eval_set(ep_any, "high >= 34.00"),
        "baseline": {"n": len(base_rows),
                     "p_hit": round(float(np.mean(base_rows)), 3) if base_rows else None},
        "raw_bar_events": {"band": int(len(band_ts)), "any": int(len(any_ts))},
        "params": {"band": [BAND_LO, BAND_HI], "drop": DROP_THB,
                   "window_h": [24, 72], "episode_gap_h": EPISODE_GAP_H},
        "data_range": [dstr(bars.index[0]), dstr(bars.index[-1])],
    }


# ---------------------------------------------------------------- B
def hyp_b(xau, thb):
    close_x = xau
    thb_close = thb["close"]
    thb_high = thb["high"]

    r5 = close_x / close_x.shift(5) - 1
    ev_dates = list(r5[r5 > XAU_5D_MIN].index)
    # cluster dedupe (>4d gap = new episode)
    ev, prev = [], None
    for d in ev_dates:
        if prev is None or (d - prev).days > 4:
            ev.append(d)
        prev = d

    rows = []
    for d in ev:
        if d not in thb_close.index:
            continue
        spot_t = float(thb_close.loc[d])
        end_limit = d + pd.Timedelta(days=90)
        fwd_high = thb_high.loc[d:]
        fwd_high = fwd_high[fwd_high.index <= end_limit]
        fwd_close = thb_close.loc[d:]
        fwd_close = fwd_close[fwd_close.index <= end_limit]
        if len(fwd_high) == 0:
            continue
        max_high = float(fwd_high.max())
        last_d = fwd_high.index[-1]
        complete = (last_d - d).days >= 80  # ~full 90d window
        rows.append(dict(
            date=str(d.date()), spot_t=round(spot_t, 4),
            r5=round(float(r5.loc[d]), 4),
            max_high=round(max_high, 4),
            last_d=str(last_d.date()),
            window_days=int((last_d - d).days),
            complete=complete,
            spot_end=round(float(thb_close.loc[last_d]), 4)))
    return rows


def hyp_b_strategies(events):
    """S1 instant vs S2 variants. Gold position normalised to 1 USD."""
    if not events:
        return {}
    complete = [e for e in events if e["complete"]]
    partial = [e for e in events if not e["complete"]]

    def s2_limit_fill(e, r_fcd, target):
        """Realistic limit sell of USD->THB at `target`:
        - if spot_t >= target already, fills ~immediately at market (~spot_t)
        - else fills on first day whose HIGH >= target, at max(target, open)
          (limit orders fill at limit price or better)
        - if never fills, hold USD to window end, convert at spot_end.
        FCD interest accrues USD until the fill/exit date."""
        d = pd.Timestamp(e["date"])
        fwd = thb_high_g.loc[d:]
        fwd = fwd[fwd.index <= d + pd.Timedelta(days=90)]
        if e["spot_t"] >= target:
            # already through the limit -> immediate fill at market
            return (1 + r_fcd * 0.0) * e["spot_t"], str(d.date())
        hit = fwd[fwd >= target]
        if len(hit):
            fd = hit.index[0]
            dt = (fd - d).days / 365.0
            return (1 + r_fcd * dt) * target, str(fd.date())
        dt = e["window_days"] / 365.0
        return (1 + r_fcd * dt) * e["spot_end"], None

    global thb_high_g
    thb_high_g = thb_high_global

    grid = []
    for r_fcd in [0.0, 0.015, 0.03]:
        for tgt in [34.50, 35.00, 35.50, 36.00, 37.00]:
            diffs, wins, fills = [], 0, 0
            for e in complete:
                s1 = e["spot_t"]
                s2, fd = s2_limit_fill(e, r_fcd, tgt)
                diffs.append(s2 - s1)
                wins += int(s2 > s1)
                fills += int(fd is not None)
            diffs = np.array(diffs)
            base = np.mean([e["spot_t"] for e in complete])
            grid.append(dict(r_fcd=r_fcd, target=tgt, n=len(complete),
                             mean_diff=round(float(diffs.mean()), 4),
                             median_diff=round(float(np.median(diffs)), 4),
                             win_rate=round(wins / len(diffs), 3),
                             fill_rate=round(fills / len(diffs), 3),
                             pct_mean=round(float(diffs.mean() / base * 100), 3)))

    # S3: hold USD to end, convert at spot_end (no limit) — isolates wait value
    s3 = []
    for e in complete:
        dt = e["window_days"] / 365.0
        s3.append((1 + 0.015 * dt) * e["spot_end"] - e["spot_t"])
    s3 = np.array(s3)

    detail = []
    for e in events:
        s1 = e["spot_t"]
        s2, fd = s2_limit_fill(e, 0.015, 35.00)
        detail.append(dict(date=e["date"], complete=e["complete"],
                           spot_t=s1, max90=e["max_high"], spot_end=e["spot_end"],
                           s2_t35=round(s2, 3), fill=fd,
                           diff_pct=round((s2 / s1 - 1) * 100, 2)))
    return {"grid": grid,
            "hold_to_end_r1.5": {"mean_diff": round(float(s3.mean()), 4),
                                 "win_rate": round(float((s3 > 0).mean()), 3),
                                 "n": len(complete)},
            "n_complete": len(complete), "n_partial": len(partial),
            "detail": detail}


thb_high_global = None


# ---------------------------------------------------------------- C
def _fmt_idx(x):
    return dstr(x)


def var_granger(df, maxlag=10):
    from statsmodels.tsa.api import VAR
    from statsmodels.tsa.stattools import grangercausalitytests
    df = df.dropna()
    if len(df) < 60:
        return {"error": f"too few obs ({len(df)})"}
    try:
        m = VAR(df)
        sel = m.select_order(maxlags=maxlag)
        lag = int(sel.aic) if sel.aic else int(sel.selected_orders.get("aic", 1))
        lag = max(1, min(lag, maxlag))
        res = m.fit(lag)
        out = {"n": int(len(df)), "lag_aic": lag,
               "range": [_fmt_idx(df.index[0]), _fmt_idx(df.index[-1])]}
        gc = {}
        cols = list(df.columns)
        for y in cols:
            for x in cols:
                if x == y:
                    continue
                try:
                    gt = grangercausalitytests(df[[y, x]], maxlag=lag)
                    p = gt[lag][0]["ssr_ftest"][1]
                    gc[f"{x}->{y}"] = round(float(p), 5)
                except Exception as ex:
                    gc[f"{x}->{y}"] = f"err:{type(ex).__name__}"
        out["granger_p"] = gc
        return out
    except Exception as e:
        return {"error": str(e)}


def hyp_c_daily(xau, thb, dxy):
    df = pd.DataFrame({"xau": xau, "thb": thb["close"], "dxy": dxy}).dropna()
    r = np.log(df / df.shift(1)).dropna()
    r.columns = ["dln_xau", "dln_thb", "dln_dxy"]
    full = var_granger(r)
    pairs = {}
    for a, b in [("dln_xau", "dln_thb"), ("dln_dxy", "dln_thb"), ("dln_xau", "dln_dxy")]:
        pairs[f"{a}|{b}"] = var_granger(r[[a, b]])
    return {"full3": full, "pairs": pairs}


def session_returns(sym_df):
    df = sym_df[["close"]].dropna().copy()
    df["lr"] = np.log(df["close"] / df["close"].shift(1))
    df = df.dropna()
    df["hour"] = df.index.hour
    df["date"] = df.index.date
    out = {}
    for sname, (lo, hi) in SESSIONS.items():
        sub = df[(df["hour"] >= lo) & (df["hour"] < hi)]
        out[sname] = sub.groupby("date")["lr"].sum()
    return out


def hyp_c_sessions():
    gc = load_bars("gc_f_1h.csv", base=LAB)
    thb = load_bars("thb_x_1h.csv")
    dxy = load_bars("dxy_1h.csv")
    t0 = max(gc.index[0], thb.index[0], dxy.index[0])
    t1 = min(gc.index[-1], thb.index[-1], dxy.index[-1])
    gc, thb, dxy = gc.loc[t0:t1], thb.loc[t0:t1], dxy.loc[t0:t1]

    res = {"window": [str(t0), str(t1)]}
    for sname in SESSIONS:
        parts = {}
        for label, df in [("xau", gc), ("thb", thb), ("dxy", dxy)]:
            parts[label] = session_returns(df)[sname]
        j = pd.concat(parts, axis=1, keys=["xau", "thb", "dxy"]).dropna()
        if len(j) < 40:
            res[sname] = {"error": f"too few obs {len(j)}"}
            continue
        j.columns = ["dln_xau", "dln_thb", "dln_dxy"]
        res[sname] = var_granger(j)
    return res


def main():
    global thb_high_global
    OUT.mkdir(parents=True, exist_ok=True)
    xau, thb, dxy = load_daily()
    thb_high_global = thb["high"]
    print(f"daily: xau {xau.index[0].date()}..{xau.index[-1].date()} "
          f"({len(xau)}), thb {thb.index[0].date()}..{thb.index[-1].date()}, "
          f"dxy {dxy.index[0].date()}..{dxy.index[-1].date()}")

    results = {}
    results["A"] = hyp_a(xau)
    print("A:", {k: v for k, v in results["A"].items() if "rows" not in str(k)})
    print("  band_ep:", {k: v for k, v in results["A"]["band_episodes"].items() if k != "rows"})
    print("  any_ep:", {k: v for k, v in results["A"]["any_touch_episodes"].items() if k != "rows"})
    print("  baseline:", results["A"]["baseline"])

    ev = hyp_b(xau, thb)
    results["B"] = hyp_b_strategies(ev)
    print("B: n_complete", results["B"]["n_complete"], "n_partial", results["B"]["n_partial"])
    for g in results["B"]["grid"]:
        if g["r_fcd"] == 0.015:
            print("  ", g)

    results["C_daily"] = hyp_c_daily(xau, thb, dxy)
    print("C daily full3:", results["C_daily"]["full3"].get("granger_p"))
    results["C_sessions"] = hyp_c_sessions()
    for s, v in results["C_sessions"].items():
        if s != "window":
            print("C sess", s, ":", v.get("granger_p", v.get("error")))

    with open(OUT / "results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print("wrote", OUT / "results.json")


if __name__ == "__main__":
    main()
