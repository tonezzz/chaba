#!/usr/bin/env python3
"""SET sector-LS short-leg borrow coverage — card set-short-leg-feasibility.

Follow-up to set-ls-expression-feasibility-2026-12-15.md (OPS-2618) and
set_daily_gainer_v2.py (OPS-2638). The LS eval is sector-level; this
script prices the SHORT leg at single-name level:

For every monthly rebalance where the regime6m gate is UP, take the
bottom-tercile fine-sector groups (mom12 signal, identical to
set_sector_ls.py), map each group to its eligible member stocks EW
(same eligibility as the group return: PIT member, known sector,
live <=45d, finite monthly return), and measure what fraction of the
short notional is actually borrowable:

  - SET100-PIT membership at the rebalance date (SET's own
    short-sale eligibility rule for common stocks — the hard floor)
  - Bualuang Securities SBL allowable-list snapshot 2026-12-04
    (research/set_sbl_bualuang_2026-12-04.txt — broker borrow list,
    NOT point-in-time; optimistic upper bound on availability)

Also reports basket sizes, unique names, and per-month coverage
distribution. Long leg is not analyzed (cash equities, no borrow).

Usage (worktree with data/ rsynced from tony-dell exec checkout):
  python3 research/set_ls_short_coverage.py --from 2007-01-01 \
      --out /tmp/ls-coverage
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_sector_rotation as sr       # noqa: E402
import set_daily_gainer_v2 as g2       # noqa: E402  (load_sbl_symbols)

LOOKBACK = 12
LEVEL_COL = "sector"                  # fine level — the LS primary


def group_members_at(uni, sectors, d, live_cols):
    """symbol -> fine-sector for PIT members with a known sector."""
    mem = sr.members_at(uni, d)
    out = {}
    for t in mem:
        s = sectors.get(t, {}).get(LEVEL_COL)
        if s and s != "UNKNOWN" and t in live_cols:
            out[t] = s
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--sbl",
                    default=str(ROOT / "research"
                                / "set_sbl_bualuang_2026-12-04.txt"))
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    data = Path(a.data)

    sectors = {}
    for _, r in pd.read_csv(data / a.sectors).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}

    # PIT membership split by index (SET50 u SET100 = whole eval
    # universe; SET100-only mask = the short-sale eligibility floor)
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

    want = set(uni_all) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[(me >= pd.Timestamp("2005-01-01"))]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]

    # SET trailing-6m momentum at rebalance month-ends (regime gate)
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)], index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1

    G, cnt, R = sr.build_group_returns(
        P, L, uni_all, sectors, LEVEL_COL, me, a.min_members)
    sbl = g2.load_sbl_symbols(a.sbl)

    rows = []
    me_list = list(G.index)
    for k in range(len(me_list) - 1):
        d = me_list[k]
        if d < pd.Timestamp(a.start):
            continue
        sig = sr.momentum(G, d, LOOKBACK)
        if sig is None:
            continue
        tr = sr.terciles(sig)
        if tr is None:
            continue
        top, mid, bot = tr
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        grp_of = group_members_at(uni_all, sectors, d, set(P.columns))
        # eligible members contributing to each group's return
        sub = R.iloc[k]
        n_bot = len(bot)
        short_w = {}          # symbol -> weight (sums to -1 over book)
        for grp in bot:
            members = [t for t, gg in grp_of.items()
                       if gg == grp and t in R.columns
                       and np.isfinite(sub.get(t, np.nan))]
            if not members:
                continue
            for t in members:
                short_w[t] = short_w.get(t, 0.0) - 1.0 / (
                    n_bot * len(members))
        if not short_w:
            continue
        mem100 = sr.members_at(uni_100, d)
        tot = sum(abs(w) for w in short_w.values())
        cov_sbl = sum(abs(w) for t, w in short_w.items() if t in sbl)
        cov_100 = sum(abs(w) for t, w in short_w.items() if t in mem100)
        rows.append(dict(
            date=str(d.date()), regime_up=regime_up,
            n_bot_groups=n_bot, n_names=len(short_w),
            names="|".join(sorted(short_w)),
            short_notional=round(tot, 4),
            sbl_coverage=round(cov_sbl / tot, 4) if tot else None,
            set100_coverage=round(cov_100 / tot, 4) if tot else None,
            sbl_names=sum(1 for t in short_w if t in sbl),
            uncovered_names=sorted(
                t for t in short_w
                if t not in sbl and t not in mem100)[:20],
        ))

    df = pd.DataFrame(rows)
    res = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "card": "set-short-leg-feasibility",
        "signal": f"fine-sector mom{LOOKBACK}, bottom-tercile EW",
        "member_rule": "PIT member + known sector + live<=45d + "
                       "finite monthly return (group-return eligible)",
        "weighting": "group -1/n_bot split EW across eligible members",
        "sbl_source": "Bualuang SBL list 2026-12-04 snapshot "
                      "(NOT PIT — optimistic upper bound)",
        "window": [a.start, a.end or str(me[-1].date())],
    }}
    if df.empty:
        res["error"] = "no rows"
    else:
        up = df[df["regime_up"]]
        res["all_months"] = {
            "n": int(len(df)),
            "sbl_coverage_mean": round(float(df["sbl_coverage"].mean()), 4),
            "sbl_coverage_median": round(
                float(df["sbl_coverage"].median()), 4),
            "set100_coverage_mean": round(
                float(df["set100_coverage"].mean()), 4),
            "avg_names": round(float(df["n_names"].mean()), 1),
        }
        res["regime_up_months"] = {
            "n": int(len(up)),
            "window": [up["date"].min(), up["date"].max()],
            "sbl_coverage_mean": round(float(up["sbl_coverage"].mean()), 4),
            "sbl_coverage_median": round(
                float(up["sbl_coverage"].median()), 4),
            "sbl_coverage_p10": round(
                float(up["sbl_coverage"].quantile(0.10)), 4),
            "set100_coverage_mean": round(
                float(up["set100_coverage"].mean()), 4),
            "avg_names": round(float(up["n_names"].mean()), 1),
            "pct_months_sbl_lt50": round(
                float((up["sbl_coverage"] < 0.5).mean()), 3),
            "pct_months_sbl_lt30": round(
                float((up["sbl_coverage"] < 0.3).mean()), 3),
            "pct_months_zero_sbl": round(
                float((up["sbl_coverage"] == 0).mean()), 3),
        }
        # name frequency in bottom-tercile baskets (regime-up only)
        freq = {}
        for _, r in up.iterrows():
            for t in r["names"].split("|"):
                freq[t] = freq.get(t, 0) + 1
        res["name_stats"] = {
            "unique_names_regime_up": len(freq),
            "names_in_>=25pct_months": sum(
                1 for v in freq.values()
                if v >= 0.25 * len(up)),
            "top20_by_frequency": sorted(
                freq.items(), key=lambda kv: -kv[1])[:20],
        }
        # worst-coverage months
        res["worst_months"] = up.nsmallest(
            10, "sbl_coverage")[
            ["date", "n_bot_groups", "n_names", "sbl_coverage",
             "set100_coverage"]].to_dict("records")
        res["monthly"] = up[["date", "n_bot_groups", "n_names",
                             "sbl_coverage", "set100_coverage",
                             "sbl_names"]].to_dict("records")

    out = Path(a.out) if a.out else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
        (out / "set-ls-short-coverage-2026-12-18.json").write_text(
            json.dumps(res, indent=2, default=str))
        df.to_csv(out / "set-ls-short-coverage-monthly.csv", index=False)
        print("wrote", out)
    print(json.dumps({k: v for k, v in res.items() if k != "monthly"},
                     indent=2, default=str)[:8000])


if __name__ == "__main__":
    main()
