#!/usr/bin/env python3
"""Generate per-God wiki stub pages for the trading-strategy-evaluation
program (card god-wiki-pages-template).

Reads strategy-registry.json + wave1-scorecards.json + the wave-1 ledger
CSVs and emits one wikitext file per God under
experiments/trading-strategy-eval/wiki-pages/. Publish with:

    python3 experiments/trading-strategy-eval/god_wiki_pages.py --emit
    # writes .wiki files
    for f in experiments/trading-strategy-eval/wiki-pages/*.wiki; do
      curl -s -X POST "$BOARD_API/wiki/page" -H 'Content-Type: application/json' \
        -d "{\"title\":\"$(basename $f .wiki | tr '_' '/')\",\"wikitext\":$(python3 -c 'import json,sys;print(json.dumps(open(sys.argv[1]).read()))' $f),\"from\":\"devin\"}"
    done

Namespace decision (2026-12-15): Reports:Trading-Gods/<Name> — sibling of
the canonical master page Reports:Trading-Strategy-Evaluation-Program and
its /Journal subpage; Reports: is already allowlisted on the /wiki/page
door and keeps strategy evidence out of the Education: lesson namespace.
"""
import csv
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
LEDGER_DIR = REPO / "docs/reports/trading-strategy-eval"
OUT_DIR = ROOT / "wiki-pages"
DATA_END = "2026-12-11"
GENERATED = "2026-12-19"
MASTER = "[[Reports:Trading-Strategy-Evaluation-Program]]"


def load_json(p):
    return json.loads((REPO / p).read_text())


REGISTRY = load_json("experiments/trading-strategy-eval/strategy-registry.json")
SCORECARDS = load_json("docs/reports/trading-strategy-eval/wave1-scorecards.json")
SC_BY_ID = {s["id"]: s for s in SCORECARDS["strategies"]}
# Per-God scorecards outside wave1-scorecards.json (e.g. vi-quality-value
# evaluated under docs/reports/trading-strategy-eval/<id>/scorecard.json).
for _extra in (REPO / "docs/reports/trading-strategy-eval").glob("*/scorecard.json"):
    try:
        for _s in json.loads(_extra.read_text()).get("strategies", []):
            SC_BY_ID[_s["id"]] = _s
    except (OSError, json.JSONDecodeError):
        pass
# Trendline family per-phase per-cell scorecards (plural filename, subdir).
for _tl_phase in ("trendline-phase1", "trendline-phase2"):
    _tl_sc = (REPO / "docs/reports/trading-strategy-eval" / _tl_phase
              / "trendline-scorecards.json")
    if _tl_sc.exists():
        try:
            for _s in json.loads(_tl_sc.read_text()).get("strategies", []):
                SC_BY_ID[_s["id"]] = _s
        except (OSError, json.JSONDecodeError):
            pass
REG_BY_ID = {s["id"]: s for s in REGISTRY["strategies"]}


def ledger_stats(ledger_name):
    """Yearly returns, year-end equity, exposure, maxDD from a ledger CSV."""
    path = LEDGER_DIR / ledger_name
    if not path.exists():
        # per-experiment subdirectories (e.g. trendline-phase1/)
        matches = sorted(LEDGER_DIR.glob(f"*/{ledger_name}"))
        path = matches[0] if matches else path
    if not path.exists():
        return None
    rows = list(csv.DictReader(path.open()))
    if not rows:
        return None
    first, last = {}, {}
    expo_days = 0
    peak, mdd = 0.0, 0.0
    for r in rows:
        y = r["date"][:4]
        e, b = float(r["eq"]), float(r["bench_eq"])
        if y not in first:
            first[y] = (e, b)
        last[y] = (e, b)
        if int(r.get("n_hold") or 0) > 0:
            expo_days += 1
        peak = max(peak, e)
        mdd = min(mdd, e / peak - 1.0)
    years = []
    for y in sorted(first):
        fe, fb = first[y]
        le, lb = last[y]
        years.append({
            "year": y,
            "strat": (le / fe - 1) * 100 if fe else 0.0,
            "bench": (lb / fb - 1) * 100 if fb else 0.0,
            "eq_end": le,
            "bench_end": lb,
        })
    return {
        "years": years,
        "exposure_pct": expo_days / len(rows) * 100,
        "maxdd_pct": mdd * 100,
        "n_days": len(rows),
        "final": (float(rows[-1]["eq"]), float(rows[-1]["bench_eq"])),
        "start": rows[0]["date"],
        "end": rows[-1]["date"],
        "path": str(path.relative_to(REPO)),
    }


def fnum(x, nd=1):
    return f"{x:.{nd}f}"


def pct(x, nd=1):
    return f"{x:+.{nd}f}%" if x is not None else "n/a"


def yearly_table(stats):
    out = ["{| class=\"wikitable sortable\"",
           "! Year !! Strategy return !! Benchmark return !! Strategy equity (yr-end) !!",
           "|-"]
    first = True
    for y in stats["years"]:
        if not first:
            out.append("|-")
        first = False
        out.append(f"| {y['year']} || {pct(y['strat'])} || {pct(y['bench'])} || {fnum(y['eq_end'], 2)}x")
    out.append("|}")
    return "\n".join(out)


def equity_mermaid(stats, title):
    yrs = stats["years"]
    xs = ", ".join(y["year"] for y in yrs)
    s = ", ".join(fnum(y["eq_end"], 2) for y in yrs)
    b = ", ".join(fnum(y["bench_end"], 2) for y in yrs)
    hi = max(max(y["eq_end"], y["bench_end"]) for y in yrs)
    return ("<graph-mermaid>\nxychart-beta\n"
            f"    title \"{title}\"\n"
            f"    x-axis [{xs}]\n"
            f"    y-axis \"equity index\" 0 --> {fnum(hi * 1.1, 1)}\n"
            f"    line [{s}]\n"
            f"    line [{b}]\n"
            "</graph-mermaid>\n"
            "<small>''Two lines: strategy (top) vs benchmark (bottom). "
            "Year-end marks only; daily series lives in the repo ledger. "
            "If this chart fails to render, the yearly table below is the "
            "canonical data.''</small>")


def scorecard_table(sc_id):
    sc = SC_BY_ID.get(sc_id)
    if not sc:
        return "_No baseline scorecard yet — see next experiment._"
    ev = sc.get("evidence", {})
    bench = ev.get("benchmark") or {}
    sens = ev.get("sensitivities") or []
    rows = [
        ("Evaluation window", f"{ev.get('window',[None,None])[0]} → {ev.get('window',[None,None])[1]}"),
        ("Total return", pct(ev.get("total_ret_pct"))),
        ("CAGR", pct(ev.get("cagr_pct"))),
        ("Sharpe", fnum(ev.get("sharpe"), 2) if ev.get("sharpe") is not None else "n/a"),
        ("Max drawdown", pct(ev.get("maxdd_pct"))),
        ("Exposure", f"{ev.get('exposure_pct'):.1f}%" if ev.get("exposure_pct") is not None else "n/a"),
        ("Benchmark total return", pct(bench.get("total_ret_pct"))),
        ("Benchmark Sharpe", fnum(bench.get("sharpe"), 2) if bench.get("sharpe") is not None else "n/a"),
        ("Rebalances", str(ev.get("n_rebalances", "n/a"))),
        ("Final holdings", ev.get("final_holdings") or "n/a"),
        ("Definition hash", sc.get("definition_hash", "n/a")),
        ("Holdout", f"{sc.get('holdout_start') or '—'} → {sc.get('holdout_end') or '—'}"),
    ]
    out = ["{| class=\"wikitable\"",
           "! Metric !! Value !!",
           "|-"]
    first = True
    for k, v in rows:
        if not first:
            out.append("|-")
        first = False
        out.append(f"| {k} || {v}")
    out.append("|}")
    if sens:
        out.append("\n'''Sensitivity runs (same window):'''")
        out.append("{| class=\"wikitable\"\n! Variant !! Return !! Sharpe !! MaxDD !!\n|-")
        first = True
        for s in sens:
            if not first:
                out.append("|-")
            first = False
            lab = s.get("label") or s.get("universe") or \
                "-".join(s.get("window", ["?"]))
            out.append(f"| {lab} || {pct(s.get('total_ret_pct'))} || "
                       f"{fnum(s.get('sharpe'),2) if s.get('sharpe') is not None else 'n/a'} || "
                       f"{pct(s.get('maxdd_pct'))}")
        out.append("|}")
    return "\n".join(out)


def episodes_table(sc_id, universe=None, n=6):
    """Top/bottom closed episodes from basket-position-episodes.csv.

    Reads the canonical wave-1 file plus per-strategy subdirectory
    copies (e.g. sector-mom12/basket-position-episodes.csv) so God pages
    whose episodes live outside the wave-1 ledger still render §11.
    """
    paths = [LEDGER_DIR / "basket-position-episodes.csv"]
    paths += sorted(LEDGER_DIR.glob("*/basket-position-episodes.csv"))
    rows = []
    for path in paths:
        if not path.exists():
            continue
        rows += [r for r in csv.DictReader(path.open())
                 if r["strategy_id"] == sc_id
                 and r["status"] == "closed"
                 and (universe is None or r["universe"] == universe)]
    if not rows:
        return ""
    rows.sort(key=lambda r: float(r["actual_net_return_pct"] or 0))
    pick = rows[:3] + rows[-3:] if len(rows) > 6 else rows
    out = ["{| class=\"wikitable sortable\"",
           "! Ticker !! Entry !! Exit !! Net return !! MFE !! MAE !!",
           "|-"]
    first = True
    for r in pick:
        if not first:
            out.append("|-")
        first = False
        out.append(f"| {r['ticker']} || {r['entry_date']} → {r['exit_date']} || "
                   f"{pct(float(r['actual_net_return_pct'] or 0))} || "
                   f"{pct(float(r['mfe_pct'] or 0))} || {pct(float(r['mae_pct'] or 0))}")
    out.append("|}")
    out.append(f"<small>''{len(rows)} closed episodes on file; showing worst 3 + best 3 by net return. "
               "Full table: <code>docs/reports/trading-strategy-eval/basket-position-episodes.csv</code> "
               "(canonical) and per-strategy <code>&lt;id&gt;/basket-position-episodes.csv</code> subdirs.</small>")
    return "\n".join(out)


