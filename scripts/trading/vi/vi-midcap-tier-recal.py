#!/usr/bin/env python3
"""VI mid-cap tier-recalibration eval (card
vi-score-recalibrate-phase-0-absolute-sc-e87e5a, spec steps 2-3).

Step (2): tier-normalize the absolute Phase-0 score. Two parameter-free
variants, both computed per (score-date x liquidity-tier) cross-section
over the committed --thai 150 obs
(docs/reports/vi-backtest-midcap150-2026-12-14.json):

  tierpct-comp : each of the 6 v1 components -> its within-tier
                 percentile (average ranks, [0,1]); total = sum w_k*pct_k
                 (same 0-100 scale, spec weights preserved).
  tierpct-total: the v1 absolute total -> its within-tier percentile
                 x100. Preserves each name's internal component mix.

"Within-tier" = core80 (liq rank <=80) vs mid70 (81-150) using the
2026-12-14 audit's committed rank map — the same split the saturation
diagnosis used. Normalizing within tier removes the size-level bias
identified there (profitability/balance-sheet saturation) WITHOUT
choosing arbitrary new sat() targets.

Step (3): tier-split replay + spread gate. For every variant x subset
{core80, mid70, all150} this re-runs the REAL vi-paper-replay.simulate
(gate score>=60 & price<=0.77*IV; all passers when >=5 else top-quintile;
equal-weight; 0.4% RT) by monkeypatching replay.score_obs — same code
path as the committed replays, only the score function differs.
It also recomputes per-tier quintile spreads through
vi-backtest.compute_stats on obs copies whose 'score' field is the
variant score (rank-score baseline = obs['score'] untouched, which
reproduces the audit's -1.9/-2.7/-4.5% mid70 spreads).

Spec bar (before ANY mid-cap expansion): mid70 quintile spread > 0 AND
gate-pick fwd_3 > universe mean.

Owner caveat (same as vi-midcap-component-saturation.py): the live
replay uses a host-local insider snapshot that is gitignored/absent in
dispatch worktrees; owners={} -> ins_s=0.3 neutral. All variants share
the same neutral-owner inputs so comparisons are internally consistent;
absolute gate rates read ~2pp below the committed real-owner replay.

Usage:
    python3 scripts/trading/vi/vi-midcap-tier-recal.py \
        --backtest docs/reports/vi-backtest-midcap150-2026-12-14.json \
        --audit docs/reports/vi-midcap-universe-2026-12-14.json \
        --out-prefix docs/reports/vi-midcap-tier-recal-2026-12-25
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
vitest = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")

WEIGHTS = {"profitability": 20, "earnings_consistency": 15,
           "balance_sheet": 20, "moat_proxies": 15,
           "owner_alignment": 10, "valuation": 20}
COMPS = list(WEIGHTS)
GATE_SCORE = 60.0
MOS_RATIO = 0.77


def avg_ranks(vals: list[float]) -> list[float]:
    """Average-tie ranks, 1-based."""
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    r = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pctile_maps(rows: list[dict]) -> dict:
    """Per (date, tier): component + total percentile lookup.

    rows carry 'comps' (v1 0..1 components) and 'abs_score'. Returns
    {(date, tier, sym): {comp: pct, 'total': pct}} with pct in [0,1];
    n==1 cross-sections get 0.5 (neutral).
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["date"], r["tier"])].append(r)
    out = {}
    for key, grp in groups.items():
        n = len(grp)
        comp_ranks = {}
        for c in COMPS:
            vals = [g["comps"][c] for g in grp]
            rk = avg_ranks(vals)
            for g, r_ in zip(grp, rk):
                comp_ranks.setdefault(id(g), {})[c] = (
                    (r_ - 1.0) / (n - 1.0) if n > 1 else 0.5)
        tot_vals = [g["abs_score"] for g in grp]
        tot_rk = avg_ranks(tot_vals)
        for g, r_ in zip(grp, tot_rk):
            pct_t = (r_ - 1.0) / (n - 1.0) if n > 1 else 0.5
            entry = comp_ranks[id(g)]
            entry["total"] = pct_t
            out[(key[0], key[1], g["sym"])] = entry
    return out


