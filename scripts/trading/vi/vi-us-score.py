#!/usr/bin/env python3
"""vi-us-score.py — VI-US extension scorer (advisory only).

Card vi-us-build-edgar-adapter-universe-secto-3c0d75. Scores US names
through the UNMODIFIED vi-score.py score()/intrinsic_value() (imported)
with fundamentals from SEC EDGAR via scripts/trading/vi/vi-us-edgar.py, prices from
Yahoo via candle-backtest.fetch_bars, and sector/shares/insider fields
from one Yahoo quoteSummary call per name (the "secondary fill" — closes
the owner-alignment and tag-gap-shares gaps from the OPS-2407 pilot).

NO changes to vi-score.py gate/selection semantics; NO US names enter
the paper book. Output is a committed report only — promotion is a
separate future decision.

Sector-aware overrides (v1, documented in
vi-us-extension-2026-12-14.md §1.6/§3 and the build outcome doc):
  Financials (Yahoo sector "Financial Services"/"Financials"):
      net debt/EBITDA, interest coverage and FCF are mis-specified for
      banks (deposits fund assets; no capex tag). v1 override: score the
      name normally, then set balance_sheet and moat_proxies components
      to neutral 0.5 and rebuild the total with the standard weights;
      intrinsic value uses the earnings leg only (iv_earn — banks have
      no meaningful owner-earnings/FCF stream). FCF-derived metric
      fields are nulled before scoring so the valuation leg keys off
      earnings yield, not a spurious FCF yield.
  Real Estate (REITs):
      book metrics and FCF mis-state REIT economics (FFO is the right
      basis; FFO is not cleanly derivable from companyfacts in v1).
      Default: EXCLUDED from scoring, listed in the report with the
      reason. --include-reits scores them anyway with degraded flags.
  Utilities:
      accepted degraded — regulated capex is under-tagged in EDGAR so
      the FCF leg runs low; scored as-is with degraded=["fcf_leg"].

Degenerate-score flags (OPS-2440): degenerate_reasons() marks names
whose inputs fail sanity checks (iv/px outside [0.1,5], |ROE|>100%,
div_yield>15%) — flagged names get gate_eligible=False and a
'Degenerate-score flags' report section. Flags warn; scores unchanged.

Scorer-canonical decision (validation workstream): master vi-score.py
v1/v2 is the paper-track truth; the 2026-12-12 run-2 scorecard came
from a dispatch-variant scorer (different subscore formulas, flat 8%
req yield) and is treated as exploratory — comparisons below are
directional, never point-for-point.

Usage:
    vi-us-score.py --overlap            # score run-2's 85 US names (default set)
    vi-us-score.py --universe 150       # top-N of the filtered universe
    vi-us-score.py --symbols JPM V NEE
    vi-us-score.py --scorer v2 --include-reits
    vi-us-score.py --no-yahoo           # skip quoteSummary secondary fill
    vi-us-score.py --symbols AAPL --asof 2025-06-30
                                     # PIT score: EDGAR facts filed<=asof,
                                     # price = close on/before asof. Yahoo
                                     # quoteSummary fill (sector, shares
                                     # fallback, insider/institution %)
                                     # has NO PIT variant — output is
                                     # stamped pit_mode=fundamentals_pit_only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))  # trading_core
DATA_DIR = ROOT / "data" / "vi-us"
RUN2_JSON = ROOT / "docs" / "reports" / "2026-12-12-vi-score-phase0-run2.json"
REPORTS = ROOT / "docs" / "reports"
BAR_START = "2025-06-01"     # ~18mo of bars: price + 200d trend context
BAR_LOOKBACK_DAYS = 550      # --asof window: asof - ~18mo
WEIGHTS = {"profitability": 20, "earnings_consistency": 15,
           "balance_sheet": 20, "moat_proxies": 15,
           "owner_alignment": 10, "valuation": 20}

FIN_SECTORS = {"Financial Services", "Financials"}
REIT_SECTORS = {"Real Estate"}
UTIL_SECTORS = {"Utilities"}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_modules():
    from trading_core.market_data import bars as cb
    return (_load("vi_us_edgar", ROOT / "scripts" / "trading" / "vi" / "vi-us-edgar.py"),
            _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py"),
            cb)


def run2_us_symbols() -> list[str]:
    """The ~85-name US overlap from the 2026-12-12 run-2 scorecard."""
    d = json.loads(RUN2_JSON.read_text())
    return sorted(r["symbol"] for r in d["results"]
                  if not r["symbol"].endswith(".BK"))


def universe_symbols(top: int) -> list[str]:
    d = json.loads((DATA_DIR / "universe.json").read_text())
    return d["universe"][:top] if top else d["universe"]


def bars_window(asof: str | None) -> tuple[str, str]:
    """(start, end) for candle-backtest.fetch_bars.

    Live mode (no asof): BAR_START .. today, unchanged. --asof mode:
    the score must price at the asof date's close, so the window ends
    at asof+1d — Yahoo chart period2 is EXCLUSIVE at day granularity
    (verified 2026-12-15: period2=2025-06-30 returns bars only through
    2025-06-27). bars[-1] is then the last trading day <= asof.
    """
    if not asof:
        return BAR_START, datetime.now().strftime("%Y-%m-%d")
    start = (datetime.fromisoformat(asof)
             - timedelta(days=BAR_LOOKBACK_DAYS)).date().isoformat()
    end = (datetime.fromisoformat(asof)
           + timedelta(days=1)).date().isoformat()
    return start, end


def pit_mode(asof: str | None) -> str:
    """Output stamp so consumers can't mistake a fundamentals-only-PIT
    score for a fully-PIT one (card vi-us-asof-pit-completeness)."""
    return "fundamentals_pit_only" if asof else "full_pit"


PIT_CURRENT_ONLY_FIELDS = (
    "sector", "industry", "shares (yahoo_secondary fallback only — "
    "XBRL wavg/dei/eps-implied chains stay PIT)",
    "held_insiders", "held_institutions")


def sector_adjustments(sector: str):
    """-> (excluded_reason | None, degraded list, override dict|None)"""
    if sector in REIT_SECTORS:
        return ("reit_ffo_not_modeled", [], None)
    if sector in FIN_SECTORS:
        return (None, ["bank_legs_neutralized"],
                {"balance_sheet": 0.5, "moat_proxies": 0.5})
    if sector in UTIL_SECTORS:
        return (None, ["fcf_leg_degraded"], None)
    return (None, [], None)


def degenerate_reasons(rec: dict) -> list[str]:
    """Data-hygiene sanity flags (card
    vi-us-shadow-book-start-accumulating-us-7dcd7a, OPS-2440).

    Pre-registered thresholds — a name failing any is marked
    'degenerate' in the output instead of silently scoring. Motive:
    the OPS-2425 pilot showed BKNG producing nonsense (IV 2272 vs px
    155, ROE -96.9%, div yld 24.6%) — buyback/one-time-items break
    the earnings leg. Flags warn; they do NOT alter the score itself.
      iv/px > 5x or < 0.1x  — valuation leg meaningless
      |ROE| > 100%          — equity near zero / sign flips
      dividend_yield > 15%  — special-div or broken DPS series
    """
    reasons = []
    iv, px = rec.get("iv"), rec.get("price")
    if iv and px:
        r = iv / px
        if r > 5:
            reasons.append(f"iv/px={r:.1f}>5")
        if r < 0.1:
            reasons.append(f"iv/px={r:.2f}<0.1")
    roe = rec.get("roe")
    if roe is not None and abs(roe) > 1.0:
        reasons.append(f"|roe|={roe * 100:.0f}%>100%")
    dy = rec.get("dividend_yield")
    if dy is not None and dy > 0.15:
        reasons.append(f"div_yield={dy * 100:.1f}%>15%")
    return reasons


def score_one(sym: str, ed, vi, cb, y, args) -> dict:
    rec = {"symbol": sym}
    try:
        fr = ed.fetch_companyfacts(sym, refresh=args.refresh,
                                   asof=args.asof)
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"edgar: {e}"[:200]
        return rec
    meta = fr["meta"]
    rec.update({"cik": meta["cik"], "cik_ok": meta["cik_ok"],
                "cik_src": meta["cik_src"], "guard_note": meta["guard_note"]})
    if meta["cik_ok"] is False:
        rec["error"] = "cik_guard_fail: no periodic filings"
        return rec

    bar_start, bar_end = bars_window(args.asof)
    try:
        bars = cb.fetch_bars(sym, bar_start, bar_end,
                             cache_dir=DATA_DIR / "bars",
                             refresh=args.refresh)
        price = bars[-1].c
        rec["price_asof"] = datetime.fromtimestamp(
            bars[-1].t, tz=timezone.utc).date().isoformat()
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"price: {e}"[:200]
        return rec
    if args.asof:
        # Yahoo quoteSummary fill has no PIT variant — flag the
        # current-only fields on the record so a fundamentals-PIT
        # score can't be mistaken for a fully-PIT one.
        rec["pit_current_fields"] = list(PIT_CURRENT_ONLY_FIELDS)

    yf = {}
    if not args.no_yahoo:
        yf = ed.yahoo_secondary(sym, y=y) or {}
        time.sleep(0.35)
    sector = yf.get("sector") or "Unknown"
    rec["sector"] = sector
    rec["industry"] = yf.get("industry")

    excluded, degraded, override = sector_adjustments(sector)
    rec["degraded"] = degraded
    if excluded and not args.include_reits:
        rec["excluded"] = excluded
        rec["note"] = ("REIT — book/FCF metrics mis-specified; FFO "
                       "variant not modeled in v1")
        return rec
    if excluded:
        degraded = degraded + ["reit_scored_despite_exclusion"]
        rec["degraded"] = degraded

    m = ed.extract_metrics(sym, fr["facts"], price, sector,
                           asof=args.asof, yahoo_fill=yf)
    # Financials: null FCF-derived valuation inputs so the valuation leg
    # keys off earnings yield; balance_sheet/moat overridden post-score.
    if override:
        m["fcf_history"] = []
        m["fcf_frac_pos"], m["fcf_years"] = 0.0, 0
        m["fcf_avg3"] = None
        m["fcf_yield"] = None
        m["oe_per_share"] = None
        m["capex_rev"] = None
        m["has_fcf"] = False

    scores = {}
    for sc in ([args.scorer] if args.scorer != "both"
               else ["v1", "v2"]):
        mm = dict(m)
        total, comps = vi.score(mm, "US", sc)
        if override:
            comps = dict(comps)
            comps.update(override)
            total = sum(comps[k] * WEIGHTS[k] for k in WEIGHTS)
        iv, iv_fcf, iv_earn = vi.intrinsic_value(mm, "US", sc)
        if override:
            iv = iv_earn          # NI-based IV for financials
        px = m["price"]
        scores[sc] = {
            "score": round(total, 1),
            "components": {k: round(v, 3) for k, v in comps.items()},
            "iv": iv, "iv_fcf": iv_fcf, "iv_earn": iv_earn,
            "mos_flag": bool(iv and px <= vi.MOS_RATIO * iv),
            "gate": bool(total >= vi.GATE_SCORE
                         and iv and px <= vi.MOS_RATIO * iv),
        }
    primary = scores.get(args.scorer if args.scorer != "both" else "v1",
                         next(iter(scores.values())))
    keep = ("symbol", "region", "sector", "price", "market_cap", "roe",
            "roic", "net_debt_ebitda", "interest_coverage",
            "ni_frac_pos", "ni_years", "ni_swing", "fcf_frac_pos",
            "fcf_years", "fcf_yield", "earnings_yield", "trailing_pe",
            "price_book", "dividend_yield", "div5y_avg_yield",
            "capex_rev", "rd_rev", "revenue", "equity", "debt", "cash",
            "ebitda", "shares", "ni_avg3", "fcf_avg3", "ni_norm",
            "earnings_yield_norm", "held_insiders", "held_institutions")
    rec.update({k: m.get(k) for k in keep})
    rec["tags"] = m["tags"]
    rec["scores"] = scores
    rec.update(primary)
    if rec.get("iv"):
        rec["p_iv"] = rec["price"] / rec["iv"]
    rec["degenerate"] = degenerate_reasons(rec)
    if rec["degenerate"]:
        rec["degenerate_note"] = ("score inputs failed sanity checks "
                                  "(OPS-2440) — treat score/gate as "
                                  "untrusted evidence")
    rec["gate_eligible"] = bool(rec.get("gate")) \
        and not rec["degenerate"]
    return rec


def _f(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def _pctf(x):
    return "—" if x is None else f"{x*100:.1f}%"


def write_markdown(path: Path, payload: dict) -> None:
    r = payload["results"]
    scored = [x for x in r if "score" in x]
    excluded = [x for x in r if x.get("excluded")]
    errored = [x for x in r if x.get("error")]
    gated = [x for x in scored if x.get("gate_eligible")]
    lines = [
        f"# VI-US scores — {payload['generated_at'][:10]}",
        "",
        f"**pit_mode: `{payload.get('pit_mode')}`**"
        + (f" (asof={payload.get('asof')})"
           if payload.get('asof') else "")
        + (f" — {payload['pit_notes']}" if payload.get('pit_notes')
           else ""),
        "",
        "Advisory VI-US extension scorecard (card "
        "vi-us-build-edgar-adapter-universe-secto-3c0d75). Fundamentals: "
        "SEC EDGAR companyfacts; prices: Yahoo chart; sector/shares/"
        "insider fill: Yahoo quoteSummary. Scored through the "
        "**unmodified** `vi-score.py` score()/intrinsic_value() — "
        "master scorer is canonical (run-2 used a dispatch-variant "
        "scorer; comparisons are directional only). **No gate/"
        "selection changes; no US names in the paper book.**",
        "",
        f"Scored {len(scored)} names "
        f"({payload.get('universe_desc', '')}); "
        f"{len(excluded)} excluded (REITs), {len(errored)} errors; "
        f"**{len(gated)} pass the gate** (score≥60 AND px ≤ 0.77×IV, "
        f"degenerate-flagged names ineligible); "
        f"{sum(1 for x in scored if x.get('degenerate'))} degenerate.",
        "",
        "## Sector overrides applied (v1)",
        "",
        "- **Financials**: balance_sheet + moat_proxies neutralized to "
        "0.5; IV = earnings leg only (bank net-debt/FCF legs are "
        "mis-specified).",
        "- **REITs**: excluded — FFO basis not modeled in v1.",
        "- **Utilities**: scored as-is, flagged degraded FCF leg "
        "(regulated capex under-tagged in EDGAR).",
        "",
        "## Gate-passing names",
        "",
        "| Sym | Sector | Score | Px | IV | P/IV | ROE | Div yld | "
        "NetD/EBITDA | Shares src |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for g in sorted(gated, key=lambda x: -x["score"]):
        lines.append(
            f"| {g['symbol']} | {g.get('sector','?')} | {g['score']:.0f} | "
            f"{_f(g.get('price'))} | {_f(g.get('iv'))} | "
            f"{_f(g.get('p_iv'),2)} | {_pctf(g.get('roe'))} | "
            f"{_pctf(g.get('dividend_yield'))} | "
            f"{_f(g.get('net_debt_ebitda'),1)} | "
            f"{(g.get('tags') or {}).get('shares_src','—')} |")
    lines += [
        "",
        "## Top 25 by score",
        "",
        "| Sym | Sector | Score | Gate | Px | IV | P/IV | ROE | "
        "ND/EBITDA |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for g in sorted(scored, key=lambda x: -x["score"])[:25]:
        lines.append(
            f"| {g['symbol']} | {g.get('sector','?')} | {g['score']:.0f} | "
            f"{'PASS' if g.get('gate_eligible') else '—'} | {_f(g.get('price'))} | "
            f"{_f(g.get('iv'))} | {_f(g.get('p_iv'),2)} | "
            f"{_pctf(g.get('roe'))} | {_f(g.get('net_debt_ebitda'),1)} |")
    degenerate = [x for x in scored if x.get("degenerate")]
    lines += [
        "",
        "## Degenerate-score flags (OPS-2440)",
        "",
        "Pre-registered sanity thresholds: iv/px >5x or <0.1x, "
        "|ROE|>100%, div_yield>15%. Flagged names are marked, not "
        "silently scored; `gate_eligible` is False for them.",
        "",
    ]
    if degenerate:
        lines += ["| Sym | Sector | Score | Reasons |",
                  "|---|---|---|---|"]
        for g in sorted(degenerate, key=lambda x: -x["score"]):
            lines.append(
                f"| {g['symbol']} | {g.get('sector','?')} | "
                f"{g['score']:.0f} | {'; '.join(g['degenerate'])} |")
    else:
        lines.append("None.")
    if excluded:
        lines += ["", "## Excluded (REITs — FFO variant pending)", "",
                  ", ".join(x["symbol"] for x in excluded)]
    if errored:
        lines += ["", "## Errors", "",
                  "| Sym | Error |", "|---|---|"]
        for x in errored:
            lines.append(f"| {x['symbol']} | {x.get('error','')[:120]} |")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--overlap", action="store_true",
                     help="score the run-2 85-name US overlap (default)")
    src.add_argument("--universe", type=int, nargs="?", const=0,
                     help="score top-N of data/vi-us/universe.json "
                          "(0 = all passing)")
    src.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--symbols-file", type=Path, default=None,
                    help="JSON file with a symbol list (bare list or "
                         "{symbols|universe|tiers.<key>} shapes); "
                         "combines with --symbols as union")
    ap.add_argument("--tier", default=None,
                    help="tier key inside --symbols-file's tiers dict")
    ap.add_argument("--scorer", choices=("v1", "v2", "both"),
                    default="v1")
    ap.add_argument("--include-reits", action="store_true")
    ap.add_argument("--no-yahoo", action="store_true",
                    help="skip quoteSummary secondary fill (no sector, "
                         "no shares/insider fill)")
    ap.add_argument("--asof", default=None,
                    help="PIT scoring date — EDGAR facts filed<=date, "
                         "price = close on/before date; Yahoo fill "
                         "stays current (pit_mode=fundamentals_pit_only)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--md", type=Path, default=None)
    args = ap.parse_args()

    ed, vi, cb = load_modules()
    file_syms = []
    if args.symbols_file:
        sj = json.loads(args.symbols_file.read_text())
        if isinstance(sj, list):
            file_syms = sj
        elif isinstance(sj, dict):
            file_syms = (sj.get("symbols") or sj.get("universe")
                         or (sj.get("tiers") or {}).get(args.tier)
                         or next(iter((sj.get("tiers") or {}).values()),
                                 []))
        else:
            raise SystemExit(f"--symbols-file: bad shape "
                             f"{args.symbols_file}")
        print(f"--symbols-file {args.symbols_file}: "
              f"{len(file_syms)} symbols", flush=True)
    if args.symbols or file_syms:
        symbols = list(dict.fromkeys(
            (args.symbols or []) + file_syms))
        desc = "explicit list" + ("+file" if file_syms else "")
    elif args.universe is not None:
        symbols = universe_symbols(args.universe)
        desc = f"top-{len(symbols)} of filtered US universe"
    else:
        symbols = run2_us_symbols()
        desc = "run-2 85-name overlap (validation set)"

    y = None
    if not args.no_yahoo:
        y = vi.Yahoo()

    print(f"vi-us-score: {len(symbols)} names — {desc} "
          f"scorer={args.scorer}", flush=True)
    results = []
    for i, sym in enumerate(symbols):
        rec = score_one(sym, ed, vi, cb, y, args)
        results.append(rec)
        if "score" in rec:
            tag = "GATE" if rec.get("gate") else "    "
            p_iv = rec.get("p_iv")
            print(f"[{i+1}/{len(symbols)}] {tag} {sym:6s} "
                  f"score={rec['score']:5.1f} px={rec.get('price')} "
                  f"iv={rec.get('iv') and round(rec['iv'],2)} "
                  f"p/iv={p_iv and round(p_iv,2)} "
                  f"sec={rec.get('sector')}", flush=True)
        elif rec.get("excluded"):
            print(f"[{i+1}/{len(symbols)}] EXCL  {sym:6s} "
                  f"{rec.get('sector','?')} — {rec.get('excluded')}",
                  flush=True)
        else:
            print(f"[{i+1}/{len(symbols)}] ERR  {sym:6s} "
                  f"{rec.get('error','')[:90]}", flush=True)
        time.sleep(0.1)

    today = datetime.now().strftime("%Y-%m-%d")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "card": "vi-us-build-edgar-adapter-universe-secto-3c0d75",
        "scorer": args.scorer, "asof": args.asof,
        "pit_mode": pit_mode(args.asof),
        "pit_notes": (
            "fundamentals_pit_only: EDGAR facts filtered filed<=asof "
            "and price = last close on/before asof, BUT the Yahoo "
            "quoteSummary secondary fill (sector, industry, shares "
            "fallback when XBRL chains miss, heldPercentInsiders/"
            "Institutions) is a CURRENT snapshot — no PIT variant "
            "exists. Sector/ownership-derived components are "
            "lookahead-contaminated for historical asofs; per-record "
            "'pit_current_fields' lists them."
            if args.asof else
            "full_pit: live score — every input is the current "
            "snapshot; no historical/PIT claim is made or needed."),
        "universe_desc": desc,
        "sector_overrides": {
            "financials": "balance_sheet+moat_proxies=0.5 neutral, "
                          "IV=earnings leg",
            "reits": "excluded (FFO variant pending)" + (
                " — scored anyway via --include-reits"
                if args.include_reits else ""),
            "utilities": "degraded FCF leg accepted",
        },
        "shares_fallback": "xbrl_wavg -> dei_cover(fresh) -> eps_implied "
                           "-> yahoo_secondary",
        "n_requested": len(symbols),
        "n_scored": sum(1 for r in results if "score" in r),
        "n_gated": sum(1 for r in results if r.get("gate")),
        "n_excluded": sum(1 for r in results if r.get("excluded")),
        "n_degenerate": sum(1 for r in results if r.get("degenerate")),
        "n_errors": sum(1 for r in results if r.get("error")),
        "results": results,
    }
    jpath = args.json or REPORTS / f"vi-us-scores-{today}.json"
    mpath = args.md or REPORTS / f"vi-us-scores-{today}.md"
    jpath.parent.mkdir(parents=True, exist_ok=True)
    jpath.write_text(json.dumps(payload, indent=1, default=str))
    write_markdown(mpath, payload)
    print(f"\nwrote {jpath}\nwrote {mpath}")
    print(f"scored={payload['n_scored']} gated={payload['n_gated']} "
          f"excluded={payload['n_excluded']} errors={payload['n_errors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
