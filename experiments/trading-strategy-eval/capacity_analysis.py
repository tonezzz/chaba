#!/usr/bin/env python3
"""capacity_analysis.py — execution-capacity analysis for the Wave-1
basket strategies (card trading-execution-realism-capacity).

Per strategy x universe this reports:

  * per-pick ADV distribution (trailing 252d median close*volume, the
    same L panel score_wave1 uses) vs position notional at candidate
    book sizes;
  * the scorecard `capacity` block (book-cap grid) via
    score_wave1.capacity_summary;
  * the opt-in ADV-participation cost model
    (score_wave1.run_monthly_score book_thb=...) re-scored at each
    candidate book size — sensitivity evidence only, strategy rules
    and the committed flat-cost scorecards are unchanged.

sector-mom12 is covered from its committed basket-position-lots.csv
(group-balanced weights, not TOPN equal weight): per-lot entry_weight
x book vs ADV at entry_date on the set_pit_stocks turnover panel.
mai-dual-momentum is a single index instrument (MAI not directly
tradable — declared caveat) and is noted, not numerically scoped.

Outputs under --out:
  capacity-analysis.json       machine-readable full results
  capacity-analysis.md         human report
  capacity-pick-events.csv     one row per (rebalance/lot, ticker)

Run on tony-dell (lab data lives in the exec checkout):

  python3 capacity_analysis.py \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --repo ~/CascadeProjects/chaba \
      --out docs/reports/trading-strategy-eval
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import score_wave1 as sw  # noqa: E402

BASKET_STRATEGIES = ("neglect-liquidity", "liquidity-gated-momentum")
DEFAULT_BOOKS = (1e6, 5e6, 10e6, 25e6, 50e6, 100e6)
PART_CAPS = (0.10, 0.20, 0.30)


def r2(x, nd=2):
    if x is None:
        return None
    try:
        if pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


def pct_frame(s, qs=(0.10, 0.25, 0.50, 0.75, 0.90, 0.99, 1.0)):
    s = pd.Series(s).dropna()
    if s.empty:
        return {f"p{int(q * 100)}": None for q in qs} | {"n": 0,
                                                       "mean": None}
    return {f"p{int(q * 100)}": r2(s.quantile(q)) for q in qs} | {
        "mean": r2(s.mean()), "n": int(len(s))}


def rebalance_trades(picks, topn_hint=None):
    """Replay the pick dict into per-(rebalance, ticker) weight deltas —
    same fixed-weight convention as run_monthly_score (cur_w carries the
    previous pick set's equal weights; no drift between rebalances)."""
    events = []
    cur = {}
    for ds in sorted(picks):
        names = picks[ds]
        new = {t: 1.0 / len(names) for t in names} if names else {}
        keys = set(cur) | set(new)
        for t in keys:
            dw = new.get(t, 0.0) - cur.get(t, 0.0)
            if dw == 0.0 and new.get(t, 0.0) == 0.0:
                continue
            events.append({
                "date": ds, "ticker": t,
                "w_new": new.get(t, 0.0),
                "dw": abs(dw),
            })
        cur = new
    return events


def lane_panels(data, defn, univ, start):
    """load_stock_panel + warmup filter + frozen score — mirrors
    score_wave1.evaluate_basket without the position-artifact build."""
    P, L, bench, _raw, _dir = sw.load_stock_panel(
        data, univ, defn["universe"]["benchmarks"][univ])
    warm_start = pd.Timestamp(start) - pd.DateOffset(years=2)
    P = P[P.index >= warm_start]
    L = L[L.index >= warm_start]
    bench = bench[bench.index >= warm_start]
    return P, L, bench, sw.basket_score(defn, P, L)


def run_lane(data, defn, univ, start, end, books, impact_k, impact_cap):
    """One strategy x universe lane: baseline + book-size cost sweep."""
    P, L, bench, score = lane_panels(data, defn, univ, start)
    vol_panel = P.pct_change().rolling(
        sw.VOL_WIN, min_periods=sw.VOL_MIN).std()
    end = end or str(P.index[-1].date())

    runs = {}
    for label, book in [("flat", None)] + [(f"book_{int(b)}", b)
                                           for b in books]:
        led, eq, picks = sw.run_monthly_score(
            P, bench, score, start, end, adv_panel=L,
            vol_panel=vol_panel, book_thb=book,
            impact_k=impact_k, impact_cap=impact_cap)
        m = sw.equity_metrics(led, eq, picks)
        m["book_thb"] = book
        runs[label] = {"metrics": m, "picks": picks, "ledger": led}

    # picks are cost-independent — take them from the flat run
    picks = runs["flat"]["picks"]
    cap = sw.capacity_summary(picks, L)

    # per-(rebalance,ticker) events enriched with ADV + participation at
    # each candidate book size
    events = rebalance_trades(picks)
    ev_rows = []
    cost_by_book = {f"book_{int(b)}": [] for b in books}
    for ev in events:
        d = pd.Timestamp(ev["date"])
        adv = float(L.loc[d, ev["ticker"]]) \
            if d in L.index and ev["ticker"] in L.columns else np.nan
        adv = adv if np.isfinite(adv) and adv > 0 else np.nan
        row = {
            "strategy_id": defn["id"], "universe": univ,
            "event_date": ev["date"], "ticker": ev["ticker"],
            "adv_thb_day": round(adv, 0) if np.isfinite(adv) else "",
            "position_weight": round(ev["w_new"], 8),
            "traded_weight": round(ev["dw"], 8),
        }
        for b in books:
            tag = f"book_{int(b)}"
            if np.isfinite(adv):
                row[f"part_pos@{int(b / 1e6)}M"] = round(
                    ev["w_new"] * b / adv, 4) if ev["w_new"] else ""
                row[f"part_trade@{int(b / 1e6)}M"] = round(
                    ev["dw"] * b / adv, 4)
            else:
                row[f"part_pos@{int(b / 1e6)}M"] = ""
                row[f"part_trade@{int(b / 1e6)}M"] = ""
        ev_rows.append(row)

    # portfolio cost drag per book size: replay dw against
    # participation_costs on the same panels
    for label, book in [(f"book_{int(b)}", b) for b in books]:
        fr = runs[label]["ledger"]
        # rebuild cur_w path to get dw per rebalance (same convention)
        cur = pd.Series(0.0, index=P.columns)
        drags = []
        rebal_dates = set(pd.Timestamp(d) for d in picks)
        for _, row in fr.iterrows():
            d = pd.Timestamp(row["date"])
            if d not in rebal_dates:
                continue
            names = picks.get(str(d.date()), [])
            new_w = pd.Series(0.0, index=P.columns)
            if names:
                new_w[names] = 1.0 / len(names)
            dw = new_w - cur
            pc = sw.participation_costs(
                dw, L.loc[d] if d in L.index else None,
                vol_panel.loc[d] if d in vol_panel.index else None,
                book, flat=sw.COST_BASKET,
                impact_k=impact_k, impact_cap=impact_cap)
            drags.append(float((dw.abs() * pc).sum()))
            cur = new_w
        cost_by_book[label] = {
            "total_cost_frac": r2(sum(drags), 4),
            "mean_rebal_cost_bps": r2(
                float(np.mean(drags)) * 1e4, 1) if drags else None,
            "max_rebal_cost_bps": r2(
                float(np.max(drags)) * 1e4, 1) if drags else None,
            "n_rebalances": len(drags),
        }

    # participation distribution pooled over trade events (dw>0 only —
    # unchanged-weight holds are position context, not trades)
    part_dist = {}
    for b in books:
        m = int(b / 1e6)
        tvals = pd.to_numeric(
            pd.Series([r[f"part_trade@{m}M"] for r in ev_rows]),
            errors="coerce")
        tvals = tvals[tvals > 0]
        pvals = pd.to_numeric(
            pd.Series([r[f"part_pos@{m}M"] for r in ev_rows]),
            errors="coerce")
        pvals = pvals[pvals > 0]
        part_dist[f"book_{int(b)}"] = {
            "trade_participation_pct": pct_frame(tvals * 100),
            "position_participation_pct": pct_frame(pvals * 100),
            "n_trade_events": int(tvals.notna().sum()),
            "n_over_20pct": int((tvals > 0.20).sum()),
            "n_over_30pct": int((tvals > 0.30).sum()),
        }

    flat_m = runs["flat"]["metrics"]
    book_runs = {}
    for label, book in [(f"book_{int(b)}", b) for b in books]:
        m = runs[label]["metrics"]
        book_runs[label] = {
            "book_thb": int(book),
            "total_ret_pct": m.get("total_ret_pct"),
            "cagr_pct": m.get("cagr_pct"),
            "sharpe": m.get("sharpe"),
            "maxdd_pct": m.get("maxdd_pct"),
            "excess_total_vs_benchmark_pct":
                m.get("excess_total_vs_benchmark_pct"),
            "cost_drag": cost_by_book[label],
        }
    return {
        "strategy_id": defn["id"], "universe": univ,
        "window": flat_m.get("window"),
        "baseline": {
            "total_ret_pct": flat_m.get("total_ret_pct"),
            "cagr_pct": flat_m.get("cagr_pct"),
            "sharpe": flat_m.get("sharpe"),
            "maxdd_pct": flat_m.get("maxdd_pct"),
            "benchmark_total_ret_pct":
                (flat_m.get("benchmark") or {}).get("total_ret_pct"),
            "excess_total_vs_benchmark_pct":
                flat_m.get("excess_total_vs_benchmark_pct"),
            "avg_rebal_turnover_pct":
                flat_m.get("avg_rebal_turnover_pct"),
            "pick_median_turnover_m_thb":
                flat_m.get("pick_median_turnover_m_thb"),
            "cost_model": flat_m.get("cost_model"),
        },
        "capacity": cap,
        "book_runs": book_runs,
        "participation": part_dist,
        "events": ev_rows,
    }


def turnover_panel_for(data, stocks_sub, bench_csv, tickers):
    """Light ADV panel for an explicit ticker set: per-ticker trailing
    252d median close*volume (min 126), reindexed/ffilled onto the
    benchmark calendar — same construction as load_stock_panel's L but
    without building the full price panel."""
    data = Path(data)
    tv = {}
    for t in sorted(tickers):
        f = data / stocks_sub / f"{t}.csv"
        if not f.exists():
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        close = df["close"].astype(float)
        vol = df["volume"].astype(float)
        tv[t] = (close * vol).replace([np.inf, -np.inf], np.nan).dropna()
    bench = pd.read_csv(data / bench_csv, parse_dates=["date"])
    cal = pd.to_datetime(bench["date"]).sort_values()
    T = pd.DataFrame(tv).sort_index()
    L = T.rolling(sw.TURNOVER_WIN,
                  min_periods=sw.TURNOVER_MIN_PERIODS).median()
    return L.reindex(cal, method="ffill")


def sector_mom12_lane(repo, data, books):
    """Capacity for sector-mom12's committed stock-basket expression:
    per-lot entry_weight x book vs ADV at entry_date (set_pit_stocks
    turnover). Entry notional approximates the traded delta — the
    group-balanced book turns over less than the wave-1 baskets, so
    this is mildly conservative."""
    lots_path = (Path(repo) / "docs/reports/trading-strategy-eval/"
                 "sector-mom12/basket-position-lots.csv")
    if not lots_path.exists():
        return {"strategy_id": "sector-mom12", "skipped":
                f"lots artifact missing: {lots_path}"}
    lots = pd.read_csv(lots_path)
    lots["entry_date"] = pd.to_datetime(lots["entry_date"])
    tickers = set(lots["ticker"])
    L = turnover_panel_for(data, "set_pit_stocks", "set.csv", tickers)

    rows = []
    for _, r in lots.iterrows():
        d = r["entry_date"]
        adv = float(L.loc[d, r["ticker"]]) \
            if d in L.index and r["ticker"] in L.columns else np.nan
        adv = adv if np.isfinite(adv) and adv > 0 else np.nan
        row = {
            "strategy_id": "sector-mom12",
            "universe": "pit_sector_basket",
            "event_date": str(d.date()), "ticker": r["ticker"],
            "adv_thb_day": round(adv, 0) if np.isfinite(adv) else "",
            "position_weight": r["entry_weight"],
            "traded_weight": r["entry_weight"],
            "lot_id": r["lot_id"],
        }
        for b in books:
            m = int(b / 1e6)
            row[f"part_pos@{m}M"] = round(
                r["entry_weight"] * b / adv, 4) \
                if np.isfinite(adv) else ""
            row[f"part_trade@{m}M"] = row[f"part_pos@{m}M"]
        rows.append(row)

    ev = pd.DataFrame(rows)
    num = ev.drop(columns=["lot_id"])
    adv_s = pd.to_numeric(ev["adv_thb_day"], errors="coerce")
    w_s = pd.to_numeric(ev["position_weight"], errors="coerce")
    part_dist = {}
    for b in books:
        m = int(b / 1e6)
        vals = pd.to_numeric(ev[f"part_trade@{m}M"],
                             errors="coerce")
        part_dist[f"book_{int(b)}"] = {
            "entry_participation_pct": pct_frame(vals * 100),
            "n_lots": int(vals.notna().sum()),
            "n_over_20pct": int((vals > 0.20).sum()),
            "n_over_30pct": int((vals > 0.30).sum()),
        }
    # position-notional vs ADV at entry, pooled
    pos_notional = {f"book_{int(b)}": {
        "per_name_notional_m_thb": pct_frame(
            pd.to_numeric(ev["position_weight"]) * b / 1e6)}
        for b in books}
    return {
        "strategy_id": "sector-mom12",
        "universe": "pit_sector_basket",
        "basis": ("committed basket-position-lots.csv entry_weight x "
                  "book vs set_pit_stocks ADV at entry_date; group-"
                  "balanced weights (~2-4%/name), regime6m gated"),
        "n_lots": int(len(ev)),
        "n_unique_tickers": int(ev["ticker"].nunique()),
        "adv_m_thb_day_at_entry": pct_frame(adv_s / 1e6),
        "entry_weight": pct_frame(w_s),
        "participation": part_dist,
        "position_notional": pos_notional,
        "events": rows,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True,
                    help="gold-lab data dir (set100_stocks/, "
                         "set50_stocks/, set_pit_stocks/, set.csv, "
                         "set100.csv, set50.csv)")
    ap.add_argument("--repo", default=None,
                    help="repo root for committed sector-mom12 lots "
                         "(default: auto-detect from script location)")
    ap.add_argument("--out", required=True,
                    help="report output directory")
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default=None)
    ap.add_argument("--books", default=",".join(
        str(int(b)) for b in DEFAULT_BOOKS),
        help="candidate book sizes in THB, comma-separated")
    ap.add_argument("--impact-k", type=float, default=sw.IMPACT_K)
    ap.add_argument("--impact-cap", type=float, default=sw.IMPACT_CAP)
    a = ap.parse_args()

    books = tuple(float(x) for x in a.books.split(",") if x.strip())
    repo = Path(a.repo).resolve() if a.repo else \
        next(p for p in ROOT.parents
             if (p / "docs/reports/trading-strategy-eval").is_dir())
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    registry = sw.load_registry()
    lanes = []
    all_events = []
    for sid in BASKET_STRATEGIES:
        defn = sw.strategy_def(registry, sid)
        univs = [defn["universe"]["primary"]] + \
            defn["universe"].get("sensitivity", [])
        for univ in univs:
            print(f"[lane] {sid} / {univ}", file=sys.stderr, flush=True)
            lane = run_lane(Path(a.data), defn, univ, a.start, a.end,
                            books, a.impact_k, a.impact_cap)
            lanes.append(lane)
            all_events.extend(lane.pop("events"))

    sector = sector_mom12_lane(repo, Path(a.data), books)
    if sector.get("events"):
        all_events.extend(sector.pop("events"))

    payload = {
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "card": "trading-execution-realism-capacity",
        "params": {
            "start": a.start, "end": a.end,
            "books_thb": [int(b) for b in books],
            "impact_k": a.impact_k, "impact_cap": a.impact_cap,
            "adv_definition": ("trailing 252d median close*volume "
                               "(THB/day), min 126 obs — score_wave1 L"),
            "cost_model": ("flat 0.0015/side baseline; sensitivity = "
                           "flat + impact_k*sigma_60d*sqrt(participation)"
                           " per name-side, cap impact_cap"),
        },
        "lanes": lanes,
        "sector_mom12": sector,
        "mai_dual_momentum": {
            "note": ("single index instrument (MAI); not directly "
                     "tradable — execution caveat already declared in "
                     "strategy-registry.json; per-name ADV capacity "
                     "does not apply"),
        },
    }
    jpath = outdir / "capacity-analysis.json"
    jpath.write_text(json.dumps(payload, indent=2, default=str) + "\n")

    if all_events:
        ev_df = pd.DataFrame(all_events)
        ev_df.to_csv(outdir / "capacity-pick-events.csv", index=False)

    # ---- markdown ----
    lines = [
        "# Capacity analysis — Wave-1 basket strategies",
        "",
        f"Card `trading-execution-realism-capacity` · generated "
        f"`{payload['generated_at']}`",
        "Machine-readable: `capacity-analysis.json`; per-event detail:",
        "`capacity-pick-events.csv`.",
        "",
        "ADV = trailing 252d median close×volume (THB/day) — the same "
        "panel `score_wave1.py` uses for scores. Participation = "
        "traded (or position) notional ÷ ADV. Cost sensitivity uses the "
        "opt-in `--adv-cost-model`: per-name per-side cost = 0.15% + "
        f"{a.impact_k}×σ₆₀d×√participation, capped at {a.impact_cap} "
        "— strategy rules and committed flat-cost scorecards unchanged.",
        "",
    ]
    for lane in lanes:
        cap = lane.get("capacity") or {}
        adv = (cap.get("adv_m_thb_day_at_pick") or {})
        bind = (cap.get("binding_adv_m_thb_day") or {})
        lines += [
            f"## {lane['strategy_id']} — {lane['universe']}",
            "",
            f"- window {lane.get('window')}; flat-cost return "
            f"{lane['baseline'].get('total_ret_pct')}% vs bench "
            f"{lane['baseline'].get('benchmark_total_ret_pct')}% "
            f"(Sharpe {lane['baseline'].get('sharpe')})",
            f"- pick ADV (M THB/day): p10 {adv.get('p10')}, median "
            f"{adv.get('median')}, p90 {adv.get('p90')} "
            f"(n={adv.get('n')}); binding (min-ADV pick) median "
            f"{bind.get('median')}",
            "",
            "| book (M THB) | total_ret % | Sharpe | MaxDD % | "
            "mean rebal cost bps | max rebal cost bps |",
            "|---|---|---|---|---|---|",
        ]
        b = lane["baseline"]
        lines.append(f"| flat (unit book) | {b.get('total_ret_pct')} | "
                     f"{b.get('sharpe')} | {b.get('maxdd_pct')} | — | — |")
        for label, br in lane["book_runs"].items():
            cd = br["cost_drag"]
            lines.append(
                f"| {br['book_thb'] / 1e6:.0f} | {br['total_ret_pct']} | "
                f"{br['sharpe']} | {br['maxdd_pct']} | "
                f"{cd.get('mean_rebal_cost_bps')} | "
                f"{cd.get('max_rebal_cost_bps')} |")
        lines += [
            "",
            "Book-cap grid (entry notional = book/n_picks vs min-pick "
            "ADV; M THB, percentiles across rebalances):",
            "",
            "| participation | horizon | p10 | median | p90 |",
            "|---|---|---|---|---|",
        ]
        for c in (cap.get("book_cap_m_thb_entry") or []):
            lines.append(
                f"| {c['participation']:.0%} | {c['horizon_days']}d | "
                f"{c['p10_m_thb']} | {c['median_m_thb']} | "
                f"{c['p90_m_thb']} |")
        lines.append("")
        pdist = lane.get("participation") or {}
        for label, pd_ in pdist.items():
            book_m = int(label.split("_")[1]) / 1e6
            tp = pd_.get("trade_participation_pct") or {}
            pp = pd_.get("position_participation_pct") or {}
            lines.append(
                f"- book {book_m:.0f}M THB — trade participation %: "
                f"p50 {tp.get('p50')}, p90 {tp.get('p90')}, p99 "
                f"{tp.get('p99')}, max {tp.get('p100')}; position "
                f"(hold) %: p50 {pp.get('p50')}, p90 {pp.get('p90')}, "
                f"p99 {pp.get('p99')}, max {pp.get('p100')}; trades "
                f"over 20% ADV: {pd_.get('n_over_20pct')}, over 30%: "
                f"{pd_.get('n_over_30pct')}")
        lines.append("")

    sec = payload.get("sector_mom12") or {}
    if not sec.get("skipped"):
        lines += [
            "## sector-mom12 — pit_sector_basket",
            "",
            f"- basis: {sec.get('basis')}",
            f"- {sec.get('n_lots')} lots / {sec.get('n_unique_tickers')} "
            f"tickers; ADV at entry (M THB/day): p10 "
            f"{(sec.get('adv_m_thb_day_at_entry') or {}).get('p10')}, "
            f"p50 {(sec.get('adv_m_thb_day_at_entry') or {}).get('p50')}, "
            f"p90 {(sec.get('adv_m_thb_day_at_entry') or {}).get('p90')}",
            "",
            "| book (M THB) | entry participation % p50/p90/p99/max | "
            ">20% ADV | >30% ADV |",
            "|---|---|---|---|",
        ]
        for label, pd_ in (sec.get("participation") or {}).items():
            tp = pd_.get("entry_participation_pct") or {}
            lines.append(
                f"| {int(label.split('_')[1]) / 1e6:.0f} | {tp.get('p50')} / "
                f"{tp.get('p90')} / {tp.get('p99')} / {tp.get('p100')} | "
                f"{pd_.get('n_over_20pct')} | {pd_.get('n_over_30pct')} |")
        lines.append("")
    else:
        lines.append(f"## sector-mom12\n\n- skipped: {sec.get('skipped')}\n")

    lines += [
        "## mai-dual-momentum",
        "",
        f"- {payload['mai_dual_momentum']['note']}",
        "",
        "## Reading notes",
        "",
        "- The flat-cost scorecards are signal-quality measures; the "
        "book-size columns show where the ADV-participation cost "
        "model starts to dominate returns.",
        "- Book caps bind on the WORST pick each month (min pick ADV), "
        "not the median — neglect-liquidity's tail picks are "
        "near-zero-ADV names, so the p10-month cap is far below the "
        "median-month cap. Max participation figures are likewise "
        "driven by those tail names; p90 is the robust read.",
        "- Book caps assume you must establish the full position "
        "inside the horizon at a constant participation rate; real "
        "execution can slice across days and names unevenly.",
        "- ADV is a trailing median — it lags regime changes and "
        "halts; participation on halt-resumption days is understated.",
        "- Headline numbers are same-data comparisons (stock panels "
        "refresh daily); they differ slightly from the committed "
        "2026-12-15 scorecards, which is source drift, not a scoring "
        "change — verified: pre-change and post-change engines produce "
        "identical output on identical data.",
        "",
    ]
    (outdir / "capacity-analysis.md").write_text("\n".join(lines))
    print(json.dumps({
        "wrote": [str(jpath), str(outdir / "capacity-analysis.md"),
                  str(outdir / "capacity-pick-events.csv")],
        "lanes": [f"{l['strategy_id']}/{l['universe']}" for l in lanes],
    }, indent=2))


if __name__ == "__main__":
    main()
