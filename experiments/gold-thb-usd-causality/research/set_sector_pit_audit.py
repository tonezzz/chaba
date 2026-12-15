#!/usr/bin/env python3
"""sector-mom12 PIT-membership audit — card edge-exhaust-sector-mom12-pit
(OPS-2537, 2026-12-15). Research-only: never writes ~/set-eval/paper.

Question: the live sector-mom12 ledger (+358.3% / Sharpe 0.55,
2007-01->2026-12) was built on data/set_pit_stocks (union of every
symbol ever in SET50/SET100 PIT) + data/set_pit_sectors.csv. How much
of that return survives TRUE point-in-time membership gating?

Findings baked into this script:

  * research/set_sector_rotation.py ALREADY gates membership — but at
    END-of-month: build_group_returns() assigns the return over
    (me[k-1] -> me[k]] the membership members_at(me[k]). The earned
    month (d -> d_next] is therefore weighted by members_at(d_next),
    i.e. next month's additions/removals leak into this month's
    sector returns (index-inclusion pops flatter the book).
  * The codebase's own PIT convention (live/set_pit_factor_paper.py)
    gates at the REBALANCE date = beginning of the earned month.
    This script rebuilds G and ew_all with that BoP convention
    (membership at me[k-1] for the return ending me[k]) and re-runs
    BOTH the base regime6m book and the global-overlay variant through
    the unchanged live run() loops — apples-to-apples.
  * set_pit_sectors.csv is a CURRENT snapshot (fetch_set_sectors.py):
    sector/industry applied to all history; 42 symbols UNKNOWN
    (mostly dead tickers), 51 'Delisted' names DO retain sector codes.
    That residual is quantified, not fixed (no PIT sector archive).

Usage (on tony-dell, inside a dispatch worktree with data/ populated):
  .venv/bin/python research/set_sector_pit_audit.py \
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
import set_sector_rotation as sr          # noqa: E402
import set_sector_paper as ssp            # noqa: E402
import set_timing_overlay_paper as sov    # noqa: E402

MIN_MEMBERS = 2
COST = ssp.COST


# ------------------------------------------------------------- panels --

def stock_monthly_returns(P, L, me_dates):
    """R[me_k, t] = close(me_k)/close(me_{k-1})-1, live at both ends.

    Identical math to the inner loop of sr.build_group_returns —
    factored out so EoP and BoP group panels share one R.
    """
    R = pd.DataFrame(index=me_dates, columns=P.columns, dtype=float)
    for k in range(1, len(me_dates)):
        d0, d1 = me_dates[k - 1], me_dates[k]
        with np.errstate(invalid="ignore", divide="ignore"):
            r = (P.loc[d1] / P.loc[d0] - 1)
        live_both = L.loc[d1] & L.loc[d0]
        R.iloc[k] = r.where(live_both).values
    return R


def group_panel(R, uni, sectors, level_col, me_dates, min_members,
                lag):
    """G[me_k, grp] = EW mean member stock return for month ending me_k.

    lag=0 -> membership at me_k   (current/EoP convention)
    lag=1 -> membership at me_{k-1} (PIT/BoP convention — the same
             gate set_pit_factor_paper.py applies at the rebalance
             date; the earned month (me_{k-1}, me_k] is then weighted
             by the roster you could actually have held at its start)
    """
    groups = {}
    for k in range(len(me_dates)):
        ref = me_dates[max(0, k - lag)]
        mem = sr.members_at(uni, ref)
        grp_of = {}
        for t in mem:
            s = sectors.get(t, {}).get(level_col)
            if s and s != "UNKNOWN":
                grp_of[t] = s
        groups[k] = grp_of
    cols = sorted({g for k in groups for g in groups[k].values()})
    out = pd.DataFrame(index=me_dates, columns=cols, dtype=float)
    cnt = out.copy()
    for k in range(len(me_dates)):
        g = {t: gg for t, gg in groups[k].items() if t in R.columns}
        if not g:
            continue
        sub = R.iloc[k][list(g.keys())]
        for grp in set(g.values()):
            vals = [sub[t] for t, gg in g.items() if gg == grp]
            vals = [v for v in vals if np.isfinite(v)]
            if len(vals) >= min_members:
                out.at[me_dates[k], grp] = float(np.mean(vals))
                cnt.at[me_dates[k], grp] = len(vals)
    return out, cnt, groups


def ew_panel(R, uni, me_dates, lag):
    """EW monthly return of ALL live PIT members (no sector filter)."""
    out = []
    for k in range(len(me_dates)):
        ref = me_dates[max(0, k - lag)]
        mem = sr.members_at(uni, ref)
        vals = [R.iloc[k][t] for t in mem
                if t in R.columns and np.isfinite(R.iloc[k][t])]
        out.append(float(np.mean(vals)) if vals else np.nan)
    return pd.Series(out, index=me_dates)


# ------------------------------------------------------------- stats --

def stats_from_led(led, eqcol="eq"):
    eqs = led[eqcol].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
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
            led["ew_eq"].iloc[-1] / led["ew_eq"].iloc[0] - 1) * 100, 2)
        if "ew_eq" in led else None,
        "invested_months": int(led["invested"].sum()),
        "n_months": int(len(led)),
    }


def stats_overlay(led):
    """sov ledger carries eq (overlay), base_eq, bench_eq, ew_eq."""
    out = {}
    for key, col in (("overlay", "eq"), ("base_regime6m", "base_eq")):
        eqs = led[col].astype(float)
        dr = eqs.pct_change().dropna()
        yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
               - pd.Timestamp(led["date"].iloc[0])).days / 365.25
        out[key] = {
            "total_ret_pct": round((eqs.iloc[-1] - 1) * 100, 2),
            "cagr_pct": round((eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
            if yrs else None,
            "sharpe": round(
                float(dr.mean() / dr.std() * np.sqrt(12)), 2)
            if len(dr) > 2 and dr.std() else None,
            "maxdd_pct": round(
                float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        }
    be = led["bench_eq"].astype(float)
    ee = led["ew_eq"].astype(float)
    out["bench_buyhold"] = {
        "total_ret_pct": round(float(be.iloc[-1] / be.iloc[0] - 1)
                               * 100, 2)}
    out["ew_all_pit"] = {
        "total_ret_pct": round(float(ee.iloc[-1] / ee.iloc[0] - 1)
                               * 100, 2)}
    out["veto_months"] = int(led["overlay_veto"].sum())
    out["invested_months"] = int(led["invested"].sum())
    return out


# -------------------------------------------------------- coverage ----

def coverage_report(uni, sectors, status_of, me_dates, R):
    """How much of the PIT membership does the sector map actually
    cover each month, and how much does EoP vs BoP membership differ?"""
    rows = []
    churn_member_months = 0
    churn_known_months = 0
    for k in range(1, len(me_dates)):
        d_prev, d = me_dates[k - 1], me_dates[k]
        mem_bop = sr.members_at(uni, d_prev)
        mem_eop = sr.members_at(uni, d)
        churn = mem_bop ^ mem_eop
        known_bop = {t for t in mem_bop
                     if sectors.get(t, {}).get("sector") not in
                     (None, "", "UNKNOWN")}
        live_fin = sum(1 for t in mem_bop
                       if t in R.columns
                       and np.isfinite(R.iloc[k].get(t, np.nan)))
        excl = mem_bop - known_bop
        excl_status = {}
        for t in excl:
            st = status_of.get(t, "?")
            st = "<blank>" if st is None or (isinstance(st, float)
                                             and np.isnan(st)) else st
            excl_status[st] = excl_status.get(st, 0) + 1
        rows.append(dict(
            month_end=str(d.date()),
            n_members=len(mem_bop),
            n_known_sector=len(known_bop),
            n_excluded_unknown=len(excl),
            n_live_finite=live_fin,
            pct_unknown=round(len(excl) / max(1, len(mem_bop)) * 100, 2),
            member_churn=len(churn),
            churn_known_sector=sum(
                1 for t in churn
                if sectors.get(t, {}).get("sector") not in
                (None, "", "UNKNOWN")),
            excl_status=excl_status))
        churn_member_months += len(churn)
        churn_known_months += sum(
            1 for t in churn
            if sectors.get(t, {}).get("sector") not in
            (None, "", "UNKNOWN"))
    df = pd.DataFrame(rows)
    excl_flat = {}
    for _, r in df.iterrows():
        for s, n in r["excl_status"].items():
            excl_flat[s] = excl_flat.get(s, 0) + n
    return {
        "n_months": int(len(df)),
        "member_months_total": int(df["n_members"].sum()),
        "known_sector_months": int(df["n_known_sector"].sum()),
        "pct_member_months_unknown_sector": round(
            100 * (1 - df["n_known_sector"].sum()
                   / max(1, df["n_members"].sum())), 2),
        "mean_pct_unknown_per_month": round(
            float(df["pct_unknown"].mean()), 2),
        "max_pct_unknown_per_month": round(
            float(df["pct_unknown"].max()), 2),
        "excluded_member_months_by_status": excl_flat,
        "eop_vs_bop_member_month_churn": int(churn_member_months),
        "eop_vs_bop_known_sector_churn": int(churn_known_months),
        "mean_members_per_month": round(
            float(df["n_members"].mean()), 1),
        "first_month": str(df["month_end"].iloc[0]),
        "last_month": str(df["month_end"].iloc[-1]),
        "monthly": df.drop(columns=["excl_status"]).to_dict("records"),
    }


def unknown_member_returns(uni, sectors, me_dates, R):
    """EW monthly return of the UNKNOWN-sector PIT members themselves
    (BoP membership, live+finite) vs the known-sector members — bounds
    the direction/magnitude of the survivor tilt from dropping them
    out of group returns."""
    unk, kno = [], []
    for k in range(1, len(me_dates)):
        ref = me_dates[k - 1]
        mem = sr.members_at(uni, ref)
        u, w = [], []
        for t in mem:
            if t not in R.columns:
                continue
            v = R.iloc[k].get(t, np.nan)
            if not np.isfinite(v):
                continue
            sec = sectors.get(t, {}).get("sector")
            (w if sec not in (None, "", "UNKNOWN") else u).append(v)
        unk.append(float(np.mean(u)) if u else np.nan)
        kno.append(float(np.mean(w)) if w else np.nan)
    u = pd.Series(unk, index=me_dates[1:])
    w = pd.Series(kno, index=me_dates[1:])
    both = pd.concat([u.rename("unk"), w.rename("kno")], axis=1).dropna()
    if both.empty:
        return {}
    cu = (1 + both["unk"]).cumprod()
    cw = (1 + both["kno"]).cumprod()
    return {
        "n_months": int(len(both)),
        "unk_mean_mo_pct": round(float(both["unk"].mean() * 100), 3),
        "kno_mean_mo_pct": round(float(both["kno"].mean() * 100), 3),
        "unk_minus_kno_mean_mo_pp": round(
            float((both["unk"] - both["kno"]).mean() * 100), 3),
        "unk_hit_gt_kno": round(
            float((both["unk"] > both["kno"]).mean()), 3),
        "unk_cum_ret_pct": round(float(cu.iloc[-1] - 1) * 100, 2),
        "kno_cum_ret_pct": round(float(cw.iloc[-1] - 1) * 100, 2),
        "note": "positive unk_minus_kno => excluding UNKNOWN members "
                "was conservative; negative => exclusion flatters",
    }


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--score", type=int, default=12)
    ap.add_argument("--levels", default="sector,industry",
                    help="comma-separated level_col values to audit")
    ap.add_argument("--out", default="/tmp/sector-pit-audit")
    a = ap.parse_args()
    data = Path(a.data)

    sectors, status_of = {}, {}
    sec_file = data / a.sectors
    if not sec_file.exists():
        sys.exit(f"missing {sec_file}")
    for _, r in pd.read_csv(sec_file).iterrows():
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

    R = stock_monthly_returns(P, L, me)

    # ---- self-check: lag=0 panels must equal sr's built-ins ----------
    G_chk, cnt_chk, _ = sr.build_group_returns(
        P, L, uni, sectors, "sector", me, MIN_MEMBERS)
    G0, cnt0, _ = group_panel(R, uni, sectors, "sector", me,
                              MIN_MEMBERS, lag=0)
    ew0 = ew_panel(R, uni, me, lag=0)
    ew_chk = sr.ew_all_monthly(R, uni, me)
    same_G = G0.fillna(-9e9).equals(G_chk.fillna(-9e9)) \
        and list(G0.columns) == list(G_chk.columns)
    same_ew = np.allclose(ew0.fillna(-9e9).values,
                          ew_chk.fillna(-9e9).values)
    print(f"self-check lag0==sr: G {same_G}, ew {same_ew}", flush=True)
    if not (same_G and same_ew):
        sys.exit("panel builder diverges from sr — aborting")

    overlay, used = sov.composite_signal(
        data, cal, list(sov.DEFAULT_SERIES))

    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "card": "edge-exhaust-sector-mom12-pit",
        "window": [a.start, a.end or str(me[-1].date())],
        "score_lookback": a.score, "cost": COST,
        "min_members": MIN_MEMBERS,
        "lag0": "membership at month-end of the return month (EoP — "
               "the convention inside set_sector_rotation.py; the "
               "+358.3% insample ledger used this)",
        "lag1": "membership at prior month-end (BoP — the "
               "set_pit_factor_paper.py convention: members_on at the "
               "rebalance date; the PIT-gated variant)",
        "sector_map": "set_pit_sectors.csv CURRENT snapshot — not "
                      "point-in-time; quantified in coverage block",
        "overlay_series": used,
    }, "coverage": {}, "levels": {}, "deltas": {}}

    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    tag = f"pit-{pd.Timestamp.now():%Y%m%d}"

    first = True
    for level in [s.strip() for s in a.levels.split(",") if s.strip()]:
        lvl = {"fine" if level == "sector" else "coarse": {}}
        Gs, ews = {}, {}
        for lag, name in ((0, "eop"), (1, "bop")):
            G, cnt, groups = group_panel(R, uni, sectors, level, me,
                                         MIN_MEMBERS, lag=lag)
            ew = ew_panel(R, uni, me, lag=lag)
            Gs[name], ews[name] = G, ew
            # base book through the unchanged live run() loop
            led = ssp.run(G, ew, bench, me, a.start,
                          a.end or str(me[-1].date()),
                          score_lookback=a.score, regime6m=True)
            led.to_csv(OUT / f"ledger_{level}_{name}_mom{a.score}"
                              f"_regime6m_{tag}.csv", index=False)
            lvl[name] = {"base": stats_from_led(led)}
            # global-overlay book through the unchanged overlay loop
            oled = sov.run(G, ew, bench, me, a.start,
                           a.end or str(me[-1].date()),
                           overlay=overlay, score_lookback=a.score,
                           regime6m=True)
            oled.to_csv(OUT / f"ledger_{level}_{name}_mom{a.score}"
                               f"_regime6m_global_{tag}.csv",
                        index=False)
            lvl[name]["overlay"] = stats_overlay(oled)
        # cell-level materiality of the EoP->BoP fix
        diff = (Gs["eop"] - Gs["bop"]).abs()
        lvl["eop_vs_bop_panel"] = {
            "cells_compared": int(np.isfinite(Gs["eop"].values).sum()),
            "cells_changed": int((diff > 1e-12).sum().sum()),
            "max_abs_diff": round(float(np.nanmax(diff.values)), 6),
            "mean_abs_diff_changed": round(float(
                diff.values[diff.values > 1e-12].mean()), 6),
        }
        if first:
            results["coverage"]["sector"] = coverage_report(
                uni, sectors, status_of, me, R)
            results["coverage"]["unknown_member_returns"] = \
                unknown_member_returns(uni, sectors, me, R)
            first = False
        results["levels"][level] = lvl

    # ---- collapse verdict -------------------------------------------
    for level, lvl in results["levels"].items():
        for book in ("base", "overlay"):
            e = lvl["eop"][book]
            b = lvl["bop"][book]
            if book == "base":
                e_ret = e["total_ret_pct"]
                b_ret = b["total_ret_pct"]
            else:
                e_ret = e["overlay"]["total_ret_pct"]
                b_ret = b["overlay"]["total_ret_pct"]
            bench = (e["bench_ret_pct"] if book == "base"
                     else e["bench_buyhold"]["total_ret_pct"])
            e_xs = e_ret - bench
            b_xs = b_ret - bench
            results["deltas"][f"{level}_{book}"] = {
                "eop_total_ret_pct": e_ret,
                "bop_total_ret_pct": b_ret,
                "delta_total_ret_pp": round(b_ret - e_ret, 2),
                "eop_excess_vs_bench_pp": round(e_xs, 2),
                "bop_excess_vs_bench_pp": round(b_xs, 2),
                "excess_collapse_pct": round(
                    100 * (e_xs - b_xs) / e_xs, 1) if e_xs else None,
                "eop_sharpe": (e["sharpe"] if book == "base"
                               else e["overlay"]["sharpe"]),
                "bop_sharpe": (b["sharpe"] if book == "base"
                               else b["overlay"]["sharpe"]),
                "eop_maxdd_pct": (e["maxdd_pct"] if book == "base"
                                  else e["overlay"]["maxdd_pct"]),
                "bop_maxdd_pct": (b["maxdd_pct"] if book == "base"
                                  else b["overlay"]["maxdd_pct"]),
            }

    out_json = OUT / f"sector-mom12-pit-{pd.Timestamp.now():%Y-%m-%d}.json"
    with open(out_json, "w") as f:
        json.dump(results, f, indent=2)
    print(json.dumps(results["deltas"], indent=2))
    print(f"wrote {out_json}")


if __name__ == "__main__":
    main()
