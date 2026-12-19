#!/usr/bin/env python3
"""SET microstructure/anomaly factor study — card lab-set-microstructure-study.

Tony-approved pivot 2026-12-19: after events/news/flow/PEAD all NULL,
test structural/microstructure anomalies (liquidity-provision premium
class) rather than information signals.

PRE-REGISTERED HYPOTHESES (card spec):
  1. AMIHUD ILLIQUIDY — illiq = |ret| / turnover, long high-illiq
     decile/quintile vs SET50 BH, monthly rebalance.
  2. RANGE/VOL — Parkinson vol / (H-L)/C, long low-vol basket
     (betting-against-beta style, long-only) + high-vol reference.
  3. SHORT-INTEREST — descriptive only (~6mo depth); NOT scored here.
  4. MARGIN-PLEDGED INTENSITY — pledged/paidup ratio per security,
     monthly, longest feasible history.

UNIVERSES:
  pit  — set_pit_stocks_tr/ (~290 names, tr_close total-return adjusted,
         includes delisted names -> NO survivorship bias by construction;
         same harvest as god-pit-liquidity-premium / neglect-pit rescore)
  fdi  — fdi-sector-impact set_stocks/ (~82 current constituents, raw
         prices; SURVIVORSHIP CAVEAT: delisted names absent ->
         upward-biased for long-only illiq/vol baskets; the card's
         specced universe, kept for continuity)

FACTORS (sampled at month-end close; trailing windows on the stock's
OWN trading days, then ffilled to the bench calendar):
  amihud   : mean_{63td} |tr_ret| / (raw_close * volume)   [1/THB]
             daily Amihud; zero/NaN-turnover days excluded from mean.
             score = +log(illiq) for hi-illiq longs, -log(illiq) for lo.
  pvol     : Parkinson vol = sqrt( mean(ln(H/L)^2) / (4 ln2) ), 63td
  rvol     : mean((H-L)/close), 63td   (robustness variant of pvol)
  pledged  : pct_frac = pledged_shares / paidup_shares from
             set_margin_pledged_by_security.csv. Month-M value becomes
             usable at end of month M+2 (file for month M publishes
             ~mid M+1; 2-month lag is publication-safe). COVERAGE:
             per-security files are Top-50 pledged names only until
             2019-05; ~780-950 names/month from 2019-06 -> pledged
             variants run 2019-08+ only (pre-2019 cross-section is
             truncated to serially-pledged names, not representative).

ENGINE (absolute-equity share-count sim; same conventions as
liquidity_premium_test.run / score_god_pit_liq.run_monthly_dyn):
  * month-end close rebalance, equal weight, weights drift
  * decile = ceil(10% of eligible), quintile = ceil(20%)
  * cost = COST_SIDE * sum|dw| per rebalance; COST_SIDE=0.35%
    (~0.70% round trip on fully-traded notional — card spec); entry
    from cash and full liquidation each count turnover=1.0
  * delist convention: tr_close ffilled (freeze at last TR price),
    held names drop at next rebalance; liveness gate = raw row within
    45 calendar days for eligibility (score_wave1/god_pit convention)
  * single-day |tr_ret| > 0.35 zeroed as non-trading gap (same scrub as
    scrub_god_pit_liq.py — SET daily band ~+-30%; disclosed)
  * ledger starts at first month-end >= start with post-cost equity;
    full-window return uses initial cash 1.0 as base (entry cost
    included); era windows use within-era equity ratios.

BENCH: SET50 index buy-and-hold (card spec). Window default
2001-10-01 -> data end; era splits per OPS-0133 convention:
  E1 2001-10..2010-12, E2 2011-01..2018-12, E3 2019-01..end.

PLACEBOS (structure-preserving, OPS-0077/OPS-0128 analogs):
  P1 random-basket (PRIMARY): each rebalance picks K_m = ceil(frac *
     n_elig_m) names uniformly at random from the SAME eligible set.
     Equivalent to permuting scores across names within each date —
     preserves universe composition, basket size, turnover structure;
     breaks only the score->return link. B=--boot reps.
  P2 stale-signal: NOT Monte-Carlo — reported as deterministic variants
     would need separate runs; skipped here (factors are slow-moving
     characteristics; P1 is the decisive null).

Inference: p_beat = P(placebo excess >= real excess), one-sided, per
era + full window; Bonferroni over the scored variant family disclosed.

Run:
  /tmp/micro-venv/bin/python research/microstructure_factor_study.py \
      --out data/microstructure_study [--boot 500] [--seed 7]
"""
import argparse
import json
import math
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
FDI_DATA = os.path.join(EXP, "data")
GOLD_DATA = os.path.join(EXP, "..", "gold-thb-usd-causality", "data")

