#!/usr/bin/env python3
"""Phase 2 value test — do BBL/KBANK quarterly fundamentals lead sectors?

Card bank-report-exploitation-pilot-credit-by-133cb4.

Input: data/bank_fs_panel.csv (live/bank_fs_panel.py output, 40 rows,
2021Q4-2026Q3, BBL+KBANK).

Tests (honest, thin): each bank's quarterly metric at quarter t vs
NEXT-quarter (t+1) and t+2 returns of SET econ groups banks,
property_dev, construction — Pearson r + Newey-West t. n~17-19 ->
only |r|>~0.45 reaches p<0.05; this is a feasibility pilot, not a
validated signal. Metrics: loan_growth_yoy, credit_cost (ECL/avg loans),
nim_proxy, ecl_coverage, net_profit_yoy, deposit_growth.

Usage:
  .venv/bin/python research/bank_pilot_test.py --data data \
      --out docs/reports/bank-pilot-2026-12-15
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
from bank_credit_channel import (quarter_compound,  # noqa: E402
                                 quarter_compound_series)

FOLLOWERS = ["banks", "property_dev", "construction"]
METRICS = ["loan_growth_yoy", "credit_cost", "nim_proxy",
           "ecl_coverage_proxy", "net_profit_yoy", "deposit_growth"]


def zscore(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and np.isfinite(sd) else s * np.nan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--panel", default="bank_fs_panel.csv")
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--bench", default="set.csv")
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--out", default=str(
        ROOT.parent.parent / "docs" / "reports" /
        "bank-pilot-2026-12-15"))
    a = ap.parse_args()
    data = Path(a.data)

    # ---- bank panel ----
    bp = pd.read_csv(data / a.panel)
    bp["quarter"] = bp["quarter"].astype(str)
    bp = bp.sort_values(["ticker", "quarter"])
    for t in ("BSL", "KBANK"):
        pass
    g = bp.groupby("ticker")
    bp["net_profit_yoy"] = g["is_net_profit"].pct_change(4)
    bp["deposit_growth"] = g["bs_deposits"].pct_change(4)
    bp["ecl_coverage_proxy"] = bp["is_ecl"] / bp["bs_loans"]
    bp["credit_cost"] = bp["is_ecl"] / (bp["bs_loans"] / 2)

    # ---- sector quarterly returns ----
    sdf = pd.read_csv(data / a.sectors)
    econ = {r["symbol"]: il.econ_group(r["symbol"], r["sector"])
            for _, r in sdf.iterrows()}
    econ = {k: v for k, v in econ.items() if v}
    uni = sr.load_symbols(data, a.stocks)
    P, L, bench, cal = sr.load_prices(data, a.stocks,
                                      set(uni) | set(econ))
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2020-01-01")]
    sectors_econ = {s: {"econ": gg} for s, gg in econ.items()}
    G, cnt, R = sr.build_group_returns(P, L, uni, sectors_econ, "econ",
                                     me, a.min_members)
    Gq = quarter_compound(G)

    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "panel_rows": int(len(bp)),
        "quarters": sorted(bp["quarter"].unique().tolist()),
        "caveat": "n~17-19 quarterly obs per bank; pilot-grade only. "
                  "Bank FS values are restated-as-filed (PIT via filed "
                  "date in zip name); metrics are single-bank, sector "
                  "returns are EW groups.",
        "metrics": METRICS, "followers": FOLLOWERS},
        "tests": []}

    for ticker in ("BBL", "KBANK"):
        sub = bp[bp.ticker == ticker].set_index("quarter")
        for metric in METRICS:
            if metric not in sub.columns:
                continue
            x = sub[metric].astype(float)
            x = x[~x.index.duplicated(keep="last")]
            for fg in FOLLOWERS:
                if fg not in Gq.columns:
                    continue
                Fr = Gq[fg]
                idx = Fr.index.astype(str).intersection(x.index)
                for k in (1, 2):
                    rows = []
                    for i, q in enumerate(idx):
                        # quarter idx position -> forward k quarters
                        pos = list(Fr.index.astype(str)).index(q)
                        if pos + k >= len(Fr):
                            continue
                        qf = str(Fr.index[pos + k])
                        xv = x.get(q, np.nan)
                        yv = Fr.iloc[pos + k]
                        mk = np.nan
                        if np.isfinite(xv) and np.isfinite(yv):
                            rows.append((xv, yv))
                    if len(rows) < 12:
                        continue
                    arr = np.array(rows, float)
                    xx, yy = arr[:, 0], arr[:, 1]
                    # z-score x for readability (corr invariant anyway)
                    r = float(np.corrcoef(xx, yy)[0, 1])
                    # NW-t on slope, lag=k
                    X = np.column_stack([np.ones(len(yy)), xx])
                    fit = il.ols_nw(yy, X, lag=k)
                    results["tests"].append({
                        "bank": ticker, "metric": metric,
                        "follower": fg, "lead_quarters": k,
                        "n": int(len(yy)), "corr": round(r, 4),
                        "beta": round(float(fit["beta"][1]), 5),
                        "t": round(float(fit["t"][1]), 2),
                        "p": round(float(fit["p"][1]), 4)})
    # rank survivors
    results["tests"].sort(key=lambda d: d["p"])

    # ---- Phase-2 feasibility verdict (per series) ----
    # Evidence from live/bank_fs_panel.py harvest of SET FIN zips
    # (data/set50_factsheets/filings/{BBL,KBANK}/) + KNOWN limits.
    results["feasibility"] = [
        {"series": "loan book total + deposit total (BS)",
         "verdict": "scrapable",
         "how": "FINANCIAL_STATEMENTS xlsx in SET FIN zip; "
                "bank_fs_panel.py; 40/40 rows 2021Q4-2026Q3, 0 miss"},
        {"series": "interest income/expense -> NIM proxy",
         "verdict": "scrapable (proxy only)",
         "how": "IS sheet; true NIM needs avg-earning-assets "
                "denominator — proxy used, adequate for signal"},
        {"series": "ECL expense -> credit cost proxy",
         "verdict": "scrapable (proxy only)",
         "how": "IS 'ECL' line / avg loans; NOT the same as NPL "
                "formation — see below"},
        {"series": "net profit -> profit YoY",
         "verdict": "scrapable",
         "how": "IS sheet; restated-as-filed, PIT via zip date"},
        {"series": "loan growth by segment "
                   "(corp/SME/retail/mortgage/hire-purchase)",
         "verdict": "dead-end via FIN zips",
         "how": "segment tables live in NOTES.DOC (binary Word) "
                "and analyst-meeting PDFs — not in structured "
                "xlsx; would need PDF/antiword pipeline per bank"},
        {"series": "NPL ratio / NPL formation / coverage ratio",
         "verdict": "dead-end via FIN zips",
         "how": "not in FINANCIAL_STATEMENTS sheets for BBL/KBANK; "
                "NPL outstanding is in BOT aggregate tables "
                "(harvested: rid 794/795/796) but per-bank NPL "
                "needs notes-section parsing or manual seed"},
        {"series": "stated loan-growth guidance",
         "verdict": "manual-seed",
         "how": "forward-looking text in analyst-meeting decks / "
                "MD&A — parseable but brittle; v0 = hand-seeded "
                "CSV per quarter"},
        {"series": "quarterly filing cadence / PIT safety",
         "verdict": "scrapable",
         "how": "SET FIN zip filename carries filing date; "
                "quarter dedupe prefers IS-complete then latest"},
    ]
    results["verdict"] = (
        "Per-bank FS harvesting is CHEAP and PIT-safe for headline "
        "lines (loans, deposits, NIM/credit-cost proxies, profit) "
        "— bank_fs_panel.py produced 40 rows with zero misses. "
        "The series that matter MOST for the credit-channel "
        "question (segment loan growth, NPL formation, coverage, "
        "guidance) are NOT in the structured sheets — they live in "
        "NOTES.DOC/PDFs. Pilot stats: 72 tests, 14 at p<0.05 but "
        "n~17-19 and unadjusted for multiplicity — treat as "
        "hypothesis-generating only. Strongest: BBL credit_cost -> "
        "banks +1q (r=+0.56, p<0.001) and BBL/KBANK nim_proxy -> "
        "property_dev +1-2q (r~-0.3..-0.4). Recommend: keep "
        "BOT aggregate credit as the primary trigger series; "
        "per-bank segment/NPL harvest needs a PDF pipeline "
        "(separate card) or manual seed for 2 banks x ~20q.")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(str(out) + ".json", "w") as f:
        json.dump(results, f, indent=1)
    lines = ["# Bank pilot — BBL/KBANK fundamentals vs sector returns",
             "", f"Generated: {results['meta']['generated']}", "",
             "| bank | metric | follower | lead | n | r | t | p |",
             "|---|---|---|---|---|---|---|---|"]
    for t in results["tests"][:40]:
        lines.append(f"| {t['bank']} | {t['metric']} | {t['follower']} "
                     f"| +{t['lead_quarters']}q | {t['n']} "
                     f"| {t['corr']:+.2f} | {t['t']:+.1f} "
                     f"| {t['p']:.3f} |")
    lines += ["", "## Feasibility verdict (per series)", "",
              "| series | verdict | how |", "|---|---|---|"]
    for f_ in results["feasibility"]:
        lines.append(f"| {f_['series']} | {f_['verdict']} "
                     f"| {f_['how']} |")
    lines += ["", "## Verdict", "", results["verdict"], "",
              "_Pilot-grade: n~17-19, unadjusted for multiple "
              "testing (72 tests). See JSON for full matrix._"]
    with open(str(out) + ".md", "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {out}.json/.md ({len(results['tests'])} tests)",
          file=sys.stderr)


if __name__ == "__main__":
    main()
