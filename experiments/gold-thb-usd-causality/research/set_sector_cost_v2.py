#!/usr/bin/env python3
"""set_sector_cost_v2.py — sector-mom12-pit survivor re-scored with
per-name trading costs (card trading-cost-model-v2-pername, OPS-2585).

The audited survivor is the BoP (beginning-of-period membership) gated
sector-mom12 book: research/set_sector_pit_audit.py showed +362.7% /
Sharpe 0.56 vs SET +114.2% (2007-01->2026-12) survives PIT gating. Its
ledger is MARK-ONLY at SECTOR level with flat COST=0.15% x sector
turnover — the exact flat-cost flaw this card targets.

This script keeps RETURNS bit-identical to the audited book (same G_bop
panel, same ssp.run selection/regime/port_r math) and replaces only the
cost term with a NAME-LEVEL estimate:

  * held names at rebalance d=me[k] = members_at(d) whose CURRENT-
    snapshot sector maps them into a top-tercile group AND who have a
    finite monthly return for the earned month (the same set the sector
    mean is computed over — group_panel min_members=2).
  * implied name weight u_t = w_g / n_g(t)  (w_g = 1/n_top sector
    weight; n_g = finite-return member count of that sector).
  * name-level turnover = sum_t |u_t - u_prev_t| — this captures
    membership churn INSIDE continuing sectors that the sector-level
    |dw_g| convention misses entirely.
  * cost = sum_t |du_t| * rate_t(d)/1e4 * scale, rate from
    data/cost-model-v2/cost_panel.pkl (bps/side, cost_model_v2.py);
    missing name/date -> panel date median -> 15bps fallback.

Legs reported per run:
  sector-flat   : published convention (COST x sector turnover) —
                  must reproduce the audit's +362.7%/0.56.
  name-flat15   : name-level turnover x flat 15bps/side — isolates the
                  churn-vs-sector-turnover effect from the rate effect.
  name-v2       : name-level turnover x per-name cost (scale=1).
  name-v2-x2    : same at 2x cost (sensitivity).

Usage (on tony-dell, worktree with data/ populated):
  .venv/bin/python research/set_sector_cost_v2.py \
      --out docs/reports/edge-exhaust
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT.parent.parent / "experiments"
                     / "trading-strategy-eval"))
import set_sector_rotation as sr          # noqa: E402
import set_sector_paper as ssp            # noqa: E402
import set_sector_pit_audit as audit      # noqa: E402
import set_timing_overlay_paper as sov    # noqa: E402

MIN_MEMBERS = 2
COST = ssp.COST
FALLBACK_BPS = 15.0
LEVEL = "sector"          # fine-level groups (the surviving book)


def name_weights(top, groups_next, R_next):
    """Implied per-name weights for the book invested at d=me[k].

    top       : selected sector list (tercile_top output)
    groups_next : audit.group_panel groups[k+1] = {ticker: sector}
                  for membership at d (BoP convention)
    R_next    : monthly-return row for the earned month (me[k]->me[k+1])
    Returns {ticker: weight} over finite-return members of finite
    top sectors; {} when the book is flat.
    """
    if not top:
        return {}
    # sectors actually contributing to port_r (finite group return)
    live_secs = []
    for g in top:
        vals = [R_next[t] for t, gg in groups_next.items()
                if gg == g and t in R_next.index
                and np.isfinite(R_next.get(t, np.nan))]
        if len(vals) >= MIN_MEMBERS:
            live_secs.append((g, vals))
    if not live_secs:
        return {}
    w = {}
    for g, vals in live_secs:
        n = len(vals)
        for t in vals_names(groups_next, g, R_next):
            w[t] = w.get(t, 0.0) + 1.0 / (len(top) * n)
    return w


def vals_names(groups_next, g, R_next):
    return [t for t, gg in groups_next.items()
            if gg == g and t in R_next.index
            and np.isfinite(R_next.get(t, np.nan))]


def run_cost_v2(G, ew_all, bench, me, R, groups_by_k, cost_panel,
                start, end, score_lookback=12, regime6m=True,
                scales=(1.0, 2.0), overlay=None, leg_prefix=""):
    """Replicates ssp.run month loop; returns per-leg ledgers.

    groups_by_k[k] = {ticker: sector} for membership at me[k] (the
    audit's BoP groups array — groups[k+1] is the roster earning the
    month starting me[k]).
    """
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    cp_med = cost_panel.median(axis=1) if cost_panel is not None else None
    cp_cols = set(cost_panel.columns) if cost_panel is not None else set()

    def rate(sym, d):
        if sym in cp_cols:
            v = cost_panel[sym].get(d)
            if v is not None and np.isfinite(v):
                return float(v) / 1e4
        if cp_med is not None:
            m = cp_med.get(d)
            if m is not None and np.isfinite(m):
                return float(m) / 1e4
        return FALLBACK_BPS / 1e4

    legs = {leg_prefix + "sector-flat": [], leg_prefix + "name-flat15": [],
            leg_prefix + "name-v2": [], leg_prefix + "name-v2-x2": []}
    eqs = {k: 1.0 for k in legs}
    beq = eweq = 1.0
    prev_w_sector = {}
    prev_u = {}
    name_cost = {leg_prefix + "name-v2": {},
                 leg_prefix + "name-v2-x2": {}}
    n_fallback = 0
    ov = overlay.reindex(bench.index) if overlay is not None else None

    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        sig = sr.momentum(G, d, score_lookback)
        top = ssp.tercile_top(sig) if sig is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        base_invest = bool(top) and (regime_up or not regime6m)
        veto = False
        if ov is not None:
            comp = float(ov.get(d, np.nan))
            veto = bool(np.isfinite(comp) and comp <= 0)
        invest = base_invest and not veto
        w_sec = {g: 1.0 / len(top) for g in top} if invest else {}
        # name-level implied weights for the month (d -> dn]; roster is
        # members_at(d) — the same BoP gate G.loc[dn] was built with
        u = name_weights(top, groups_by_k.get(k, {}),
                         R.iloc[k + 1]) if invest else {}

        # sector-level turnover (published convention)
        to_sec = sum(abs(w_sec.get(g, 0.0) - prev_w_sector.get(g, 0.0))
                     for g in set(w_sec) | set(prev_w_sector))
        # name-level turnover
        to_name = sum(abs(u.get(t, 0.0) - prev_u.get(t, 0.0))
                      for t in set(u) | set(prev_u))

        costs = {
            leg_prefix + "sector-flat": COST * to_sec,
            leg_prefix + "name-flat15": FALLBACK_BPS / 1e4 * to_name,
        }
        for key, sc_ in ((leg_prefix + "name-v2", 1.0),
                         (leg_prefix + "name-v2-x2", 2.0)):
            c = 0.0
            for t in set(u) | set(prev_u):
                du = abs(u.get(t, 0.0) - prev_u.get(t, 0.0))
                if du == 0:
                    continue
                rt = rate(t, d)
                if t not in cp_cols:
                    n_fallback += 1
                c += du * rt * sc_
                name_cost[key][t] = name_cost[key].get(t, 0.0) + du * rt
            costs[key] = c

        # realized return — identical across legs (sector-level port_r)
        nxt = G.loc[dn]
        vals = [nxt[g] for g in top if np.isfinite(nxt.get(g, np.nan))]
        port_r = float(np.mean(vals)) if invest and vals else 0.0

        for key in legs:
            eqs[key] *= (1 - costs[key]) * (1 + port_r)
        beq *= 1 + float(bench.loc[dn] / bench.loc[d] - 1)
        ewv = ew_all.get(dn, np.nan)
        eweq *= 1 + (float(ewv) if np.isfinite(ewv) else 0.0)

        for key in legs:
            legs[key].append(dict(
                date=str(d.date()), earn_month=str(dn.date()),
                regime_up=int(regime_up), invested=int(invest),
                n_groups=len(top), groups="|".join(top),
                port_ret_mo=round(port_r, 6),
                turnover_sec=round(to_sec, 4),
                turnover_name=round(to_name, 4),
                cost_frac=round(costs[key], 6),
                eq=round(eqs[key], 6), bench_eq=round(beq, 6),
                ew_eq=round(eweq, 6)))
        prev_w_sector = w_sec
        prev_u = u

    ledgers = {k: pd.DataFrame(v) for k, v in legs.items()}
    return ledgers, name_cost, {"n_fallback_lookups": n_fallback}


def stats(led):
    eqs = led["eq"].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    to_name = led["turnover_name"].astype(float)
    to_sec = led["turnover_sec"].astype(float)
    cost_sum = led["cost_frac"].astype(float).sum()
    return {
        "total_ret_pct": round((eqs.iloc[-1] - 1) * 100, 2),
        "cagr_pct": round((eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1] / led["bench_eq"].iloc[0] - 1)
            * 100, 2),
        "ew_ret_pct": round(float(
            led["ew_eq"].iloc[-1] / led["ew_eq"].iloc[0] - 1) * 100, 2),
        "invested_months": int(led["invested"].sum()),
        "n_months": int(len(led)),
        "mean_turnover_sector": round(float(to_sec.mean()), 4),
        "mean_turnover_name": round(float(to_name.mean()), 4),
        "total_cost_frac": round(float(cost_sum), 4),
        "cost_drag_pp_yr": round(float(cost_sum / yrs * 100), 2)
        if yrs else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--cost-panel",
                    default=str(ROOT.parent.parent / "data"
                                / "cost-model-v2" / "cost_panel.pkl"))
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--score", type=int, default=12)
    ap.add_argument("--out", default="/tmp/sector-cost-v2")
    a = ap.parse_args()
    data = Path(a.data)

    sectors, status_of = {}, {}
    for _, r in pd.read_csv(data / a.sectors).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
        status_of[r["symbol"]] = r.get("status", "")

    uni = sr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]
    print(f"calendar {cal[0].date()}..{cal[-1].date()}, "
          f"{len(P.columns)} priced symbols, {len(me)} month-ends",
          flush=True)

    R = audit.stock_monthly_returns(P, L, me)
    G, cnt, groups = audit.group_panel(
        R, uni, sectors, LEVEL, me, MIN_MEMBERS, lag=1)
    ew_all = audit.ew_panel(R, uni, me, lag=1)
    # groups[k] = {ticker: sector} for members_at(me[k]) with a known
    # sector — the roster a book invested at me[k] actually holds
    # (BoP convention, same gate G.loc[me[k+1]] was built with)
    groups_by_k = {}
    for k, d in enumerate(me):
        mem = sr.members_at(uni, d)
        groups_by_k[k] = {t: sectors[t][LEVEL] for t in mem
                          if sectors.get(t, {}).get(LEVEL)
                          not in (None, "", "UNKNOWN")}

    cost_panel = pd.read_pickle(a.cost_panel)
    cost_panel = cost_panel.reindex(cost_panel.index.union(me))

    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "card": "trading-cost-model-v2-pername",
        "survivor": "sector-mom12-pit (BoP gated, regime6m; base + "
                    "global-overlay books)",
        "window": [a.start, a.end or str(me[-1].date())],
        "score_lookback": a.score, "level": LEVEL,
        "min_members": MIN_MEMBERS, "cost": COST,
        "fallback_bps": FALLBACK_BPS,
        "cost_panel": a.cost_panel},
        "books": {}}

    ov_sig, ov_used = sov.composite_signal(data, bench.index,
                                           sov.DEFAULT_SERIES)
    print(f"overlay series used: {ov_used}", flush=True)

    for prefix, ov, bname in (("", None, "base"),
                              ("ov-", ov_sig, "overlay")):
        ledgers, name_cost, meta = run_cost_v2(
            G, ew_all, bench, me, R, groups_by_k, cost_panel,
            a.start, a.end or str(me[-1].date()),
            score_lookback=a.score, overlay=ov, leg_prefix=prefix)
        book = {"legs": {}, **meta}
        for key, led in ledgers.items():
            led.to_csv(OUT / f"ledger_sector_costv2_{key}.csv",
                       index=False)
            book["legs"][key] = stats(led)
            print(bname, key, json.dumps(book["legs"][key]),
                  flush=True)

        # per-name cost attribution (v2 x1)
        nc = name_cost.get(prefix + "name-v2") or {}
        if nc:
            topn = sorted(nc.items(), key=lambda kv: -kv[1])[:25]
            book["name_cost_attribution_top25"] = [
                {"sym": s, "cost_frac_sum": round(v, 5)}
                for s, v in topn]
            pn = pd.read_csv(ROOT.parent.parent / "data"
                             / "cost-model-v2" / "per_name_costs.csv")
            pmap = dict(zip(pn["sym"], pn["cost_med_bps"]))
            for row in book["name_cost_attribution_top25"]:
                row["cost_med_bps"] = pmap.get(row["sym"])
        results["books"][bname] = book

    out_json = OUT / f"sector-cost-v2-{pd.Timestamp.now():%Y-%m-%d}.json"
    out_json.write_text(json.dumps(results, indent=1))
    print(f"wrote {out_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
