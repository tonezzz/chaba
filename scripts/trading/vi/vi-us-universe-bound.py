#!/usr/bin/env python3
"""vi-us-universe-bound.py — assemble the US survivorship-bias bound
report (card edge-exhaust-vi-us-universe-bound, OPS-2544).

Inputs (all under --dir, default
docs/reports/edge-exhaust/vi-us-universe-bound-2026-12-15/):
  tier-t{1..4}.json                     symbol lists (vi-us-universe-tiers)
  vi-backtest-us-t{1..4}-<date>.json    PIT obs per tier (vi-backtest)
  vi-us-replay-t{1..4}-c<cost>-<d>.json book-rule replay per tier
                                       (vi-paper-replay --cost-rt)
  vi-us-scores-t4-<date>.json           current-snapshot EDGAR scores
                                       on the widest tier (vi-us-score)

Computes:
  * per-tier rank-score stats (spearman, Q5-Q1, hit rate) — from each
    backtest JSON's stats.by_region.US (cross-sectional ranks are
    per-tier by construction, so each tier needs its own run)
  * per-tier book-rule replay stats (absolute gate + top-quintile
    fallback, quarterly, US cost band) — book excess vs EW tier bench
  * bias bound = edge(t1) - edge(t4) on both instruments
  * score-degradation audit: per score-date, the absolute-gate book
    (vi-score.py score>=60 & px<=0.77*IV semantics, rebuilt from obs
    via vi-paper-replay.build_m/score_obs) vs the rank-top-quintile
    book (obs['score'] top 20%) — set overlap (Jaccard), per-date
    disagreement rate, and next-quarter return of each book vs bench
  * current-snapshot vi-us-score distribution + gate pass rates,
    sliced per tier (absolute scores are per-name — slicing the t4
    run is exact, no cross-sectional normalization involved)

Outputs <dir>/vi-us-universe-bound-report.json + .md next to inputs
(--out-prefix, default vi-us-universe-bound-2026-12-15).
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
DEFAULT_DIR = (ROOT / "docs" / "reports" / "edge-exhaust"
               / "vi-us-universe-bound-2026-12-15")
TIERS = ("t1", "t2", "t3", "t4")
COSTS = ("10", "15")          # --cost-rt 0.0010 / 0.0015 -> c10/c15
QUINTILE = 0.20
MIN_GATE = 5


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pct(x, nd=1):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def find_backtest(d: Path, tier: str) -> Path | None:
    hits = sorted(d.glob(f"vi-backtest-us-{tier}-*.json"))
    return hits[-1] if hits else None


def find_replay(d: Path, tier: str, cost: str) -> Path | None:
    hits = sorted(d.glob(f"vi-us-replay-{tier}-c{cost}-*.json"))
    return hits[-1] if hits else None


def find_scores(d: Path) -> Path | None:
    hits = sorted(d.glob("vi-us-scores-t4-*.json"))
    return hits[-1] if hits else None


# ------------------------------------------------------- audit (task 4) --

def audit_semantics(bt: dict, tier_syms: set[str]) -> dict:
    """Per score-date: absolute-gate selection vs rank-top-quintile.

    Rebuilds the absolute Phase-0 score per obs row through
    vi-paper-replay's build_m/score_obs (same path the replay uses),
    applies the live selection rule, and compares the picked set to
    the top-quintile of obs['score'] (vi-backtest rank composite).
    """
    replay = _load("vi_paper_replay",
                   ROOT / "scripts" / "trading" / "vi" / "vi-paper-replay.py")
    obs = [o for o in bt["obs"]
           if o.get("region") == "US" and o["sym"] in tier_syms]
    by_date: dict[str, list[dict]] = defaultdict(list)
    for o in obs:
        by_date[o["date"]].append(o)

    owners = {}
    snap = ROOT / "data" / "vi-paper" / "owner-snapshot.json"
    if snap.exists():
        owners = json.loads(snap.read_text())
    opts = {"region": "US", "neutral_owner": True,
            "gate_score": 60.0, "mos": True,
            "force_quintile": False, "cap_n": None,
            "neutral_comp": None, "cost_rt": 0.001}

    per_date = []
    for d in sorted(by_date):
        rows = by_date[d]
        scored = [replay.score_obs(o, owners, opts) for o in rows]
        _, sel_abs = replay.select(scored, opts)
        abs_set = {r["sym"] for r in sel_abs}
        # rank-top-quintile on the obs rank composite
        k = max(3, math.ceil(QUINTILE * len(rows)))
        rank_sorted = sorted(rows, key=lambda o: -(o.get("score") or 0))
        rank_set = {o["sym"] for o in rank_sorted[:k]}
        inter = abs_set & rank_set
        union = abs_set | rank_set
        jacc = len(inter) / len(union) if union else None
        # next-quarter returns of each book vs date bench
        def mean_fwd(syms):
            vals = [o.get("fwd_3") for o in rows
                    if o["sym"] in syms
                    and isinstance(o.get("fwd_3"), (int, float))]
            return statistics.mean(vals) if vals else None
        bench_vals = [o.get("fwd_3") for o in rows
                      if isinstance(o.get("fwd_3"), (int, float))]
        n_gate = sum(1 for r in scored if r["gate"])
        per_date.append({
            "date": d, "n_obs": len(rows), "n_gate": n_gate,
            "abs_rule_n": len(abs_set), "rank_q_n": len(rank_set),
            "jaccard": jacc,
            "abs_only": sorted(abs_set - rank_set),
            "rank_only": sorted(rank_set - abs_set),
            "fwd3_abs": mean_fwd(abs_set),
            "fwd3_rank": mean_fwd(rank_set),
            "fwd3_bench": (statistics.mean(bench_vals)
                           if bench_vals else None),
        })

    jac = [p["jaccard"] for p in per_date if p["jaccard"] is not None]
    identical = sum(1 for p in per_date
                    if p["abs_only"] == [] and p["rank_only"] == [])
    diffs = [p["fwd3_abs"] - p["fwd3_rank"]
             for p in per_date
             if p["fwd3_abs"] is not None and p["fwd3_rank"] is not None]
    return {
        "n_dates": len(per_date),
        "identical_books": identical,
        "mean_jaccard": statistics.mean(jac) if jac else None,
        "min_jaccard": min(jac) if jac else None,
        "mean_abs_only": statistics.mean(
            len(p["abs_only"]) for p in per_date),
        "mean_rank_only": statistics.mean(
            len(p["rank_only"]) for p in per_date),
        "mean_fwd3_abs_minus_rank": (statistics.mean(diffs)
                                     if diffs else None),
        "mean_fwd3_abs_minus_bench": statistics.mean(
            [p["fwd3_abs"] - p["fwd3_bench"] for p in per_date
             if p["fwd3_abs"] is not None and p["fwd3_bench"] is not None]
        ) if any(p["fwd3_abs"] is not None for p in per_date) else None,
        "mean_fwd3_rank_minus_bench": statistics.mean(
            [p["fwd3_rank"] - p["fwd3_bench"] for p in per_date
             if p["fwd3_rank"] is not None and p["fwd3_bench"] is not None]
        ) if any(p["fwd3_rank"] is not None for p in per_date) else None,
        "per_date": per_date,
    }


# ------------------------------------------------------------- assembly --

def dist_stats(vals: list[float]) -> dict:
    if not vals:
        return {}
    s = sorted(vals)
    return {"n": len(s), "mean": statistics.mean(s),
            "median": statistics.median(s),
            "p25": s[len(s) // 4], "p75": s[3 * len(s) // 4],
            "min": s[0], "max": s[-1]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--out-prefix",
                    default="vi-us-universe-bound-2026-12-15")
    args = ap.parse_args()
    d = args.dir

    tiers = {}
    for t in TIERS:
        p = d / f"tier-{t}.json"
        if p.exists():
            tiers[t] = json.loads(p.read_text())["symbols"]
        else:
            print(f"missing {p}", file=sys.stderr)

    report: dict = {"generated_at": None, "tiers": {}, "audit": {}}
    import datetime
    report["generated_at"] = datetime.datetime.now(
        datetime.timezone.utc).isoformat()

    # ---- per-tier: backtest rank stats + replay book stats ----
    for t, syms in tiers.items():
        entry: dict = {"n_names": len(syms)}
        bp = find_backtest(d, t)
        if bp:
            bt = json.loads(bp.read_text())
            us = (bt.get("stats", {}).get("by_region", {})
                  .get("US") or {})
            entry["backtest_file"] = bp.name
            entry["n_fetched"] = bt.get("n_fetched")
            entry["n_obs"] = bt.get("n_obs")
            entry["rank"] = {
                h: {k: us.get("horizons", {}).get(h, {}).get(k)
                    for k in ("n", "n_dates", "spearman_mean_perdate",
                              "spearman_t", "top_bottom_spread",
                              "top_quintile_hit_rate", "universe_mean")}
                for h in ("3", "6", "12")}
            entry["audit"] = audit_semantics(bt, set(syms))
        for cost in COSTS:
            rp = find_replay(d, t, cost)
            if rp:
                rj = json.loads(rp.read_text())
                st = rj.get("stats", {})
                entry.setdefault("replays", {})[f"c{cost}"] = {
                    "file": rp.name,
                    "total_ret": st.get("total_ret"),
                    "bench_total_ret": st.get("bench_total_ret"),
                    "excess_pp": ((st.get("total_ret") or 0)
                                  - (st.get("bench_total_ret") or 0)),
                    "cagr": st.get("cagr"), "sharpe_q": st.get("sharpe_q"),
                    "maxdd": st.get("maxdd"),
                    "total_cost": st.get("total_cost"),
                    "n_periods": st.get("n_periods"),
                    "zero_ret_holdings": rj.get("sim", {})
                                         .get("zero_ret_holdings"),
                }
                # gate-rule firing stats across dates
                sels = rj.get("sim", {}).get("selections") or {}
                rules = [v.get("rule") for v in sels.values()]
                entry["replays"][f"c{cost}"]["rule_counts"] = {
                    r: rules.count(r) for r in set(rules)}
                ng = [v.get("n_gated") for v in sels.values()]
                ns = [v.get("n_scored") for v in sels.values()]
                entry["replays"][f"c{cost}"]["mean_n_scored"] = (
                    statistics.mean(ns) if ns else None)
                entry["replays"][f"c{cost}"]["mean_n_gate"] = (
                    statistics.mean(ng) if ng else None)
                entry["replays"][f"c{cost}"]["mean_n_selected"] = (
                    statistics.mean(
                        [v.get("n") or len(v.get("names") or [])
                         for v in (rj.get("sim", {}).get("periods") or [])
                         if v.get("nav") is not None])
                    if sels else None)
        report["tiers"][t] = entry

    # ---- bias bound ----
    def edge_book(t, cost="15"):
        r = (report["tiers"].get(t, {}).get("replays", {})
             .get(f"c{cost}") or {})
        return r.get("excess_pp")

    def edge_rank(t, horizon="12"):
        rk = (report["tiers"].get(t, {}).get("rank", {})
              .get(horizon) or {})
        return rk.get("top_bottom_spread")

    report["bias_bound"] = {
        "book_excess_t1": edge_book("t1"),
        "book_excess_t4": edge_book("t4"),
        "book_edge_delta_t1_minus_t4": (
            edge_book("t1") - edge_book("t4")
            if edge_book("t1") is not None
            and edge_book("t4") is not None else None),
        "rank_q5q1_12m_t1": edge_rank("t1"),
        "rank_q5q1_12m_t4": edge_rank("t4"),
        "rank_edge_delta_t1_minus_t4": (
            edge_rank("t1") - edge_rank("t4")
            if edge_rank("t1") is not None
            and edge_rank("t4") is not None else None),
    }

    # ---- current-snapshot vi-us-score distribution per tier ----
    sp = find_scores(d)
    if sp:
        sj = json.loads(sp.read_text())
        res = sj.get("results", [])
        report["vi_us_score"] = {"file": sp.name,
                                 "generated_at": sj.get("generated_at"),
                                 "n_results": len(res)}
        for t, syms in tiers.items():
            sset = set(syms)
            sub = [r for r in res if r.get("symbol") in sset]
            scored = [r for r in sub if "score" in r]
            gated = [r for r in scored if r.get("gate_eligible")]
            report["vi_us_score"][t] = {
                "n_requested": len(sub),
                "n_scored": len(scored),
                "n_excluded": sum(1 for r in sub if r.get("excluded")),
                "n_errors": sum(1 for r in sub if r.get("error")),
                "n_degenerate": sum(1 for r in scored
                                    if r.get("degenerate")),
                "n_gate_eligible": len(gated),
                "gate_rate": (len(gated) / len(scored)
                              if scored else None),
                "score_dist": dist_stats(
                    [r["score"] for r in scored]),
            }

    # ---- markdown ----
    lines = [
        f"# VI-US universe-bound analysis — {report['generated_at'][:10]}",
        "",
        "Card `edge-exhaust-vi-us-universe-bound` (OPS-2544). Machine-",
        "readable artifact: `vi-us-universe-bound-report.json` (same "
        "dir). Inputs: tiered Wikipedia universes "
        "(`vi-us-universe-tiers.py`), per-tier PIT backtests "
        "(`vi-backtest.py --us-file`), rule-faithful replays "
        "(`vi-paper-replay.py --cost-rt`), current EDGAR scores "
        "(`vi-us-score.py --symbols-file`).",
        "",
        "## Tiers",
        "",
        "| tier | names | added |",
        "|---|---|---|",
    ]
    prev = 0
    for t in TIERS:
        e = report["tiers"].get(t, {})
        lines.append(f"| {t} | {e.get('n_names', 0)} | "
                     f"{e.get('n_names', 0) - prev} |")
        prev = e.get("n_names", 0)
    lines += [
        "",
        "t1 = incumbent 89-name US_TICKERS (verbatim); t2 = +S&P500/"
        "NDX100 remainder; t3 = +S&P400; t4 = +S&P600. Added names "
        "liquidity-screened at >=$25M median daily dollar volume; t1 "
        "unscreened for comparability with vi-backtest-2026-12-13.",
        "",
        "## Rank-score edge per tier (vi-backtest obs, publication-lag "
        "PIT, survivorship-biased current members)",
        "",
        "| tier | n_obs | dates | ρ/date 12m | Q5-Q1 12m | hit% 12m |",
        "|---|---|---|---|---|---|",
    ]
    for t in TIERS:
        e = report["tiers"].get(t, {})
        rk = (e.get("rank") or {}).get("12") or {}
        lines.append(
            f"| {t} | {e.get('n_obs', '—')} | {rk.get('n_dates', '—')} | "
            f"{_f(rk.get('spearman_mean_perdate'))} | "
            f"{_pct(rk.get('top_bottom_spread'))} | "
            f"{_pct(rk.get('top_quintile_hit_rate'))} |")
    lines += [
        "",
        "## Book-rule replay per tier (absolute gate score>=60 & "
        "px<=0.77*IV, top-quintile fallback, quarterly, EW)",
        "",
        "| tier | cost RT | total ret | bench | excess | CAGR | "
        "rule mix |",
        "|---|---|---|---|---|---|---|",
    ]
    for t in TIERS:
        for cost in COSTS:
            r = (report["tiers"].get(t, {}).get("replays", {})
                 or {}).get(f"c{cost}")
            if not r:
                continue
            rules = r.get("rule_counts") or {}
            rmix = ", ".join(f"{k}:{v}" for k, v in sorted(rules.items()))
            lines.append(
                f"| {t} | {float('0.' + cost) * 100:.2f}% | "
                f"{_pct(r.get('total_ret'))} | "
                f"{_pct(r.get('bench_total_ret'))} | "
                f"{_pct(r.get('excess_pp'), 1)} | "
                f"{_pct(r.get('cagr'))} | {rmix} |")
    bb = report.get("bias_bound") or {}
    lines += [
        "",
        "## Bias bound",
        "",
        f"- Book excess (cost 0.15% RT): t1 {_pct(bb.get('book_excess_t1'))}"
        f" vs t4 {_pct(bb.get('book_excess_t4'))} -> "
        f"delta {_pct(bb.get('book_edge_delta_t1_minus_t4'))}",
        f"- Rank Q5-Q1 12m: t1 {_pct(bb.get('rank_q5q1_12m_t1'))} vs "
        f"t4 {_pct(bb.get('rank_q5q1_12m_t4'))} -> "
        f"delta {_pct(bb.get('rank_edge_delta_t1_minus_t4'))}",
        "",
        "## Score-degradation audit — absolute gate vs rank-top-quintile",
        "",
    ]
    for t in TIERS:
        a = (report["tiers"].get(t, {}).get("audit") or {})
        if not a:
            continue
        lines.append(
            f"- **{t}**: {a['identical_books']}/{a['n_dates']} dates "
            f"identical books; mean Jaccard {_f(a['mean_jaccard'], 2)} "
            f"(min {_f(a['min_jaccard'], 2)}); mean |abs\\rank| "
            f"{a['mean_abs_only']:.1f}, |rank\\abs| "
            f"{a['mean_rank_only']:.1f}; fwd3 abs−rank "
            f"{_pct(a['mean_fwd3_abs_minus_rank'], 2)}, "
            f"abs−bench {_pct(a['mean_fwd3_abs_minus_bench'], 2)}, "
            f"rank−bench {_pct(a['mean_fwd3_rank_minus_bench'], 2)}")
    vs = report.get("vi_us_score") or {}
    if vs:
        lines += [
            "",
            "## Current-snapshot vi-us-score (EDGAR, 2026-12-15)",
            "",
            "| tier | scored | gate-eligible | gate rate | "
            "degenerate | excluded | mean score |",
            "|---|---|---|---|---|---|---|",
        ]
        for t in TIERS:
            v = vs.get(t) or {}
            sd = v.get("score_dist") or {}
            lines.append(
                f"| {t} | {v.get('n_scored', '—')} | "
                f"{v.get('n_gate_eligible', '—')} | "
                f"{_pct(v.get('gate_rate'), 1)} | "
                f"{v.get('n_degenerate', '—')} | "
                f"{v.get('n_excluded', '—')} | "
                f"{_f(sd.get('mean'), 1)} |")
    out_json = d / f"{args.out_prefix}-report.json"
    out_md = d / f"{args.out_prefix}.md"
    out_json.write_text(json.dumps(report, indent=1, default=str))
    out_md.write_text("\n".join(lines) + "\n")
    print(f"wrote {out_json}\nwrote {out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
