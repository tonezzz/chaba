#!/usr/bin/env python3
"""Industry-cluster lead-lag backtest — card industry-cluster-lead-lag (2026-12-14).

Tony's theory (the SYNTEC/CK verdict trigger, commit 4ec51f8d14e): economically-
linked SET groups move in sequence — property developers bloom -> construction
orders/earnings follow with a lag ('different pace and size'). OPS-2369 H4
(set_sector_rotation.py leadlag) already showed market-level cross-group
lead-lag is mostly ARITHMETIC: observed mean corr 0.10 vs mechanical
expectation ~0.07 from own-momentum x co-movement.

This card tests the REFINED version:
  1. THEORY-DRIVEN linked pairs (~12, input-output intuition) — do they show
     incremental lead-lag beyond controls?
  2. ALL-PAIRS screen (~25 econ groups -> ~600 directed pairs) with
     multiple-testing correction (BH-FDR) for reference.
  3. DISCRIMINATING TEST: linked-pair statistics vs MATCHED RANDOM pairs
     (similar volatility, non-economic). If linked pairs show no excess over
     random, the theory is dead at group level regardless of individual hits.
  4. EARNINGS version (secondary, thin): quarterly earnings momentum of the
     leader group -> follower next-quarter return, from xlsx_panel.jsonl
     (~20 quarters, 2021Q4->2026Q3, SET50-ish coverage only — disclosed).

Data (all under --data, pulled from tony-dell exec checkout):
  set_constituents_pit.csv  PIT index membership (SET50+SET100 union)
  set_pit_stocks/<T>.csv    daily OHLCV incl. delisted names (siamchart)
  set_pit_sectors.csv       CURRENT sector/industry snapshot per symbol
                            (NOT point-in-time; delisted names mostly
                            UNKNOWN -> excluded from groups)
  set.csv                   SET index bars (market control)
  xlsx_panel.jsonl          quarterly fundamentals (income statements)

Method:
  - month-end dates = last TRADING day per month on the SET calendar
    (same convention as set_sector_rotation.py — avoids the resample
    calendar-month-end pitfall).
  - CUSTOM economic groups built on top of the SET sector codes: ENERG is
    split into oil&gas upstream vs power/utilities, TRANS into airlines /
    transport-infra / shipping, ICT into telecom operators vs tech
    distribution; small SET sectors folded into nearest economic cluster.
  - For each directed pair (L -> F) and horizon k in {1,2,3} months:
      y = F_ret[t+k]
      x = L_ret[t]
      controls: market return over the SAME window as y (SET index
      month t+k), follower trailing-3m compounded return ending at t,
      and (strict spec) follower contemporaneous return F_ret[t].
    Report raw corr, partial corr, delta-R2, Newey-West t (lag=k for the
    k-month overlapping horizon).
  - H4 arithmetic baseline per pair ~= own-autocorr(L) x contemp-corr(L,F)
    (the OPS-2369 mechanical formula), reported alongside for comparison.
  - Discriminating test: distribution of theory-pair statistics vs
    volatility-matched random directed pairs drawn from all NON-theory
    pairs (both directions of a theory pair excluded from the pool).
  - Costs: simple tradeable check per theory pair — long F next month iff
    L_ret[t] > 0, net of COST=0.15% per unit turnover, vs always-long-F.

Usage (any host with the data dir):
  .venv/bin/python research/industry_linkage.py --data data --out /tmp/ind
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT / "live"))
import set_sector_rotation as sr          # noqa: E402
import set_factor_paper as sf             # noqa: E402

COST = sf.COST
MIN_MONTHS = 48          # min overlapping obs for a pair to enter screens
FDR_Q = 0.10
N_RAND_DRAWS = 2000

# ------------------------------------------------------- economic map --

# SET sector -> economic group for the coarse codes.
SECTOR_ECON = {
    "BANK": "banks", "INSUR": "insurers", "FIN": "nonbank_fin",
    "PROP": "property_dev", "CONS": "construction", "CONMAT": "conmat",
    "PETRO": "petrochem", "COMM": "retail", "FOOD": "food_bev",
    "AGRI": "agri", "STEEL": "steel", "PKG": "packaging", "AUTO": "auto",
    "MEDIA": "media", "TOURISM": "tourism", "HELTH": "health",
    "FASHION": "fashion",
    # tiny SET sectors folded into nearest economic cluster
    "HOME": "retail", "PERSON": "retail", "PAPER": "conmat",
    "PROF": "business_services", "REHABCO": "health",
}

# ENERG split: integrated oil&gas / trading / gas utility vs power &
# renewables. Membership by symbol (current names; delisted still mapped).
ENERG_OILGAS = {
    "BANPU", "BCP", "BCPG", "GPSC", "IRPC", "MDX", "OR", "PTT", "PTTEP",
    "PTTAR", "RPC", "SCN", "SGP", "SPCG", "SPRC", "SUPER", "TOP", "PTG",
    "LANNA",
}
ENERG_POWER = {
    "ACE", "AI", "BGRIM", "BSRC", "BPP", "CKP", "EA", "EARTH", "EGCO",
    "GLOW", "GULF", "GUNKUL", "IEC", "IFEC", "RATCH", "RRC", "TPIPP",
    "TTW", "WHAUP",
}

TRANS_AIRLINES = {"AAV", "BA", "THAI", "TTA", "NOK"}
TRANS_INFRA = {"AOT", "BTS", "BEM", "NYT", "SJWD", "BECL", "BMCL", "KEX"}
TRANS_SHIPPING = {"PRM", "PSL", "RCL"}

ICT_TELECOM = {"ADVANC", "DTAC", "TRUE", "INTUCH", "UCOM", "TT&T"}
ICT_TECHDIST = {"CSL", "FORTH", "GST", "JAS", "JMART", "JTS", "SAMART",
                "SAMTEL", "SKY", "SYNEX", "TWZ"}


def econ_group(symbol, sector):
    """Map (symbol, SET sector code) -> economic group name or None."""
    if sector == "ENERG":
        if symbol in ENERG_OILGAS:
            return "oilgas"
        if symbol in ENERG_POWER:
            return "power"
        return "energy_other"
    if sector == "TRANS":
        if symbol in TRANS_AIRLINES:
            return "airlines"
        if symbol in TRANS_INFRA:
            return "transport_infra"
        if symbol in TRANS_SHIPPING:
            return "shipping"
        return "transport_other"
    if sector == "ICT":
        if symbol in ICT_TELECOM:
            return "telecom_ops"
        if symbol in ICT_TECHDIST:
            return "tech_dist"
        return "ict_other"
    if sector == "ETRON":
        return "etron"
    return SECTOR_ECON.get(sector)


# theory-driven linked pairs: (leader, follower, claimed channel)
THEORY_PAIRS = [
    ("property_dev", "construction",
     "developer launches/sales -> construction orders & earnings "
     "(CK/STECON/SYNTEC channel — Tony's core example)"),
    ("property_dev", "conmat",
     "property demand -> cement/steel-pipe/paint orders"),
    ("banks", "property_dev",
     "credit & mortgage growth -> property transactions"),
    ("banks", "insurers",
     "credit cycle & GDP -> insurance demand"),
    ("banks", "nonbank_fin",
     "bank rates/credit impulse -> leasing/broking volumes"),
    ("oilgas", "petrochem",
     "crude/upstream prices -> downstream petrochem margins"),
    ("oilgas", "airlines",
     "jet fuel cost -> airline margins, lagged pass-through"),
    ("retail", "food_bev",
     "retail POS/sales -> brand shipments & earnings"),
    ("food_bev", "packaging",
     "food/beverage volume -> packaging demand"),
    ("etron", "tech_dist",
     "electronic-component demand -> distribution orders"),
    ("transport_infra", "tourism",
     "connectivity/traffic -> hotel occupancy & RevPAR"),
    ("property_dev", "auto",
     "housing completions -> car demand (wealth/credit channel)"),
]


# ------------------------------------------------------------- stats --

def ols_nw(y, X, lag=0):
    """OLS with Newey-West HAC errors. X includes a const column.
    Returns dict(beta, se, t, p, r2, n, k)."""
    y = np.asarray(y, float)
    X = np.asarray(X, float)
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    e = y - X @ beta
    r2 = 1 - float(e @ e) / float(((y - y.mean()) ** 2).sum())
    Xe = X * e[:, None]
    S = Xe.T @ Xe
    for l in range(1, lag + 1):
        w = 1 - l / (lag + 1)
        G = Xe[l:].T @ Xe[:-l]
        S = S + w * (G + G.T)
    V = XtX_inv @ S @ XtX_inv
    se = np.sqrt(np.maximum(np.diag(V), 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(se > 0, beta / se, np.nan)
    p = 2 * stats.norm.sf(np.abs(t))
    return {"beta": beta, "se": se, "t": t, "p": p, "r2": r2,
            "n": int(n), "k": int(k)}


def partial_corr(y, x, C):
    """Partial corr of x,y given control matrix C (no const needed;
    demeaning handled inside via lstsq on [1,C])."""
    C1 = np.column_stack([np.ones(len(y)), C])
    bx = np.linalg.lstsq(C1, x, rcond=None)[0]
    by = np.linalg.lstsq(C1, y, rcond=None)[0]
    rx = x - C1 @ bx
    ry = y - C1 @ by
    if rx.std() == 0 or ry.std() == 0:
        return np.nan
    return float(np.corrcoef(rx, ry)[0, 1])


def pair_test(Fr, Lr, mkt_fwd, Fmom, Ft, k, strict=False):
    """One directed pair, one horizon.

    Fr,Lr,Fmom,Ft : pd.Series indexed by month-end date (group returns,
                    trailing momentum, contemporaneous follower return)
    mkt_fwd      : dict k -> pd.Series market return earned in month t+k
    Returns dict of stats or None if insufficient data.
    """
    idx = Fr.index.intersection(Lr.index)
    mf = mkt_fwd.get(k)
    if mf is None:
        return None
    rows = []
    pos = {d: i for i, d in enumerate(idx)}
    for t_i, d in enumerate(idx):
        # need L at d, F at d+k, market of month d+k, Fmom/Ft at d
        try:
            j = idx.get_loc(d) + k
        except Exception:
            continue
        if j >= len(idx):
            continue
        d_fwd = idx[j]
        x = Lr.get(d, np.nan)
        y = Fr.get(d_fwd, np.nan)
        mk = mf.get(d_fwd, np.nan)
        fm = Fmom.get(d, np.nan)
        ft = Ft.get(d, np.nan)
        need = (x, y, mk, fm, ft) if strict else (x, y, mk, fm)
        if not all(np.isfinite(v) for v in need):
            continue
        rows.append((x, y, mk, fm, ft))
    if len(rows) < MIN_MONTHS:
        return None
    a = np.array(rows, float)
    x, y, mk, fm, ft = a.T
    # controls: outcome-window market + follower trailing momentum
    C = np.column_stack([mk, fm])
    if strict:
        C = np.column_stack([C, ft])
    pc = partial_corr(y, x, C)
    # full vs reduced R2
    Xf = np.column_stack([np.ones(len(y)), x, C])
    Xr = np.column_stack([np.ones(len(y)), C])
    rf = ols_nw(y, Xf, lag=k)
    rr = ols_nw(y, Xr, lag=0)
    d_r2 = rf["r2"] - rr["r2"]
    # beta on x is column 1
    return {
        "n": len(y),
        "raw_corr": float(np.corrcoef(x, y)[0, 1]),
        "pc": pc,
        "d_r2": float(d_r2),
        "beta_x": float(rf["beta"][1]),
        "t_x": float(rf["t"][1]),
        "p_x": float(rf["p"][1]),
        "r2_full": rf["r2"],
    }


def autocorr1(s):
    a = s.values[:-1]
    b = s.values[1:]
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 36:
        return np.nan
    return float(np.corrcoef(a[m], b[m])[0, 1])


def contemp_corr(a, b):
    m = np.isfinite(a.values) & np.isfinite(b.values)
    if m.sum() < 36:
        return np.nan
    return float(np.corrcoef(a.values[m], b.values[m])[0, 1])


def trailing_mom(G, w=3):
    """Compounded trailing w-month group return ending at each date."""
    return (1 + G.fillna(0)).rolling(w).apply(
        np.prod, raw=True).replace(1.0, np.nan) - 1


# ------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--bench", default="set.csv")
    ap.add_argument("--panels", default="xlsx_panel.jsonl")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--live-days", type=int, default=sr.LIVE_DAYS)
    ap.add_argument("--out", default="/tmp/industry-linkage")
    ap.add_argument("--skip-earnings", action="store_true")
    a = ap.parse_args()
    sr.LIVE_DAYS = a.live_days
    data = Path(a.data)

    # ---- load sector map -> econ groups ----
    sdf = pd.read_csv(data / a.sectors)
    econ = {}
    sec_raw = {}
    for _, r in sdf.iterrows():
        g = econ_group(r["symbol"], r["sector"])
        sec_raw[r["symbol"]] = r["sector"]
        if g:
            econ[r["symbol"]] = g

    # ---- prices / membership / calendar (reuse sr machinery) ----
    uni = sr.load_symbols(data, a.stocks)
    want = set(uni) | set(econ)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[(me >= pd.Timestamp("2005-01-01"))]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]

    # ---- group monthly returns on economic clusters ----
    # build_group_returns expects sectors dict {sym: {col: val}}; give it
    # our econ map under level_col='econ'.
    sectors_econ = {s: {"econ": g} for s, g in econ.items()}
    G, cnt, R = sr.build_group_returns(
        P, L, uni, sectors_econ, "econ", me, a.min_members)
    # drop groups that never reach coverage
    G = G.dropna(axis=1, how="all")
    groups = list(G.columns)
    print(f"econ groups with any coverage: {len(groups)}", file=sys.stderr)
    for g in groups:
        print(f"  {g:18s} n_months={int(G[g].notna().sum()):4d} "
              f"mean_members={float(cnt[g].mean()):.1f}", file=sys.stderr)

    # ---- market monthly returns aligned to me dates ----
    mkt_m = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    ew_all = sr.ew_all_monthly(R, uni, me)

    # restrict to eval window for stats, but keep signal history
    eval_start = pd.Timestamp(a.start)
    # G may have NaN early; pair tests handle pairwise-complete anyway.

    # follower trailing momentum (3m compounded) + contemporaneous
    Gm3 = trailing_mom(G, 3)

    # market return "earned in month ending at date d" = mkt_m[d];
    # for outcome month t+k we need market of that month -> shift view:
    # pair_test indexes mkt_fwd[k] by the FORWARD date d_fwd; build dict.
    mkt_fwd = {k: mkt_m for k in (1, 2, 3)}

    # per-group own autocorr + vol (for baseline & matching)
    own_ac = {g: autocorr1(G[g]) for g in groups}
    vol = {g: float(np.nanstd(G[g].values)) for g in groups}

    # ------------------------------------------------ pair tests ----
    def run_pair(Lg, Fg, strict=False):
        out = {}
        for k in (1, 2, 3):
            out[f"lag{k}"] = pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg],
                                       G[Fg], k, strict=strict)
        return out

    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "window_month_ends": [str(me[0].date()), str(me[-1].date())],
        "eval_start": a.start,
        "groups": {g: {"n_months": int(G[g].notna().sum()),
                       "mean_members": round(float(cnt[g].mean()), 2),
                       "vol_mo": round(vol[g], 4),
                       "own_autocorr1": (None if not np.isfinite(
                           own_ac[g]) else round(own_ac[g], 4))}
                   for g in groups},
        "min_members": a.min_members,
        "min_months_pair": MIN_MONTHS,
        "cost": COST,
        "classification_caveat": "set_pit_sectors.csv is a CURRENT "
            "snapshot — delisted names mostly UNKNOWN -> excluded; "
            "group membership is PIT for index membership only",
    }, "theory_pairs": [], "all_pairs": {}, "null": {}, "cost": {},
        "earnings": {}}

    theory_keys = {(l, f) for l, f, _ in THEORY_PAIRS}

    # theory pairs
    for Lg, Fg, channel in THEORY_PAIRS:
        if Lg not in groups or Fg not in groups:
            results["theory_pairs"].append({
                "leader": Lg, "follower": Fg, "channel": channel,
                "error": "group missing/insufficient coverage"})
            continue
        res = run_pair(Lg, Fg)
        strict = run_pair(Lg, Fg, strict=True)
        for k in (1, 2, 3):
            if strict.get(f"lag{k}"):
                res[f"lag{k}_strict"] = strict[f"lag{k}"]
        mech = own_ac[Lg] * contemp_corr(G[Lg], G[Fg])
        results["theory_pairs"].append({
            "leader": Lg, "follower": Fg, "channel": channel,
            "contemp_corr": (None if not np.isfinite(mech) else
                             round(contemp_corr(G[Lg], G[Fg]), 4)),
            "h4_mechanical": (None if not np.isfinite(mech) else
                              round(float(mech), 4)),
            **res})
        print(f"theory {Lg}->{Fg} done", file=sys.stderr)

    # ------------------------------------------------ all-pairs -----
    pair_rows = []
    for Lg in groups:
        for Fg in groups:
            if Lg == Fg:
                continue
            r1 = pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg], G[Fg], 1)
            if r1 is None:
                continue
            r2 = pair_test(G[Fg], G[Lg], mkt_fwd, Gm3[Fg], G[Fg], 2)
            rec = {"leader": Lg, "follower": Fg,
                   "lag1": r1, "lag2": r2}
            pair_rows.append(rec)
            results["all_pairs"][f"{Lg}->{Fg}"] = {
                "lag1": {k: (round(v, 5) if isinstance(v, float) else v)
                         for k, v in r1.items()},
                "lag2": ({k: (round(v, 5) if isinstance(v, float) else v)
                          for k, v in r2.items()} if r2 else None)}
    print(f"all-pairs tested: {len(pair_rows)}", file=sys.stderr)

    # BH-FDR on lag1 and lag2 p-values separately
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

    p1 = [r["lag1"]["p_x"] for r in pair_rows]
    p2 = [r["lag2"]["p_x"] if r["lag2"] else 1.0 for r in pair_rows]
    sig1 = bh_fdr(p1)
    sig2 = bh_fdr(p2)
    n_sig1 = int(sig1.sum())
    n_sig2 = int(sig2.sum())
    # expected false discoveries under global null ~ q * (#tested that are null)
    results["multiple_testing"] = {
        "n_pairs_tested": len(pair_rows),
        "fdr_q": FDR_Q,
        "lag1_significant": n_sig1,
        "lag2_significant": n_sig2,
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

    # ------------------------------------------------ discriminating --
    # theory-pair statistic: partial corr at lag1 (primary) & lag2
    def stat_of(rec_or_pair, k=1):
        return rec_or_pair["lag1" if k == 1 else "lag2"]["pc"]

    theory_stats = {}
    for tp in results["theory_pairs"]:
        if "error" in tp:
            continue
        key = f"{tp['leader']}->{tp['follower']}"
        rec = next((r for r in pair_rows
                    if r["leader"] == tp["leader"]
                    and r["follower"] == tp["follower"]), None)
        if rec:
            theory_stats[key] = {"lag1_pc": rec["lag1"]["pc"],
                                 "lag2_pc": (rec["lag2"]["pc"]
                                             if rec["lag2"] else np.nan)}
    valid_theory = [k for k in theory_stats]

    # candidate null pool: all directed pairs minus theory pairs (both
    # directions excluded)
    null_pool = [r for r in pair_rows
                 if (r["leader"], r["follower"]) not in theory_keys
                 and (r["follower"], r["leader"]) not in theory_keys]

    rng = np.random.default_rng(20261214)

    # precompute per-slot matched candidate pools once
    slot_cands = {}
    for key in valid_theory:
        Lg, Fg = key.split("->")
        vF, vL = vol[Fg], vol[Lg]
        cand = [r for r in null_pool
                if 0.6 * vF <= vol[r["follower"]] <= 1.7 * vF
                and 0.6 * vL <= vol[r["leader"]] <= 1.7 * vL]
        slot_cands[key] = cand if cand else null_pool

    def mean_stat(recs, k=1):
        vals = [r[f"lag{k}"]["pc"] for r in recs
                if r[f"lag{k}"] and np.isfinite(r[f"lag{k}"]["pc"])]
        return float(np.mean(vals)) if vals else np.nan

    # aggregate: for each draw-round, pick one matched pair per theory
    # slot and average -> null distribution of the theory-set mean
    obs_mean1 = float(np.mean([theory_stats[k]["lag1_pc"]
                               for k in valid_theory]))
    obs_mean2 = float(np.nanmean([theory_stats[k]["lag2_pc"]
                                  for k in valid_theory]))
    null_means1, null_means2 = [], []
    keys = valid_theory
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

    results["null"] = {
        "n_pool_pairs": len(null_pool),
        "n_theory_pairs_tested": len(valid_theory),
        "match_rule": "follower & leader monthly vol within [0.6,1.7]x; "
                      "both directions of theory pairs excluded",
        "theory_mean_pc_lag1": round(obs_mean1, 4),
        "theory_mean_pc_lag2": round(obs_mean2, 4),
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
    # per-pair percentile vs its matched null
    for key in valid_theory:
        cand = slot_cands[key]
        null_pc1 = np.array([r["lag1"]["pc"] for r in cand])
        obs = theory_stats[key]["lag1_pc"]
        pct = float((np.sum(null_pc1 <= obs) + 1) / (len(null_pc1) + 1))
        results["null"]["per_pair"][key] = {
            "lag1_pc": round(obs, 4),
            "pctile_vs_matched_null": round(pct, 3),
            "null_median_pc": round(float(np.median(null_pc1)), 4),
            "n_null": len(cand)}

    # ------------------------------------------------ cost check ----
    # tradeable rule per theory pair at lag1: long F in month t+1 iff
    # L_ret[t] > 0. Net of COST per unit |dw|. Compare vs always-long-F.
    cost_rows = []
    for tp in results["theory_pairs"]:
        if "error" in tp:
            continue
        Lg, Fg = tp["leader"], tp["follower"]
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
        # position: 1 if x>0 else 0; turnover = |dw|
        pos = (x > 0).astype(float)
        prev = np.concatenate([[0.0], pos[:-1]])
        to = np.abs(pos - prev)
        strat = pos * y - COST * to
        # always-long-F: one entry cost at start, then hold
        always = y.copy()
        always[0] -= COST
        cost_rows.append({
            "pair": f"{Lg}->{Fg}",
            "n": len(y),
            "mean_F_next_mo_pct": round(float(y.mean()) * 100, 3),
            "signal_on_frac": round(float(pos.mean()), 3),
            "strat_gross_mo_pct": round(float((pos * y).mean()) * 100, 3),
            "strat_net_mo_pct": round(float(strat.mean()) * 100, 3),
            "always_long_net_mo_pct": round(float(always.mean()) * 100, 3),
            "edge_vs_always_net_pct": round(
                float(strat.mean() - always.mean()) * 100, 3),
            "t_strat": round(float(strat.mean() /
                                   (strat.std() / np.sqrt(len(strat)))), 2)
            if strat.std() > 0 else None})
    results["cost"] = cost_rows

    # ------------------------------------------------ earnings -----
    if not a.skip_earnings:
        results["earnings"] = earnings_test(data / a.panels, econ, G)

    # ------------------------------------------------ write --------
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "industry-linkage.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    write_md(results, out / "industry-linkage.md")
    print(json.dumps({"wrote": [str(out / "industry-linkage.json"),
                                str(out / "industry-linkage.md")]},
                     indent=2))


# ------------------------------------------------------- earnings --

def earnings_test(panel_path, econ, G):
    """Quarterly earnings-momentum lead-lag — thin coverage, descriptive.

    Leader group earnings growth (EW mean of member YoY net-profit or
    revenue growth, whichever available) in quarter q -> follower group
    stock return over quarter q+1. Only pairs where BOTH groups have >=3
    members with >=6 quarters of income statements.
    """
    if not Path(panel_path).exists():
        return {"skipped": f"missing {panel_path}"}
    recs = []
    for line in open(panel_path):
        try:
            recs.append(json.loads(line))
        except Exception:
            pass
    inc = [r for r in recs if r.get("statement") == "income_statement"
           and r.get("endDate")]
    if not inc:
        return {"skipped": "no income_statement rows"}
    df = pd.DataFrame(inc)
    # pick net_profit_parent, fall back to total_revenue
    rows = []
    for t, sub in df.groupby("ticker"):
        sub = sub.sort_values("endDate")
        npv = pd.to_numeric(sub["net_profit_parent"], errors="coerce")
        rev = pd.to_numeric(sub["total_revenue"], errors="coerce")
        val = npv.where(npv.notna(), rev)
        for (_, r), v in zip(sub.iterrows(), val):
            if np.isfinite(v):
                rows.append({"ticker": t, "endDate": r["endDate"],
                             "value": float(v)})
    if not rows:
        return {"skipped": "no usable values"}
    E = pd.DataFrame(rows).drop_duplicates(
        ["ticker", "endDate"], keep="last")
    # fiscal quarter for each filing endDate
    E["q"] = pd.PeriodIndex(pd.to_datetime(E["endDate"]), freq="Q")
    return _earnings_core(E, econ, G)


def _earnings_core(E, econ_map_symbols, G):
    ticker_grp = {}
    for t in E["ticker"].unique():
        g = econ_map_symbols.get(t)
        if g:
            ticker_grp[t] = g
    # quarterly group earnings = EW mean of member YoY growth
    piv = E.pivot_table(index="q", columns="ticker",
                        values="value", aggfunc="last").sort_index()
    yoy = piv / piv.shift(4) - 1  # ~YoY (4 quarters back)
    groups = sorted(set(ticker_grp.values()))
    g_yoy = pd.DataFrame(index=piv.index)
    g_cnt = pd.DataFrame(index=piv.index)
    for g in groups:
        cols = [t for t, gg in ticker_grp.items() if gg == g
                and t in yoy.columns]
        if not cols:
            continue
        sub = yoy[cols]
        g_yoy[g] = sub.mean(axis=1, skipna=True).where(
            sub.notna().sum(axis=1) >= 2)
        g_cnt[g] = sub.notna().sum(axis=1)
    # follower quarterly returns: compound group monthly returns within
    # each calendar quarter, indexed by quarter period
    qret = {}
    for g in groups:
        if g not in G.columns:
            continue
        parts = []
        for q, sub in G[g].groupby(G.index.to_period("Q")):
            vals = sub.dropna().values
            parts.append((q, float(np.prod(1 + vals) - 1)
                          if len(vals) else np.nan))
        qret[g] = pd.Series(dict(parts))
    Q = pd.DataFrame(qret)
    out = []
    for Lg in groups:
        for Fg in groups:
            if Lg == Fg or Lg not in g_yoy.columns \
                    or Fg not in Q.columns:
                continue
            if int(g_cnt[Lg].notna().sum()) < 6:
                continue
            # leader earnings growth in quarter q -> follower return
            # in the NEXT quarter
            rows = []
            qs = sorted(set(g_yoy.index) & set(Q.index))
            for i, q in enumerate(qs[:-1]):
                e = g_yoy.loc[q, Lg]
                qn = qs[i + 1]
                y = Q.loc[qn, Fg]
                if np.isfinite(e) and np.isfinite(y):
                    rows.append((float(e), float(y)))
            if len(rows) < 8:
                continue
            a = np.array(rows)
            c = np.corrcoef(a[:, 0], a[:, 1])[0, 1] \
                if a[:, 0].std() > 0 and a[:, 1].std() > 0 else np.nan
            out.append({"leader": Lg, "follower": Fg,
                        "n_quarters": len(rows),
                        "corr_earn_mom_vs_next_q_ret":
                            round(float(c), 4) if np.isfinite(c)
                            else None})
    # restrict to theory pairs for reporting, but compute all
    return {"note": "quarterly earnings YoY growth -> next-quarter "
                     "group return; coverage ~2021Q4-2026Q3, thin",
            "n_pairs_tested": len(out),
            "all": out,
            "theory": [r for r in out
                       if (r["leader"], r["follower"]) in
                       {(l, f) for l, f, _ in THEORY_PAIRS}]}


def write_md(res, path):
    L = []
    L.append("# Industry-cluster lead-lag backtest — 2026-12-14\n")
    L.append("Card: industry-cluster-lead-lag-backtest-does-d97b7f\n")
    m = res["meta"]
    L.append(f"Window month-ends {m['window_month_ends']}, eval from "
             f"{m['eval_start']}. Groups: {len(m['groups'])}. "
             f"Cost {m['cost']*100:.2f}%.\n")
    L.append(f"Caveat: {m['classification_caveat']}.\n")
    L.append("## Theory pairs — partial corr of leader_ret[t] with "
             "follower_ret[t+k], controlling outcome-window SET return "
             "+ follower 3m momentum\n")
    L.append("(*strict = also controls follower contemporaneous ret)")
    L.append("| pair | channel | n | raw | pc1 | pc2 | pc3 | "
             "pc1* | pc2* | t1 | mech(H4) |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for tp in res["theory_pairs"]:
        if "error" in tp:
            L.append(f"| {tp['leader']}->{tp['follower']} | "
                     f"{tp['channel']} | ERROR |")
            continue
        def pc(d, key="pc"):
            v = (d or {}).get(key)
            return None if v is None else round(v, 3)
        l1, l2, l3 = tp.get("lag1"), tp.get("lag2"), tp.get("lag3")
        s1, s2 = tp.get("lag1_strict"), tp.get("lag2_strict")
        L.append(
            f"| {tp['leader']}->{tp['follower']} | {tp['channel'][:38]} "
            f"| {l1.get('n','?') if l1 else '?'} "
            f"| {pc(l1,'raw_corr')} "
            f"| {pc(l1)} | {pc(l2)} | {pc(l3)} "
            f"| {pc(s1)} | {pc(s2)} "
            f"| {None if not l1 or l1.get('t_x') is None else round(l1['t_x'],2)} "
            f"| {tp.get('h4_mechanical')} |")
    mt = res.get("multiple_testing", {})
    L.append("\n## All-pairs screen (BH-FDR)\n")
    L.append(f"- pairs tested: {mt.get('n_pairs_tested')}, "
             f"FDR q={mt.get('fdr_q')}")
    L.append(f"- lag1 significant: {mt.get('lag1_significant')}, "
             f"lag2: {mt.get('lag2_significant')}")
    if mt.get("lag1_hits"):
        L.append(f"- lag1 hits: {', '.join(mt['lag1_hits'][:20])}")
    if mt.get("lag2_hits"):
        L.append(f"- lag2 hits: {', '.join(mt['lag2_hits'][:20])}")
    L.append("\n### lag1 top-10 by p\n")
    for d in mt.get("lag1_top10", []):
        L.append(f"- {d['pair']}: pc={d['pc']} p={d['p']}")
    nu = res.get("null", {})
    L.append("\n## Discriminating test — theory pairs vs matched "
             "random pairs\n")
    L.append(f"- theory mean pc lag1={nu.get('theory_mean_pc_lag1')} "
             f"vs null mean={nu.get('null_mean_pc_lag1',{}).get('mean')} "
             f"(emp p={nu.get('empirical_p_lag1')})")
    L.append(f"- theory mean pc lag2={nu.get('theory_mean_pc_lag2')} "
             f"vs null mean={nu.get('null_mean_pc_lag2',{}).get('mean')} "
             f"(emp p={nu.get('empirical_p_lag2')})")
    L.append(f"- null pool: {nu.get('n_pool_pairs')} pairs; match: "
             f"{nu.get('match_rule')}")
    L.append("\n| theory pair | lag1 pc | pctile vs matched null |")
    L.append("|---|---|---|")
    for k, v in (nu.get("per_pair") or {}).items():
        L.append(f"| {k} | {v['lag1_pc']} | {v['pctile_vs_matched_null']} |")
    L.append("\n## Cost check (lag1 sign-rule: long F next month iff "
             "leader_ret[t]>0)\n")
    L.append("| pair | n | F mean mo% | strat net mo% | always-long "
             "net mo% | edge% | t |")
    L.append("|---|---|---|---|---|---|---|")
    for r in res.get("cost", []):
        L.append(f"| {r['pair']} | {r['n']} | {r['mean_F_next_mo_pct']} "
                 f"| {r['strat_net_mo_pct']} | {r['always_long_net_mo_pct']}"
                 f" | {r['edge_vs_always_net_pct']} | {r['t_strat']} |")
    e = res.get("earnings", {})
    if e and not e.get("skipped"):
        L.append("\n## Earnings version (quarterly, THIN)\n")
        L.append(f"- pairs tested: {e.get('n_pairs_tested')}; "
                 f"coverage ~2021Q4-2026Q3, >=2 member reports/quarter")
        for r in e.get("theory", []):
            L.append(f"- {r['leader']}->{r['follower']}: n={r['n_quarters']}"
                     f" corr={r['corr_earn_mom_vs_next_q_ret']}")
    elif e.get("skipped"):
        L.append(f"\n## Earnings version: skipped ({e['skipped']})")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
