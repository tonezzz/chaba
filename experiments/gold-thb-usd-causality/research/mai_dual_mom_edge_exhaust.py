#!/usr/bin/env python3
"""Edge-exhaust evaluation for MAI dual-momentum (card
edge-exhaust-mai-dual-mom).

Faithful, parameterized port of live/set_paper_trade.py::run()+
summarize() — same close-to-close timing (signal at close d earns
d->d+1), same per-side cost convention, same fresh-FLAT window start
with indicators computed on full history.

Live rule (canonical):
  LONG entry when momN(mai) > 0 AND momN(usd_thb) < 0
  exit LONG when mai close < SMA(sma_exit)
  NOTE: there is NO entry-vs-SMA gate in the live rule (verified
  against research/set_backtest.py D_dual_mom — identical semantics).

Tasks covered:
  1. reproduce canonical summary_insample.json + trades_insample.json
  2. param grid: mom {63,126,189,252} x sma_exit {100,150,200,None}
     x thb {on,off} x cost {0.05,0.15,0.30}% -> Sharpe/ret/maxDD/RT
  3. era splits 2015-19 / 2020-23 / 2024-now + THB & vol regimes
  4. purged walk-forward: select on trailing 5y, test next 1y, roll
  5. DSR recomputed on this session's equity (cross-check vs
     docs/reports/edge-exhaust/multiple-testing-2026-12-15.json)

Run from experiments/gold-thb-usd-causality/:
  <exec-checkout>/.venv/bin/python research/mai_dual_mom_edge_exhaust.py \
      --out ../../docs/reports/edge-exhaust/mai-dual-mom-2026-12-15.json
"""
import argparse
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / "data"
CANON_SUMMARY = Path.home() / "set-eval" / "paper" / "summary_insample.json"
CANON_TRADES = Path.home() / "set-eval" / "paper" / "trades_insample.json"

MOM_GRID = [63, 126, 189, 252]
SMA_GRID = [100, 150, 200, None]
THB_GRID = [True, False]
COST_GRID = [0.0005, 0.0015, 0.003]
CANON = dict(mom_n=126, sma_exit=200, thb_on=True, cost=0.0015)
START = "2015-06-01"          # same --from as canonical run


def load():
    """Same loaders as live/set_paper_trade.py."""
    mai = pd.read_csv(LAB / "mai.csv", parse_dates=["date"]
                      ).set_index("date")["close"].astype(float).sort_index()
    thb = pd.read_csv(LAB / "usd_thb.csv", parse_dates=["date"]
                      ).set_index("date")["close"].astype(float).sort_index()
    df = pd.DataFrame(index=mai.index)
    df["px"] = mai
    df["thb"] = thb.reindex(df.index, method="ffill")
    return df


def add_indicators(df):
    out = {"px": df["px"], "thb": df["thb"]}
    for n in MOM_GRID:
        out[f"mom{n}"] = df["px"].pct_change(n)
        out[f"thbm{n}"] = df["thb"].pct_change(n)
    for n in [100, 150, 200]:
        out[f"sma{n}"] = df["px"].rolling(n).mean()
    out["thb_sma200"] = df["thb"].rolling(200).mean()
    out["vol20"] = df["px"].pct_change().rolling(20).std() * np.sqrt(252)
    out["vol_med"] = out["vol20"].median()
    return out


def _metrics(led, trades, final_eq):
    pnls = [t["pnl_pct"] for t in trades if "pnl_pct" in t]
    eq = led["eq"].astype(float)
    dr = eq.pct_change().dropna()
    sharpe = float(dr.mean() / dr.std() * np.sqrt(252)) \
        if len(dr) > 2 and dr.std() else None
    maxdd = float((eq / eq.cummax() - 1).min())
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    bh = float(led["px"].astype(float).iloc[-1]
               / led["px"].astype(float).iloc[0] - 1)
    return {
        "n_buy": len([t for t in trades if t["side"] == "BUY"]),
        "n_roundtrips": len(pnls),
        "n_open": 1 if led["pos"].iloc[-1] == "LONG" else 0,
        "total_ret_pct": round((final_eq - 1) * 100, 2),
        "cagr_pct": round((final_eq ** (1 / yrs) - 1) * 100, 2)
        if yrs > 0 else None,
        "mean_pnl_pct": round(float(np.mean(pnls)), 2) if pnls else None,
        "win_rate": round(sum(1 for p in pnls if p > 0) / len(pnls), 3)
        if pnls else None,
        "sharpe": round(sharpe, 2) if sharpe is not None else None,
        "maxdd_pct": round(maxdd * 100, 2),
        "buyhold_ret_pct": round(float(bh * 100), 2),
        "final_pos": led["pos"].iloc[-1],
        "final_mtm_pct": led["mtm_pct"].iloc[-1],
    }