def oracle_block(sc_id):
    """Canonical basket-Oracle numbers from the master page / scorecards."""
    return ORACLE.get(sc_id)


ORACLE = {
    "neglect-liquidity": (
        "Canonical SET100 basket-Oracle (v3, primary lane): 58 closed "
        "episodes — actual median +9.73%, pure-Oracle median +58.50%, "
        "pure capture 23.23%, constrained capture 85.03%. PIT-universe "
        "capture median ≈ -22.1% — negative evidence. Current-constituent "
        "numbers are artifact-tainted (lookahead through non-membership)."
    ),
    "liquidity-gated-momentum": (
        "Canonical SET100 basket-Oracle: 363 closed episodes — actual "
        "median -2.39%, pure-Oracle median +13.05%, pure capture "
        "-20.66%, constrained capture 61.27%. Re-spec pass: every gate "
        "variant (ungated, 10M/20M/50M/100M/200M floors, q25) kept "
        "negative capture (-11.6% to -20.7% median) — the momentum factor "
        "itself anti-predicted hindsight on this machinery."
    ),
    "mai-dual-momentum": (
        "54 canonical round-trips: actual median -0.10%, cost-aware "
        "Oracle median +0.20% among positive-cost episodes, capture "
        "100.0%, regret 0.0pp median. Most whipsaws are too short for a "
        "cost-covered timing improvement; mean regret is dominated by "
        "the 2020–2022 long trade (actual +93.09% vs Oracle +129.13%)."
    ),
    "sector-mom12": (
        "Stock-basket expression (BoP PIT members of top-tercile fine "
        "sectors, group-balanced, regime6m gated): 1,093 closed episodes "
        "from 3,674 lots — actual mean +4.92%/median −0.30%, hindsight "
        "capture mean −59.9%/median −4.4%, constrained capture mean "
        "−44.0%/median +70.4%, median hindsight regret 11.7pp. "
        "Exit-timing lens only — edge is monthly selection+regime, not "
        "per-position exits. Scored 2026-12-15 by score_sector_basket.py "
        "under card god-sector-rotation-contract."
    ),
    "vi-quality-value": (
        "Not run — quarterly equal-weight selection book over ~7-20 "
        "names is outside the episode-level basket-Oracle machinery "
        "built for daily-trading strategies. Cross-sectional evidence "
        "instead: vi-eval-2026-12-14.md rank-IC and the PIT book sim's "
        "+10.4pp excess vs the honest EW candidate bench."
    ),
    "trend-donchian": (
        "289 canonical BUY→SELL round-trip episodes across the 8 "
        "basket-ew cells (trendline-oracle-replay.json, phase-1 "
        "2026-12-19): median actual episode −0.35%…−1.53% net vs "
        "hindsight-oracle median +1.7%…+4.4% per window; win rate "
        "33–47%; index legs N/A per phase-0 freeze (single-instrument "
        "mark-only expressions). Signal captures little of available "
        "per-episode timing — consistent with the ≈B&H portfolio read."
    ),
    "trend-donchian-index": (
        "N/A — index-only legs are single-instrument mark-only "
        "expressions; the basket-position Oracle machinery does not "
        "apply (phase-0 freeze). Shares trend-donchian's basket-cell "
        "oracle evidence where relevant."
    ),
    "trend-regression-channel": (
        "289-episode basket oracle shared with the family run "
        "(trendline-oracle-replay.json): T2 basket cells are the "
        "worst in the family — L20 82 episodes, net mean −0.43%, "
        "win 26%, median hindsight capture −77.8%. Index legs N/A "
        "per freeze."
    ),
    "trend-pivot-trendline": (
        "N/A — index-only legs are single-instrument mark-only "
        "expressions; the basket-position Oracle machinery does not "
        "apply (phase-0 freeze). Phase-2 scored 2026-12-19: canonical "
        "cell x3 index expressions, verdict incubate-forward (weak)."
    ),
}


def header(title, registry_id, status, horizon, asset):
    return f"""= {title} — God page =

<div style="border-left:4px solid #4f46e5;padding:.6rem 1rem;margin:.8rem 0;background:#f8fafc">
'''Status: {status}''' — horizon {horizon} · asset class {asset}. Registry id <code>{registry_id}</code> in <code>experiments/trading-strategy-eval/strategy-registry.json</code>.
</div>

''Part of {MASTER} — the per-God evidence layer defined in its §2 "One page per God". This page is populated from the registry, wave-1 scorecards and repo reports as of {GENERATED}; refresh automation is a queued follow-up (card <code>god-benchmark-wiki-refresh</code>). Template: <code>experiments/trading-strategy-eval/god_wiki_pages.py</code>.''
"""


def page(title, registry_id, status, horizon, asset,
         definition, hypothesis, fails, scorecard_id=None,
         ledger=None, ledger_label=None, signal_timeline=None,
         sensitivity_note=None, oracle_key=None, pros=None, cons=None,
         failure_modes=None, verdict=None, next_exp=None,
         extra_sections=None, source_files=None):
    stats = ledger_stats(ledger) if ledger else None
    parts = [header(title, registry_id, status, horizon, asset)]
    parts.append(f"== 1. Plain-language definition ==\n\n{definition}")
    parts.append(f"== 2. Edge hypothesis — why it should work ==\n\n{hypothesis}")
    parts.append(f"== 3. When it fails ==\n\n{fails}")
    parts.append("== 4. Baseline scorecard ==\n\n" + scorecard_table(scorecard_id))
    if stats:
        parts.append(f"== 5. Equity curve ({ledger_label or ledger}) ==\n\n"
                     + equity_mermaid(stats, f"{title} equity vs benchmark")
                     + "\n\n" + yearly_table(stats))
        parts.append("== 6. Drawdown ==\n\n"
                     f"Max drawdown on the daily ledger: <b>{pct(stats['maxdd_pct'])}</b> "
                     f"({stats['start']} → {stats['end']}, {stats['n_days']} trading days). "
                     "Daily equity series: <code>" +
                     stats.get("path", "docs/reports/trading-strategy-eval/" + ledger) +
                     "</code>.")
        parts.append("== 7. Rolling Sharpe ==\n\n"
                     "_Not yet computed as a rolling series — queued under the "
                     "benchmark-refresh automation. Baseline full-window Sharpe is in §4._")
        parts.append("== 8. Exposure ==\n\n"
                     f"Invested {stats['exposure_pct']:.1f}% of trading days "
                     f"({stats['n_days']}-day ledger).")
        parts.append("== 9. Yearly / regime returns ==\n\n"
                     "Year-end equity and calendar-year returns vs benchmark "
                     "(table in §5):")
        out = ["{| class=\"wikitable\"", "! Year !! Strategy !! Benchmark !!",
               "|-"]
        first = True
        for y in stats["years"]:
            if not first:
                out.append("|-")
            first = False
            out.append(f"| {y['year']} || {pct(y['strat'])} || {pct(y['bench'])}")
        out.append("|}")
        parts.append("\n".join(out))
    else:
        parts.append("== 5–9. Charts & return decomposition ==\n\n"
                     "_Pending — no ledger/scorecard artifacts yet. The template "
                     "slots are: equity curve (mermaid xychart or table), "
                     "drawdown, rolling Sharpe, exposure, yearly/regime "
                     "returns. Populate when the first scorecard lands._")
    if signal_timeline:
        parts.append(f"== 10. Signal timeline ==\n\n{signal_timeline}")
    else:
        parts.append("== 10. Signal timeline ==\n\n_pending_")
    ep = episodes_table(scorecard_id) if scorecard_id else ""
    parts.append("== 11. Trade table ==\n\n" + (ep or "_No position-episode ledger for this God yet._"))
    parts.append("== 12. Parameter sensitivity ==\n\n" +
                 (sensitivity_note or "_Single frozen parameterisation so far; sensitivity sweep pending._"))
    ok = oracle_key or scorecard_id
    parts.append("== 13. Oracle comparison ==\n\n" +
                 (ORACLE.get(ok) if ok else "_Oracle replay not yet run for this God._"))
    parts.append("== 14. Pros / cons ==\n\n" +
                 ("'''Pros'''\n" + "\n".join(f"* {p}" for p in (pros or ["_"])) +
                  "\n\n'''Cons'''\n" + "\n".join(f"* {c}" for c in (cons or ["_"]))))
    parts.append("== 15. Known failure modes ==\n\n" +
                 ("\n".join(f"* {m}" for m in (failure_modes or ["_none recorded yet_"]))))
    parts.append("== 16. Verdict & next experiment ==\n\n" +
                 (f"'''Verdict: {verdict}'''\n\n" + (next_exp or "_TBD_")))
    if extra_sections:
        for h, body in extra_sections:
            parts.append(f"== {h} ==\n\n{body}")
    if source_files:
        parts.append("== Sources ==\n\n" + "\n".join(
            f"* <code>{s}</code>" for s in source_files))
    parts.append(f"<small>''Generated {GENERATED} by "
                 "<code>experiments/trading-strategy-eval/god_wiki_pages.py</code> "
                 "from strategy-registry.json + wave1 scorecards + ledgers. "
                 "Verified against repo artifacts; wiki is the human surface, "
                 "the repo is the machine source.''</small>")
    return "\n\n".join(parts) + "\n"


