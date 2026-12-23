#!/usr/bin/env python3
"""God-survivor stress batch — card god-survivor-stress-test-batch.

Robustness/stress on EXISTING registry candidates only (no new variant
screens). Four analyses -> JSON artifacts under --out, consumed by
docs/reports/god-survivor-stress-2026-12-18.md:

  A1 sector-mom12 gate honesty — the regime6m gate was selected
     in-sample. Blocked sub-periods + contiguous folds:
     gate-on vs always-on (ungated) vs baselines (SET buy-hold,
     EW-all-PIT). Parameter sensitivity: score lookback 9/12/18m,
     tercile vs quintile picks.

  A2 sector-mom12-ls borrow realism — (a) breakeven borrow rate on the
     committed v2 real-borrow ledger; (b) constrained replay: mask
     short-leg names not in the monthly borrowable set (SBL snapshot,
     SBL u SSF variant), same-sector next-best substitution = EW
     renormalization over borrowable eligible members (the DECIDED
     expression, set-short-leg-feasibility-2026-12-18.md), real borrow
     carry 3.5%/yr. Compare vs idealized v1 sym15 gated Sharpe 0.75.

  A3 vi-quality-value sensitivity — sub-period splits of the 18
     quarterly obs, name concentration, PIT-universe sensitivity
     (pit vs current80 legs already in the book JSON).

  A4 survivor correlation — monthly/quarterly returns of
     sector-mom12 (BoP rescored ledger), sector-mom12-ls v2 realborrow
     ledger, vi-quality-value book, mai-dual-momentum ledger:
     correlation matrix + combined-portfolio Sharpe.

Frozen rules: parameters are measured, not retuned. Read-only research.

Usage (worktree with data/ rsynced from tony-dell):
  .venv/bin/python research/god_survivor_stress.py \
      --data data --out ../../docs/reports/god-survivor-stress-2026-12-18
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_sector_rotation as sr       # noqa: E402
import set_daily_gainer_v2 as g2       # noqa: E402  (load_sbl_symbols)

REPO = ROOT.parent.parent
REPORTS = REPO / "docs" / "reports"
COST = sr.COST                        # 0.0015 per unit turnover
BORROW_ANN = 0.035                    # SBL fee (v2 convention)
LEVEL_COL = "sector"                  # fine level — the registered expr
LOOKBACKS = (9, 12, 18)               # card-mandated sensitivity set
BUCKETS = {"tercile": 3, "quintile": 5}
PRIMARY_LB = 12


# ------------------------------------------------------------ panels --

def load_everything(data, start, end, min_members=2):
    sectors = {}
    for _, r in pd.read_csv(data / "set_pit_sectors.csv").iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    uni_all = sr.load_symbols(data, "set_pit_stocks")
    uni_100 = {}
    for r in sr.sc.load_pit(data / "set_constituents_pit.csv"):
        if r["index"] == "SET100":
            uni_100.setdefault(r["symbol"], []).append(
                (r["valid_from"], r["valid_to"]))
    want = set(uni_all) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, "set_pit_stocks", want)
    me = sr.month_ends(cal)
    me = me[(me >= pd.Timestamp("2005-01-01"))]
    if end:
        me = me[me <= pd.Timestamp(end)]
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    G, cnt, R = sr.build_group_returns(
        P, L, uni_all, sectors, LEVEL_COL, me, min_members)
    ew_all = sr.ew_all_monthly(R, uni_all, me)
    return dict(sectors=sectors, uni_all=uni_all, uni_100=uni_100,
                P=P, L=L, bench=bench, cal=cal, me=me, mkt_mom6=mkt_mom6,
                G=G, cnt=cnt, R=R, ew_all=ew_all)


# ------------------------------------------------------- generalized --

def bucket_split(vals, nbucket):
    """Top/bottom nbucket picks by score. vals: Series grp->score."""
    s = vals.dropna().sort_values(ascending=False)
    n = len(s)
    if n < 2 * nbucket:
        return None
    k = max(1, int(round(n / nbucket)))
    return list(s.index[:k]), list(s.index[n - k:])


def generalized_sorts(G, ew_all, start, end, lookbacks, nbucket,
                      mkt_mom6):
    """Walk-forward bucket sorts -> monthly records (group-EW returns).

    Same construction as sr.run_sorts but parameterized by lookback and
    bucket count, and carries regime_up.
    """
    recs = []
    me = G.index
    for k in range(len(me) - 1):
        d = me[k]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        d_next = me[k + 1]
        nxt = G.loc[d_next]
        for lb in lookbacks:
            sig = sr.momentum(G, d, lb)
            if sig is None:
                continue
            tr = bucket_split(sig, nbucket)
            if tr is None:
                continue
            top, bot = tr
            f = lambda gs: float(np.nanmean([nxt[g] for g in gs]))
            rt, rb = f(top), f(bot)
            if not (np.isfinite(rt) and np.isfinite(rb)):
                continue
            recs.append(dict(
                date=str(d.date()), next_date=str(d_next.date()),
                lookback=lb, nbucket=nbucket,
                n_groups=len(sig.dropna()),
                regime_up=bool(mkt_mom6.get(d, np.nan) > 0),
                spread=rt - rb, long_only=rt, short_only=rb,
                ew_next=float(ew_all.get(d_next, np.nan)),
                top="|".join(top), bot="|".join(bot),
                r_top=rt, r_bot=rb))
    return pd.DataFrame(recs)


def lo_monthly_net(d):
    """Long-only top-bucket monthly net returns, ungated + regime6m
    gated. Group-EW weights (1/k per group), cost 0.15% x |dw| on the
    gated weight path (close/reopen charged honestly)."""
    d = d.sort_values("date").reset_index(drop=True)

    def weights(top_str):
        top = top_str.split("|") if top_str else []
        return {g: 1.0 / len(top) for g in top} if top else {}

    prev, to_u, ret_u = {}, [], []
    for _, r in d.iterrows():
        w = weights(r["top"])
        to_u.append(sum(abs(w.get(g, 0.0) - prev.get(g, 0.0))
                        for g in set(w) | set(prev)))
        ret_u.append(float(r["r_top"]))
        prev = w
    prev, to_g, ret_g = {}, [], []
    for _, r in d.iterrows():
        w = weights(r["top"]) if r["regime_up"] else {}
        to_g.append(sum(abs(w.get(g, 0.0) - prev.get(g, 0.0))
                        for g in set(w) | set(prev)))
        ret_g.append(float(r["r_top"]) if r["regime_up"] else 0.0)
        prev = w
    return pd.DataFrame({
        "date": pd.to_datetime(d["date"]),
        "earn": pd.to_datetime(d["next_date"]),
        "ungated": np.array(ret_u) - COST * np.array(to_u),
        "gated": np.array(ret_g) - COST * np.array(to_g),
        "regime_up": d["regime_up"].values,
    })


def perf_from_monthly(ret, dates):
    """total/cagr/sharpe/maxdd/hit for a monthly return series."""
    s = pd.Series(np.asarray(ret, dtype=float),
                  index=pd.to_datetime(dates)).dropna()
    if len(s) < 3:
        return {"n": int(len(s))}
    eq = (1 + s).cumprod()
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    return {
        "n": int(len(s)),
        "window": [str(s.index[0].date()), str(s.index[-1].date())],
        "total_ret_pct": round(float(eq.iloc[-1] - 1) * 100, 2),
        "cagr_pct": round(float(eq.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs > 0 else None,
        "sharpe": round(float(s.mean() / s.std() * np.sqrt(12)), 2)
        if s.std() else None,
        "maxdd_pct": round(float((eq / eq.cummax() - 1).min()) * 100, 2),
        "hit_rate": round(float((s > 0).mean()), 3),
    }


def sharpe_only(ret, dates):
    p = perf_from_monthly(ret, dates)
    return p.get("sharpe")


# ------------------------------------------------------------- A1 --

def analysis1(env, start, end, outdir):
    """Gate honesty: blocked sub-periods + folds, param sensitivity."""
    G, ew_all, bench, mkt_mom6 = (env["G"], env["ew_all"], env["bench"],
                                  env["mkt_mom6"])
    me = env["me"]
    end = end or str(me[-1].date())
    res = {"meta": {
        "card": "god-survivor-stress-test-batch",
        "analysis": "A1 sector-mom12 gate honesty",
        "universe": "SET50+SET100 PIT union, fine-sector groups, "
                   "CURRENT sector snapshot (set_pit_sectors.csv)",
        "cost": COST,
        "gate": "SET trailing-6m return > 0 at rebalance month-end",
        "lookbacks": list(LOOKBACKS), "buckets": BUCKETS,
        "window": [start, end]},
        "variants": {}, "sensitivity": {}, "blocks": {}, "folds": {}}

    # baselines on month-end calendar
    bench_m = pd.Series(
        [float(bench.loc[me[i]] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i in range(len(me))], index=me)

    # --- primary config: mom12 tercile (registered expression) ---
    d12 = generalized_sorts(G, ew_all, start, end,
                            [PRIMARY_LB], 3, mkt_mom6)
    if d12.empty:
        res["error"] = "no sort rows"
        return res, None
    m = lo_monthly_net(d12)
    m["set_bh"] = bench_m.reindex(m["earn"]).values
    m["ew_all"] = env["ew_all"].reindex(m["earn"]).values
    m.to_csv(outdir / "a1_sector-mom12_monthly.csv", index=False)

    diff = m["gated"] - m["ungated"]
    res["variants"]["mom12_tercile"] = {
        "n_months": int(len(m)),
        "ungated_always_on": perf_from_monthly(m["ungated"], m["earn"]),
        "gated_regime6m": perf_from_monthly(m["gated"], m["earn"]),
        "baseline_set_buyhold": perf_from_monthly(m["set_bh"], m["earn"]),
        "baseline_ew_all_pit": perf_from_monthly(m["ew_all"], m["earn"]),
        "gate_uplift_mo_pct": round(float(diff.mean()) * 100, 3),
        "gate_uplift_t": (round(float(diff.mean() / diff.std()
                                     * np.sqrt(len(diff))), 2)
                          if diff.std() else None),
        "note": "gate-off == always-on for a long-only book; "
                "baselines are gross (no cost convention).",
    }

    # --- sub-period blocks ---
    earn = pd.to_datetime(m["earn"])
    blocks = {
        "2007-2011": ("2007-01-01", "2011-12-31"),
        "2012-2016": ("2012-01-01", "2016-12-31"),
        "2017-2021": ("2017-01-01", "2021-12-31"),
        "2022-2026": ("2022-01-01", "2026-12-31"),
        "h1_2007_2016": ("2007-01-01", "2016-12-31"),
        "h2_2017_2026": ("2017-01-01", "2026-12-31"),
    }
    blk = {}
    for name, (b0, b1) in blocks.items():
        sub = m[(earn >= b0) & (earn <= b1)]
        if len(sub) < 6:
            continue
        gu = sharpe_only(sub["gated"], sub["earn"])
        uu = sharpe_only(sub["ungated"], sub["earn"])
        blk[name] = {
            "n": int(len(sub)),
            "ungated_sharpe": uu,
            "gated_sharpe": gu,
            "gate_uplift_sharpe": round((gu or 0) - (uu or 0), 2),
            "set_bh_sharpe": sharpe_only(sub["set_bh"], sub["earn"]),
            "gated_total_pct": perf_from_monthly(
                sub["gated"], sub["earn"])["total_ret_pct"],
            "ungated_total_pct": perf_from_monthly(
                sub["ungated"], sub["earn"])["total_ret_pct"],
            "set_bh_total_pct": perf_from_monthly(
                sub["set_bh"], sub["earn"])["total_ret_pct"],
        }
    res["blocks"] = blk

    # --- contiguous folds (honest OOS-style evaluation) ---
    n = len(m)
    k = 6
    folds = []
    edges = np.linspace(0, n, k + 1).astype(int)
    for i in range(k):
        sub = m.iloc[edges[i]:edges[i + 1]]
        if len(sub) < 12:
            continue
        gu = sharpe_only(sub["gated"], sub["earn"])
        uu = sharpe_only(sub["ungated"], sub["earn"])
        folds.append({
            "fold": i,
            "window": [str(sub["earn"].min().date()),
                       str(sub["earn"].max().date())],
            "n": int(len(sub)),
            "gated_sharpe": gu, "ungated_sharpe": uu,
            "uplift": round((gu or 0) - (uu or 0), 2),
            "gated_total_pct": perf_from_monthly(
                sub["gated"], sub["earn"])["total_ret_pct"],
            "ungated_total_pct": perf_from_monthly(
                sub["ungated"], sub["earn"])["total_ret_pct"],
            "set_bh_sharpe": sharpe_only(sub["set_bh"], sub["earn"]),
        })
    res["folds"]["mom12_tercile"] = folds
    ups = [f["uplift"] for f in folds]
    res["folds"]["mom12_tercile_summary"] = {
        "n_folds": len(folds),
        "uplift_positive_folds": int(sum(1 for u in ups if u > 0)),
        "uplift_mean": round(float(np.mean(ups)), 2) if ups else None,
        "uplift_min": round(float(np.min(ups)), 2) if ups else None,
        "uplift_max": round(float(np.max(ups)), 2) if ups else None,
    }

    # --- parameter sensitivity grid ---
    sens = {}
    for lb in LOOKBACKS:
        for bname, nb in BUCKETS.items():
            dd = generalized_sorts(G, ew_all, start, end,
                                   [lb], nb, mkt_mom6)
            if dd.empty:
                sens[f"mom{lb}_{bname}"] = {"error": "no rows"}
                continue
            mm = lo_monthly_net(dd)
            key = f"mom{lb}_{bname}"
            gu = sharpe_only(mm["gated"], mm["earn"])
            uu = sharpe_only(mm["ungated"], mm["earn"])
            sens[key] = {
                "n_months": int(len(mm)),
                "ungated": perf_from_monthly(mm["ungated"], mm["earn"]),
                "gated": perf_from_monthly(mm["gated"], mm["earn"]),
                "gate_uplift_sharpe": round((gu or 0) - (uu or 0), 2),
            }
    res["sensitivity"] = sens
    return res, m


# ------------------------------------------------------------- A2 --

def stock_baskets(env, start, end, lb=PRIMARY_LB, nbucket=3):
    """Stock-level LS baskets per rebalance month (all months; caller
    applies the regime gate). Member rule mirrors
    set_ls_short_coverage.py: PIT union member + known sector + finite
    monthly stock return (embeds live<=45d at both month-ends).
    Group weight -1/n_bot short / +1/n_top long, EW inside group.
    """
    G, R, me, mkt_mom6 = env["G"], env["R"], env["me"], env["mkt_mom6"]
    uni, sectors = env["uni_all"], env["sectors"]
    out = []
    me_list = list(G.index)
    for k in range(len(me_list) - 1):
        d = me_list[k]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        sig = sr.momentum(G, d, lb)
        if sig is None:
            continue
        tr = bucket_split(sig, nbucket)
        if tr is None:
            continue
        top, bot = tr
        if k + 1 >= len(me_list):
            continue
        earn = me_list[k + 1]
        ret_row = R.iloc[k + 1]
        mem = sr.members_at(uni, d)
        grp_of = {}
        for t in mem:
            s = sectors.get(t, {}).get(LEVEL_COL)
            if s and s != "UNKNOWN" and t in R.columns:
                grp_of[t] = s

        def members_of(grp):
            return [t for t, gg in grp_of.items()
                    if gg == grp and np.isfinite(ret_row.get(t, np.nan))]

        n_top, n_bot = len(top), len(bot)
        long_w, short_w = {}, {}
        for grp in top:
            ms = members_of(grp)
            if not ms:
                continue
            for t in ms:
                long_w[t] = long_w.get(t, 0.0) + 1.0 / (n_top * len(ms))
        for grp in bot:
            ms = members_of(grp)
            if not ms:
                continue
            for t in ms:
                short_w[t] = short_w.get(t, 0.0) - 1.0 / (n_bot * len(ms))
        if not long_w or not short_w:
            continue
        out.append(dict(
            date=d, earn=earn,
            regime_up=bool(mkt_mom6.get(d, np.nan) > 0),
            groups_long=top, groups_short=bot,
            long_w=long_w, short_w=short_w,
            sec_of={t: sectors.get(t, {}).get(LEVEL_COL)
                    for t in short_w}))
    return out


def ls_constrained_returns(env, baskets, borrowable, mode="drop"):
    """Monthly net returns for the gated LS under a borrowable mask.

    Gate: regime-down months earn 0 with zero weights (turnover on the
    gated weight path — exit/re-entry costs charged honestly).

    borrowable: set of symbols treated as borrowable.
    mode 'drop': within each bottom-tercile group keep borrowable
        members, renormalize EW inside the group (group weight -1/n_bot
        preserved); groups with zero borrowable members contribute 0
        (deployed short notional shrinks).
    mode 'redistribute': surviving groups absorb the empty groups'
        weight pro-rata (deployed notional stays ~1).

    Costs: 0.15% x stock-level turnover on both legs + borrow carry
    BORROW_ANN x deployed short notional x days/365.
    """
    R = env["R"]
    me = env["me"]
    rows = []
    prev_long_w, prev_short_w = {}, {}
    for b in baskets:
        k = me.get_loc(b["date"]) + 1
        if k >= len(me):
            continue
        earn = me[k]
        ret_row = R.iloc[k]
        if b["regime_up"]:
            # ---- long leg: EW member weights, finite-price renorm ----
            lvals = [(w, ret_row.get(t, np.nan))
                     for t, w in b["long_w"].items()]
            lfin = [(w, r) for w, r in lvals if np.isfinite(r)]
            lden = sum(w for w, _ in lfin)
            long_ret = (sum(w * r for w, r in lfin) / lden
                        if lden > 0 else 0.0)
            cur_long = dict(b["long_w"])
            # ---- short leg constrained ----
            group_rets, group_w = {}, {}
            for grp in b["groups_short"]:
                members = [t for t in b["short_w"]
                           if b["sec_of"].get(t) == grp]
                bor = [t for t in members if t in borrowable]
                vals = [ret_row.get(t, np.nan) for t in bor]
                vals = [v for v in vals if np.isfinite(v)]
                if vals:
                    group_rets[grp] = float(np.mean(vals))
                    group_w[grp] = -1.0 / len(b["groups_short"])
            empty = [g for g in b["groups_short"] if g not in group_rets]
            if mode == "redistribute" and group_rets and empty:
                scale = len(b["groups_short"]) / len(group_rets)
                for g in group_w:
                    group_w[g] *= scale
            deployed = float(sum(abs(w) for w in group_w.values()))
            short_pnl = float(sum(group_w[g] * group_rets[g]
                                  for g in group_rets))
            # stock-level short weights for turnover
            cur_short = {}
            for grp in group_rets:
                mb = [t for t in b["short_w"]
                      if b["sec_of"].get(t) == grp
                      and t in borrowable
                      and np.isfinite(ret_row.get(t, np.nan))]
                if mb:
                    for t in mb:
                        cur_short[t] = (cur_short.get(t, 0.0)
                                        + group_w[grp] / len(mb))
            days = max(1, (earn - b["date"]).days)
            borrow = BORROW_ANN * deployed * days / 365.0
            gross = long_ret + short_pnl
        else:
            cur_long, cur_short = {}, {}
            long_ret = short_pnl = gross = 0.0
            deployed = borrow = 0.0
            empty = []
        to_long = sum(abs(cur_long.get(t, 0.0)
                          - prev_long_w.get(t, 0.0))
                      for t in set(cur_long) | set(prev_long_w))
        to_short = sum(abs(cur_short.get(t, 0.0)
                            - prev_short_w.get(t, 0.0))
                       for t in set(cur_short) | set(prev_short_w))
        prev_long_w, prev_short_w = cur_long, cur_short
        rows.append(dict(date=b["date"], earn=earn,
                         regime_up=b["regime_up"],
                         long_ret=long_ret, short_pnl=short_pnl,
                         gross=gross, deployed=deployed,
                         borrow=borrow, to_long=to_long,
                         to_short=to_short, n_uncovered=len(empty)))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["net"] = (df["gross"]
                 - COST * (df["to_long"] + df["to_short"])
                 - df["borrow"])
    return df


def analysis2(env, start, end, sbl, ssf, outdir):
    """LS borrow realism: (a) breakeven borrow, (b) constrained replay."""
    res = {"meta": {
        "card": "god-survivor-stress-test-batch",
        "analysis": "A2 sector-mom12-ls borrow realism",
        "borrow_ann": BORROW_ANN,
        "borrowable_sets": {
            "sbl_only": "Bualuang SBL snapshot 2026-12-04 (not PIT — "
                        "optimistic upper bound on availability)",
            "sbl_u_ssf": "SBL u TFEX SSF 124-underlying list "
                         "2026-12-18"},
        "substitution": "same-sector EW renormalization over borrowable "
                        "eligible members (DECIDED expression "
                        "set-short-leg-feasibility-2026-12-18); "
                        "zero-borrow groups dropped (notional shrinks) "
                        "or redistributed (variant)",
        "costs": "0.15% x stock-level turnover both legs + borrow "
                 "3.5%/yr on deployed short notional (days/365)",
        "window": [start, end or str(env["me"][-1].date())]},
        "breakeven": {}, "replays": {}}

    # ---- (a) breakeven borrow on committed v2 realborrow ledger ----
    v2 = REPORTS / "ls-v2-v2_realborrow.csv"
    if v2.exists():
        df = pd.read_csv(v2)
        inv = df.copy()  # keep ALL months: flat months earn 0
        nonborrow = (inv["roll_cost"] + inv["long_cost"]
                     + inv["uptick_pen"])
        earn = pd.to_datetime(inv["earn_month"])

        def net_at(b):
            return (inv["port_gross"] - nonborrow
                    - (b / BORROW_ANN) * inv["borrow_fee"])

        grid = {}
        for b in [0.0, 0.01, 0.02, 0.035, 0.05, 0.075,
                  0.10, 0.15, 0.20]:
            grid[f"{b:.3f}"] = perf_from_monthly(net_at(b).values, earn)
        bs = np.linspace(0, 0.30, 121)
        sv = [sharpe_only(net_at(b).values, earn) or -9 for b in bs]

        def crossing(target):
            for i in range(len(bs) - 1):
                if (sv[i] - target) * (sv[i + 1] - target) <= 0 \
                        and sv[i] != sv[i + 1]:
                    return round(float(
                        bs[i] + (target - sv[i]) * (bs[i + 1] - bs[i])
                        / (sv[i + 1] - sv[i])), 4)
            return None

        res["breakeven"]["v2_realborrow_ledger"] = {
            "source": str(v2.relative_to(REPO)),
            "borrow_ann_base": BORROW_ANN,
            "sharpe_grid_by_borrow_ann": grid,
            "borrow_ann_at_sharpe_0": crossing(0.0),
            "borrow_ann_at_sharpe_0.55_lo_par": crossing(0.55),
            "note": "v2 stock-level sim nets real borrow at 3.5%/yr -> "
                    "Sharpe 0.53, already below LO gated ~0.55.",
        }

    # ---- (b) constrained replay at sector level ----
    end = end or str(env["me"][-1].date())
    baskets = stock_baskets(env, start, end)
    n_invested = sum(1 for b in baskets if b["regime_up"])
    res["replays"]["n_rebalance_months"] = len(baskets)
    res["replays"]["n_invested_months"] = n_invested

    borrowable_sets = {
        "sbl_only": set(sbl),
        "sbl_u_ssf": set(sbl) | set(ssf),
    }
    # validation: unconstrained stock-level replay
    allw = {t for b in baskets for t in b["short_w"]}
    unc = ls_constrained_returns(env, baskets, allw, mode="drop")
    unc.to_csv(outdir / "a2_ls_unconstrained_monthly.csv", index=False)
    res["replays"]["validation_unconstrained"] = {
        "note": "stock-level replay, all names borrowable; gross should "
                "match v1 group-level spread (math identical), net "
                "differs by stock-level turnover + borrow carry",
        "net": perf_from_monthly(unc["net"].values, unc["earn"]),
        "gross": perf_from_monthly(unc["gross"].values, unc["earn"]),
    }

    for bname, bset in borrowable_sets.items():
        for mode in ("drop", "redistribute"):
            df = ls_constrained_returns(env, baskets, bset, mode=mode)
            if df.empty:
                continue
            key = f"{bname}_{mode}"
            df.to_csv(outdir / f"a2_ls_{key}_monthly.csv", index=False)
            inv_mask = df["regime_up"]
            res["replays"][key] = {
                "net": perf_from_monthly(df["net"].values, df["earn"]),
                "gross": perf_from_monthly(df["gross"].values,
                                           df["earn"]),
                "avg_deployed_short_invested": round(
                    float(df.loc[inv_mask, "deployed"].mean()), 4),
                "pct_invested_months_partial_short": round(
                    float((df.loc[inv_mask, "deployed"] < 0.999)
                          .mean()), 3),
                "avg_borrow_mo_pct_invested": round(
                    float(df.loc[inv_mask, "borrow"].mean()) * 100, 3),
                "avg_uncovered_groups_invested": round(
                    float(df.loc[inv_mask, "n_uncovered"].mean()), 2),
            }
    return res


# ------------------------------------------------------------- A3 --

def analysis3(data_dir=None):
    """vi-quality-value sensitivity from the committed PIT book JSON."""
    p = REPORTS / "edge-exhaust" / "vi-th-pit-book-tr-2026-12-15.json"
    res = {"meta": {
        "card": "god-survivor-stress-test-batch",
        "analysis": "A3 vi-quality-value sensitivity",
        "source": str(p.relative_to(REPO)),
        "canonical_sim": "pit:v1abs (live vi-paper.py selector on TRUE "
                         "PIT TH universe, TR prices, 150d publish lag)",
        "n_quarters": 18},
        "sims_summary": {}, "subperiods": {}, "concentration": {},
        "universe_sensitivity": {}}
    d = json.loads(p.read_text())
    for k, v in d["sims"].items():
        res["sims_summary"][k] = {
            "total_ret_pct": round(v["total_ret"] * 100, 2),
            "cagr_pct": round(v["cagr"] * 100, 2),
            "sharpe": round(v["sharpe"], 2),
            "maxdd_pct": round(v["maxdd"] * 100, 2),
            "excess_vs_bench_pp": round(v["excess"] * 100, 2),
            "quarter_hit_rate": round(v["quarter_hit_rate"], 3),
            "n_rebalances": v["n_rebalances"],
        }
    s = d["sims"]["pit:v1abs"]
    q = pd.DataFrame(s["quarters"])
    q["to_dt"] = pd.to_datetime(q["to"])

    halves = {
        "h1_2022Q3_2024Q2": ("2022-06-30", "2024-06-30"),
        "h2_2024Q3_2026Q4": ("2024-06-30", "2026-12-31"),
        "y2022_2023": ("2022-01-01", "2023-12-31"),
        "y2024_2025": ("2024-01-01", "2025-12-31"),
        "y2026_ytd": ("2026-01-01", "2026-12-31"),
    }
    for name, (a, b) in halves.items():
        sub = q[(q["to_dt"] >= a) & (q["to_dt"] <= b)]
        if sub.empty:
            continue
        br = float((1 + sub["book"]).prod() - 1)
        nr = float((1 + sub["bench"]).prod() - 1)
        res["subperiods"][name] = {
            "n_quarters": int(len(sub)),
            "book_total_pct": round(br * 100, 2),
            "bench_total_pct": round(nr * 100, 2),
            "excess_pp": round((br - nr) * 100, 2),
            "hit_rate": round(float((sub["book"] > 0).mean()), 3),
        }

    # name concentration across the 18 quarterly selections
    name_ct = Counter()
    n_slots = 0
    sel_sizes = []
    for sd in sorted(s["selections"]):
        names = s["selections"][sd].get("names", [])
        sel_sizes.append(len(names))
        for nm in names:
            name_ct[nm] += 1
            n_slots += 1
    n_q = len(s["selections"])
    top = [{"name": nm, "quarters": c,
            "share_of_slots_pct": round(c / n_slots * 100, 1)}
           for nm, c in name_ct.most_common(10)]
    res["concentration"] = {
        "n_selection_slots": n_slots,
        "unique_names": len(name_ct),
        "avg_names_per_quarter": round(float(np.mean(sel_sizes)), 1),
        "name_frequency_top10": top,
        "names_in_ge25pct_of_quarters": int(
            sum(1 for c in name_ct.values() if c >= 0.25 * n_q)),
        "rule_counts": s.get("rule_counts"),
    }
    # single-period dependence: leave-one-quarter-out book total
    books = q["book"].values.astype(float)
    full = float((1 + books).prod() - 1)
    loos = [(i, float((1 + np.delete(books, i)).prod() - 1))
            for i in range(len(books))]
    worst_i, worst_v = min(loos, key=lambda x: x[1])
    res["concentration"]["leave_one_quarter_out"] = {
        "full_book_total_pct": round(full * 100, 2),
        "min_loo_total_pct": round(worst_v * 100, 2),
        "max_loo_total_pct": round(max(v for _, v in loos) * 100, 2),
        "most_load_bearing_quarter": str(q.iloc[worst_i]["from"]),
        "note": "removing any single quarter still leaves the book "
                "negative-to-flat — no single-period dependence, but "
                "the whole edge is thin.",
    }

    # sector concentration of the same selection slots (current
    # snapshot sectors — same bound as the parent evals)
    sec_ct = Counter()
    unmapped = 0
    sec_path = (Path(data_dir) / "set_pit_sectors.csv"
                if data_dir else None)
    if sec_path and sec_path.exists():
        sec_of = (pd.read_csv(sec_path)
                  .set_index("symbol")["sector"].to_dict())
        for sd in sorted(s["selections"]):
            for nm in s["selections"][sd].get("names", []):
                sec = sec_of.get(nm)
                if sec and sec != "UNKNOWN":
                    sec_ct[sec] += 1
                else:
                    unmapped += 1
        res["concentration"]["sector_slots"] = {
            "source": "data/set_pit_sectors.csv (current snapshot)",
            "n_sectors": len(sec_ct),
            "unmapped_slots": unmapped,
            "top_sectors": [
                {"sector": sec, "slots": c,
                 "share_pct": round(c / n_slots * 100, 1)}
                for sec, c in sec_ct.most_common(8)],
            "top3_share_pct": round(
                sum(c for _, c in sec_ct.most_common(3))
                / n_slots * 100, 1),
        }

    res["universe_sensitivity"] = {
        "pit_vs_current80_v1abs": {
            "pit_sharpe": res["sims_summary"]["pit:v1abs"]["sharpe"],
            "current80_sharpe":
                res["sims_summary"]["current80:v1abs"]["sharpe"],
            "pit_total_pct": res["sims_summary"]["pit:v1abs"]
            ["total_ret_pct"],
            "current80_total_pct":
                res["sims_summary"]["current80:v1abs"]["total_ret_pct"],
        },
        "scorer_sensitivity_pit": {
            "v1abs_sharpe": res["sims_summary"]["pit:v1abs"]["sharpe"],
            "rank_sharpe": res["sims_summary"]["pit:rank"]["sharpe"],
        },
        "note": "PIT universe incl. delisted names is the honest leg; "
                "current80 is survivorship-biased. The pit-vs-current80 "
                "gap bounds universe-definition sensitivity.",
    }
    q_out = q[["from", "to", "book", "bench", "excess", "hit"]].copy()
    return res, q_out


# ------------------------------------------------------------- A4 --

def analysis4(q_vi, outdir):
    """Survivor correlation across the 3 registered candidates."""
    res = {"meta": {
        "card": "god-survivor-stress-test-batch",
        "analysis": "A4 survivor correlation",
        "series": {
            "sector-mom12": "trading-strategy-eval/sector-mom12/"
                            "ledger_sector_bop-mom12-regime6m_20261215."
                            "csv port_ret_mo (BoP-rescored gated LO, "
                            "0.15% cost)",
            "sector-mom12-ls": "ls-v2-v2_realborrow.csv port_net "
                               "(v2 stock-level, real borrow 3.5%/yr)",
            "vi-quality-value": "vi-th-pit-book-tr-2026-12-15.json "
                                "pit:v1abs quarterly book returns",
            "mai-dual-momentum": "trading-strategy-eval/"
                                 "ledger_mai-dual-momentum.csv daily "
                                 "eq -> monthly",
        }},
        "monthly": {}, "quarterly": {}, "combined": {}}

    sm = pd.read_csv(REPORTS / "trading-strategy-eval" / "sector-mom12"
                     / "ledger_sector_bop-mom12-regime6m_20261215.csv",
                     parse_dates=["earn_month"])
    # port_ret_mo is GROSS; the ledger's eq column is net of the 0.15%
    # cost — use eq-implied returns (reproduces +362.7%/Sharpe 0.56)
    sm_series = sm.set_index("earn_month")["eq"].sort_index() \
        .pct_change().dropna()
    ls = pd.read_csv(REPORTS / "ls-v2-v2_realborrow.csv",
                     parse_dates=["earn_month"])
    ls_series = ls.set_index("earn_month")["eq"].sort_index() \
        .pct_change().dropna()
    mai = pd.read_csv(REPORTS / "trading-strategy-eval"
                      / "ledger_mai-dual-momentum.csv",
                      parse_dates=["date"])
    mai_eq = mai.set_index("date")["eq"].sort_index()
    mai_m = mai_eq.resample("ME").last().pct_change().dropna()

    # normalize every leg to calendar-month periods — earn_month dates
    # are last-TRADING-day stamps that differ across ledgers
    def mperiod(s):
        return pd.Series(s.values,
                         index=pd.PeriodIndex(s.index, freq="M"))

    sm_m = mperiod(sm_series)
    ls_m = mperiod(ls_series)
    mai_m = mperiod(mai_m)

    common = (sm_m.index.intersection(ls_m.index)
              .intersection(mai_m.index))
    M = pd.DataFrame({
        "sector-mom12": sm_m.reindex(common),
        "sector-mom12-ls": ls_m.reindex(common),
        "mai-dual-momentum": mai_m.reindex(common),
    }).dropna()
    M.index = M.index.to_timestamp(how="end")
    res["monthly"] = {
        "window": [str(M.index[0].date()), str(M.index[-1].date())],
        "n_months": int(len(M)),
        "corr": M.corr().round(3).to_dict(),
        "sharpe": {c: round(float(M[c].mean() / M[c].std()
                               * np.sqrt(12)), 2)
                   for c in M.columns},
    }

    # quarterly: compound monthly legs per calendar quarter; VI leg is
    # already quarterly — its 'to' stamps are the first trading day
    # on/after each quarter-end (rebalance convention), so a 'to' in
    # the first week of a quarter labels the PRIOR quarter.
    def vi_quarter_label(to_vals):
        dts = pd.to_datetime(np.asarray(to_vals))
        per = pd.PeriodIndex(dts, freq="Q")
        early = dts.day <= 7
        per = pd.PeriodIndex(
            [p - 1 if e else p for p, e in zip(per, early)],
            freq="Q")
        return per

    vi_q = pd.Series(q_vi["book"].values, index=vi_quarter_label(
        q_vi["to"]))

    def qret_period(s):
        g = (1 + s).groupby(s.index.asfreq("Q")).prod() - 1
        return g

    sm_q = qret_period(sm_m)
    ls_q = qret_period(ls_m)
    mai_q = qret_period(mai_m)
    Q = pd.DataFrame({
        "sector-mom12": sm_q,
        "sector-mom12-ls": ls_q,
        "mai-dual-momentum": mai_q,
        "vi-quality-value": vi_q,
    }).dropna()
    res["quarterly"] = {
        "window": [str(Q.index[0]), str(Q.index[-1])],
        "n_quarters": int(len(Q)),
        "corr": Q.corr().round(3).to_dict(),
        "sharpe_ann": {c: round(float(Q[c].mean() / Q[c].std()
                                    * np.sqrt(4)), 2)
                       for c in Q.columns},
        "note": "VI leg is quarterly PIT book (18 obs, last is a stub "
                "-> ~17 usable); SET legs compounded from monthly.",
    }
    eqw = Q.mean(axis=1)
    eq = (1 + eqw).cumprod()
    yrs = ((Q.index[-1].to_timestamp() - Q.index[0].to_timestamp())
           .days / 365.25)
    res["combined"] = {
        "equal_weight_quarterly": {
            "total_ret_pct": round(float(eq.iloc[-1] - 1) * 100, 2),
            "cagr_pct": round(float(eq.iloc[-1] ** (1 / yrs) - 1)
                              * 100, 2) if yrs else None,
            "sharpe_ann": round(float(eqw.mean() / eqw.std()
                                      * np.sqrt(4)), 2)
            if eqw.std() else None,
            "maxdd_pct": round(float((eq / eq.cummax() - 1).min())
                               * 100, 2),
        },
        "note": "naive EW across the 4 return streams on quarterly obs; "
                "thin sample (n~17) — diversification read is directional.",
    }
    Q.to_csv(outdir / "a4_quarterly_returns.csv")
    return res


# ------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--out", default=str(REPORTS
                                          / "god-survivor-stress-2026-12-18"))
    ap.add_argument("--skip-panels", action="store_true",
                    help="only A3/A4 (committed artifacts, no panels)")
    a = ap.parse_args()
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    results = {"generated": str(pd.Timestamp.now()),
               "card": "god-survivor-stress-test-batch"}

    a3, q_vi = analysis3(Path(a.data))
    results["A3_vi_quality_value"] = a3
    (outdir / "a3_vi-quality-value.json").write_text(
        json.dumps(a3, indent=1))
    q_vi.to_csv(outdir / "a3_vi-quarterly-returns.csv", index=False)
    print("A3 done", flush=True)

    a4 = analysis4(q_vi, outdir)
    results["A4_correlation"] = a4
    (outdir / "a4_survivor-correlation.json").write_text(
        json.dumps(a4, indent=1))
    print("A4 done", flush=True)

    if not a.skip_panels:
        env = load_everything(Path(a.data), a.start, a.end)
        print(f"panel: {env['G'].shape[1]} groups, "
              f"{env['G'].shape[0]} month-ends", flush=True)

        a1, _ = analysis1(env, a.start, a.end, outdir)
        results["A1_gate_honesty"] = a1
        (outdir / "a1_gate_honesty.json").write_text(
            json.dumps(a1, indent=1))
        print("A1 done", flush=True)

        sbl = g2.load_sbl_symbols(
            ROOT / "research" / "set_sbl_bualuang_2026-12-04.txt")
        ssf = set()
        ssf_file = ROOT / "research" / "set_ssf_kasikorn_2026-12-18.txt"
        if ssf_file.exists():
            ssf = g2.load_sbl_symbols(ssf_file)
        a2 = analysis2(env, a.start, a.end, sbl, ssf, outdir)
        results["A2_borrow_realism"] = a2
        (outdir / "a2_borrow_realism.json").write_text(
            json.dumps(a2, indent=1))
        print("A2 done", flush=True)

    (outdir / "god-survivor-stress-summary.json").write_text(
        json.dumps(results, indent=1))
    print(f"wrote {outdir}", flush=True)


if __name__ == "__main__":
    main()