IDX_TICKERS = {"SET", "SET50", "SET100", "MAI", "SETHD"}
LIVE_DAYS = 45
SCRUB = 0.35
COST_SIDE = 0.0035          # ~0.70% round trip on traded notional
W_AMIHUD = 63
W_VOL = 63
MINP_AMIHUD = 40
MINP_VOL = 40
ERAS = [("E1_2001_2010", "2001-10-01", "2010-12-31"),
        ("E2_2011_2018", "2011-01-01", "2018-12-31"),
        ("E3_2019_end", "2019-01-01", None)]


# ---------------------------------------------------------------- data --

def load_stock_csv(path):
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date") \
        .sort_index()
    out = {"close": df["close"].astype(float),
           "volume": df["volume"].astype(float),
           "high": df["high"].astype(float),
           "low": df["low"].astype(float)}
    tr = (df["tr_close"].astype(float) if "tr_close" in df
          else df["close"].astype(float))
    # scrub: zero single-day |ret| > SCRUB as non-trading gap, then
    # rebuild the price series (scrub_god_pit_liq.py convention).
    # Range factors (H/L, (H-L)/C) are scale-invariant -> unaffected.
    r = tr.pct_change()
    r = r.mask(r.abs() > SCRUB, 0.0)
    first_valid = tr.first_valid_index()
    if first_valid is None:
        out["tr"] = tr                      # all-NaN -> skipped upstream
    else:
        base = float(tr.loc[first_valid])
        out["tr"] = base * (1.0 + r.fillna(0.0)).cumprod()
    return out


def load_universe(stocks_dir, bench):
    """Panels on the bench calendar + native-day series for factors."""
    tickers = sorted(f[:-4] for f in os.listdir(stocks_dir)
                     if f.endswith(".csv") and f[:-4] not in IDX_TICKERS)
    cal = bench.index
    TRP, RAW, VOL, HI, LO = {}, {}, {}, {}, {}
    native = {}
    for t in tickers:
        d = load_stock_csv(os.path.join(stocks_dir, t + ".csv"))
        s = d["tr"].dropna()
        if s.empty:
            continue
        native[t] = d
        TRP[t] = d["tr"].reindex(cal, method="ffill")
        RAW[t] = d["close"].reindex(cal, method="ffill")
        VOL[t] = d["volume"].reindex(cal, method="ffill")
        HI[t] = d["high"].reindex(cal, method="ffill")
        LO[t] = d["low"].reindex(cal, method="ffill")
    panels = {k: pd.DataFrame(v).sort_index() for k, v in
              [("trp", TRP), ("raw", RAW), ("vol", VOL),
               ("hi", HI), ("lo", LO)]}
    first = {t: native[t]["tr"].dropna().index.min() for t in native}
    last = {t: native[t]["tr"].dropna().index.max() for t in native}
    return panels, native, first, last


def make_eligible(first, last, cal):
    """eligible(d) -> set of tickers listed at d and live within
    LIVE_DAYS calendar days (raw row within 45d)."""
    cache = {}

    def eligible(d):
        ds = str(d.date())
        if ds not in cache:
            cache[ds] = {t for t in last
                         if first[t] <= d
                         and (d - last[t]).days <= LIVE_DAYS}
        return cache[ds]
    return eligible


# ------------------------------------------------------------- factors --

