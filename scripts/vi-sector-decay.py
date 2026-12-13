#!/usr/bin/env python3
"""VI sector breakdown + 2025 decay autopsy.

Two questions on the existing TH backtest obs (no refetch):
  1. Is the score->return edge concentrated in particular sectors?
     (a sector bet wearing a factor costume = fragile)
  2. Why did the edge decay in 2025? Decompose by year: score-vs-fwd
     correlation, subscores, size (mktcap), value metrics, and market regime.

Sector map: run-2 scorecard `sector` field where present; manual
supplement (Yahoo taxonomy) for the 34 names run-2 didn't cover.
PIT note: sector is a slow-moving classification; using today's sector
for historical obs introduces minor lookahead (e.g. a company that
changed sector) but is acceptable for a concentration diagnostic.
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OBS_JSON = REPO / "docs/reports/vi-backtest-2026-12-13.json"
SCORECARD_JSON = REPO / "docs/reports/2026-12-12-vi-score-phase0-run2.json"
OUT_MD = REPO / "docs/reports/vi-sector-decay-2026-12-13.md"
OUT_JSON = REPO / "docs/reports/vi-sector-decay-2026-12-13.json"

# Manual supplement for symbols missing from the run-2 scorecard.
# Yahoo sector taxonomy, matching run-2's labels.
SECTOR_SUPPLEMENT = {
    "AAV.BK": "Industrials",          # Asia Aviation - helicopter services
    "AEONTS.BK": "Financial Services",  # AEON Thana Sinsap - consumer finance
    "BCH.BK": "Healthcare",          # Bangkok Christian Hospital
    "BCP.BK": "Financial Services",
    "BCPG.BK": "Utilities",          # Bangchak Power
    "BEM.BK": "Industrials",         # Bangkok Expressway
    "BTG.BK": "Consumer Defensive",  # Betagro - agro/food
    "BTS.BK": "Industrials",         # BTS Skytrain
    "CBG.BK": "Consumer Defensive",  # Carabao - energy drinks
    "CCET.BK": "Technology",         # Cal-Comp Electronics
    "CPAXT.BK": "Consumer Defensive",  # CP Axtra - retail (Big C/Tesco)
    "CPF.BK": "Consumer Defensive",  # Charoen Pokphand Foods
    "GUNKUL.BK": "Industrials",      # electrical cables/equipment
    "ICHI.BK": "Consumer Defensive",  # Ichitan beverages
    "JMART.BK": "Consumer Cyclical",  # Jaymart - electronics retail
    "JMT.BK": "Industrials",         # trucking/logistics
    "KCE.BK": "Technology",          # KCE Electronics PCB
    "KTC.BK": "Financial Services",  # Krungthai Card
    "MTC.BK": "Financial Services",  # Muangthai Capital microfinance
    "OSP.BK": "Consumer Defensive",  # Ospimex seafood
    "RATCH.BK": "Utilities",         # Ratch power
    "SAWAD.BK": "Financial Services",  # Srisawad microfinance
    "SCGP.BK": "Basic Materials",    # SCG Packaging
    "SINGER.BK": "Consumer Cyclical",  # Singer retail
    "SIRI.BK": "Real Estate",        # Sansiri
    "SPRC.BK": "Energy",             # Star Petroleum refinery
    "STECON.BK": "Industrials",      # construction/engineering
    "TASCO.BK": "Basic Materials",   # abrasives
    "TFG.BK": "Consumer Defensive",  # Thaifoods - poultry/pig
    "THAI.BK": "Industrials",        # Thai Airways
    "TIDLOR.BK": "Financial Services",  # Tidlor - title loans
    "TTB.BK": "Financial Services",  # TMBThanachart
    "VGI.BK": "Technology",          # Digital Ventures
    "WHAUP.BK": "Real Estate",       # WHA Ups - logistics estate
}

COMPONENTS = ["profitability", "balance_sheet", "moat", "owner", "valuation"]


def ranks(xs):
    """Average ranks, 1..n."""
    order = sorted(range(len(xs)), key=lambda i: (xs[i] is None, xs[i]))
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(pairs):
    """pairs: list of (x, y); both must be non-None."""
    if len(pairs) < 5:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return round(num / den, 3) if den else None


def load_sector_map():
    """sym -> sector: run-2 scorecard first, supplement fills gaps."""
    smap = dict(SECTOR_SUPPLEMENT)
    src = "supplement"
    if SCORECARD_JSON.exists():
        rows = json.load(open(SCORECARD_JSON)).get("results") or []
        for r in rows:
            sym = r.get("symbol")
            sec = r.get("sector")
            if sym and sec:
                smap[sym] = sec
        src = "scorecard+supplement"
    return smap, src


def quintiles_by_date(obs):
    """Assign per-date score quintile 1..5 (1=best) within TH obs."""
    by_date = defaultdict(list)
    for o in obs:
        by_date[o["date"]].append(o)
    q = {}
    for d, rows in by_date.items():
        rows = [r for r in rows if r.get("score") is not None and r.get("fwd_12") is not None]
        if len(rows) < 10:
            continue
        rows.sort(key=lambda r: -r["score"])
        n = len(rows)
        for i, r in enumerate(rows):
            q[id(r)] = min(5, int(i * 5 / n) + 1)
    return q


def sector_stats(obs, smap):
    by_sec = defaultdict(list)
    for o in obs:
        sec = smap.get(o["sym"], "Unknown")
        o = dict(o)
        o["sector"] = sec
        by_sec[sec].append(o)

    out = {}
    for sec, rows in sorted(by_sec.items(), key=lambda kv: -len(kv[1])):
        syms = sorted(set(r["sym"] for r in rows))
        pairs = [(r["score"], r["fwd_12"]) for r in rows
                 if r.get("score") is not None and r.get("fwd_12") is not None]
        # within-date median split spread (cross-sectional, >=4 obs per date)
        by_date = defaultdict(list)
        for r in rows:
            if r.get("score") is not None and r.get("fwd_12") is not None:
                by_date[r["date"]].append(r)
        spreads = []
        for d, rs in by_date.items():
            if len(rs) < 4:
                continue
            med = statistics.median(r["score"] for r in rs)
            hi = [r["fwd_12"] for r in rs if r["score"] >= med]
            lo = [r["fwd_12"] for r in rs if r["score"] < med]
            if hi and lo:
                spreads.append(statistics.mean(hi) - statistics.mean(lo))
        out[sec] = {
            "n_obs": len(rows),
            "n_syms": len(syms),
            "syms": syms,
            "mean_fwd12": round(statistics.mean(r["fwd_12"] for r in rows
                                 if r.get("fwd_12") is not None), 4),
            "spearman": spearman(pairs),
            "median_split_spread_12m": round(statistics.mean(spreads), 4) if spreads else None,
            "n_dates": len(spreads),
        }
    return out, by_sec


def decay_stats(obs):
    """Per-year decay decomposition."""
    by_year = defaultdict(list)
    for o in obs:
        by_year[o["date"][:4]].append(o)

    rows = []
    for yr in sorted(by_year):
        rs = [r for r in by_year[yr]
              if r.get("score") is not None and r.get("fwd_12") is not None]
        if len(rs) < 20:
            continue
        q = {}
        for o in rs:
            q[id(o)] = None
        # per-date quintiles restricted to this year's obs
        by_date = defaultdict(list)
        for r in rs:
            by_date[r["date"]].append(r)
        qmap = {}
        for d, drs in by_date.items():
            if len(drs) < 10:
                continue
            drs = sorted(drs, key=lambda r: -r["score"])
            for i, r in enumerate(drs):
                qmap[id(r)] = min(5, int(i * 5 / len(drs)) + 1)
        top = [r["fwd_12"] for r in rs if qmap.get(id(r)) == 1]
        bot = [r["fwd_12"] for r in rs if qmap.get(id(r)) == 5]
        pairs_score = [(r["score"], r["fwd_12"]) for r in rs]
        comp_rho = {}
        for c in COMPONENTS:
            comp_rho[c] = spearman([(r["components"].get(c), r["fwd_12"])
                                    for r in rs
                                    if isinstance(r.get("components"), dict)
                                    and r["components"].get(c) is not None])
        rows.append({
            "year": yr,
            "n_obs": len(rs),
            "n_syms": len(set(r["sym"] for r in rs)),
            "spearman_score": spearman(pairs_score),
            "q1_mean_fwd12": round(statistics.mean(top), 4) if top else None,
            "q5_mean_fwd12": round(statistics.mean(bot), 4) if bot else None,
            "q1_minus_q5": round(statistics.mean(top) - statistics.mean(bot), 4)
                            if top and bot else None,
            "mean_bench_12": round(statistics.mean(r["bench_12"] for r in rs
                                 if r.get("bench_12") is not None), 4),
            "mean_fwd12": round(statistics.mean(r["fwd_12"] for r in rs), 4),
            "comp_spearman": comp_rho,
            "spearman_mktcap": spearman([(r.get("mktcap"), r["fwd_12"])
                                         for r in rs if r.get("mktcap")]),
            "spearman_earnings_yield": spearman([(r.get("earnings_yield"), r["fwd_12"])
                                                 for r in rs if r.get("earnings_yield") is not None]),
            "spearman_pb": spearman([(-r["pb"], r["fwd_12"]) for r in rs
                                     if r.get("pb") is not None]),
        })
    return rows


def concentration(obs, qmap, smap, stats):
    """Leave-one-sector-out Q5-Q1 spread + top-quintile sector shares."""
    by_date = defaultdict(list)
    for o in obs:
        by_date[o["date"]].append(o)

    def spread(drop_sector=None):
        diffs = []
        for d, rs in by_date.items():
            rs = [r for r in rs if qmap.get(id(r)) in (1, 5)]
            if drop_sector:
                rs = [r for r in rs if smap.get(r["sym"], "Unknown") != drop_sector]
            # need all 5 quintiles for a fair cut; fall back to tagged rows
            top = [r["fwd_12"] for r in rs if qmap.get(id(r)) == 1]
            bot = [r["fwd_12"] for r in rs if qmap.get(id(r)) == 5]
            if top and bot:
                diffs.append(statistics.mean(top) - statistics.mean(bot))
        return round(statistics.mean(diffs), 4) if diffs else None

    # NOTE: quintiles were computed on the full cross-section; dropping a
    # sector only removes its members from top/bottom buckets - a fair
    # approximation for a concentration diagnostic.
    base = spread()
    loo = {}
    for sec in stats:
        if sec == "Unknown" or stats[sec]["n_syms"] < 3:
            continue
        loo[sec] = spread(sec)
    # top-quintile obs sector shares
    q1 = [o for o in obs if qmap.get(id(o)) == 1]
    shares = defaultdict(int)
    for o in q1:
        shares[smap.get(o["sym"], "Unknown")] += 1
    total = sum(shares.values()) or 1
    return {
        "baseline_q1_minus_q5": base,
        "leave_one_sector_out": loo,
        "top_quintile_sector_shares": {k: round(v / total, 3)
                                       for k, v in
                                       sorted(shares.items(), key=lambda kv: -kv[1])},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--obs", default=str(OBS_JSON))
    ap.add_argument("--out-md", default=str(OUT_MD))
    ap.add_argument("--out-json", default=str(OUT_JSON))
    args = ap.parse_args()

    obs_all = json.load(open(args.obs))["obs"]
    obs = [o for o in obs_all if o["region"] == "TH"
           and o.get("score") is not None and o.get("fwd_12") is not None]
    smap, src = load_sector_map()
    missing = sorted(set(o["sym"] for o in obs) - set(smap))
    covered = len(set(o["sym"] for o in obs) & set(smap))
    total_syms = len(set(o["sym"] for o in obs))

    sec_stats, by_sec = sector_stats(obs, smap)
    qmap = quintiles_by_date(obs)
    decay = decay_stats(obs)
    conc = concentration(obs, qmap, smap, sec_stats)

    result = {
        "generated": "2026-12-13",
        "n_th_obs": len(obs),
        "n_th_syms": total_syms,
        "sector_coverage": f"{covered}/{total_syms}",
        "sector_map_source": src,
        "unmapped_syms": missing,
        "sectors": sec_stats,
        "decay_by_year": decay,
        "concentration": conc,
    }
    Path(args.out_json).write_text(json.dumps(result, indent=2))

    # ---- markdown ----
    L = []
    L.append("# VI Sector Breakdown + 2025 Decay Autopsy — 2026-12-13\n")
    L.append(f"TH backtest obs: **{len(obs)}** across **{total_syms}** symbols. "
             f"Sector map: {src} ({covered}/{total_syms} symbols covered"
             + (f"; unmapped: {', '.join(missing)}" if missing else "") + ").\n")
    L.append("PIT note: sector classification is today's — a slow-moving attribute, "
             "minor lookahead risk only if a company changed sector historically.\n")

    L.append("## 1. Is the edge a sector bet?\n")
    L.append("| Sector | Syms | Obs | Mean fwd 12m | Spearman(score,ret) | Median-split spread |")
    L.append("|---|---|---|---|---|---|")
    for sec, s in sec_stats.items():
        L.append(f"| {sec} | {s['n_syms']} | {s['n_obs']} | "
                 f"{(s['mean_fwd12'] or 0)*100:+.1f}% | {s['spearman']} | "
                 f"{(s['median_split_spread_12m'] or 0)*100:+.1f}pp |")
    L.append("")
    L.append(f"Baseline per-date Q5−Q1 spread: **{(conc['baseline_q1_minus_q5'] or 0)*100:+.1f}pp**.\n")
    L.append("Leave-one-sector-out (spread after dropping each sector):\n")
    L.append("| Sector dropped | Q5−Q1 spread |")
    L.append("|---|---|")
    for sec, v in sorted(conc["leave_one_sector_out"].items(),
                         key=lambda kv: kv[1] if kv[1] is not None else 9):
        L.append(f"| {sec} | {(v or 0)*100:+.1f}pp |")
    L.append("\nTop-quintile obs sector shares (share of all Q1 picks):\n")
    L.append("| Sector | Share of Q1 |")
    L.append("|---|---|")
    for sec, sh in conc["top_quintile_sector_shares"].items():
        L.append(f"| {sec} | {sh*100:.0f}% |")
    L.append("")

    L.append("## 2. 2025 decay autopsy\n")
    L.append("| Year | Obs | Syms | ρ(score,fwd12) | Q1−Q5 | Bench 12m | "
             "ρ(mktcap) | ρ(earn_yield) | ρ(pb,cheap) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in decay:
        L.append(f"| {r['year']} | {r['n_obs']} | {r['n_syms']} | "
                 f"{r['spearman_score']} | {(r['q1_minus_q5'] or 0)*100:+.1f}pp | "
                 f"{(r['mean_bench_12'] or 0)*100:+.1f}% | {r['spearman_mktcap']} | "
                 f"{r['spearman_earnings_yield']} | {r['spearman_pb']} |")
    L.append("\nSubscore ρ vs fwd 12m, by year:\n")
    L.append("| Year | " + " | ".join(COMPONENTS) + " |")
    L.append("|---|" + "---|" * len(COMPONENTS))
    for r in decay:
        L.append(f"| {r['year']} | " + " | ".join(
            str(r["comp_spearman"].get(c)) for c in COMPONENTS) + " |")
    L.append("")
    Path(args.out_md).write_text("\n".join(L))
    print(f"wrote {args.out_md} + {args.out_json}")
    print(f"coverage {covered}/{total_syms}; missing={missing}")


if __name__ == "__main__":
    main()
