#!/usr/bin/env python3
"""VI mid-cap component-saturation diagnosis (card
vi-score-recalibrate-phase-0-absolute-sc-e87e5a).

Answers spec step (1) offline: WHICH Phase-0 absolute-score components
saturate for smaller asset bases, using the committed midcap150
backtest obs (docs/reports/vi-backtest-midcap150-2026-12-14.json) —
no Yahoo refetch needed. Rebuilds vi-score.py's absolute v1 score per
obs exactly as vi-paper-replay.py does (build_m + score), splits obs by
siamchart liquidity rank (core80 = rank<=80, mid70 = 81-150), and
reports per-component/per-subscore saturation, tier means, gate pass
rates, and within-tier component->fwd-return Spearman.

Owner caveat: the live replay uses a host-local insider snapshot
(data/vi-paper/owner-snapshot.json) that is gitignored and absent in
dispatch worktrees. This run passes owners={} (held_insiders=None ->
ins_s=0.3 neutral), shifting owner_alignment by at most ~4.5 total
points vs live — disclosed, and immaterial to the saturation ranking.

Usage:
    python3 scripts/trading/vi/vi-midcap-component-saturation.py \
        --backtest docs/reports/vi-backtest-midcap150-2026-12-14.json \
        --out-prefix docs/reports/vi-midcap-saturation-2026-12-25
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


viscore = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")
replay = _load("vi_paper_replay", ROOT / "scripts" / "trading" / "vi" / "vi-paper-replay.py")

WEIGHTS = {"profitability": 20, "earnings_consistency": 15,
           "balance_sheet": 20, "moat_proxies": 15,
           "owner_alignment": 10, "valuation": 20}


def subscores(m: dict) -> dict[str, float]:
    """Mirror of vi-score.score() v1 sub-terms -> {name: 0..1}.

    Duplicated deliberately: score() only returns component totals;
    saturation lives one level below. Keep in sync with
    scripts/trading/vi/vi-score.py score() scorer='v1'.
    """
    s: dict[str, float] = {}
    s["roe_s"] = viscore.sat(m.get("roe"), 0.20)
    s["roic_s"] = viscore.sat(m.get("roic"), 0.15)
    cv = m.get("op_margin_cv")
    stab_s = (1.0 / (1.0 + cv) if cv is not None else 0.3)
    s["opmargin_stab_s"] = stab_s
    frac = m.get("ni_frac_pos") or 0.0
    yrs = m.get("ni_years") or 0
    if yrs >= 3:
        depth = min(yrs / 5.0, 1.0)
        cons = min(frac * (0.7 + 0.3 * depth), 1.0)
    else:
        cons = 0.2
    s["consistency"] = cons
    nd = m.get("net_debt_ebitda")
    if nd is None:
        lev_s = 0.2
    elif nd < 1.0:
        lev_s = 1.0
    elif nd < 4.0:
        lev_s = (4.0 - nd) / 3.0
    else:
        lev_s = 0.0
    s["lev_s"] = lev_s
    cov = m.get("interest_coverage")
    s["cov_s"] = viscore.sat(cov, 5.0) if cov is not None else 0.3
    fcf_frac = m.get("fcf_frac_pos") or 0.0
    fcf_yrs = m.get("fcf_years") or 0
    s["fcf_s"] = min(fcf_frac, 1.0) if fcf_yrs >= 3 else 0.2
    capex_rev = m.get("capex_rev")
    if capex_rev is not None and capex_rev < 0.05:
        capex_term = 1.0
    elif capex_rev is not None:
        capex_term = viscore.sat(max(0.0, 0.15 - capex_rev) / 0.10, 1.0)
    else:
        capex_term = 0.3
    s["capex_term"] = capex_term
    s["has_rd_term"] = 1.0 if m.get("has_rd") else 0.4
    ins = m.get("held_insiders")
    s["ins_s"] = viscore.sat(ins, 0.30) if ins is not None else 0.3
    dy = m.get("dividend_yield")
    dy5 = m.get("div5y_avg_yield")
    div_s = 0.0
    if dy and dy > 0:
        div_s += 0.5
    if dy5 and dy5 > 0:
        div_s += 0.5
    if div_s == 0.0 and m.get("dividend_rate"):
        div_s = 0.4
    s["div_s"] = div_s
    req = viscore.REQ_YIELD.get("TH", 0.09)
    fy, ey = m.get("fcf_yield"), m.get("earnings_yield")
    yld_s = 0.0
    if fy is not None:
        yld_s = max(viscore.sat(fy, req),
                    viscore.sat(ey or 0.0, req) * 0.7)
    s["yld_s"] = yld_s
    pe = m.get("trailing_pe")
    s["pe_s"] = (viscore.sat(max(0.0, 25.0 - (pe or 99.0)) / 15.0, 1.0)
                 if pe else 0.3)
    pb = m.get("price_book")
    s["pb_s"] = (viscore.sat(max(0.0, 3.0 - (pb or 99.0)) / 2.0, 1.0)
                 if pb else 0.3)
    return s


def spearman(xs: list[float], ys: list[float]) -> float | None:
    """Average-tie Spearman; None if <3 pairs or zero variance."""
    pairs = [(x, y) for x, y in zip(xs, ys)
             if x is not None and y is not None
             and math.isfinite(x) and math.isfinite(y)]
    n = len(pairs)
    if n < 3:
        return None

    def ranks(vals):
        order = sorted(range(n), key=lambda i: vals[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while (j + 1 < n and vals[order[j + 1]] == vals[order[i]]):
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return [x / n for x in r]

    rx = ranks([p[0] for p in pairs])
    ry = ranks([p[1] for p in pairs])
    mx, my = statistics.mean(rx), statistics.mean(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        return None
    return cov / math.sqrt(vx * vy)


def pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


def dist(vals: list[float]) -> dict:
    vals = [v for v in vals if v is not None and math.isfinite(v)]
    if not vals:
        return {"n": 0}
    return {"n": len(vals), "mean": round(statistics.mean(vals), 4),
            "p10": round(pct(vals, 0.10) or 0, 4),
            "p50": round(pct(vals, 0.50) or 0, 4),
            "p90": round(pct(vals, 0.90) or 0, 4),
            "frac_ge_095": round(sum(v >= 0.95 for v in vals) / len(vals), 4),
            "frac_le_005": round(sum(v <= 0.05 for v in vals) / len(vals), 4)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", required=True)
    ap.add_argument("--out-prefix", required=True)
    ap.add_argument("--audit", default=None,
                    help="vi-midcap-universe audit JSON — its "
                         "coverage_audit.tier2_ranks_81_150.per_name "
                         "carries the 2026-12-14 liq_rank map; obs syms "
                         "absent from it were core80 (rank<=80) in the "
                         "same fetch. Preferred over re-deriving ranks "
                         "from today's siamchart zip (turnover drift).")
    ap.add_argument("--top-n", type=int, default=160,
                    help="liquidity ranks to fetch from siamchart zip "
                         "(fallback/sanity only)")
    args = ap.parse_args()

    bt = json.loads(Path(args.backtest).read_text())
    obs = bt["obs"]

    audit_rank: dict[str, int] = {}
    if args.audit:
        aud = json.loads(Path(args.audit).read_text())
        for e in (aud.get("coverage_audit", {})
                  .get("tier2_ranks_81_150", {}).get("per_name", [])):
            audit_rank[e["sym"]] = e["liq_rank"]

    # today's zip ranks — sanity/drift check only
    uni = viscore.thai_universe(args.top_n)
    today_rank = {s: i + 1 for i, s in enumerate(uni)}

    def tier_of(sym: str) -> str | None:
        if audit_rank:
            # faithful to the audit: in tier2 list -> mid70, else the
            # name was inside top-80 on 2026-12-14 -> core80
            return "mid70" if sym in audit_rank else "core80"
        r = today_rank.get(sym)
        if r is None or r > 150:
            return None
        return "core80" if r <= 80 else "mid70"

    opts = {"region": "TH", "neutral_owner": True, "gate_score": 60.0,
            "mos": True, "force_quintile": False, "cap_n": None,
            "neutral_comp": None}

    rows = []
    drift = []
    for o in obs:
        tier = tier_of(o["sym"])
        if tier is None:
            continue
        tr_today = today_rank.get(o["sym"])
        if tr_today is not None and (
                (tier == "core80") != (tr_today <= 80)):
            drift.append({"sym": o["sym"], "tier": tier,
                          "today_rank": tr_today})
        so = replay.score_obs(o, {}, opts)
        m = replay.build_m(o, {}, True)
        sub = subscores(m)
        rows.append({
            "sym": o["sym"], "date": o["date"], "tier": tier,
            "liq_rank": audit_rank.get(o["sym"], tr_today),
            "mktcap": o.get("mktcap"),
            "abs_score": so["score"], "gate": so["gate"],
            "mos": so["mos"], "iv": so["iv"],
            "fwd_3": o.get("fwd_3"), "fwd_6": o.get("fwd_6"),
            "fwd_12": o.get("fwd_12"),
            "rank_score": o.get("score"),
            "abs_comps": dict(so["components"]),
            "rank_comps": {{"consistency": "earnings_consistency",
                           "moat": "moat_proxies",
                           "owner": "owner_alignment"}.get(k, k): v
                          for k, v in (o.get("components") or {}).items()},
            "sub": sub,
            "metrics": {k: o.get(k) for k in (
                "roe", "roic", "op_margin", "gp_margin", "op_roa",
                "op_margin_cv", "gp_margin_cv", "ni_frac_pos",
                "fcf_frac_pos", "ocf_frac_pos", "ni_swing",
                "nd_ebitda", "net_debt_assets", "int_coverage",
                "capex_rev", "intangibles_assets", "nppe_assets",
                "mktcap", "earnings_yield", "fcf_yield", "pe", "pb",
                "div_yield_ttm", "div_consistency", "n_fy", "n_metrics")},
        })

    out = {"generated_at": bt.get("generated_at"),
           "source_backtest": str(args.backtest),
           "audit_map": args.audit,
           "universe_note": ("tiers from the 2026-12-14 audit liq_rank "
                             "map when --audit given (faithful to the "
                             "committed split); otherwise today's "
                             "siamchart zip ranks"),
           "rank_drift_vs_today_zip": sorted(
               {d["sym"]: d["today_rank"] for d in drift}.items()),
           "owner_note": ("owners={} -> held_insiders=None -> ins_s=0.3 "
                          "neutral; owner_alignment may differ ~<=4.5pts "
                          "from the committed replay"),
           "n_obs": len(rows), "tiers": {}}

    for tier in ("core80", "mid70"):
        tr = [r for r in rows if r["tier"] == tier]
        syms = {r["sym"] for r in tr}
        t = {"n_obs": len(tr), "n_syms": len(syms)}
        t["abs_score"] = dist([r["abs_score"] for r in tr])
        gated = [r for r in tr if r["gate"]]
        t["gate_pass_rate"] = round(len(gated) / len(tr), 4) if tr else None
        t["gate_fwd3"] = dist([r["fwd_3"] for r in gated])
        t["all_fwd3"] = dist([r["fwd_3"] for r in tr])
        t["abs_comps"] = {c: dist([r["abs_comps"].get(c) for r in tr])
                          for c in WEIGHTS}
        t["subscores"] = {s: dist([r["sub"].get(s) for r in tr])
                          for s in
                          ("roe_s", "roic_s", "opmargin_stab_s", "consistency",
                           "lev_s", "cov_s", "fcf_s", "capex_term",
                           "has_rd_term", "ins_s", "div_s", "yld_s",
                           "pe_s", "pb_s")}
        t["rank_comps"] = {c: dist([r["rank_comps"].get(c) for r in tr])
                           for c in WEIGHTS}
        t["metric_means"] = {
            k: round(statistics.mean(
                [r["metrics"][k] for r in tr
                 if isinstance(r["metrics"].get(k), (int, float))]), 4)
            for k in ("roe", "roic", "op_margin", "nd_ebitda",
                      "net_debt_assets", "int_coverage", "pe", "pb",
                      "earnings_yield", "fcf_yield", "mktcap",
                      "div_yield_ttm", "capex_rev")
            if any(isinstance(r["metrics"].get(k), (int, float))
                   for r in tr)}
        # within-tier discrimination: component/score vs fwd returns
        t["ic_fwd3"] = {
            "abs_score": spearman([r["abs_score"] for r in tr],
                                  [r["fwd_3"] for r in tr]),
            "rank_score": spearman([r["rank_score"] for r in tr],
                                   [r["fwd_3"] for r in tr]),
            **{f"abs_{c}": spearman(
                [r["abs_comps"].get(c) for r in tr],
                [r["fwd_3"] for r in tr]) for c in WEIGHTS},
            **{f"rank_{c}": spearman(
                [r["rank_comps"].get(c) for r in tr],
                [r["fwd_3"] for r in tr]) for c in WEIGHTS},
        }
        out["tiers"][tier] = t

    # pooled size-dependence of each absolute component vs mktcap
    out["mktcap_spearman_abs_comps"] = {
        c: spearman([r["abs_comps"].get(c) for r in rows],
                    [r["mktcap"] for r in rows]) for c in WEIGHTS}
    out["mktcap_spearman_subscores"] = {
        s: spearman([r["sub"].get(s) for r in rows],
                    [r["mktcap"] for r in rows])
        for s in ("roe_s", "roic_s", "lev_s", "cov_s", "fcf_s",
                  "capex_term", "yld_s", "pe_s", "pb_s", "div_s")}

    Path(args.out_prefix + ".json").write_text(
        json.dumps(out, indent=1))
    _write_md(out, args.out_prefix + ".md")
    print(f"wrote {args.out_prefix}.{{json,md}}  n_obs={len(rows)}")
    for tier in ("core80", "mid70"):
        t = out["tiers"][tier]
        print(f"{tier}: n={t['n_obs']} gate%={t['gate_pass_rate']} "
              f"score_mean={t['abs_score']['mean']}")
    return 0


def _write_md(out: dict, path: str) -> None:
    L = []
    L.append("# VI mid-cap component saturation diagnosis (2026-12-25)")
    L.append("")
    L.append("Card `vi-score-recalibrate-phase-0-absolute-sc-e87e5a`. "
             "Offline diagnosis for spec step (1): which Phase-0 "
             "absolute-score components saturate for smaller asset "
             "bases. Source: committed midcap150 backtest obs "
             "(`vi-backtest-midcap150-2026-12-14.json`), rescored with "
             "the REAL `vi-score.score()` v1 via "
             "`vi-paper-replay.build_m` — same path as the committed "
             "replay, minus the host-local insider snapshot "
             "(ins_s=0.3 neutral; see JSON `owner_note`).")
    L.append("")
    L.append("Universe tiers by siamchart turnover rank "
             "(core80 = rank<=80, mid70 = 81-150).")
    L.append("")
    for tier in ("core80", "mid70"):
        t = out["tiers"][tier]
        L.append(f"## {tier} — n={t['n_obs']} obs / {t['n_syms']} syms")
        L.append("")
        L.append(f"- abs score mean {t['abs_score']['mean']} "
                 f"(p10 {t['abs_score']['p10']}, p90 {t['abs_score']['p90']})")
        L.append(f"- gate pass (score>=60 & MOS): {t['gate_pass_rate']}"
                 f"; gated fwd_3 mean "
                 f"{(t['gate_fwd3'] or {}).get('mean')}")
        L.append("")
        L.append("| component | mean | p10 | p90 | frac>=0.95 | frac<=0.05 |")
        L.append("|---|---|---|---|---|---|")
        for c, d in t["abs_comps"].items():
            L.append(f"| {c} | {d.get('mean')} | {d.get('p10')} | "
                     f"{d.get('p90')} | {d.get('frac_ge_095')} | "
                     f"{d.get('frac_le_005')} |")
        L.append("")
        L.append("| subscore | mean | frac==1.0-ish (>=0.95) | frac<=0.05 |")
        L.append("|---|---|---|---|")
        for s, d in t["subscores"].items():
            L.append(f"| {s} | {d.get('mean')} | {d.get('frac_ge_095')} | "
                     f"{d.get('frac_le_005')} |")
        L.append("")
        ic = t["ic_fwd3"]
        L.append("within-tier Spearman vs fwd_3: "
                 + ", ".join(f"{k}={v}" for k, v in ic.items()
                             if v is not None))
        L.append("")
    L.append("## Pooled Spearman(component, mktcap)")
    L.append("")
    L.append("| component | rho |")
    L.append("|---|---|")
    for c, v in out["mktcap_spearman_abs_comps"].items():
        L.append(f"| {c} | {v} |")
    L.append("")
    L.append("| subscore | rho |")
    L.append("|---|---|")
    for s, v in out["mktcap_spearman_subscores"].items():
        L.append(f"| {s} | {v} |")
    L.append("")
    L.append("## Findings (auto-generated)")
    L.append("")
    c, m = out["tiers"]["core80"], out["tiers"]["mid70"]
    L.append(f"- abs score mean: core {c['abs_score']['mean']} vs mid "
             f"{m['abs_score']['mean']}; gate pass "
             f"{c['gate_pass_rate']} vs {m['gate_pass_rate']} "
             f"(neutral-owner approx of the audit's 8.8%/9.1%)")
    L.append("- tier gaps (mid - core component means): " + ", ".join(
        f"{k} {m['abs_comps'][k]['mean'] - c['abs_comps'][k]['mean']:+.3f}"
        for k in WEIGHTS))
    # biggest saturation differentials
    subs = ("roe_s", "roic_s", "lev_s", "cov_s", "fcf_s", "yld_s",
            "pe_s", "pb_s", "div_s", "capex_term")
    diffs = sorted(
        ((m["subscores"][s]["frac_ge_095"]
          - c["subscores"][s]["frac_ge_095"], s) for s in subs),
        reverse=True)
    L.append("- ceiling-rate gaps (frac>=0.95, mid - core): " + ", ".join(
        f"{s} {d:+.3f}" for d, s in diffs[:6]))
    L.append("- within-tier IC vs fwd_3 — mid70 abs_score "
             f"{m['ic_fwd3'].get('abs_score')}, rank_score "
             f"{m['ic_fwd3'].get('rank_score')}; core80 abs_score "
             f"{c['ic_fwd3'].get('abs_score')}")
    L.append("")
    L.append("See the JSON for full distributions. Verdict: see "
             "docs/ssot/jobs/analysis/2026-12-25-vi-midcap-"
             "saturation.yml — expansion stays closed (wontfix).")
    Path(path).write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