def factor_panel(native, cal, kind):
    """Per-stock trailing factor on native trading days -> ffilled
    panel on cal. kind in {amihud, pvol, rvol}."""
    cols = {}
    for t, d in native.items():
        if kind == "amihud":
            r = d["tr"].pct_change().abs()
            to = (d["close"] * d["volume"]).replace(
                [np.inf, -np.inf], np.nan)
            ill = (r / to).where(to > 0)
            f = ill.rolling(W_AMIHUD, min_periods=MINP_AMIHUD).mean()
        elif kind == "pvol":
            lr = np.log(d["high"] / d["low"])
            f = np.sqrt((lr ** 2).rolling(W_VOL,
                                          min_periods=MINP_VOL).mean()
                        / (4 * math.log(2)))
        elif kind == "rvol":
            rng = (d["high"] - d["low"]) / d["close"]
            f = rng.rolling(W_VOL, min_periods=MINP_VOL).mean()
        else:
            raise ValueError(kind)
        cols[t] = f.reindex(cal, method="ffill")
    return pd.DataFrame(cols).sort_index()


def pledged_panel(margin_csv, cal, columns):
    """pct_frac per (month, symbol) -> panel on cal.
    Month-M value usable at end of month M+2 (publication-safe)."""
    df = pd.read_csv(margin_csv, dtype={"month": str, "symbol": str})
    df["ym"] = pd.to_datetime(df["month"], format="%Y%m")
    p = df.pivot_table(index="ym", columns="symbol",
                       values="pct_frac", aggfunc="last")
    # usable at last day of month M+2: 2019-06-01 -> 2019-08-31
    p.index = p.index + pd.offsets.MonthEnd(3)
    p = p.reindex(columns=columns)
    return p.reindex(cal, method="ffill")


# ----------------------------------------------------------------- sim --

def month_end_dates(cal, start, end):
    s = cal[(cal >= pd.Timestamp(start)) & (cal <= pd.Timestamp(end))]
    return list(s.to_series().resample("ME").last().dropna().values)


def simulate_np(TRW, cal, S, rebal_dates, bench, mode, frac, rng,
                cost_side=COST_SIDE):
    """Fast numpy monthly-rebalance sim.

    TRW: (T x N) float64 tr_close on cal (NaN pre-listing).
    S:   (T x N) float64 score panel on cal (NaN = ineligible).
    mode: 'top' = nlargest(frac*n_elig) by score each rebalance;
          'random' = uniform K-of-eligible placebo.
    Returns (ledger DataFrame[date,eq,bench_eq], picks, turnover rows).
    """
    rb = [cal.get_loc(d) for d in rebal_dates if d in cal]
    if not rb:
        raise ValueError("no rebalance dates")
    start_i = rb[0]
    end_i = len(cal) - 1
    dates = cal[start_i:end_i + 1]
    T = len(dates)
    eq = np.full(T, np.nan)
    turnover_rows, picks_log = [], {}

    q = np.zeros(TRW.shape[1])
    flat_eq = 1.0
    ncol = TRW.shape[1]

    for j, ri in enumerate(rb):
        px = TRW[ri]
        v_pre = float(np.nansum(px * q)) if q.any() else flat_eq
        if v_pre <= 0:
            v_pre = flat_eq
        if q.any() and v_pre > 0:
            w_pre = (q * px) / v_pre
            w_pre[~np.isfinite(w_pre)] = 0.0
        else:
            w_pre = np.zeros(ncol)
        row = S[ri]
        elig = np.flatnonzero(np.isfinite(row))
        n = min(len(elig), max(1, int(math.ceil(frac * len(elig))))) \
            if len(elig) else 0
        if mode == "top" and n:
            part = np.argpartition(-row[elig], n - 1)[:n]
            sel = elig[part]
        elif mode == "random" and n:
            sel = rng.choice(elig, size=n, replace=False)
        else:
            sel = np.empty(0, dtype=int)
        # drop picks without a usable price (defensive; shouldn't fire)
        if len(sel):
            sel = sel[np.isfinite(px[sel]) & (px[sel] > 0)]
        picks_log[str(cal[ri].date())] = sel.tolist()
        w_new = np.zeros(ncol)
        if len(sel):
            w_new[sel] = 1.0 / len(sel)
        turnover = float(np.abs(w_new - w_pre).sum())
        turnover_rows.append({"date": str(cal[ri].date()),
                              "turnover": round(turnover, 4),
                              "n_pick": int(len(sel)),
                              "n_elig": int(len(elig))})
        eq_post = v_pre * (1.0 - cost_side * turnover)
        q[:] = 0.0
        if len(sel) and eq_post > 0:
            q[sel] = (eq_post / len(sel)) / px[sel]
        flat_eq = eq_post
        g = ri - start_i
        eq[g] = eq_post
        nxt_g = (rb[j + 1] - start_i) if j + 1 < len(rb) else T
        if not q.any():
            if nxt_g > g + 1:
                eq[g + 1:nxt_g] = eq_post
            continue
        hi = min(nxt_g, T)
        if hi > g + 1:
            seg = TRW[start_i + g + 1: start_i + hi, :]
            vals = np.nansum(seg * q[None, :], axis=1)
            vg = float(np.nansum(TRW[ri] * q))
            if vg > 0:
                eq[g + 1:hi] = eq_post * vals / vg
            else:
                eq[g + 1:hi] = eq_post

    bseg = bench.reindex(dates).ffill()
    b0 = float(bseg.iloc[0])
    led = pd.DataFrame({
        "date": dates,
        "eq": eq,
        "bench_eq": (bseg / b0).values,
    })
    return led, picks_log, turnover_rows