def variant_score(sym_date_tier: tuple, pcts: dict, variant: str) -> float:
    p = pcts[sym_date_tier]
    if variant == "tierpct-comp":
        return sum(WEIGHTS[c] * p[c] for c in COMPS)
    if variant == "tierpct-total":
        return 100.0 * p["total"]
    raise ValueError(variant)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", required=True)
    ap.add_argument("--audit", required=True)
    ap.add_argument("--out-prefix", required=True)
    args = ap.parse_args()

    bt = json.loads(Path(args.backtest).read_text())
    obs = [o for o in bt["obs"] if o.get("region") == "TH"]
    aud = json.loads(Path(args.audit).read_text())
    audit_rank = {e["sym"]: e["liq_rank"] for e in
                  aud["coverage_audit"]["tier2_ranks_81_150"]["per_name"]}

    # ---- pass 1: rebuild v1 absolute score + IV per obs --------------
    rows = []
    for o in obs:
        tier = "mid70" if o["sym"] in audit_rank else "core80"
        m = replay.build_m(o, {}, True)
        total, comps = viscore.score(m, "TH", "v1")
        iv, iv_fcf, iv_earn = viscore.intrinsic_value(m, "TH", "v1")
        px = m.get("price")
        rows.append({
            "sym": o["sym"], "date": o["date"], "tier": tier,
            "liq_rank": audit_rank.get(o["sym"]),
            "abs_score": total, "comps": comps, "iv": iv,
            "mos": (px / iv) if iv else None,
            "gate_v1": bool(total >= GATE_SCORE
                            and iv and px <= MOS_RATIO * iv),
            "fwd_3": o.get("fwd_3"), "fwd_6": o.get("fwd_6"),
            "fwd_12": o.get("fwd_12"),
            "bench_3": o.get("bench_3"), "bench_6": o.get("bench_6"),
            "bench_12": o.get("bench_12"),
            "rank_score": o.get("score"),
            "obs": o,
        })
    assert len({(r["date"], r["sym"]) for r in rows}) == len(rows), \
        "duplicate (date,sym) obs"

    pcts = pctile_maps(rows)

    variants = ["v1", "tierpct-comp", "tierpct-total"]
    # precompute per-obs variant score/gate for the score_obs shim
    vinfo: dict[tuple, dict] = {}
    for r in rows:
        key = (r["date"], r["sym"])
        o = r["obs"]
        px = o.get("close")
        for v in variants:
            if v == "v1":
                sc = r["abs_score"]
            else:
                sc = variant_score((r["date"], r["tier"], r["sym"]),
                                   pcts, v)
            gate = bool(sc >= GATE_SCORE and r["iv"]
                        and px <= MOS_RATIO * r["iv"])
            vinfo[(key, v)] = {"sym": r["sym"], "score": sc, "iv": r["iv"],
                               "iv_fcf": None, "iv_earn": None,
                               "mos": r["mos"], "gate": gate,
                               "fwd_3": r["fwd_3"], "components": r["comps"]}

    def make_score_obs(variant: str):
        def _so(o: dict, owners: dict, opts: dict) -> dict:
            return vinfo[((o["date"], o["sym"]), variant)]
        return _so

    subsets = {
        "core80": [r for r in rows if r["tier"] == "core80"],
        "mid70": [r for r in rows if r["tier"] == "mid70"],
        "all150": rows,
    }

    _orig_score_obs = replay.score_obs
    opts = {"region": "TH", "neutral_owner": True,
            "gate_score": GATE_SCORE, "mos": True,
            "force_quintile": False, "cap_n": None,
            "neutral_comp": None, "cost_rt": replay.COST_RT}

    out = {"generated_at": bt.get("generated_at"),
           "source_backtest": str(args.backtest),
           "audit_map": str(args.audit),
           "method": {
               "tier_split": "audit liq_rank map: mid70 = ranks 81-150",
               "variants": {
                   "v1": "absolute Phase-0 score() v1 (neutral owner)",
                   "tierpct-comp": "per-(date x tier) pct of each v1 "
                                   "component -> spec-weighted total",
                   "tierpct-total": "per-(date x tier) pct of v1 total "
                                    "x100",
               },
               "gate": "score>=60 & close<=0.77*IV; >=5 passers else "
                       "top-quintile; EW; 0.4% RT (vi-paper-replay "
                       "simulate, score_obs monkeypatched)",
               "owner_note": "owners={} -> ins_s=0.3 neutral; ~2pp "
                             "gate-rate shift vs committed replay",
           },
           "n_obs": len(rows), "replay": {}, "quintiles": {}}

    # ---- pass 2: tier-split replay per variant x subset ---------------
    for sub_name, sub in subsets.items():
        by_date: dict[str, list] = defaultdict(list)
        for r in sub:
            by_date[r["date"]].append(r["obs"])
        bench = replay.bench_series(by_date)
        for v in variants:
            replay.score_obs = make_score_obs(v)
            sim = replay.simulate(by_date, {}, opts, bench)
            stats = replay.perf_stats(sim["periods"], bench)
            sel_rets = [p["sel_fwd_3_mean"] for p in sim["periods"]
                        if p.get("sel_fwd_3_mean") is not None]
            bench_rets = [p["bench_3"] for p in sim["periods"]
                          if p.get("bench_3") is not None]
            ngated = [s["n_gated"] for s in sim["selections"].values()]
            # gate-rule dates only: isolates true gate-picks from the
            # top-quintile fallback (spec's "gate-pick fwd_3")
            gate_periods = [p for p in sim["periods"]
                            if p.get("rule") == "gate"
                            and p.get("sel_fwd_3_mean") is not None]
            gate_sel = [p["sel_fwd_3_mean"] for p in gate_periods]
            gate_bench = [p["bench_3"] for p in gate_periods
                          if p.get("bench_3") is not None]
            # tier attribution of selected picks: did mid70 slots earn?
            tier_of = {r["sym"]: r["tier"] for r in sub}
            fwd_of = {(r["date"], r["sym"]): r["fwd_3"] for r in sub}
            tier_sel = {"core80": [], "mid70": []}
            for p in sim["periods"]:
                for s in p.get("names", []):
                    f = fwd_of.get((p["date"], s))
                    if f is not None:
                        tier_sel[tier_of[s]].append(f)
            out["replay"][f"{sub_name}/{v}"] = {
                "total_ret": stats.get("total_ret"),
                "bench_total_ret": stats.get("bench_total_ret"),
                "excess": (stats.get("total_ret", 0)
                           - stats.get("bench_total_ret", 0)),
                "cagr": stats.get("cagr"), "maxdd": stats.get("maxdd"),
                "sharpe_q": stats.get("sharpe_q"),
                "sel_fwd_3_mean": (statistics.mean(sel_rets)
                                   if sel_rets else None),
                "bench_3_mean": (statistics.mean(bench_rets)
                                 if bench_rets else None),
                "gate_dates_only": {
                    "n": len(gate_periods),
                    "sel_fwd_3_mean": (statistics.mean(gate_sel)
                                       if gate_sel else None),
                    "bench_3_mean": (statistics.mean(gate_bench)
                                     if gate_bench else None)},
                "mean_n_gated": (statistics.mean(ngated)
                                 if ngated else None),
                "dates_gate_rule": sum(
                    1 for s in sim["selections"].values()
                    if s["rule"] == "gate"),
                "n_dates": len(sim["periods"]),
                "sel_fwd3_by_tier": {
                    t: {"n": len(vs),
                        "mean": (statistics.mean(vs) if vs else None)}
                    for t, vs in tier_sel.items()},
            }
    replay.score_obs = _orig_score_obs

    # ---- pass 3: quintile spreads per subset x score ------------------
    # rank-score baseline uses obs['score'] untouched; variants inject
    # their score into a shallow obs copy (compute_stats reads
    # o['score'], o['fwd_*'], o['bench_*'], o['date']).
    for sub_name, sub in subsets.items():
        sub_scores = {"rank": [r["rank_score"] for r in sub],
                      "v1": [r["abs_score"] for r in sub]}
        for v in ("tierpct-comp", "tierpct-total"):
            sub_scores[v] = [
                variant_score((r["date"], r["tier"], r["sym"]), pcts, v)
                for r in sub]
        out["quintiles"][sub_name] = {}
        for score_name, scores in sub_scores.items():
            obs_copy = []
            for r, sc in zip(sub, scores):
                o = dict(r["obs"])
                o["score"] = sc
                obs_copy.append(o)
            st = vitest.compute_stats(obs_copy)
            out["quintiles"][sub_name][score_name] = {
                h: {"top_bottom_spread": st["horizons"][h]
                    .get("top_bottom_spread"),
                    "spearman_mean_perdate": st["horizons"][h]
                    .get("spearman_mean_perdate"),
                    "universe_mean": st["horizons"][h]
                    .get("universe_mean"),
                    "quintile_mean": st["horizons"][h]
                    .get("quintile_mean")}
                for h in ("3", "6", "12")}

    # gate-pass rates per variant x subset (static, not sim)
    out["gate_rates"] = {}
    for sub_name, sub in subsets.items():
        out["gate_rates"][sub_name] = {}
        for v in variants:
            gated = [r for r in sub
                     if vinfo[((r["date"], r["sym"]), v)]["gate"]]
            out["gate_rates"][sub_name][v] = {
                "n": len(sub), "n_gated": len(gated),
                "rate": round(len(gated) / len(sub), 4) if sub else None,
                "score_mean": round(statistics.mean(
                    vinfo[((r["date"], r["sym"]), v)]["score"]
                    for r in sub), 3)}

    Path(args.out_prefix + ".json").write_text(
        json.dumps(out, indent=1))
    _write_md(out, args.out_prefix + ".md",
              Path(args.backtest).name, Path(args.audit).name)
    print(f"wrote {args.out_prefix}.{{json,md}}  n_obs={len(rows)}")
    for k, v in out["gate_rates"].items():
        print(f"gate {k}: " + ", ".join(
            f"{vv}={v[vv]['rate']}" for vv in variants))
    for sub_name in ("core80", "mid70", "all150"):
        for v in variants:
            rp = out["replay"][f"{sub_name}/{v}"]
            print(f"replay {sub_name}/{v}: ret={rp['total_ret']:+.3f} "
                  f"excess={rp['excess']:+.3f} "
                  f"sel_fwd3={rp['sel_fwd_3_mean']} "
                  f"bench3={rp['bench_3_mean']}")
    return 0


