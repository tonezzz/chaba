#!/usr/bin/env python3
"""SET sector LS paper ledger — forward OOS evidence for registry
candidate sector-mom12-ls (card sector-mom12-ls-paper-ledger,
2026-12-18).

Sibling of live/set_sector_paper.py (the sector-mom12 LO gated
ledger). Mark-only monthly ledger for the DECIDED dollar-neutral LS
expression — docs/reports/set-short-leg-feasibility-2026-12-18.md:

  score   : mom12 = prod(1+r)-1 over trailing 12 monthly fine-sector
            group returns (set.or.th `sector` code, ~27 groups, EW
            member returns, >=2 members) — identical to
            research/set_sector_ls.py
  pick    : top tercile LONG (+1/n per group) / bottom tercile SHORT
            (-1/n per group), dollar-neutral, monthly rebalance
  gate    : flat month when SET trailing-6m return <= 0 (always on —
            frozen rule, same regime6m convention as sector-mom12)
  members : PIT member at rebalance date + known fine sector + finite
            past-month stock return (same member rule as
            research/set_ls_short_coverage.py)
  borrow  : the SHORT leg is stock-level. A name is borrowable iff it
            is a SET100-PIT member at rebalance (SET short-sale rule
            floor) AND appears in the Bualuang SBL snapshot
            (research/set_sbl_bualuang_2026-12-04.txt, route 'sbl') or
            the TFEX SSF underlying list
            (research/set_ssf_kasikorn_2026-12-18.txt, route 'ssf').
            Snapshots are NOT point-in-time — rules_hash pins the
            exact files used so staleness is auditable.
  substit : unborrowable short names in sectors WITH borrowable
            coverage are substituted WITHIN the same bottom-tercile
            sector: the group's -1/n_bot is re-EW'd across its
            borrowable members (decided expression). Each substitution
            is recorded (unborrowed name -> sector).
            A bottom-tercile group with ZERO borrowable members is
            dropped; its members land in uncovered_names and its
            -1/n_bot in uncovered_notional (the book goes slightly
            net-long — recorded, not hidden).
            ETF fill-in (last resort in the memo) is NOT modeled —
            no sector-ETF price series exists in the lab data.
  costs   : per-leg turnover 0.15% x stock-level |dw| (base, both
            legs) + short-leg borrow financing 3.5%/yr on expressed
            short notional, accrued monthly (BORROW_ANN/12). Sensitivity
            nets also emitted: asym short-leg turnover 0.45%, borrow
            stress 5%/yr, flat 50bps turnover stress.
  bench   : SET buy-hold + EW-all-PIT monthly + the sector-mom12 LO
            gated ledger (recomputed in-run via
            set_sector_paper.run — identical methodology to the live
            ledger, so lo_* columns equal the live ledger rows).

Ledger schema — one row per rebalance month-end `date`, position
earned over (date, earn_month]:

  date, earn_month, rules_hash
  regime_up, invested, n_long_groups, n_short_groups
  long_groups, short_groups           pipe-joined sector codes
  long_holdings, short_holdings       'SYM:w' pairs, '|' joined,
                                      stock-level EW within group
  short_routes                        'SYM:sbl|SYM:ssf' per short name
  substitutions                       'SYM>GRP;...' unborrowable name
                                      -> its sector (weight moved to
                                      that sector's borrowable members)
  uncovered_names                     'SYM>GRP;...' names in dropped
                                      (zero-borrowable) sectors
  dropped_groups                      pipe-joined sectors with zero
                                      borrowable coverage
  n_substituted, borrow_coverage_raw  pre-substitution borrowable
                                      share of intended short
                                      notional (the ~70% study number)
  borrow_coverage, uncovered_notional, short_notional
                                    post-substitution expressed share
                                    of the -1 short leg
  turnover_long, turnover_short       stock-level sum|dw|, gated path
  cost_to_long, cost_to_short, cost_borrow
  port_ret_mo      gross monthly return of the expressed book
  net_mo           base net (0.15%/leg + 3.5%/yr borrow)
  net_mo_asym      short turnover 0.45% + 3.5%/yr borrow
  net_mo_borrow5   0.15%/leg + 5%/yr borrow stress
  net_mo_flat50    0.50%/leg + 3.5%/yr borrow stress
  eq, eq_asym, eq_borrow5, eq_flat50 compounded NAVs
  bench_eq, ew_eq                    benchmark NAVs
  lo_ret_mo, lo_eq, lo_invested       sector-mom12 LO gated ledger
  gross_ideal_mo                      eval-convention group spread
                                     (top EW - bot EW at group level,
                                     pre-substitution)

Rows are forward-only from --from (first eligible rebalance is the
first month-end >= --from). Run (on tony-dell, via the
set-sector-paper job, 2nd of month 07:40):

  .venv/bin/python live/set_sector_ls_paper.py --from 2026-12-18 \
      --tag sector-mom12-ls-oos

Outputs ~/set-eval/paper/ledger_sector_{tag}_mom12_regime6m.csv +
summary_sector_{tag}_mom12_regime6m.json (same convention as
set_sector_paper.py).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_sector_rotation as sr       # noqa: E402
import set_sector_paper as sp          # noqa: E402
import set_daily_gainer_v2 as g2       # noqa: E402  (load_sbl_symbols)

TURN_LONG = 0.0015                    # per unit |dw|, long leg
TURN_SHORT = 0.0015                   # base; asym variant 0.0045
TURN_SHORT_ASYM = 0.0045
TURN_STRESS = 0.005                   # flat50 stress both legs
BORROW_ANN = 0.035                    # 3.5%/yr SBL carry on short
BORROW_STRESS = 0.05                  # 5%/yr stress
SCORE_LB = 12
MIN_MEMBERS = 2
LEVEL_COL = "sector"                  # fine level — the LS primary


def sha256_12(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def rules_spec(sbl_path, ssf_path):
    """Canonical frozen-rules descriptor -> rules_hash material."""
    return {
        "script": "live/set_sector_ls_paper.py",
        "rules_version": 1,
        "score": "mom12 = prod(1+r)-1 over trailing 12 monthly "
                 "fine-sector group returns",
        "level": LEVEL_COL, "min_members": MIN_MEMBERS,
        "lookback_months": SCORE_LB,
        "pick": "top tercile LONG +1/n per group / bottom tercile "
                "SHORT -1/n per group, dollar-neutral, monthly",
        "gate": "flat when SET trailing-6m return <= 0 (always on)",
        "member_rule": "PIT member at rebalance + known fine sector + "
                       "finite past-month stock return",
        "short_eligibility": "SET100-PIT member at rebalance "
                             "(SET short-sale rule floor)",
        "borrow_snapshots": {
            "sbl": {"file": Path(sbl_path).name,
                    "sha256_12": sha256_12(sbl_path)},
            "ssf": {"file": Path(ssf_path).name,
                    "sha256_12": sha256_12(ssf_path)},
        },
        "substitution": "unborrowable short names -> same bottom-"
                        "tercile sector, weight re-EW'd across "
                        "borrowable members; zero-coverage group "
                        "dropped to uncovered_notional",
        "cost_model": {
            "turnover_long": TURN_LONG, "turnover_short": TURN_SHORT,
            "borrow_ann": BORROW_ANN,
            "sensitivities": {"asym_short_turnover": TURN_SHORT_ASYM,
                              "borrow_stress_ann": BORROW_STRESS,
                              "flat_stress_turnover": TURN_STRESS},
        },
    }


def eligible_members(uni, sectors, uni_100, d, r_past, price_cols):
    """symbol -> fine sector for basket-eligible members at rebalance d.

    Same member rule as research/set_ls_short_coverage.py: PIT member
    (SET50 u SET100) + known fine sector + has prices + finite
    past-month return. Also returns the SET100-PIT subset (the SET
    short-sale eligibility floor for the short leg).
    """
    mem = sr.members_at(uni, d)
    mem100 = sr.members_at(uni_100, d)
    out, out100 = {}, set()
    for t in mem:
        s = sectors.get(t, {}).get(LEVEL_COL)
        if not (s and s != "UNKNOWN" and t in price_cols
                and np.isfinite(r_past.get(t, np.nan))):
            continue
        out[t] = s
        if t in mem100:
            out100.add(t)
    return out, out100


def build_baskets(top, bot, mem_map, mem100, borrow):
    """Stock-level holdings for one rebalance.

    mem_map: {sym: sector} eligible members; mem100: SET100-PIT subset;
    borrow: {sym: 'sbl'|'ssf'} borrowable routes.
    Returns (long_w, short_w, routes, subs, dropped_names, dropped,
    raw_cov) — signed weight dicts, per-name borrow routes,
    substitution records 'SYM>GRP' (weight actually redistributed),
    uncovered-name records for zero-coverage groups, dropped sector
    codes, and the pre-substitution borrowable share of intended
    short notional.
    """
    by_grp = {}
    for t, g in mem_map.items():
        by_grp.setdefault(g, []).append(t)

    long_w = {}
    for g in top:
        mem = by_grp.get(g, [])
        for t in mem:
            long_w[t] = long_w.get(t, 0.0) + 1.0 / (
                len(top) * len(mem))

    short_w, routes, subs, dropped_names, dropped = {}, {}, [], [], []
    raw_cov = 0.0
    n_bot = len(bot)
    for g in bot:
        mem = by_grp.get(g, [])
        if not mem:
            continue
        borrowable = [t for t in mem
                      if t in mem100 and t in borrow]
        raw_cov += (1.0 / n_bot) * (len(borrowable) / len(mem))
        if not borrowable:
            dropped.append(g)
            for t in mem:
                if t not in mem100 or t not in borrow:
                    dropped_names.append(f"{t}>{g}")
            continue
        for t in mem:
            if t not in mem100 or t not in borrow:
                subs.append(f"{t}>{g}")
        for t in borrowable:
            short_w[t] = short_w.get(t, 0.0) - 1.0 / (
                n_bot * len(borrowable))
            routes[t] = borrow[t]
    return (long_w, short_w, routes, subs, dropped_names, dropped,
            raw_cov)


def group_realized(members, r_next):
    """EW mean of finite next-month returns over held names."""
    vals = [r_next.get(t, np.nan) for t in members]
    vals = [v for v in vals if np.isfinite(v)]
    return float(np.mean(vals)) if vals else np.nan


def fmt_holdings(w):
    return "|".join(f"{t}:{v:.6f}" for t, v in
                    sorted(w.items(), key=lambda kv: -abs(kv[1])))


def leg_turnover(prev, cur):
    return sum(abs(cur.get(s, 0.0) - prev.get(s, 0.0))
               for s in set(cur) | set(prev))


def run(G, R, ew_all, bench, me, uni, uni_100, sectors, borrow,
        start, end):
    """Monthly mark-only LS ledger rows (borrow-aware short leg)."""
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    lo = sp.run(G, ew_all, bench, me, start, end,
                score_lookback=SCORE_LB, regime6m=True)
    lo_idx = {(r["date"], r["earn_month"]): r for _, r in
              lo.iterrows()} if not lo.empty else {}
    eq = eq_a = eq_b5 = eq_f = 1.0
    prev_lw, prev_sw = {}, {}
    rows = []
    price_cols = set(R.columns)
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        sig = sr.momentum(G, d, SCORE_LB)
        tr = sr.terciles(sig) if sig is not None else None
        top, _, bot = tr if tr else ([], [], [])
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        invest = bool(top and bot) and regime_up

        long_w = short_w = {}
        routes, subs, unc_names, dropped = {}, [], [], []
        long_ret = short_ret = 0.0
        raw_cov = 0.0
        n_lnames = n_snames = n_subst = 0
        if invest:
            r_past = R.iloc[k]
            mem_map, mem100 = eligible_members(
                uni, sectors, uni_100, d, r_past, price_cols)
            long_w, short_w, routes, subs, unc_names, dropped, \
                raw_cov = build_baskets(top, bot, mem_map, mem100,
                                        borrow)
            r_next = R.iloc[k + 1]
            grp_of = {t: g for t, g in mem_map.items()}
            for g in top:
                mem = [t for t in long_w if grp_of.get(t) == g]
                if mem:
                    v = group_realized(mem, r_next)
                    long_ret += (1.0 / len(top)) * (
                        v if np.isfinite(v) else 0.0)
            n_bot = len(bot)
            for g in bot:
                mem = [t for t in short_w if grp_of.get(t) == g]
                if not mem:
                    continue
                v = group_realized(mem, r_next)
                short_ret += (-1.0 / n_bot) * (
                    v if np.isfinite(v) else 0.0)
            n_lnames, n_snames = len(long_w), len(short_w)
            n_subst = len(subs)
        port_gross = (long_ret + short_ret) if invest else 0.0

        to_l = leg_turnover(prev_lw, long_w)
        to_s = leg_turnover(prev_sw, short_w)
        prev_lw, prev_sw = long_w, short_w

        short_notional = sum(abs(w) for w in short_w.values())
        cost_borrow = (BORROW_ANN / 12.0) * short_notional \
            if invest else 0.0
        cost_borrow5 = (BORROW_STRESS / 12.0) * short_notional \
            if invest else 0.0

        net_mo = port_gross - TURN_LONG * to_l - TURN_SHORT * to_s \
            - cost_borrow
        net_a = port_gross - TURN_LONG * to_l \
            - TURN_SHORT_ASYM * to_s - cost_borrow
        net_b5 = port_gross - TURN_LONG * to_l - TURN_SHORT * to_s \
            - cost_borrow5
        net_f = port_gross - TURN_STRESS * (to_l + to_s) - cost_borrow
        eq *= 1 + net_mo
        eq_a *= 1 + net_a
        eq_b5 *= 1 + net_b5
        eq_f *= 1 + net_f

        nxt = G.loc[dn]
        tv = [nxt[g] for g in top if np.isfinite(nxt.get(g, np.nan))]
        bv = [nxt[g] for g in bot if np.isfinite(nxt.get(g, np.nan))]
        ideal = (float(np.mean(tv)) - float(np.mean(bv))) \
            if invest and tv and bv else 0.0

        lrow = lo_idx.get((str(d.date()), str(dn.date())), {})
        rows.append(dict(
            date=str(d.date()), earn_month=str(dn.date()),
            regime_up=int(regime_up), invested=int(invest),
            n_long_groups=len(top), n_short_groups=len(bot),
            n_long_names=n_lnames, n_short_names=n_snames,
            long_groups="|".join(top), short_groups="|".join(bot),
            long_holdings=fmt_holdings(long_w),
            short_holdings=fmt_holdings(short_w),
            short_routes="|".join(f"{t}:{r}" for t, r in
                                  sorted(routes.items())),
            substitutions=";".join(subs),
            uncovered_names=";".join(unc_names),
            dropped_groups="|".join(dropped),
            n_substituted=n_subst,
            borrow_coverage_raw=round(raw_cov, 6) if invest else 0.0,
            borrow_coverage=round(short_notional, 6),
            uncovered_notional=round(1.0 - short_notional, 6)
            if invest else 0.0,
            short_notional=round(short_notional, 6),
            turnover_long=round(to_l, 4),
            turnover_short=round(to_s, 4),
            cost_to_long=round(TURN_LONG * to_l, 6),
            cost_to_short=round(TURN_SHORT * to_s, 6),
            cost_borrow=round(cost_borrow, 6),
            port_ret_mo=round(port_gross, 6),
            net_mo=round(net_mo, 6),
            net_mo_asym=round(net_a, 6),
            net_mo_borrow5=round(net_b5, 6),
            net_mo_flat50=round(net_f, 6),
            eq=round(eq, 6), eq_asym=round(eq_a, 6),
            eq_borrow5=round(eq_b5, 6), eq_flat50=round(eq_f, 6),
            gross_ideal_mo=round(ideal, 6),
            lo_ret_mo=lrow.get("port_ret_mo"),
            lo_eq=lrow.get("eq"), lo_invested=lrow.get("invested"),
            _bench_r=float(bench.loc[dn] / bench.loc[d] - 1),
            _ew_r=(float(ew_all.get(dn, np.nan))
                   if np.isfinite(ew_all.get(dn, np.nan)) else 0.0),
        ))
    if not rows:
        return pd.DataFrame(rows)
    df = pd.DataFrame(rows)
    # benchmark NAVs compounded over the same row set
    beq = eweq = 1.0
    b_eq, e_eq = [], []
    for _, r in df.iterrows():
        beq *= 1 + r["_bench_r"]
        eweq *= 1 + r["_ew_r"]
        b_eq.append(round(beq, 6))
        e_eq.append(round(eweq, 6))
    df["bench_eq"] = b_eq
    df["ew_eq"] = e_eq
    return df.drop(columns=["_bench_r", "_ew_r"])


def perf(eqs):
    eqs = pd.Series(eqs).astype(float)
    dr = eqs.pct_change().dropna()
    return {
        "total_ret_pct": round((eqs.iloc[-1] - 1) * 100, 2),
        "sharpe_mo": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--sbl", default=str(
        ROOT / "research" / "set_sbl_bualuang_2026-12-04.txt"))
    ap.add_argument("--ssf", default=str(
        ROOT / "research" / "set_ssf_kasikorn_2026-12-18.txt"))
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="sector-mom12-ls-oos")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    a = ap.parse_args()
    data = Path(a.data)

    spec = rules_spec(a.sbl, a.ssf)
    rules_hash = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]

    sectors = {}
    for _, r in pd.read_csv(data / a.sectors).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}

    # PIT membership split by index — short-sale floor needs SET100
    uni_all, uni_100 = {}, {}
    for r in sr.sc.load_pit(data / a.pit):
        if r["index"] == "SET50":
            uni_all.setdefault(r["symbol"], []).append(
                (r["valid_from"], r["valid_to"]))
        elif r["index"] == "SET100":
            uni_100.setdefault(r["symbol"], []).append(
                (r["valid_from"], r["valid_to"]))
            uni_all.setdefault(r["symbol"], []).append(
                (r["valid_from"], r["valid_to"]))

    borrow = {}
    for t in g2.load_sbl_symbols(a.sbl):
        borrow[t] = "sbl"
    for t in g2.load_sbl_symbols(a.ssf):
        borrow.setdefault(t, "ssf")

    want = set(uni_all) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]
    G, cnt, R = sr.build_group_returns(
        P, L, uni_all, sectors, LEVEL_COL, me, MIN_MEMBERS)
    ew_all = sr.ew_all_monthly(R, uni_all, me)

    led = run(G, R, ew_all, bench, me, uni_all, uni_100, sectors,
              borrow, a.start, a.end or str(me[-1].date()))
    if led.empty:
        print(json.dumps({"tag": a.tag, "note": "no rows"}))
        return
    led.insert(2, "rules_hash", rules_hash)
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = f"{a.tag}_mom{SCORE_LB}_regime6m"
    led.to_csv(OUT / f"ledger_sector_{suffix}.csv", index=False)

    eqs = led["eq"].astype(float)
    yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    invested = led["invested"] == 1
    s = {
        "strategy": "fine-sector mom12 dollar-neutral LS, gated "
                    "regime6m, borrow-aware stock-level short leg",
        "rules_hash": rules_hash,
        "rules": spec,
        "borrow_snapshots": {
            "sbl": {"file": Path(a.sbl).name,
                    "sha256_12": sha256_12(a.sbl),
                    "n_symbols": len(g2.load_sbl_symbols(a.sbl))},
            "ssf": {"file": Path(a.ssf).name,
                    "sha256_12": sha256_12(a.ssf),
                    "n_symbols": len(g2.load_sbl_symbols(a.ssf))},
        },
        "cost_model": spec["cost_model"],
        "window": [led["date"].iloc[0], led["earn_month"].iloc[-1]],
        "n_months": int(len(led)),
        "invested_months": int(led["invested"].sum()),
        "borrow_coverage_raw_mean": round(
            float(led.loc[invested, "borrow_coverage_raw"].mean()), 4)
        if invested.any() else None,
        "borrow_coverage_mean": round(
            float(led.loc[invested, "borrow_coverage"].mean()), 4)
        if invested.any() else None,
        "uncovered_notional_mean": round(
            float(led.loc[invested, "uncovered_notional"].mean()), 4)
        if invested.any() else None,
        "months_with_dropped_groups": int(
            (led["dropped_groups"].fillna("") != "").sum()),
        "total_substitutions": int(led["n_substituted"].sum()),
        "perf": {k: perf(led[c]) for k, c in (
            ("base", "eq"), ("asym", "eq_asym"),
            ("borrow5", "eq_borrow5"), ("flat50", "eq_flat50"))},
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1]
            / led["bench_eq"].iloc[0] - 1) * 100, 2),
        "ew_ret_pct": round(float(
            led["ew_eq"].iloc[-1]
            / led["ew_eq"].iloc[0] - 1) * 100, 2),
        "lo_gated_ret_pct": round(float(
            led["lo_eq"].iloc[-1]
            / led["lo_eq"].iloc[0] - 1) * 100, 2)
        if led["lo_eq"].notna().any() else None,
        "cagr_pct": round((eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "tag": a.tag,
    }
    with open(OUT / f"summary_sector_{suffix}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2, default=str)[:6000])


if __name__ == "__main__":
    main()
