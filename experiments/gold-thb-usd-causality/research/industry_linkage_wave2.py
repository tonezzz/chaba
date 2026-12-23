#!/usr/bin/env python3
"""Industry-linkage wave-2 — downstream fit-out chain (card
industry-linkage-wave-2-downstream-chain-b6825e, OPS-2459).

Tony directive 2026-12-14: 'what about suppliers and material producing?
electrical/computer/IT for follow up business after construction?'
Extends wave-1 (industry_linkage.py / docs/reports/industry-linkage-
2026-12-14.{md,json}) which tested 24 clusters / 483 pairs and found the
developer->construction arrow DEAD (groups co-move, rho~0.75).

Wave-1 gap: the 24-cluster cut does NOT isolate the downstream
fit-out chain — fit-out/MEP contractors, electrical wholesalers,
computer/IT distributors (COM7-type) and interior materials were folded
into 'construction'/'retail'/'tech_dist'/'conmat' umbrellas.

This script re-cuts the SAME price universe with symbol-level overrides
(WAVE2_GROUP) on top of wave-1's econ_group() mapping, then re-runs the
identical machinery: partial-corr of L_ret[t] vs F_ret[t+k] controlling
outcome-window SET return + follower 3m momentum (+ follower
contemporaneous return in the strict spec), Newey-West t, BH-FDR on the
all-pairs screen, volatility-matched-random discriminating test, and
the same 0.15%/unit cost check.

MEMBERSHIP MODES — run both, reported side by side:
  pit   : wave-1 identical — a symbol counts in its cluster only in
          months it is a PIT SET50/SET100 member (set_constituents_pit.csv).
          The downstream names are mostly small caps that only rarely
          crack SET100, so several new clusters are UNTESTABLE here —
          that absence is itself a finding.
  ever  : sensitivity — a symbol counts whenever it has a live price
          (the price universe IS the ever-SET50/100 member set incl.
          delisted names, so this is 'all historical index members',
          not all SET). Uses every available observation; mild tilt:
          stocks contribute in months they were not index members.
          Needed because strict PIT leaves fitout_mep/electrical_dist/
          interior_mat with ~0 covered months.

New clusters (membership documented in the report):
  fitout_mep      building-services / M&E specialists carved from CONS
                  (EMC = M&E systems + interior fit-out; DEMCO = M&E +
                  electrical engineering contracting)
  electrical_dist electrical products supply chain: KKC (Kulthorn Kirby
                  electrical wholesale), KYE (Kang Yong Electric
                  wire/cable), STANLY (Thai Stanley Electric switchgear,
                  misclassified AUTO in wave-1)
  it_dist         computer/IT distribution & retail carved from
                  ICT/TECH + COMM: COM7, JMART, BIG, RS, FORTH, SYNEX,
                  JTS, LOXLEY, JAS
  interior_mat    interior finishes materials carved from CONMAT:
                  DCC (ceramic tile), TOA (paint/coatings), Q-CON
                  (construction chemicals)
  home_retail     home-improvement retail (post-construction channel):
                  DOHOME, HMPRO, MRDIYT, GLOBAL — bonus cluster beyond
                  the 4 requested, same machinery

Clusters kept from wave-1: banks, property_dev, construction (minus
fitout_mep), conmat (minus interior_mat), plus all other wave-1 groups
for all-pairs context. tech_dist keeps the non-distribution ICT/TECH
remainder (CSL, GST, SAMART, SAMTEL, SKY, TWZ).

Honesty rules identical to wave-1: co-move vs sequence distinction
(contemporaneous corr reported), BH-FDR q=0.10 across the all-pairs
screen, matched-random discriminating test, no cost-viable claims
without net-of-cost evidence, groups/pairs with <48 overlapping months
are untestable and flagged.

Usage:
  .venv/bin/python research/industry_linkage_wave2.py --data data \
      --out docs/reports --prefix industry-linkage-wave2-2026-12-15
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
import industry_linkage as il             # noqa: E402

COST = il.COST
MIN_MONTHS = il.MIN_MONTHS
FDR_Q = il.FDR_Q
N_RAND_DRAWS = il.N_RAND_DRAWS

# ------------------------------------------------- wave-2 re-cluster --
# symbol -> wave-2 group override. Applied AFTER wave-1 econ_group();
# any symbol not listed here keeps its wave-1 group (or stays unmapped).
WAVE2_GROUP = {
    # fit-out / M&E building-services specialists (from CONS)
    "EMC": "fitout_mep",    # M&E systems + interior fit-out contractor
    "DEMCO": "fitout_mep",  # M&E + electrical engineering contracting
    # electrical products supply chain
    "KKC": "electrical_dist",   # Kulthorn Kirby — electrical wholesale
    "KYE": "electrical_dist",   # Kang Yong Electric — wire/cable + dist
    "STANLY": "electrical_dist",  # Thai Stanley Electric — switchgear
    # computer/IT distribution & retail (from ICT/TECH + COMM)
    "COM7": "it_dist", "JMART": "it_dist", "BIG": "it_dist",
    "RS": "it_dist", "FORTH": "it_dist", "SYNEX": "it_dist",
    "JTS": "it_dist", "LOXLEY": "it_dist", "JAS": "it_dist",
    # interior finishes materials (from CONMAT)
    "DCC": "interior_mat", "TOA": "interior_mat", "Q-CON": "interior_mat",
    # home-improvement retail — post-construction channel (from COMM)
    "DOHOME": "home_retail", "HMPRO": "home_retail",
    "MRDIYT": "home_retail", "GLOBAL": "home_retail",
}

# wave-2 targeted chains: (leader, follower, claimed channel)
WAVE2_PAIRS = [
    ("construction", "fitout_mep",
     "main works complete -> fit-out/MEP follow-on contracting "
     "(Tony's 'after construction' chain)"),
    ("conmat", "construction",
     "materials orders -> builder earnings (direct pair; wave-1 "
     "all-pairs said DEAD at coarse conmat — retest finer)"),
    ("fitout_mep", "electrical_dist",
     "MEP fit-out pulls electrical supplies/distribution"),
    ("fitout_mep", "it_dist",
     "fit-out pulls computer/IT equipment distribution"),
    ("fitout_mep", "interior_mat",
     "fit-out pulls interior finishes materials"),
    ("fitout_mep", "home_retail",
     "fit-out/channel work pulls home-improvement retail"),
    ("property_dev", "fitout_mep",
     "developers may contract fit-out directly (no main-works step)"),
    ("property_dev", "home_retail",
     "new-home handovers -> home-improvement spend"),
    # corrected wave-1 arrows at finer granularity
    ("conmat", "property_dev",
     "wave-1 corrected arrow replicate (conmat now excl. interior_mat)"),
    ("banks", "property_dev",
     "wave-1 corrected arrow replicate"),
    ("construction", "property_dev",
     "wave-1 reverse-direction arrow replicate (construction now "
     "excl. fitout_mep)"),
]

NEW_CLUSTERS = {
    "fitout_mep": {
        "members": ["EMC", "DEMCO"],
        "note": "carved from CONS; EMC = M&E systems + interior "
                "fit-out (emc.co.th, SET factsheet), DEMCO = M&E + "
                "electrical engineering contracting (demco.co.th). "
                "n=2 — thin by construction, disclosed."},
    "electrical_dist": {
        "members": ["KKC", "KYE", "STANLY"],
        "note": "electrical products supply chain: KKC Kulthorn "
                "Kirby (electrical wholesale), KYE Kang Yong Electric "
                "(wire/cable mfr+dist), STANLY Thai Stanley Electric "
                "(switchgear; wave-1 had it in auto). KKC data ends "
                "2024-07 (delisted); KYE+STANLY carry the tail."},
    "it_dist": {
        "members": ["COM7", "JMART", "BIG", "RS", "FORTH", "SYNEX",
                    "JTS", "LOXLEY", "JAS"],
        "note": "computer/IT distribution & retail: COM7 (canonical "
                "IT retailer, was 'retail' in wave-1), JMART/BIG/RS "
                "electronics retail+components dist, FORTH/SYNEX/JTS/"
                "LOXLEY/JAS IT distribution & solutions (were "
                "tech_dist/retail). SAMART/SAMTEL/SKY/GST/TWZ/CSL "
                "stay in tech_dist remainder (telecom equipment & "
                "services, not computer distribution)."},
    "interior_mat": {
        "members": ["DCC", "TOA", "Q-CON"],
        "note": "interior finishes materials carved from CONMAT: "
                "DCC Dynasty Ceramic (tile), TOA Paint (coatings), "
                "Q-CON (construction chemicals). conmat keeps "
                "cement/asphalt/polymer/steel-service names."},
    "home_retail": {
        "members": ["DOHOME", "HMPRO", "MRDIYT", "GLOBAL"],
        "note": "home-improvement/building-materials retail — the "
                "post-construction consumer channel (were 'retail'). "
                "MRDIYT listed 2025-11 (~10mo) — contributes only "
                "recently; group coverage driven by the other 3. "
                "GLOBAL needed an IDX-collision fix (see script)."},
}


def wave2_econ(symbol, sector):
    """Wave-1 econ group with wave-2 symbol overrides."""
    if symbol in WAVE2_GROUP:
        return WAVE2_GROUP[symbol]
    return il.econ_group(symbol, sector)


def bh_fdr(pvals, q=FDR_Q):
    p = np.array([v if np.isfinite(v) else 1.0 for v in pvals],
                 dtype=float)
    n = len(p)
    order = np.argsort(p, kind="stable")
    ps = p[order]
    ranks = np.arange(1, n + 1)
    ok = ps <= q * ranks / n
    if not ok.any():
        return np.zeros(n, bool)
    kmax = int(np.max(np.nonzero(ok)[0]))
    return p <= ps[kmax]


def run_mode(G, cnt, groups, mkt_fwd, Gm3, vol, own_ac, sym_cov):
    """Full pair-test battery for one membership mode."""

    def pair_full(Lg, Fg):
        out = {}
        for k in (1, 2, 3):
            out[f"lag{k}"] = il.pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg],
                                          G[Fg], k)
            st = il.pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg], G[Fg], k,
                              strict=True)
            if st:
                out[f"lag{k}_strict"] = st
        return out

    res = {"wave2_pairs": [], "all_pairs": {}, "multiple_testing": {},
           "null": {}, "cost": {}}

    for Lg, Fg, channel in WAVE2_PAIRS:
        if Lg not in groups or Fg not in groups:
            res["wave2_pairs"].append({
                "leader": Lg, "follower": Fg, "channel": channel,
                "error": "group missing/insufficient coverage"})
            continue
        r = pair_full(Lg, Fg)
        cc = il.contemp_corr(G[Lg], G[Fg])
        mech = own_ac[Lg] * cc if np.isfinite(cc) else np.nan
        res["wave2_pairs"].append({
            "leader": Lg, "follower": Fg, "channel": channel,
            "contemp_corr": round(cc, 4) if np.isfinite(cc) else None,
            "h4_mechanical": round(float(mech), 4)
            if np.isfinite(mech) else None,
            **r})
        print(f"  {Lg}->{Fg} done", file=sys.stderr)

    # ------------------------------------------------ all-pairs -----
    pair_rows = []
    for Lg in groups:
        for Fg in groups:
            if Lg == Fg:
                continue
            r1 = il.pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg], G[Fg], 1)
            if r1 is None:
                continue
            r2 = il.pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg], G[Fg], 2)
            pair_rows.append({"leader": Lg, "follower": Fg,
                              "lag1": r1, "lag2": r2})
            res["all_pairs"][f"{Lg}->{Fg}"] = {
                "lag1": {k: (round(v, 5) if isinstance(v, float) else v)
                         for k, v in r1.items()},
                "lag2": ({k: (round(v, 5) if isinstance(v, float) else v)
                          for k, v in r2.items()} if r2 else None)}
    print(f"  all-pairs tested: {len(pair_rows)}", file=sys.stderr)

    p1 = [r["lag1"]["p_x"] for r in pair_rows]
    p2 = [r["lag2"]["p_x"] if r["lag2"] else 1.0 for r in pair_rows]
    sig1, sig2 = bh_fdr(p1), bh_fdr(p2)
    res["multiple_testing"] = {
        "n_pairs_tested": len(pair_rows),
        "fdr_q": FDR_Q,
        "lag1_significant": int(sig1.sum()),
        "lag2_significant": int(sig2.sum()),
        "lag1_hits": [f"{r['leader']}->{r['follower']}"
                      for r, s in zip(pair_rows, sig1) if s],
        "lag2_hits": [f"{r['leader']}->{r['follower']}"
                      for r, s in zip(pair_rows, sig2) if s],
        "lag1_top10": sorted(
            [{"pair": f"{r['leader']}->{r['follower']}",
              "pc": round(r["lag1"]["pc"], 4),
              "p": round(r["lag1"]["p_x"], 5)}
             for r in pair_rows],
            key=lambda d: d["p"])[:10],
        "lag2_top10": sorted(
            [{"pair": f"{r['leader']}->{r['follower']}",
              "pc": round(r["lag2"]["pc"], 4) if r["lag2"] else None,
              "p": round(r["lag2"]["p_x"], 5) if r["lag2"] else None}
             for r in pair_rows if r["lag2"]],
            key=lambda d: d["p"])[:10],
    }

    # -------------------------------------------- discriminating ----
    w2_keys = {(l, f) for l, f, _ in WAVE2_PAIRS}
    w1_keys = {(l, f) for l, f, _ in il.THEORY_PAIRS}
    declared = w2_keys | w1_keys
    theory_stats = {}
    for tp in res["wave2_pairs"]:
        if "error" in tp:
            continue
        key = f"{tp['leader']}->{tp['follower']}"
        rec = next((r for r in pair_rows
                    if r["leader"] == tp["leader"]
                    and r["follower"] == tp["follower"]), None)
        if rec:
            theory_stats[key] = {
                "lag1_pc": rec["lag1"]["pc"],
                "lag2_pc": (rec["lag2"]["pc"] if rec["lag2"]
                            else np.nan)}
    valid = [k for k in theory_stats]
    null_pool = [r for r in pair_rows
                 if (r["leader"], r["follower"]) not in declared
                 and (r["follower"], r["leader"]) not in declared]

    rng = np.random.default_rng(20261215)
    slot_cands = {}
    for key in valid:
        Lg, Fg = key.split("->")
        vF, vL = vol[Fg], vol[Lg]
        cand = [r for r in null_pool
                if 0.6 * vF <= vol[r["follower"]] <= 1.7 * vF
                and 0.6 * vL <= vol[r["leader"]] <= 1.7 * vL]
        slot_cands[key] = cand if cand else null_pool

    def mean_stat(recs, k):
        vals = [r[f"lag{k}"]["pc"] for r in recs
                if r[f"lag{k}"] and np.isfinite(r[f"lag{k}"]["pc"])]
        return float(np.mean(vals)) if vals else np.nan

    obs_mean1 = float(np.mean([theory_stats[k]["lag1_pc"]
                               for k in valid]))
    obs_mean2 = float(np.nanmean([theory_stats[k]["lag2_pc"]
                                  for k in valid]))
    null_means1, null_means2 = [], []
    keys = valid
    for _ in range(N_RAND_DRAWS):
        picks = [slot_cands[key][rng.integers(0, len(slot_cands[key]))]
                 for key in keys]
        null_means1.append(mean_stat(picks, 1))
        null_means2.append(mean_stat(picks, 2))
    null_means1 = np.array([v for v in null_means1 if np.isfinite(v)])
    null_means2 = np.array([v for v in null_means2 if np.isfinite(v)])

    def emp_p(obs, null):
        if len(null) == 0:
            return np.nan
        return float((np.sum(null >= obs) + 1) / (len(null) + 1))

    res["null"] = {
        "n_pool_pairs": len(null_pool),
        "n_wave2_pairs_tested": len(valid),
        "declared_pairs_excluded": len(declared) * 2 - len(declared),
        "match_rule": "follower & leader monthly vol within [0.6,1.7]x; "
                      "both directions of wave-2 AND wave-1 declared "
                      "pairs excluded",
        "wave2_mean_pc_lag1": round(obs_mean1, 4),
        "wave2_mean_pc_lag2": round(obs_mean2, 4),
        "null_mean_pc_lag1": {"mean": round(float(null_means1.mean()), 4),
                              "std": round(float(null_means1.std()), 4),
                              "p97.5": round(float(np.percentile(
                                  null_means1, 97.5)), 4)},
        "null_mean_pc_lag2": {"mean": round(float(null_means2.mean()), 4),
                              "std": round(float(null_means2.std()), 4),
                              "p97.5": round(float(np.percentile(
                                  null_means2, 97.5)), 4)},
        "empirical_p_lag1": round(emp_p(obs_mean1, null_means1), 4),
        "empirical_p_lag2": round(emp_p(obs_mean2, null_means2), 4),
        "per_pair": {},
    }
    for key in valid:
        cand = slot_cands[key]
        null_pc1 = np.array([r["lag1"]["pc"] for r in cand])
        obs = theory_stats[key]["lag1_pc"]
        pct = float((np.sum(null_pc1 <= obs) + 1) / (len(null_pc1) + 1))
        res["null"]["per_pair"][key] = {
            "lag1_pc": round(obs, 4),
            "pctile_vs_matched_null": round(pct, 3),
            "null_median_pc": round(float(np.median(null_pc1)), 4),
            "n_null": len(cand)}

    # ------------------------------------------------ cost check ----
    res["cost"] = []
    for Lg, Fg, _ in WAVE2_PAIRS:
        if Lg not in groups or Fg not in groups:
            continue
        sL, sF = G[Lg], G[Fg]
        idx = sL.index.intersection(sF.index)
        recs = []
        for i in range(len(idx) - 1):
            d, d1 = idx[i], idx[i + 1]
            x, y = sL.get(d, np.nan), sF.get(d1, np.nan)
            if np.isfinite(x) and np.isfinite(y):
                recs.append((x, y))
        if len(recs) < MIN_MONTHS:
            continue
        arr = np.array(recs)
        x, y = arr[:, 0], arr[:, 1]
        pos = (x > 0).astype(float)
        prev = np.concatenate([[0.0], pos[:-1]])
        to = np.abs(pos - prev)
        strat = pos * y - COST * to
        always = y.copy()
        always[0] -= COST
        res["cost"].append({
            "pair": f"{Lg}->{Fg}",
            "n": len(y),
            "mean_F_next_mo_pct": round(float(y.mean()) * 100, 3),
            "signal_on_frac": round(float(pos.mean()), 3),
            "strat_gross_mo_pct": round(float((pos * y).mean()) * 100, 3),
            "strat_net_mo_pct": round(float(strat.mean()) * 100, 3),
            "always_long_net_mo_pct": round(float(always.mean()) * 100,
                                            3),
            "edge_vs_always_net_pct": round(
                float(strat.mean() - always.mean()) * 100, 3),
            "t_strat": round(float(strat.mean() /
                                   (strat.std() / np.sqrt(len(strat)))),
                             2) if strat.std() > 0 else None})
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--bench", default="set.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--live-days", type=int, default=sr.LIVE_DAYS)
    ap.add_argument("--out", default="/tmp/industry-linkage-wave2")
    ap.add_argument("--prefix", default="industry-linkage-wave2")
    a = ap.parse_args()
    sr.LIVE_DAYS = a.live_days
    data = Path(a.data)

    # ---- sector map -> wave-2 econ groups ----
    sdf = pd.read_csv(data / a.sectors)
    econ = {}
    for _, r in sdf.iterrows():
        g = wave2_econ(r["symbol"], r["sector"])
        if g:
            econ[r["symbol"]] = g

    # ---- IDX collision fix: set_pit_stocks/GLOBAL.csv is Siam Global
    # House (a stock), not an index — sr.IDX would skip it. The dir has
    # no GLOBAL index file, so dropping it here is safe for this run.
    sr.IDX.discard("GLOBAL")

    # ---- prices / calendar (once, shared across modes) ----
    stock_files = {f.stem for f in (data / a.stocks).glob("*.csv")}
    want = stock_files | set(econ)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[(me >= pd.Timestamp("2005-01-01"))]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]

    # monthly returns panel (membership-independent)
    R = pd.DataFrame(index=me, columns=P.columns, dtype=float)
    for k in range(1, len(me)):
        d0, d1 = me[k - 1], me[k]
        with np.errstate(invalid="ignore", divide="ignore"):
            r = (P.loc[d1] / P.loc[d0] - 1)
        live_both = L.loc[d1] & L.loc[d0]
        R.iloc[k] = r.where(live_both).values

    mkt_m = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_fwd = {k: mkt_m for k in (1, 2, 3)}

    # membership universes
    uni_pit = sr.load_symbols(data, a.stocks)
    uni_ever = {t: [("1900-01-01", "2100-01-01")]
                for t in stock_files if t not in sr.IDX}

    sectors_econ = {s: {"econ": g} for s, g in econ.items()}

    # per-symbol covered months (price-data coverage, membership-free)
    sym_cov = {g: {s: (int(R[s].notna().sum()) if s in R.columns else 0)
                   for s in info["members"]}
               for g, info in NEW_CLUSTERS.items()}

    modes = {}
    for mode, uni in (("pit", uni_pit), ("ever", uni_ever)):
        print(f"mode={mode}", file=sys.stderr)
        G, cnt, _ = sr.build_group_returns(
            P, L, uni, sectors_econ, "econ", me, a.min_members)
        G = G.dropna(axis=1, how="all")
        groups = list(G.columns)
        print(f"  groups with coverage: {len(groups)}", file=sys.stderr)
        for g in groups:
            print(f"    {g:18s} n_months={int(G[g].notna().sum()):4d} "
                  f"mean_members={float(cnt[g].mean()):.1f}",
                  file=sys.stderr)
        Gm3 = il.trailing_mom(G, 3)
        own_ac = {g: il.autocorr1(G[g]) for g in groups}
        vol = {g: float(np.nanstd(G[g].values)) for g in groups}
        modes[mode] = {
            "groups": {g: {"n_months": int(G[g].notna().sum()),
                           "mean_members": round(float(cnt[g].mean()),
                                                 2),
                           "vol_mo": round(vol[g], 4),
                           "own_autocorr1": (None if not np.isfinite(
                               own_ac[g]) else round(own_ac[g], 4))}
                       for g in groups},
            "untestable_groups": [g for g in groups
                                  if int(G[g].notna().sum()) < 24],
            "results": run_mode(G, cnt, groups, mkt_fwd, Gm3, vol,
                                own_ac, sym_cov)}

    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "wave": 2,
        "extends": "industry-linkage-2026-12-14 (OPS-2446 wave-1)",
        "window_month_ends": [str(me[0].date()), str(me[-1].date())],
        "eval_start": a.start,
        "new_clusters": NEW_CLUSTERS,
        "member_covered_months": sym_cov,
        "min_members": a.min_members,
        "min_months_pair": MIN_MONTHS,
        "cost": COST,
        "membership_modes": {
            "pit": "wave-1 identical: PIT SET50/SET100 membership gate",
            "ever": "sensitivity: any ever-index-member symbol with a "
                    "live price counts (price universe = ever-SET50/100 "
                    "incl. delisted); mild tilt, disclosed",
        },
        "classification_caveat": "set_pit_sectors.csv is a CURRENT "
            "snapshot — delisted names mostly UNKNOWN -> excluded. "
            "Wave-2 overrides are symbol-level current-business "
            "classifications applied uniformly across history — a "
            "business may have pivoted; disclosed, not corrected.",
    }, "pit": modes["pit"], "ever": modes["ever"]}

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jp = out / f"{a.prefix}.json"
    mp = out / f"{a.prefix}.md"
    with open(jp, "w") as f:
        json.dump(results, f, indent=2, default=str)
    write_md(results, mp)
    print(json.dumps({"wrote": [str(jp), str(mp)]}, indent=2))


def _pc(d, key="pc"):
    v = (d or {}).get(key)
    return None if v is None else round(v, 3)


def _verdict(tp, mode):
    """One-line verdict helper for the report table."""
    if "error" in tp:
        return "UNTESTABLE"
    l1 = tp.get("lag1") or {}
    l2 = tp.get("lag2") or {}
    pc1, pc2 = l1.get("pc"), l2.get("pc")
    if pc1 is None:
        return "UNTESTABLE"
    best = max([v for v in (pc1, pc2) if v is not None], default=None)
    if best is None:
        return "UNTESTABLE"
    return "see table"


def write_md(res, path):
    L = []
    L.append("# Industry-linkage wave-2 — downstream fit-out chain — "
             "2026-12-15\n")
    L.append("Card: `industry-linkage-wave-2-downstream-chain-b6825e` "
             "(OPS-2459)\n")
    L.append("Tony directive 2026-12-14: *\"what about suppliers and "
             "material producing? electrical/computer/IT for follow up "
             "business after construction?\"* Extends wave-1 "
             "(`industry-linkage-2026-12-14`) which tested 24 clusters "
             "/ 483 pairs — developer->construction DEAD, corrected "
             "arrows run materials/banks->developers.\n")
    L.append(f"Machine-readable data: `{path.stem}.json` (generator: "
             "`research/industry_linkage_wave2.py`)\n")
    m = res["meta"]
    L.append(f"Window month-ends {m['window_month_ends']}, eval from "
             f"{m['eval_start']}. Cost {m['cost']*100:.2f}%.\n")
    L.append(f"Caveat: {m['classification_caveat']}\n")
    L.append("Two membership modes are run and reported side by side — "
             "**pit** = wave-1's strict PIT SET50/SET100 gate; **ever** "
             "= any ever-index-member symbol with a live price counts "
             "(needed because the downstream names are mostly small "
             "caps that rarely crack SET100). See meta.membership_modes.\n")

    L.append("## Wave-2 cluster map (new / re-cut groups)\n")
    L.append("| cluster | members | note |")
    L.append("|---|---|---|")
    for g, info in m["new_clusters"].items():
        cov = m["member_covered_months"].get(g, {})
        pit_n = res["pit"]["groups"].get(g, {}).get("n_months", "—")
        ever_n = res["ever"]["groups"].get(g, {}).get("n_months", "—")
        L.append(f"| **{g}** | {', '.join(info['members'])} "
                 f"(px-mo: {cov}; group n pit={pit_n} ever={ever_n}) "
                 f"| {info['note']} |")

    for mode in ("pit", "ever"):
        md = res[mode]
        L.append(f"\n## Mode `{mode}` — targeted downstream chains\n")
        L.append("partial corr of leader_ret[t] with follower_ret[t+k]; "
                 "controls: outcome-window SET return + follower 3m "
                 "momentum (*strict adds follower contemporaneous ret*)\n")
        L.append("| pair | channel | n(mo) | contemp | pc1 | pc1* | "
                 "pc2 | pc2* | pc3 | t1 | H4 mech |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for tp in md["results"]["wave2_pairs"]:
            if "error" in tp:
                L.append(f"| {tp['leader']}->{tp['follower']} | "
                         f"{tp['channel'][:36]} | UNTESTABLE |")
                continue
            l1, l2, l3 = (tp.get("lag1"), tp.get("lag2"),
                          tp.get("lag3"))
            s1, s2 = tp.get("lag1_strict"), tp.get("lag2_strict")
            L.append(
                f"| {tp['leader']}->{tp['follower']} | "
                f"{tp['channel'][:36]} "
                f"| {l1.get('n','?') if l1 else '?'} "
                f"| {tp.get('contemp_corr')} "
                f"| {_pc(l1)} | {_pc(s1)} "
                f"| {_pc(l2)} | {_pc(s2)} "
                f"| {_pc(l3)} "
                f"| {None if not l1 or l1.get('t_x') is None else round(l1['t_x'],2)} "
                f"| {tp.get('h4_mechanical')} |")
        if md.get("untestable_groups"):
            L.append(f"\nuntestable groups (<24 covered months): "
                     f"{', '.join(md['untestable_groups'])}")

        mt = md["results"].get("multiple_testing", {})
        L.append(f"\n### mode `{mode}` all-pairs screen (BH-FDR "
                 f"q={mt.get('fdr_q')})\n")
        L.append(f"- pairs tested: {mt.get('n_pairs_tested')}, "
                 f"lag1 sig: {mt.get('lag1_significant')}, "
                 f"lag2 sig: {mt.get('lag2_significant')}")
        if mt.get("lag1_hits"):
            L.append(f"- lag1 hits: {', '.join(mt['lag1_hits'][:25])}")
        if mt.get("lag2_hits"):
            L.append(f"- lag2 hits: {', '.join(mt['lag2_hits'][:25])}")
        L.append("\nlag1 top-10 by p:")
        for d in mt.get("lag1_top10", []):
            L.append(f"- {d['pair']}: pc={d['pc']} p={d['p']}")

        nu = md["results"].get("null", {})
        L.append(f"\n### mode `{mode}` discriminating test\n")
        L.append(f"- wave-2 mean pc lag1={nu.get('wave2_mean_pc_lag1')} "
                 f"vs null={nu.get('null_mean_pc_lag1',{}).get('mean')} "
                 f"(emp p={nu.get('empirical_p_lag1')}); "
                 f"lag2={nu.get('wave2_mean_pc_lag2')} vs "
                 f"{nu.get('null_mean_pc_lag2',{}).get('mean')} "
                 f"(emp p={nu.get('empirical_p_lag2')})")
        L.append(f"- null pool {nu.get('n_pool_pairs')} pairs, "
                 f"{nu.get('n_wave2_pairs_tested')} wave-2 pairs")
        L.append("\n| wave-2 pair | lag1 pc | pctile vs matched null |")
        L.append("|---|---|---|")
        for k, v in (nu.get("per_pair") or {}).items():
            L.append(f"| {k} | {v['lag1_pc']} | "
                     f"{v['pctile_vs_matched_null']} |")

        L.append(f"\n### mode `{mode}` cost check\n")
        L.append("| pair | n | F mean mo% | strat net mo% | "
                 "always-long net mo% | edge% | t |")
        L.append("|---|---|---|---|---|---|---|")
        for r in md["results"].get("cost", []):
            L.append(f"| {r['pair']} | {r['n']} | "
                     f"{r['mean_F_next_mo_pct']} | {r['strat_net_mo_pct']} "
                     f"| {r['always_long_net_mo_pct']} "
                     f"| {r['edge_vs_always_net_pct']} | {r['t_strat']} |")

    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