def simulate(I, start, mom_n=126, sma_exit=200, thb_on=True, cost=0.0015,
             end=None, param_at=None, entry_sma_gate=False):
    """Faithful port of live run(). `entry_sma_gate=True` is the WRONG
    variant (px>=sma required to enter) kept only for delta forensics.
    `param_at(date)` returns a param dict for walk-forward schedules."""
    idx = I["px"].index
    sel = idx >= pd.Timestamp(start)
    if end is not None:
        sel &= idx <= pd.Timestamp(end)
    sub_idx = idx[sel]
    pos = "FLAT"
    entry_px = entry_date = None
    equity = 1.0
    prev_px = None
    rows, trades = [], []
    p = dict(mom_n=mom_n, sma_exit=sma_exit, thb_on=thb_on, cost=cost)
    for d in sub_idx:
        if param_at is not None:
            q = param_at(d)
            if q != p:
                p = q
        px = float(I["px"].loc[d])
        if prev_px is not None and pos == "LONG":
            equity *= px / prev_px
        mom = float(I[f"mom{p['mom_n']}"].loc[d])
        thb6 = float(I[f"thbm{p['mom_n']}"].loc[d])
        sma = float(I[f"sma{p['sma_exit']}"].loc[d]) \
            if p["sma_exit"] else np.nan
        action = ""
        if pos == "FLAT":
            ok = not np.isnan(mom) and mom > 0
            if p["thb_on"]:
                ok = ok and not np.isnan(thb6) and thb6 < 0
            if p["sma_exit"]:
                ok = ok and not np.isnan(sma)
            if entry_sma_gate and p["sma_exit"]:
                ok = ok and not np.isnan(sma) and px >= sma
            if ok:
                pos = "LONG"
                entry_px, entry_date = px, d
                equity *= 1 - p["cost"]
                action = "BUY"
                trades.append(dict(date=str(d.date()), side="BUY",
                                   px=round(px, 2)))
        elif p["sma_exit"] and not np.isnan(sma) and px < sma:
            pnl = px / entry_px - 1 - 2 * p["cost"]
            equity *= 1 - p["cost"]
            trades.append(dict(date=str(d.date()), side="SELL",
                               px=round(px, 2),
                               pnl_pct=round(pnl * 100, 2)))
            pos, entry_px, entry_date = "FLAT", None, None
            action = "SELL"
        mtm = (px / entry_px - 1) * 100 if pos == "LONG" else \
            (trades[-1]["pnl_pct"] if trades and "pnl_pct" in trades[-1]
             else 0.0)
        rows.append(dict(date=str(d.date()), px=round(px, 2), pos=pos,
                         action=action, eq=round(equity, 8),
                         mtm_pct=round(float(mtm), 2)))
        prev_px = px
    return pd.DataFrame(rows), trades, equity


