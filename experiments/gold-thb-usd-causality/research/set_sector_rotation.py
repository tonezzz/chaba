#!/usr/bin/env python3
"""SET sector/group rotation eval — card set-sector-rotation-eval (2026-14).

Tony's directive: does past sector (or finer industry-group) momentum
predict next-month sector returns on the SET? Sibling of the VI
momentum-interact eval but at MARKET level: momentum applied to
sectors/groups, not stocks.

Hypotheses:
  H1 SECTOR MOMENTUM : trailing 1/3/6/12m group return predicts next-month
                       group return (cross-sectional top-vs-bottom spread).
  H2 GLOBAL VS SECTOR: does the SET market direction add signal beyond
                       sector momentum? Tests: (a) spread conditioned on
                       market regime, (b) momentum on cross-sectionally
                       demeaned (market-removed) returns.
  H3 GRANULARITY    : coarse industry (~7) vs fine sector (~16) — which
                       level carries the signal?
  H4 LINKAGE/CLUSTER: cross-group lead-lag — does group i's month-t return
                       predict group j's month-(t+1) return? Plus
                       within- vs between-industry co-movement.

Data (all under --data, harvested on tony-dell):
  set_constituents_pit.csv  PIT index membership (SET50+SET100 union)
  set_pit_stocks/<T>.csv    daily OHLCV incl. delisted names (siamchart)
  set_pit_sectors.csv       CURRENT sector/industry snapshot per symbol
                            (live/fetch_set_sectors.py) — NOT point-in-time;
                            delisted names usually UNKNOWN -> excluded.
  set.csv                   SET index bars (market benchmark/regime)

Method:
  - month-end dates = last TRADING day per month on the SET calendar
    (NOT resample('ME').last() — that yields calendar month-ends, the
    known pitfall in factor_test.py/set_factor_paper.py).
  - stock monthly return = close[me_k]/close[me_{k-1}]-1 on the bench
    calendar ffilled; a name is eligible only if its RAW series has a
    row within --live-days (45) of the month-end (delisting gate, same
    convention as set_pit_factor_paper.py).
  - group return = equal-weight mean of eligible member stock returns;
    a group needs >= --min-members names that month.
  - sorts are walk-forward by construction: signal at me_k uses group
    returns through me_k, earns me_{k+1}. No fitted parameters beyond
    the hypothesis lookbacks.
  - costs 0.15% x turnover (sf.COST convention) on tradeable variants.

Usage (on tony-dell):
  .venv/bin/python research/set_sector_rotation.py \
      --from 2007-01-01 --out /tmp/set-sector-rotation
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
import set_constituents as sc          # noqa: E402
import set_factor_paper as sf          # noqa: E402

IDX = sf.IDX | {"GLOBAL", "GOLD"}
COST = sf.COST
LIVE_DAYS = 45
LOOKBACKS = (1, 3, 6, 12)
LEVELS = {"coarse": "industry", "fine": "sector"}


# ---------------------------------------------------------------- data --

def load_symbols(data, stocks_sub):
    """PIT union membership: symbol -> list of (from,to) intervals."""
    uni = {}
    for idx in ("SET50", "SET100"):
        for r in sc.load_pit(data / "set_constituents_pit.csv"):
            if r["index"] != idx:
                continue
            uni.setdefault(r["symbol"], []).append(
                (r["valid_from"], r["valid_to"]))
    return uni


def load_prices(data, stocks_sub, want):
    """Close panel on the SET trading calendar + live mask."""
    bench = pd.read_csv(data / "set.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    cal = bench.index
    px, live = {}, {}
    for f in sorted((data / stocks_sub).glob("*.csv")):
        t = f.stem
        if t in IDX or t not in want:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        if df.empty:
            continue
        c = df["close"].astype(float)
        px[t] = c
        raw_dates = c.index.values.astype("datetime64[D]")
        cal_d = cal.values.astype("datetime64[D]")
        pos = np.searchsorted(raw_dates, cal_d, side="right") - 1
        ok = pos >= 0
        last_raw = raw_dates[np.clip(pos, 0, None)]
        age = (cal_d - last_raw).astype("timedelta64[D]").astype(int)
        age = np.where(ok, age, 10 ** 6)
        live[t] = pd.Series((age >= 0) & (age <= LIVE_DAYS), index=cal)
    P = pd.DataFrame(px).reindex(cal).ffill()
    L = pd.DataFrame(live).reindex(cal).fillna(False)
    return P, L, bench, cal


def month_ends(cal):
    """Last trading day of each month present in `cal`."""
    s = pd.Series(cal, index=cal)
    return pd.DatetimeIndex(
        s.groupby(cal.to_period("M")).max().values)


def members_at(uni, d):
    ds = str(d.date())
    return {t for t, iv in uni.items()
            if any(a <= ds <= b for a, b in iv)}


# ------------------------------------------------------------- panels --

def build_group_returns(P, L, uni, sectors, level_col, me_dates,
                        min_members):
    """Group EW monthly returns + coverage, indexed by month-end date.

    Returns (G, counts) where G[grp, me_date] = EW mean stock monthly
    return and counts[grp, me_date] = eligible member count.
    """
    me_pos = {d: i for i, d in enumerate(me_dates)}
    # per-stock monthly returns at each me date
    R = pd.DataFrame(index=me_dates, columns=P.columns, dtype=float)
    for k in range(1, len(me_dates)):
        d0, d1 = me_dates[k - 1], me_dates[k]
        with np.errstate(invalid="ignore", divide="ignore"):
            r = (P.loc[d1] / P.loc[d0] - 1)
        live_both = L.loc[d1] & L.loc[d0]
        R.iloc[k] = r.where(live_both).values
    # membership + sector per me date
    groups = {}
    for k, d in enumerate(me_dates):
        mem = members_at(uni, d)
        grp_of = {}
        for t in mem:
            s = sectors.get(t, {}).get(level_col)
            if s and s != "UNKNOWN":
                grp_of[t] = s
        groups[k] = grp_of
    out = pd.DataFrame(index=me_dates, columns=sorted(
        {g for k in groups for g in groups[k].values()}), dtype=float)
    cnt = out.copy()
    for k, d in enumerate(me_dates):
        g = {t: gg for t, gg in groups[k].items() if t in R.columns}
        if not g:
            continue
        sub = R.iloc[k][list(g.keys())]
        for grp in set(g.values()):
            vals = [sub[t] for t, gg in g.items() if gg == grp]
            vals = [v for v in vals if np.isfinite(v)]
            if len(vals) >= min_members:
                out.loc[d, grp] = float(np.mean(vals))
                cnt.loc[d, grp] = len(vals)
    return out, cnt, R


def ew_all_monthly(R, uni, me_dates):
    """EW return of ALL eligible PIT members (sector-blind benchmark)."""
    out = []
    for k, d in enumerate(me_dates):
        mem = members_at(uni, d)
        vals = [R.iloc[k][t] for t in mem
                if t in R.columns and np.isfinite(R.iloc[k][t])]
        out.append(float(np.mean(vals)) if vals else np.nan)
    return pd.Series(out, index=me_dates)


# ------------------------------------------------------------ sorts --

def momentum(G, d, lookback):
    """Compound trailing `lookback` monthly group returns ending at d."""
    loc = G.index.get_loc(d)
    if loc - lookback + 1 < 0:
        return None
    win = G.iloc[loc - lookback + 1: loc + 1]
    return (1 + win).prod(axis=0, skipna=False) - 1


def terciles(vals):
    """Split non-NaN (grp -> score) into top/mid/bot tercile lists."""
    s = vals.dropna().sort_values(ascending=False)
    n = len(s)
    if n < 6:
        return None
    k = max(1, int(round(n / 3)))
    return list(s.index[:k]), list(s.index[k:n - k]), \
        list(s.index[n - k:])


def run_sorts(G, ew_all, start, end, lookbacks=LOOKBACKS,
              min_groups=6):
    """Walk-forward tercile sorts. Returns list of monthly records."""
    recs = []
    me = G.index
    for k in range(len(me) - 1):
        d = me[k]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        d_next = me[k + 1]
        nxt = G.loc[d_next]
        for L_ in lookbacks:
            sig = momentum(G, d, L_)
            if sig is None:
                continue
            tr = terciles(sig)
            if tr is None:
                continue
            top, mid, bot = tr
            f = lambda gs: float(np.nanmean([nxt[g] for g in gs]))
            rt, rb = f(top), f(bot)
            if not (np.isfinite(rt) and np.isfinite(rb)):
                continue
            ewv = ew_all.get(d_next, np.nan)
            recs.append(dict(
                date=str(d.date()), next_date=str(d_next.date()),
                lookback=L_, n_groups=len(sig.dropna()),
                spread=rt - rb, long_only=rt,
                ew_next=float(ewv) if np.isfinite(ewv) else np.nan,
                top="|".join(top), bot="|".join(bot),
                r_top=rt, r_bot=rb))
    return pd.DataFrame(recs)


def perf_stats(df, ret_col="spread", cost_col=None):
    """Honest summary: n, mean, ann, hit, t, per-year, worst year."""
    d = df.dropna(subset=[ret_col]).copy()
    if d.empty:
        return {}
    d["dt"] = pd.to_datetime(d["date"])
    d["yr"] = d["dt"].dt.year
    r = d[ret_col].astype(float)
    n = len(r)
    mean = float(r.mean())
    se = float(r.std() / np.sqrt(n)) if n > 2 else np.nan
    per_year = d.groupby("yr")[ret_col].agg(["mean", "count", "sum"])
    return {
        "n_months": n,
        "window": [str(d["dt"].min().date()), str(d["dt"].max().date())],
        "mean_mo_pct": round(mean * 100, 3),
        "ann_pct": round(mean * 12 * 100, 2),
        "hit_rate": round(float((r > 0).mean()), 3),
        "t_stat": round(mean / se, 2) if se and np.isfinite(se) else None,
        "worst_year": int(per_year["sum"].idxmin()),
        "worst_year_sum_pct": round(
            float(per_year["sum"].min()) * 100, 2),
        "years_positive": int((per_year["sum"] > 0).sum()),
        "n_years": int(len(per_year)),
        "per_year_sum_pct": {
            int(y): round(float(v) * 100, 2)
            for y, v in per_year["sum"].items()},
    }


def spread_with_cost(df, lookback):
    """Net-of-cost spread for the dollar-neutral tercile portfolio.

    weights: +1/nL on top tercile, -1/nS on bottom tercile (gross 2x).
    Turnover charged 0.15% x sum|dw| at each rebalance. Long/short
    membership changes are read off the 'top'/'bot' columns.
    """
    d = df[df["lookback"] == lookback].sort_values("date")
    if d.empty:
        return {}
    prev_w = {}
    nets = []
    for _, row in d.iterrows():
        top = row["top"].split("|") if row["top"] else []
        bot = row["bot"].split("|") if row["bot"] else []
        w = {g: 1.0 / len(top) for g in top}
        w.update({g: -1.0 / len(bot) for g in bot})
        to = sum(abs(w.get(g, 0.0) - prev_w.get(g, 0.0))
                 for g in set(w) | set(prev_w))
        net = row["spread"] - COST * to
        nets.append(net)
        prev_w = w
    dd = d.assign(net=nets)
    st = perf_stats(dd.assign(spread=dd["net"]), ret_col="spread")
    st["avg_turnover"] = _avg_turnover(d)
    return st


def _avg_turnover(d):
    prev_w = {}
    tos = []
    for _, row in d.iterrows():
        top = row["top"].split("|") if row["top"] else []
        bot = row["bot"].split("|") if row["bot"] else []
        w = {g: 1.0 / len(top) for g in top}
        w.update({g: -1.0 / len(bot) for g in bot})
        tos.append(sum(abs(w.get(g, 0.0) - prev_w.get(g, 0.0))
                       for g in set(w) | set(prev_w)))
        prev_w = w
    return round(float(np.mean(tos)), 4) if tos else None


def long_only_equity(df, lookback, ew_all):
    """Top-tercile EW portfolio equity curve (monthly, net of cost)."""
    d = df[df["lookback"] == lookback].sort_values("date")
    eq, prev_w, curve = 1.0, {}, []
    for _, row in d.iterrows():
        top = row["top"].split("|") if row["top"] else []
        w = {g: 1.0 / len(top) for g in top}
        to = sum(abs(w.get(g, 0.0) - prev_w.get(g, 0.0))
                 for g in set(w) | set(prev_w))
        eq *= 1 - COST * to
        # earn next-month return of the held groups (already 'spread'
        # row's r_top is the group mean; portfolio = mean of top groups)
        eq *= 1 + float(row["r_top"])
        curve.append((pd.Timestamp(row["next_date"]), eq))
        prev_w = w
    s = pd.Series(dict(curve)).sort_index()
    dr = s.pct_change().dropna()
    yrs = (s.index[-1] - s.index[0]).days / 365.25 if len(s) > 1 else 0
    return {
        "total_ret_pct": round((s.iloc[-1] - 1) * 100, 2) if len(s) else None,
        "cagr_pct": round((s.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe_mo": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((s / s.cummax() - 1).min()) * 100, 2)
        if len(s) else None,
        "n_months": int(len(s)),
    }


# ------------------------------------------------------------- H4 --

def leadlag(G):
    """Cross-group lead-lag on monthly group returns (fine level).

    X[i,j] = corr(r_i(t), r_j(t+1)) for i != j; contemp C[i,j] =
    corr(r_i(t), r_j(t)); own A[i] = corr(r_i(t), r_i(t+1)).
    """
    R = G.dropna(how="all").dropna(axis=1, thresh=int(0.5 * len(G)))
    A = R.values
    B = np.full_like(A, np.nan)
    B[:-1] = A[1:]           # B[t] = r(t+1)
    cols = list(R.columns)
    n = len(cols)
    X = np.full((n, n), np.nan)
    C = np.full((n, n), np.nan)
    own = np.full(n, np.nan)
    for i in range(n):
        for j in range(n):
            m = np.isfinite(A[:, i]) & np.isfinite(B[:, j])
            if m.sum() >= 36 and i != j:
                X[i, j] = np.corrcoef(A[m, i], B[m, j])[0, 1]
            m2 = np.isfinite(A[:, i]) & np.isfinite(A[:, j])
            if m2.sum() >= 36 and i != j:
                C[i, j] = np.corrcoef(A[m2, i], A[m2, j])[0, 1]
    for i in range(n):
        a, b = A[:-1, i], A[1:, i]
        m = np.isfinite(a) & np.isfinite(b)
        if m.sum() >= 36:
            own[i] = np.corrcoef(a[m], b[m])[0, 1]
    off = ~np.eye(n, dtype=bool)
    # mechanical baseline: if groups co-move (C) and each has own-month
    # momentum (own), lead-lag arises automatically ~ own[i]*C[i,j]
    own_mat = np.repeat(own[:, None], n, axis=1)
    expected = np.nanmean((own_mat * C)[off])
    return {
        "n_groups": n, "n_months": int(len(R)),
        "mean_leadlag_corr": round(float(np.nanmean(X[off])), 4),
        "mean_contemp_corr": round(float(np.nanmean(C[off])), 4),
        "mean_own_autocorr": round(float(np.nanmean(own)), 4),
        "expected_leadlag_mechanical": round(float(expected), 4),
        "frac_leadlag_pos": round(float(np.nanmean(X[off] > 0)), 3),
        "pairs": n * (n - 1),
        "matrix": {cols[i]: {cols[j]: round(float(X[i, j]), 3)
                             for j in range(n) if i != j}
                   for i in range(n)},
    }


# ---------------------------------------------------------------- main --

def main():
    global LIVE_DAYS
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--live-days", type=int, default=LIVE_DAYS)
    ap.add_argument("--out", default="/tmp/set-sector-rotation")
    a = ap.parse_args()
    LIVE_DAYS = a.live_days
    data = Path(a.data)

    # sector map
    sectors = {}
    sec_file = data / a.sectors
    if not sec_file.exists():
        sys.exit(f"missing {sec_file} — run live/fetch_set_sectors.py")
    sdf = pd.read_csv(sec_file)
    for _, r in sdf.iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"],
                                "name": r.get("name", "")}

    uni = load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = load_prices(data, a.stocks, want)
    me = month_ends(cal)
    me = me[(me >= pd.Timestamp("2005-01-01"))]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]

    # per-stock monthly returns once, reused for both levels
    coverage = {"symbols_with_prices": int(len(P.columns)),
                "symbols_classified": int(sum(
                    1 for s in sectors.values()
                    if s["sector"] != "UNKNOWN"))}

    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "universe": "union of SET50+SET100 PIT members",
        "classification": "CURRENT snapshot (set_pit_sectors.csv); "
                          "delisted names mostly UNKNOWN -> excluded",
        "cost": COST, "live_days": LIVE_DAYS,
        "min_members": a.min_members,
        "window": [a.start, a.end or str(me[-1].date())],
        "coverage": coverage,
        "pitfall_avoidance": "month-ends = last trading day per month",
    }, "levels": {}, "h2": {}, "h4": {}, "benchmarks": {}}

    ew_all = None
    for level_name, col in LEVELS.items():
        G, cnt, R = build_group_returns(
            P, L, uni, sectors, col, me, a.min_members)
        ew_all = ew_all_monthly(R, uni, me)
        recs = run_sorts(G, ew_all, a.start,
                         a.end or str(me[-1].date()))
        df = pd.DataFrame(recs)
        lvl = {"n_groups": int(G.shape[1]),
               "coverage": {
                   "mean_members_per_group": round(
                       float(cnt.stack().mean()), 2),
                   "group_months": int(cnt.notna().sum().sum()),
               },
               "sorts": {}}
        for lb in LOOKBACKS:
            sub = df[df["lookback"] == lb]
            st = perf_stats(sub)
            st["spread_net_cost"] = spread_with_cost(df, lb)
            st["long_only_toptercile"] = long_only_equity(df, lb, ew_all)
            lvl["sorts"][f"mom{lb}"] = st
        results["levels"][level_name] = {
            "col": col, "groups": list(G.columns), **lvl}
        # stash for H2/H4
        if level_name == "fine":
            G_fine, ew_fine = G, ew_all
        else:
            G_coarse = G

    # benchmarks: SET buy-hold + EW-all monthly over eval window
    b = bench.loc[(bench.index >= pd.Timestamp(a.start))
                  & (bench.index <= pd.Timestamp(a.end or me[-1]))]
    if len(b) > 1:
        results["benchmarks"]["set_buyhold"] = {
            "total_ret_pct": round(float(b.iloc[-1] / b.iloc[0] - 1)
                                   * 100, 2),
            "window": [str(b.index[0].date()), str(b.index[-1].date())]}
    ewm = ew_all.loc[(ew_all.index >= pd.Timestamp(a.start))]
    ewr = (1 + ewm.fillna(0)).cumprod()
    if len(ewr) > 1:
        results["benchmarks"]["ew_all_pit"] = {
            "total_ret_pct": round(float(ewr.iloc[-1] - 1) * 100, 2),
            "n_months": int(ewm.notna().sum())}

    # ---- H2: market regime + demeaned momentum (fine level) ----
    mkt_m = bench.pct_change().reindex(cal)
    # monthly market return aligned to me dates
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    G = G_fine
    recs_fine = run_sorts(G, ew_fine, a.start,
                          a.end or str(me[-1].date()))
    df = pd.DataFrame(recs_fine)
    # market monthly return of the month being earned (next_date)
    nxt_me = pd.to_datetime(df["next_date"])
    df["mkt_ret"] = [mkt_me.get(d, np.nan) for d in nxt_me]
    df["regime_up"] = df["mkt_ret"] > 0
    # tradeable variant: regime = SET trailing-6m return known at the
    # REBALANCE date (months ending me[k-5..k]; the earned month
    # me[k+1] is excluded automatically since it's not in the window)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    df["regime_up_t"] = [
        bool(mkt_mom6.get(d, np.nan) > 0)
        for d in pd.to_datetime(df["date"])]
    h2 = {}
    for lb in LOOKBACKS:
        sub = df[df["lookback"] == lb]
        up = perf_stats(sub[sub["regime_up"] == True])
        dn = perf_stats(sub[sub["regime_up"] == False])
        upt = perf_stats(sub[sub["regime_up_t"] == True])
        dnt = perf_stats(sub[sub["regime_up_t"] == False])
        h2[f"mom{lb}"] = {"spread_all": perf_stats(sub),
                         "spread_mkt_up": up, "spread_mkt_down": dn,
                         "spread_mkt_up_trail6m": upt,
                         "spread_mkt_down_trail6m": dnt}
    # demeaned (market-removed) momentum on fine groups
    Gd = G.sub(G.mean(axis=1), axis=0)
    recs_d = run_sorts(Gd, ew_fine, a.start,
                       a.end or str(me[-1].date()))
    # note: next-month returns in recs_d are demeaned too — for the
    # spread that's fine (cross-sectional spread invariant to demeaning)
    dfd = pd.DataFrame(recs_d)
    h2["demeaned_momentum"] = {
        f"mom{lb}": perf_stats(dfd[dfd["lookback"] == lb])
        for lb in LOOKBACKS}
    results["h2"] = h2

    # ---- H4: lead-lag fine + coarse ----
    results["h4"]["fine"] = leadlag(G_fine)
    results["h4"]["coarse"] = leadlag(G_coarse)

    # cluster: within- vs between-industry contemp corr (fine groups)
    grp2ind = {}
    for t, s in sectors.items():
        if s["sector"] != "UNKNOWN" and s["industry"] != "UNKNOWN":
            grp2ind[s["sector"]] = s["industry"]
    R = G_fine.dropna(how="all")
    cols = [c for c in R.columns if c in grp2ind]
    R = R[cols]
    within, between = [], []
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a_, b_ = R.iloc[:, i], R.iloc[:, j]
            m = a_.notna() & b_.notna()
            if m.sum() < 36:
                continue
            c = float(np.corrcoef(a_[m], b_[m])[0, 1])
            (within if grp2ind[cols[i]] == grp2ind[cols[j]]
             else between).append(c)
    results["h4"]["cluster"] = {
        "mean_within_industry_corr": round(float(np.mean(within)), 4)
        if within else None,
        "n_within_pairs": len(within),
        "mean_between_industry_corr": round(float(np.mean(between)), 4)
        if between else None,
        "n_between_pairs": len(between)}

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "set-sector-rotation.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    write_md(results, out / "set-sector-rotation.md")
    print(json.dumps({"wrote": [str(out / "set-sector-rotation.json"),
                                str(out / "set-sector-rotation.md")]},
                     indent=2))


def fmt(st):
    if not st:
        return "n/a"
    return (f"n={st.get('n_months','?')} ann={st.get('ann_pct','?')}% "
            f"hit={st.get('hit_rate','?')} t={st.get('t_stat','?')}")


def write_md(res, path):
    L = []
    L.append("# SET sector/group rotation eval — 2026-12-14\n")
    L.append("Card: set-sector-rotation-eval-does-sector-mom-de7df9\n")
    m = res["meta"]
    L.append(f"Universe: {m['universe']}. Window {m['window']}. "
             f"Cost {m['cost']*100:.2f}%, live-days {m['live_days']}, "
             f"min-members {m['min_members']}.\n")
    L.append(f"Classification: {m['classification']}.\n")
    L.append("## H1/H3 — momentum sorts by granularity\n")
    L.append("| level | lookback | n | ann% | hit | t | "
             "net-spread ann% | long-only CAGR% |")
    L.append("|---|---|---|---|---|---|---|---|")
    for lvl_name, lvl in res["levels"].items():
        for lb_name, st in lvl["sorts"].items():
            lb = lb_name.replace("mom", "")
            net = st.get("spread_net_cost", {}).get("ann_pct")
            lo = st.get("long_only_toptercile", {}).get("cagr_pct")
            L.append(f"| {lvl_name} | {lb}m | {st.get('n_months','?')} | "
                     f"{st.get('ann_pct','?')} | {st.get('hit_rate','?')} | "
                     f"{st.get('t_stat','?')} | {net if net is not None else '?'} | "
                     f"{lo if lo is not None else '?'} |")
    L.append("\n## H2 — market regime / demeaned momentum (fine)\n")
    for lb_name, h in res["h2"].items():
        if lb_name == "demeaned_momentum":
            for lb2, st in h.items():
                L.append(f"- demeaned {lb2}: {fmt(st)}")
        else:
            L.append(f"- {lb_name}: all[{fmt(h['spread_all'])}] "
                     f"up[{fmt(h['spread_mkt_up'])}] "
                     f"down[{fmt(h['spread_mkt_down'])}] "
                     f"upT6m[{fmt(h.get('spread_mkt_up_trail6m'))}] "
                     f"downT6m[{fmt(h.get('spread_mkt_down_trail6m'))}]")
    L.append("\n## H4 — lead-lag / cluster (fine)\n")
    for lvl_name, h in res["h4"].items():
        if isinstance(h, dict) and "mean_leadlag_corr" in h:
            L.append(f"- {lvl_name}: lead-lag={h['mean_leadlag_corr']} "
                     f"contemp={h['mean_contemp_corr']} "
                     f"own-autocorr={h['mean_own_autocorr']} "
                     f"expected_mech={h.get('expected_leadlag_mechanical')} "
                     f"frac_pos={h['frac_leadlag_pos']} "
                     f"({h['n_groups']} groups)")
    c = res["h4"].get("cluster", {})
    L.append(f"- cluster: within-ind corr={c.get('mean_within_industry_corr')} "
             f"(n={c.get('n_within_pairs')}), between="
             f"{c.get('mean_between_industry_corr')} "
             f"(n={c.get('n_between_pairs')})")
    L.append("\n## Benchmarks\n")
    for k, v in res["benchmarks"].items():
        L.append(f"- {k}: {v}")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
