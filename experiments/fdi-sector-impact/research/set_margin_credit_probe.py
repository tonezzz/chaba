#!/usr/bin/env python3
"""Quick signal probe for SET margin/credit data (card
lab-set-margin-credit-probe).

Inputs (data/, gitignored):
  set_index_daily.csv             SET index daily bars (date,close,...)
  set_margin_credit_monthly.csv   Table-1 margin loan/collateral, 2025-05+
  set_margin_pledged_monthly.csv  pledged-share aggregates, 2008-11+

Outputs (data/):
  set_margin_credit_probe.csv     credit rows + features + fwd returns
  set_margin_pledged_probe.csv    pledged rows + features + fwd returns

Method: monthly feature at month-end -> SET close-to-close return over the
next 20 trading days. Two alignments:
  opt = first trading day after month-end (optimistic)
  pub = first trading day after the 15th of the following month
        (publication-honest proxy for monthly file posting)
Reports Pearson/Spearman correlations and sign-agreement for leverage-up
vs forward-return-down interpretation. n is small for credit (18 obs);
treat as probe, not study.
"""
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
DATA = os.path.join(EXP, "data")


def fwd_ret(px, start_after, n=20):
    fut = px[px.index > start_after]
    if len(fut) < n:
        return np.nan
    d0, d1 = fut.index[0], fut.index[n - 1]
    return float(fut.loc[d1] / fut.loc[d0] - 1)


def add_returns(df, px):
    df = df.copy()
    df["month_end"] = pd.PeriodIndex(df["month"], freq="M").to_timestamp(
        how="end").normalize()
    opt, pub = [], []
    for me in df["month_end"]:
        opt.append(fwd_ret(px, me))
        p = pd.Period(me, freq="M") + 1
        pub.append(fwd_ret(px, pd.Timestamp(p.year, p.month, 15)))
    df["fwd20_opt"] = opt
    df["fwd20_pub"] = pub
    return df


def corr_table(df, feats):
    rows = []
    for f in feats:
        for y in ("fwd20_opt", "fwd20_pub"):
            d = df[[f, y]].dropna()
            if len(d) < 5:
                continue
            rows.append({
                "feature": f, "y": y, "n": len(d),
                "pearson": round(d[f].corr(d[y]), 3),
                "spearman": round(d[f].rank().corr(d[y].rank()), 3),
                "sign_rate_pos": round((np.sign(d[f]) * np.sign(d[y]) > 0).mean(), 3),
                "mean_fwd": round(d[y].mean(), 4),
            })
    return pd.DataFrame(rows)


def main():
    px = pd.read_csv(os.path.join(DATA, "set_index_daily.csv"),
                     parse_dates=["date"]).set_index("date")["close"].astype(float).sort_index()

    credit = pd.read_csv(os.path.join(DATA, "set_margin_credit_monthly.csv"),
                         dtype={"month": str}).sort_values("month").reset_index(drop=True)
    credit["loan_mom"] = credit["margin_loan_mb"].pct_change()
    credit["loan_mom3"] = credit["margin_loan_mb"].pct_change(3)
    credit["loan_z12"] = ((credit["margin_loan_mb"] - credit["margin_loan_mb"]
                           .rolling(12, min_periods=6).mean())
                          / credit["margin_loan_mb"].rolling(12, min_periods=6).std(ddof=1))
    credit["collateral_mb"] = credit.get("collateral_mb")
    credit["coll_ratio_mom"] = credit["collateral_to_loan"].pct_change()
    credit["coll_ratio_z12"] = ((credit["collateral_to_loan"] - credit["collateral_to_loan"]
                                 .rolling(12, min_periods=6).mean())
                                / credit["collateral_to_loan"].rolling(12, min_periods=6).std(ddof=1))
    credit = add_returns(credit, px)
    credit.to_csv(os.path.join(DATA, "set_margin_credit_probe.csv"), index=False)

    pledged = pd.read_csv(os.path.join(DATA, "set_margin_pledged_monthly.csv"),
                          dtype={"month": str}).sort_values("month").reset_index(drop=True)
    pledged["pct_mom"] = pledged["pledged_pct_paidup_wavg"].pct_change()
    pledged["pct_mom3"] = pledged["pledged_pct_paidup_wavg"].pct_change(3)
    pledged["pct_z24"] = ((pledged["pledged_pct_paidup_wavg"] - pledged["pledged_pct_paidup_wavg"]
                           .rolling(24, min_periods=12).mean())
                          / pledged["pledged_pct_paidup_wavg"].rolling(24, min_periods=12).std(ddof=1))
    pledged["top50_mom"] = pledged["top50_pledged_shares"].pct_change()
    pledged["shares_mom"] = pledged["pledged_shares_total"].pct_change()
    pledged = add_returns(pledged, px)
    pledged.to_csv(os.path.join(DATA, "set_margin_pledged_probe.csv"), index=False)

    print("CREDIT (Table 1 margin loan, 2025-05..2026-10)")
    print(corr_table(credit, ["margin_loan_mb", "loan_mom", "loan_z12",
                              "loan_mom3", "collateral_mb", "collateral_to_loan",
                              "coll_ratio_mom", "coll_ratio_z12"]).to_string(index=False))
    print("\nPLEDGED all months (2008-11..2026-10)")
    print(corr_table(pledged, ["pledged_pct_paidup_wavg", "pct_mom", "pct_z24",
                               "pct_mom3", "top50_pledged_shares", "top50_mom",
                               "pledged_shares_total", "shares_mom"]).to_string(index=False))
    pl = pledged[pledged["universe"] == "all"]
    print("\nPLEDGED all-universe era (2019-06+)")
    print(corr_table(pl, ["pledged_pct_paidup_wavg", "pct_mom", "pct_z24",
                          "pct_mom3", "top50_mom", "shares_mom"]).to_string(index=False))


if __name__ == "__main__":
    main()