def task_reproduce(I):
    led, trades, eq = simulate(I, START, **CANON)
    s = _metrics(led, trades, eq)
    s["window"] = [led["date"].iloc[0], led["date"].iloc[-1]]
    canon = json.load(open(CANON_SUMMARY))
    canon_trades = json.load(open(CANON_TRADES))
    # canon n_trades counts BUY events; ours is n_buy (same thing)
    mine_view = dict(s)
    mine_view["n_trades"] = s["n_buy"]
    diffs = {k: {"canon": canon.get(k), "mine": mine_view.get(k)}
             for k in ("window", "n_trades", "n_roundtrips",
                       "total_ret_pct", "mean_pnl_pct", "win_rate",
                       "sharpe", "maxdd_pct", "buyhold_ret_pct",
                       "final_pos", "final_mtm_pct")
             if canon.get(k) != mine_view.get(k)}
    my_ev = [(t["date"], t["side"], t["px"]) for t in trades]
    canon_ev = [(t["date"], t["side"], t["px"]) for t in canon_trades]
    buys = [t for t in trades if t["side"] == "BUY"]
    sma200 = I["px"].rolling(200).mean()
    below = sum(1 for t in buys
                if t["px"] < float(sma200.loc[pd.Timestamp(t["date"])]))
    # the wrong variant: entry gated by px >= sma_exit
    wg_led, wg_trades, wg_eq = simulate(
        I, START, entry_sma_gate=True, **CANON)
    wg = _metrics(wg_led, wg_trades, wg_eq)
    return {
        "canonical_summary": canon,
        "reproduced_summary": s,
        "summary_field_diffs": diffs,
        "summary_exact_match": not diffs,
        "trades_n_mine": len(my_ev),
        "trades_n_canon": len(canon_ev),
        "trades_exact_match": my_ev == canon_ev,
        "canonical_buys_total": len(buys),
        "canonical_buys_below_exit_sma_at_entry": below,
        "wrong_variant_entry_px_ge_sma": wg,
        "wrong_variant_note": ("adding px>=sma200 entry gate yields "
                               "~5 roundtrips / ~10 trade events / "
                               "+97% — matches the reported external "
                               "re-implementation (+97%/10 trades). "
                               "Live rule has NO entry SMA gate; "
                               "set_backtest.py D_dual_mom agrees."),
    }, led, trades, eq


def task_grid(I):
    rows = []
    for mom_n in MOM_GRID:
        for sma_exit in SMA_GRID:
            for thb_on in THB_GRID:
                for cost in COST_GRID:
                    led, trades, eq = simulate(
                        I, START, mom_n=mom_n, sma_exit=sma_exit,
                        thb_on=thb_on, cost=cost)
                    m = _metrics(led, trades, eq)
                    rows.append(dict(
                        mom_n=mom_n,
                        sma_exit=("none" if sma_exit is None
                                  else sma_exit),
                        thb="on" if thb_on else "off",
                        cost_pct=round(cost * 100, 2),
                        sharpe=m["sharpe"], total_ret_pct=m["total_ret_pct"],
                        cagr_pct=m["cagr_pct"], maxdd_pct=m["maxdd_pct"],
                        n_roundtrips=m["n_roundtrips"],
                        n_open=m["n_open"], win_rate=m["win_rate"],
                        final_pos=m["final_pos"]))
    return pd.DataFrame(rows)


def _era_table(led):
    led = led.copy()
    led["d"] = pd.to_datetime(led["date"])
    led["eq"] = led["eq"].astype(float)
    led["lr"] = np.log(led["eq"]).diff().fillna(0.0)
    eras = [("2015-06-02", "2019-12-31", "2015-19"),
            ("2020-01-01", "2023-12-31", "2020-23"),
            ("2024-01-01", "2100-01-01", "2024-now")]
    tot_lr = float(led["lr"].sum())
    out = {}
    for a, b, name in eras:
        before = led[led["d"] < a]
        seg = led[(led["d"] >= a) & (led["d"] <= b)]
        if seg.empty:
            continue
        base = float(before["eq"].iloc[-1]) if len(before) else 1.0
        out[name] = dict(
            window=[str(seg["d"].iloc[0].date()),
                    str(seg["d"].iloc[-1].date())],
            ret_pct=round((float(seg["eq"].iloc[-1]) / base - 1) * 100, 2),
            log_pnl_share=round(float(seg["lr"].sum()) / tot_lr, 3)
            if tot_lr else None,
            days=int(len(seg)))
    return out, tot_lr