# ------------------------------------------------------------- metrics --

def window_metrics(led, start, end, base_one=False):
    eq = led.set_index("date")["eq"].astype(float)
    beq = led.set_index("date")["bench_eq"].astype(float)
    eq = eq[eq.index >= pd.Timestamp(start)]
    if end:
        eq = eq[eq.index <= pd.Timestamp(end)]
    beq = beq.reindex(eq.index).ffill()
    eq = eq.dropna()
    beq = beq.loc[eq.index]
    if len(eq) < 20:
        return None
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dr = eq.pct_change().dropna()
    bdr = beq.pct_change().dropna()
    if base_one:
        # full-window: initial cash 1.0 is the base (entry cost in)
        strat_ret = float(eq.iloc[-1] - 1.0)
        bench_ret = float(beq.iloc[-1] - 1.0)
    else:
        strat_ret = float(eq.iloc[-1] / eq.iloc[0] - 1)
        bench_ret = float(beq.iloc[-1] / beq.iloc[0] - 1)
    return {
        "n_days": int(len(eq)),
        "years": round(yrs, 2),
        "strat_total_ret_pct": round(strat_ret * 100, 2),
        "bench_total_ret_pct": round(bench_ret * 100, 2),
        "excess_pp": round((strat_ret - bench_ret) * 100, 2),
        "strat_cagr_pct": round(((1 + strat_ret) ** (1 / yrs) - 1) * 100,
                                2) if yrs and strat_ret > -1 else None,
        "strat_sharpe": round(float(dr.mean() / dr.std()
                                    * math.sqrt(252)), 2)
        if len(dr) > 2 and dr.std() else None,
        "bench_sharpe": round(float(bdr.mean() / bdr.std()
                                    * math.sqrt(252)), 2)
        if len(bdr) > 2 and bdr.std() else None,
        "strat_maxdd_pct": round(float(
            (eq / eq.cummax() - 1).min()) * 100, 2),
    }


def all_metrics(led, start, end):
    out = {"full": window_metrics(led, start, end, base_one=True)}
    for name, s, e in ERAS:
        ss = max(s, start)
        ee = min(e, end) if e else end
        if pd.Timestamp(ss) > pd.Timestamp(ee or "2100"):
            continue
        out[name] = window_metrics(led, ss, ee)
    return out


# ------------------------------------------------------------- variants --

