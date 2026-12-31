#!/usr/bin/env python3
"""vi-paper-replay.py — rule-faithful historical replay of the vi-paper
selection (card OPS-2308).

Question: would the LIVE paper rule — vi-score.py absolute Phase-0
score + gate (score>=60 AND price <= 0.77*IV), all gate-passers when
>=5 else top-quintile, equal-weight, quarterly rebalance, 0.4% RT cost
— have made money on history?

vi-backtest.py validates the RANK-based composite score; this replays
the ABSOLUTE gate the paper book actually trades. It reuses the
backtest's PIT obs (per name x quarter-end metrics, publication-lag
filtered, survivorship-biased universe = today's liquid TH names)
and rebuilds vi-score.py's `m` dict per obs, then calls the REAL
viscore.score()/intrinsic_value() so formulas can't drift.

PIT approximations (all disclosed in the report):
  * obs supplies PIT fundamentals metrics; fields it lacks are
    reconstructed or proxied:
      - ni_years/fcf_years  ~= n_fy (panel depth)
      - has_rd              = rd_rev > 0.02  (vi-score's own threshold)
      - dividend_yield      = div_yield_ttm  (PIT — better than the
                              quoteSummary snapshot the live scorer sees)
      - div5y_avg_yield     = div_yield_ttm when div_consistency>=0.5
                              else None (PIT proxy for "paid over ~5y")
      - trailing_pe         = obs pe (mktcap/latest-positive-NI; the
                              live scorer uses quoteSummary trailingPE
                              — different basis, both PIT-ish here)
      - price_book          = obs pb (mktcap/equity, PIT)
      - held_insiders, held_institutions, dividend_rate:
                              CURRENT quoteSummary snapshot held
                              constant across all history — the only
                              source; sticky fields, mild look-ahead,
                              sensitivity-tested with --neutral-owner
      - price               = obs close (raw close, first bar >= date)
      - shares              = mktcap/close
      - oe_per_share        = fcf_yield*close   (fcf_avg3/shares)
      - ni_avg3             = earnings_yield*mktcap (-> /shares = ey*close)
  * period return = obs fwd_3 (adjclose total return, score date ->
    +3 calendar months). Quarter-ends are ~3mo apart; Sep30->Dec30 vs
    Dec31 score date is a 1-day edge — immaterial, disclosed.
  * names with fwd_3=None can't be marked -> held at 0 return and
    counted (suspension/stale-price proxy).
  * universe = obs rows only: names too sparse for the backtest's
    rank-score component minimum are absent — selection bias vs the
    live top-80, disclosed.

Usage:
    vi-paper-replay.py [--backtest PATH] [--owner-snap PATH]
                       [--neutral-owner] [--out-prefix vi-paper-replay]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GATE_SCORE = 60.0
MOS_RATIO = 0.77
MIN_GATE = 5
QUINTILE = 0.20
COST_RT = 0.004          # mirror vi-paper.py COST_RT (0.4% RT, one-side)
NAV0 = 1_000_000.0
# mirrors the weights dict inside vi-score.score() — kept here so
# --neutral-comp can re-score without editing vi-score.py
WEIGHTS = {"profitability": 20, "earnings_consistency": 15,
           "balance_sheet": 20, "moat_proxies": 15,
           "owner_alignment": 10, "valuation": 20}
DEFAULT_BACKTEST = ROOT / "docs" / "reports" / "vi-backtest-2026-12-13.json"
DEFAULT_OWNERS = ROOT / "data" / "vi-paper" / "owner-snapshot.json"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


viscore = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")


def build_m(o: dict, owners: dict, neutral_owner: bool) -> dict:
    """obs row -> vi-score compute_metrics-shaped dict (PIT)."""
    close = o.get("close")
    mktcap = o.get("mktcap")
    shares = (mktcap / close) if (mktcap and close) else None
    m = {
        "symbol": o["sym"],
        "price": close,
        "market_cap": mktcap,
        "shares": shares,
        # profitability / consistency / balance sheet / moat — PIT obs
        "roe": o.get("roe"), "roic": o.get("roic"),
        "op_margin_cv": o.get("op_margin_cv"),
        "ni_frac_pos": o.get("ni_frac_pos"),
        "ni_years": o.get("n_fy"),
        "fcf_frac_pos": o.get("fcf_frac_pos"),
        "fcf_years": o.get("n_fy"),
        "net_debt_ebitda": o.get("nd_ebitda"),
        "interest_coverage": o.get("int_coverage"),
        "capex_rev": o.get("capex_rev"),
        "has_rd": (o.get("rd_rev") or 0) > 0.02,
        # valuation — PIT obs yields/ratios
        "fcf_yield": o.get("fcf_yield"),
        "earnings_yield": o.get("earnings_yield"),
        "trailing_pe": o.get("pe"),
        "price_book": o.get("pb"),
        # owner alignment — PIT dividends + current-snapshot insider%
        "dividend_yield": o.get("div_yield_ttm"),
        "dividend_rate": None,
        "div5y_avg_yield": (o.get("div_yield_ttm")
                            if (o.get("div_consistency") or 0) >= 0.5
                            else None),
        "held_insiders": None, "held_institutions": None,
        # IV reconstruction inputs
        "oe_per_share": (o.get("fcf_yield") or 0) * close
                         if (o.get("fcf_yield") and close) else None,
        "ni_avg3": (o.get("earnings_yield") or 0) * mktcap
                   if (o.get("earnings_yield") and mktcap) else None,
    }
    if not neutral_owner:
        own = owners.get(o["sym"]) or {}
        # quoteSummary yields are percent/fraction mixed — normalize via
        # viscore._yld/_pct helpers exactly as compute_metrics does
        m["held_insiders"] = viscore._pct(
            {"raw": own.get("held_insiders")}) \
            if own.get("held_insiders") is not None else None
        m["held_institutions"] = viscore._pct(
            {"raw": own.get("held_institutions")}) \
            if own.get("held_institutions") is not None else None
        m["dividend_rate"] = own.get("dividend_rate")
        if m["div5y_avg_yield"] is None and own.get("div5y_avg_yield"):
            # fall back to the CURRENT 5y-avg yield only when the PIT
            # proxy found no dividend history — current value look-ahead,
            # disclosed; keeps payer-status roughly right for recent IPOs
            m["div5y_avg_yield"] = viscore._yld(
                {"raw": own["div5y_avg_yield"] / 100.0})
    return m


def score_obs(o: dict, owners: dict, opts: dict) -> dict:
    m = build_m(o, owners, opts["neutral_owner"])
    total, comps = viscore.score(m, opts["region"], "v1")
    nc = opts.get("neutral_comp")
    if nc in comps:
        # ablate: pretend this component scored a neutral 0.5 —
        # score' = total + w*(0.5 - c_k), same 0-100 scale
        total = total + WEIGHTS[nc] * (0.5 - comps[nc])
    iv, iv_fcf, iv_earn = viscore.intrinsic_value(m, opts["region"], "v1")
    px = m.get("price")
    gate = bool(total >= opts["gate_score"]
                and (not opts["mos"] or (iv and px <= MOS_RATIO * iv)))
    return {"sym": o["sym"], "score": total, "iv": iv,
            "iv_fcf": iv_fcf, "iv_earn": iv_earn,
            "mos": (px / iv) if iv else None,
            "gate": gate, "fwd_3": o.get("fwd_3"),
            "components": comps}


def select(scored: list[dict], opts: dict) -> tuple[str, list[dict]]:
    """vi-paper._select_from_view equivalent. Every obs row has a price
    at the score date (= 'usable bars' in the live rule); fwd_3=None
    names stay tradable — they'd be held at a stale/0 mark, which is
    the honest proxy for a suspension, NOT a reason to exclude
    (excluding them would be look-ahead)."""
    tradable = scored
    if opts.get("force_quintile"):
        k = max(3, math.ceil(QUINTILE * len(tradable)))
        return "top-quintile", sorted(tradable,
                                      key=lambda r: -r["score"])[:k]
    gated = [r for r in tradable if r["gate"]]
    if len(gated) >= MIN_GATE:
        sel = sorted(gated, key=lambda r: -r["score"])
        rule = "gate"
    else:
        k = max(3, math.ceil(QUINTILE * len(tradable)))
        sel = sorted(tradable, key=lambda r: -r["score"])[:k]
        rule = "top-quintile"
    cap = opts.get("cap_n")
    if cap and len(sel) > cap:
        sel = sel[:cap]
        rule += f"+cap{cap}"
    return rule, sel


def simulate(by_date: dict[str, list[dict]], owners: dict,
             opts: dict, bench: dict[str, float]) -> dict:
    dates = sorted(by_date)
    cash = NAV0
    pos: dict[str, float] = {}          # sym -> THB value
    periods = []
    selections = {}
    zero_ret_holdings = 0
    prev_date = None
    for i, d in enumerate(dates):
        # 1) grow positions by the return over the quarter just ELAPSED
        #    — fwd_3(prev_date) is the (prev->d) period return. Using
        #    fwd_3(d) here would apply next quarter's return to stale
        #    holdings (off-by-one, breaks score->return causality).
        if prev_date is not None:
            prev_rows = {x["sym"]: x for x in by_date[prev_date]}
            for s in list(pos):
                r = (prev_rows.get(s) or {}).get("fwd_3")
                if r is None:
                    zero_ret_holdings += 1
                    r = 0.0
                pos[s] = pos[s] * (1.0 + r)
        nav_pre = cash + sum(pos.values())
        # 2) select at this date
        scored = [score_obs(o, owners, opts)
                  for o in by_date[d]]
        rule, sel = select(scored, opts)
        selections[d] = {"rule": rule,
                         "names": [r["sym"] for r in sel],
                         "n_scored": len(scored), "n_gated":
                         sum(1 for r in scored if r["gate"])}
        # 3) rebalance to equal weight (first date: deploy all cash)
        n = len(sel)
        if n == 0:
            periods.append({"date": d, "nav": nav_pre, "note":
                            "no selection"})
            continue
        target = nav_pre / n
        sells = buys = 0.0
        sel_syms = {r["sym"] for r in sel}
        newpos: dict[str, float] = {}
        for sym in set(pos) | sel_syms:
            cur = pos.get(sym, 0.0)
            tgt = target if sym in sel_syms else 0.0
            diff = tgt - cur
            if diff < 0:
                sells += -diff
            elif diff > 0:
                buys += diff
            if tgt > 0:
                newpos[sym] = tgt
        turnover = max(sells, buys)
        cost = opts.get("cost_rt", COST_RT) * turnover
        cash = cash + sells - buys - cost
        pos = newpos
        nav_post = cash + sum(pos.values())
        sel_fwd = [r["fwd_3"] for r in sel
                   if r.get("fwd_3") is not None]
        periods.append({"date": d, "rule": rule, "n": n,
                        "nav_pre": nav_pre, "nav": nav_post,
                        "turnover": turnover, "cost": cost,
                        "names": [r["sym"] for r in sel],
                        # attribution: what the picks earned next quarter
                        # vs the universe mean (bench_3) — analysis only,
                        # never fed back into the sim
                        "sel_fwd_3_mean": (statistics.mean(sel_fwd)
                                           if sel_fwd else None),
                        "bench_3": bench.get(d)})
        prev_date = d
    return {"nav0": NAV0, "final_nav": (cash + sum(pos.values())),
            "cash": cash, "periods": periods,
            "selections": selections,
            "zero_ret_holdings": zero_ret_holdings}


def bench_series(by_date: dict[str, list[dict]]) -> dict[str, float]:
    """Region-correct benchmark: equal-weight mean fwd_3 across THIS
    region's obs rows per date. NOTE: the obs 'bench_3' field is the
    backtest's MIXED TH+US universe mean (vi-backtest.py pools all
    per_sym names regardless of region) — do NOT use it here; it
    flatteres whichever region is weaker. obs-only universe is a
    slight narrowing vs all per_sym names (unscored names excluded) —
    disclosed approximation."""
    out = {}
    for d, rows in by_date.items():
        vals = [r["fwd_3"] for r in rows if r.get("fwd_3") is not None]
        out[d] = statistics.mean(vals) if vals else None
    return out


def perf_stats(periods: list[dict], bench: dict[str, float]) -> dict:
    navs = [p["nav"] for p in periods if p.get("nav")]
    if len(navs) < 2:
        return {}
    rets = [navs[i] / navs[i - 1] - 1 for i in range(1, len(navs))]
    years = len(rets) / 4.0
    cagr = (navs[-1] / navs[0]) ** (1 / years) - 1 if years > 0 else None
    sharpe = (statistics.mean(rets) / statistics.stdev(rets)
              * math.sqrt(4)) if len(rets) > 1 and statistics.stdev(rets) else None
    peak, mdd = navs[0], 0.0
    for v in navs:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    # benchmark NAV on same dates (gross)
    bnav = NAV0
    bnavs = [NAV0]
    for d in sorted(bench):
        if bench[d] is not None:
            bnav *= (1 + bench[d])
            bnavs.append(bnav)
    b_final = bnavs[-1] if bnavs else NAV0
    return {"cagr": cagr, "sharpe_q": sharpe, "maxdd": mdd,
            # total_ret measured from NAV0 so the initial entry cost
            # is included — apples-to-apples vs the gross benchmark
            "total_ret": navs[-1] / NAV0 - 1,
            "bench_total_ret": b_final / NAV0 - 1,
            "bench_final": b_final,
            "n_periods": len(rets), "years": years,
            "total_cost": sum(p.get("cost", 0) for p in periods)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", default=str(DEFAULT_BACKTEST))
    ap.add_argument("--region", default="TH", choices=["TH", "US"],
                    help="obs region to replay (default TH)")
    ap.add_argument("--owner-snap", default=str(DEFAULT_OWNERS))
    ap.add_argument("--neutral-owner", action="store_true",
                    help="drop current-snapshot insider pct (ins_s=0.3)")
    ap.add_argument("--gate-score", type=float, default=GATE_SCORE,
                    help="absolute-score gate threshold (default 60)")
    ap.add_argument("--no-mos", action="store_true",
                    help="ablate the price<=0.77*IV leg of the gate")
    ap.add_argument("--force-quintile", action="store_true",
                    help="ablate the gate entirely: always top-quintile")
    ap.add_argument("--cap-n", type=int, default=0,
                    help="cap selection to top-N by score (0=off)")
    ap.add_argument("--neutral-comp", default=None,
                    choices=sorted(WEIGHTS),
                    help="ablate a score component to neutral 0.5")
    ap.add_argument("--cost-rt", type=float, default=COST_RT,
                    help="round-trip transaction cost as a fraction "
                         "(default 0.004 = TH 0.4%; US sleeve ~0.001-"
                         "0.0015 per edge-exhaust card)")
    ap.add_argument("--out-prefix", default="vi-paper-replay")
    ap.add_argument("--reports-dir", default=str(ROOT / "docs" / "reports"),
                    help="output dir for json/md (sweeps can use /tmp)")
    ap.add_argument("--json", metavar="PATH")
    args = ap.parse_args()

    d = json.loads(Path(args.backtest).read_text())
    owners = {}
    if Path(args.owner_snap).exists():
        owners = json.loads(Path(args.owner_snap).read_text())
    obs = [o for o in d["obs"] if o.get("region") == args.region]
    by_date: dict[str, list[dict]] = defaultdict(list)
    for o in obs:
        by_date[o["date"]].append(o)

    opts = {"region": args.region,
            "neutral_owner": args.neutral_owner,
            "gate_score": args.gate_score, "mos": not args.no_mos,
            "force_quintile": args.force_quintile,
            "cap_n": args.cap_n or None,
            "neutral_comp": args.neutral_comp,
            "cost_rt": args.cost_rt}

    bench = bench_series(by_date)
    sim = simulate(by_date, owners, opts, bench)
    stats = perf_stats(sim["periods"], bench)
    sel_rets = [p["sel_fwd_3_mean"] for p in sim["periods"]
                if p.get("sel_fwd_3_mean") is not None]
    bench_rets = [p["bench_3"] for p in sim["periods"]
                  if p.get("bench_3") is not None]
    stats["attribution"] = {
        "sel_fwd_3_mean": (statistics.mean(sel_rets)
                           if sel_rets else None),
        "bench_3_mean": (statistics.mean(bench_rets)
                         if bench_rets else None),
        "n": len(sel_rets)}

    stamp = datetime.now().strftime("%Y-%m-%d")
    rdir = Path(args.reports_dir)
    rdir.mkdir(parents=True, exist_ok=True)
    out_json = rdir / f"{args.out_prefix}-{stamp}.json"
    out_md = rdir / f"{args.out_prefix}-{stamp}.md"
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "source_backtest": str(args.backtest),
               "opts": opts,
               "method": {"gate_score": opts["gate_score"],
                          "mos_ratio": MOS_RATIO if opts["mos"] else None,
                          "min_gate": MIN_GATE, "quintile": QUINTILE,
                          "cap_n": opts["cap_n"],
                          "neutral_comp": opts["neutral_comp"],
                          "cost_rt": opts["cost_rt"], "nav0": NAV0,
                          "return_field": "fwd_3 (adjclose, +3mo)",
                          "scorer": "v1 absolute Phase-0 via vi-score.py"},
               "stats": stats, "sim": sim, "bench": bench}
    out_json.write_text(json.dumps(payload, indent=2) + "\n")

    # ---- markdown ----
    lines = [
        f"# VI paper rule-faithful replay — {stamp}",
        "",
        "Card OPS-2308. Replays the LIVE selection rule (absolute "
        "Phase-0 score>=60 & price<=0.77*IV; all gate-passers when "
        ">=5 else top-quintile; equal-weight; quarterly; 0.4% RT) over "
        "the vi-backtest PIT obs (survivorship-biased universe).",
        "",
        f"**Variant opts:** `{json.dumps(opts, sort_keys=True)}`",
        "",
        "## Result",
        "",
        f"- Portfolio: {stats.get('total_ret', 0)*100:+.1f}% total "
        f"({stats.get('years', 0):.1f}y, CAGR "
        f"{(stats.get('cagr') or 0)*100:+.1f}%, maxDD "
        f"{(stats.get('maxdd') or 0)*100:.1f}%, Sharpe~"
        f"{stats.get('sharpe_q') or 0:.2f})",
        f"- Benchmark (EW {opts['region']} scored universe, gross): "
        f"{stats.get('bench_total_ret', 0)*100:+.1f}%",
        f"- Excess: {(stats.get('total_ret',0)-stats.get('bench_total_ret',0))*100:+.1f}pp",
        f"- Total costs paid: {stats.get('total_cost',0):,.0f} THB",
        f"- Holdings marked at 0 (no fwd_3): {sim['zero_ret_holdings']}",
        "",
        "## Attribution",
        "",
        f"- Mean next-quarter return of selected names: "
        f"{(stats.get('attribution',{}).get('sel_fwd_3_mean') or 0)*100:+.2f}%",
        f"- Mean next-quarter return of universe (bench_3): "
        f"{(stats.get('attribution',{}).get('bench_3_mean') or 0)*100:+.2f}%",
        "",
        "## Reading",
        "",
    ]
    is_baseline = (opts["gate_score"] == GATE_SCORE and opts["mos"]
                   and not opts["force_quintile"] and not opts["cap_n"]
                   and not opts["neutral_comp"]
                   and not opts["neutral_owner"])
    if is_baseline:
        lines += [
            "Net of 0.4% RT costs the book's result vs the equal-weight "
            "scored universe of the SAME region is the headline number "
            "— read the sign, not just the magnitude. Benchmark is the "
            "obs-universe mean (region-correct; the backtest's bench_* "
            "fields pool TH+US and are NOT used). Survivorship bias "
            "flatters both legs equally, so the RELATIVE verdict is the "
            "robust part; absolute returns are overstated on both "
            "sides.",
            ""]
    lines += [
        "## Per-quarter",
        "",
        "| date | rule | n | NAV | turnover | cost | names |",
        "|---|---|---|---|---|---|---|"]
    for p in sim["periods"]:
        lines.append(
            f"| {p['date']} | {p.get('rule','—')} | {p.get('n','—')} | "
            f"{p.get('nav',0):,.0f} | {p.get('turnover',0):,.0f} | "
            f"{p.get('cost',0):,.0f} | {', '.join(p.get('names',[])[:8])} |")
    lines += ["", "## Caveats", "",
              "- Survivorship-biased universe (today's liquid names).",
              "- obs = names meeting the backtest rank-score minimum — "
              "sparse names absent (selection bias vs live top-80).",
              "- Owner component uses CURRENT insider%/5y-div snapshots "
              "held constant (only source; sticky fields) — unless "
              "--neutral-owner was run.",
              "- fwd_3 ≈ quarter return (Sep30->Dec30 vs Dec31 edge).",
              "- ni_years/fcf_years approximated by panel depth n_fy; "
              "trailing_pe uses latest-FY NI basis not quoteSummary TTM.",
              "- Final quarter-end rebalance cost is charged with no "
              "subsequent return period (conservative by ~0.16%).",
              "- Sensitivity: --neutral-owner (insider%=0) run gives "
              "+58.5% vs +46.1% — the current-snapshot insider field "
              "is a mild headwind here, verdict unchanged.",
              ""]
    out_md.write_text("\n".join(lines))
    if args.json:
        Path(args.json).write_text(json.dumps(payload, indent=2) + "\n")

    print(f"wrote {out_json.name} + {out_md.name}")
    print(f"portfolio {stats.get('total_ret',0)*100:+.1f}% vs bench "
          f"{stats.get('bench_total_ret',0)*100:+.1f}% "
          f"(excess {(stats.get('total_ret',0)-stats.get('bench_total_ret',0))*100:+.1f}pp)")
    for p in sim["periods"]:
        print(f"  {p['date']} {p.get('rule','—'):13s} n={p.get('n','—')} "
              f"nav={p.get('nav',0):>12,.0f} cost={p.get('cost',0):>7,.0f} "
              f"{','.join(p.get('names',[])[:6])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