def task_eras_regimes(led, I):
    era_out, tot_lr = _era_table(led)
    led2 = led.copy()
    led2["d"] = pd.to_datetime(led2["date"])
    led2["lr"] = np.log(led2["eq"].astype(float)).diff().fillna(0.0)
    idx = led2["d"]
    lab = pd.DataFrame({
        "thb": I["thb"].reindex(idx).values,
        "thb_sma": I["thb_sma200"].reindex(idx).values,
        "vol": I["vol20"].reindex(idx).values,
        "lr": led2["lr"].values})
    vol_med = float(I["vol_med"])
    regimes = {}
    for name, mask in [
        ("thb_weak_usdthb_above_sma200",
         lab["thb"] > lab["thb_sma"]),
        ("thb_strong_usdthb_below_sma200",
         lab["thb"] <= lab["thb_sma"]),
        ("vol_high_above_median", lab["vol"] > vol_med),
        ("vol_low_below_median", lab["vol"] <= vol_med),
    ]:
        m = mask.fillna(False)
        regimes[name] = dict(
            days=int(m.sum()),
            log_pnl_share=round(float(lab.loc[m, "lr"].sum())
                                / float(lab["lr"].sum()), 3),
            mean_daily_lr_bp=round(float(lab.loc[m, "lr"].mean())
                                   * 1e4, 2))
    regimes["_note"] = ("shares of total log equity P&L over the sim "
                        "window; THB regime = usd_thb vs own sma200 "
                        f"(median vol20={vol_med:.2f})")
    return era_out, regimes


def task_walkforward(I):
    test_years = list(range(2021, 2027))
    # cost is a friction assumption, not a strategy choice — selecting
    # it degenerately picks the cheapest cell every year. Hold it at
    # the canonical 0.15%/side; select over (mom, sma_exit, thb) only.
    grid_keys = [(m, s, t, CANON["cost"]) for m in MOM_GRID
                 for s in SMA_GRID for t in THB_GRID]
    selections = {}
    for Y in test_years:
        tr0 = max(f"{Y-5}-01-01", "2015-06-02")
        tr1 = f"{Y-1}-12-31"
        best, best_key = None, None
        for (m, s, t, c) in grid_keys:
            led, trades, eq = simulate(I, tr0, mom_n=m, sma_exit=s,
                                       thb_on=t, cost=c, end=tr1)
            sm = _metrics(led, trades, eq)
            score = (sm["sharpe"] if sm["sharpe"] is not None else -9,
                     sm["total_ret_pct"] if sm["total_ret_pct"]
                     is not None else -9)
            if best is None or score > best:
                best, best_key = score, (m, s, t, c)
        selections[Y] = dict(train_window=[tr0, tr1],
                             params=list(best_key),
                             train_sharpe=round(float(best[0]), 3),
                             train_ret_pct=round(float(best[1]), 2))
    sched = {Y: dict(mom_n=k[0], sma_exit=k[1], thb_on=k[2], cost=k[3])
             for Y, k in ((Y, v["params"]) for Y, v in selections.items())}

    def param_at(d):
        return sched.get(d.year, sched[min(sched)])

    led, trades, eq = simulate(I, "2021-01-01", param_at=param_at)
    stitched = _metrics(led, trades, eq)
    led["d"] = pd.to_datetime(led["date"])
    led["eq"] = led["eq"].astype(float)
    yr_ret = {}
    for Y in test_years:
        seg = led[led["d"].dt.year == Y]
        if seg.empty:
            continue
        before = led[led["d"] < pd.Timestamp(f"{Y}-01-01")]
        base = float(before["eq"].iloc[-1]) if len(before) else 1.0
        yr_ret[str(Y)] = round(
            (float(seg["eq"].iloc[-1]) / base - 1) * 100, 2)
    # canonical fixed params, continuous sim sliced to same OOS span
    cled, ctrades, ceq = simulate(I, START, **CANON)
    cled["d"] = pd.to_datetime(cled["date"])
    cled["eq"] = cled["eq"].astype(float)
    pre = cled[cled["d"] < "2021-01-01"]
    oos = cled[cled["d"] >= "2021-01-01"]
    base_eq = float(pre["eq"].iloc[-1])
    canon_ret = float(oos["eq"].iloc[-1] / base_eq - 1)
    dr = oos["eq"].pct_change().dropna()
    canon_sharpe = float(dr.mean() / dr.std() * np.sqrt(252)) \
        if dr.std() else None
    canon_dd = float((oos["eq"] / oos["eq"].cummax() - 1).min())
    canon_key = [CANON["mom_n"], CANON["sma_exit"], CANON["thb_on"],
                 CANON["cost"]]
    freq = Counter(tuple(v["params"]) for v in selections.values())
    return {
        "method": ("for each test year Y: pick argmax-(train Sharpe, "
                   "train ret) params on trailing 5y [Y-5,Y-1] "
                   "(fresh-FLAT train sim, cost fixed at canonical "
                   "0.15%/side — cost is friction, not a selectable "
                   "param), then run continuously 2021-01-01->end "
                   "switching params each Jan 1; position carries "
                   "across switches. Purged: train/test disjoint."),
        "test_years": test_years,
        "selections": {str(Y): v for Y, v in selections.items()},
        "selection_freq": {str(k): n for k, n in freq.most_common()},
        "canonical_params": canon_key,
        "canonical_selected_years": [Y for Y in test_years
                                     if selections[Y]["params"]
                                     == canon_key],
        "stitched_oos": stitched,
        "stitched_oos_year_ret_pct": yr_ret,
        "canonical_oos_window": [str(oos["d"].iloc[0].date()),
                                 str(oos["d"].iloc[-1].date())],
        "canonical_oos_total_ret_pct": round(canon_ret * 100, 2),
        "canonical_oos_sharpe": round(canon_sharpe, 2)
        if canon_sharpe else None,
        "canonical_oos_maxdd_pct": round(canon_dd * 100, 2),
    }


