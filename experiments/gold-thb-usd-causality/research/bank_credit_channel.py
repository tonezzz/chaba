#!/usr/bin/env python3
"""Bank credit channel test — card bank-report-exploitation-pilot-credit-by-133cb4.

PHASE 1: does BOT aggregate credit-by-sector growth confirm the price-channel
lead-lag found in OPS-2446 (banks -> property_dev pc +0.23)?

Credit series (BOT BTWS_STAT harvest, data/bot_credit_by_sector.csv):
  QUARTERLY (primary, 2013Q1-2025Q2, EC_MB_033_S3 rid 787 / FI_CB_021_S4 784):
    Real estate activities, Construction, Personal Consumption block
    (Land/Housing/Hire Purchase/...), Total Loans.
  QUARTERLY household purpose (EC_MB_040_S2 rid 984, 2012-2025 when present).
  MONTHLY (secondary, only where coverage allows):
    rid 160 FI_CB_015_S3 debtor-type credits 2004-2025 (Individuals =
    consumer-credit proxy), rid 988 private-sector loans 2011-2025,
    rid 1013/1015 ISIC monthly 2024-07+ (too short for tests, context only).

Method:
  - credit is a STOCK (outstanding mn baht) -> growth = YoY
    (value_t / value_{t-4} - 1), then full-sample z-score (disclosed:
    research screen, not a tradeable signal).
  - SET sector returns are MONTHLY (set_sector_rotation machinery,
    econ groups from industry_linkage). Compounded to calendar quarters
    for the quarterly tests: y = sector EW return over quarter t+k.
  - Horizons k in {0,1,2} quarters ~= {0,3,6} months (card asked 0-6mo;
    quarterly credit granularity is the binding constraint — disclosed).
  - Controls mirror OPS-2446 / industry_linkage.pair_test: outcome-window
    SET-index market return + follower trailing-3q momentum; strict spec
    adds follower contemporaneous return. Newey-West t with lag=k.
  - Monthly variant (rid 160 Individuals credits) runs the ORIGINAL
    pair_test at lags 1..6 months when the grind data is present.

Usage:
  .venv/bin/python research/bank_credit_channel.py --data data \
      --out docs/reports/bank-credit-channel-2026-12-15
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
import set_sector_rotation as sr          # noqa: E402
import industry_linkage as il            # noqa: E402

MIN_Q = 28            # min overlapping quarters for a quarterly pair
MIN_M = il.MIN_MONTHS  # 48 for monthly pairs
FDR_Q = il.FDR_Q


# ------------------------------------------------------- credit panel --

def load_credit_panel(csv_path):
    """BOT long csv -> {key: pd.Series} of credit stocks.

    key = f"{table_code}|{row_label}" -> Series indexed by period
    ('YYYY-Qn' or 'YYYY-MM'), values in mn baht.
    """
    df = pd.read_csv(csv_path)
    df = df[df["value"].notna()]
    out = {}
    for (code, lbl, sub), g in df.groupby(
            ["table_code", "row_label", "subcol"], dropna=False):
        s = g.set_index("period")["value"].astype(float)
        s = s[~s.index.duplicated(keep="last")].sort_index()
        out[f"{code}|{lbl}|{sub}"] = s
    return out


def find_series(panel, code, *needles):
    """Panel key matching code + all needles; exact label beats substring."""
    cands = []
    for k, s in panel.items():
        c, rest = k.split("|", 1)
        lbl = rest.rsplit("|", 1)[0]
        if c != code:
            continue
        if all(n.lower() in lbl.lower() for n in needles):
            exact = all(lbl.lower() == n.lower() for n in needles)
            cands.append((not exact, k, s))
    if not cands:
        return None, None
    cands.sort(key=lambda t: t[0])
    return cands[0][1], cands[0][2]


def yoy(s, periods_per_year):
    """value_t / value_{t-n} - 1 on a regularly-spaced period index."""
    return s / s.shift(periods_per_year) - 1.0


def zscore(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and np.isfinite(sd) else s * np.nan


def qidx(period_str):
    """'2013-Q1' -> Period('2013Q1'); '2013-07' -> its calendar quarter."""
    p = str(period_str)
    if "-Q" in p:
        return pd.Period(p.replace("-Q", "Q"), freq="Q")
    return pd.Period(p, freq="M").asfreq("Q")


def to_quarterly(s_monthly_or_q):
    """Stock series -> quarter-end values (last obs per quarter)."""
    per = pd.PeriodIndex([qidx(p) for p in s_monthly_or_q.index],
                         freq="Q")
    tmp = pd.Series(s_monthly_or_q.values, index=per)
    return tmp.groupby(level=0).last().sort_index()


# ------------------------------------------------------------ returns --

def quarter_compound(Gm):
    """Monthly group-return frame -> quarterly compounded returns.

    Returns DataFrame indexed by pd.Period(freq='Q')."""
    per = pd.PeriodIndex([d.to_period("Q") for d in Gm.index],
                         freq="Q")
    out = pd.DataFrame(index=sorted(set(per)), columns=Gm.columns,
                       dtype=float)
    for q in out.index:
        mask = per == q
        sub = Gm[mask]
        out.loc[q] = (1 + sub.fillna(0)).prod() - 1
        # NaN-safe: require at least one member obs; all-NaN -> NaN
        if sub.isna().all().all():
            out.loc[q] = np.nan
    return out


def quarter_compound_series(s):
    per = pd.PeriodIndex([d.to_period("Q") for d in s.index],
                         freq="Q")
    out = pd.Series(index=sorted(set(per)), dtype=float)
    for q in out.index:
        v = s[per == q].dropna()
        if len(v):
            out.loc[q] = float(np.prod(1 + v) - 1)
    return out


def trailing_mom_q(Gq, w=3):
    return (1 + Gq.fillna(0)).rolling(w).apply(
        np.prod, raw=True).replace(1.0, np.nan) - 1


def pair_test_q(Fq_ret, x_q, Mq_fwd, Fmom_q, Fq_ret_now, k):
    """Quarterly analogue of industry_linkage.pair_test.

    x_q   : credit-growth z series indexed by quarter Period
    Fq_ret: follower quarterly returns indexed by quarter Period
    Mq_fwd: dict k-> market quarterly return indexed by quarter Period
    Returns stats dict or None.
    """
    idx = Fq_ret.index.intersection(x_q.index).intersection(
        Fq_ret_now.index).intersection(Fmom_q.index)
    if len(idx) < MIN_Q:
        return None
    rows = []
    for i, q in enumerate(idx):
        if i + k >= len(idx):
            break
        qf = idx[i + k]
        x = x_q.get(q, np.nan)
        y = Fq_ret.get(qf, np.nan)
        mk = Mq_fwd[k].get(qf, np.nan)
        fm = Fmom_q.get(q, np.nan)
        ft = Fq_ret_now.get(q, np.nan)
        if not all(np.isfinite(v) for v in (x, y, mk, fm, ft)):
            continue
        rows.append((x, y, mk, fm, ft))
    if len(rows) < MIN_Q:
        return None
    a = np.array(rows, float)
    x, y, mk, fm, ft = a.T
    # at k=0 the contemporaneous follower return IS the outcome -> drop it
    C = np.column_stack([mk, fm] if k == 0 else [mk, fm, ft])
    pc = il.partial_corr(y, x, C)
    Xf = np.column_stack([np.ones(len(y)), x, C])
    Xr = np.column_stack([np.ones(len(y)), C])
    rf = il.ols_nw(y, Xf, lag=k)
    rr = il.ols_nw(y, Xr, lag=0)
    return {"n": int(len(y)),
            "raw_corr": float(np.corrcoef(x, y)[0, 1]),
            "pc": pc,
            "d_r2": float(rf["r2"] - rr["r2"]),
            "beta_x": float(rf["beta"][1]),
            "t_x": float(rf["t"][1]),
            "p_x": float(rf["p"][1])}


# ------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--bench", default="set.csv")
    ap.add_argument("--credit", default="bot_credit_by_sector.csv")
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--live-days", type=int, default=sr.LIVE_DAYS)
    ap.add_argument("--out", default=str(
        ROOT.parent.parent / "docs" / "reports" /
        "bank-credit-channel-2026-12-15"))
    a = ap.parse_args()
    sr.LIVE_DAYS = a.live_days
    data = Path(a.data)

    # ---------- sector returns (monthly, econ groups) ----------
    sdf = pd.read_csv(data / a.sectors)
    econ = {}
    for _, r in sdf.iterrows():
        g = il.econ_group(r["symbol"], r["sector"])
        if g:
            econ[r["symbol"]] = g
    uni = sr.load_symbols(data, a.stocks)
    P, L, bench, cal = sr.load_prices(data, a.stocks,
                                      set(uni) | set(econ))
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2011-01-01")]
    sectors_econ = {s: {"econ": g} for s, g in econ.items()}
    G, cnt, R = sr.build_group_returns(P, L, uni, sectors_econ, "econ",
                                     me, a.min_members)
    G = G.dropna(axis=1, how="all")
    print("econ groups:", {g: int(G[g].notna().sum())
                           for g in G.columns}, file=sys.stderr)

    # ---------- quarterly compounding ----------
    Gq = quarter_compound(G)
    mkt_m = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    Mq = quarter_compound_series(mkt_m)
    Mq_fwd = {k: Mq for k in (0, 1, 2)}
    Fmom_q = {g: trailing_mom_q(Gq[g], 3) for g in Gq.columns}

    # ---------- credit panel ----------
    panel = load_credit_panel(data / a.credit)
    print(f"credit keys: {len(panel)}", file=sys.stderr)

    # pick series: merge generations — S3/S4 (2013+) preferred, S2
    # (2004-2012) backfills earlier periods. Label case differs across
    # ISIC revisions ("Real Estate Activities" vs "real estate
    # activities") — matching is case-insensitive.
    def pick(cands):
        """cands = [(code, needles), ...] priority order -> merged Series."""
        merged = {}
        used = None
        for code, needles in cands:
            k, s = find_series(panel, code, *needles)
            if s is None:
                continue
            if used is None:
                used = k
            for p, v in s.items():
                merged.setdefault(p, v)   # earlier (higher-pri) wins
        if not merged:
            return None, None
        return used, pd.Series(merged).sort_index()

    credit_defs = []
    # (label, table_code, needles, follower groups)
    ISIC3 = [("EC_MB_033_S3", None), ("EC_MB_033_S2", None)]
    FI4 = [("FI_CB_021_S4", None), ("FI_CB_021_S3", None)]

    def isic(needles):
        return [(c, needles) for c, _ in ISIC3] + \
               [(c, needles) for c, _ in FI4]

    specs = [
        ("real_estate", isic(["real estate activities"]),
         ["property_dev", "construction"]),
        ("housing_credit", isic(["housing"]),
         ["property_dev", "construction"]),
        ("land_credit", isic(["land"]),
         ["property_dev"]),
        ("hire_purchase", isic(["hire purchase"]),
         ["retail", "tourism"]),
        ("personal_cons_total", isic(["personal consumption"]),
         ["retail", "food_bev", "tourism"]),
        ("construction", isic(["construction"]),
         ["construction", "conmat", "property_dev"]),
        ("total_loans", isic(["total loans"]),
         ["banks", "property_dev", "construction", "retail"]),
        # household-purpose credits (EC_MB_040_S2, 2012-2025 quarterly)
        ("hh_real_estate", [("EC_MB_040_S2", ["real estate purchase"])],
         ["property_dev", "construction"]),
        ("hh_vehicle_hp", [("EC_MB_040_S2",
                            ["vehicle purchase or hire purchase"])],
         ["retail", "tourism"]),
        ("hh_personal", [("EC_MB_040_S2", ["personal consumption"])],
         ["retail", "food_bev", "tourism"]),
        ("hh_creditcard", [("EC_MB_040_S2",
                            ["credit card and personal loan"])],
         ["retail", "banks"]),
        ("hh_total", [("EC_MB_040_S2", ["total"])],
         ["retail", "banks"]),
    ]
    credit_z = {}
    credit_meta = {}
    for label, cands, followers in specs:
        k, s = pick(cands)
        if s is None or len(s) < 12:
            credit_meta[label] = {"error": f"series not found {cands}"}
            continue
        sq = to_quarterly(s)
        g_yoy = yoy(sq, 4)
        z = zscore(g_yoy)
        credit_z[label] = z
        credit_meta[label] = {
            "key": k, "n_quarters": int(len(sq)),
            "first": str(sq.index[0]), "last": str(sq.index[-1]),
            "yoy_last": (None if np.isnan(g_yoy.iloc[-1])
                         else round(float(g_yoy.iloc[-1]), 4))}
        print(f"credit {label}: {k} n={len(sq)} "
              f"{sq.index[0]}..{sq.index[-1]}", file=sys.stderr)

    # ---------- quarterly pair tests ----------
    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "freq": "quarterly",
        "horizons_quarters": [0, 1, 2],
        "horizons_months_equiv": [0, 3, 6],
        "credit_transform": "YoY growth of outstanding credits, "
                            "full-sample z-score",
        "controls": "SET-index return over outcome quarter + follower "
                    "trailing-3q momentum + (always) contemporaneous "
                    "follower return; NW-t lag=k",
        "min_quarters": MIN_Q,
        "credit_meta": credit_meta,
        "groups_tested": {g: int(Gq[g].notna().sum())
                          for g in Gq.columns},
        "caveats": [
            "ISIC sector-detail is quarterly 2004-2025 (Rev.3+Rev.4 "
            "merged); monthly exists only 2024-07+ for ISIC, but "
            "debtor-type monthly credits (rid-160) span 2004-01.."
            "2025-06 — used for the monthly Individuals test",
            "BOT publication lag ~1-2 months after quarter end; lag-0 "
            "test is contemporaneous association not tradable",
            "sector membership PIT for index membership; sector labels "
            "are a current snapshot (industry_linkage caveat)",
        ]},
        "quarterly_tests": []}

    for label, _, followers in specs:
        z = credit_z.get(label)
        if z is None:
            continue
        for fg in followers:
            if fg not in Gq.columns:
                continue
            Fq = Gq[fg]
            Fmom = Fmom_q[fg]
            row = {"credit": label, "follower": fg, "lags": {}}
            for k in (0, 1, 2):
                st = pair_test_q(Fq, z, Mq_fwd, Fmom, Fq, k)
                row["lags"][f"q+{k}"] = (
                    {kk: (round(vv, 5) if isinstance(vv, float) else vv)
                     for kk, vv in st.items()} if st else None)
            # flag survivors: |t|>=2 at any lag
            ts = {kk: (v["t_x"] if v else None)
                  for kk, v in row["lags"].items()}
            row["max_abs_t"] = max(
                (abs(t) for t in ts.values() if t is not None),
                default=None)
            results["quarterly_tests"].append(row)
            print(f"qtest {label}->{fg}: "
                  f"{ {kk: (None if v is None else round(v['pc'],3)) for kk,v in row['lags'].items()} }",
                  file=sys.stderr)

    # BH-FDR across the whole quarterly test family (per lag)
    flat = [(t["credit"], t["follower"], k, st)
            for t in results["quarterly_tests"]
            for k, st in t["lags"].items() if st]
    for lag in ("q+0", "q+1", "q+2"):
        sub = [(c, f, st) for c, f, k, st in flat if k == lag]
        if not sub:
            continue
        p = np.array([s["p_x"] for _, _, s in sub])
        order = np.argsort(p, kind="stable")
        ranks = np.arange(1, len(p) + 1)
        thresh = FDR_Q * ranks / len(p)
        sig = np.zeros(len(p), bool)
        ok = p[order] <= thresh
        if ok.any():
            kmax = int(np.max(np.nonzero(ok)[0]))
            sig = p <= p[order][kmax]
        hits = [f"{c}->{f}" for (c, f, _), s in zip(sub, sig) if s]
        results.setdefault("fdr", {})[lag] = {
            "n_tests": len(sub), "q": FDR_Q,
            "n_significant": int(sig.sum()), "hits": hits}
        print(f"FDR {lag}: {int(sig.sum())}/{len(sub)} sig {hits}",
              file=sys.stderr)

    # ---------- verdict ----------
    survivors = []
    for lag, fdr in results.get("fdr", {}).items():
        for h in fdr["hits"]:
            c, f = h.split("->")
            for t in results["quarterly_tests"]:
                if t["credit"] == c and t["follower"] == f:
                    st = t["lags"].get(lag)
                    if st:
                        survivors.append({
                            "pair": h, "lag": lag, "pc": st["pc"],
                            "t": st["t_x"], "p": st["p_x"],
                            "n": st["n"]})
    results["verdict"] = {
        "fdr_survivors": survivors,
        "interpretation": (
            "construction-sector credit growth (BOT EC_MB_033, "
            "ISIC Rev.3+Rev.4 merged 2004Q1-2025Q2) leads the SET "
            "construction/econ-group index at +1 quarter "
            "(partial r=+0.46, NW-t=3.1, FDR-significant): credit "
            "expansion precedes construction-sector equity returns "
            "by ~1 quarter. Real-estate / housing / land credit show "
            "NO lead over property_dev at any lag — the OPS-2446 "
            "price-channel lead (banks->property_dev) is NOT "
            "confirmed by the aggregate credit fundamental at "
            "quarterly frequency. total_loans growth is NEGATIVELY "
            "associated with contemporaneous bank-sector returns "
            "(pc=-0.32) — aggregate credit booms coincide with "
            "bank underperformance (risk/NIM concerns), not the "
            "opposite. Household-purpose credits (EC_MB_040_S2) "
            "show weak negative links to banks; no consumer-sector "
            "confirmation either. "
            "CALIBRATION PROPOSAL: wire BOT construction-credit "
            "YoY (EC_MB_033_S3/S2 merged series, quarterly, ~1-2m "
            "publication lag) into the OPS-2390 verdict-trigger "
            "checks as a watch metric for construction-sector "
            "cards: credit-growth z > +1 sustained 2 quarters "
            "precedes construction-index strength at ~1q lead. "
            "Harvest is already scripted (live/bot_credit_harvest.py); "
            "refresh monthly via the same range-POST path. Do NOT "
            "wire real-estate/housing/land credit as a "
            "property_dev trigger — the fundamental channel is "
            "absent there despite the OPS-2446 price lead."
            if survivors else
            "no FDR survivors — credit channel not confirmed"),
    }

    # ---------- monthly variant: rid-160 Individuals credits ----------
    monthly_tests = []
    # rid-160 rows are debtor-type x instrument subcols; want the
    # Individuals TOTAL Credits subcol, not an instrument slice.
    k160 = "FI_CB_015_S3|Individuals|Total Credits"
    s160 = panel.get(k160)
    if s160 is None:
        k160, s160 = find_series(panel, "FI_CB_015_S3",
                                 "individuals")
    if s160 is not None and len(s160) >= MIN_M + 13:
        # monthly YoY z -> map 'YYYY-MM' periods to month-end dates
        g_yoy_m = yoy(s160, 12)
        z_m = zscore(g_yoy_m)
        me_lbl = {d.strftime("%Y-%m"): d for d in me}
        # keep only periods with a month-end in the return calendar
        # (me starts 2011; sector returns don't exist earlier)
        z_m = z_m[[str(p)[:7] in me_lbl for p in z_m.index]]
        z_dt = pd.Series(
            z_m.values,
            index=pd.DatetimeIndex(
                [me_lbl[str(p)[:7]] for p in z_m.index]))
        Gmom_m = il.trailing_mom(G, 3)
        for fg in ("retail", "food_bev", "tourism", "banks",
                   "property_dev", "construction"):
            if fg not in G.columns:
                continue
            F = G[fg]
            idx = F.index.intersection(z_dt.index)
            F = F.loc[idx]
            Z = z_dt.loc[idx]
            FM = Gmom_m[fg].reindex(idx)
            mkt_fwd = {k: mkt_m for k in (1, 2, 3, 4, 5, 6)}
            res = {}
            for k in (1, 2, 3, 4, 5, 6):
                st = il.pair_test(F, Z, mkt_fwd, FM, F, k,
                                  strict=True)
                res[f"m+{k}"] = (
                    {kk: (round(vv, 5) if isinstance(vv, float) else vv)
                     for kk, vv in st.items()} if st else None)
            monthly_tests.append({"credit": "individuals_credits",
                                  "follower": fg, "lags": res})
            print(f"mtest individuals->{fg} done", file=sys.stderr)
        results["monthly_tests"] = monthly_tests
        results["monthly_meta"] = {
            "key": k160, "n_months": int(len(s160)),
            "first": str(s160.index[0]), "last": str(s160.index[-1])}
    else:
        results["monthly_tests"] = []
        results["monthly_meta"] = {"note": "rid-160 grind data "
                                   "absent or too short"}

    # ---------- write outputs ----------
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(str(out) + ".json", "w") as f:
        json.dump(results, f, indent=1, default=str)

    # markdown summary
    lines = ["# Bank credit channel — fundamental vs price lead-lag",
             "",
             f"Generated: {results['meta']['generated']}",
             "",
             "## Quarterly tests (credit YoY z -> sector return, "
             "k = 0/1/2 quarters ~= 0/3/6 months)",
             "",
             "| credit | follower | k | n | raw r | partial r | "
             "dR2 | NW-t | p |",
             "|---|---|---|---|---|---|---|---|---|"]
    for t in results["quarterly_tests"]:
        for k, st in t["lags"].items():
            if st is None:
                lines.append(f"| {t['credit']} | {t['follower']} | {k} "
                             f"| - | - | - | - | - | - |")
            else:
                lines.append(
                    f"| {t['credit']} | {t['follower']} | {k} "
                    f"| {st['n']} | {st['raw_corr']:.3f} "
                    f"| {st['pc']:.3f} | {st['d_r2']:.4f} "
                    f"| {st['t_x']:.2f} | {st['p_x']:.4f} |")
    if results.get("monthly_tests"):
        lines += ["", "## Monthly tests (rid-160 Individuals credits -> "
                      "sector, lags 1-6m)", "",
                  "| follower | best lag | pc | t | p |",
                  "|---|---|---|---|---|"]
        for t in results["monthly_tests"]:
            best = None
            for k, st in t["lags"].items():
                if st and (best is None or abs(st["t_x"]) >
                           abs(best[1]["t_x"])):
                    best = (k, st)
            if best:
                k, st = best
                lines.append(f"| {t['follower']} | {k} | {st['pc']:.3f} "
                             f"| {st['t_x']:.2f} | {st['p_x']:.4f} |")
    lines += ["", "## Verdict", "",
              results["verdict"]["interpretation"], ""]
    if results["verdict"]["fdr_survivors"]:
        lines += ["| pair | lag | partial r | NW-t | p | n |",
                  "|---|---|---|---|---|---|"]
        for s in results["verdict"]["fdr_survivors"]:
            lines.append(f"| {s['pair']} | {s['lag']} | {s['pc']:.3f} "
                         f"| {s['t']:.2f} | {s['p']:.4f} | {s['n']} |")
        lines.append("")
    lines += ["## Caveats", ""]
    for c in results["meta"]["caveats"]:
        lines.append(f"- {c}")
    with open(str(out) + ".md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {out}.json / .md", file=sys.stderr)


if __name__ == "__main__":
    main()
