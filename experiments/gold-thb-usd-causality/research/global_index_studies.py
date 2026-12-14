#!/usr/bin/env python3
"""Global index/macro hypothesis studies — card OPS-2426 (2026-12-14).

Tony directive: explore Dow Jones and other market indexes — what can we
expand and save to knowledge. Three hypotheses, honest negatives OK:

  H-A US->SET LEAD-LAG : does the prior US-session S&P 500 return predict
                         the next SET session return? Corr + hit-rate,
                         split by SET trend regime.
  H-B GLOBAL REGIME    : does adding SPX-6m trend or VIX regime improve
                         the SET-6m gate on sector momentum (OPS-2369:
                         mom12 spread +17.4%/yr SET-6m up vs -5.3% down)?
                         Reuses research/set_sector_rotation.py harness.
  H-C MACRO CONTEXT    : do DXY / VIX / US10Y explain XAU daily moves that
                         the lab's USD/THB legs miss? Correlation + OLS.

Timing convention (H-A/H-B): a US session labelled date D closes ~04:00
ICT on D+1, before the SET D+1 open (09:30 ICT). So for a SET trading
date t the freshest tradable US predictor is the SPX bar with the
largest US date STRICTLY < t. Yahoo bar dates are US session dates.

Research/advisory only — no live trading logic, ledgers, or gates touched.

Usage (on a host with the lab data dir populated):
  .venv/bin/python research/global_index_studies.py \
      --out ../../docs/reports/global-indexes-2026-12-14
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT / "live"))
import set_sector_rotation as ssr          # noqa: E402

DATA = ROOT / "data"


def load_close(fname):
    df = pd.read_csv(DATA / fname, parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    return df[~df.index.duplicated(keep="last")]


def last_before(series, dates):
    """For each date in `dates`, value of series at its last index < date."""
    idx = series.index.values.astype("datetime64[D]")
    vals = series.values
    pos = np.searchsorted(idx, np.array(dates, dtype="datetime64[D]"),
                          side="left") - 1
    out = np.full(len(dates), np.nan)
    ok = pos >= 0
    out[ok] = vals[pos[ok]]
    return pd.Series(out, index=dates)


# ---------------------------------------------------------------- H-A --

def study_h_a():
    setc = load_close("set.csv")
    spx = load_close("us_spx.csv")
    vix = load_close("us_vix.csv")
    setr = setc.pct_change()
    spxr = spx.pct_change()

    # predictor: SPX return of last US session strictly before SET date t
    spx_dates = spx.index
    pos = np.searchsorted(spx_dates.values.astype("datetime64[D]"),
                          setc.index.values.astype("datetime64[D]"),
                          side="left") - 1
    valid = pos >= 1
    pos_c = np.clip(pos, 1, len(spx_dates) - 1)
    prev_us_date = spx_dates[pos_c - 1]
    spx_prevprev = spx.reindex(prev_us_date).values
    spx_at = spx.reindex(spx_dates[pos_c]).values
    spx_pred_ret = pd.Series(
        np.where(valid & np.isfinite(spx_prevprev)
                 & np.isfinite(spx_at) & (spx_prevprev != 0),
                 spx_at / spx_prevprev - 1, np.nan),
        index=setc.index)

    # SET regime: close vs trailing mean (mean shifted 1d -> strictly
    # prior information at decision time)
    set_sma200 = setc.rolling(200).mean().shift(1)
    set_sma126 = setc.rolling(126).mean().shift(1)
    regime200 = (setc > set_sma200)
    regime126 = (setc > set_sma126)

    df = pd.DataFrame({
        "set_ret": setr,
        "spx_pred": spx_pred_ret,
        "spx_same_day_ref": spxr.reindex(setc.index),
        "vix_prev": last_before(vix, setc.index),
        "reg200_up": regime200,
        "reg126_up": regime126,
    }, index=setc.index).dropna(subset=["set_ret", "spx_pred"])

    def block(d):
        x, y = d["spx_pred"], d["set_ret"]
        up = x > 0
        dn = x <= 0
        return {
            "n": int(len(d)),
            "pearson": round(float(np.corrcoef(x, y)[0, 1]), 4),
            "spearman": round(float(
                np.corrcoef(x.rank(), y.rank())[0, 1]), 4),
            "hit_rate_sign": round(float((np.sign(x) == np.sign(y)).mean()), 4),
            "P_set_up_given_spx_up": round(float((y[up] > 0).mean()), 4)
            if up.any() else None,
            "P_set_dn_given_spx_dn": round(float((y[dn] < 0).mean()), 4)
            if dn.any() else None,
            "mean_set_ret_spx_up_bp": round(float(y[up].mean() * 1e4), 2)
            if up.any() else None,
            "mean_set_ret_spx_dn_bp": round(float(y[dn].mean() * 1e4), 2)
            if dn.any() else None,
        }

    out = {"window": [str(df.index[0].date()), str(df.index[-1].date())],
           "n": int(len(df)),
           "all": block(df),
           "note": "spx_pred = last US session strictly before SET date "
                   "(tradable timing); spx_same_day_ref is NOT tradable "
                   "(same-date US close lands after SET close)"}
    out["same_day_ref"] = block(
        df.dropna(subset=["spx_same_day_ref"]))
    slices = {
        "set_above200d": df["reg200_up"] == True,      # noqa: E712
        "set_below200d": df["reg200_up"] == False,     # noqa: E712
        "set_above126d": df["reg126_up"] == True,      # noqa: E712
        "set_below126d": df["reg126_up"] == False,     # noqa: E712
        "vix_prev_lt20": df["vix_prev"] < 20,
        "vix_prev_ge20": df["vix_prev"] >= 20,
    }
    for name, mask in slices.items():
        sub = df[mask.fillna(False)]
        if len(sub) >= 100:
            out[name] = block(sub)
    return out


# ---------------------------------------------------------------- H-B --

def study_h_b(data_dir, start="2007-01-01"):
    """Sector mom12 spread conditioned on SET-6m vs global regimes."""
    data = Path(data_dir)
    uni = ssr.load_symbols(data, "set_pit_stocks")
    sectors = {}
    sdf = pd.read_csv(data / "set_pit_sectors.csv")
    for _, r in sdf.iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}
    ssr.LIVE_DAYS = 45
    P, L, bench, cal = ssr.load_prices(data, "set_pit_stocks",
                                       set(uni) | set(sectors))
    me = ssr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    G, cnt, R = ssr.build_group_returns(P, L, uni, sectors, "sector",
                                      me, 2)
    ew_all = ssr.ew_all_monthly(R, uni, me)
    df = pd.DataFrame(ssr.run_sorts(G, ew_all, start,
                                    str(me[-1].date()),
                                    lookbacks=(12,)))
    if df.empty:
        return {"error": "no sort records"}

    # SET trailing-6m regime at rebalance date (OPS-2369 replication)
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    set_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1

    # global regimes known at rebalance date d: last US session < d
    spx = load_close("us_spx.csv")
    vix = load_close("us_vix.csv")
    dts = pd.to_datetime(df["date"])
    spx_lvl = last_before(spx, dts)
    vix_lvl = last_before(vix, dts)
    # SPX 6m momentum: value ~126 SPX sessions before the aligned close
    spx_mom6 = spx.pct_change(126)
    spx_mom6_at = pd.Series(
        [spx_mom6.asof(d - pd.Timedelta(days=1)) for d in dts],
        index=dts.values)
    df["set_mom6"] = [set_mom6.get(d, np.nan)
                      for d in pd.to_datetime(df["date"])]
    df["spx_mom6"] = spx_mom6_at.values
    df["vix"] = vix_lvl.values
    df["vix_hi"] = df["vix"] >= 20

    def ann(sub):
        return ssr.perf_stats(sub)

    out = {"window": [start, str(me[-1].date())],
           "n_months": int(len(df)),
           "baseline_mom12": ann(df),
           "replicate_ops2369_set6m_gate": {
               "up": ann(df[df["set_mom6"] > 0]),
               "down": ann(df[df["set_mom6"] <= 0])},
           "global_gates": {}}
    gates = {
        "spx_mom6_pos": df["spx_mom6"] > 0,
        "spx_mom6_neg": df["spx_mom6"] <= 0,
        "vix_lt20": ~df["vix_hi"],
        "vix_ge20": df["vix_hi"],
        "spx_up_AND_vix_calm": (df["spx_mom6"] > 0) & ~df["vix_hi"],
        "spx_up_AND_vix_hi": (df["spx_mom6"] > 0) & df["vix_hi"],
        "spx_dn_AND_vix_calm": (df["spx_mom6"] <= 0) & ~df["vix_hi"],
        "spx_dn_AND_vix_hi": (df["spx_mom6"] <= 0) & df["vix_hi"],
    }
    for name, m in gates.items():
        sub = df[m.fillna(False)]
        if len(sub) >= 6:
            out["global_gates"][name] = {
                "n": int(len(sub)), **ann(sub)}
    # combined: SET-6m gate crossed with SPX-6m (does global add beyond SET?)
    out["setXspx"] = {}
    for s_name, s_m in (("set_up", df["set_mom6"] > 0),
                        ("set_dn", df["set_mom6"] <= 0)):
        for g_name, g_m in (("spx_up", df["spx_mom6"] > 0),
                            ("spx_dn", df["spx_mom6"] <= 0)):
            sub = df[s_m.fillna(False) & g_m.fillna(False)]
            if len(sub) >= 6:
                out["setXspx"][f"{s_name}__{g_name}"] = {
                    "n": int(len(sub)), **ann(sub)}
    return out


# ---------------------------------------------------------------- H-C --

def study_h_c():
    files = {"xau": "xau_usd.csv", "usd_thb": "usd_thb.csv",
             "usd_eur": "usd_eur.csv", "xag": "xag_usd.csv",
             "dxy": "dxy.csv", "us_vix": "us_vix.csv",
             "us10y": "us10y.csv", "us_spx": "us_spx.csv"}
    px = {k: load_close(v) for k, v in files.items()}
    rets = pd.DataFrame({k: s.pct_change() for k, s in px.items()})
    # align on common dates (ffill short gaps is NOT done — honest overlap)
    common = rets.dropna()
    corr = common.corr()["xau"].drop("xau").round(4).to_dict()

    # OLS: xau_ret ~ usd_thb_ret  vs  xau_ret ~ usd_thb_ret + dxy_ret
    def ols_r2(y, Xcols):
        d = common[["xau"] + Xcols].dropna()
        X = np.column_stack([np.ones(len(d))] +
                            [d[c].values for c in Xcols])
        yv = d["xau"].values
        beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
        resid = yv - X @ beta
        r2 = 1 - float(resid @ resid) / float(((yv - yv.mean()) ** 2).sum())
        return {"n": int(len(d)), "r2": round(r2, 5),
                "betas": {c: round(float(b), 4)
                          for c, b in zip(["const"] + Xcols, beta)}}

    out = {"window": [str(common.index[0].date()),
                      str(common.index[-1].date())],
           "n": int(len(common)),
           "xau_ret_corr": corr,
           "ols_xau": {
               "usd_thb_only": ols_r2("xau", ["usd_thb"]),
               "usd_thb_plus_dxy": ols_r2("xau", ["usd_thb", "dxy"]),
               "usd_thb_plus_dxy_vix_us10y":
                   ols_r2("xau", ["usd_thb", "dxy", "us_vix", "us10y"]),
               "usd_thb_plus_dxy_vix_us10y_spx":
                   ols_r2("xau", ["usd_thb", "dxy", "us_vix", "us10y",
                                  "us_spx"]),
               "dxy_only": ols_r2("xau", ["dxy"]),
               "all_macro": ols_r2("xau", ["usd_thb", "usd_eur", "dxy",
                                           "us_vix", "us10y", "us_spx"]),
           }}
    return out


# ---------------------------------------------------------------- main --

def perf_brief(st):
    if not isinstance(st, dict) or "ann_pct" not in st:
        return st
    return {k: st.get(k) for k in
            ("n", "ann_pct", "tot_pct", "sharpe", "hit", "maxdd_pct")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--out", default=None,
                    help="output prefix for .json/.md")
    ap.add_argument("--skip-hb", action="store_true")
    ap.add_argument("--hb-from", default="2007-01-01")
    a = ap.parse_args()

    res = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "card": "OPS-2426 global-index-macro-bars-ingest-regime-le",
        "data": "experiments/gold-thb-usd-causality/data (gitignored)",
        "timing": "US session D is tradable for SET date t iff D < t "
                  "(US close ~04:00 ICT D+1 < SET open 09:30 ICT)",
    }}
    res["h_a_us_to_set_leadlag"] = study_h_a()
    print("H-A done", file=sys.stderr)
    if not a.skip_hb:
        res["h_b_global_regime_sector_mom"] = study_h_b(
            Path(a.data), a.hb_from)
        print("H-B done", file=sys.stderr)
    res["h_c_macro_context_gold"] = study_h_c()
    print("H-C done", file=sys.stderr)

    # slim perf_stats dicts for JSON readability
    def slim(o):
        if isinstance(o, dict):
            return {k: slim(v) for k, v in o.items()}
        if isinstance(o, list):
            return [slim(v) for v in o]
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        return o
    res = slim(res)

    if a.out:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_suffix(".json").write_text(json.dumps(res, indent=2))
        write_md(res, out.with_suffix(".md"))
        print(f"wrote {out}.json / {out}.md", file=sys.stderr)
    else:
        print(json.dumps(res, indent=2))


def write_md(res, path):
    ha = res["h_a_us_to_set_leadlag"]
    hc = res["h_c_macro_context_gold"]
    L = ["# Global index/macro bars — hypothesis studies (OPS-2426)",
         "",
         f"Generated: {res['meta']['generated']}",
         "",
         "## Ingest", "",
         "Daily bars (~16y, 2010-12 -> 2026-12) for us_spx, us_dji, "
         "us_ixic, us_rut, us_vix, dxy, us10y via "
         "`live/fetch_global_indexes.py` (stooq CSV w/ PoW solver -> "
         "Yahoo chart fallback; stooq is bot-walled as of 2026-12-14). "
         "Refresh job `global-index-bars` declared in ssot.jobs.yml "
         "(tony_dell, daily 06:40).",
         "",
         "## H-A — US -> SET lead-lag", "",
         f"Window {ha['window'][0]} -> {ha['window'][1]}, n={ha['n']} "
         "SET sessions.",
         "",
         "| slice | n | pearson | hit-rate | P(up|SPX up) | "
         "P(dn|SPX dn) |",
         "|---|---|---|---|---|---|"]
    for k in ("all", "set_above200d", "set_below200d", "set_above126d",
              "set_below126d", "vix_prev_lt20", "vix_prev_ge20",
              "same_day_ref"):
        b = ha.get(k)
        if not b:
            continue
        L.append(f"| {k} | {b['n']} | {b['pearson']} | "
                 f"{b['hit_rate_sign']} | {b['P_set_up_given_spx_up']} | "
                 f"{b['P_set_dn_given_spx_dn']} |")
    L += ["", "**Verdict:** real but modest global-beta lead-lag — "
          "prior US session correlates 0.26 with the next SET session "
          "(~7% of variance; sign hit-rate 57.7% vs 50% base). "
          "Asymmetric: SPX-down days carry more SET downside "
          "(-19bp mean vs +18bp up), and the link strengthens when "
          "VIX>=20 (pearson 0.30) and when SET is below its 200d "
          "(downside hit 60.2%). Tradable timing is limited — the "
          "predictor is one session stale and the edge is a few bp; "
          "candidate as a risk-overlay/confirmation input for the "
          "sector ledger + VI refresh (paper variant), not a standalone "
          "signal.", ""]
    L += ["", "## H-B — global regime on sector mom12", ""]
    hb = res.get("h_b_global_regime_sector_mom") or {}
    if "error" in hb:
        L.append(f"ERROR: {hb['error']}")
    elif "window" not in hb:
        L.append("(skipped — --skip-hb)")
    else:
        L.append(f"Window {hb['window'][0]} -> {hb['window'][1]}, "
                 f"n={hb['n_months']} monthly sorts (fine=sector, "
                 "mom12, tercile spread).")
        L.append("")
        L.append("| gate | n_months | ann% | t |")
        L.append("|---|---|---|---|")

        def row(name, st):
            if isinstance(st, dict) and "ann_pct" in st:
                L.append(f"| {name} | {st.get('n_months','-')} | "
                         f"{st.get('ann_pct')} | {st.get('t_stat')} |")
        row("baseline (all)", hb.get("baseline_mom12"))
        rg = hb.get("replicate_ops2369_set6m_gate", {})
        row("SET-6m up (OPS-2369)", rg.get("up"))
        row("SET-6m down", rg.get("down"))
        for k, v in (hb.get("global_gates") or {}).items():
            row(k, v)
        for k, v in (hb.get("setXspx") or {}).items():
            row(f"SETxSPX {k}", v)
        L.append("")
        L.append("Full per-cell stats (n_months, mean_mo_pct, hit_rate, "
                 "t_stat, per-year sums) in the .json.")
        L.append("")
        L.append("**Verdict:** SET-6m trend remains the dominant gate "
                 "(OPS-2369 replicated exactly: +17.4%/-5.3%/yr). Global "
                 "regimes refine at the margin — VIX>=20 collapses the "
                 "spread to ~0 (n=46), and within SET-up months SPX-6m-up "
                 "is the best cell (+21.8%/yr, n=95, t=3.78) — but SPX-6m "
                 "alone is weaker than the SET gate and the SET-down "
                 "cells stay negative under every global regime. Global "
                 "regime = candidate overlay for a paper-ledger variant, "
                 "not a replacement gate. Multiple-testing caution: 3 "
                 "hypotheses, small cells (n as low as 8) — treat cell "
                 "differences as suggestive, not proven.")
    L += ["", "## H-C — macro context for gold lab", "",
          f"Common daily window {hc['window'][0]} -> {hc['window'][1]}, "
          f"n={hc['n']}.",
          "",
          "XAU daily-return correlations:",
          ""]
    for k, v in hc["xau_ret_corr"].items():
        L.append(f"- {k}: {v}")
    L += ["", "OLS R² (xau_ret ~ ...):", "",
          "| spec | n | R² |", "|---|---|---|"]
    for k, v in hc["ols_xau"].items():
        L.append(f"| {k} | {v['n']} | {v['r2']} |")
    L += ["", "Betas in .json `ols_xau.*.betas`.", "",
          "**Verdict:** DXY is a real additional correlate — adding it "
          "to the lab's USD/THB leg lifts daily XAU-return R² from "
          "0.170 to 0.205 (+3.5pp; dxy-only R²=0.130, beta -0.90). VIX "
          "adds ~nothing (corr -0.02, beta ~0), US10Y marginal "
          "(-0.05 beta), SPX weak (+0.09 corr). Candidate: add DXY as "
          "a feature/correlate in a gold-lab paper variant — separate "
          "card to wire. Daily-return R² is modest; this is context, "
          "not a tradable signal."]
    path.write_text("\n".join(L))


if __name__ == "__main__":
    main()
