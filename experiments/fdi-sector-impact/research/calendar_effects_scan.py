#!/usr/bin/env python3
"""Calendar-effects scan on SET50 (card ops-scheduled-events-alpha,
anomaly 2): turn-of-month, pre-holiday, December tax-loss selling,
quarter-end window dressing.

Universe: point-in-time SET50 members from
experiments/gold-thb-usd-causality/data/set_constituents_pit.csv
(valid_from/valid_to per semi-annual review). Prices: set_pit_stocks
(raw close; dividends are ~1-3%/yr and windows are days — disclosed,
same convention as event_study.py).

Two return series:
  * idx  — SET50 index log returns (cap-weighted, published)
  * ew   — equal-weight mean of that day's valid SET50 members'
           log returns (members with a finite return that day)

For each effect we report the REAL window mean, an all-days placebo
mean (every valid trading day is a control — the honest null for
dense calendar classes, per event_calendar.py precedent), a
month/quarter-matched placebo where geometry allows, iid t and a
cluster t (cluster = month for TOM, quarter for Q-end, year for Dec),
one-sided p_beat vs resampled placebo means, and an early/late
sample split for the decay check.

Pre-registered hypotheses (fixed before the run):
  H_TOM    : mean ret on [last_td_prev_month .. +3td into month] > 0
  H_PREHOL : ret on the session before a >=4-calendar-day trading
             gap > unconditional mean
  H_DEC    : December daily mean < other months (tax-loss selling);
             Nov-losers underperform Nov-winners inside December and
             rebound in January
  H_QEND   : mean ret in [-2,+2]td around quarter end > placebo;
             winner-minus-loser spread elevated in last week of qtr

Run: ../../.venv-lab/bin/python research/calendar_effects_scan.py
Outputs: data/calendar_effects_scan.json + .csv detail
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scheduled_events_lib as L  # noqa: E402

OUT = os.path.join(L.EXP, "data")
PIT_CSV = os.path.join(L.DATA, "set_constituents_pit.csv")
START, END = "2005-01-01", "2026-12-31"


# ---------------------------------------------------------------- data
def load_member_returns():
    """Return (R, members_by_day): R = DataFrame days x symbols of log
    returns on the SET trading calendar; members_by_day = dict
    pos->list[symbol] of valid SET50 members."""
    pit = pd.read_csv(PIT_CSV, parse_dates=["valid_from", "valid_to"])
    s50 = pit[pit["index"] == "SET50"]
    syms = sorted(set(s50["symbol"]) |
                  set(s50["symbol"]))  # noqa: F841 (clarity)
    syms = sorted(s50["symbol"].unique())
    have = {s for s in syms if os.path.exists(os.path.join(L.PIT, s + ".csv"))}
    missing = sorted(set(syms) - have)
    print(f"SET50 PIT symbols: {len(syms)} unique, {len(have)} with prices, "
          f"missing: {missing}")

    bench = L.bench_frame("SET50")
    cal = bench["date"]
    cal = cal[(cal >= pd.Timestamp(START)) & (cal <= pd.Timestamp(END))]

    px = {}
    for s in sorted(have):
        ser = L.load_px(s)
        if ser is None:
            continue
        sub = ser.reindex(cal).ffill()
        if sub.notna().sum() > 100:
            px[s] = np.log(sub / sub.shift(1))
    R = pd.DataFrame(px)                      # days x symbols, log ret
    R.index = cal.values

    # membership per day
    day_pos = {d: i for i, d in enumerate(cal)}
    mem = {i: [] for i in range(len(cal))}
    for _, r in s50.iterrows():
        if r["symbol"] not in have:
            continue
        lo = day_pos.get(cal[cal >= r["valid_from"]].min()
                         if (cal >= r["valid_from"]).any() else None)
        hi = day_pos.get(cal[cal <= r["valid_to"]].max()
                         if (cal <= r["valid_to"]).any() else None)
        # simpler: boolean mask over cal
        m = (cal >= r["valid_from"]) & (cal <= r["valid_to"])
        for i in np.where(m.values)[0]:
            mem[i].append(r["symbol"])
    return R, mem, cal, bench


def ew_series(R, mem, cal):
    """EW mean member return per day (members with finite ret)."""
    out = np.full(len(cal), np.nan)
    Rv = R.values
    cols = {c: j for j, c in enumerate(R.columns)}
    for i, syms in mem.items():
        idx = [cols[s] for s in syms if s in cols]
        if not idx:
            continue
        row = Rv[i, idx]
        row = row[np.isfinite(row)]
        if len(row) >= 10:                     # need breadth
            out[i] = row.mean()
    return pd.Series(out, index=cal)


# ------------------------------------------------------- calendar tags
def calendar_tags(cal):
    """Per-position tags on the trading calendar."""
    n = len(cal)
    tags = {k: np.zeros(n, dtype=bool) for k in
            ["tom_win", "tom_day", "prehol", "posthol", "dec",
             "qend_win", "qend_last3", "qstart_first3", "jan"]}
    dates = pd.DatetimeIndex(cal)
    # month boundaries
    mfirst = dates.to_period("M").to_timestamp()
    # position of first td of each month
    first_td = {}
    for i, d in enumerate(dates):
        p = d.to_period("M")
        if p not in first_td:
            first_td[p] = i
    # last td of each month = first_td[next] - 1
    periods = sorted(first_td)
    last_td = {}
    for k, p in enumerate(periods[:-1]):
        last_td[p] = first_td[periods[k + 1]] - 1
    last_td[periods[-1]] = n - 1

    # TOM window: LTD(prev) .. FTD+2  => rel to FTD: [-1,+2]
    for p, i0 in first_td.items():
        for off in (-1, 0, 1, 2):
            j = i0 + off
            if 0 <= j < n:
                tags["tom_win"][j] = True
                if off == 0:
                    tags["tom_day"][j] = True

    # trading gaps (calendar days to next session)
    gap_next = np.full(n, np.nan)
    for i in range(n - 1):
        gap_next[i] = (dates[i + 1] - dates[i]).days
    tags["prehol"] = np.isfinite(gap_next) & (gap_next >= 4)
    post = np.zeros(n, dtype=bool)
    post[1:] = tags["prehol"][:-1]
    tags["posthol"] = post

    tags["dec"] = np.array([d.month == 12 for d in dates])
    tags["jan"] = np.array([d.month == 1 for d in dates])

    # quarter ends: last td of Mar/Jun/Sep/Dec + first 3 td of next qtr
    q_first = {}
    for i, d in enumerate(dates):
        qp = d.to_period("Q")
        if qp not in q_first:
            q_first[qp] = i
    qps = sorted(q_first)
    q_last = {}
    for k, qp in enumerate(qps[:-1]):
        q_last[qp] = q_first[qps[k + 1]] - 1
    q_last[qps[-1]] = n - 1
    for qp, i_last in q_last.items():
        for off in (-2, -1, 0, 1, 2):
            j = i_last + off
            if 0 <= j < n:
                tags["qend_win"][j] = True
        for off in (1, 2, 3):                     # first 3 td next qtr
            j = i_last + off
            if 0 <= j < n:
                tags["qstart_first3"][j] = True
        for off in (-2, -1, 0):
            j = i_last + off
            if 0 <= j < n:
                tags["qend_last3"][j] = True
    return tags, dates, gap_next


# ------------------------------------------------------------- stats
def bucket_test(ret, mask, label):
    """Mean ret in bucket vs all other days. Returns dict."""
    r = ret.values.astype(float)
    m = mask & np.isfinite(r)
    a = r[m]
    b = r[~m & np.isfinite(r)]
    mean, t, nn = L.ols_t(a)
    # excess vs complement
    exc = mean - (b.mean() if len(b) else np.nan)
    # crude t on difference via Welch
    if len(a) > 2 and len(b) > 2:
        se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
        td = exc / se if se > 0 else np.nan
    else:
        td = np.nan
    return {"effect": label, "n_in": int(nn), "mean_in": mean,
            "t_in": t, "mean_out": float(b.mean()) if len(b) else np.nan,
            "excess": exc, "t_diff": td}


def window_car_test(ser, cal, anchors, lo, hi, bench_ret=None,
                    label="", cluster_key=None):
    """Sum of log returns over [t0+lo, t0+hi] for each anchor position.
    If bench_ret given -> abnormal = sum(ret - bench_ret) approx
    (raw window vs bench same window — not market-model, disclosed).
    Returns per-window values, dates, clusters."""
    vals, dts, cls = [], [], []
    r = ser.values.astype(float)
    b = bench_ret.values.astype(float) if bench_ret is not None else None
    for a in anchors:
        i0, i1 = a + lo, a + hi
        if i0 < 0 or i1 >= len(r):
            continue
        seg = r[i0:i1 + 1]
        seg = seg[np.isfinite(seg)]
        if len(seg) < (i1 - i0):                # require full window
            continue
        v = float(np.nansum(seg))
        if b is not None:
            bb = b[i0:i1 + 1]
            ok = np.isfinite(bb)
            v = float(np.nansum(seg[ok] - bb[ok])) if ok.sum() else np.nan
        vals.append(v)
        dts.append(cal[i0])
        cls.append(cluster_key(cal[i0]) if cluster_key else cal[i0])
    return np.array(vals), np.array(dts), np.array(cls)


def placebo_windows(ser, cal, n_real, lo, hi, exclude_td=15,
                    bench_ret=None, seed=7, n_draw=4000):
    """Random anchors -> window sums. Returns flat array of placebo
    window values (one per draw)."""
    rng = np.random.default_rng(seed)
    r = ser.values.astype(float)
    b = bench_ret.values.astype(float) if bench_ret is not None else None
    w = hi - lo + 1
    vals = []
    tries = 0
    while len(vals) < n_draw and tries < n_draw * 30:
        tries += 1
        a = int(rng.integers(-lo, len(r) - hi))
        # exclusion handled by caller via anchors_real? keep simple:
        seg = r[a + lo:a + hi + 1]
        if not np.isfinite(seg).all():
            continue
        v = float(seg.sum())
        if b is not None:
            bb = b[a + lo:a + hi + 1]
            if not np.isfinite(bb).all():
                continue
            v = float((seg - bb).sum())
        vals.append(v)
    return np.array(vals)


def pbeat(real_mean, plac):
    plac = plac[np.isfinite(plac)]
    if len(plac) < 10:
        return np.nan
    return float((plac >= real_mean).mean())


def run():
    R, mem, cal, bench = load_member_returns()
    cal = pd.DatetimeIndex(cal)
    idx_ret = bench.set_index("date")["ret"]
    idx_ret.index = pd.DatetimeIndex(idx_ret.index)
    ew = ew_series(R, mem, cal)
    bench_ret_aligned = idx_ret.reindex(cal).values

    tags, dates, gap_next = calendar_tags(cal)
    n = len(cal)

    results = {"n_days": n,
               "span": [str(cal[0].date()), str(cal[-1].date())],
               "n_prehol_days": int(tags["prehol"].sum()),
               "effects": []}
    detail_rows = []

    series = {"idx": idx_ret.reindex(cal), "ew": ew}

    # ---- H_TOM: window [-1,+2] around first td of month ------------
    first_td_idx = [i for i in range(n)
                    if i == 0 or cal[i].month != cal[i - 1].month]
    # keep only anchors fully inside sample with full window
    anchors = [a for a in first_td_idx if a - 1 >= 0 and a + 2 < n]
    for name, ser in series.items():
        vals, dts, cls = window_car_test(
            ser, cal, anchors, -1, 2,
            bench_ret=pd.Series(bench_ret_aligned, index=cal)
            if name == "ew" else None,
            label="tom", cluster_key=lambda d: d.to_period("M"))
        # for idx series, "abnormal" vs itself is meaningless -> use raw
        if name == "idx":
            vals, dts, cls = window_car_test(ser, cal, anchors, -1, 2,
                                              label="tom",
                                              cluster_key=lambda d: d.to_period("M"))
        plac = placebo_windows(ser, cal, len(vals), -1, 2,
                               bench_ret=pd.Series(bench_ret_aligned, index=cal)
                               if name == "ew" else None, seed=11)
        mean, t, nn = L.ols_t(vals)
        cm, ct, cn = L.cluster_t(vals, cls)
        pb = pbeat(mean, plac)
        e = {"effect": "turn_of_month", "series": name, "window": "[-1,+2]td",
             "n": nn, "mean": mean, "t": t, "cluster_t": ct,
             "cluster": "month", "placebo_mean": float(np.nanmean(plac)),
             "p_beat": pb,
             "excess_vs_placebo": mean - float(np.nanmean(plac))}
        me, te, ne, ml, tl, nl = L.split_half(vals, dts)
        e["early"] = {"mean": me, "t": te, "n": ne}
        e["late"] = {"mean": ml, "t": tl, "n": nl}
        results["effects"].append(e)
        for v, d in zip(vals, dts):
            detail_rows.append({"effect": "turn_of_month", "series": name,
                                "date": d.date(), "value": v})

    # ---- H_PREHOL: session before >=4d gap --------------------------
    for name, ser in series.items():
        r = ser.values.astype(float)
        m = tags["prehol"] & np.isfinite(r)
        res = bucket_test(ser, m, "prehol_day0")
        res["series"] = name
        res["effect"] = "pre_holiday"
        # post-holiday day too
        m2 = tags["posthol"] & np.isfinite(r)
        res2 = bucket_test(ser, m2, "posthol_day0")
        res2["series"] = name
        res2["effect"] = "post_holiday"
        # window [0,+1] raw sum around prehol anchor
        anchors = np.where(tags["prehol"])[0]
        anchors = [a for a in anchors if a + 1 < n]
        vals, dts, cls = window_car_test(ser, cal, anchors, 0, 1,
                                          label="prehol_w01")
        plac = placebo_windows(ser, cal, len(vals), 0, 1, seed=13)
        mean, t, nn = L.ols_t(vals)
        res3 = {"effect": "pre_holiday_w01", "series": name, "n": nn,
                "mean": mean, "t": t,
                "placebo_mean": float(np.nanmean(plac)),
                "p_beat": pbeat(mean, plac),
                "excess_vs_placebo": mean - float(np.nanmean(plac))}
        me, te, ne, ml, tl, nl = L.split_half(vals, dts)
        res3["early"] = {"mean": me, "t": te, "n": ne}
        res3["late"] = {"mean": ml, "t": tl, "n": nl}
        results["effects"] += [res, res2, res3]
        for v, d in zip(vals, dts):
            detail_rows.append({"effect": "pre_holiday_w01", "series": name,
                                "date": d.date(), "value": v})

    # ---- H_DEC: December daily mean + loser/winner split ------------
    for name, ser in series.items():
        res = bucket_test(ser, tags["dec"], "december_daily")
        res["series"] = name
        res["effect"] = "december_daily"
        results["effects"].append(res)

    # December-window event study: anchor = first td of December,
    # window [0,+20] (~1 month); placebo = first td of OTHER months.
    dec_first = [i for i in range(n)
                 if cal[i].month == 12 and
                 (i == 0 or cal[i - 1].month != 12)]
    other_first = [i for i in range(n)
                   if cal[i].month != 12 and
                   (i == 0 or cal[i - 1].month != cal[i].month)]
    dec_first = [a for a in dec_first if a + 20 < n]
    other_first = [a for a in other_first if a + 20 < n]
    for name, ser in series.items():
        vals, dts, cls = window_car_test(ser, cal, dec_first, 0, 20,
                                          label="dec_w020",
                                          cluster_key=lambda d: d.year)
        ovals, _, _ = window_car_test(ser, cal, other_first, 0, 20,
                                      label="mo_w020",
                                      cluster_key=lambda d: d.year)
        mean, t, nn = L.ols_t(vals)
        cm, ct, cn = L.cluster_t(vals, cls)
        plac = placebo_windows(ser, cal, len(vals), 0, 20, seed=17)
        res = {"effect": "december_window_d0_20", "series": name,
               "window": "[0,+20]td from first Dec td",
               "n": nn, "mean": mean, "t": t, "cluster_t": ct,
               "cluster": "year",
               "placebo_mean": float(np.nanmean(plac)),
               "same_geom_other_months_mean": float(np.nanmean(ovals)),
               "n_other_months": len(ovals),
               "p_beat": pbeat(mean, plac),
               "excess_vs_placebo": mean - float(np.nanmean(plac))}
        me, te, ne, ml, tl, nl = L.split_half(vals, dts)
        res["early"] = {"mean": me, "t": te, "n": ne}
        res["late"] = {"mean": ml, "t": tl, "n": nl}
        results["effects"].append(res)
        for v, d in zip(vals, dts):
            detail_rows.append({"effect": "december_window_d0_20",
                                "series": name, "date": d.date(),
                                "value": v})

    # ---- H_DEC loser/winner: Nov ret -> Dec ret, Jan rebound --------
    # per member per year: ret Nov (td month==11), Dec, Jan(next yr)
    dec_lw = []
    for yr in range(2005, 2027):
        for ser_name, panel in (("ew", ew),):
            pass
    # do it on the EW basket (single series) and also report per-member
    # breadth: fraction of members with negative Nov ret that under/
    # outperform in Dec.
    nov_mask = np.array([d.month == 11 for d in cal])
    dec_mask = tags["dec"]
    jan_mask = tags["jan"]
    yrs = sorted(set(d.year for d in cal))
    spreads = []
    for y in yrs:
        m_nov = nov_mask & np.array([d.year == y for d in cal])
        m_dec = dec_mask & np.array([d.year == y for d in cal])
        m_jan = jan_mask & np.array([d.year == y + 1 for d in cal])
        if m_nov.sum() < 5 or m_dec.sum() < 5:
            continue
        # basket-level: Nov return vs Dec return same year
        nov_ret = float(np.nansum(ew.values[m_nov]))
        dec_ret = float(np.nansum(ew.values[m_dec]))
        jan_ret = float(np.nansum(ew.values[m_jan])) if m_jan.sum() else np.nan
        spreads.append({"year": y, "nov": nov_ret, "dec": dec_ret,
                        "jan": jan_ret})
    sp = pd.DataFrame(spreads)
    if len(sp):
        # correlation Nov->Dec (tax-loss: weak Nov -> weak Dec?)
        cc = sp[["nov", "dec"]].corr().iloc[0, 1]
        cd = sp[["dec", "jan"]].corr().iloc[0, 1] \
            if sp["jan"].notna().sum() > 5 else np.nan
        results["dec_nov_dec_corr"] = float(cc)
        results["dec_dec_jan_corr"] = (float(cd) if np.isfinite(cd)
                                       else None)
        results["dec_yearly"] = sp.round(4).to_dict("records")

    # per-member loser/winner December spread (broadest test):
    # each year, rank members by Nov return; Dec spread = mean(Dec ret
    # of bottom-half) - mean(Dec ret of top-half); Jan rebound likewise.
    lw_rows = []
    Rdf = R.copy()
    Rdf.index = cal
    mem_by_year = {}
    for i, syms in mem.items():
        y = cal[i].year
        mem_by_year.setdefault(y, set()).update(syms)
    for y in range(2006, 2027):
        m_nov = np.array([d.month == 11 and d.year == y for d in cal])
        m_dec = np.array([d.month == 12 and d.year == y for d in cal])
        m_jan = np.array([d.month == 1 and d.year == y + 1 for d in cal])
        if m_nov.sum() < 5 or m_dec.sum() < 5:
            continue
        nov = Rdf[m_nov].sum(axis=0, skipna=True, min_count=10)
        dec = Rdf[m_dec].sum(axis=0, skipna=True, min_count=5)
        jan = Rdf[m_jan].sum(axis=0, skipna=True, min_count=5) \
            if m_jan.sum() else pd.Series(dtype=float)
        common = nov.dropna().index.intersection(dec.dropna().index)
        if len(common) < 15:
            continue
        nov_r, dec_r = nov[common], dec[common]
        med = nov_r.median()
        losers = nov_r[nov_r <= med].index
        winners = nov_r[nov_r > med].index
        if len(losers) < 5 or len(winners) < 5:
            continue
        dec_spread = float(dec_r[losers].mean() - dec_r[winners].mean())
        jan_spread = float(jan[losers].mean() - jan[winners].mean()) \
            if len(jan) else np.nan
        lw_rows.append({"year": y, "n": len(common),
                        "dec_loser_minus_winner": dec_spread,
                        "jan_loser_minus_winner": jan_spread})
    lw = pd.DataFrame(lw_rows)
    if len(lw):
        m_, t_, nn_ = L.ols_t(lw["dec_loser_minus_winner"].values)
        results["dec_lw_dec_spread"] = {
            "n_years": int(nn_), "mean": m_, "t": t_,
            "note": "negative = losers underperform in Dec (tax-loss sell)"}
        jv = lw["jan_loser_minus_winner"].dropna().values
        if len(jv) > 5:
            mj, tj, nj = L.ols_t(jv)
            results["dec_lw_jan_rebound"] = {
                "n_years": int(nj), "mean": mj, "t": tj,
                "note": "positive = losers rebound in Jan"}
        results["dec_lw_yearly"] = lw.round(4).to_dict("records")

    # ---- H_DEC placebo: same loser/winner spread in EVERY month -----
    # Sort members by prior-calendar-month return, measure loser-minus-
    # winner return inside month m. If December's spread is not more
    # negative than other months', the Dec effect is just short-term
    # continuation (momentum), not tax-loss selling.
    Rdf = R.copy()
    Rdf.index = cal
    allm = []
    for y in range(2006, 2027):
        for mo in range(2, 13):                   # need prior month
            m_prev = np.array([d.month == mo - 1 and d.year == y
                               for d in cal])
            m_cur = np.array([d.month == mo and d.year == y
                              for d in cal])
            if m_prev.sum() < 5 or m_cur.sum() < 5:
                continue
            prev = Rdf[m_prev].sum(axis=0, skipna=True, min_count=10)
            cur = Rdf[m_cur].sum(axis=0, skipna=True, min_count=5)
            common = prev.dropna().index.intersection(cur.dropna().index)
            if len(common) < 15:
                continue
            prev_r, cur_r = prev[common], cur[common]
            med = prev_r.median()
            lo_ = prev_r[prev_r <= med].index
            hi_ = prev_r[prev_r > med].index
            if len(lo_) < 5 or len(hi_) < 5:
                continue
            allm.append({"year": y, "month": mo,
                         "spread": float(cur_r[lo_].mean()
                                         - cur_r[hi_].mean()),
                         "is_dec": mo == 12})
    alm = pd.DataFrame(allm)
    if len(alm):
        dec_s = alm[alm["is_dec"]]["spread"].values
        oth_s = alm[~alm["is_dec"]]["spread"].values
        md, td_, nd = L.ols_t(dec_s)
        mo_, to, no = L.ols_t(oth_s)
        # Welch t on dec vs other
        if nd > 2 and no > 2:
            se = math.sqrt(dec_s.var(ddof=1) / nd + oth_s.var(ddof=1) / no)
            t_dec_vs_oth = (md - mo_) / se if se > 0 else np.nan
        else:
            t_dec_vs_oth = np.nan
        results["dec_lw_allmonths"] = {
            "dec_mean": md, "dec_t": td_, "dec_n": int(nd),
            "other_mean": mo_, "other_t": to, "other_n": int(no),
            "dec_minus_other": md - mo_,
            "t_dec_vs_other": (float(t_dec_vs_oth)
                               if np.isfinite(t_dec_vs_oth) else None),
            "note": "dec_mean << other_mean => December-specific "
                    "tax-loss signature; similar => plain momentum"}
        results["dec_lw_allmonths_rows"] = alm.round(4).to_dict("records")

    # ---- H_QEND: [-2,+2]td around quarter end ------------------------
    q_first_idx = [i for i in range(n)
                   if i == 0 or cal[i].quarter != cal[i - 1].quarter
                   or cal[i].year != cal[i - 1].year]
    # anchor = first td of quarter; window [-3,+2] captures prev-q-end -2..+2?
    # simpler: anchor = last td of quarter -> find via next q-first -1
    qfirst = {}
    for i, d in enumerate(cal):
        qp = (d.year, d.quarter)
        if qp not in qfirst:
            qfirst[qp] = i
    qps = sorted(qfirst)
    qlast = {}
    for k, qp in enumerate(qps[:-1]):
        qlast[qp] = qfirst[qps[k + 1]] - 1
    qlast[qps[-1]] = n - 1
    anchors_q = [i for i in qlast.values() if i - 2 >= 0 and i + 2 < n]
    for name, ser in series.items():
        vals, dts, cls = window_car_test(ser, cal, anchors_q, -2, 2,
                                          label="qend_w",
                                          cluster_key=lambda d: d.to_period("Q"))
        plac = placebo_windows(ser, cal, len(vals), -2, 2, seed=19)
        mean, t, nn = L.ols_t(vals)
        cm, ct, cn = L.cluster_t(vals, cls)
        res = {"effect": "quarter_end_w_m2_p2", "series": name,
               "window": "[-2,+2]td around last td of quarter",
               "n": nn, "mean": mean, "t": t, "cluster_t": ct,
               "cluster": "quarter",
               "placebo_mean": float(np.nanmean(plac)),
               "p_beat": pbeat(mean, plac),
               "excess_vs_placebo": mean - float(np.nanmean(plac))}
        me, te, ne, ml, tl, nl = L.split_half(vals, dts)
        res["early"] = {"mean": me, "t": te, "n": ne}
        res["late"] = {"mean": ml, "t": tl, "n": nl}
        results["effects"].append(res)
        for v, d in zip(vals, dts):
            detail_rows.append({"effect": "quarter_end_w_m2_p2",
                                "series": name, "date": d.date(),
                                "value": v})

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "calendar_effects_scan.json"), "w") as f:
        json.dump(results, f, indent=1, default=str)
    pd.DataFrame(detail_rows).to_csv(
        os.path.join(OUT, "calendar_effects_scan_detail.csv"), index=False)

    # console digest
    print(f"\n=== calendar effects scan | {results['span']} | "
          f"{n} td | prehol days={results['n_prehol_days']} ===")
    for e in results["effects"]:
        if "mean" in e:
            print(f"{e['effect']:>26} {e.get('series',''):>4} "
                  f"n={e.get('n', e.get('n_in', 0)):>4} "
                  f"mean={e.get('mean', e.get('mean_in', float('nan'))):+.4f} "
                  f"t={e.get('t', e.get('t_in', float('nan'))):+.2f} "
                  f"p_beat={e.get('p_beat', float('nan'))}")
    print("dec_nov_dec_corr:", results.get("dec_nov_dec_corr"),
          "dec_dec_jan_corr:", results.get("dec_dec_jan_corr"))
    print("dec_lw_dec_spread:", results.get("dec_lw_dec_spread"))
    print("dec_lw_jan_rebound:", results.get("dec_lw_jan_rebound"))


if __name__ == "__main__":
    run()