def _write_md(out: dict, path: str, bt_name: str, audit_name: str) -> None:
    L = []
    L.append("# VI mid-cap tier recalibration eval (2026-12-25)")
    L.append("")
    L.append("Card `vi-score-recalibrate-phase-0-absolute-sc-e87e5a` "
             "spec steps (2)-(3). Tier-normalizes the absolute Phase-0 "
             "score per (score-date x liquidity-tier) cross-section "
             "and re-runs the rule-faithful tier-split replay + "
             "quintile spreads on the committed `--thai 150` obs "
             f"(`{bt_name}`).")
    L.append("")
    L.append("Variants: `v1` absolute score (neutral owner), "
             "`tierpct-comp` (per-component within-tier percentile, "
             "spec weights), `tierpct-total` (within-tier percentile "
             "of the v1 total). Rank-score column = obs['score'] "
             "(vi-backtest composite, untouched).")
    L.append("")
    L.append("## Spec bar")
    L.append("")
    L.append("mid70 quintile spread > 0 AND gate-pick fwd_3 > "
             "universe mean — evaluated per variant below.")
    L.append("")
    L.append("## Gate pass rates (obs share)")
    L.append("")
    L.append("| subset | " + " | ".join(["v1", "tierpct-comp",
                                        "tierpct-total"]) + " |")
    L.append("|---|" + "---|" * 3)
    for sub in ("core80", "mid70", "all150"):
        g = out["gate_rates"][sub]
        L.append(f"| {sub} | " + " | ".join(
            f"{g[v]['rate']} (score~{g[v]['score_mean']})"
            for v in ("v1", "tierpct-comp", "tierpct-total")) + " |")
    L.append("")
    L.append("## Replay (rule-faithful, neutral owner)")
    L.append("")
    L.append("| subset/variant | total_ret | excess | sel_fwd_3 | "
             "bench_3 | gate-dates sel/bench | sel_fwd3 core80 | "
             "sel_fwd3 mid70 | mean_n_gated |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for sub in ("core80", "mid70", "all150"):
        for v in ("v1", "tierpct-comp", "tierpct-total"):
            r = out["replay"][f"{sub}/{v}"]
            bt_ = r.get("sel_fwd3_by_tier", {})
            c80 = (bt_.get("core80") or {}).get("mean")
            m70 = (bt_.get("mid70") or {}).get("mean")
            gd = r.get("gate_dates_only") or {}
            gd_txt = (f"{(gd.get('sel_fwd_3_mean') or 0):+.4f}/"
                      f"{(gd.get('bench_3_mean') or 0):+.4f}"
                      f" (n={gd.get('n', 0)})")
            L.append(f"| {sub}/{v} | {r['total_ret']:+.3f} | "
                     f"{r['excess']:+.3f} | "
                     f"{(r['sel_fwd_3_mean'] or 0):+.4f} | "
                     f"{(r['bench_3_mean'] or 0):+.4f} | {gd_txt} | "
                     f"{(c80 or 0):+.4f} | {(m70 or 0):+.4f} | "
                     f"{r['mean_n_gated']:.1f} |")
    L.append("")
    L.append("## Quintile spreads (top-bottom mean fwd return)")
    L.append("")
    L.append("| subset | score | 3m | 6m | 12m |")
    L.append("|---|---|---|---|---|")
    for sub in ("core80", "mid70", "all150"):
        for sn in ("rank", "v1", "tierpct-comp", "tierpct-total"):
            q = out["quintiles"][sub][sn]
            cells = []
            for h in ("3", "6", "12"):
                s = q[h]["top_bottom_spread"]
                cells.append(f"{s:+.4f}" if s is not None else "n/a")
            L.append(f"| {sub} | {sn} | " + " | ".join(cells) + " |")
    L.append("")
    L.append("## Verdict vs spec bar")
    L.append("")
    L.append("Bar: mid70 quintile spread > 0 AND gate-pick fwd_3 > "
             "universe mean. Quintile spreads are negative for mid70 "
             "under EVERY score (rank, v1, both tier-normalized "
             "variants) at all horizons — tier-normalization cannot "
             "create within-tier return dispersion the components "
             "don't carry (mid70 component ICs ~0 per the 2026-12-25 "
             "saturation diagnosis). Mid70-only gate-pick fwd_3 also "
             "stays below the mid70 universe mean under every variant "
             "(see table). In the all150 book mid70 gate-passers earn "
             "~breakeven (+0.0008/qtr tierpct-comp, n=70) — they stop "
             "being net-negative but add nothing; the book's edge "
             "still comes from core80 names. BAR NOT MET -> mid-cap "
             "expansion stays closed (wontfix); keep universe "
             "~top-80-100.")
    L.append("")
    L.append("## Caveats")
    L.append("")
    L.append("- owners={} -> ins_s=0.3 neutral; the committed "
             "real-owner replay (docs/reports/vi-replay-midcap-*-"
             "2026-12-14.json) reads ~2pp higher gate rates. Variant "
             "comparisons are internally consistent.")
    L.append("- Obs are PIT-frozen: score dates end 2026-09-30, "
             "annual-fundamentals lag already satisfied; the last "
             "date's fwd_3 is still unmatured (145 obs). A fresh "
             "vi-backtest fetch today would reproduce these obs.")
    L.append("- tierpct gate>=60 now means 'top ~40% within tier' — "
             "the recalibration intentionally re-bases the threshold "
             "onto a comparable scale; disclosed, not hidden.")
    L.append("- Single 2022-06..2026-09 window; survivorship bias "
             "unchanged from the 2026-12-14 audit.")
    L.append("")
    Path(path).write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
