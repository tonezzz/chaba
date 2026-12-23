#!/usr/bin/env python3
"""Foreign-flow ROTATION OVERLAY backtest — monthly granularity
(card lab-flow-rotation-overlay, follow-up to lab-set-foreign-flow-signal
/ OPS-0128, report docs/reports/set-foreign-flow-2026-12-18.md).

Prior verdict: the flow signal is CROSS-SECTIONAL (which basket), not
temporal (when). This card tests whether that is harvestable as a
rotation overlay vs SET50 buy-and-hold, net of the 0.70% RT cost stack.

DATA (all pre-existing, audited — do NOT re-derive):
  * data/set-foreign-trade.csv  monthly foreign net buy/sell, M฿,
    1995-01..2026-11 (383 obs) — copied from gold-lab setmktstat.
  * data/set_stocks/*.csv       siamchart daily closes (event_study
    convention; |logret|>0.4 split artifacts masked per member-day).

SIGNAL (verbatim from research/flow_study.py — do not re-derive):
    net_int = (buy - sell) / (buy + sell)
    fz12 / fz24 = z-score of net_int vs trailing 12/24 months
                 (min_periods = half window; window INCLUDES month t)
    mom3    = sum of net_int over t-2..t   (reported, not traded)

TIMING (card spec): signal month t -> position for month t+1
("exit/entry at next month-start after signal month"). lag=1
sensitivity = publication-lag robust (signal t -> month t+2), same
convention as flow_study's primary read.

PRE-REGISTERED RULE VARIANTS (all reported, Bonferroni over 3):
  V1 LONG-ONLY TILT: fz12 > +1.5 -> hold EW{tourism,estates,operations}
     composite, else SET50.
  V2 ROTATION: default hold petrochem_utilities; when fz24 < -1.5
     rotate OUT of petrochem into SET50 ("same entry" = same next-
     month-start mechanics; SET50 is the hold-SET50 proxy the card
     specifies — no cash leg).
  V3 COMBINED: both legs simultaneously at 50% each (gross capped at
     100% — two fully-invested legs would be 200% gross otherwise).
     Sleeve A = V1 weights, sleeve B = V2 weights, final W = mean.

COSTS (backtest.py / flow_study.py stack): buy side 30bps
(commission+spread), sell side 40bps (+STT). A full switch A->B costs
40+30 = 70bps on switched notional; partial weight changes are charged
per-asset (increase = buy 30bps, decrease = sell 40bps). Monthly
rebalance => ~12 decision points/yr; costs charged on the month the
new weights first earn.

PLACEBO:
  P1 shifted-flow (PRIMARY): circular-shift net_int by k~U{12..36}
     months, recompute fz12/fz24 identically, rerun the full strategy
     incl. costs, B=500. Preserves flow autocorrelation + marginals.
  P2 random-month anchors (secondary): draw the same NUMBER of signal
     months uniformly inside the tradable era (marginal frequency
     matched, clustering destroyed -> higher turnover, honest cost
     penalty), B=500, independently per leg.
  p_beat = P(placebo net-Sharpe >= real net-Sharpe), one-sided.
  "Beats SET50 BH" read = real net Sharpe/CAGR/maxDD vs SET50 BH plus
  the placebo p on the same stats (bench is constant across placebos
  so p on Sharpe == p on Sharpe-delta).

METRICS per variant: net Sharpe (monthly x sqrt12), CAGR, maxDD, vs
SET50 BH; per-leg attribution (V3 sleeve contributions); turnover
(mean monthly traded notional, total switches); signal frequency
(% of tradable months with fz12>+1.5 / fz24<-1.5 — <5% => untradeable
flag regardless of Sharpe).

Run: .venv/bin/python research/flow_rotation_overlay.py [--boot 500]
     [--seed 7]
Outputs (data/, gitignored):
  flow_rotation_monthly.csv     per-month weights, gross/net returns
  flow_rotation_placebo.csv     placebo draws
  flow_rotation_overlay.json    verdict + metrics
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
sys.path.insert(0, ROOT)
import event_study as es          # noqa: E402
import flow_study as fs          # noqa: E402  (verbatim signal reuse)

OUT = os.path.join(EXP, "data")
BUY_BPS, SELL_BPS = fs.BUY_BPS, fs.SELL_BPS   # 30 / 40
TRADING_DAYS = 12                # monthly -> annualization

BUY_Z, BUY_THR = "fz12", 1.5     # card spec
SELL_Z, SELL_THR = "fz24", -1.5  # card spec
CYC_BASKETS = ["tourism", "estates", "operations"]
PETRO = "petrochem_utilities"
BENCH = "SET50"
ASSETS = ["CYC", "PETRO", BENCH]  # internal asset names
LAGS = (0, 1)                     # 0 = spec timing, 1 = pub-lag robust


def build_assets():
    """Monthly log-return panels -> strategy asset returns on the flow
    month grid. CYC = EW mean of the three cyclical basket log returns.
    Returns (assets_df, months_idx, n_dropped_nan)."""
    baskets_m = fs.build_monthly_panels()
    flow_f = fs.build_flow()
    months = flow_f.index

    def ser(name):
        return baskets_m[name].reindex(months)

    cyc = sum(ser(b) for b in CYC_BASKETS) / len(CYC_BASKETS)
    assets = pd.DataFrame({
        "CYC": cyc,
        "PETRO": ser(PETRO),
        BENCH: ser(BENCH),
    })
    # tradable months: all assets finite
    ok = assets.notna().all(axis=1)
    n_drop = int((~ok).sum())
    assets = assets[ok]
    months_idx = assets.index
    return assets, months_idx, n_drop, baskets_m


def decision_weights(flow_f, months_idx, lag):
    """Signal-month decision weights D[i] for month months_idx[i].

    Returns dict variant -> DataFrame (months x assets) of weights that
    APPLY to that month's return. lag=0: month m uses signal m-1;
    lag=1: month m uses signal m-2 (publication-lag robust).
    Months without a prior signal month get BENCH (V1/V3 sleeve A) /
    PETRO (V2 sleeve B) defaults — first tradable month is flat-to-
    default, disclosed.
    """
    f = flow_f.reindex(months_idx)
    buy_sig = (f[BUY_Z] > BUY_THR).fillna(False).values
    sell_sig = (f[SELL_Z] < SELL_THR).fillna(False).values
    n = len(months_idx)

    def sleeve_a(i):   # V1 tilt leg: cyc vs bench
        return {"CYC": 1.0, BENCH: 0.0, "PETRO": 0.0} if buy_sig[i] \
            else {"CYC": 0.0, BENCH: 1.0, "PETRO": 0.0}

    def sleeve_b(i):   # V2 rotation leg: petro vs bench
        return {"CYC": 0.0, BENCH: 1.0, "PETRO": 0.0} if sell_sig[i] \
            else {"CYC": 0.0, BENCH: 0.0, "PETRO": 1.0}

    # decision weights indexed by SIGNAL month position; shift forward
    # by (1+lag) months to get the weights earning month m's return
    shift = 1 + lag
    out = {}
    for name, fn in (("V1", sleeve_a), ("V2", sleeve_b)):
        D = pd.DataFrame([fn(i) for i in range(n)], index=months_idx)
        W = D.shift(shift).fillna(0.0)
        # months before first valid decision: default fully-invested
        # benchmark (V1/V3-A) — but sleeve_b default is PETRO; handle
        # per-variant below via explicit default rows.
        out[name] = W
    # V3 = 50/50 blend of the two sleeves' decision weights
    D3 = (pd.DataFrame([sleeve_a(i) for i in range(n)], index=months_idx)
          + pd.DataFrame([sleeve_b(i) for i in range(n)],
                         index=months_idx)) / 2.0
    out["V3"] = D3.shift(shift).fillna(0.0)

    # fill pre-signal months with each variant's documented default:
    # V1 -> BENCH, V2 -> PETRO, V3 -> 50/50 BENCH+PETRO
    first_valid = {}
    for name in out:
        w = out[name]
        pre = w.index[w[["CYC", "PETRO", BENCH]].abs().sum(axis=1) == 0]
        first_valid[name] = pre
    defaults = {
        "V1": {"CYC": 0.0, BENCH: 1.0, "PETRO": 0.0},
        "V2": {"CYC": 0.0, BENCH: 0.0, "PETRO": 1.0},
        "V3": {"CYC": 0.0, BENCH: 0.5, "PETRO": 0.5},
    }
    for name, w in out.items():
        d = defaults[name]
        for tm in first_valid[name]:
            w.loc[tm] = d
    return out, {"buy_freq": float(buy_sig.mean()),
                 "sell_freq": float(sell_sig.mean()),
                 "n_months": n,
                 "buy_months": int(buy_sig.sum()),
                 "sell_months": int(sell_sig.sum())}


def run_variant(W, assets):
    """Monthly strategy returns net of costs.

    W: weights earning each month's return (already time-shifted).
    Gross log ret = sum_a w_a * logret_a. Costs on weight changes vs
    prior month, charged to the month the new weights first earn:
    increase -> BUY_BPS, decrease -> SELL_BPS on |delta| notional.
    Returns dict of stats + monthly frame.
    """
    months = W.index
    A = assets.reindex(months)
    gross_log = (W[ASSETS].values * A[ASSETS].values).sum(axis=1)
    gross_simple = np.expm1(gross_log)

    dW = W[ASSETS].diff().fillna(W[ASSETS].iloc[0] if len(W) else 0.0)
    # first month: entering from cash costs buy side on full weight
    if len(W):
        dW.iloc[0] = W[ASSETS].iloc[0]
    cost = np.zeros(len(W))
    for j, a in enumerate(ASSETS):
        dw = dW[a].values
        cost += np.where(dw > 0, dw * BUY_BPS / 1e4,
                         np.where(dw < 0, -dw * SELL_BPS / 1e4, 0.0))
    net_simple = gross_simple - cost

    def stats(s):
        s = np.asarray(s, dtype=float)
        s = s[np.isfinite(s)]
        if len(s) < 12:
            return {"n": int(len(s))}
        eq = np.cumprod(1.0 + s)
        total = float(eq[-1] - 1.0)
        ann = float((1.0 + total) ** (12.0 / len(s)) - 1.0) \
            if total > -1 else np.nan
        peak = np.maximum.accumulate(eq)
        maxdd = float(np.max(1.0 - eq / peak))
        sd = float(np.std(s, ddof=1))
        sharpe = float(np.mean(s) / sd * math.sqrt(TRADING_DAYS)) \
            if sd > 0 else np.nan
        return {"n": int(len(s)), "total_ret": total, "ann_ret": ann,
                "sharpe": sharpe, "maxdd": maxdd,
                "hit": float(np.mean(s > 0))}

    bench_s = np.expm1(A[BENCH].values)
    traded = float(np.abs(dW.values).sum() / 2.0)   # one-way notional
    switches = int((np.abs(dW.values).sum(axis=1) > 1e-9).sum())
    frame = pd.DataFrame({
        "month": [m.strftime("%Y-%m") for m in months],
        "w_cyc": W["CYC"].values, "w_petro": W["PETRO"].values,
        "w_set50": W[BENCH].values,
        "gross_simple": gross_simple, "cost": cost,
        "net_simple": net_simple,
        "bench_simple": bench_s,
    })
    return {"gross": stats(gross_simple), "net": stats(net_simple),
            "bench_set50_bh": stats(bench_s),
            "mean_monthly_traded": traded / max(1, len(W)),
            "total_traded": traded, "n_rebalance_months": switches,
            "frame": frame}


def placebo_sharpe(flow_f, assets, months_idx, variant, lag, rng, boot,
                   kind="shift"):
    """Distribution of net Sharpe under the placebo.

    kind='shift': circular-shift net_int k~U{12..36}, recompute z,
    rerun identical decision logic.
    kind='random': random signal months, same marginal frequency.
    """
    out = []
    anns = []
    for rep in range(boot):
        if kind == "shift":
            sf = fs.shifted_flow(flow_f, rep,
                                 int(rng.integers(0, 2**31 - 1)))
            W, _ = decision_weights(sf, months_idx, lag)
        else:
            W = random_month_weights(flow_f, months_idx, variant, lag,
                                     rng)
        res = run_variant(W[variant], assets)
        sh = res["net"].get("sharpe", np.nan)
        an = res["net"].get("ann_ret", np.nan)
        if sh == sh:
            out.append(sh)
            anns.append(an)
    return np.array(out), np.array(anns)


def random_month_weights(flow_f, months_idx, variant, lag, rng):
    """Random-month placebo: same count of signal months, drawn
    uniformly inside the tradable era (marginal freq matched)."""
    f = flow_f.reindex(months_idx)
    n = len(months_idx)
    buy_n = int((f[BUY_Z] > BUY_THR).fillna(False).sum())
    sell_n = int((f[SELL_Z] < SELL_THR).fillna(False).sum())
    buy_mask = np.zeros(n, dtype=bool)
    sell_mask = np.zeros(n, dtype=bool)
    if buy_n:
        buy_mask[rng.choice(n, size=min(buy_n, n), replace=False)] = True
    if sell_n:
        sell_mask[rng.choice(n, size=min(sell_n, n), replace=False)] = True

    def sleeve_a(i):
        return {"CYC": 1.0, BENCH: 0.0, "PETRO": 0.0} if buy_mask[i] \
            else {"CYC": 0.0, BENCH: 1.0, "PETRO": 0.0}

    def sleeve_b(i):
        return {"CYC": 0.0, BENCH: 1.0, "PETRO": 0.0} if sell_mask[i] \
            else {"CYC": 0.0, BENCH: 0.0, "PETRO": 1.0}

    shift = 1 + lag
    cols = ["CYC", "PETRO", BENCH]
    if variant == "V1":
        D = pd.DataFrame([sleeve_a(i) for i in range(n)],
                         index=months_idx)[cols]
    elif variant == "V2":
        D = pd.DataFrame([sleeve_b(i) for i in range(n)],
                         index=months_idx)[cols]
    else:
        D = (pd.DataFrame([sleeve_a(i) for i in range(n)],
                          index=months_idx)[cols]
             + pd.DataFrame([sleeve_b(i) for i in range(n)],
                            index=months_idx)[cols]) / 2.0
    W = D.shift(shift).fillna(0.0)
    # same defaults as decision_weights
    pre = W.index[W[cols].abs().sum(axis=1) == 0]
    default = {"V1": {"CYC": 0.0, BENCH: 1.0, "PETRO": 0.0},
               "V2": {"CYC": 0.0, BENCH: 0.0, "PETRO": 1.0},
               "V3": {"CYC": 0.0, BENCH: 0.5, "PETRO": 0.5}}[variant]
    for tm in pre:
        W.loc[tm] = default
    return {variant: W}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boot", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    assets, months_idx, n_drop, baskets_m = build_assets()
    flow_f = fs.build_flow()
    print(f"tradable months: {len(months_idx)} "
          f"({months_idx[0].date()}..{months_idx[-1].date()}), "
          f"dropped_nonfinite={n_drop}")
    print(f"flow obs: {len(flow_f)} "
          f"({flow_f.index[0].date()}..{flow_f.index[-1].date()})")

    results = {}
    monthly_frames = []
    for lag in LAGS:
        W_all, freq = decision_weights(flow_f, months_idx, lag)
        for variant in ("V1", "V2", "V3"):
            res = run_variant(W_all[variant], assets)
            res["signal_freq"] = freq
            results[(variant, lag)] = res
            fr = res["frame"].copy()
            fr["variant"] = variant
            fr["lag"] = lag
            monthly_frames.append(fr)
            print(f"{variant} lag{lag}: net_sharpe="
                  f"{res['net'].get('sharpe'):.3f} "
                  f"ann={res['net'].get('ann_ret')} "
                  f"bench_sharpe={res['bench_set50_bh'].get('sharpe'):.3f} "
                  f"traded/mo={res['mean_monthly_traded']:.3f}")

    # ---- placebos -----------------------------------------------------
    plac_rows = []
    plac_summary = {}
    for lag in LAGS:
        for variant in ("V1", "V2", "V3"):
            real_sh = results[(variant, lag)]["net"].get("sharpe", np.nan)
            real_an = results[(variant, lag)]["net"].get("ann_ret", np.nan)
            for kind in ("shift", "random"):
                sh_dist, an_dist = placebo_sharpe(
                    flow_f, assets, months_idx, variant, lag, rng,
                    args.boot, kind=kind)
                key = f"{variant}_lag{lag}_{kind}"
                plac_summary[key] = {
                    "n": int(len(sh_dist)),
                    "sharpe_mean": float(np.nanmean(sh_dist)),
                    "sharpe_p90": float(np.nanpercentile(sh_dist, 90)),
                    "ann_mean": float(np.nanmean(an_dist)),
                    "real_net_sharpe": real_sh,
                    "real_net_ann": real_an,
                    "p_sharpe": float(np.mean(sh_dist >= real_sh))
                    if len(sh_dist) and real_sh == real_sh else None,
                    "p_ann": float(np.mean(an_dist >= real_an))
                    if len(an_dist) and real_an == real_an else None,
                }
                for rep, (s, a) in enumerate(zip(sh_dist, an_dist)):
                    plac_rows.append({"variant": variant, "lag": lag,
                                      "kind": kind, "rep": rep,
                                      "sharpe": float(s),
                                      "ann_ret": float(a)})
                print(f"placebo {key}: n={len(sh_dist)} "
                      f"p_sharpe={plac_summary[key]['p_sharpe']}")

    pd.concat(monthly_frames).to_csv(
        os.path.join(OUT, "flow_rotation_monthly.csv"), index=False)
    pd.DataFrame(plac_rows).to_csv(
        os.path.join(OUT, "flow_rotation_placebo.csv"), index=False)

    # ---- verdict ------------------------------------------------------
    n_variants = 3
    bonf = 0.10 / n_variants
    verdict_rows = []
    for lag in LAGS:
        for variant in ("V1", "V2", "V3"):
            r = results[(variant, lag)]
            ps = plac_summary[f"{variant}_lag{lag}_shift"]
            pr = plac_summary[f"{variant}_lag{lag}_random"]
            net, bench = r["net"], r["bench_set50_bh"]
            freq = r["signal_freq"]
            buy_untradeable = freq["buy_freq"] < 0.05
            sell_untradeable = freq["sell_freq"] < 0.05
            beats_bench = (net.get("sharpe", np.nan) == net.get("sharpe")
                           and bench.get("sharpe", np.nan)
                           == bench.get("sharpe")
                           and net["sharpe"] > bench["sharpe"])
            p_ok = (ps["p_sharpe"] is not None
                    and ps["p_sharpe"] < 0.10)
            p_bonf = (ps["p_sharpe"] is not None
                      and ps["p_sharpe"] < bonf)
            verdict_rows.append({
                "variant": variant, "lag": lag,
                "net_sharpe": net.get("sharpe"),
                "net_ann": net.get("ann_ret"),
                "net_maxdd": net.get("maxdd"),
                "gross_sharpe": r["gross"].get("sharpe"),
                "bench_sharpe": bench.get("sharpe"),
                "bench_ann": bench.get("ann_ret"),
                "bench_maxdd": bench.get("maxdd"),
                "delta_sharpe": (net.get("sharpe", np.nan)
                                 - bench.get("sharpe", np.nan)),
                "delta_ann": (net.get("ann_ret", np.nan)
                              - bench.get("ann_ret", np.nan)),
                "mean_monthly_traded": r["mean_monthly_traded"],
                "total_traded": r["total_traded"],
                "n_rebalance_months": r["n_rebalance_months"],
                "buy_freq": freq["buy_freq"],
                "sell_freq": freq["sell_freq"],
                "buy_months": freq["buy_months"],
                "sell_months": freq["sell_months"],
                "p_sharpe_shift": ps["p_sharpe"],
                "p_ann_shift": ps["p_ann"],
                "p_sharpe_random": pr["p_sharpe"],
                "beats_set50_bh": bool(beats_bench),
                "p_lt_0.10": bool(p_ok),
                "p_lt_bonferroni": bool(p_bonf),
                "untradeable_freq": bool(
                    (variant in ("V1", "V3") and buy_untradeable)
                    or (variant in ("V2", "V3") and sell_untradeable)),
            })
    vdf = pd.DataFrame(verdict_rows)
    vdf.to_csv(os.path.join(OUT, "flow_rotation_verdict.csv"),
               index=False)

    out = {
        "generated": str(pd.Timestamp.now()),
        "tradable_months": [str(months_idx[0].date()),
                            str(months_idx[-1].date())],
        "n_tradable_months": int(len(months_idx)),
        "n_dropped_nonfinite": n_drop,
        "costs": {"buy_bps": BUY_BPS, "sell_bps": SELL_BPS},
        "rules": {
            "V1": "fz12>+1.5 -> EW{tourism,estates,operations} else SET50",
            "V2": "fz24<-1.5 -> SET50 else petrochem_utilities",
            "V3": "0.5*V1 + 0.5*V2 (gross capped 100%)",
        },
        "bonferroni_alpha_0.10": bonf,
        "placebo": plac_summary,
        "verdict": verdict_rows,
        "monthly_csv": "data/flow_rotation_monthly.csv",
        "placebo_csv": "data/flow_rotation_placebo.csv",
    }
    with open(os.path.join(OUT, "flow_rotation_overlay.json"), "w") as fh:
        json.dump(out, fh, indent=2, default=str)

    pd.set_option("display.width", 220)
    print("\n=== verdict (lag0 primary) ===")
    print(vdf[vdf["lag"] == 0].to_string(index=False))


if __name__ == "__main__":
    main()