def build_pages():
    pages = {}

    # ---------- Wave-1 Gods ----------
    reg = REG_BY_ID["neglect-liquidity"]
    pages["Neglect-Liquidity"] = page(
        "Neglect/Liquidity God", "neglect-liquidity",
        "retired 2026-12-14 (Tony decision, card neglect-pit-universe-rescore)",
        "H3 months", "thai-equities",
        definition=("Each month-end, rank SET100 stocks by trailing 252-day "
                    "median daily turnover (close×volume) and buy the bottom "
                    "10 — the most-neglected, least-traded names — equal "
                    "weight. Rebalance monthly; 0.15% cost on turnover."),
        hypothesis=("Neglected low-turnover Thai stocks earn a "
                    "liquidity/neglect premium because fewer participants "
                    "price them efficiently."),
        fails=("Illiquidity that can't actually be traded; the premium may "
               "be compensation for holding un-priceable names through "
               "halts/delistings; and — fatally here — the edge may be a "
               "data artifact rather than a premium."),
        scorecard_id="neglect-liquidity",
        ledger="ledger_neglect-liquidity_set100_stocks.csv",
        ledger_label="SET100 current-constituent (artifact-tainted)",
        signal_timeline=("87 month-end rebalances over 2016-01-04 → "
                         "2026-12-11; basket always fully invested "
                         "(98.5% exposure). Final holdings: AURA,CHG,GFPT,"
                         "JTS,MEGA,MOSHI,MRDIYT,QH,STGT,TOA. Shadow-alert "
                         "episodes administratively closed as "
                         "<code>strategy-retired</code> tombstones "
                         "2026-12-14."),
        sensitivity_note=("SET50 sensitivity lane: +267.3% / Sharpe 0.77 / "
                          "maxDD -38.5% on current constituents. True-PIT "
                          "rescore (the deciding evidence): SET100 PIT "
                          "-22.9% / Sharpe -0.03 / maxDD -61.3% vs +18.3% "
                          "bench; SET50 PIT -1.2% / 0.08 / -52.6% vs "
                          "+23.2% bench (v3 missing-close policy). Mechanism: "
                          "lookahead through index non-membership — JTS "
                          "+19,158% episode ran 2016→2022 while JTS was not "
                          "a SET100 member (joined 2025-01)."),
        oracle_key="neglect-liquidity",
        pros=["Simple, fully specified rules; cheap to run",
              "Large nominal equity curve on current constituents",
              "PIT rescore machinery now exists and caught the artifact"],
        cons=["Current-constituent numbers are void — survivorship/lookahead",
              "Severe drawdown even in the flattering version (-63.8%)",
              "PIT collapse means no evidence of a real premium on index members"],
        failure_modes=["Lookahead through index non-membership (confirmed)",
                       "Illiquidity/halts making bottom-turnover names untradable",
                       "Delisting tail risk not charged in the backtest"],
        verdict=("RETIRED — the headline edge was a point-in-time artifact, "
                 "not a neglect premium. Same p-it-artifact family as "
                 "stock-mom6."),
        next_exp=("Honest resurrection lives on a NEW God page: "
                  "[[Reports:Trading-Gods/Pit-Liquidity-Premium]] tests "
                  "bottom-turnover across ALL listed SET names (not index "
                  "members) under true PIT by construction (card "
                  "god-pit-native-liquidity-premium)."),
        source_files=["docs/reports/2026-12-14-neglect-liquidity-pit-universe.md",
                      "docs/reports/trading-strategy-eval/data-quality-execution-realism.md",
                      "docs/reports/trading-strategy-eval/ledger_neglect-liquidity_set100_stocks.csv",
                      "docs/reports/trading-strategy-eval/wave1-scorecards.json"],
    )

    pages["Liquidity-Gated-Momentum"] = page(
        "Liquidity-Gated Momentum God", "liquidity-gated-momentum",
        "retired 2026-12-14 (card liq-momentum-demote-or-respec, Tony: respec-then-decide)",
        "H3 months", "thai-equities",
        definition=("At each month-end, keep SET100 stocks whose trailing "
                    "252-day median daily turnover ≥ 50M THB, rank "
                    "survivors by 126-day momentum (mom6) descending, hold "
                    "top 10 equal weight. 0.15% cost on turnover."),
        hypothesis=("Momentum selection may work only after removing names "
                    "too illiquid to trade honestly; raw momentum otherwise "
                    "becomes a neglected-small-name proxy."),
        fails=("If the momentum factor itself has no positive expectancy "
               "after costs, gating liquidity cannot rescue it — which is "
               "exactly what the re-spec pass found."),
        scorecard_id="liquidity-gated-momentum",
        ledger="ledger_liquidity-gated-momentum_set100_stocks.csv",
        ledger_label="SET100 (current constituents)",
        signal_timeline=("Monthly rebalance basket; SET50 sensitivity lane "
                         "also scored (+117.7% / Sharpe 0.46 in the slice-1 "
                         "baseline — universe-sensitive even before "
                         "retirement)."),
        sensitivity_note=("Re-spec pass docs/reports/trading-strategy-eval/"
                          "respec-liqgate/: ungated mom6 +371.6% equity but "
                          "Oracle capture -13.4%; floors 10M/20M/50M/100M/"
                          "200M and relative q25 gate ALL kept negative "
                          "median capture (-11.6% to -20.7%). The gate was "
                          "not the cause — mom6 anti-predicts per-position "
                          "hindsight on this machinery. Ungated mom6's "
                          "equity curve is the known survivorship-inflated "
                          "momentum premium (PIT mom6 +28.9%/Sharpe 0.22; "
                          "stock-mom6 marked dead)."),
        oracle_key="liquidity-gated-momentum",
        pros=["Liquidity floor is a real-world constraint worth testing",
              "Full artifact trail retained for provenance"],
        cons=["Negative Oracle capture in every variant",
              "Survivorship-inflated universe",
              "Momentum factor anti-predicts hindsight on this machinery"],
        failure_modes=["Momentum premium is a survivorship artifact (confirmed family)",
                       "Per-position hindsight anti-correlation — selection picks losers",
                       "Universe sensitivity (SET50 vs SET100 disagree)"],
        verdict=("RETIRED — not because the gate failed but because the "
                 "underlying factor has negative evidence under the "
                 "canonical Oracle."),
        next_exp=("Momentum family stays dead on current-constituent data; "
                  "any revival needs true-PIT universe + a different "
                  "selection horizon. See [[Reports:Trading-Gods/Stock-Mom6]]."),
        source_files=["docs/reports/trading-strategy-eval/respec-liqgate/respec-scorecards.json",
                      "docs/reports/trading-strategy-eval/ledger_liquidity-gated-momentum_set100_stocks.csv",
                      "docs/reports/trading-strategy-eval/wave1-scorecards.json"],
    )

    pages["MAI-Dual-Momentum"] = page(
        "MAI Dual-Momentum God", "mai-dual-momentum",
        "incubate-paper — sole surviving Wave-1 God", "H2 weeks–H3 months",
        "thai-equity-index (MAI)",
        definition=("Long MAI when 126-day MAI momentum > 0 AND 126-day "
                    "USD/THB momentum < 0; exit to flat when MAI close < "
                    "SMA200. 100% long or flat, 0.15% per side. Signal at "
                    "close fills at that close, earns from next close."),
        hypothesis=("MAI long exposure is favorable when MAI momentum is "
                    "positive while USD/THB momentum is negative (domestic "
                    "equity strength + stable currency); the SMA200 filter "
                    "avoids bear regimes."),
        fails=("MAI is an index, not a tradable instrument — the 2026-12-15 "
               "proxy study found NO adequate executable proxy (best "
               "tracker is a 199-name equal-weight basket at corr 0.81 "
               "but ~0.5M THB/day median member turnover; all SET ETFs "
               "track large/dividend names; no MAI futures exist). Also: "
               "long flat stretches (24.3% exposure) mean most of the "
               "edge is a few good regimes; whipsaw costs can eat the "
               "timing gain."),
        scorecard_id="mai-dual-momentum",
        ledger="ledger_mai-dual-momentum.csv",
        signal_timeline=("54 canonical round-trips over the window; "
                         "position state FLAT/LONG flips recorded daily in "
                         "the ledger (<code>pos</code>/<code>action</code> "
                         "columns). Shadow-alert lane tracks transitions "
                         "daily (trading-shadow-alerts, 07:45 ICT) and "
                         "journals them to "
                         "[[Reports:Trading-Strategy-Evaluation-Program/Journal]]."),
        sensitivity_note=("Trailing-10y sensitivity: +49.5% vs -65.7% bench, "
                          "Sharpe 0.55, maxDD -20.9% (2016-12-13 → "
                          "2026-12-11). MTF-gated variants exist as "
                          "sensitivity candidates, not the base God."),
        oracle_key="mai-dual-momentum",
        pros=["Only Wave-1 survivor; positive vs deeply negative benchmark",
              "Low exposure (24.3%) → small drawdown (-20.9%)",
              "Clean daily signal, live shadow-alert lane already running",
              "Oracle capture 100% median — execution is not the problem"],
        cons=["MAI not directly tradable — proxy study 2026-12-15 found none adequate",
              "Edge concentrated in few regimes (2021 +72.4%)",
              "Signal-only evidence; stays in incubate-paper"],
        failure_modes=["No executable instrument (blocking — confirmed 2026-12-15)",
                       "Regime dependency — long flat periods earn nothing",
                       "FX leg (USD/THB momentum) is a coarse proxy for capital flows"],
        verdict=("INCUBATE/PAPER — mild positive signal-quality evidence; "
                 "promotion blocked: no adequate executable proxy exists "
                 "(see [[Reports:Trading-Gods/Mai-Executable-Proxy]])."),
        next_exp=("[[Reports:Trading-Gods/Mai-Executable-Proxy]] — proxy "
                  "question answered 2026-12-15 (no adequate proxy). Only "
                  "remaining path: PIT mai universe + capacity-constrained "
                  "basket, likely uneconomic at current liquidity."),
        source_files=["docs/reports/trading-strategy-eval/ledger_mai-dual-momentum.csv",
                      "docs/reports/trading-strategy-eval/wave1-oracle-replay.md",
                      "docs/reports/trading-strategy-eval/wave1-scorecards.json"],
    )

    # ---------- Dead stock-level Gods ----------
    dead_common = dict(
        horizon="H3 months", asset="thai-equities",
        scorecard_id=None, ledger=None,
    )
    pages["Stock-Mom6"] = page(
        "Stock-Level Momentum Factor (mom6 top-10)", "stock-mom6",
        "dead — p-it-artifact (retired from scoring 2026-12-14)",
        "H3 months", "thai-equities (SET50)",
        definition=("Monthly: rank SET50 stocks by 126-trading-day "
                    "close-to-close momentum, hold top 10 equal weight "
                    "with drift; 0.15%×turnover cost. Source: "
                    "<code>set_factor_paper.py --score mom6</code>."),
        hypothesis="Past 6-month winners among SET50 stocks keep winning (momentum premium).",
        fails=("On the true point-in-time universe the basket collapses "
               "from +183%/Sharpe 0.58 (current constituents) to +28.9%/"
               "0.22 (SET50 PIT) and +38.2%/0.25 (SET100 PIT); the "
               "liquidity-gated variant is ~flat (+10.1%)."),
        sensitivity_note=("PIT rescore docs/reports/2026-12-13-set-momentum-"
                          "pit-universe.md — same rules, membership gated "
                          "by set_constituents_pit.csv + 45d liveness."),
        oracle_key=None,
        pros=["Canonical example of the survivorship lesson"],
        cons=["Edge was a p-it-artifact — do not re-test on "
              "current-constituent data"],
        failure_modes=["Survivorship/lookahead through index membership (confirmed)",
                       "Delisted names absent from current-constituent data"],
        verdict="DEAD — no stock-level factor survives PIT.",
        next_exp="None — kept for provenance only; excluded from wave scoring.",
        source_files=["docs/reports/2026-12-13-set-momentum-pit-universe.md",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    pages["Stock-DualMom"] = page(
        "Stock-Level Dual Momentum Basket", "stock-dualmom",
        "dead — p-it-artifact (retired from scoring 2026-12-14)",
        "H3 months", "thai-equities",
        definition=("Per-stock timing: LONG a stock when its mom6m > 0 AND "
                    "USD/THB mom6m < 0; exit when price < SMA200. Capital "
                    "split equally across LONG names; 0.15% per side on "
                    "flips. Source: <code>set_stock_paper.py --strategy "
                    "dualmom</code>."),
        hypothesis="Per-stock dual-momentum timing beats buy-hold.",
        fails=("Both timing baskets LOST to buy-hold in-sample "
               "(-19%/-36%, set-factor-paper job note); the stock-level "
               "momentum family fails on true PIT universe."),
        oracle_key=None,
        pros=["Clean per-stock signal timing convention"],
        cons=["In-sample negative; family dead on PIT"],
        failure_modes=["Same survivorship artifact family as stock-mom6",
                       "Per-stock whipsaw costs at monthly signal frequency"],
        verdict="DEAD — timing strategies lost to buy-hold even before PIT.",
        next_exp="None — provenance only.",
        source_files=["docs/reports/2026-12-13-set-momentum-pit-universe.md",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    pages["Stock-Trend"] = page(
        "Stock-Level Trend Basket", "stock-trend",
        "dead — p-it-artifact (retired from scoring 2026-12-14)",
        "H3 months", "thai-equities",
        definition=("Per-stock trend timing: enter when px > SMA200 and "
                    "r5 ≤ 0; exit when r5 > +3% or px < SMA200. Capital "
                    "split equally across LONG names. Source: "
                    "<code>set_stock_paper.py --strategy trend</code>."),
        hypothesis="Per-stock trend timing beats buy-hold.",
        fails=("Same family failure — timing strategies lost to buy-hold "
               "in-sample (-19%/-36%) and the momentum family fails PIT."),
        oracle_key=None,
        pros=["Simple rule, easy to audit"],
        cons=["In-sample negative; family dead on PIT"],
        failure_modes=["Survivorship artifact family",
                       "Whipsaw at trend boundaries"],
        verdict="DEAD — provenance only.",
        next_exp="None.",
        source_files=["docs/reports/2026-12-13-set-momentum-pit-universe.md",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    # ---------- Sector momentum ----------
    pages["Sector-Mom12"] = page(
        "SET Sector Momentum 12m + Regime Gate", "sector-mom12",
        "incubate-paper — registered 2026-12-14, holdout 2026-12-14→2027-03-31, forward OOS accumulating",
        "H1 month", "thai-equity-sectors",
        definition=("Monthly: compute trailing-12-month momentum per fine "
                    "SET sector (industry-group, ~15 usable groups, "
                    "equal-weight member returns, ≥2 members); hold the "
                    "top tercile (≥6 groups) equal weight; flat the month "
                    "when SET trailing-6m return ≤ 0 (regime6m gate). "
                    "0.15%×|Δw| cost. Registered form is mark-only sector "
                    "weights; the tradeable expression (stock basket: "
                    "BoP PIT members of picked groups, group-balanced EW, "
                    "45d liveness) scored 2026-12-15 under "
                    "god-sector-rotation-contract."),
        hypothesis=("Fine-level sector trailing-12m momentum predicts "
                    "next-month sector returns, conditioned on the SET "
                    "trailing-6m regime — momentum crashes when the market "
                    "trend breaks."),
        fails=("The regime6m gate was SELECTED on the same 2007→2026 "
               "window (in-sample selection bias; DSR 0.21 @ N=1000 does "
               "not clear multiple testing). Sector map is a current "
               "snapshot, not point-in-time (bounded — see registry "
               "pit_sector_check). ~43 delisted UNKNOWNs excluded."),
        scorecard_id="sector-mom12",
        signal_timeline=("PIT-correct rescore 2007-01-31 → 2026-12-14: "
                         "mark-only BoP group ledger +362.7% total, CAGR "
                         "8.02%, Sharpe 0.56, maxDD −37.4% vs SET "
                         "buy-hold +114.2%. Stock-basket daily +339.4%, "
                         "CAGR 7.7%, Sharpe 0.59, maxDD −41.5%, excess "
                         "+219.4pp, invested 57.2% of days. Forward OOS "
                         "holdout 2026-12-14→2027-03-31 accumulating via "
                         "<code>set-sector-paper</code> job (monthly) — "
                         "ledger_sector_sector-mom12{,-oos}_*.csv on "
                         "tony-dell ~/set-eval/paper."),
        sensitivity_note=("OPS-2369 eval (docs/reports/set-sector-rotation-"
                          "2026-12-14.md): fine-level mom12 spread "
                          "+17.4%/yr in bull regime (t=3.84, hit 65.7%) vs "
                          "−5.3%/yr in bear — real-but-modest, "
                          "regime-conditioned. Lead-lag linkage NOT "
                          "supported (OPS-2446, negative). Basket-Oracle "
                          "episode stats in §13."),
        oracle_key="sector-mom12",
        ledger="sector-mom12/ledger_sector_basket_daily.csv",
        ledger_label="stock-basket daily ledger",
        pros=["Regime conditioning matches the known momentum-crash pattern",
              "Fine granularity beats coarse in eval",
              "Edge survives PIT membership fix AND stock-level implementation (+339% vs +120% bench)",
              "Contract complete: registered + frozen holdout + forward OOS accumulating"],
        cons=["Gate + all parameters selected on the scored window — in-sample selection bias",
              "Sector map is current-snapshot, not point-in-time",
              "Basket maxDD −41.5% worse than mark-only −37.4% (single-name gap risk)",
              "Modest bull-regime spread (+17.4%/yr) vs costs"],
        failure_modes=["Regime gate overfit to the evaluation window",
                       "Sector classification snapshot bias (current mapping)",
                       "Sector ETFs thin — basket execution is the assumed vehicle, not yet piloted"],
        verdict=("INCUBATE-PAPER — registered under contract 2026-12-15; "
                 "edge survives PIT + tradeable-expression checks; forward "
                 "OOS holdout (→2027-03-31) decides."),
        next_exp=("Forward OOS: set-sector-paper monthly ledger through "
                  "holdout end 2027-03-31; TRL stage-7 review at ≥63 paper "
                  "OOS days (~2027-02-15). Optional: sector-history source "
                  "→ PIT sector map rebuild before any pilot."),
        source_files=["docs/reports/set-sector-rotation-2026-12-14.md",
                      "docs/reports/trading-strategy-eval/sector-mom12/scorecard.json",
                      "docs/reports/trading-strategy-eval/sector-mom12/sector-basket-scorecard.json",
                      "docs/reports/edge-exhaust/sector-mom12-pit-2026-12-15.json",
                      "experiments/trading-strategy-eval/score_sector_basket.py",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    # ---------- New candidates (stubs) ----------
    pages["Pit-Liquidity-Premium"] = page(
        "PIT-Native Liquidity Premium (all listed SET names)",
        "pit-liquidity-premium (candidate — not yet in registry strategies[])",
        "candidate — queued (card god-pit-native-liquidity-premium)",
        "H3 months", "thai-equities — ALL listed names",
        definition=("Rank ALL ~400 SET-listed names (not just index "
                    "members) by trailing turnover; hold the "
                    "bottom-decile/quintile neglected names equal weight; "
                    "monthly rebalance. Universe = every name with valid "
                    "PIT price+turnover data and 45d liveness — point-in-"
                    "time by construction."),
        hypothesis=("The liquidity premium is a real academic factor and "
                    "may live OUTSIDE index membership — the index-member "
                    "version ([[Reports:Trading-Gods/Neglect-Liquidity]]) "
                    "collapsed on PIT (-23.5%) possibly because the effect "
                    "isn't there, possibly because index members are too "
                    "liquid to be neglected."),
        fails=("If the premium requires names too illiquid to trade at "
               "size, it fails the execution-realism contract. If the "
               "neglect effect was entirely the lookahead artifact, this "
               "also dies — that is the honest test."),
        sensitivity_note="_Pending first scorecard._",
        oracle_key=None,
        pros=["Tests the factor where it should actually exist",
              "PIT machinery (set_pit_stocks + members_on optional + "
              "score_wave1_pit.py) already built",
              "Cheap elimination per Tony directive"],
        cons=["Breadth dilutes the signal vs a 10-name basket",
              "True-PIT all-universe data quality is the risk"],
        failure_modes=["Illiquidity beyond tradable size",
                       "Delisting tail in the long tail of listings",
                       "Turnover measure noise on thin names"],
        verdict="CANDIDATE — honest resurrection of the retired Neglect idea.",
        next_exp=("Build all-listed PIT universe panel, register in "
                  "strategy-registry.json, run baseline scorecard vs "
                  "equal-weight all-universe benchmark under the standard "
                  "contract."),
        source_files=["docs/ssot/kanban/cards/god-pit-native-liquidity-premium.yml"],
    )

    pages["Vi-Quality-Value"] = page(
        "VI Quality-Value God", "vi-quality-value",
        "incubate-paper — PIT-honest: flat absolute, +10.4pp vs bench; forward OOS accumulating",
        "H3–H4 months-years", "thai-equities (VI framework)",
        scorecard_id="vi-quality-value",
        definition=("Quality/value/dividend composite selects Thai stocks "
                    "— a months-years holding-period selection input, not "
                    "a timing trigger. Live rule (vi-paper.py): vi-score v1 "
                    "absolute score≥60 & price≤0.77·IV gated book, "
                    "top-quintile fallback, equal-weight, quarterly, "
                    "0.4% RT cost, TH top-80 turnover universe."),
        hypothesis=("Quality-at-a-reasonable-price Thai stocks compound "
                    "over years; dividends and value provide the return "
                    "engine where daily-trading signals have all failed."),
        fails=("Value traps; sector decay (vi-sector-decay report); the "
               "current VI layer-2 entry trigger is on the program's "
               "do-not-prioritize list; US-degenerate flags exist. On the "
               "honest PIT universe the live rule is ~flat absolute "
               "(CAGR -0.04%, Sharpe 0.09, maxDD -47%) — the +10.4pp "
               "excess is vs a benchmark that itself lost -10.6%."),
        sensitivity_note=("PIT book sim sensitivities (same window, "
                          "docs/reports/edge-exhaust/vi-th-pit-book-tr-"
                          "2026-12-15.md): rank-percentile scorer on PIT "
                          "+36.4% total / Sharpe 0.48; current80 "
                          "(survivorship-biased) v1abs +61.8% / Sharpe "
                          "0.70 — survivorship bound ~21.8pp on excess. "
                          "Full VI research base: docs/reports/vi-*.md."),
        oracle_key="vi-quality-value",
        pros=["Different horizon class (H3–H4) — diversifies away from "
              "the dead daily signals",
              "Live paper ledger since 2026-12-13 (vi-paper-ledger.json) "
              "= declared frozen holdout with kill/promotion machinery",
              "PIT rescore done: survivorship bias bounded (~1-3pp "
              "residual on excess), honest bench beat +10.4pp, 72% "
              "quarterly hit",
              "Large existing evidence base (vi-eval 13-strategy "
              "scoreboard, cohort decay, sector decay)"],
        cons=["PIT absolute return ~flat — edge is relative-to-bench, "
              "and the bench is a weak EW candidate portfolio",
              "Scorer-semantics sensitivity is large (rank +36.4% vs "
              "v1abs -0.2% on identical PIT picks universe)",
              "Only 18 quarterly observations; IC stats suffer "
              "overlapping-window optimism; DSR does not clear",
              "Layer-2 trigger specifically deprioritized; US sleeve "
              "degenerate"],
        failure_modes=["Value traps in cyclical sectors",
                       "Universe survivorship (bounded but material: "
                       "~22pp excess inflation on current80)",
                       "Dividend/corporate-action data quality "
                       "(Yahoo restatements; dark-cohort delisted names "
                       "unscorable)",
                       "2025-style edge decay cohorts (vi-sector-decay)"],
        verdict="INCUBATE — keep the live paper track as arbiter; do not adopt on backtest evidence, do not reject while the PIT book beats its honest bench and kill criteria stay un-tripped.",
        next_exp=("Forward OOS decides: vi-paper-ledger accumulates "
                  "quarterly; re-score at >=4 refreshes against the "
                  "PROMO bar. Open question worth a card: rank vs v1abs "
                  "scorer semantics (+36.4% vs -0.2% on PIT) — register "
                  "as a shadow variant before touching the live selector."),
        source_files=["docs/reports/trading-strategy-eval/vi-quality-value/scorecard.json",
                      "docs/reports/trading-strategy-eval/vi-quality-value/scorecard.md",
                      "docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.md",
                      "docs/reports/edge-exhaust/pit-universe-delisted-2026-12-15.md",
                      "docs/reports/edge-exhaust/vi-score-pit-audit-2026-12-15.md",
                      "docs/reports/vi-paper-ledger.json",
                      "docs/reports/vi-eval-2026-12-14.md",
                      "docs/reports/vi-verdict-report-2026-12-14.md",
                      "docs/ssot/kanban/cards/god-vi-quality-value.yml"],
    )

    pages["Session-Intraday"] = page(
        "Session/Intraday God (H0)", "session-intraday",
        "candidate — eval1 2026-12-15 + gap-fade revival 2026-12-18 both rejected at cost; CAND-1 breadth tilt remains sole incubate",
        "H0 minutes–hours / H1 days", "thai-equities intraday",
        definition=("Intraday session-timing edges on SET names: opening-"
                    "range, first-hour momentum, lunch-gap, close drift, "
                    "breadth-conditioned afternoon momentum. 5m/15m/1h "
                    "bars from the set-intraday collector (106 symbols, "
                    "live since 2026-12-14 17:15 ICT)."),
        hypothesis=("Session microstructure creates short-horizon "
                    "predictability — e.g. strong-breadth mornings "
                    "continue into the afternoon."),
        fails=("Transaction costs dominate at H0: eval1 (2026-12-15, "
               "23 pre-registered variants on 49,996 symbol-days) found "
               "orb1h anti-predictive on stocks, first-hour momentum and "
               "close-trend ~zero edge, closing-auction unobservable in "
               "the feed; the only real gross effect — stock lunch-gap "
               "fade — was revived 2026-12-18 (13 variants): gap-down-"
               "long confirmed (+16.7–18.5bp gross, day-t 5–7, long-"
               "only) but still needs ≤~15–18bp RT vs the 30bp bar; "
               "passive-limit cheaper execution falsified by adverse "
               "selection; deep-gap (≤−1%) nets positive only on the "
               "survivorship-flagged thin tier. Baseline Oracle ceiling "
               "+140bp/day mean shows the ceiling is high but no simple "
               "rule reaches it."),
        sensitivity_note=("Baseline docs/reports/trading-strategy-eval/"
                          "session-intraday-baseline.md (49,890 "
                          "symbol-days, 106 symbols, 2024-12-16 → "
                          "2026-12-14): CAND-1 breadth-conditioned "
                          "afternoon momentum tilt ≈ +12bp net per traded "
                          "day on 31–74 event days (day-level t≈3.2, "
                          "74% hit). Eval1 "
                          "docs/reports/trading-strategy-eval/"
                          "session-intraday-h0-eval1-2026-12-15.md: "
                          "orb1h/fh1-cont/fh1-rev/gap-fade/gap-cont/"
                          "auc-mom/close-trend × {idx,liq,all} + 15m "
                          "sensitivity — all fail cost. Revival "
                          "docs/reports/trading-strategy-eval/"
                          "session-gapfade-revival-2026-12-18.md: "
                          "gap-down-long +16.7–18.5bp gross confirmed "
                          "but sub-cost; limit-entry execution "
                          "adversely selected; deep-gap all-tier-only."),
        oracle_key=None,
        pros=["Only untouched horizon class; collector now accumulating "
              "honest forward data",
              "Breadth-conditioned tilt is a real, cost-aware survivor",
              "Same-day Oracle quantifies the ceiling",
              "eval1 cheaply retired the four canonical H0 setups"],
        cons=["CAND-1 event-day sample small; needs 6–12 months of "
              "15m/5m bars",
              "Full-market breadth history incomplete",
              "Real spread/cost evidence still missing",
              "Closing-auction prints absent from Yahoo feed",
              "Execution vehicle undecided"],
        failure_modes=["Cost drag kills sub-30bp edges (eval1: 6/7 "
                       "setups dead or sub-cost)",
                       "Breadth measure currently partial-universe",
                       "H0 signals are the most multiple-testing-prone",
                       "pm_open proxy less verified for stocks than "
                       "indexes"],
        verdict=("INCUBATE forward-paper only — CAND-1 breadth-conditioned "
                 "afternoon tilt is the sole survivor; eval1 rejected "
                 "all four canonical setups and the 2026-12-18 gap-fade "
                 "revival confirmed the edge is real (gap-down-long) "
                 "but still sub-cost with no cheaper execution vehicle "
                 "on this feed. God retires if CAND-1's forward paper "
                 "also fails."),
        next_exp=("Forward re-run ~2027-01-25 on accumulated 15m/5m bars "
                  "is the OOS arbiter for CAND-1. Gap-fade revival "
                  "needs real ≤15bp RT cost evidence (SET spread/fee "
                  "schedule, maker rebates, block crosses) or ~6mo more "
                  "intraday accumulation for forward persistence of the "
                  "gap-down side — either requires fresh registration."),
        source_files=["docs/reports/trading-strategy-eval/session-intraday-baseline.md",
                      "docs/reports/trading-strategy-eval/session-intraday-baseline.json",
                      "docs/reports/trading-strategy-eval/session-intraday-h0-eval1-2026-12-15.md",
                      "docs/reports/trading-strategy-eval/session-intraday-h0-eval1-2026-12-15.json",
                      "docs/reports/trading-strategy-eval/session-gapfade-revival-2026-12-18.md",
                      "docs/reports/trading-strategy-eval/session-gapfade-revival-2026-12-18.json",
                      "docs/ssot/kanban/cards/god-session-intraday-h0.yml",
                      "docs/ssot/kanban/cards/god-session-intraday-h0-eval1.yml",
                      "docs/ssot/kanban/cards/god-session-gap-fade-revival.yml"],
    )

    proxy_scorecard = ""
    psc_path = (REPO / "docs/reports/trading-strategy-eval/"
                "mai-proxy-2026-12-15/proxy-scorecard.json")
    if psc_path.exists():
        psc = json.loads(psc_path.read_text())
        rows = ["{| class=\"wikitable sortable\"",
                "! Candidate !! Corr vs MAI !! TE (ann.) !! "
                "Dual-mom native !! Dual-mom MAI-sig !!",
                "|-"]
        first = True
        base = psc.get("mai_index_dualmom") or {}
        base_s = (f"{pct(base.get('total_ret_pct'))} / "
                  f"{fnum(base.get('sharpe'), 2)}")
        rows.append(f"| MAI index (untradeable) || — || — || "
                    f"{base_s} || —")
        first = False
        for name, v in (psc.get("candidates") or {}).items():
            t = v.get("tracking") or {}
            pn = v.get("dualmom_proxy_native") or {}
            ms = v.get("dualmom_mai_signal_on_proxy") or {}
            def cell(d):
                if not d:
                    return "n/a"
                return (f"{pct(d.get('total_ret_pct'))} / "
                        f"{fnum(d.get('sharpe'), 2)}")
            if not first:
                rows.append("|-")
            first = False
            rows.append(
                f"| {name} || {fnum(t.get('corr_daily'), 2)} || "
                f"{pct(t.get('te_ann_pct'))} || {cell(pn)} || {cell(ms)}")
        rows.append("|}")
        proxy_scorecard = "\n".join(rows)

    pages["Mai-Executable-Proxy"] = page(
        "MAI Executable Proxy",
        "mai-proxy (evaluated 2026-12-15 — no adequate executable proxy)",
        "evaluated — verdict: NO ADEQUATE PROXY",
        "inherits H2–H3", "thai-equity-index proxy instruments",
        definition=("Find the best tradeable instrument that tracks MAI "
                    "exposure so [[Reports:Trading-Gods/MAI-Dual-Momentum]] "
                    "can leave signal-only status. Candidates tested: "
                    "TDEX.BK ETF, equal-weight / turnover-weighted baskets "
                    "of current mai constituents, SET mid-small-cap ETF "
                    "(BMSCG), SET100 ETF (BSET100), SET-high-dividend ETF "
                    "(1DIV), MAI futures."),
        hypothesis=("A low-tracking-error, liquid proxy preserves enough "
                    "of the dual-momentum signal to make the strategy "
                    "actually tradeable."),
        fails=("If no instrument tracks MAI with acceptable tracking "
               "error + liquidity, the sole surviving Wave-1 God stays "
               "signal-only forever."),
        sensitivity_note=("_Full candidate scorecard in §17._"),
        oracle_key=None,
        pros=["Unblocked the only surviving Wave-1 God question — answer is no",
              "MAI-constituent universe assembled (199 current members, "
              "name-matched to tickers)"],
        cons=["No MAI futures exist (TFEX lists SET50 futures only)",
              "Every SET ETF tracks large/dividend names, not mai "
              "(best corr 0.69 = BMSCG, which trades ~0.02M THB/day — dead)",
              "Equal-weight mai basket tracks best (corr 0.81) but "
              "median member turnover is 0.52M THB/day and liquid "
              "subsets lose the signal",
              "Current-membership basket carries survivorship lookahead "
              "(basket B&H +14~22% vs MAI −68%)"],
        failure_modes=["Tracking error swamps the timing edge",
                       "Proxy liquidity worse than signal decay",
                       "Survivorship-inflated basket returns mimic a "
                       "tradeable edge that isn't there"],
        verdict="NO ADEQUATE PROXY — MAI dual-momentum remains "
                "signal-quality evidence only; do not promote.",
        next_exp=("Keep mai-dual-momentum in incubate-paper. The only "
                  "remaining path is a point-in-time mai universe + "
                  "capacity-constrained basket — likely uneconomic at "
                  "0.5M THB/day median member turnover. Report: "
                  "docs/reports/2026-12-15-mai-executable-proxy.md"),
        extra_sections=[
            ("17. Proxy candidate scorecard (2026-12-15)",
             "Daily-return correlation / tracking error vs MAI index "
             "(2015→2026-12-14) and dual-momentum re-run on each proxy "
             "series (same exact_rules, 0.15%/side; 'MAI-sig' = signals "
             "computed on the published MAI index, P&L on the proxy).\n\n"
             + (proxy_scorecard or "_scorecard json missing_")),
        ],
        source_files=[
            "docs/ssot/kanban/cards/god-mai-executable-proxy.yml",
            "docs/reports/2026-12-15-mai-executable-proxy.md",
            "docs/reports/trading-strategy-eval/mai-proxy-2026-12-15/proxy-scorecard.json",
            "experiments/trading-strategy-eval/mai_proxy_eval.py",
        ],
    )

    pages["News-Event-Overlay"] = page(
        "News/Event Overlay God", "news-event",
        "research candidate — sentiment as regime gate, NOT standalone signal",
        "H1–H2", "cross-asset (gold/THB/SET)",
        definition=("Use news-sentiment scores as an overlay/gate on "
                    "existing Gods — e.g. suppress entries when sentiment "
                    "is extremely against the position, or as a "
                    "volatility-regime filter for sizing — not as a "
                    "directional signal."),
        hypothesis=("Directional news alpha was already tested and "
                    "rejected (OPS-2290); the untested use is sentiment "
                    "as regime context on top of proven signals."),
        fails=("If sentiment extremes don't predict volatility regimes or "
               "don't improve gate capture/drawdown on MAI/sector "
               "signals, the overlay adds noise."),
        sensitivity_note="_Sentiment backtest negative directionally; overlay tests pending._",
        oracle_key=None,
        pros=["Bilingual pipeline live (daily scores, market page, wiki digest)",
              "Cheaper to test as gate than building new signal",
              "n~30 days scores accumulating"],
        cons=["Short sentiment history",
              "Overlay on what? — depends on other Gods surviving"],
        failure_modes=["Sentiment lag vs price",
                       "Small sample → overfit gate thresholds"],
        verdict="RESEARCH — directional signal rejected; overlay hypothesis open.",
        next_exp=("Card god-news-event-overlay: (a) extreme-negative "
                  "sentiment → forward volatility? (b) sentiment-"
                  "divergence → reversals? (c) gate test on MAI dual-mom "
                  "or sector-mom12."),
        source_files=["docs/ssot/kanban/cards/god-news-event-overlay.yml"],
    )

    pages["Mean-Reversion"] = page(
        "Mean-Reversion God", "mean-reversion",
        "queued — Tony directive 2026-12-14", "H1–H2", "thai-equities / FX / gold",
        definition=("Fade stretched short-term moves: Ornstein-Uhlenbeck "
                    "framework (deviation from mean pulled back at speed "
                    "kappa, half-life = ln2/kappa), ADF stationarity "
                    "pre-check, rolling Hurst regime gate (trade only when "
                    "H < 0.45), volume-climax confirmation. Candidate "
                    "venues in order: SET100-PIT stock z-score "
                    "(|z|>2 enter, |z|<0.5 exit, |z|>3.5 stop), "
                    "cointegrated pairs, index-level USD/THB + XAU."),
        hypothesis=("'All downtrends eventually revert' — but honestly: "
                    "single prices usually FAIL ADF; spreads/cointegrated "
                    "pairs are the honest venue; regime gate prevents "
                    "catching falling knives in trending regimes."),
        fails=("Trends persist — reversion in a trending regime is "
               "suicide without the Hurst gate; single-name z-scores are "
               "non-stationary by construction."),
        sensitivity_note="_OU/ADF/Hurst/volume-climax machinery queued (OPS-2475/2476/2477)._",
        oracle_key=None,
        pros=["Methodologically honest spec — stationarity pre-checks "
              "built in",
              "Cross-cutting Hurst regime detector benefits all Gods"],
        cons=["Unproven — registry slot was 'unproven'",
              "Needs the PIT stock panel + new z-score machinery"],
        failure_modes=["Non-stationary prices (ADF fail)",
                       "Regime gate lag",
                       "Volume-climax false positives"],
        verdict="QUEUED — evaluate under the standard contract.",
        next_exp="Card god-mean-reversion: z-score reversion on SET100-PIT first, pairs variant if thin.",
        source_files=["docs/ssot/kanban/cards/god-mean-reversion.yml"],
    )

    pages["Gold-Macro"] = page(
        "Gold Macro God (reference/control)", "gold-macro",
        "active benchmark/reference — most mature pipeline", "H0–H2",
        "gold/XAU/THB/USD + macro",
        definition=("The existing gold trading system: XAU/THB/USD "
                    "regime + momentum signals driving paper ledgers and "
                    "alerts. Reference implementation for the whole "
                    "program — not part of Wave-1 deep-dives."),
        hypothesis=("Gold's macro drivers (real rates, USD, risk regime) "
                    "create exploitable momentum/regime structure — the "
                    "program's working existence proof."),
        fails=("Same evaluation contract applies — reference status is "
               "about pipeline maturity, not a promotion verdict."),
        sensitivity_note="_Existing ledgers — see linked Education pages._",
        oracle_key=None,
        pros=["Most mature pipeline: intraday collection, paper ledgers, alerts",
              "Live shadow-alert lane"],
        cons=["Oracle layer still pending",
              "Benchmark numbers live in its own ledgers, not wave1 scorecards"],
        failure_modes=["_See linked Education evidence pages._"],
        verdict="REFERENCE — supplies the pattern; needs Oracle replay "
                "integration to be a full contract citizen.",
        next_exp="Fold gold ledgers into the unified scorecard + Oracle replay when the refresh automation lands.",
        extra_sections=[(
            "Related evidence pages",
            "* [[Education:Gold-Trading-Tools-Pipeline-Inventory]]\n"
            "* [[Education:Gold-Step-Ladder-Strategy-Evaluation]]\n"
            "* [[Education:Gold-Lab-THB-Causality-How-To-Read]]\n"
            "* [[Education:Systematic-Strategy-Parameterization-Benchmarks]]")],
        source_files=["experiments/trading-strategy-eval/strategy-registry.json"],
    )

    # ---------- Trendline God family (phase-1 scored 2026-12-19) ----------
    _TL_REPORT = ("docs/reports/trading-strategy-eval/"
                  "trendline-god-family-phase1-2026-12-19.md")
    _TL_DIR = "docs/reports/trading-strategy-eval/trendline-phase1/"

    pages["Trend-Donchian"] = page(
        "Trendline God T1 — Donchian Channel Breakout", "trend-donchian",
        "candidate — phase-1 verdict INCUBATE-FORWARD (weak); phase-2 sensitivities resolved 2026-12-19",
        "H2 weeks–H3 months", "thai-equity-index+stocks",
        definition=("Long-only close-breakout trend follower. Entry: flat → "
                    "long at close t when close_t > max(close_{t-N..t-1}), "
                    "N ∈ {55, 120}. Exits (one per cell): close_t < "
                    "min(close_{t-M..t-1}) for M ∈ {10, 20}, or a "
                    "3×ATR14 chandelier trail. Re-entry allowed, no "
                    "cooldown, max one position, 0.15%/side per flip. "
                    "Four expressions: idx-set50, idx-set100, idx-mai "
                    "(price-return indexes) + basket-ew (top-quintile "
                    "turnover PIT stock funnel, monthly EW cohort, signal "
                    "on the basket's own TR index). 6 grid cells × 4 "
                    "expressions = 24 canonical scored variants."),
        hypothesis=("Thai equity indexes trend in regimes; a close-channel "
                    "breakout harvests trending legs and sits out chop — "
                    "index/sector-level trend is where the program's "
                    "surviving edge lives (sector-mom12 incumbent). The "
                    "basket expression is INDEX-LEVEL timing on a "
                    "diversified cohort, not per-stock timing (stock-trend "
                    "already died as p-it-artifact)."),
        fails=("Choppy sideways markets whipsaw entries/exits; the signal "
               "chases breakouts after the move (median basket episode "
               "is negative); in a low-drift decade the foregone B&H "
               "return can exceed the drawdown saved."),
        scorecard_id="trend-donchian/basket-ew/n120-donchian-low-20",
        ledger="ledger_trend-donchian_basket-ew_n120-donchian-low-20.csv",
        ledger_label="basket-ew n120-low20 (flagship tradeable cell)",
        signal_timeline=("Daily-close signals on each expression; basket "
                         "legs gate through the frozen funnel — PIT "
                         "liveness ≤45d → top-quintile trailing median "
                         "turnover → tr_close>SMA200 & ATR14/raw≥0.005 → "
                         "monthly EW cohort (~24 names median, 241/254 "
                         "nonempty month-ends)."),
        sensitivity_note=("Canonical grid: 24 cells scored 2026-12-19 "
                          "(phase-1). Declared sensitivities SCORED "
                          "phase-2 2026-12-19 (+24 variants): decile "
                          "cohort basket x6 — best n120-low20 +24.5%/"
                          "NWt−0.10/DSR0.009, statistically identical to "
                          "quintile canonical, cohort narrowing is not "
                          "the binding constraint; pre-2016 index window "
                          "x18 — all set50/set100 cells keep NWt<0 "
                          "(−1.89…−0.29, DSR≤0.15) while all 6 idx-mai "
                          "cells are strongly positive and TWO clear "
                          "DSR≥0.95 (n55/n120-atr-trail-3: 0.9522/"
                          "0.9689 — untradable signal-quality evidence "
                          "only). Verdict unchanged. Per-cell tables: "
                          + _TL_REPORT + " and trendline-god-family-"
                          "phase2-2026-12-19.md"),
        oracle_key="trend-donchian",
        pros=["Mechanism behaved as designed — every tradeable cell cut "
              "maxDD ~40-60% vs benchmark",
              "MAI legs prove bear-regime engagement: +8-51% while MAI "
              "B&H lost 60% (signal-quality only)",
              "Frozen rules + verified holdout window; cheap to keep warm"],
        cons=["All 18 tradeable cells have negative NW-t on daily active "
              "return vs own benchmark — no detectable timing edge",
              "Best tradeable Sharpe 0.31 ≈ bench 0.18-0.20; DSR ≤0.013",
              "Basket episode oracle: median episode −0.35%…−1.53% net, "
              "win 33-47%"],
        failure_modes=["Chop whipsaw (atr-trail cells worst)",
                       "Breakout-chasing: median episode negative even "
                       "where portfolio totals positive",
                       "Low-exposure regime dependence — payoff needs "
                       "crash regimes the 2016-2026 sample under-weights"],
        verdict=("INCUBATE-FORWARD (weak) — not falsified, no demonstrated "
                 "excess; phase-2 sensitivities (decile cohort + pre-2016 "
                 "window) resolved 2026-12-19 without changing the verdict. "
                 "Keep candidate; forward holdout 2026-12-19 → "
                 "2027-06-30 accrues by retrospective re-score. No "
                 "paper-ledger job justified yet. T3 pivot-trendline gate "
                 "MET + scored phase-2 (also incubate-forward weak)."),
        next_exp=("Re-score the same frozen cells on data through "
                  "2027-06-30 at holdout end; if a crash regime appears "
                  "in-window the drawdown-avoidance payoff shows. Optional "
                  "cheap marking via shadow_alerts lane if Tony wants "
                  "daily visibility."),
        extra_sections=[(
            "Phase-1 cell summary (all 24 cells in " + _TL_DIR + ")",
            "{| class=\"wikitable sortable\"\n! Expression !! Cells !! "
            "Best cell !! Ret !! Sharpe !! maxDD !! NWt !!\n|-\n"
            "| idx-set50 || 6 || n55-low20 || +7.1% || 0.12 || −28.1% || −0.54 |\n|-\n"
            "| idx-set100 || 6 || n55-low20 || +26.0% || 0.30 || −20.6% || −0.10 |\n|-\n"
            "| idx-mai (untradable) || 6 || n120-low20 || +50.8% || 0.58 || −18.5% || +2.18 |\n|-\n"
            "| basket-ew || 6 || n120-low20 || +23.0% || 0.31 || −25.9% || −0.16 |\n|}\n"
            "<small>''Every tradeable cell NWt<0 vs own benchmark; bench "
            "ret +18.65% (set100) / +23.44% (set50) / −60.08% (mai). "
            "Full per-cell table + DSR ordinals: " + _TL_REPORT +
            "''</small>")],
        source_files=["experiments/trading-strategy-eval/trendline_eval.py",
                      "experiments/trading-strategy-eval/trendline_eval_phase2.py",
                      "experiments/trading-strategy-eval/trendline_oracle.py",
                      _TL_REPORT,
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase1-2026-12-19.json",
                      _TL_DIR + "trendline-scorecards.json",
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase2-2026-12-19.md",
                      "docs/reports/trading-strategy-eval/trendline-phase2/trendline-scorecards.json",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    pages["Trend-Donchian-Index"] = page(
        "Trendline God T4 — Donchian, Index-Only Variant", "trend-donchian-index",
        "candidate — phase-1 verdict INCUBATE-FORWARD (inherits T1); phase-2 pre-2016 sensitivity resolved 2026-12-19",
        "H2 weeks–H3 months", "thai-equity-index",
        definition=("IDENTICAL Donchian rules to trend-donchian "
                    "(trend-donchian) restricted to the three index "
                    "expressions idx-set50 / idx-set100 / idx-mai — the "
                    "cheapest lane of the family (no funnel, no basket "
                    "machinery). Shares T1's 18 index scored cells "
                    "(+0 trials dedup) so index evidence can promote "
                    "independently of the basket legs."),
        hypothesis=("Same mechanism as T1 — index-level close-channel "
                    "breakout — on the expression class with the "
                    "program's best prior (trend works at index/sector "
                    "level, e.g. sector-mom12 incumbent)."),
        fails=("Index legs are price-return (no TR index exists — "
               "conservative caveat); SET indexes are not directly "
               "tradable instruments in this program; MAI is explicitly "
               "signal-quality only (no tradable proxy)."),
        scorecard_id="trend-donchian/idx-set100/n55-donchian-low-20",
        ledger="ledger_trend-donchian_idx-set100_n55-donchian-low-20.csv",
        ledger_label="idx-set100 n55-low20 (best tradeable-proxy cell)",
        signal_timeline=("Daily-close Donchian signals on set50/set100/"
                         "mai index closes; N ∈ {55,120}, exits "
                         "low-10/low-20/atr-trail-3."),
        sensitivity_note=("18 shared cells (6 grid × 3 index "
                          "expressions) — SAME scored variants as T1's "
                          "index legs, counted once. Phase-2 2026-12-19: "
                          "pre-2016 index-window sensitivity scored on "
                          "these shared cells (+18 variants, ordinals "
                          "1171-1192) — all set50/set100 cells keep "
                          "NWt<0; all 6 idx-mai cells positive with 2 "
                          "clearing DSR≥0.95 (untradable). Per-cell "
                          "tables: " + _TL_REPORT + " and "
                          "trendline-god-family-phase2-2026-12-19.md"),
        oracle_key="trend-donchian-index",
        pros=["Zero extra trials — pure dedup alias",
              "Cheapest possible expression (3 CSVs, no stock panel)"],
        cons=["Not independently tradable — indexes are signal-quality "
              "unless an executable proxy is chosen",
              "Same weak excess evidence as T1 index legs"],
        failure_modes=["Price-return understatement of index trend "
                       "returns (documented, conservative)",
                       "MAI leg untradable — its strong numbers cannot "
                       "be harvested directly"],
        verdict=("INCUBATE-FORWARD — inherits trend-donchian's phase-1 "
                 "verdict on the shared index cells; phase-2 pre-2016 "
                 "sensitivity resolved without change. No independent "
                 "paper path; value is as the cheap signal-quality lane "
                 "if T1's holdout ever earns promotion."),
        next_exp="Re-score shared cells at T1 holdout end 2027-06-30.",
        extra_sections=[(
            "Index-leg phase-1 summary",
            "{| class=\"wikitable\"\n! Expression !! Best cell !! Ret !! "
            "Sharpe !! maxDD !! NWt !! DSR !!\n|-\n"
            "| idx-set50 || n55-low20 || +7.1% || 0.12 || −28.1% || −0.54 || 0.002 |\n|-\n"
            "| idx-set100 || n55-low20 || +26.0% || 0.30 || −20.6% || −0.10 || 0.011 |\n|-\n"
            "| idx-mai (untradable) || n120-low20 || +50.8% || 0.58 || −18.5% || +2.18 || 0.090 |\n|}\n"
            "<small>''All 18 cells NWt<0 on set50/set100; only MAI legs "
            "positive (untradable). Full table: " + _TL_REPORT +
            "''</small>")],
        source_files=["experiments/trading-strategy-eval/trendline_eval.py",
                      "experiments/trading-strategy-eval/trendline_eval_phase2.py",
                      _TL_REPORT,
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase1-2026-12-19.json",
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase2-2026-12-19.md",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    pages["Trend-Regression-Channel"] = page(
        "Trendline God T2 — OLS Regression Channel", "trend-regression-channel",
        "REJECT 2026-12-19 (phase-1 falsified)", "H2 weeks–H3 months",
        "thai-equity-index+stocks",
        definition=("Pullback-to-mean trend entry. Per series at close t: "
                    "trailing-L-bar OLS of close on bar index (L ∈ {20, "
                    "60}); enter long when slope b_t>0 AND "
                    "close_{t-1}>fitted_{t-1} (was above mean) AND "
                    "close_t≤fitted_t AND close_t≥lower_t "
                    "(fitted−2σ). Exit when b_t<0 OR close_t<lower_t. "
                    "Same 4 expressions as T1; 2 grid cells × 4 = 8 "
                    "canonical scored variants."),
        hypothesis=("In an established uptrend, pullbacks to the regression "
                    "mean mark low-risk re-entries; slope-flip/channel-"
                    "break exits cut losers early — a mean-anchored trend "
                    "variant distinct from T1's breakout trigger."),
        fails=("Pullbacks in uptrends keep falling — slope flips before "
               "the pullback resolves; L20 churns 69-87 round-trips per "
               "expression in chop."),
        scorecard_id="trend-regression-channel/basket-ew/L60",
        ledger="ledger_trend-regression-channel_basket-ew_L60.csv",
        ledger_label="basket-ew L60 (least-bad tradeable cell)",
        signal_timeline=("Daily-close OLS channel on each expression; "
                         "basket legs through the same frozen funnel as "
                         "T1."),
        sensitivity_note=("8 canonical cells scored 2026-12-19 (phase-1); "
                          "declared sensitivities SCORED phase-2 2026-12-19 "
                          "(+8 variants): decile cohort basket x2 — L20 "
                          "still falsified (−30.5%), L60 +42.0%/NWt+0.17/"
                          "DSR0.023 is the only non-falsified T2 print "
                          "anywhere but a single post-hoc cell at "
                          "noise-level stats; pre-2016 index x6 — "
                          "set50/set100 remain falsified (NWt −2.11…−0.59), "
                          "idx-mai L20 +355.8%/DSR0.457 untradable. "
                          "Verdict unchanged REJECT. Per-cell tables: "
                          + _TL_REPORT + " and trendline-god-family-"
                          "phase2-2026-12-19.md"),
        oracle_key="trend-regression-channel",
        pros=["Distinct mechanism from T1 (mean-pullback vs breakout) — "
              "worth scoring once under register-before-score"],
        cons=["Negative net on EVERY tradeable expression: set50 "
              "−38.7%/−29.2%, set100 −34.6%/−19.4%, basket −31.7%/+4.3%",
              "NW-t −1.71…−0.49; DSR = 0.0 everywhere",
              "Worst basket oracle economics in the family (L20: 82 "
              "episodes, net mean −0.43%, win 26%)"],
        failure_modes=["Whipsaw churn — pullback entries fire "
                       "repeatedly in chop",
                       "Slope-lag exits — give back trend gains before "
                       "flipping"],
        verdict=("REJECT — economically falsified on all tradeable "
                 "expressions (negative gross AND net). Registry "
                 "status=reject. Do not re-test L{20,60} pullback "
                 "variants without a new edge hypothesis (new card)."),
        next_exp=("None — family member retired. If mean-pullback trend "
                  "is ever revisited it needs a different mechanism "
                  "(e.g. band-touch + confirmation), registered fresh."),
        extra_sections=[(
            "Phase-1 cell summary (all 8 cells in " + _TL_DIR + ")",
            "{| class=\"wikitable\"\n! Expression !! L20 ret/SR !! "
            "L60 ret/SR !!\n|-\n"
            "| idx-set50 || −38.7% / −0.57 || −29.2% / −0.48 |\n|-\n"
            "| idx-set100 || −34.6% / −0.49 || −19.4% / −0.31 |\n|-\n"
            "| idx-mai (untradable) || −23.5% / −0.29 || +2.6% / +0.07 |\n|-\n"
            "| basket-ew || −31.7% / −0.41 || +4.3% / +0.09 |\n|}\n"
            "<small>''NW-t negative on every tradeable cell; DSR 0.0 on "
            "all 8. Full table: " + _TL_REPORT + "''</small>")],
        source_files=["experiments/trading-strategy-eval/trendline_eval.py",
                      "experiments/trading-strategy-eval/trendline_eval_phase2.py",
                      "experiments/trading-strategy-eval/trendline_oracle.py",
                      _TL_REPORT,
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase1-2026-12-19.json",
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase2-2026-12-19.md",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    _TL2_REPORT = ("docs/reports/trading-strategy-eval/"
                   "trendline-god-family-phase2-2026-12-19.md")
    _TL2_DIR = "docs/reports/trading-strategy-eval/trendline-phase2/"
    pages["Trend-Pivot-Trendline"] = page(
        "Trendline God T3 — Pivot-Trendline Break", "trend-pivot-trendline",
        "candidate — phase-2 verdict INCUBATE-FORWARD (weak) 2026-12-19",
        "H2 weeks–H3 months", "thai-equity-index",
        definition=("Classic chartist pivot-trendline (canonical "
                    "definition frozen 2026-12-19, scored phase-2): "
                    "5-bar fractal pivots confirmed at i+2; anchor = "
                    "line through two most recent confirmed pivot lows, "
                    "valid only when slope>0; break entry = flat → long "
                    "at close t when close_t > trendline_value_t; exit "
                    "= close_t < most recent confirmed pivot low. "
                    "Index legs only (idx-set50/idx-set100/idx-mai); "
                    "1 canonical cell × 3 expressions = 3 scored "
                    "variants (ordinals 1160-1162). Retest entry is a "
                    "declared variant, not scored."),
        hypothesis=("Rising pivot-low structure marks durable uptrends; "
                    "breaks above the anchored trendline are "
                    "continuation entries, exits on structure break."),
        fails=("Easiest family member to overfit — anchor choice, "
               "confirmation lag and retest tolerance are all researcher "
               "degrees of freedom; that is why it was gated. In chop "
               "the 2-pivot anchor whipsaws: set50/set100 legs flip "
               "split-half sign (h1 +16-20% → h2 −4-6%)."),
        scorecard_id="trend-pivot-trendline/idx-set100/canonical",
        ledger="ledger_trend-pivot-trendline_idx-set100_canonical.csv",
        ledger_label="idx-set100 canonical (tradeable-proxy leg)",
        signal_timeline=("Daily-close pivot detection on index OHLC; "
                         "pivot lows confirmed 2 bars after the pivot "
                         "bar (no lookahead); anchor = last-2 confirmed "
                         "pivot lows, valid only with positive slope; "
                         "break entry / pivot-low structure exit."),
        sensitivity_note=("No sensitivities declared for T3 — canonical "
                          "cell only. Family sensitivities (decile "
                          "cohort, pre-2016 window) ran on T1/T2 and are "
                          "documented on their pages. Per-cell table: "
                          + _TL2_REPORT),
        oracle_key="trend-pivot-trendline",
        pros=["Semantics frozen before scoring — no fit-to-results possible",
              "idx-mai leg is the family's strongest MAI signal "
              "(Sharpe 0.73, NWt +3.25) — mechanism engages",
              "Positive net on all 3 legs with systematic DD "
              "reduction vs bench (-7..-11pp on tradeable legs)"],
        cons=["No demonstrated excess on tradeable expressions: "
              "idx-set50/100 NWt −0.47/−0.34, Sharpe 0.15-0.16, DSR "
              "≤0.003",
              "Weaker than T1 on tradeable legs (T1 best Sharpe 0.31) "
              "— simplest robust trend definition beat the "
              "pivot-structure variant",
              "Highest overfit-risk member of the family by design"],
        failure_modes=["Anchor whipsaw in chop — slope validity flips "
                       "as new pivots confirm",
                       "Break-entry chase — enters after the line is "
                       "already extended",
                       "Overfit risk — highest in family"],
        verdict=("INCUBATE-FORWARD (weak) — phase-2 gate met "
                 "(T1 incubate-forward + OPS-2708 overlay cells), "
                 "canonical scored 2026-12-19: not falsified but no "
                 "demonstrated excess on tradeable expressions. Keep "
                 "candidate; holdout 2026-12-19 → 2027-06-30 accrues "
                 "by retrospective re-score. Retest entry remains a "
                 "declared variant (+3 variants, new registration "
                 "required before scoring)."),
        next_exp=("Re-score canonical cells at holdout end 2027-06-30. "
                  "Retest variant only via a new card with a stated "
                  "reason the canonical break entry is insufficient."),
        extra_sections=[(
            "Phase-2 canonical cell summary (all 3 cells in "
            + _TL2_DIR + ")",
            "{| class=\"wikitable\"\n! Expression !! Ret !! CAGR !! "
            "Sharpe !! maxDD !! NWt !! DSR !! entries !!\n|-\n"
            "| idx-set50 || +11.5% || +1.0% || 0.15 || −37.0% || "
            "−0.47 || 0.0025 || 75 |\n|-\n"
            "| idx-set100 || +12.7% || +1.1% || 0.16 || −34.2% || "
            "−0.34 || 0.0028 || 72 |\n|-\n"
            "| idx-mai (untradable) || +101.8% || +6.6% || 0.73 || "
            "−18.5% || +3.25 || 0.183 || 63 |\n|}\n"
            "<small>''Window 2016-01-04 → 2026-12-18 (cap); bench "
            "+23.4%/+18.7%/−60.1%. MAI leg is signal-quality only — "
            "no tradable proxy. Full table + trials ordinals: "
            + _TL2_REPORT + "''</small>")],
        source_files=["experiments/trading-strategy-eval/trendline_eval.py",
                      "experiments/trading-strategy-eval/trendline_eval_phase2.py",
                      _TL2_REPORT,
                      "docs/reports/trading-strategy-eval/trendline-god-family-phase2-2026-12-19.json",
                      _TL2_DIR + "trendline-scorecards.json",
                      "experiments/trading-strategy-eval/strategy-registry.json"],
    )

    return pages


def emit():
    OUT_DIR.mkdir(exist_ok=True)
    for slug, text in build_pages().items():
        # filename-safe: keep slug, it's already title-ish
        fname = OUT_DIR / (slug + ".wiki")
        fname.write_text(text)
        print(f"wrote {fname} ({len(text)} chars)")


if __name__ == "__main__":
    if "--emit" in sys.argv or len(sys.argv) == 1:
        emit()
