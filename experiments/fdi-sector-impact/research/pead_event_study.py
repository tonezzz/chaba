#!/usr/bin/env python3
"""PEAD event study on SET (card lab-set-pead-study, Phase 1a).

Events: F45 earnings announcements built by pead_build_events.py
(data/pead_events.csv).  Surprise: eps_yoy (actual EPS vs same-basis
year-ago, card's pre-registered fallback — Yahoo estimate coverage is
documented in the report) with optional Yahoo-estimate surprise merge
when data/pead_yahoo/earnings_dates.json exists.

CARs: single-index market model vs SET index, estimation [-60,-11],
min 30 obs — identical convention to event_study.py (es.car reused on
single-stock return panels).  Windows p5/p20/p63 (0..5/20/63 td) plus
d0 and m5_0.

t0 rule (pre-registered):
  announce_time >= 16:30 (after close) or non-trading day
      -> first trading day STRICTLY AFTER announce date
  announce_time < 16:30 (pre-market / lunch filings)
      -> announce date itself if a trading day, else next trading day
  intraday flag kept; ~30% of events are intraday and their day-0
  return partially predates the filing — disclosed, not hidden.

Surprise rank: cross-sectional rank of eps_yoy within fiscal cohort
(endDate year-quarter) -> terciles T1(low)/T2/T3(high).  sue (time-
series surprise) and np_yoy carried as robustness columns.

Placebo (pre-registered):
  shifted  — same events, t0 shifted +/-126 trading days on the SAME
             ticker, rejecting pseudo-windows overlapping any of that
             ticker's earnings events +/-10td (non-event pool)
  random   — era-matched random non-event trading days per ticker
             (same announce-year distribution), same CAR pipeline
Survival screen: real top-bottom tercile CAR spread must exceed the
placebo spread distribution (one-sided p<0.10) — same bar as
backtest.py.

Outputs (data/, gitignored): pead_cars.csv, pead_placebo.csv,
pead_summary.json
Run: python3 research/pead_event_study.py [--placebo-shift 1]
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
sys.path.insert(0, EXP)
import event_study as es  # noqa: E402

DATA = os.path.join(EXP, "data")
STOCKS = os.path.join(DATA, "set_stocks")
IDX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}
# es.WINDOWS covers d0/p5/p20/p63/m5_0; extend with POST-ENTRY windows —
# a trade entering at t0 close forfeits day-t0's return, so the
# tradeable drift lives in days t0+1..t0+H.
EXTRA_WINDOWS = {"d1_5": (1, 5), "d1_20": (1, 20), "d1_60": (1, 60),
                 "d6_20": (6, 20), "d21_60": (21, 60)}
es.WINDOWS.update(EXTRA_WINDOWS)
CAR_WINDOWS = ["d0", "p5", "p20", "p63", "m5_0",
               "d1_5", "d1_20", "d1_60", "d6_20", "d21_60"]
SHIFT_TD = 126
EXCL_TD = 10


def load_bench():
    df = pd.read_csv(os.path.join(STOCKS, "SET.csv"),
                     parse_dates=["date"]).sort_values("date") \
        .reset_index(drop=True)
    df["px"] = df["close"].astype(float)
    df["ret"] = np.log(df["px"] / df["px"].shift(1))
    return df


def load_stock(t, cal):
    p = os.path.join(STOCKS, t + ".csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    s = df.set_index("date")["close"].astype(float)
    s = s[~s.index.duplicated()]
    return s.reindex(cal).ffill()


def t0_for(announce, timestr, bench_dates, bmap):
    """First bench trading-day index for the event."""
    d = pd.Timestamp(announce).normalize()
    t = pd.Timestamp(timestr).time() if timestr else None
    after_close = (t is None or t >= pd.Timestamp("16:30").time())
    di = bmap.get(d)
    if after_close:
        # strictly after announce date
        fut = bench_dates[bench_dates > np.datetime64(d)]
        if len(fut) == 0:
            return None, True
        return bmap[fut[0]], True
    if di is not None:
        return di, False
    fut = bench_dates[bench_dates > np.datetime64(d)]
    if len(fut) == 0:
        return None, True
    return bmap[fut[0]], False


def car_for(px_series, bench_ret, t0i):
    """es.car on a single-stock panel (Series -> DataFrame col).

    es.car concats on index labels, so both sides must share the
    bench's RangeIndex — reset before calling (event_study.run does
    the same via panels[b].reset_index(drop=True))."""
    r = px_series.copy()
    pret = np.log(r / r.shift(1)).reset_index(drop=True)
    return es.car(pret, bench_ret, t0i)


def cohort_rank(s):
    """Cross-sectional percentile rank within group, NaN-safe."""
    return s.rank(pct=True)


def tercile_labels(df, col, cohort_col):
    """Tercile per fiscal cohort on col; returns Series T1/T2/T3."""
    out = pd.Series(index=df.index, dtype=object)
    for _, g in df.groupby(cohort_col):
        r = g[col].rank(method="first")
        n = len(g)
        lab = pd.Series(index=g.index, dtype=object)
        lab[r <= n / 3] = "T1"
        lab[(r > n / 3) & (r <= 2 * n / 3)] = "T2"
        lab[r > 2 * n / 3] = "T3"
        out.loc[g.index] = lab
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--placebo-shift", type=int, default=1)
    ap.add_argument("--placebo-random", type=int, default=300,
                    help="random non-event pseudo-events")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    E = pd.read_csv(os.path.join(DATA, "pead_events.csv"))
    E["announce"] = pd.to_datetime(E["announce"])
    E["endDate"] = pd.to_datetime(E["endDate"])
    # fiscal cohort = endDate year-quarter
    E["cohort"] = (E.endDate.dt.year.astype(str) + "Q" +
                   ((E.endDate.dt.month - 1) // 3 + 1).astype(str))

    bench = load_bench()
    bench = bench.reset_index(drop=True)
    bench_ret = bench["ret"]
    bench_dates = bench["date"].values
    bmap = {d: i for i, d in enumerate(bench_dates)}
    cal = bench["date"]

    # load all needed stock panels once
    tickers = sorted(E.ticker.unique())
    panels = {}
    for t in tickers:
        s = load_stock(t, cal)
        if s is not None and s.notna().sum() > 500:
            panels[t] = s
    print(f"bench {len(bench)} rows {bench.date.min().date()}.."
          f"{bench.date.max().date()}; panels {len(panels)}/{len(tickers)}")

    # ---------- real events ----------
    rows = []
    for _, r in E.iterrows():
        t = r.ticker
        if t not in panels:
            continue
        t0i, after = t0_for(r.announce, r.announce_t, bench_dates, bmap)
        if t0i is None or t0i < 70 or t0i + 127 >= len(bench):
            continue
        cars = car_for(panels[t], bench_ret, t0i)
        if cars is None or all(math.isnan(v) for v in cars.values()):
            continue
        rec = {"ticker": t, "announce": r.announce, "endDate": r.endDate,
               "cohort": r.cohort, "qlabel": r.qlabel, "months": r.months,
               "eps": r.eps, "eps_yoy": r.eps_yoy, "np_yoy": r.np_yoy,
               "sue": r.sue, "t0": bench_dates[t0i], "after_close": after,
               "kind": "real"}
        for w in CAR_WINDOWS:
            rec["car_" + w] = cars.get(w, math.nan)
        rows.append(rec)
    R = pd.DataFrame(rows)
    print(f"scored real events: {len(R)}")

    # ---------- Yahoo estimate-surprise merge (PRIMARY per card) ----
    # data/pead_yahoo/earnings_dates.json : {T: {data:[{date,
    #   eps_est, eps_act, surprise_pct}]}} — match by date proximity.
    yj = os.path.join(DATA, "pead_yahoo", "earnings_dates.json")
    R["yf_est"] = np.nan
    R["yf_act"] = np.nan
    R["yf_surprise"] = np.nan
    R["yf_match_days"] = np.nan
    if os.path.exists(yj):
        Y = json.load(open(yj))
        for t, v in Y.items():
            sub = R[R.ticker == t]
            if sub.empty or not v.get("data"):
                continue
            yd = [(pd.Timestamp(x["date"]), x) for x in v["data"]]
            for idx, r in sub.iterrows():
                best, bd = None, 1e9
                for ydt, x in yd:
                    dd = abs((ydt - r.announce).days)
                    if dd < bd:
                        bd, best = dd, x
                if best is not None and bd <= 12:
                    R.loc[idx, "yf_match_days"] = bd
                    if best.get("eps_est") is not None:
                        R.loc[idx, "yf_est"] = best["eps_est"]
                    if best.get("eps_act") is not None:
                        R.loc[idx, "yf_act"] = best["eps_act"]
                    est, act = best.get("eps_est"), best.get("eps_act")
                    if est is not None and act is not None:
                        if est != 0:
                            R.loc[idx, "yf_surprise"] = \
                                (act - est) / abs(est)
                        elif act != 0:
                            R.loc[idx, "yf_surprise"] = np.sign(act) * 9.9
        m = int(R.yf_surprise.notna().sum())
        print(f"yahoo surprise matched: {m}/{len(R)} "
              f"({m/len(R):.0%}); tickers covered: "
              f"{R[R.yf_surprise.notna()].ticker.nunique()}")

    # surprise terciles: PRIMARY = yf_surprise (est-surprise), fallback
    # eps_yoy where yahoo missing.  Rank within fiscal cohort.
    def add_terciles(df, col, name):
        d = df.dropna(subset=[col]).copy()
        d[name] = tercile_labels(d, col, "cohort")
        return d

    Rs = add_terciles(R, "yf_surprise", "tercile")
    n_yf = len(Rs)
    Rs2 = add_terciles(R.dropna(subset=["eps_yoy"]), "eps_yoy",
                       "tercile")
    print(f"scored: yahoo-surprise {n_yf}, eps_yoy-only "
          f"{len(Rs2)}")
    R["tercile"] = Rs["tercile"]
    R["tercile_yoy"] = Rs2["tercile"]
    Rss = Rs.dropna(subset=["sue"]).copy() if "sue" in Rs else Rs.iloc[0:0]
    if len(Rss):
        Rss["tercile_sue"] = tercile_labels(Rss, "sue", "cohort")

    # ---------- placebo: shifted announcements ----------
    prows = []
    # per-ticker earnings t0 set for exclusion (all scored events)
    ev_t0 = {}
    for _, r in R.iterrows():
        ev_t0.setdefault(r.ticker, []).append(
            bmap.get(pd.Timestamp(r.t0)))
    if args.placebo_shift:
        for _, r in Rs.iterrows():
            t = r.ticker
            t0i0 = bmap.get(pd.Timestamp(r.t0))
            if t0i0 is None:
                continue
            for sgn in (-1, 1):
                cand = t0i0 + sgn * SHIFT_TD
                if cand < 70 or cand + 127 >= len(bench):
                    continue
                # reject if within EXCL_TD of any real earnings t0
                ok = True
                for e in ev_t0.get(t, []):
                    if e is not None and abs(cand - e) <= EXCL_TD:
                        ok = False
                        break
                if not ok:
                    continue
                cars = car_for(panels[t], bench_ret, cand)
                if cars is None:
                    continue
                rec = {"ticker": t, "t0": bench_dates[cand],
                       "kind": "shift", "shift_td": sgn * SHIFT_TD,
                       "cohort": r.cohort, "tercile": r.tercile,
                       "eps_yoy": r.eps_yoy}
                for w in CAR_WINDOWS:
                    rec["car_" + w] = cars.get(w, math.nan)
                prows.append(rec)
    P_shift = pd.DataFrame(prows) if prows else pd.DataFrame()

    # ---------- placebo: random non-event days ----------
    rrows = []
    if args.placebo_random:
        # era-match: draw announce years from real events per ticker
        years = R.assign(y=R.announce.dt.year).groupby("ticker")["y"] \
            .apply(lambda s: list(s)).to_dict()
        n_try = 0
        while len(rrows) < args.placebo_random and n_try < args.placebo_random * 20:
            n_try += 1
            t = tickers[rng.integers(len(tickers))]
            if t not in panels:
                continue
            ys = years.get(t)
            if not ys:
                continue
            y = ys[rng.integers(len(ys))]
            # random trading day in that year
            idxs = np.where(bench_dates.astype("datetime64[Y]").astype(int)
                            == np.datetime64(f"{y}-01-01").astype(int))[0]
            idxs = idxs[(idxs >= 70) & (idxs + 127 < len(bench))]
            if len(idxs) == 0:
                continue
            cand = int(idxs[rng.integers(len(idxs))])
            # exclude near any earnings event of this ticker
            if any(e is not None and abs(cand - e) <= EXCL_TD
                   for e in ev_t0.get(t, [])):
                continue
            cars = car_for(panels[t], bench_ret, cand)
            if cars is None:
                continue
            rec = {"ticker": t, "t0": bench_dates[cand], "kind": "random",
                   "cohort": "", "tercile": rng.choice(["T1", "T2", "T3"]),
                   "eps_yoy": np.nan}
            for w in CAR_WINDOWS:
                rec["car_" + w] = cars.get(w, math.nan)
            rrows.append(rec)
    P_rand = pd.DataFrame(rrows) if rrows else pd.DataFrame()

    Pall = pd.concat([P_shift, P_rand], ignore_index=True) \
        if len(P_shift) or len(P_rand) else pd.DataFrame()

    R.to_csv(os.path.join(DATA, "pead_events_scored.csv"), index=False)
    Rs.to_csv(os.path.join(DATA, "pead_scored_yahoo.csv"), index=False)
    Rs2.to_csv(os.path.join(DATA, "pead_scored_epsyoy.csv"), index=False)
    if len(Pall):
        Pall.to_csv(os.path.join(DATA, "pead_placebo.csv"), index=False)

    # ---------- stats ----------
    summ = {"n_events": int(len(R)),
            "n_yahoo_surprise": int(n_yf),
            "n_epsyoy": int(len(Rs2)),
            "n_cohorts": int(Rs.cohort.nunique()),
            "n_tickers": int(Rs.ticker.nunique()),
            "primary_surprise": "yf_eps_est" if n_yf else "eps_yoy",
            "variants": {}}

    # per-variant loop: (name, scored df, tercile col)
    variants = [("yf_surprise", Rs, "tercile"),
                ("eps_yoy", Rs2, "tercile"),
                ("sue", Rss, "tercile_sue")]
    for name, df, tcol in variants:
        if len(df) == 0:
            continue
        blk = {"n": int(len(df)),
               "n_cohorts": int(df.cohort.nunique()),
               "n_tickers": int(df.ticker.nunique()),
               "windows": {}}
        for w in CAR_WINDOWS:
            c = "car_" + w
            d = df.dropna(subset=[c, tcol]).copy()
            if d.empty:
                continue
            means = d.groupby(tcol)[c].agg(["count", "mean"])
            pooled = (d[d[tcol] == "T3"][c].mean() -
                      d[d[tcol] == "T1"][c].mean())
            # cohort-level spreads -> honest t (events within a cohort
            # share market conditions; cohort is the effective unit)
            sp = {}
            for coh, g in d.groupby("cohort"):
                t3 = g[g[tcol] == "T3"][c]
                t1 = g[g[tcol] == "T1"][c]
                if len(t3) >= 3 and len(t1) >= 3:
                    sp[coh] = float(t3.mean() - t1.mean())
            sps = pd.Series(sp)
            ct = (float(sps.mean() / (sps.std() / math.sqrt(len(sps))))
                  if len(sps) > 2 and sps.std() > 0 else math.nan)
            blk["windows"][w] = {
                "tercile_means": {k: float(v["mean"]) for k, v in
                                  means.iterrows()},
                "tercile_n": {k: int(v["count"]) for k, v in
                              means.iterrows()},
                "pooled_t3_minus_t1": float(pooled),
                "cohort_spread_mean": float(sps.mean()) if len(sps)
                else math.nan,
                "cohort_spread_t": ct,
                "n_cohort_spreads": int(len(sps)),
            }
        summ["variants"][name] = blk

    # label-permutation placebo per variant: shuffle tercile labels
    # within fiscal cohort, recompute pooled T3-T1 spread per window.
    for name, df, tcol in variants:
        if len(df) == 0 or name not in summ["variants"]:
            continue
        work = df.copy()
        work["tercile"] = df[tcol]
        work = work.dropna(subset=["tercile"])
        if len(work) < 60:
            continue
        for w in CAR_WINDOWS:
            c = "car_" + w
            d = work.dropna(subset=[c])
            if len(d) < 30:
                continue
            real = float(d[d.tercile == "T3"][c].mean() -
                         d[d.tercile == "T1"][c].mean())
            cnt = tot = 0
            lab0 = d["tercile"].copy()
            dg = {coh: gg for coh, gg in d.groupby("cohort")}
            for _ in range(args.boot):
                lab = lab0.copy()
                for coh, gg in dg.items():
                    vals = gg["tercile"].values.copy()
                    rng.shuffle(vals)
                    lab.loc[gg.index] = vals
                t3 = d.loc[lab == "T3", c]
                t1 = d.loc[lab == "T1", c]
                if len(t3) == 0 or len(t1) == 0:
                    continue
                tot += 1
                if float(t3.mean() - t1.mean()) >= real:
                    cnt += 1
            summ["variants"][name]["windows"].setdefault(w, {})[
                "perm_p_ge"] = cnt / tot if tot else math.nan
            summ["variants"][name]["windows"][w][
                "perm_real_spread"] = real

    # announcement-time robustness on the primary variant: after-close
    # filings have clean t0; intraday filings' day-0 partially predates.
    if len(Rs):
        for flag, sub in Rs.groupby("after_close"):
            blk = {"n": int(len(sub)), "windows": {}}
            for w in ["d0", "p5", "p20", "d1_20", "d1_60"]:
                c = "car_" + w
                d = sub.dropna(subset=[c, "tercile"])
                if len(d) < 30:
                    continue
                pooled = float(d[d.tercile == "T3"][c].mean() -
                               d[d.tercile == "T1"][c].mean())
                blk["windows"][w] = {"pooled_t3_minus_t1": pooled,
                                     "n": int(len(d))}
            summ.setdefault("after_close_split", {})[str(flag)] = blk

    # shifted/random-date placebo summary: |CAR| at pseudo-events vs real
    if len(Pall):
        psum = {}
        for kind, g in Pall.groupby("kind"):
            psum[kind] = {w: {"n": int(g["car_" + w].notna().sum()),
                              "mean_abs": float(g["car_" + w].abs().mean()),
                              "mean": float(g["car_" + w].mean())}
                          for w in CAR_WINDOWS}
        summ["date_placebo"] = psum
        real_abs = {w: float(Rs["car_" + w].abs().mean())
                    for w in CAR_WINDOWS}
        summ["real_abs_car"] = real_abs

    with open(os.path.join(DATA, "pead_summary.json"), "w") as f:
        json.dump(summ, f, indent=2, default=str)
    print(json.dumps(summ, indent=2, default=str)[:6000])


if __name__ == "__main__":
    main()