def task_dsr(led):
    """Recompute DSR on this session's daily equity returns."""
    import importlib.util as iu
    spec = iu.spec_from_file_location(
        "ds", HERE.parent.parent / "trading-strategy-eval"
        / "deflated_sharpe.py")
    ds = iu.module_from_spec(spec)
    spec.loader.exec_module(ds)
    eq = led["eq"].astype(float)
    r_simple = eq.pct_change().dropna().to_numpy()
    r_log = np.diff(np.log(eq.to_numpy()))
    res = {}
    for tag, r in (("simple", r_simple), ("log", r_log)):
        T = len(r)
        sr_ann = float(r.mean() / r.std() * math.sqrt(252))
        sr_p = sr_ann / math.sqrt(252)
        skew = float(pd.Series(r).skew())
        kurt = float(pd.Series(r).kurt() + 3)
        res[tag] = {"sr_ann": round(sr_ann, 3), "n_obs": T,
                    "skew": round(skew, 3), "kurt_pearson": round(kurt, 2)}
        for N in (50, 150, 500, 1000, 2000):
            d = ds.deflated_sharpe(sr_p, T, N, skew=skew, kurt=kurt)
            req_p = ds.required_sharpe_period(N, T, skew=skew, kurt=kurt)
            res[tag][f"N{N}"] = {
                "dsr": round(d["dsr"], 4),
                "required_sharpe_ann":
                    round(req_p * math.sqrt(252), 3),
                "clears": d["clears_5pct"]}
        # PSR vs zero (no selection correction)
        res[tag]["psr_vs_zero"] = round(
            ds.psr(sr_p, 0.0, T, skew=skew, kurt=kurt), 4)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    df = load()
    I = add_indicators(df)

    repro, led, trades, eq = task_reproduce(I)
    grid_df = task_grid(I)
    eras, regimes = task_eras_regimes(led, I)
    # buy-hold per era for context
    px = I["px"]
    bh_eras = {}
    for d0, d1, name in [("2015-06-02", "2019-12-31", "2015-19"),
                         ("2020-01-01", "2023-12-31", "2020-23"),
                         ("2024-01-01", "2100-01-01", "2024-now")]:
        seg = px[(px.index >= d0) & (px.index <= d1)]
        if len(seg) > 1:
            prev = px[px.index < d0]
            base = float(prev.iloc[-1]) if len(prev) else float(seg.iloc[0])
            bh_eras[name] = round(
                (float(seg.iloc[-1]) / base - 1) * 100, 2)
    eras["buyhold_ret_pct_by_era"] = bh_eras
    wfo = task_walkforward(I)
    dsr = task_dsr(led)

    canon_row = grid_df[
        (grid_df.mom_n == CANON["mom_n"])
        & (grid_df.sma_exit == CANON["sma_exit"])
        & (grid_df.thb == ("on" if CANON["thb_on"] else "off"))
        & (grid_df.cost_pct == round(CANON["cost"] * 100, 2))]
    # one-at-a-time neighborhood around canonical = plateau check
    neigh = []
    base = dict(mom_n=CANON["mom_n"], sma_exit=CANON["sma_exit"],
                thb=CANON["thb_on"], cost=CANON["cost"])
    for dim, vals in (("mom_n", MOM_GRID), ("sma_exit", SMA_GRID),
                      ("thb", THB_GRID), ("cost", COST_GRID)):
        for v in vals:
            p = dict(base)
            p[dim] = v
            key_thb = "on" if p["thb"] else "off"
            row = grid_df[
                (grid_df.mom_n == p["mom_n"])
                & (grid_df.sma_exit == (
                    "none" if p["sma_exit"] is None else p["sma_exit"]))
                & (grid_df.thb == key_thb)
                & (grid_df.cost_pct == round(p["cost"] * 100, 2))]
            if len(row):
                r = row.iloc[0]
                neigh.append(dict(
                    dim=dim, value=("none" if v is None else
                                    ("on" if v is True else
                                     "off" if v is False else v)),
                    sharpe=r["sharpe"], total_ret_pct=r["total_ret_pct"],
                    maxdd_pct=r["maxdd_pct"],
                    n_roundtrips=r["n_roundtrips"]))
    canon_sharpes = grid_df["sharpe"].astype(float)
    grid_summary = dict(
        n_combos=len(grid_df),
        sharpe_max=round(float(canon_sharpes.max()), 2),
        sharpe_min=round(float(canon_sharpes.min()), 2),
        canonical_pct_rank=round(
            float((canon_sharpes < float(canon_row.iloc[0]["sharpe"])
                   ).mean() * 100), 1),
        canonical_row=canon_row.to_dict("records"),
        one_at_a_time_neighborhood=neigh,
        top10_by_sharpe=grid_df.nlargest(
            10, "sharpe")[["mom_n", "sma_exit", "thb", "cost_pct",
                           "sharpe", "total_ret_pct", "maxdd_pct",
                           "n_roundtrips", "win_rate"]].to_dict("records"),
        bottom5_by_sharpe=grid_df.nsmallest(
            5, "sharpe")[["mom_n", "sma_exit", "thb", "cost_pct",
                         "sharpe", "total_ret_pct", "maxdd_pct",
                         "n_roundtrips"]].to_dict("records"),
    )

    out = dict(
        card="edge-exhaust-mai-dual-mom",
        date="2026-12-15",
        sim_convention=("signal at close d earns d->d+1 close-to-close; "
                        "cost per side; FLAT at window start; "
                        "indicators on full history"),
        data_window=[str(df.index[0].date()), str(df.index[-1].date())],
        sim_window=[led["date"].iloc[0], led["date"].iloc[-1]],
        canonical_params={k: ("none" if v is None else v)
                          for k, v in CANON.items()},
        reproduction=repro,
        grid_summary=grid_summary,
        grid=grid_df.to_dict("records"),
        eras=eras,
        regimes=regimes,
        walkforward=wfo,
        dsr=dsr,
        dsr_census_ref="docs/reports/edge-exhaust/"
                       "multiple-testing-2026-12-15.json",
    )
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=2, default=str)
    csv_path = str(a.out).replace(".json", "-grid.csv")
    grid_df.to_csv(csv_path, index=False)
    print("== reproduction ==")
    print(json.dumps({k: repro[k] for k in
                      ("summary_field_diffs", "trades_exact_match",
                       "canonical_buys_below_exit_sma_at_entry",
                       "wrong_variant_entry_px_ge_sma")},
                     indent=2, default=str))
    print("== eras ==", json.dumps(eras, indent=1))
    print("== regimes ==", json.dumps(regimes, indent=1))
    print("== dsr ==", json.dumps(dsr, indent=1)[:3000])
    print("== wfo stitched ==", json.dumps(wfo["stitched_oos"], default=str))
    print("== wfo canon oos ==", wfo["canonical_oos_total_ret_pct"],
          wfo["canonical_oos_sharpe"], wfo["canonical_oos_maxdd_pct"])
    print("== selections ==", json.dumps(wfo["selections"], default=str))
    print("== grid top5 ==",
          grid_df.nlargest(5, "sharpe")[
              ["mom_n", "sma_exit", "thb", "cost_pct", "sharpe",
               "total_ret_pct", "maxdd_pct", "n_roundtrips"]]
          .to_string(index=False))
    print("wrote", a.out, "and", csv_path)


if __name__ == "__main__":
    main()