def build_variants(panels, native, first, last, cal, margin_csv,
                   univ_name):
    """Return {name: (score_panel, frac, start_override)} — scores are
    SIGNED so that higher = preferred pick (direction always 'hi')."""
    eligible = make_eligible(first, last, cal)
    tickers = list(panels["trp"].columns)
    # eligibility mask on cal x tickers
    elig_rows = []
    for d in cal:
        el = eligible(d)
        elig_rows.append([t in el for t in tickers])
    elig_mat = pd.DataFrame(elig_rows, index=cal, columns=tickers)

    def mask(F):
        F = F.reindex(index=cal, columns=tickers)
        return F.where(elig_mat)

    variants = {}
    ami = factor_panel(native, cal, "amihud")
    pv = factor_panel(native, cal, "pvol")
    rv = factor_panel(native, cal, "rvol")
    la = np.log(ami.replace(0, np.nan))
    variants["amihud_hi_decile"] = (mask(la), 0.10, None)
    variants["amihud_hi_quintile"] = (mask(la), 0.20, None)
    variants["amihud_lo_decile"] = (mask(-la), 0.10, None)
    variants["lowvol_decile"] = (mask(-pv), 0.10, None)
    variants["lowvol_quintile"] = (mask(-pv), 0.20, None)
    variants["highvol_decile"] = (mask(pv), 0.10, None)
    variants["rangevol_lo_decile"] = (mask(-rv), 0.10, None)
    # liquidity-floor robustness: low-vol picks skew thin; re-run the
    # quintile restricted to names with trailing-63d median turnover
    # >= floor THB/day (stale-price artifact check, god-pit lesson)
    tv = {}
    for t, d in native.items():
        to = (d["close"] * d["volume"]).replace(
            [np.inf, -np.inf], np.nan)
        tv[t] = to.rolling(63, min_periods=40).median() \
            .reindex(cal, method="ffill")
    TV = pd.DataFrame(tv).sort_index().reindex(columns=tickers)
    for floor_m in (50.0, 100.0):
        fl = mask(-pv).where(TV >= floor_m * 1e6)
        variants[f"lowvol_quintile_liq{int(floor_m)}m"] = \
            (fl, 0.20, None)
    if margin_csv and os.path.exists(margin_csv):
        pl = pledged_panel(margin_csv, cal, tickers)
        variants["pledged_lo_decile"] = (mask(-pl), 0.10, "2019-08-01")
        variants["pledged_hi_decile"] = (mask(pl), 0.10, "2019-08-01")
    return variants


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--boot", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--start", default="2001-10-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--universes", default="pit,fdi")
    ap.add_argument("--margin", default=os.path.join(
        FDI_DATA, "set_margin_pledged_by_security.csv"))
    ap.add_argument("--skip-placebo", action="store_true")
    ap.add_argument("--only", default=None,
                    help="comma list of variant names or uni/name "
                         "to restrict the run")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    end = a.end or "2100-01-01"

    bench = pd.read_csv(os.path.join(GOLD_DATA, "set50.csv"),
                        parse_dates=["date"]).set_index("date")[
        "close"].astype(float).sort_index()
    bench = bench[bench.index >= pd.Timestamp(a.start)
                  - pd.DateOffset(years=3)]
    cal = bench.index

    results = {"config": {
        "start": a.start, "end": a.end, "boot": a.boot,
        "seed": a.seed, "cost_side": COST_SIDE,
        "scrub": SCRUB, "live_days": LIVE_DAYS,
        "w_amihud": W_AMIHUD, "w_vol": W_VOL,
        "eras": ERAS,
        "bench": "SET50.csv buy-and-hold",
        "note": "pit=set_pit_stocks_tr (TR-adjusted, delisted incl., "
                "no survivorship); fdi=set_stocks current constituents "
                "(survivorship caveat); pledged=month m-2 usable "
                "(publication-safe), full coverage only 2019-06+ -> "
                "variants start 2019-08"},
        "variants": {}}

    uni_dirs = {"pit": os.path.join(GOLD_DATA, "set_pit_stocks_tr"),
                "fdi": os.path.join(FDI_DATA, "set_stocks")}
    rng = np.random.default_rng(a.seed)

    for uname in [u for u in a.universes.split(",") if u]:
        udir = uni_dirs[uname]
        print(f"=== universe {uname}: {udir}", flush=True)
        panels, native, first, last = load_universe(udir, bench)
        tickers = list(panels["trp"].columns)
        print(f"  tickers={len(tickers)} cal={len(cal)}", flush=True)
        TRPV = panels["trp"].to_numpy(dtype=float)
        # align TRPV column order to tickers (already same)
        variants = build_variants(
            panels, native, first, last, cal,
            a.margin if os.path.exists(a.margin) else None, uname)
        if a.only:
            keep = set()
            for tok in a.only.split(","):
                tok = tok.strip()
                if "/" in tok:
                    u, v = tok.split("/", 1)
                    if u == uname:
                        keep.add(v)
                else:
                    keep.add(tok)
            variants = {k: v for k, v in variants.items()
                        if k in keep}

        for vname, (score, frac, vstart) in variants.items():
            v_start = max(a.start, vstart) if vstart else a.start
            rebal = month_end_dates(cal, v_start, end)
            S = score.to_numpy(dtype=float)
            led, picks, trows = simulate_np(
                TRPV, cal, S, rebal, bench, "top", frac, rng)
            met = all_metrics(led, v_start, end)
            led.to_csv(os.path.join(
                a.out, f"ledger_{uname}_{vname}.csv"), index=False)
            pd.DataFrame(trows).to_csv(os.path.join(
                a.out, f"turnover_{uname}_{vname}.csv"), index=False)
            named_picks = {d: [tickers[i] for i in sel]
                           for d, sel in picks.items()}
            with open(os.path.join(
                    a.out, f"picks_{uname}_{vname}.json"), "w") as f:
                json.dump(named_picks, f)

            plac_full, plac_eras, plac_sharpe, plac_ret = [], \
                {e[0]: [] for e in ERAS}, [], []
            if not a.skip_placebo:
                for rep in range(a.boot):
                    pled_, _, _ = simulate_np(
                        TRPV, cal, S, rebal, bench, "random", frac, rng)
                    pm = all_metrics(pled_, v_start, end)
                    if pm["full"]:
                        plac_full.append(pm["full"]["excess_pp"])
                        plac_sharpe.append(pm["full"]["strat_sharpe"])
                        plac_ret.append(pm["full"]
                                        ["strat_total_ret_pct"])
                    for en_, s_, e_ in ERAS:
                        mm = pm.get(en_)
                        if mm:
                            plac_eras[en_].append(mm["excess_pp"])
                    if (rep + 1) % 100 == 0:
                        print(f"  {uname}/{vname} placebo "
                              f"{rep+1}/{a.boot}", flush=True)
            real_full = met["full"]["excess_pp"] \
                if met["full"] else None
            p_beat = (float(np.mean([x >= real_full for x in plac_full]))
                      if plac_full and real_full is not None else None)
            era_p = {}
            for en_, s_, e_ in ERAS:
                rv = met.get(en_, {})
                rv_ex = rv["excess_pp"] if rv else None
                arr = plac_eras.get(en_, [])
                era_p[en_] = (float(np.mean([x >= rv_ex for x in arr]))
                              if arr and rv_ex is not None else None)
            results["variants"][f"{uname}/{vname}"] = {
                "frac": frac, "start": v_start, "metrics": met,
                "placebo": {
                    "p_beat_full": p_beat,
                    "p_beat_eras": era_p,
                    "n_boot": len(plac_full),
                    "placebo_excess_pp": {
                        "p10": round(float(np.percentile(
                            plac_full, 10)), 2) if plac_full else None,
                        "p50": round(float(np.percentile(
                            plac_full, 50)), 2) if plac_full else None,
                        "p90": round(float(np.percentile(
                            plac_full, 90)), 2) if plac_full else None,
                    },
                    "placebo_strat_ret_pct_p50": round(float(
                        np.nanpercentile(plac_ret, 50)), 2)
                    if plac_ret else None,
                },
            }
            print(f"  {uname}/{vname}: excess={real_full}pp "
                  f"p_beat={p_beat}", flush=True)
            with open(os.path.join(a.out, "summary.json"), "w") as f:
                json.dump(results, f, indent=2)

    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(results, f, indent=2)
    print(f"wrote {a.out}/summary.json")


if __name__ == "__main__":
    main()
