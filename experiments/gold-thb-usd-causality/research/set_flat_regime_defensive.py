#!/usr/bin/env python3
"""Flat-regime defensive-sleeve eval — card
flat-regime-allocation-what-should-the-b-8ba588 (OPS-2623).

The regime6m-gated sector-mom12 paper book (live/set_sector_paper.py
--regime6m) holds FLAT (~43% of months, 102/239 in the 2007->now
ledger) whenever SET trailing-6m monthly return <= 0. The ledger's
flat leg earns 0 (literal cash). This script asks: would a defensive
sleeve held during FLAT months improve the combined equity curve
(return per unit drawdown) or just add noise?

Candidates (all monthly marks, same earn-month grid as the ledger):
  cash0          literal cash — the ledger status quo (0%/mo)
  cash_policy    BOT policy rate / 12 (rate in effect at rebalance)
  cash_tbill3m   BOT 3M T-bill avg bidding yield / 12 (prev-month
                 published value; falls back to policy rate where the
                 BOT table has no coverage, i.e. after 2026-02)
  sethd_idx      SETHD high-dividend INDEX price return (sethd.csv;
                 starts 2011-08 — no earlier THA dividend-index history
                 in the lab)
  etf_1div_tr    1DIV (ThaiDex SET High Dividend ETF) TOTAL return —
                 daily close + cash dividends reinvested monthly
                 (inputs/etf_1div_daily_tr.csv; starts 2011-08-10)
  gold_usd       xau_usd_spliced.csv (Perth 1991-2000 + GC=F seam)
                 USD price return
  gold_thb       gold in THB terms: XAUUSD * USDTHB product
  usd_carry      long USD vs THB: USDTHB FX return + EFFR/12
                 (USD cash yield), i.e. what a THB investor earns
                 holding USD money-market
  mai_idx        MAI index price return (mai.csv)

Cost model (matches set_sector_paper.py COST=0.15% x |dw|):
  the ledger's `turnover` column already carries the sector-weight
  turnover (incl. the ~1.0 sell-all on invested->flat and buy-all on
  flat->invested). A flat-leg holding adds one more unit of turnover
  per flat-boundary crossing (sell sectors AND buy sleeve = |dw|=2
  total vs 1.0 for literal cash). cash0 pays nothing extra.

Coverage: sleeves with no price at a rebalance date earn the
cash_policy rate for that month (the realistic fallback) and do not
toggle the sleeve weight — so pre-2011-08 SETHD/1DIV flat months are
simply money-market months. A restricted-window composite
(--restrict-from 2011-09-30) gives the apples-to-apples cross-sleeve
comparison once every candidate has data.

Run (on tony-dell):
  python3 research/set_flat_regime_defensive.py \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --ledger ~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv \
      --extdata docs/reports/set-flat-regime-defensive-2026-12-18/inputs \
      --out /tmp/flatreg-out
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

COST = 0.0015


# ------------------------------------------------------------- inputs --

def load_ledger(path):
    led = pd.read_csv(path, parse_dates=["date", "earn_month"])
    return led.sort_values("date").reset_index(drop=True)


def px_ret(px, d, dn):
    """Close-to-close return of series px over (d, dn]; NaN if px has
    no observation at-or-before d."""
    i0 = px.index.searchsorted(d, side="right") - 1
    i1 = px.index.searchsorted(dn, side="right") - 1
    if i0 < 0 or i1 < 0 or i1 <= i0:
        return np.nan
    p0, p1 = px.iloc[i0], px.iloc[i1]
    if not (np.isfinite(p0) and np.isfinite(p1)) or p0 == 0:
        return np.nan
    return float(p1 / p0 - 1)


def load_lab(data, name):
    df = pd.read_csv(data / name, parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    return df[~df.index.duplicated(keep="last")]


def build_candidates(data, ext, led):
    """Return dict name -> np.array of per-row sleeve returns (NaN =
    no coverage) plus cash_policy per-row returns (never NaN)."""
    d = led["date"].values
    dn = led["earn_month"].values

    # --- BOT policy rate: step function, rate at rebalance date d ---
    pol = pd.read_csv(ext / "bot_policy_rate.csv",
                      parse_dates=["date"]).sort_values("date")
    pol_idx = pol["date"].values.astype("datetime64[ns]")
    pol_val = pol["policy_rate_pct"].values / 1200.0  # ann pct -> /mo dec

    def rate_at(ts):
        i = np.searchsorted(pol_idx, np.datetime64(ts), side="right") - 1
        return float(pol_val[i]) if i >= 0 else np.nan

    cash_policy = np.array([rate_at(x) for x in d])

    # --- BOT 3M T-bill: monthly yield, use month BEFORE d's month
    #     (BOT publishes month M ~10th of M+1; at month-end d the latest
    #     published table is the previous month) ---
    tb = pd.read_csv(ext / "bot_tbill_monthly.csv",
                     parse_dates=["month"]).set_index("month") \
        .sort_index()
    tb_yield = (tb["tbill_3m"] / 1200.0)  # ann pct -> /mo decimal

    def tbill_at(ts):
        m = (pd.Timestamp(ts).to_period("M").to_timestamp()
             - pd.DateOffset(months=1))
        if m in tb_yield.index and np.isfinite(tb_yield.loc[m]):
            return float(tb_yield.loc[m])
        return rate_at(ts)  # fallback: policy rate

    cash_tbill = np.array([tbill_at(x) for x in d])

    # --- price-based sleeves ---
    def series_ret(series):
        return np.array([px_ret(series, a, b) for a, b in zip(d, dn)])

    sethd = load_lab(data, "sethd.csv")
    mai = load_lab(data, "mai.csv")
    usdthb = load_lab(data, "usd_thb_extended.csv")
    xau = load_lab(data, "xau_usd_spliced.csv")

    # gold in THB: XAUUSD(USD/oz) * USDTHB(THB/USD)
    fx_for_gold = usdthb.reindex(
        usdthb.index.union(xau.index)).ffill().reindex(xau.index).ffill()
    gold_thb_px = (xau * fx_for_gold).dropna()

    # 1DIV ETF total-return index (daily, dividends added back)
    etf = pd.read_csv(ext / "etf_1div_daily_tr.csv",
                      parse_dates=["date"]).set_index("date").sort_index()
    etf_tri = etf["tri"].astype(float)

    # EFFR daily -> mean over (d, dn] for the USD leg of carry
    effr = load_lab(data, "fred_EFFR.csv") / 1200.0  # ann pct -> /mo dec

    def effr_mean(a, b):
        seg = effr.loc[(effr.index > a) & (effr.index <= b)]
        return float(seg.mean()) if len(seg) else np.nan

    usd_carry = np.empty(len(led))
    for i, (a, b) in enumerate(zip(d, dn)):
        fxr = px_ret(usdthb, a, b)
        ru = effr_mean(a, b)
        if np.isfinite(fxr) and np.isfinite(ru):
            usd_carry[i] = (1 + fxr) * (1 + ru) - 1
        else:
            usd_carry[i] = np.nan

    cands = {
        "cash_policy": cash_policy,
        "cash_tbill3m": cash_tbill,
        "sethd_idx": series_ret(sethd),
        "etf_1div_tr": series_ret(etf_tri),
        "gold_usd": series_ret(xau),
        "gold_thb": series_ret(gold_thb_px),
        "usd_carry": usd_carry,
        "mai_idx": series_ret(mai),
    }
    return cands, cash_policy


# ------------------------------------------------------------- stats --

def perf_stats(r):
    """r: array of monthly decimal returns (already restricted)."""
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n == 0:
        return {"n": 0}
    eq = np.cumprod(1 + r)
    dd = eq / np.maximum.accumulate(eq) - 1
    mean = float(r.mean())
    sd = float(r.std(ddof=1)) if n > 1 else np.nan
    return {
        "n": int(n),
        "mean_mo_pct": round(mean * 100, 3),
        "ann_pct": round(mean * 12 * 100, 2),
        "vol_ann_pct": round(sd * np.sqrt(12) * 100, 2)
        if np.isfinite(sd) else None,
        "sharpe": round(mean / sd * np.sqrt(12), 2)
        if np.isfinite(sd) and sd > 0 else None,
        "hit": round(float((r > 0).mean()), 3),
        "maxdd_pct": round(float(dd.min()) * 100, 2),
        "sum_pct": round(float((eq[-1] - 1) * 100), 2),
    }


def flat_mask(led):
    return (led["regime_up"] == 0).values


def eq_stats(eqs, dates, earn_dates):
    """Summary stats for an equity array marked at earn_dates."""
    eqs = np.asarray(eqs, dtype=float)
    dr = pd.Series(eqs).pct_change().dropna().values
    yrs = (pd.Timestamp(np.asarray(earn_dates, dtype="datetime64[ns]")[-1])
           - pd.Timestamp(np.asarray(dates, dtype="datetime64[ns]")[0])
           ).days / 365.25
    dd = eqs / np.maximum.accumulate(eqs) - 1
    mean = float(dr.mean()) if len(dr) else np.nan
    sd = float(dr.std(ddof=1)) if len(dr) > 1 else np.nan
    return {
        "total_ret_pct": round((eqs[-1] - 1) * 100, 2),
        "cagr_pct": round((eqs[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe": round(mean / sd * np.sqrt(12), 2)
        if np.isfinite(sd) and sd > 0 else None,
        "maxdd_pct": round(float(dd.min()) * 100, 2),
        "calmar": round(
            ((eqs[-1] ** (1 / yrs) - 1) * 100)
            / abs(float(dd.min()) * 100), 2)
        if yrs and dd.min() < 0 else None,
        "n_months": int(len(eqs)),
    }


def composite(led, sleeve_ret, cash_policy, cost=COST):
    """Gated book + sleeve during flat months.

    sleeve_ret: per-row array; NaN -> earn cash_policy, sleeve off.
    Returns (eq_array, stats_dict)."""
    eq = 1.0
    prev_w = 0.0
    eqs = []
    for i, row in enumerate(led.itertuples()):
        inv = int(row.invested)
        sret = sleeve_ret[i]
        if np.isfinite(sret):
            gross = sret if not inv else float(row.port_ret_mo)
            tgt = 0.0 if inv else 1.0
        else:
            gross = cash_policy[i] if not inv else float(row.port_ret_mo)
            tgt = 0.0
        to = float(row.turnover) + abs(tgt - prev_w)
        eq *= 1 - cost * to
        eq *= 1 + gross
        eqs.append(eq)
        prev_w = tgt
    eqs = np.array(eqs)
    stats = eq_stats(eqs, led["date"], led["earn_month"])
    return eqs, stats


def baseline_check(led):
    """Rebuild the ledger equity with zero flat-leg return — must match
    led['eq'] (the live ledger) to rounding."""
    eq = 1.0
    out = []
    for row in led.itertuples():
        eq *= 1 - COST * float(row.turnover)
        eq *= 1 + (float(row.port_ret_mo) if row.invested else 0.0)
        out.append(eq)
    return np.array(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data",
                    default=str(Path(__file__).resolve().parent.parent
                                / "data"))
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--extdata", required=True,
                    help="dir with bot_policy_rate.csv, "
                         "bot_tbill_monthly.csv, etf_1div_daily_tr.csv")
    ap.add_argument("--restrict-from", default=None,
                    help="optional ISO date: restrict composite window "
                         "to ledger rows with date >= this (used for "
                         "the post-2011-08 coverage-fair comparison)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    data = Path(a.data)
    ext = Path(a.extdata)
    led = load_ledger(a.ledger)

    # baseline verification against the live ledger
    b_eq = baseline_check(led)
    ledger_eq = led["eq"].astype(float).values
    baseline_max_abs_diff = float(np.max(np.abs(b_eq - ledger_eq)))

    cands, cash_policy = build_candidates(data, ext, led)
    fm = flat_mask(led)

    # ---- per-sleeve flat-month stats ----
    sleeve_stats = {}
    for name, r in cands.items():
        covered = np.isfinite(r)
        flat_cov = fm & covered
        sleeve_stats[name] = {
            "coverage": {
                "first_row_with_data": str(
                    led.loc[covered, "date"].min().date())
                if covered.any() else None,
                "n_rows_covered": int(covered.sum()),
                "n_flat_covered": int(flat_cov.sum()),
                "n_flat_total": int(fm.sum()),
            },
            "flat_months": perf_stats(r[flat_cov]),
            "all_months": perf_stats(r),
        }
    # literal cash reference inside flat months
    sleeve_stats["cash0"] = {
        "coverage": {"n_flat_covered": int(fm.sum())},
        "flat_months": perf_stats(np.zeros(int(fm.sum()))),
        "all_months": perf_stats(np.zeros(len(led))),
    }

    # ---- composites ----
    # cash0 baseline = the ledger itself (flat leg earns literal 0,
    # ledger turnover convention). Verified against led['eq'] above.
    composites = {
        "cash0 (ledger baseline)": eq_stats(
            ledger_eq, led["date"], led["earn_month"])}
    # free-money-market variant: flat leg earns policy rate with NO
    # extra switch cost (upper bound for the cash sleeves)
    _, st_free_mm = composite(
        led, np.full(len(led), np.nan), cash_policy)
    composites["cash_policy_free (no switch cost)"] = st_free_mm
    for name, r in cands.items():
        _, st = composite(led, r, cash_policy)
        composites[f"gated+{name}"] = st

    # restricted window (coverage-fair): ledger rows date >= restrict
    restrict = {}
    if a.restrict_from:
        sub = led[led["date"] >= pd.Timestamp(a.restrict_from)] \
            .reset_index(drop=True)
        # rebuild sleeve arrays on the restricted rows
        cands_sub = {}
        d2 = sub["date"].values
        dn2 = sub["earn_month"].values
        # reuse build via full-array indexing: find positions
        pos = led.index[led["date"] >= pd.Timestamp(a.restrict_from)]
        pos = np.array(pos)
        for name, r in cands.items():
            cands_sub[name] = r[pos]
        cp_sub = cash_policy[pos]
        sub_eq0 = baseline_check(sub)
        restrict["cash0"] = eq_stats(
            sub_eq0, sub["date"], sub["earn_month"])
        for name, r in cands_sub.items():
            _, st = composite(sub, r, cp_sub)
            restrict[f"gated+{name}"] = st
        restrict["_meta"] = {
            "from": a.restrict_from,
            "n_rows": int(len(sub)),
            "n_flat": int((sub["regime_up"] == 0).sum()),
        }

    out = {
        "meta": {
            "generated": str(pd.Timestamp.now()),
            "ledger": str(a.ledger),
            "cost": COST,
            "window": [str(led["date"].iloc[0].date()),
                       str(led["earn_month"].iloc[-1].date())],
            "n_rows": int(len(led)),
            "n_flat": int(fm.sum()),
            "baseline_rebuild_max_abs_diff": baseline_max_abs_diff,
            "method": __doc__.split("\n\n")[1] if __doc__ else "",
        },
        "sleeve_stats": sleeve_stats,
        "composites": composites,
        "composites_restricted": restrict,
    }

    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    with open(outdir / "set-flat-regime-defensive.json", "w") as f:
        json.dump(out, f, indent=2)

    # flat-month sleeve returns detail for audit
    detail = pd.DataFrame({
        "date": led["date"].dt.strftime("%Y-%m-%d"),
        "earn_month": led["earn_month"].dt.strftime("%Y-%m-%d"),
        "regime_up": led["regime_up"],
        "invested": led["invested"],
        "port_ret_mo": led["port_ret_mo"],
        **{f"sleeve_{k}": v for k, v in cands.items()},
        "sleeve_cash_policy": cash_policy,
    })
    detail.to_csv(outdir / "flat-regime-sleeve-returns.csv", index=False)

    print(json.dumps({
        "baseline_diff": baseline_max_abs_diff,
        "flat_months": int(fm.sum()),
        "composites": composites,
    }, indent=2))


if __name__ == "__main__":
    main()
