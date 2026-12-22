#!/usr/bin/env python3
"""vi-paper.py — VI-Quant Phase 3: TH-scoped paper-trading tracker.

Operationalizes the GO verdict from docs/reports/vi-backtest-2026-12-13.md:
the Layer-1 score's top quintile beat the equal-weight liquid-SET universe
by ~+7pp/yr gross at 12m — but the edge is carried by valuation /
balance-sheet / dividends, decayed in 2025, and absent in the US sleeve.
This tracker paper-trades the TH side only. NO real money, no broker.

Card: vi-quant-phase-3-th-scoped-paper-trade-t-494959.

Rules (per card spec — do not deviate without a card update):
  * Universe: TH names only — the ~80 liquid SET names from
    vi-score.py's siamchart-turnover universe. NO US names.
  * Selection each refresh: re-run the vi-score.py scoring live; take
    names passing score>=60 AND price <= 0.77*IV (Phase-0 gate), ranked
    by score. If fewer than ~5 pass, widen to the top quintile of the TH
    score distribution. The rule that fired is recorded per refresh.
  * Portfolio: equal-weight across selected names (chosen over
    score-weighting: matches the equal-weight benchmark, keeps the test
    clean — any edge is the ranking, not the sizing). Paper positions
    only, quarterly rebalance cadence (run near quarter-ends).
  * Benchmark: equal-weight mean of the TH *scored* universe (same
    names, same dates) — NOT an index, NOT cap-weighted. Gross of costs.
  * Costs: ~0.15% TH round-trip per rebalance, charged on one-side
    traded notional = max(buys, sells) (full-book turnover => 0.15%
    of NAV).
  * Explicit exclusions: US names; the VI+/VI-/200d-SMA/ADX Layer-2
    entry trigger (backtest: inconclusive-negative).

Kill criteria (evaluated each refresh, persisted in the ledger):
  * two consecutive refreshes where the paper portfolio's period return
    trails the equal-weight TH universe, OR
  * live score-vs-forward Spearman <= 0 for 2+ refreshes (the 2025 decay
    continuing = edge gone -> recommend retirement).

Accounting: positions are tracked as lots {date, thb}. Each refresh all
bars are refetched (Yahoo adjclose is retroactively re-based on new
dividends, so entry prices must be re-looked-up under the current
adjustment basis — storing raw adj values would silently drop dividends).
Lot value = thb * adj_now / adj_at(lot_date), both from the same fetch.

State: docs/reports/vi-paper-ledger.json (committed — data/ is
gitignored). Per-refresh report: docs/reports/vi-paper-<date>.{json,md}.
Shadow books (OPS-2304): each refresh also runs SHADOW_VARIANTS —
alternative scorers/selectors (scorer v2, sector caps, top-N caps —
cap6 / cap6+sector added 2026-12-13 pre-Feb-15-refresh per replay
ablation OPS-2327 + sector-decay evidence) — and tracks a
mark-only hypothetical NAV per variant under ledger['shadow'][id].
No cash, no costs: pure comparative evidence for rule-change
decisions; the live track is never touched by variant logic.
Promotion review (OPS-2409 + auto-promote delta OPS-2415): each
refresh also emits a period['promotion_review'] block scoring every
variant against the pre-registered bar (PROMO_* constants below) —
promote-candidate / keep-racing / retire. Retire is mechanical
(drops from the next refresh). AUTO-PROMOTION (Tony directive
2026-12-14): when the bar fires, the best risk-adjusted qualifier
becomes the live selector for THAT refresh — no human gate.
Kill-switch: VI_AUTO_PROMOTE=0 (or AUTO_PROMOTE=False) ->
recommend-only. Rollback is built-in: every variant keeps running
mark-only; revert with `vi-paper.py selector v1`. Promotion and
retirement events notify via Telegram (ChabaGold) + card comms on
OPS-2409/DEV-2230 + a '## Promotion event' report section; quiet
refreshes notify nothing.

Shadow books (card vi-paper-shadow-book-run-rule-variants-i-b1cbb8):
each refresh also selects + marks hypothetical books for
SHADOW_VARIANTS (alt scorers / sector caps) at zero cost — state in
ledger['shadow'], picks + NAV diff in the period JSON and .md report.
Mark-only evidence accumulation; the live book is untouched.

Carried caveats (also printed in every report): survivorship-biased
universe (today's liquid names only), overlapping forward windows in
the backtest, ~5y fundamentals depth, and score semantics = rank-based
in the backtest while the Phase-0 absolute gate is used here for
selection only.

Usage:
    vi-paper.py                  # refresh: score -> select -> rebalance -> report
    vi-paper.py status           # mark-to-market only, no trades, no writes
    vi-paper.py seed-shadow      # seed ledger['shadow'] for untracked
                                 #  SHADOW_VARIANTS (no live rebalance)
    vi-paper.py --limit 10       # smoke: first 10 TH names
    vi-paper.py --refresh        # ignore ALL caches (fundamentals+bars+zip)
    vi-paper.py --fund-max-age 75
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER_PATH = Path(os.environ.get(
    "VI_PAPER_LEDGER",
    str(ROOT / "docs" / "reports" / "vi-paper-ledger.json")))
REPORT_DIR = Path(os.environ.get(
    "VI_PAPER_REPORT_DIR", str(ROOT / "docs" / "reports")))
DATA_DIR = ROOT / "data" / "vi-paper"

GATE_SCORE = 60.0
MOS_RATIO = 0.77
MIN_GATE = 5                 # "~5" per spec
QUINTILE = 0.20
NAV0_DEFAULT = 1_000_000.0   # THB paper NAV
COST_RT = 0.004             # 0.4% round-trip per rebalance
                        # (broker ~0.15%x2 + stamp ~0.05-0.1% +
                        #  SEC/VAT + small-cap slippage; was 0.15%
                        #  — bumped 2026-12-13 for honest costs)
FUND_MAX_AGE_DAYS = 75       # refetch fundamentals older than this
MIN_SPEARMAN_N = 8
WORKERS = 6

# Shadow books (card vi-paper-shadow-book-run-rule-variants-i-b1cbb8,
# OPS-2304): every refresh also computes what each rule VARIANT would
# have picked and accumulates a mark-only hypothetical NAV under
# ledger['shadow'][id] — no cash, no costs, zero contamination of the
# live track. Turns "wait 2 quarters then decide" into comparable
# evidence every refresh; a variant beating live for 3-4 refreshes is
# an evidence-based promotion, not a guess.
#   scorer  : vi-score.py scorer version feeding score/gate/IV
#   top_n   : after the gate/quintile rule fires, keep only the top-N
#             by score (replay --cap-n semantics; ties -> sym order
#             for determinism). EW weights unchanged.
#   sector_cap : max names per sector bucket (None = uncapped); with
#             top_n set, a shortfall is backfilled by score
#             regardless of sector so the book never starves
#   sector_src : sector map for sector_cap — "yahoo" (quoteType
#             cache, ~1y TTL) or "decay" (vi-sector-decay.py's
#             SECTOR_SUPPLEMENT + run-2 scorecard — the map behind
#             the sector-decay evidence; yahoo fills names it
#             doesn't cover). Unknown sector = per-symbol bucket.
SHADOW_VARIANTS = [
    {"id": "scorer-v2", "scorer": "v2", "sector_cap": None,
     "desc": "scorer v2 — cyclical penalty + moat fix + mid-cycle "
             "valuation (DEV-2296 / card ...-b1266f)"},
    {"id": "scorer-v2-cap2", "scorer": "v2", "sector_cap": 2,
     "desc": "scorer v2 + max 2 names per sector"},
    {"id": "scorer-v1-cap2", "scorer": "v1", "sector_cap": 2,
     "desc": "live scorer v1 + max 2 names per sector"},
    # OPS-2327 replay ablations (docs/reports/vi-replay-ablation-
    # 2026-12-13.md): cap top-6 gated was the best variant (-6.5pp vs
    # -22.6pp baseline); v3 tests the owner+valuation neutralization
    # hypothesis live. Both mark-only shadows — live book untouched.
    {"id": "v1-top6", "scorer": "v1", "sector_cap": None, "top_n": 6,
     "desc": "live v1 + top-6 gated by score (replay best: -6.5pp)"},
    {"id": "v3-nocheap", "scorer": "v3", "sector_cap": None,
     "desc": "v3 scorer — owner+valuation held neutral 0.5 "
             "(OPS-2327 ablation hypothesis)"},
    {"id": "v3-top6", "scorer": "v3", "sector_cap": None, "top_n": 6,
     "desc": "v3 + top-6 gated — combined OPS-2327 levers "
             "(interaction untested in replay)"},
    # OPS-2566 / card vi-paper-rank-shadow-variant: survivorship-free
    # PIT evidence (docs/reports/edge-exhaust/vi-th-pit-book-2026-12-
    # 15.md) — absolute-score semantics (v1abs, the live scorer) made
    # only +3.4pp excess with -22.2% abs return on the PIT book, while
    # rank/percentile scoring made +32.8pp excess, beat bench 4/5y,
    # and held across the parameter grid (median +19.6%). Edge lives
    # in RANKING, not absolute score/IV gates. The 'pct' projection
    # (variant_view) rewrites each name's scorer output to its
    # within-universe percentile and gates at pct_gate (80 = top
    # quintile, ~16 of ~80 names). Mark-only shadows — live untouched.
    {"id": "v1-rank-q", "scorer": "v1", "sector_cap": None,
     "projection": "pct", "pct_gate": 80.0,
     "desc": "v1 score -> within-universe percentile, top-quintile "
             "gate (PIT: edge is rank, not absolute gates)"},
    {"id": "v1-rank-top6", "scorer": "v1", "sector_cap": None,
     "projection": "pct", "pct_gate": 80.0, "top_n": 6,
     "desc": "v1-rank-q + top-6 — mirrors the v1-top6 shape so the "
             "rank-vs-absolute ablation is like-for-like"},
    # vi-scorer-semantics-respec / OPS-2452: the pct variants above rank
    # the COMPOSITE v1 score; the PIT evidence
    # (docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json,
    # pit:rank +47.0pp excess vs pit:v1abs +10.4pp) is vi-backtest
    # METRIC-level rank — each raw metric percentile-ranked
    # cross-sectionally, component = mean metric rank, total =
    # WEIGHTS-weighted (>=MIN_COMPONENTS components). 'rankvbt'
    # rebuilds the same metrics via vietc.metrics_at on the
    # vi-backtest annual panel (150d publication lag, same convention
    # as the backtest) and ranks them live; gate = rank score >=
    # GATE_SCORE AND the live MOS flag (the shared-IV leg pit:rank
    # used). Mark-only shadow — live untouched.
    {"id": "vbt-rank", "scorer": "v1", "sector_cap": None,
     "projection": "rankvbt",
     "desc": "vi-backtest metric-level rank score (PIT pit:rank "
             "semantics) + shared MOS gate"},
]
SECTOR_TTL_DAYS = 370

# Shadow promotion review (card
# vi-paper-shadow-book-promotion-review-pr-fab7ac / OPS-2409):
# PRE-REGISTERED criteria — fixed BEFORE variant outcomes accumulate
# so the decision rule cannot be tuned to results (data-snooping /
# winner's-curse guard: 6 variants racing means the luckiest looks
# best even when nothing beats live). Changing any value is a rule
# change: it needs a card and Tony's decision, not a code tweak.
#
# A variant becomes promotion-ELIGIBLE at >=PROMO_MIN_REFRESHES
# distinct refreshes of live shadow tracking. Promotion-eligible AND
# all of: (a) cumulative return ahead of live v1 (cum gap > 0pp),
# (b) Sharpe not worse than live, (c) ahead in >=PROMO_MIN_QUARTER_WINS
# of the last PROMO_WINDOW comparison quarters -> machine
# recommendation "promote-candidate".
# RETIRE: cumulative gap < -PROMO_RETIRE_GAP_PP at >=PROMO_MIN_REFRESHES
# -> recommendation "retire"; the variant is flagged in
# ledger['shadow'][id] and drops out of the NEXT refresh's shadow
# tracking (its final evidence stays in ledger['periods']).
#
# AUTO-PROMOTION (OPS-2409 delta / card ...-819572, Tony directive
# 2026-12-14 — supersedes the original human-only design): when the
# bar fires at a refresh, the best risk-adjusted qualifier (highest
# Sharpe, cum-gap tiebreak) becomes the live selector for THAT
# refresh — the decision runs pre-selection. Kill-switch:
# VI_AUTO_PROMOTE=0 env (or AUTO_PROMOTE=False below) -> the review
# stays recommend-only and nothing auto-switches. ROLLBACK is
# built-in: all variants keep running mark-only regardless; revert
# = `python3 scripts/vi-paper.py selector v1`. The PROMO_* values
# above are pre-registered and UNCHANGED — only the action taken
# when they fire changed.
PROMO_MIN_REFRESHES = 4
PROMO_WINDOW = 4
PROMO_MIN_QUARTER_WINS = 3
PROMO_RETIRE_GAP_PP = 15.0

AUTO_PROMOTE = True           # kill-switch constant (env can veto)
PROMO_NOTIFY_CARDS = [
    "vi-paper-shadow-book-promotion-review-pr-fab7ac",   # OPS-2409
    "vi-quant-hybrid-stock-framework-phase-0-77135e",   # DEV-2230
]
BOARD_API = os.environ.get(
    "CHABA_BOARD_API",
    "https://idc03.taila0626a.ts.net:10000").rstrip("/")
TG_RELAY_PORT = 8919          # devnest tg relay fallback (ssh idc03)
ROLLBACK_CMD = "python3 scripts/vi-paper.py selector v1"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ------------------------------------------------------------- bars utils --

def _bars_arrays(rec: dict):
    """-> (times, adjclose) sorted by time, or (None, None)."""
    bars = (rec or {}).get("bars") or []
    if not bars:
        return None, None
    return [b[0] for b in bars], [b[6] for b in bars]


def adj_on_or_before(times, adj, datestr: str):
    """adjclose of the last bar whose UTC date <= datestr."""
    if not times:
        return None
    ts = int(datetime.fromisoformat(datestr).replace(
        hour=23, minute=59, second=59,
        tzinfo=timezone.utc).timestamp())
    i = bisect.bisect_right(times, ts) - 1
    return adj[i] if i >= 0 else None


def bar_date_on_or_before(times, datestr: str):
    """The trading date (YYYY-MM-DD) of the last bar <= datestr."""
    if not times:
        return None
    ts = int(datetime.fromisoformat(datestr).replace(
        hour=23, minute=59, second=59,
        tzinfo=timezone.utc).timestamp())
    i = bisect.bisect_right(times, ts) - 1
    if i < 0:
        return None
    return datetime.fromtimestamp(times[i], tz=timezone.utc).strftime(
        "%Y-%m-%d")


def total_return_since(rec: dict, from_date: str) -> float | None:
    """adjclose total return from last-bar<=from_date to latest bar."""
    times, adj = _bars_arrays(rec)
    if not times or len(adj) < 2:
        return None
    a0 = adj_on_or_before(times, adj, from_date)
    if not a0 or a0 <= 0:
        return None
    return adj[-1] / a0 - 1.0


# --------------------------------------------------------- ledger helpers --

def load_ledger() -> dict:
    if LEDGER_PATH.exists():
        try:
            return json.loads(LEDGER_PATH.read_text())
        except (OSError, json.JSONDecodeError) as e:
            print(f"warn: ledger unreadable ({e}); starting fresh",
                  file=sys.stderr)
    return None


def new_ledger(nav0: float) -> dict:
    return {
        "version": 1,
        "created_at": _now(),
        "currency": "THB",
        "nav0": nav0,
        "cash": nav0,
        "positions": {},          # sym -> {"lots": [{"d","thb"}]}
        "nav_post": None,         # NAV right after last rebalance
        "nav_date": None,
        "bench": {"nav_post": None, "date": None, "names": []},
        "shadow": {},            # variant_id -> mark-only book state
        "scores": {},             # refresh_date -> {sym: score}
        "periods": [],
        "kill": {"trail_streak": 0, "spearman_streak": 0,
                 "status": "alive"},
        "method": {
            "universe": "TH only — vi-score.py siamchart top-80 turnover",
            "selection": "Phase-0 gate score>=60 & price<=0.77*IV; "
                         "fallback top-quintile of TH scores if <5 gated",
            "weighting": "equal-weight",
            "benchmark": "equal-weight mean of TH scored universe, gross",
            "cost": "0.4% TH round-trip on one-side traded notional",
            "exclusions": "US names; VI/VI-/SMA/ADX Layer-2 trigger",
            "shadow": "mark-only variant books under ledger['shadow'] "
                      "(SHADOW_VARIANTS in vi-paper.py); equal-weight, "
                      "no cash/costs — selection evidence only",
        },
    }


def mark_positions(positions: dict, bars_map: dict) -> dict:
    """sym -> {value, cost, ret, stale}."""
    out = {}
    for sym, pos in positions.items():
        lots = pos.get("lots") or []
        cost = sum(l["thb"] for l in lots)
        rec = bars_map.get(sym)
        times, adj = _bars_arrays(rec)
        if not times or not adj or cost <= 0:
            out[sym] = {"value": cost, "cost": cost, "ret": 0.0,
                        "stale": True}
            continue
        latest = adj[-1]
        val = 0.0
        for lot in lots:
            a0 = adj_on_or_before(times, adj, lot["d"])
            val += lot["thb"] * (latest / a0) if a0 else lot["thb"]
        out[sym] = {"value": val, "cost": cost,
                    "ret": (val / cost - 1.0) if cost else 0.0,
                    "stale": False}
    return out


def bench_value(bench: dict, bars_map: dict, asof: str) -> tuple[float | None, int]:
    """Benchmark mark: nav_post grown by the equal-weight mean total
    return of its constituent names since bench['date']."""
    if bench.get("nav_post") is None or not bench.get("date"):
        return None, 0
    rets = []
    for sym in bench.get("names") or []:
        r = total_return_since(bars_map.get(sym), bench["date"])
        if r is not None:
            rets.append(r)
    if not rets:
        return bench["nav_post"], 0
    return bench["nav_post"] * (1.0 + sum(rets) / len(rets)), len(rets)


# ------------------------------------------------------------- scoring ----

def fetch_scores(viscore, thai: list[str], args,
                 extra_scorers: tuple = ()) -> list[dict]:
    """Live vi-score.py scoring, TH only. Returns per-name rows.

    Rows keep the v1 score/gate/iv as the live fields; each scorer in
    extra_scorers adds row['alt'][scorer] = {score, iv, gate} for the
    shadow variants (mark-only — live selection never reads 'alt').
    """
    y = viscore.Yahoo(refresh=args.refresh)
    rows = []
    for i, sym in enumerate(thai):
        try:
            rec = fetch_fundamentals_fresh(viscore, y, sym, args)
        except Exception as e:  # noqa: BLE001
            print(f"[{i+1}/{len(thai)}] {sym}: FUND FAIL {e}",
                  file=sys.stderr)
            continue
        m = viscore.compute_metrics(rec)
        if not m.get("price"):
            print(f"[{i+1}/{len(thai)}] {sym}: no price, skip",
                  file=sys.stderr)
            continue
        total, comps = viscore.score(m, "TH")
        iv, iv_fcf, iv_earn = viscore.intrinsic_value(m, "TH")
        px = m["price"]
        alt = {}
        for sc in extra_scorers:
            m2 = viscore.compute_metrics(rec, sc)
            t2, _ = viscore.score(m2, "TH", sc)
            iv2, _, _ = viscore.intrinsic_value(m2, "TH", sc)
            alt[sc] = {
                "score": round(t2, 1), "iv": iv2,
                "gate": bool(t2 >= GATE_SCORE and iv2
                             and px <= MOS_RATIO * iv2),
            }
        rows.append({
            "sym": sym, "region": "TH", "score": round(total, 1),
            "components": {k: round(v, 3) for k, v in comps.items()},
            "price": px, "iv": iv, "iv_fcf": iv_fcf, "iv_earn": iv_earn,
            "mos_ratio_actual": (px / iv) if iv else None,
            "mos_flag": bool(iv and px <= MOS_RATIO * iv),
            "gate": bool(total >= GATE_SCORE
                         and iv and px <= MOS_RATIO * iv),
            "alt": alt,
        })
        # shadow-variant inputs: alt scorer results + sector for caps.
        # compute_metrics/score are pure transforms — no extra fetches.
        rows[-1]["alt"] = {
            sc: sv for sc in SHADOW_SCORERS
            if (sv := _score_scorer(viscore, rec, sc))}
        ap = ((rec.get("quoteSummary") or {}).get("assetProfile")
              or {})
        rows[-1]["sector"] = ap.get("sector")
        rows[-1]["industry"] = ap.get("industry")
        gate = "GATE" if rows[-1]["gate"] else "    "
        extra = "".join(
            f" {k}={v['score']:5.1f}" for k, v in rows[-1]["alt"].items())
        print(f"[{i+1}/{len(thai)}] {gate} {sym:10s} "
              f"score={total:5.1f}{extra} px={px}", flush=True)
    return rows


def fetch_fundamentals_fresh(viscore, y, sym: str, args) -> dict:
    """fetch_fundamentals with an age check: refetch when the cache is
    older than --fund-max-age days (quarterly cadence => stale-by-default
    protection) or --refresh is set."""
    refresh = args.refresh
    # sector-cap shadow variants need assetProfile; caches written
    # before the module was added count as stale (symbols Yahoo has no
    # profile for will refetch each run — bounded, few names).
    need_sector = any(v.get("sector_cap") for v in SHADOW_VARIANTS)
    if not refresh:
        safe = re.sub(r"[^A-Za-z0-9.]", "_", sym) + ".json"
        path = viscore.FUND_DIR / safe
        try:
            rec = json.loads(path.read_text())
            fetched = datetime.fromisoformat(rec["fetched_at"])
            age = (datetime.now(timezone.utc) - fetched).days
            missing_sector = (
                need_sector
                and not ((rec.get("quoteSummary") or {})
                         .get("assetProfile")))
            if age > args.fund_max_age or missing_sector:
                refresh = True
        except (OSError, json.JSONDecodeError, KeyError,
                ValueError):
            pass  # no usable cache -> fetch anyway
    return viscore.fetch_fundamentals(y, sym, refresh)


def fetch_bars_map(vietc, syms: list[str], refresh: bool) -> dict:
    """sym -> bars record, parallel."""
    out = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(vietc.fetch_bars, s, refresh): s for s in syms}
        done = 0
        for fut in as_completed(futs):
            sym = futs[fut]
            done += 1
            try:
                out[sym] = fut.result()
            except Exception as e:  # noqa: BLE001
                print(f"  bars fail {sym}: {e}", file=sys.stderr)
            if done % 20 == 0:
                print(f"  bars {done}/{len(syms)}", flush=True)
    return out


# ------------------------------------------------------------- selection ---

def _select_from_view(view: list[dict], bars_map: dict):
    """Card's selection rule over a generic {sym,score,gate} view.
    Returns (rule, selected, notes); selected is score-desc."""
    tradable = [r for r in view
                if r.get("score") is not None
                and _bars_arrays(bars_map.get(r["sym"]))[0]]
    gated = [r for r in tradable if r.get("gate")]
    notes = []
    if len(gated) >= MIN_GATE:
        sel = sorted(gated, key=lambda r: -r["score"])
        return "gate", sel, notes
    # widen to top quintile of the TH score distribution
    k = max(3, math.ceil(QUINTILE * len(tradable)))
    sel = sorted(tradable, key=lambda r: -r["score"])[:k]
    notes.append(
        f"gate produced {len(gated)} name(s) (<{MIN_GATE}) -> widened "
        f"to top quintile: top {len(sel)} of {len(tradable)} scored TH "
        f"names by score")
    return "top-quintile", sel, notes


def select_portfolio(rows: list[dict], bars_map: dict):
    """Apply the card's selection rule to the live (v1) rows.
    Returns (rule, selected, notes).

    rows must carry score/gate; only names with usable bars are
    tradable, so the tradable set = scored AND has bars.
    """
    return _select_from_view(rows, bars_map)


# ------------------------------------------------------- shadow variants --

def _pct_project(view: list[dict], pct_gate: float) -> None:
    """'pct' projection (OPS-2566): in-place rewrite of each row's
    scorer output to its within-universe percentile on a 0-100 scale —
    mid-rank (below + half the ties) over ALL scored rows — and gate =
    percentile >= pct_gate. _select_from_view then applies the stock
    gate/top-quintile/top_n rules to ranks. The percentile universe
    is every scored row; bars availability only gates tradability."""
    vals = sorted(v["score"] for v in view
                  if v.get("score") is not None)
    n = len(vals)
    for v in view:
        s = v.get("score")
        if s is None or n == 0:
            v["score"] = None
            v["gate"] = False
            continue
        lo = bisect.bisect_left(vals, s)
        hi = bisect.bisect_right(vals, s)
        v["score"] = round(100.0 * (lo + 0.5 * (hi - lo)) / n, 2)
        v["gate"] = v["score"] >= pct_gate


def _last_bar_date(bars_map: dict, today: str, vietc) -> str:
    """Latest daily-bar date across the map, capped at today — the
    effective score date for rankvbt (metrics_at's close lookup needs
    a trading day; on weekends/holidays 'today' has no bar yet)."""
    latest = 0
    for rec in (bars_map or {}).values():
        bars = (rec or {}).get("bars") or []
        if bars:
            latest = max(latest, int(bars[-1][0]))
    if latest <= 0:
        return today
    return min(vietc._d(latest), today)


def fetch_rank_panels(vietc, syms: list[str], args) -> dict:
    """{sym: vi-backtest annual panel {type:{asOfDate:val}}} for the
    rankvbt projection — vietc.fetch_timeseries on the FUND_MAX_AGE_DAYS
    cache-age cadence (same freshness rule as fundamentals), parallel.
    Panels missing/failing are simply absent -> those names get no
    rank score."""
    out = {}

    def one(sym: str):
        ref = bool(args.refresh)
        if not ref:
            try:
                ref = ((time.time() - vietc._ts_cache(sym).stat().st_mtime)
                       / 86400.0) > args.fund_max_age
            except OSError:
                ref = True                     # no cache -> fetch
        try:
            return sym, vietc.fetch_timeseries(sym, ref)
        except Exception as e:  # noqa: BLE001
            print(f"  rankvbt panel fail {sym}: {e}", file=sys.stderr)
            return sym, None

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for sym, panel in ex.map(one, syms):
            if panel:
                out[sym] = panel
    return out


def _rankvbt_view(rows: list[dict], bars_map: dict, vietc,
                  today: str, panels: dict | None) -> list[dict]:
    """'rankvbt' projection — vi-backtest metric-level rank semantics,
    the scorer evidenced by the PIT book sim (pit:rank in
    docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json:
    +47.0pp excess vs pit:v1abs +10.4pp on the same universe/picks).
    vietc.metrics_at rebuilds each name's PIT fundamentals panel
    (annual FYs usable only after the 150d publication lag — the same
    convention as vi-backtest/vi-th-pit-book); every METRIC_MAP metric
    is percentile-ranked cross-sectionally over today's scored set,
    component = mean of its metric ranks, total = WEIGHTS-weighted
    mean requiring >=MIN_COMPONENTS components (score=None below that,
    mirroring rank_scores). Gate = rank score >= GATE_SCORE AND the
    row's live MOS flag — the same shared-IV leg pit:rank used."""
    eff = _last_bar_date(bars_map, today, vietc)
    mets = []
    for r in rows:
        panel = (panels or {}).get(r["sym"])
        if not panel:
            continue
        m = vietc.metrics_at(panel, bars_map.get(r["sym"]), eff)
        if not m:
            continue
        m["sym"] = r["sym"]
        mets.append(m)
    metric_rank: dict[str, dict[str, float]] = {}
    for metric, (comp, direction) in vietc.METRIC_MAP.items():
        vals = [(r["sym"], r[metric], direction)
                for r in mets
                if isinstance(r.get(metric), (int, float))
                and math.isfinite(r[metric])]
        rk = vietc._ranks(vals)
        for s, v, d in vals:
            rr = rk[s]
            metric_rank.setdefault(s, {})[metric] = (
                rr if d > 0 else 1.0 - rr + 1.0 / len(vals))
    by_sym = {r["sym"]: r for r in rows}
    view = []
    for r in mets:
        sym = r["sym"]
        comps: dict[str, float] = {}
        for comp in vietc.WEIGHTS:
            rs = [metric_rank[sym][mm]
                  for mm, (c, _) in vietc.METRIC_MAP.items()
                  if c == comp and mm in metric_rank.get(sym, {})]
            if rs:
                comps[comp] = sum(rs) / len(rs)
        score = None
        if len(comps) >= vietc.MIN_COMPONENTS:
            wsum = sum(vietc.WEIGHTS[c] for c in comps)
            score = 100.0 * sum(vietc.WEIGHTS[c] * comps[c]
                                for c in comps) / wsum
        live = by_sym.get(sym) or {}
        view.append({"sym": sym, "score": score,
                     "gate": bool(score is not None
                                  and score >= GATE_SCORE
                                  and live.get("mos_flag"))})
    return view


def variant_view(variant: dict, rows: list[dict],
                 bars_map: dict | None = None, vietc=None,
                 today: str | None = None,
                 rank_panels: dict | None = None) -> list[dict]:
    """Project scored rows into the {sym,score,gate} view a variant's
    scorer would see. v1 reads the live fields; other scorers read the
    per-row 'alt' scores computed by fetch_scores. A 'pct' projection
    (OPS-2566) then rewrites score->within-universe percentile and
    gate->pct>=pct_gate — rank semantics, no absolute-score/IV gate.
    A 'rankvbt' projection (vi-scorer-semantics-respec) instead rebuilds
    the vi-backtest metric-level rank score via vietc.metrics_at —
    needs bars_map/vietc/rank_panels."""
    if variant.get("projection") == "rankvbt":
        if vietc is None:
            raise ValueError("rankvbt projection requires vietc "
                             "(vi-backtest module)")
        return _rankvbt_view(rows, bars_map or {}, vietc,
                             today or _today(), rank_panels)
    sc = variant["scorer"]
    view = []
    for r in rows:
        if sc == "v1":
            view.append({"sym": r["sym"], "score": r.get("score"),
                         "gate": r.get("gate")})
        else:
            a = (r.get("alt") or {}).get(sc) or {}
            view.append({"sym": r["sym"], "score": a.get("score"),
                         "gate": a.get("gate")})
    if variant.get("projection") == "pct":
        _pct_project(view, variant.get("pct_gate", 80.0))
    elif variant.get("projection"):
        raise ValueError(
            f"unknown variant projection {variant['projection']!r}")
    return view


def shadow_select(variant: dict, rows: list[dict], bars_map: dict,
                  sectors: dict, vietc=None, today: str | None = None,
                  rank_panels: dict | None = None):
    """Run a shadow variant's selection. Returns
    (rule, selected_view, notes). vietc/today/rank_panels feed the
    'rankvbt' projection (ignored by other projections)."""
    rule, sel, notes = _select_from_view(
        variant_view(variant, rows, bars_map=bars_map, vietc=vietc,
                     today=today, rank_panels=rank_panels),
        bars_map)
    cap = variant.get("sector_cap")
    if top_n and cap:
        sel, xnotes = _cap_top_n_sector(sel, top_n, cap, sectors)
        rule = f"{rule}+top{top_n}+sector-cap{cap}"
        notes += xnotes
    elif top_n:
        before = len(sel)
        sel = _cap_top_n(sel, top_n)
        rule = f"{rule}+top{top_n}"
        if before > top_n:
            notes.append(
                f"top-{top_n}: kept top {top_n} of {before} "
                f"gate/quintile picks by score")
    elif cap:
        counts: dict[str, int] = {}
        kept, dropped = [], []
        for r in sel:                      # already score-descending
            sec = _sector_bucket(r["sym"], sectors)
            if counts.get(sec, 0) < cap:
                kept.append(r)
                counts[sec] = counts.get(sec, 0) + 1
            else:
                dropped.append(r["sym"])
        sel = kept
        rule = f"{rule}+sector-cap{cap}"
        if dropped:
            notes.append(
                f"sector cap {cap}: dropped {len(dropped)} name(s) "
                f"over the per-sector limit: {', '.join(dropped)}")
    top_n = variant.get("top_n")
    if top_n and len(sel) > top_n:
        dropped = [r["sym"] for r in sel[top_n:]]
        sel = sel[:top_n]
        rule = f"{rule}+top{top_n}"
        notes.append(
            f"top-{top_n} cap: dropped {len(dropped)} lower-score "
            f"name(s): {', '.join(dropped)}")
    return rule, sel, notes


def update_shadow(ledger: dict, variant_id: str, sel_syms: list[str],
                  bars_map: dict, today: str) -> dict:
    """Mark-only shadow book: NAV grows by the equal-weight mean total
    return of LAST refresh's picks since then (same convention as the
    benchmark), then the book resets to today's picks at equal weight.
    No cash, no costs — pure selection evidence."""
    sh = ledger.setdefault("shadow", {}).setdefault(variant_id, {})
    nav0 = ledger.get("nav0") or NAV0_DEFAULT
    prev_nav, prev_date = sh.get("nav"), sh.get("date")
    prev_names = sh.get("names") or []
    period_ret = None
    if prev_nav is not None and prev_date and prev_names:
        rets = [r for r in (total_return_since(bars_map.get(s),
                                               prev_date)
                            for s in prev_names)
                if r is not None]
        period_ret = sum(rets) / len(rets) if rets else 0.0
        nav = prev_nav * (1.0 + period_ret)
    else:
        nav = nav0                        # baseline: start at nav0
    sh.update({"nav0": nav0, "nav": round(nav, 2), "date": today,
               "names": list(sel_syms)})
    return {"nav": sh["nav"], "period_ret": period_ret,
            "cum_ret": (nav / nav0 - 1.0) if nav0 else None,
            "n_prev": len(prev_names)}


# ------------------------------------------------- promotion review ----
# OPS-2409 / card ...-fab7ac: the scheduled decision point for shadow
# variants. Pure read of ledger['periods'] (per-refresh history) +
# ledger['shadow'] (retired flags) — no network, no mutation. The
# caller (refresh) applies retire flags; `status` only reads.

def _sharpe(rets: list) -> float | None:
    """mean/pstdev over a return series; None when <2 obs or zero
    variance (degenerate — comparison falls back to tie rules)."""
    n = len(rets)
    if n < 2:
        return None
    mu = sum(rets) / n
    var = sum((r - mu) ** 2 for r in rets) / (n - 1)
    sd = math.sqrt(var)
    return (mu / sd) if sd > 0 else None


def _sharpe_not_worse(v, live) -> bool:
    """True when the variant's Sharpe is not worse than live's.
    Degenerate cases: both None -> tie (not worse); variant None while
    live has a ratio -> cannot prove not-worse -> False; live None ->
    variant is not worse by default."""
    if v is None:
        return live is None
    return live is None or v >= live


def _max_drawdown(series: list) -> float | None:
    """series = [(date, nav), ...] sorted by date -> worst peak-to-
    trough drawdown as a negative fraction (e.g. -0.123), None when
    fewer than 2 usable marks."""
    navs = [nav for _, nav in series if nav is not None]
    if len(navs) < 2:
        return None
    peak, mdd = navs[0], 0.0
    for nav in navs[1:]:
        peak = max(peak, nav)
        if peak > 0:
            mdd = min(mdd, nav / peak - 1.0)
    return mdd if mdd < 0 else 0.0


def _shadow_retired(ledger: dict, variant_id: str) -> bool:
    return bool(((ledger.get("shadow") or {}).get(variant_id) or {})
                .get("retired"))


def promotion_review(ledger: dict) -> dict:
    """Build the promotion-review block from ledger history.

    Evidence base = ledger['periods'] deduped by date (same-day
    reruns append duplicates; last write wins). Per variant:
    tracked refreshes, comparison quarters (both period_ret and live
    port_ret present), wins over the last PROMO_WINDOW quarters,
    cumulative gap vs live in pp, Sharpe vs live over all comparison
    quarters, maxDD vs live over refresh NAV marks, and the
    pre-registered recommendation.
    """
    by_date = {}
    for p in ledger.get("periods") or []:
        d = p.get("date")
        if d:
            by_date[d] = p
    dates = sorted(by_date)
    live = {d: {"port_ret": by_date[d].get("port_ret"),
                "cum_ret": by_date[d].get("cum_ret"),
                "nav": by_date[d].get("nav_post")} for d in dates}

    variants = {}
    for v in SHADOW_VARIANTS:
        vid = v["id"]
        obs = {d: (by_date[d].get("shadow") or {}).get(vid)
               for d in dates}
        obs = {d: s for d, s in obs.items() if s is not None}
        tracked = len(obs)
        qs = [{"date": d, "var_ret": s["period_ret"],
               "live_ret": live[d]["port_ret"],
               "win": s["period_ret"] > live[d]["port_ret"]}
              for d, s in obs.items()
              if s.get("period_ret") is not None
              and live[d]["port_ret"] is not None]
        qs.sort(key=lambda q: q["date"])
        window = qs[-PROMO_WINDOW:]
        wins = sum(1 for q in window if q["win"])
        # cumulative gap over the variant's TRACKED window (first ->
        # latest shared obs date), re-based at the window start so
        # live returns from before shadow tracking don't bias the
        # comparison (a variant can't inherit live's pre-race P&L)
        gap_pp = None
        obs_dates = sorted(obs)
        if obs_dates:
            d0, d1 = obs_dates[0], obs_dates[-1]
            v0 = obs[d0].get("cum_ret")
            v1 = obs[d1].get("cum_ret")
            l0, l1 = live[d0]["cum_ret"], live[d1]["cum_ret"]
            if None not in (v0, v1, l0, l1):
                vw = (1.0 + v1) / (1.0 + v0) - 1.0
                lw = (1.0 + l1) / (1.0 + l0) - 1.0
                gap_pp = round((vw - lw) * 100.0, 2)
        v_sh = _sharpe([q["var_ret"] for q in qs])
        l_sh = _sharpe([q["live_ret"] for q in qs])
        v_mdd = _max_drawdown(
            [(d, obs[d].get("nav")) for d in dates if d in obs])
        # live maxDD over the SAME window (variant's tracked dates) —
        # like-for-like, not live's whole history
        l_mdd = _max_drawdown(
            [(d, live[d]["nav"]) for d in dates
             if d in obs and live[d]["nav"] is not None])
        sh_state = (ledger.get("shadow") or {}).get(vid) or {}
        retired = bool(sh_state.get("retired"))
        eligible = tracked >= PROMO_MIN_REFRESHES
        if retired:
            rec = "retire"
        elif not eligible:
            rec = "keep-racing"
        elif gap_pp is not None and gap_pp < -PROMO_RETIRE_GAP_PP:
            rec = "retire"
        elif (gap_pp is not None and gap_pp > 0
              and wins >= PROMO_MIN_QUARTER_WINS
              and _sharpe_not_worse(v_sh, l_sh)):
            rec = "promote-candidate"
        else:
            rec = "keep-racing"
        variants[vid] = {
            "desc": v.get("desc"),
            "tracked_refreshes": tracked,
            "comparison_quarters": len(qs),
            "quarter_wins": wins,
            "window_quarters": len(window),
            "cum_gap_pp": gap_pp,
            "sharpe": (round(v_sh, 3) if v_sh is not None else None),
            "live_sharpe": (round(l_sh, 3)
                            if l_sh is not None else None),
            "maxdd": (round(v_mdd, 4)
                      if v_mdd is not None else None),
            "live_maxdd": (round(l_mdd, 4)
                           if l_mdd is not None else None),
            "eligible": eligible,
            "recommendation": rec,
            "retired": retired,
            "retired_at": sh_state.get("retired") or None,
        }
    return {
        "asof": dates[-1] if dates else None,
        "criteria": {
            "min_refreshes": PROMO_MIN_REFRESHES,
            "window_quarters": PROMO_WINDOW,
            "min_quarter_wins": PROMO_MIN_QUARTER_WINS,
            "retire_gap_pp": PROMO_RETIRE_GAP_PP,
            "semantics": "wins counted over the last "
                         f"{PROMO_WINDOW} comparison quarters "
                         "(variant period_ret vs live port_ret, "
                         "both non-null); >=3 required. cum_gap_pp "
                         "is the cumulative-return gap re-based over "
                         "the variant's tracked window (pre-tracking "
                         "live returns excluded). Sharpe = "
                         "mean/pstdev of quarterly period returns "
                         "(gross-of-cost shadow vs net-of-cost "
                         "live — selection evidence, not a like-"
                         "for-like P&L). AUTO-PROMOTE: the best "
                         "qualifier (highest Sharpe) becomes the "
                         "live selector for that refresh; "
                         "VI_AUTO_PROMOTE=0 -> recommend-only; "
                         "rollback `vi-paper.py selector v1`.",
        },
        "variants": variants,
    }


# ------------------------------------------- live selector + auto-promo --
# OPS-2409 delta (card ...-819572): the live selector is whichever rule
# spec currently drives select_portfolio — 'v1' (the original scorer,
# uncapped) or a promoted SHADOW_VARIANTS id persisted in
# ledger['live_selector']. Auto-promotion is decided BEFORE selection
# each refresh from the pre-period promotion_review, so a fired bar
# takes effect in that same refresh.

def auto_promote_enabled() -> bool:
    """Kill-switch: AUTO_PROMOTE constant AND VI_AUTO_PROMOTE env —
    either can force recommend-only mode."""
    if not AUTO_PROMOTE:
        return False
    return os.environ.get("VI_AUTO_PROMOTE", "1").strip().lower() \
        not in ("0", "false", "no", "off")


def live_selector_spec(ledger: dict) -> dict:
    """The rule spec driving live selection. ledger['live_selector']
    holds a SHADOW_VARIANTS id after an auto-/manual promotion;
    absent or 'v1' = the original v1 rule."""
    sel = ledger.get("live_selector") or "v1"
    if sel == "v1":
        return {"id": "v1", "scorer": "v1", "sector_cap": None,
                "top_n": None,
                "desc": "live v1 — default selector"}
    for v in SHADOW_VARIANTS:
        if v["id"] == sel:
            return v
    print(f"warn: ledger live_selector {sel!r} is not a known variant "
          "— falling back to v1", file=sys.stderr)
    return {"id": "v1", "scorer": "v1", "sector_cap": None,
            "top_n": None, "desc": "live v1 — default selector"}


def live_select(spec: dict, rows: list[dict], bars_map: dict,
                sectors: dict, vietc=None, today: str | None = None,
                rank_panels: dict | None = None):
    """Live-book selection under the active selector spec. The default
    v1 spec keeps the original code path; a promoted variant reuses the
    shadow machinery (scorer view + sector cap + top-N) and maps the
    winning view rows back onto the scored rows for price/IV detail."""
    if (spec.get("scorer") == "v1" and not spec.get("sector_cap")
            and not spec.get("top_n") and not spec.get("projection")):
        return select_portfolio(rows, bars_map)
    rule, sel_view, notes = shadow_select(spec, rows, bars_map,
                                          sectors or {}, vietc=vietc,
                                          today=today,
                                          rank_panels=rank_panels)
    by_sym = {r["sym"]: r for r in rows}
    selected = []
    for sv in sel_view:
        r = by_sym.get(sv["sym"]) or {}
        selected.append({
            "sym": sv["sym"], "score": sv.get("score"),
            "gate": sv.get("gate"), "price": r.get("price"),
            "iv": r.get("iv"),
            "mos_ratio_actual": r.get("mos_ratio_actual"),
        })
    return rule, selected, notes


def pick_promotion_candidate(promo: dict) -> str | None:
    """Best promote-candidate by risk-adjusted return: highest Sharpe,
    cum_gap_pp as tiebreak (also covers the all-None-Sharpe degenerate
    case). Returns the variant id or None. Multiple qualifiers -> top
    one only."""
    cands = [(vid, vr) for vid, vr in
             (promo.get("variants") or {}).items()
             if vr.get("recommendation") == "promote-candidate"
             and not vr.get("retired")]
    if not cands:
        return None
    vid, _ = max(cands, key=lambda kv: (
        kv[1].get("sharpe") if kv[1].get("sharpe") is not None
        else float("-inf"),
        kv[1].get("cum_gap_pp") if kv[1].get("cum_gap_pp") is not None
        else float("-inf"),
        kv[0]))
    return vid


def apply_auto_promotion(ledger: dict, promo: dict | None,
                         today: str) -> dict | None:
    """AUTO-PROMOTE: when the pre-registered bar fires, the best
    risk-adjusted qualifier becomes the live selector for THIS refresh
    (ledger['live_selector'] is set before selection runs). Kill-switch
    off -> recommend-only, returns None. Returns the promotion event
    dict for the notify/report channels, or None."""
    if promo is None or not auto_promote_enabled():
        return None
    vid = pick_promotion_candidate(promo)
    if not vid:
        return None
    cur = ledger.get("live_selector") or "v1"
    if vid == cur:
        return None                       # already live — no event
    vr = (promo.get("variants") or {}).get(vid) or {}
    spec = next((v for v in SHADOW_VARIANTS if v["id"] == vid), {})
    ledger["live_selector"] = vid
    return {
        "type": "promote", "variant": vid,
        "desc": spec.get("desc") or vr.get("desc"),
        "from_selector": cur, "to_selector": vid,
        "effective": today,
        "tracked_refreshes": vr.get("tracked_refreshes"),
        "comparison_quarters": vr.get("comparison_quarters"),
        "quarter_wins": vr.get("quarter_wins"),
        "window_quarters": vr.get("window_quarters"),
        "cum_gap_pp": vr.get("cum_gap_pp"),
        "sharpe": vr.get("sharpe"),
        "live_sharpe": vr.get("live_sharpe"),
        "rollback_cmd": ROLLBACK_CMD,
    }


# ------------------------------------------------------------- notify ----
# Promotion/retirement events fan out to ALL of: Telegram (ChabaGold via
# experiments/gold-thb-usd-causality/live/tg_send.py — gold bot direct,
# ssh-idc03 relay fallback), card comms on OPS-2409 + DEV-2230 via
# board-api, and a '## Promotion event' section in the refresh .md
# (written from period['promotion_events'] — see write_report).
# Non-events send NOTHING (the regular review table is report-only).
# VI_PAPER_NOTIFY_DRYRUN=1 prints each payload instead of sending —
# the unit-level check path, never a real promotion.

def _notify_dryrun() -> bool:
    return os.environ.get("VI_PAPER_NOTIFY_DRYRUN", "").strip() \
        not in ("", "0")


def _event_stats_txt(ev: dict) -> str:
    gap = _fmt_pp(ev.get("cum_gap_pp"))
    sh = "—" if ev.get("sharpe") is None \
        else f"{ev['sharpe']:+.2f}"
    lsh = "—" if ev.get("live_sharpe") is None \
        else f"{ev['live_sharpe']:+.2f}"
    w = f"{ev.get('quarter_wins')}/{ev.get('window_quarters')}"
    return (f"cum gap vs live v1 {gap} over the tracked window, "
            f"Sharpe {sh} vs live {lsh}, ahead {w} recent quarters "
            f"after {ev.get('tracked_refreshes')} tracked refreshes")


def event_notify_text(ev: dict, today: str) -> str:
    """Plain-language Telegram body: which variant, numbers vs live
    v1, effective date, exact rollback command."""
    if ev.get("type") == "promote":
        return (
            f"VI paper AUTO-PROMOTION — {ev['variant']} is now the "
            f"live selector, effective the {today} refresh.\n"
            f"{ev.get('desc') or ''}\n"
            f"Evidence: {_event_stats_txt(ev)} — the pre-registered "
            "bar (>=4 refreshes tracked, ahead on return, Sharpe not "
            "worse, ahead >=3/4 quarters) fired and it was the best "
            "risk-adjusted qualifier.\n"
            f"Rollback: {ev.get('rollback_cmd')}  (all variants keep "
            "running mark-only; VI_AUTO_PROMOTE=0 returns to "
            "recommend-only)\n"
            f"Report: docs/reports/vi-paper-{today}.md — cards "
            "OPS-2409/DEV-2230 notified.")
    return (
        f"VI paper shadow RETIRED — {ev['variant']} dropped from "
        f"shadow tracking as of {today}.\n"
        f"{ev.get('desc') or ''}\n"
        f"Final evidence: {_event_stats_txt(ev)} (retire bar: cum "
        f"gap <-{PROMO_RETIRE_GAP_PP}pp at >={PROMO_MIN_REFRESHES} "
        "refreshes). Frozen evidence stays in the ledger periods; "
        "the live book is untouched.\n"
        f"Report: docs/reports/vi-paper-{today}.md — cards "
        "OPS-2409/DEV-2230 notified.")


def event_card_text(ev: dict, today: str) -> str:
    """Short card-comms body for OPS-2409 / DEV-2230."""
    if ev.get("type") == "promote":
        return (f"vi-paper auto-promotion {today}: {ev['variant']} -> "
                f"live selector (was {ev.get('from_selector')}). "
                f"{_event_stats_txt(ev)}. Effective {today} refresh. "
                f"Rollback: `{ev.get('rollback_cmd')}`. Detail: "
                f"docs/reports/vi-paper-{today}.md")
    return (f"vi-paper shadow retired {today}: {ev['variant']} "
            f"(cum gap {ev.get('cum_gap_pp')}pp vs live). Frozen "
            f"evidence in ledger periods; report "
            f"docs/reports/vi-paper-{today}.md")


def _tg_send_promo(text: str) -> dict:
    """Telegram via tg_send.py: gold bot direct (ChabaGold group),
    ssh-idc03 relay fallback. Never raises."""
    if _notify_dryrun():
        print(f"[notify-dry-run] telegram:\n{text}", file=sys.stderr)
        return {"ok": True, "dry_run": True}
    try:
        tg = _load("tg_send", ROOT / "experiments"
                   / "gold-thb-usd-causality" / "live" / "tg_send.py")
        resp = tg.send_gold_bot(text)
        if resp is not None:
            return resp
        return tg.send_relay(TG_RELAY_PORT, text,
                             project_id="vi-paper") \
            or {"ok": False, "message_id": None}
    except Exception as e:  # noqa: BLE001
        print(f"tg notify failed: {e}", file=sys.stderr)
        return {"ok": False, "error": str(e)}


def _board_comment(card_id: str, text: str) -> bool:
    """One card comm via board-api /comment. Never raises."""
    if _notify_dryrun():
        print(f"[notify-dry-run] card {card_id}:\n{text}",
              file=sys.stderr)
        return True
    body = json.dumps({"id": card_id, "from": "vi-paper",
                       "text": text}).encode()
    req = urllib.request.Request(
        BOARD_API + "/comment", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            ok = 200 <= r.status < 300
    except Exception as e:  # noqa: BLE001
        print(f"board comment {card_id} failed: {e}", file=sys.stderr)
        ok = False
    return ok


def emit_promotion_events(events: list, today: str) -> list:
    """Fan out promotion/retirement events to Telegram + both notify
    cards. Best-effort per channel; returns per-channel results. The
    report channel is period['promotion_events'] -> write_report —
    not sent here."""
    results = []
    for ev in events or []:
        tg_text = event_notify_text(ev, today)
        card_text = event_card_text(ev, today)
        results.append({"type": ev.get("type"),
                        "variant": ev.get("variant"),
                        "channel": "telegram",
                        "ok": bool((_tg_send_promo(tg_text) or {})
                                   .get("ok"))})
        for cid in PROMO_NOTIFY_CARDS:
            results.append({"type": ev.get("type"),
                            "variant": ev.get("variant"),
                            "channel": f"card:{cid}",
                            "ok": _board_comment(cid, card_text)})
    return results


def promotion_event_md_lines(events: list) -> list:
    """'## Promotion event' markdown section for the refresh report."""
    lines = ["", "## Promotion event", ""]
    for ev in events or []:
        if ev.get("type") == "promote":
            lines += [
                f"- **AUTO-PROMOTED {ev['variant']}** -> live selector, "
                f"effective {ev.get('effective')}.",
                f"  - {ev.get('desc')}",
                f"  - evidence: {_event_stats_txt(ev)}",
                f"  - rollback: `{ev.get('rollback_cmd')}` — all "
                "variants keep running mark-only; "
                "VI_AUTO_PROMOTE=0 -> recommend-only",
                "  - notified: Telegram (ChabaGold) + card comms "
                "OPS-2409/DEV-2230",
            ]
        else:
            lines += [
                f"- **RETIRED {ev['variant']}** as of "
                f"{ev.get('at', '—')} — drops from the next refresh's "
                "shadow loop; frozen evidence stays in the ledger "
                "periods.",
                f"  - {ev.get('desc')}",
                f"  - evidence: {_event_stats_txt(ev)}",
                "  - notified: Telegram (ChabaGold) + card comms "
                "OPS-2409/DEV-2230",
            ]
    return lines


def cmd_selector(ledger: dict, arg: str | None) -> int:
    """`vi-paper.py selector [v1|<variant-id>]` — show or set the live
    selector (the built-in rollback path)."""
    cur = ledger.get("live_selector") or "v1"
    if not arg:
        print(f"live_selector: {cur}")
        return 0
    arg = arg.strip()
    valid = {"v1"} | {v["id"] for v in SHADOW_VARIANTS}
    if arg not in valid:
        print(f"unknown selector {arg!r} — valid: {sorted(valid)}",
              file=sys.stderr)
        return 2
    if arg == cur:
        print(f"live_selector already {arg}")
        return 0
    ledger["live_selector"] = arg
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, indent=1, default=str))
    print(f"live_selector: {cur} -> {arg} (takes effect at the next "
          f"refresh; ledger {LEDGER_PATH})")
    return 0


def fetch_sectors(viscore, syms: list[str], refresh: bool) -> dict:
    """sym -> Yahoo quoteType sector, cached ~1y in data/vi-paper/
    sectors.json (sector is static; only fetched for sector-cap
    variants)."""
    cache = DATA_DIR / "sectors.json"
    data = {}
    if not refresh and cache.exists():
        try:
            data = json.loads(cache.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
    fmap = dict(data.get("map") or {})
    stale = True
    try:
        fetched = datetime.fromisoformat(data.get("fetched_at") or "")
        stale = (datetime.now(timezone.utc) - fetched).days \
            > SECTOR_TTL_DAYS
    except ValueError:
        pass
    if stale:
        fmap = {}
    y = viscore.Yahoo(refresh=False)
    missing = [s for s in syms if s not in fmap]
    for i, sym in enumerate(missing):
        sector = None
        for host in ("query2", "query1"):
            url = (f"https://{host}.finance.yahoo.com/v10/finance/"
                   f"quoteSummary/" + urllib.parse.quote(sym, safe="")
                   + f"?modules=quoteType&crumb={y.crumb}")
            try:
                d = y._get(url)
            except RuntimeError:
                continue
            res = ((d.get("quoteSummary") or {}).get("result")
                   or [None])[0]
            qt = (res or {}).get("quoteType") or {}
            sector = qt.get("sector") or qt.get("industry")
            break
        fmap[sym] = sector
        time.sleep(viscore.REQUEST_SLEEP)
        if (i + 1) % 20 == 0:
            print(f"  sectors {i+1}/{len(missing)}", flush=True)
    if missing or stale:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(
            {"fetched_at": _now(), "map": fmap}, indent=1))
    return {s: fmap.get(s) for s in syms}


# ------------------------------------------- auto-promotion (OPS-2409 Δ) --

def variant_by_id(vid: str):
    return next((v for v in SHADOW_VARIANTS if v["id"] == vid), None)


def live_variant_id(ledger: dict) -> str:
    """Effective live selector: ledger override wins, else the v1
    constant. A retired override falls back to v1 (its shadow book is
    frozen — it can't keep steering the live book)."""
    vid = (ledger.get("live_variant") or LIVE_VARIANT_ID)
    if vid != LIVE_VARIANT_ID and _shadow_retired(ledger, vid):
        return LIVE_VARIANT_ID
    return vid


def _promo_rank(item):
    """Risk-adjusted rank for promote-candidates: Sharpe desc (None
    sorts last), cum_gap_pp desc tiebreak."""
    _vid, vr = item
    return (vr.get("sharpe") if vr.get("sharpe") is not None else -1e9,
            vr.get("cum_gap_pp") if vr.get("cum_gap_pp") is not None
            else -1e9)


def apply_promotion_decisions(ledger: dict, promo: dict,
                              today: str) -> list:
    """Apply the pre-registered bar's ACTIONS to the ledger. Runs at
    the TOP of a refresh on completed history so a fired promotion is
    live for THAT refresh's selection.

    - "retire" -> flag ledger['shadow'][id].retired (drops this
      refresh's shadow loop; notification event recorded).
    - "promote-candidate" -> only when AUTO_PROMOTE: the single best
      qualifier by risk-adjusted return becomes ledger['live_variant'].
      VI_AUTO_PROMOTE=0 -> recommend-only, nothing switches.
    - variants in ledger['auto_suppress'] (manually reverted via
      `selector v1`) never auto-promote again.
    Returns the list of event dicts for notification/reporting.
    """
    events = []
    suppressed = set(ledger.get("auto_suppress") or [])
    candidates = []
    for vid, vr in (promo.get("variants") or {}).items():
        if vr.get("retired"):
            continue
        rec = vr.get("recommendation")
        if rec == "retire":
            sh = ledger.setdefault("shadow", {}).setdefault(vid, {})
            sh["retired"] = today
            sh["retired_reason"] = (
                f"promotion review {today}: cum gap "
                f"{vr.get('cum_gap_pp')}pp "
                f"(retire bar <-{PROMO_RETIRE_GAP_PP}pp) after "
                f"{vr.get('tracked_refreshes')} tracked refreshes")
            ev = {"type": "retire", "variant": vid, "date": today,
                  "cum_gap_pp": vr.get("cum_gap_pp"),
                  "tracked_refreshes": vr.get("tracked_refreshes")}
            if ledger.get("live_variant") == vid:
                # the live selector just retired -> fall back to v1
                ledger.pop("live_variant", None)
                ev["reverted_live"] = True
            events.append(ev)
            print(f"shadow {vid}: RETIRED — drops from this refresh "
                  f"(cum gap {vr.get('cum_gap_pp')}pp)", flush=True)
        elif rec == "promote-candidate" and vid not in suppressed:
            candidates.append((vid, vr))
    if candidates and AUTO_PROMOTE:
        candidates.sort(key=_promo_rank, reverse=True)
        vid, vr = candidates[0]
        if ledger.get("live_variant") != vid:
            prev = ledger.get("live_variant") or LIVE_VARIANT_ID
            ledger["live_variant"] = vid
            ledger["live_variant_origin"] = f"auto-promote {today}"
            ledger.setdefault("promotion_log", []).append({
                "at": _now(), "type": "promote", "variant": vid,
                "previous": prev, "cum_gap_pp": vr.get("cum_gap_pp"),
                "sharpe": vr.get("sharpe"),
                "live_sharpe": vr.get("live_sharpe"),
                "quarter_wins": vr.get("quarter_wins"),
                "window_quarters": vr.get("window_quarters"),
                "tracked_refreshes": vr.get("tracked_refreshes"),
                "n_qualifiers": len(candidates)})
            events.append({
                "type": "promote", "variant": vid, "date": today,
                "previous": prev,
                "cum_gap_pp": vr.get("cum_gap_pp"),
                "sharpe": vr.get("sharpe"),
                "live_sharpe": vr.get("live_sharpe"),
                "quarter_wins": vr.get("quarter_wins"),
                "window_quarters": vr.get("window_quarters"),
                "tracked_refreshes": vr.get("tracked_refreshes"),
                "n_qualifiers": len(candidates)})
            print(f"AUTO-PROMOTE: {vid} is the live selector for "
                  f"{today} (was {prev}; {len(candidates)} "
                  f"qualifier(s), top by Sharpe/gap)", flush=True)
        else:
            print(f"{vid} still top promote-candidate and already "
                  "live — no switch", flush=True)
    elif candidates:
        print(f"{len(candidates)} promote-candidate(s) but "
              "VI_AUTO_PROMOTE=0 — recommend-only, no switch",
              flush=True)
    return events


ROLLBACK_CMD = "python3 scripts/vi-paper.py selector v1"


def _event_line(ev: dict) -> str:
    vid = ev["variant"]
    if ev["type"] == "promote":
        w = (f"{ev.get('quarter_wins')}/{ev.get('window_quarters')}"
             if ev.get("quarter_wins") is not None else "—")
        sh = ("—" if ev.get("sharpe") is None
              else f"{ev['sharpe']:+.2f}")
        lsh = ("—" if ev.get("live_sharpe") is None
               else f"{ev['live_sharpe']:+.2f}")
        n = ev.get("n_qualifiers") or 1
        return (
            f"PROMOTED {vid} -> live selector effective {ev['date']} "
            f"(was {ev.get('previous') or LIVE_VARIANT_ID}; "
            f"{n} qualifier(s), top by risk-adjusted return). "
            f"vs live: cum gap {_fmt_pp(ev.get('cum_gap_pp'))} over "
            f"{ev.get('tracked_refreshes')} tracked refreshes, "
            f"Sharpe {sh} vs {lsh}, ahead {w} recent quarters. "
            f"Rollback: {ROLLBACK_CMD}")
    line = (f"RETIRED {vid} on {ev['date']} — cum gap "
            f"{_fmt_pp(ev.get('cum_gap_pp'))} vs live after "
            f"{ev.get('tracked_refreshes')} tracked refreshes; "
            "dropped from shadow tracking, evidence frozen in the "
            "ledger. All variants keep mark-only books; reactivate "
            "by clearing ledger['shadow'][id].retired.")
    if ev.get("reverted_live"):
        line += (f" NOTE: {vid} was the live selector — reverted to "
                 f"{LIVE_VARIANT_ID} automatically.")
    return line


def promo_event_text(events: list, today: str,
                     prefix: str = "") -> str:
    """Plain-language notification body shared by Telegram + card
    comms."""
    head = (f"[vi-paper] shadow-book promotion event(s) {today}"
            + (f" {prefix}" if prefix else ""))
    return "\n".join([head] + [_event_line(ev) for ev in events]
                     + [f"Kill-switch: VI_AUTO_PROMOTE=0 -> "
                        f"recommend-only. Rollback: {ROLLBACK_CMD}"])


def promotion_event_section(events: list) -> list:
    """Markdown '## Promotion event' lines for the refresh .md."""
    if not events:
        return []
    lines = ["", "## Promotion event", ""]
    for ev in events:
        lines.append(f"- {_event_line(ev)}")
    lines.append("")
    return lines


def _tg_notify(text: str) -> dict:
    """Telegram via tg_send.py: gold-bot direct API, else the ssh
    idc03 relay fallback (works from any tailnet host)."""
    try:
        tg = _load("tg_send", ROOT / "experiments" /
                   "gold-thb-usd-causality" / "live" / "tg_send.py")
        resp = tg.send_gold_bot(text)
        if resp is None:
            resp = tg.send_relay(TG_RELAY_PORT, text,
                                 thread_id=TG_RELAY_THREAD,
                                 project_id=TG_RELAY_PROJECT)
        return {"ok": bool(resp and resp.get("ok")),
                "via": ("goldbot" if tg.gold_bot_creds()
                        else "relay"),
                "detail": resp}
    except Exception as e:  # noqa: BLE001 — notify must never crash refresh
        return {"ok": False, "via": "error", "detail": str(e)}


def _card_notify(text: str) -> dict:
    """POST /comment to board-api for each parent card. Returns
    {card: ok} — best-effort, never raises."""
    import urllib.request
    out = {}
    for cid in PROMO_NOTIFY_CARDS:
        ok = False
        err = None
        for base in BOARD_API_URLS:
            try:
                req = urllib.request.Request(
                    base.rstrip("/") + "/comment",
                    data=json.dumps(
                        {"id": cid, "from": "chaba",
                         "text": text[:3500]}).encode(),
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    ok = 200 <= r.status < 300
                    if ok:
                        break
            except Exception as e:  # noqa: BLE001
                err = str(e)
        out[cid] = {"ok": ok, "error": None if ok else err}
    return out


def notify_promotion_events(events: list, today: str,
                            dry_run: bool = False) -> dict:
    """Fan a promotion/retirement event out to all three channels:
    Telegram, OPS-2409 + DEV-2230 card comms. The report channel is
    the 'Promotion event' .md section (rendered by write_report —
    callers put events in period['promotion_events']). Returns a
    per-channel result dict; never raises."""
    if not events:
        return {}
    prefix = "[DRY-RUN] " if dry_run else ""
    text = promo_event_text(events, today, prefix=prefix)
    res = {"telegram": _tg_notify(text),
           "cards": _card_notify(text)}
    res["ok"] = (res["telegram"].get("ok")
                 and all(c.get("ok") for c in res["cards"].values()))
    return res


def cmd_promo_test() -> int:
    """Forced-criteria dry-run (OPS-2409 delta DONE-WHEN): pushes a
    synthetic promote + retire event pair through the REAL
    notification pipeline — Telegram, OPS-2409/DEV-2230 card comms —
    and renders the 'Promotion event' report section to DATA_DIR
    (gitignored). No ledger writes, no real promotion, no refresh."""
    today = _today()
    events = [
        {"type": "promote", "variant": "v1-top6",
         "previous": LIVE_VARIANT_ID, "date": today,
         "cum_gap_pp": 12.4, "sharpe": 0.81, "live_sharpe": 0.55,
         "quarter_wins": 3, "window_quarters": 4,
         "tracked_refreshes": 4, "n_qualifiers": 1},
        {"type": "retire", "variant": "scorer-v2", "date": today,
         "cum_gap_pp": -18.2, "tracked_refreshes": 4},
    ]
    res = notify_promotion_events(events, today, dry_run=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out = DATA_DIR / f"vi-paper-promo-dryrun-{today}.md"
    out.write_text("# vi-paper promotion-event dry run\n\n"
                   + "\n".join(promotion_event_section(events)) + "\n")
    print("dry-run events:", [e["type"] + ":" + e["variant"]
                              for e in events])
    print("telegram:", res["telegram"])
    print("cards:", res["cards"])
    print("report section ->", out)
    return 0 if res.get("ok") else 1


def cmd_selector(ledger: dict, variant: str | None) -> int:
    """Show or set the live selector override in the ledger.

    `selector`            -> print effective selector + state
    `selector v1`         -> rollback: clear override, suppress
                             auto-re-promotion of the reverted variant
    `selector <vid>`      -> manual pin to a SHADOW_VARIANTS id
    """
    if variant is None:
        eff = live_variant_id(ledger)
        print(f"effective live selector: {eff}"
              + (" (built-in constant)"
                 if eff == LIVE_VARIANT_ID
                 and not ledger.get("live_variant") else ""))
        if ledger.get("live_variant"):
            print(f"  override: {ledger['live_variant']} "
                  f"({ledger.get('live_variant_origin') or 'manual'})")
        sup = ledger.get("auto_suppress") or []
        if sup:
            print(f"  auto-promote suppressed: {', '.join(sup)}")
        log = ledger.get("promotion_log") or []
        for e in log[-5:]:
            print(f"  log {e.get('at')}: {e.get('type')} "
                  f"{e.get('variant')}")
        print(f"  AUTO_PROMOTE={'on' if AUTO_PROMOTE else 'OFF'} "
              f"(VI_AUTO_PROMOTE env)")
        return 0
    vid = variant.strip()
    valid = {LIVE_VARIANT_ID} | {v["id"] for v in SHADOW_VARIANTS}
    if vid not in valid:
        print(f"unknown selector '{vid}' — valid: "
              + ", ".join(sorted(valid)), file=sys.stderr)
        return 2
    prev_override = ledger.get("live_variant")
    if vid == LIVE_VARIANT_ID:
        if prev_override:
            sup = set(ledger.get("auto_suppress") or [])
            sup.add(prev_override)
            ledger["auto_suppress"] = sorted(sup)
            print(f"suppressed auto-promotion of {prev_override} "
                  "(manual revert — clear auto_suppress to re-arm)")
        ledger.pop("live_variant", None)
        ledger.pop("live_variant_origin", None)
    else:
        ledger["live_variant"] = vid
        ledger["live_variant_origin"] = "manual selector cmd"
        sup = ledger.get("auto_suppress") or []
        if vid in sup:
            sup.remove(vid)
            ledger["auto_suppress"] = sup
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, indent=1, default=str))
    print(f"live selector -> {vid} (effective next refresh); "
          f"ledger={LEDGER_PATH}")
    return 0


# ------------------------------------------------------------------ rebalance --

def rebalance(ledger: dict, selected: list[dict], nav_pre: float,
              bars_map: dict, cost_rate: float = COST_RT) -> dict:
    """Trade the paper book to equal-weight `selected`. Mutates ledger
    positions/cash. cost_rate=0 gives the mark-only shadow books.
    Returns trade stats."""
    positions = ledger["positions"]
    marks = mark_positions(positions, bars_map)
    n = len(selected)
    target = nav_pre / n if n else 0.0
    sel_syms = {s["sym"] for s in selected}
    sells = buys = 0.0
    trades = []

    for sym in sorted(set(positions) | sel_syms):
        cur = marks.get(sym, {}).get("value", 0.0)
        tgt = target if sym in sel_syms else 0.0
        diff = tgt - cur
        if abs(diff) < 1.0:                      # <1 THB: ignore dust
            continue
        if diff < 0 and cur > 0:
            f = min(1.0, -diff / cur)
            pos = positions.get(sym)
            if pos:
                for lot in pos["lots"]:
                    lot["thb"] *= (1.0 - f)
            sells += -diff
            trades.append({"sym": sym, "side": "sell",
                           "thb": round(-diff, 2)})
        elif diff > 0:
            times, _ = _bars_arrays(bars_map.get(sym))
            entry_d = (bar_date_on_or_before(times, _today())
                       if times else _today())
            positions.setdefault(sym, {"lots": []})["lots"].append(
                {"d": entry_d, "thb": round(diff, 2)})
            buys += diff
            trades.append({"sym": sym, "side": "buy",
                           "thb": round(diff, 2), "d": entry_d})

    # drop emptied positions
    for sym in [s for s, p in positions.items()
                if not any(l["thb"] > 0.01 for l in p.get("lots", []))]:
        del positions[sym]

    # one-side traded notional = larger of buys/sells (self-financing
    # trades have sells~buys; initial deployment has buys only)
    turnover = max(sells, buys)
    cost = cost_rate * turnover
    ledger["cash"] = round(ledger["cash"] + sells - buys - cost, 2)
    return {"target_weight": (1.0 / n if n else None),
            "sells": sells, "buys": buys,
            "turnover": turnover, "cost": cost, "trades": trades}


def run_shadow_books(ledger: dict, rows: list[dict], bars_map: dict,
                     nav0: float, bench_ret: float | None,
                     today: str, live_selected: list[dict]) -> dict:
    """Mark-only parallel books for SHADOW_VARIANTS (card
    vi-paper-shadow-book-run-rule-variants-i-b1cbb8). Each variant runs
    the SAME selection rule under its scorer (+ optional sector cap)
    and rebalances at zero cost against the same bars — NAV evidence
    only, never traded, no cash drag beyond the self-financing float.
    State persists in ledger['shadow'][name] = {cash, positions(lots),
    nav_post, nav_date} so every refresh accumulates a comparable
    live track record per variant."""
    out = {}
    ledger.setdefault("shadow", {})
    live_syms = {s["sym"] for s in live_selected}
    for var in SHADOW_VARIANTS:
        name = var["name"]
        st = ledger["shadow"].setdefault(name, {
            "cash": nav0, "positions": {}, "nav_post": None,
            "nav_date": None})
        smarks = mark_positions(st.get("positions") or {}, bars_map)
        nav_pre = st.get("cash", nav0) + sum(
            m["value"] for m in smarks.values())
        nav_prev = st.get("nav_post")
        rule, ssel, snotes, sdropped = select_portfolio(
            rows, bars_map, scorer=var["scorer"],
            sector_cap=var.get("sector_cap"))
        s_syms = {s["sym"] for s in ssel}
        w = (1.0 / len(ssel)) if ssel else None
        entry = {
            "scorer": var["scorer"],
            "sector_cap": var.get("sector_cap"),
            "rule": rule, "notes": snotes,
            "n_selected": len(ssel), "weight": w,
            "nav_pre": round(nav_pre, 2),
            "selected": [{"sym": s["sym"], "score": s["score"],
                          "gate": s.get("gate"),
                          "sector": s.get("sector")} for s in ssel],
            "dropped_by_cap": [{"sym": s["sym"],
                                "sector": s.get("sector")}
                               for s in sdropped],
            "vs_live": {"added": sorted(s_syms - live_syms),
                        "removed": sorted(live_syms - s_syms)},
        }
        if len(ssel) < 3:
            entry["note"] = (f"only {len(ssel)} tradable names — "
                             "book left unchanged")
            out[name] = entry
            continue
        str_ = rebalance(st, ssel, nav_pre, bars_map, cost_rate=0.0)
        spost = mark_positions(st["positions"], bars_map)
        nav_post_s = st["cash"] + sum(m["value"] for m in spost.values())
        st["nav_post"] = round(nav_post_s, 2)
        st["nav_date"] = today
        sret = (nav_post_s / nav_prev - 1.0
                if nav_prev else None)
        entry.update({
            "nav_post": round(nav_post_s, 2),
            "ret": sret,
            "excess_vs_bench": (sret - bench_ret
                                if sret is not None
                                and bench_ret is not None else None),
            "cum_ret": (nav_post_s / nav0 - 1.0) if nav0 else None,
            "turnover": round(str_["turnover"], 2),
        })
        out[name] = entry
    return out


def spearman_prev(ledger: dict, bars_map: dict,
                  today: str) -> dict | None:
    """Live score-vs-forward Spearman: previous refresh's scores vs
    realized total return since then."""
    scores = ledger.get("scores") or {}
    prev_dates = sorted(d for d in scores if d < today)
    if not prev_dates:
        return None
    pd_ = prev_dates[-1]
    prev = scores[pd_]
    xs, ys = [], []
    for sym, sc in prev.items():
        r = total_return_since(bars_map.get(sym), pd_)
        if r is not None and isinstance(sc, (int, float)):
            xs.append(sc)
            ys.append(r)
    if len(xs) < MIN_SPEARMAN_N:
        return {"rho": None, "n": len(xs), "from": pd_, "to": today,
                "note": f"insufficient names (<{MIN_SPEARMAN_N})"}
    rho = _spearman(xs, ys)
    return {"rho": rho, "n": len(xs), "from": pd_, "to": today}


_spearman_fn = None


def _spearman(xs, ys):
    global _spearman_fn
    if _spearman_fn is None:
        _spearman_fn = _load("vi_backtest_stats",
                             ROOT / "scripts" / "vi-backtest.py")._spearman
    return _spearman_fn(xs, ys)


# ---------------------------------------------------------------- report --

CAVEATS = [
    "Survivorship-biased universe: today's liquid SET names only; "
    "delisted losers are absent -> returns/edge overstated.",
    "Backtest forward windows overlapped; effective independent obs "
    "~3-4y. Paper track record is the clean test.",
    "~5y fundamentals depth; names with thin history score low.",
    "Score semantics: the backtest validated RANK-based scores; this "
    "tracker selects on vi-score.py's absolute Phase-0 score+gate — "
    "the absolute gate is for selection only, the ranking carries "
    "the (weaker) signal.",
    "Edge carried by valuation/balance-sheet/dividends, NOT the "
    "quality pillars; 2025 cohort decayed to rho~+0.06.",
    "US sleeve excluded (no edge). Layer-2 VI/SMA/ADX trigger "
    "excluded (inconclusive-negative).",
    "Benchmark is gross of costs; portfolio is net of 0.4% RT.",
]


def _pct(x, nd=2):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _f(x, nd=2):
    return "—" if x is None else f"{x:,.{nd}f}"


def _fmt_pp(x, nd=1):
    """Format a value already in percentage points (e.g. cum_gap_pp)."""
    return "—" if x is None else f"{x:+.{nd}f}pp"


# ------------------------------------------------------------- narrative --
# One-page plain-English layer on top of the tables (card
# vi-paper-refresh-add-one-page-narrative-eb69aa). Built entirely from
# data already in memory at refresh time + the latest vi-flags-*.json
# pair for flag fired/cleared deltas. vi-flags has no scheduled job —
# the narrative names the flags report it read so staleness is visible.

def _prev_refresh_date(ledger: dict, today: str):
    dates = sorted(d for d in (ledger.get("scores") or {}) if d < today)
    return dates[-1] if dates else None


def _latest_flags_reports(report_dir: Path):
    files = sorted(report_dir.glob("vi-flags-*.json"))
    if not files:
        return None, None
    return files[-1], (files[-2] if len(files) > 1 else None)


def _load_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _flag_set(flags_payload, sym: str) -> set:
    if not flags_payload:
        return set()
    n = (flags_payload.get("names") or {}).get(sym) or {}
    return {k for k, f in (n.get("flags") or {}).items()
            if isinstance(f, dict) and f.get("flag")}


def _next_quarter_end(today: str):
    d = datetime.strptime(today, "%Y-%m-%d")
    for mm, dd in ((3, 31), (6, 30), (9, 30), (12, 31)):
        try:
            qe = datetime(d.year, mm, dd)
        except ValueError:
            continue
        if qe >= d:
            return qe
    return datetime(d.year + 1, 3, 31)


def _last_div(bars_map: dict, sym: str):
    divs = sorted((bars_map.get(sym) or {}).get("divs") or [])
    if not divs:
        return None
    t, amt = divs[-1]
    return (datetime.fromtimestamp(t, tz=timezone.utc)
            .strftime("%Y-%m-%d"), amt)


def build_narrative(period: dict, ledger: dict, rows: list,
                    bars_map: dict, report_dir: Path, today: str) -> list:
    p = period
    lines = ["", "## Narrative — the quarter in plain words", ""]
    scores_now = {r["sym"]: r["score"] for r in rows}
    prev_d = _prev_refresh_date(ledger, today)
    prev_scores = ((ledger.get("scores") or {}).get(prev_d)
                   if prev_d else None) or {}
    holdings = p.get("positions") or {}

    # ---- what moved ----
    if p.get("port_ret") is None:
        lines.append(
            "Baseline refresh — the book starts equal-weight across the "
            "gate-selected names at ~1M THB NAV. No period comparison "
            "yet; the first real read comes at the next refresh.")
    else:
        lines.append(
            f"Portfolio {_pct(p.get('port_ret'))} vs the equal-weight "
            f"TH universe {_pct(p.get('bench_ret'))} this period "
            f"({_pct(p.get('excess'))} excess); since inception "
            f"{_pct(p.get('cum_ret'))} vs "
            f"{_pct(p.get('cum_bench_ret'))}.")
    if holdings and prev_d is None:
        lines += ["",
                  "Per-holding period returns and score deltas start "
                  "next refresh — there is no earlier refresh to "
                  "compare against yet."]
    elif holdings:
        hrows = []
        for sym, m in holdings.items():
            r = (total_return_since(bars_map.get(sym), prev_d)
                 if prev_d else None)
            contrib = (m.get("value") or 0.0) * r if r is not None else None
            sd = (scores_now[sym] - prev_scores[sym]
                  if sym in scores_now and sym in prev_scores else None)
            hrows.append((sym, r, contrib, sd))
        hrows.sort(key=lambda x: (x[2] is None, -(x[2] or 0.0)))
        lines += [
            "",
            "| Holding | Period ret | ~THB moved | Score Δ |",
            "|---|---|---|---|",
        ]
        for sym, r, contrib, sd in hrows:
            lines.append(
                f"| {sym} | {_pct(r)} | "
                f"{'—' if contrib is None else f'{contrib:+,.0f}'} | "
                f"{'—' if sd is None else f'{sd:+.0f}'} |")
        done = [h for h in hrows if h[2] is not None]
        if done:
            top, bot = done[0], done[-1]
            lines.append(
                f"Biggest contributor: **{top[0]}** "
                f"({_pct(top[1])}); biggest laggard: **{bot[0]}** "
                f"({_pct(bot[1])}).")

    # ---- thesis check ----
    flags_cur_path, flags_prev_path = _latest_flags_reports(report_dir)
    flags_cur = _load_json(flags_cur_path) if flags_cur_path else None
    flags_prev = (_load_json(flags_prev_path)
                  if flags_prev_path else None)
    lines += ["", "### Thesis check — score + forensic flags", ""]
    if flags_cur_path is None:
        lines.append(
            "- No vi-flags report found — run `scripts/vi-flags.py` to "
            "arm the flag-diff half of this check.")
    else:
        fdate = (flags_cur.get("date")
                 or flags_cur_path.stem.removeprefix("vi-flags-"))
        stale = "" if fdate == today else (
            f" (report dated {fdate} — vi-flags has no schedule; rerun "
            "`scripts/vi-flags.py` for fresh flags)")
        lines.append(f"Flags per `vi-flags-{fdate}.json`{stale}:")
        for sym in sorted(holdings):
            fired = cleared = set()
            if flags_prev is not None:
                fired = (_flag_set(flags_cur, sym)
                         - _flag_set(flags_prev, sym))
                cleared = (_flag_set(flags_prev, sym)
                           - _flag_set(flags_cur, sym))
            cur = _flag_set(flags_cur, sym)
            sd = (scores_now[sym] - prev_scores[sym]
                  if sym in scores_now and sym in prev_scores else None)
            bits = []
            if sd is not None:
                bits.append(f"score {prev_scores[sym]:.0f}→"
                            f"{scores_now[sym]:.0f} ({sd:+.0f})")
            if fired:
                bits.append("flags FIRED: " + ", ".join(sorted(fired)))
            if cleared:
                bits.append("flags cleared: " + ", ".join(sorted(cleared)))
            persist = cur - fired
            if persist:
                bits.append("active flags: "
                            + ", ".join(sorted(persist)))
            if not cur:
                bits.append("no active flags"
                            + ("" if flags_prev is not None
                               else " (first flags baseline)"))
            if fired:
                verdict = "thesis WEAKENED"
            elif cleared or (sd is not None and sd >= 3):
                verdict = "thesis strengthened"
            elif sd is not None and sd <= -3:
                verdict = "thesis weakened (score)"
            else:
                verdict = "broadly intact"
            lines.append(f"- **{sym}** — {'; '.join(bits) or 'no data'}"
                         f" -> {verdict}.")

    # ---- shadow vs live (OPS-2304: one-line comparative read) ----
    sh = p.get("shadow") or {}
    if sh:
        lines += ["", "### Shadow books vs live (mark-only)", ""]
        for vid, sv in sh.items():
            vl = sv.get("vs_live") or {}
            if vl.get("same"):
                diff = "same picks as live"
            else:
                diff = ("differs — only-shadow "
                        + ", ".join(vl.get("only_shadow") or ["none"])
                        + "; only-live "
                        + ", ".join(vl.get("only_live") or ["none"]))
            lines.append(
                f"- **{vid}**: period {_pct(sv.get('period_ret'))} vs "
                f"live {_pct(p.get('port_ret'))}; cum "
                f"{_pct(sv.get('cum_ret'))}; {diff}.")

    # ---- promotion review (OPS-2409: the scheduled decision point) --
    promo = p.get("promotion_review") or {}
    pvars = promo.get("variants") or {}
    if pvars:
        c = promo.get("criteria") or {}
        lines += ["", "### Shadow promotion review", ""]
        lines.append(
            f"Pre-registered bar (card "
            f"vi-paper-shadow-book-promotion-review-pr-fab7ac): "
            f">={c.get('min_refreshes')} tracked refreshes AND total "
            f"return ahead of live AND Sharpe not worse AND ahead in "
            f">={c.get('min_quarter_wins')} of the last "
            f"{c.get('window_quarters')} quarters -> "
            "promote-candidate; >"
            f"{c.get('retire_gap_pp')}pp behind live at >="
            f"{c.get('min_refreshes')} refreshes -> retire (drops "
            "from the next refresh). AUTO-PROMOTE is ON: the best "
            "qualifier (highest Sharpe) becomes the live selector for "
            "that refresh — no human gate; VI_AUTO_PROMOTE=0 -> "
            "recommend-only, rollback `vi-paper.py selector v1`. With "
            f"{len(pvars)} variants racing, winner's curse is real: "
            "the consistency requirement is the guard — treat any "
            "promote-candidate as a candidate, not a conclusion.")
        for vid, vr in pvars.items():
            if vr.get("retired"):
                lines.append(
                    f"- **{vid}**: RETIRED "
                    f"{vr.get('retired_at') or ''} — final cum gap "
                    f"{_fmt_pp(vr.get('cum_gap_pp'))} vs live; "
                    "evidence frozen in ledger periods.")
                continue
            gap = _fmt_pp(vr.get("cum_gap_pp"))
            w = (f"{vr.get('quarter_wins')}/"
                 f"{vr.get('window_quarters')}")
            sharpe = ("—" if vr.get("sharpe") is None
                      else f"{vr['sharpe']:+.2f}")
            lsharpe = ("—" if vr.get("live_sharpe") is None
                       else f"{vr['live_sharpe']:+.2f}")
            lines.append(
                f"- **{vid}**: {vr.get('tracked_refreshes')} refreshes "
                f"tracked ({vr.get('comparison_quarters')} comparison "
                f"quarters), {w} recent quarters ahead, cum gap vs "
                f"live {gap}, Sharpe {sharpe} vs live {lsharpe} -> "
                f"**{vr.get('recommendation')}**.")
        for ev in p.get("promotion_events") or []:
            lines.append(f"- **EVENT:** {_event_line(ev)}")

    # ---- what to watch ----
    lines += ["", "### What to watch next quarter", ""]
    qe = _next_quarter_end(today)
    due = qe + timedelta(days=45)
    lines.append(
        f"- Results season: quarter ending {qe:%b %-d, %Y} reports due "
        f"~{due:%b %-d, %Y} — the first hard test of each thesis "
        "(watch revenue/NI growth vs the score's expectations).")
    div_notes = []
    for sym in sorted(holdings):
        ev = _last_div(bars_map, sym)
        if ev:
            div_notes.append(f"{sym} last div {ev[0]} ฿{ev[1]:.2f}/sh")
    if div_notes:
        lines.append("- Dividend tape: " + "; ".join(div_notes) +
                     " — watch SET announcements for the next "
                     "declaration (and `div_coverage` flags).")
    lines.append(
        "- Macro: BOT MPC decisions and the US Fed path are the "
        "rate-sensitive swing factors for the bank/retail-heavy book; "
        "watch weekly SET foreign-flow data.")

    # ---- kill status ----
    lines += ["", "### Kill-criteria status", ""]
    lines.append(
        f"**{p.get('kill')}** — trail_streak "
        f"{p.get('trail_streak')}/2, spearman_streak "
        f"{p.get('spearman_streak')}/2. Kill triggers at 2 "
        "consecutive misses on either leg (rules below).")
    return lines


def write_report(path_md: Path, path_json: Path, payload: dict,
                 narrative: list | None = None) -> None:
    p = payload["period"]
    lines = [
        f"# VI paper-trade refresh — {payload['date']}",
        "",
        f"Rule fired: **{p['rule']}**"
        + (f" — {'; '.join(p['notes'])}" if p.get("notes") else ""),
        "",
        f"- Portfolio NAV {_f(p.get('nav_post'))} THB "
        f"(cash {_f(payload['cash'])}) vs benchmark "
        f"{_f(p.get('bench_nav'))} THB",
        f"- Period return: portfolio {_pct(p.get('port_ret'))} vs "
        f"benchmark {_pct(p.get('bench_ret'))} -> excess "
        f"{_pct(p.get('excess'))}",
        f"- Cumulative: portfolio {_pct(p.get('cum_ret'))} vs "
        f"benchmark {_pct(p.get('cum_bench_ret'))} "
        f"(since {_f(payload.get('nav0'))} THB)",
        f"- Turnover {_pct(p.get('turnover_frac'), 1)} of NAV, "
        f"cost {_f(p.get('cost'))} THB",
        f"- Kill state: trail_streak={p.get('trail_streak')} "
        f"spearman_streak={p.get('spearman_streak')} "
        f"-> **{p.get('kill')}**",
    ]
    sp = p.get("spearman_prev") or {}
    lines.append(
        f"- Live score-vs-forward Spearman (prev cohort "
        f"{sp.get('from','—')}..{payload['date']}): "
        f"{_f(sp.get('rho'), 3)} over n={sp.get('n','—')}"
        + (f" ({sp['note']})" if sp.get("note") else ""))
    if narrative:
        lines += narrative
    lines += [
        "",
        "## Selected names (equal weight)",
        "",
        "| Sym | Score | Gate | Price | IV | P/IV | Weight | Value | "
        "Ret since entry |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    w = p.get("weight") or 0.0
    for s in p.get("selected_detail") or []:
        lines.append(
            f"| {s['sym']} | {s['score']:.0f} | "
            f"{'PASS' if s['gate'] else '—'} | {_f(s.get('price'))} | "
            f"{_f(s.get('iv'))} | {_f(s.get('p_iv'), 2)} | "
            f"{_pct(w)} | {_f(s.get('value'))} | "
            f"{_pct(s.get('ret'))} |")
    shadow = p.get("shadow") or {}
    if shadow:
        lines += [
            "",
            "## Shadow books — rule variants (mark-only)",
            "",
            "Each variant accumulates a hypothetical equal-weight NAV "
            "in the ledger (`ledger.shadow`) — no cash, no costs. "
            "Pure selection evidence: a variant beating live for "
            "3-4 refreshes is an evidence-based promotion candidate.",
            "",
        ]
        for vid, sv in shadow.items():
            vl = sv.get("vs_live") or {}
            if vl.get("same"):
                diff = "identical picks to live"
            else:
                diff = ("only-shadow: "
                        + (", ".join(vl.get("only_shadow") or ["—"]))
                        + "; only-live: "
                        + (", ".join(vl.get("only_live") or ["—"])))
            wtxt = ("—" if sv.get("weight") is None
                    else f"{sv['weight'] * 100:.1f}%")
            n_pick = sv.get("n", 0)
            sec = sv.get("sector_dist") or {}
            sec_txt = (", ".join(f"{k} ({v})" for k, v in sec.items())
                       if sec else "—")
            lines += [
                f"### {vid} — {sv.get('desc', '')}",
                "",
                f"- rule: **{sv.get('rule')}**"
                + (("; " + "; ".join(sv["notes"]))
                   if sv.get("notes") else ""),
                f"- picks (n={n_pick}, equal weight {wtxt}): "
                + (", ".join(sv.get("names") or ["—"])),
                f"- sector mix: {sec_txt}",
                f"- shadow NAV {_f(sv.get('nav'))} THB — period "
                f"{_pct(sv.get('period_ret'))} vs live "
                f"{_pct(p.get('port_ret'))}; cumulative "
                f"{_pct(sv.get('cum_ret'))}",
                f"- selection diff vs live: {diff}",
                "",
            ]
    promo = p.get("promotion_review") or {}
    pvars = promo.get("variants") or {}
    if pvars:
        c = promo.get("criteria") or {}
        lines += [
            "",
            "## Shadow promotion review (pre-registered criteria)",
            "",
            f"Bar (OPS-2409, fixed before outcomes accumulate): "
            f">={c.get('min_refreshes')} tracked refreshes AND cum "
            f"return ahead of live AND Sharpe not worse AND ahead in "
            f">={c.get('min_quarter_wins')} of the last "
            f"{c.get('window_quarters')} quarters -> promote-"
            f"candidate; >{c.get('retire_gap_pp')}pp behind live at "
            f">={c.get('min_refreshes')} refreshes -> retire, dropped "
            "from the next refresh. AUTO-PROMOTE is ON: the best "
            "qualifier (highest Sharpe) becomes the live selector for "
            "that refresh — no human gate; VI_AUTO_PROMOTE=0 -> "
            "recommend-only, rollback `vi-paper.py selector v1`. With "
            f"{len(pvars)} variants racing, winner's curse is real; "
            "the consistency requirement is the guard.",
            "",
            "| Variant | Refreshes | Q-wins | Cum gap vs live "
            "(tracked window) | Sharpe v/l | MaxDD v/l | "
            "Recommendation |",
            "|---|---|---|---|---|---|---|",
        ]
        for vid, vr in pvars.items():
            w = (f"{vr.get('quarter_wins')}/"
                 f"{vr.get('window_quarters')}")
            sh = ("—" if vr.get("sharpe") is None
                  else f"{vr['sharpe']:+.2f}")
            lsh = ("—" if vr.get("live_sharpe") is None
                   else f"{vr['live_sharpe']:+.2f}")
            mdd = ("—" if vr.get("maxdd") is None
                   else _pct(vr["maxdd"]))
            lmdd = ("—" if vr.get("live_maxdd") is None
                    else _pct(vr["live_maxdd"]))
            rec = vr.get("recommendation")
            if vr.get("retired"):
                rec = f"{rec} (since {vr.get('retired_at')})"
            lines.append(
                f"| {vid} | {vr.get('tracked_refreshes')} | {w} | "
                f"{_fmt_pp(vr.get('cum_gap_pp'))} | {sh}/{lsh} | "
                f"{mdd}/{lmdd} | {rec} |")
        lines.append("")
    if p.get("promotion_events"):
        lines += promotion_event_md_lines(p["promotion_events"])
    lines += [
        "",
        "## Held positions (all)",
        "",
        "| Sym | Cost | Value | Ret |",
        "|---|---|---|---|",
    ]
    stale_syms = []
    for sym, m in sorted((p.get("positions") or {}).items()):
        if m.get("stale"):
            stale_syms.append(sym)
        tag = " (stale)" if m.get("stale") else ""
        lines.append(f"| {sym}{tag} | {_f(m['cost'])} | {_f(m['value'])} | "
                     f"{_pct(m['ret'])} |")
    if p.get("shadow"):
        lines += [
            "",
            "## Shadow books — rule variants (mark-only, zero cost)",
            "",
            "Each variant re-runs the SAME selection rule (gate -> "
            "top-quintile fallback) under an alternative scorer and/or "
            "selector, then marks a hypothetical equal-weight book at "
            "the same bars — no costs, no real cash. Purpose: "
            "accumulate live comparative evidence every refresh so a "
            "future rule change is an evidence-based promotion after "
            "3-4 refreshes, not a guess. 'Cum - live' is the headline "
            "metric.",
            "",
            "| Variant | Rule | N | NAV | Cum ret | Cum - live | "
            "Period ret | Excess vs bench | Δ vs live picks |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        live_cum = p.get("cum_ret")
        for name, s in (p.get("shadow") or {}).items():
            cum_diff = (s.get("cum_ret") - live_cum
                        if s.get("cum_ret") is not None
                        and live_cum is not None else None)
            cap = (f", cap {s['sector_cap']}/sector"
                   if s.get("sector_cap") else "")
            d = s.get("vs_live") or {}
            delta = []
            if d.get("added"):
                delta.append("+" + ",".join(d["added"]))
            if d.get("removed"):
                delta.append("-" + ",".join(d["removed"]))
            lines.append(
                f"| {name} ({s.get('scorer')}{cap}) | {s.get('rule')} | "
                f"{s.get('n_selected')} | {_f(s.get('nav_post'))} | "
                f"{_pct(s.get('cum_ret'))} | {_pct(cum_diff)} | "
                f"{_pct(s.get('ret'))} | "
                f"{_pct(s.get('excess_vs_bench'))} | "
                f"{' '.join(delta) or 'same'} |")
        lines += ["", "Shadow picks (equal weight per name):"]
        for name, s in (p.get("shadow") or {}).items():
            n = s.get("n_selected") or 0
            wtxt = f"{1.0/n:.0%} each" if n else "—"
            picks = ", ".join(
                f"{x['sym']}({x['score']:.0f})"
                for x in s.get("selected") or [])
            lines.append(f"- **{name}** ({wtxt}): {picks or '—'}")
            for nt in s.get("notes") or []:
                lines.append(f"  - {nt}")
            if s.get("note"):
                lines.append(f"  - {s['note']}")
    if stale_syms:
        lines += ["",
                  "stale = no recent price bars (delisted/halted/data "
                  "gap) - marked at cost, return overstated: "
                  + ", ".join(stale_syms)]
    lines += [
        "",
        "## Kill criteria",
        "",
        "- Two consecutive refreshes where the paper portfolio trails "
        "the equal-weight TH universe -> kill.",
        "- Live score-vs-forward Spearman <= 0 for 2+ refreshes "
        "(2025 decay continuing = edge gone) -> recommend retirement.",
        "",
        "## Caveats (carried from vi-backtest-2026-12-13)",
        "",
    ]
    lines += [f"- {c}" for c in CAVEATS]
    lines += [
        "",
        "Generator: `scripts/vi-paper.py` (stdlib; reuses "
        "vi-score.py scoring + vi-backtest.py bar fetcher). Ledger: "
        "`docs/reports/vi-paper-ledger.json`.",
        "",
    ]
    path_md.parent.mkdir(parents=True, exist_ok=True)
    path_md.write_text("\n".join(lines))
    path_json.write_text(json.dumps(payload, indent=1, default=str))


# ----------------------------------------------------------------- main ---

def main() -> int:
    global WORKERS
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="refresh",
                    choices=["refresh", "status", "selector",
                             "seed-shadow"])
    ap.add_argument("sel_arg", nargs="?",
                    help="selector subcommand arg: v1 or a "
                         "SHADOW_VARIANTS id (omit to show current)")
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true",
                    help="ignore all caches (fundamentals, bars, zip)")
    ap.add_argument("--fund-max-age", type=int,
                    default=FUND_MAX_AGE_DAYS)
    ap.add_argument("--nav", type=float, default=NAV0_DEFAULT,
                    help="initial paper NAV in THB (ledger creation only)")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--out-prefix", default="vi-paper")
    args = ap.parse_args()

    WORKERS = args.workers

    if args.promo_test:
        return cmd_promo_test()

    viscore = _load("vi_score", ROOT / "scripts" / "vi-score.py")
    vietc = _load("vi_backtest", ROOT / "scripts" / "vi-backtest.py")

    today = _today()
    ledger = load_ledger() or new_ledger(args.nav)
    first_run = ledger.get("nav_post") is None

    if args.cmd == "selector":
        return cmd_selector(ledger, args.sel_arg)
    if args.cmd == "status":
        return cmd_status(ledger, vietc, today)
    if args.cmd == "seed-shadow":
        return cmd_seed_shadow(ledger, viscore, vietc, args, today)

    # ---------------- refresh ----------------
    thai = viscore.thai_universe(args.thai, args.refresh)
    if args.limit:
        thai = thai[: args.limit]
    print(f"TH universe: {len(thai)} names", flush=True)

    # scorers the shadow variants need beyond live v1 (computed once
    # per name inside fetch_scores, stored under row['alt'])
    extra_scorers = tuple(sorted(
        {v["scorer"] for v in SHADOW_VARIANTS
         if not _shadow_retired(ledger, v["id"])} - {"v1"}))
    rows = fetch_scores(viscore, thai, args, extra_scorers)
    print(f"scored: {len(rows)}"
          + (f" (+shadow scorers: {', '.join(extra_scorers)})"
             if extra_scorers else ""), flush=True)

    # bars for scored names + anything still held / benchmarked.
    # Always refetched: adjclose is retroactively re-based on new
    # dividends, so stale caches silently corrupt mark-to-market.
    need = {r["sym"] for r in rows}
    need |= set(ledger.get("positions") or {})
    need |= set((ledger.get("bench") or {}).get("names") or [])
    # last refresh's shadow picks still need marks for the period
    # return (retired variants are done tracking — skip their names)
    for vid, sh in (ledger.get("shadow") or {}).items():
        if sh.get("retired"):
            continue
        need |= set(sh.get("names") or [])
    bars_map = fetch_bars_map(vietc, sorted(need), True)
    print(f"bars ok: {sum(1 for s in need if _bars_arrays(bars_map.get(s))[0])}"
          f"/{len(need)}", flush=True)

    # ---- mark-to-market BEFORE today's trades ----
    marks = mark_positions(ledger["positions"], bars_map)
    port_nav_pre = ledger["cash"] + sum(m["value"] for m in marks.values())
    bench_now, bench_n = bench_value(ledger["bench"], bars_map, today)

    period = {
        "date": today,
        "notes": [],
        "spearman_prev": spearman_prev(ledger, bars_map, today),
    }

    if first_run:
        port_ret = bench_ret = excess = None
        port_nav_pre = ledger["cash"]
        bench_now = ledger["nav0"]
        bench_n = 0
        period["notes"].append("baseline refresh — no prior NAV")
    else:
        nav_prev = ledger["nav_post"]
        bench_prev = ledger["bench"]["nav_post"]
        port_ret = port_nav_pre / nav_prev - 1.0 if nav_prev else None
        bench_ret = (bench_now / bench_prev - 1.0
                     if bench_now is not None and bench_prev else None)
        excess = (port_ret - bench_ret
                  if port_ret is not None and bench_ret is not None
                  else None)

    # ---- live selector: auto-promotion decision (pre-selection) ----
    # OPS-2409 delta: the promotion review runs on the ledger as it
    # stood BEFORE this refresh; a fired bar swaps live_selector now so
    # THIS refresh's selection already runs under the promoted rule.
    promo_pre = None if first_run else promotion_review(ledger)
    promo_event = apply_auto_promotion(ledger, promo_pre, today)
    live_spec = live_selector_spec(ledger)
    if promo_event:
        print(f"AUTO-PROMOTE: {promo_event['from_selector']} -> "
              f"{promo_event['variant']} effective {today}",
              flush=True)
    if live_spec["id"] != "v1":
        print(f"live selector: {live_spec['id']} "
              f"({live_spec.get('desc')})", flush=True)

    active_variants = [v for v in SHADOW_VARIANTS
                       if not _shadow_retired(ledger, v["id"])]
    sectors = None
    if (any(v.get("sector_cap") for v in active_variants)
            or live_spec.get("sector_cap")):
        sectors = fetch_sectors(
            viscore, sorted(r["sym"] for r in rows), args.refresh)

    # 'rankvbt' projections need the vi-backtest annual panels — fetch
    # once per refresh (cache-age cadence), shared by live+shadow paths.
    rank_panels = None
    if any(v.get("projection") == "rankvbt"
           for v in [live_spec] + active_variants):
        rank_panels = fetch_rank_panels(
            vietc, sorted(r["sym"] for r in rows), args)
        print(f"rankvbt panels: {len(rank_panels)}/{len(rows)}",
              flush=True)

    # ---- selection + rebalance ----
    rule, selected, sel_notes = live_select(
        live_spec, rows, bars_map, sectors or {}, vietc=vietc,
        today=today, rank_panels=rank_panels)
    period["rule"] = rule
    period["live_variant"] = live_vid
    period["notes"] += sel_notes
    # variant views carry only {sym,score,gate} — fill report fields
    # (price/iv/p_iv) from the scored row so selected_detail stays rich
    rowmap = {r["sym"]: r for r in rows}
    for s in selected:
        r = rowmap.get(s["sym"]) or {}
        for k in ("price", "iv", "mos_ratio_actual"):
            if s.get(k) is None:
                s[k] = r.get(k)

    if len(selected) < 3:
        print(f"ERROR: only {len(selected)} tradable selected names — "
              "aborting refresh, ledger untouched", file=sys.stderr)
        return 2

    tr = rebalance(ledger, selected, port_nav_pre, bars_map)

    # post-trade NAV
    marks_post = mark_positions(ledger["positions"], bars_map)
    nav_post = ledger["cash"] + sum(m["value"] for m in marks_post.values())

    # ---- benchmark reset to today's scored universe ----
    bench_names = sorted(r["sym"] for r in rows
                         if _bars_arrays(bars_map.get(r["sym"]))[0])
    ledger["bench"] = {"nav_post": bench_now if bench_now is not None
                       else ledger["nav0"],
                       "date": today, "names": bench_names}
    ledger["nav_post"] = round(nav_post, 2)
    ledger["nav_date"] = today
    ledger["scores"][today] = {r["sym"]: r["score"] for r in rows}

    # ---- shadow books: what each rule variant WOULD have picked ----
    # Mark-only — updates ledger['shadow'][id] and period['shadow'];
    # never touches positions/cash/kill state. (active_variants +
    # sectors were resolved pre-selection for the live selector.)
    live_syms = {s["sym"] for s in selected}
    shadow_out = {}
    for v in SHADOW_VARIANTS:
        if _shadow_retired(ledger, v["id"]):
            print(f"shadow {v['id']}: retired "
                  f"{ledger['shadow'][v['id']].get('retired')} — "
                  "skipped (dropped from refresh output)", flush=True)
            continue
        s_rule, s_sel, s_notes = shadow_select(
            v, rows, bars_map, sectors or {}, vietc=vietc, today=today,
            rank_panels=rank_panels)
        s_syms = [r["sym"] for r in s_sel]
        mk = update_shadow(ledger, v["id"], s_syms, bars_map, today)
        only_sh = sorted(set(s_syms) - live_syms)
        only_lv = sorted(live_syms - set(s_syms))
        shadow_out[v["id"]] = {
            "desc": v["desc"], "scorer": v["scorer"],
            "sector_cap": v.get("sector_cap"),
            "projection": v.get("projection"),
            "pct_gate": v.get("pct_gate"),
            "top_n": v.get("top_n"), "rule": s_rule,
            "notes": s_notes, "n": len(s_syms),
            "names": s_syms,
            "weight": (1.0 / len(s_syms)) if s_syms else None,
            "sector_dist": _sector_dist(s_syms,
                                        vsectors or merged_sectors),
            "nav": mk["nav"], "period_ret": mk["period_ret"],
            "cum_ret": mk["cum_ret"],
            "vs_live": {"same": not only_sh and not only_lv,
                        "only_shadow": only_sh, "only_live": only_lv},
        }
        print(f"shadow {v['id']}: rule={s_rule} n={len(s_syms)} "
              f"nav={mk['nav']:,.0f}", flush=True)
    period["shadow"] = shadow_out

    # ---- kill criteria ----
    kill = ledger["kill"]
    if excess is not None:
        kill["trail_streak"] = (kill.get("trail_streak", 0) + 1
                                if excess < 0 else 0)
    sp = period["spearman_prev"] or {}
    rho = sp.get("rho")
    if rho is not None and sp.get("n", 0) >= MIN_SPEARMAN_N:
        kill["spearman_streak"] = (kill.get("spearman_streak", 0) + 1
                                   if rho <= 0 else 0)
    if (kill.get("trail_streak", 0) >= 2
            or kill.get("spearman_streak", 0) >= 2):
        kill["status"] = "kill-recommended"
    elif kill.get("trail_streak", 0) >= 1 or kill.get("spearman_streak", 0) >= 1:
        kill["status"] = "watch"
    else:
        kill["status"] = "alive"

    nav0 = ledger.get("nav0") or NAV0_DEFAULT
    # ---- shadow books: mark-only rule variants, same refresh ----
    period["shadow"] = run_shadow_books(
        ledger, rows, bars_map, nav0, bench_ret, today, selected)
    period.update({
        "nav_pre": round(port_nav_pre, 2),
        "nav_post": round(nav_post, 2),
        "port_ret": port_ret, "bench_ret": bench_ret, "excess": excess,
        "cum_ret": (nav_post / nav0 - 1.0) if nav0 else None,
        "cum_bench_ret": ((ledger["bench"]["nav_post"] / nav0 - 1.0)
                          if nav0 else None),
        "bench_nav": round(ledger["bench"]["nav_post"], 2),
        "turnover": round(tr["turnover"], 2), "turnover_frac":
            (tr["turnover"] / port_nav_pre if port_nav_pre else None),
        "cost": round(tr["cost"], 2),
        "n_selected": len(selected),
        "weight": tr["target_weight"],
        "selected": [{"sym": s["sym"], "score": s["score"],
                      "gate": s["gate"]} for s in selected],
        "selected_detail": [{
            "sym": s["sym"], "score": s["score"], "gate": s["gate"],
            "price": s.get("price"), "iv": s.get("iv"),
            "p_iv": s.get("mos_ratio_actual"),
            "value": round(marks_post.get(s["sym"], {}).get("value", 0.0), 2),
            "ret": marks_post.get(s["sym"], {}).get("ret"),
        } for s in selected],
        "positions": {sym: {"cost": round(m["cost"], 2),
                            "value": round(m["value"], 2),
                            "ret": m["ret"], "stale": m["stale"]}
                      for sym, m in marks_post.items()},
        "trades": tr["trades"],
        "bench_n_names": len(bench_names),
        "bench_marks": bench_n,
        "trail_streak": kill.get("trail_streak", 0),
        "spearman_streak": kill.get("spearman_streak", 0),
        "kill": kill["status"],
        "n_gated": sum(1 for r in rows if r.get("gate")),
        "n_scored": len(rows),
        "n_tradable": len(bench_names),
        "live_selector": live_spec["id"],
    })
    ledger["periods"].append(period)

    # ---- shadow promotion review (OPS-2409 + auto-promote delta) ----
    # Runs AFTER this period is appended so the review sees the
    # current refresh's shadow marks. "retire" is applied
    # mechanically — the variant is flagged here and drops out of the
    # NEXT refresh's shadow loop (never mid-refresh). Promotion was
    # already decided PRE-selection (apply_auto_promotion) so a fired
    # bar took effect in this refresh; promo_event carries it into
    # the notify/report channels.
    promo = promotion_review(ledger)
    period["promotion_review"] = promo
    promo_events = []
    if promo_event:
        promo_events.append(promo_event)
        ledger.setdefault("promotion_events", []).append(
            {**promo_event, "at": today})
    for vid, vr in (promo.get("variants") or {}).items():
        if vr.get("recommendation") == "retire" and not vr.get("retired"):
            sh = ledger.setdefault("shadow", {}).setdefault(vid, {})
            sh["retired"] = today
            sh["retired_reason"] = (
                f"promotion review {today}: cum gap "
                f"{vr.get('cum_gap_pp')}pp "
                f"(retire bar <-{PROMO_RETIRE_GAP_PP}pp) after "
                f"{vr.get('tracked_refreshes')} tracked refreshes")
            print(f"shadow {vid}: RETIRED — drops from next refresh "
                  f"(cum gap {vr.get('cum_gap_pp')}pp)", flush=True)
            ev = {"type": "retire", "variant": vid,
                  "desc": vr.get("desc"), "at": today,
                  "tracked_refreshes": vr.get("tracked_refreshes"),
                  "comparison_quarters": vr.get("comparison_quarters"),
                  "quarter_wins": vr.get("quarter_wins"),
                  "window_quarters": vr.get("window_quarters"),
                  "cum_gap_pp": vr.get("cum_gap_pp"),
                  "sharpe": vr.get("sharpe"),
                  "live_sharpe": vr.get("live_sharpe")}
            promo_events.append(ev)
            ledger.setdefault("promotion_events", []).append(
                {**ev, "at": today})
    if promo_events:
        period["promotion_events"] = promo_events

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, indent=1, default=str))

    payload = {
        "generated_at": _now(), "date": today, "nav0": nav0,
        "cash": ledger["cash"], "period": period,
        "n_scored": len(rows),
        "n_gated": period["n_gated"],
        "kill": kill,
    }
    stem = f"{args.out_prefix}-{today}"
    narrative = build_narrative(period, ledger, rows, bars_map,
                                REPORT_DIR, today)
    write_report(REPORT_DIR / f"{stem}.md",
                 REPORT_DIR / f"{stem}.json", payload, narrative)

    # promotion/retirement events notify on ALL channels (Telegram
    # ChabaGold + card comms OPS-2409/DEV-2230); the report channel is
    # the '## Promotion event' section already written above. Quiet
    # refreshes emit nothing.
    if promo_events:
        results = emit_promotion_events(promo_events, today)
        for res in results:
            print(f"notify {res['channel']}: "
                  f"{'ok' if res.get('ok') else 'FAILED'} "
                  f"({res.get('type')} {res.get('variant')})",
                  file=sys.stderr if not res.get("ok") else sys.stdout,
                  flush=True)

    print(f"\nrule={rule} selected={len(selected)} "
          f"nav={nav_post:,.0f} bench={ledger['bench']['nav_post']:,.0f} "
          f"kill={kill['status']}")
    print(f"wrote {LEDGER_PATH}")
    print(f"wrote {REPORT_DIR / (stem + '.md')}")
    return 0


def cmd_seed_shadow(ledger: dict, viscore, vietc, args,
                    today: str) -> int:
    """`vi-paper.py seed-shadow` — seed mark-only shadow books for
    SHADOW_VARIANTS ids missing from ledger['shadow'] (OPS-2566 seed
    rule, card comms 2026-12-15: a new variant must NOT wait for the
    next quarterly refresh — Dec-13 variants sat unseeded ~2 days and
    would have waited until Feb-15 without a manual seed). Runs the
    same scoring/selection path as refresh but writes ONLY
    ledger['shadow'][id] — no live rebalance, no positions/cash, no
    period entry, no report. First tracked period_ret lands at the
    next real refresh. Run post-merge on the exec checkout, then
    commit the ledger delta."""
    have = ledger.get("shadow") or {}
    missing = [v for v in SHADOW_VARIANTS if v["id"] not in have]
    if not missing:
        print("seed-shadow: every SHADOW_VARIANTS id already tracked "
              "in ledger['shadow'] — nothing to do")
        return 0
    print(f"seed-shadow: {len(missing)} untracked variant(s): "
          + ", ".join(v["id"] for v in missing), flush=True)

    thai = viscore.thai_universe(args.thai, args.refresh)
    if args.limit:
        thai = thai[: args.limit]
    print(f"TH universe: {len(thai)} names", flush=True)

    extra_scorers = tuple(sorted(
        {v["scorer"] for v in missing} - {"v1"}))
    rows = fetch_scores(viscore, thai, args, extra_scorers)
    print(f"scored: {len(rows)}", flush=True)

    # bars only for the scored names — seed picks need the tradable
    # filter; no prior shadow names exist to mark (first observation)
    need = {r["sym"] for r in rows}
    bars_map = fetch_bars_map(vietc, sorted(need), args.refresh)
    print(f"bars ok: {sum(1 for s in need if _bars_arrays(bars_map.get(s))[0])}"
          f"/{len(need)}", flush=True)

    sectors = None
    if any(v.get("sector_cap") for v in missing):
        sectors = fetch_sectors(
            viscore, sorted(r["sym"] for r in rows), args.refresh)

    rank_panels = None
    if any(v.get("projection") == "rankvbt" for v in missing):
        rank_panels = fetch_rank_panels(
            vietc, sorted(r["sym"] for r in rows), args)
        print(f"rankvbt panels: {len(rank_panels)}/{len(rows)}",
              flush=True)

    for v in missing:
        s_rule, s_sel, s_notes = shadow_select(
            v, rows, bars_map, sectors or {}, vietc=vietc, today=today,
            rank_panels=rank_panels)
        s_syms = [r["sym"] for r in s_sel]
        mk = update_shadow(ledger, v["id"], s_syms, bars_map, today)
        print(f"seeded shadow {v['id']}: rule={s_rule} "
              f"n={len(s_syms)} nav={mk['nav']:,.0f} "
              f"names={', '.join(s_syms[:8])}"
              + (" ..." if len(s_syms) > 8 else ""), flush=True)
        for n in s_notes:
            print(f"  note: {n}", flush=True)

    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, indent=1, default=str))
    print(f"wrote {LEDGER_PATH} — {len(missing)} shadow book(s) seeded; "
          "live book untouched (no rebalance, no period)")
    return 0


def cmd_status(ledger: dict, vietc, today: str) -> int:
    need = set(ledger.get("positions") or {})
    need |= set((ledger.get("bench") or {}).get("names") or [])
    for st in (ledger.get("shadow") or {}).values():
        need |= set((st or {}).get("positions") or {})
    bars_map = fetch_bars_map(vietc, sorted(need), True)
    marks = mark_positions(ledger["positions"], bars_map)
    port_now = ledger["cash"] + sum(m["value"] for m in marks.values())
    bench_now, bench_n = bench_value(ledger["bench"], bars_map, today)
    nav_prev = ledger.get("nav_post")
    bench_prev = (ledger.get("bench") or {}).get("nav_post")
    print(f"asof {today} — mark-to-market (no trades)")
    print(f"cash {ledger['cash']:,.0f}  positions {len(marks)}")
    print(f"portfolio now {port_now:,.0f} THB"
          + (f"  ({(port_now/nav_prev-1)*100:+.2f}% since {ledger.get('nav_date')})"
             if nav_prev else ""))
    print(f"benchmark now "
          + (f"{bench_now:,.0f} THB (n={bench_n} names)"
             if bench_now is not None else "n/a (no bench yet)"))
    if nav_prev and bench_now and bench_prev:
        print(f"excess since last refresh: "
              f"{(port_now/nav_prev - bench_now/bench_prev)*100:+.2f}pp")
    for name, st in sorted((ledger.get("shadow") or {}).items()):
        sm = mark_positions(st.get("positions") or {}, bars_map)
        nav = st.get("cash", 0.0) + sum(m["value"] for m in sm.values())
        prev = st.get("nav_post")
        print(f"shadow {name}: {nav:,.0f} THB"
              + (f"  ({(nav/prev-1)*100:+.2f}% since {st.get('nav_date')})"
                 if prev else "  (baseline)"))
    print(f"kill state: {ledger.get('kill')}")
    for vid, sh in sorted((ledger.get("shadow") or {}).items()):
        nav0 = sh.get("nav0") or ledger.get("nav0") or NAV0_DEFAULT
        print(f"shadow {vid}: nav {sh.get('nav', 0):,.0f} THB "
              f"({(sh.get('nav', nav0)/nav0-1)*100:+.2f}% cum, "
              f"asof {sh.get('date','—')}, "
              f"{len(sh.get('names') or [])} names"
              + (" RETIRED" if sh.get("retired") else "") + ")")
    spec = live_selector_spec(ledger)
    print(f"live selector: {spec['id']} ({spec.get('desc', '')})")
    print("auto-promote: "
          + ("ON (VI_AUTO_PROMOTE=0 / AUTO_PROMOTE=False -> "
             "recommend-only)" if auto_promote_enabled()
             else "OFF — recommend-only"))
    promo = promotion_review(ledger)
    pvars = promo.get("variants") or {}
    if pvars:
        print("promotion review:")
        for vid, vr in sorted(pvars.items()):
            print(f"  {vid}: {vr.get('recommendation')} — "
                  f"{vr.get('tracked_refreshes')} refreshes, "
                  f"{vr.get('quarter_wins')}/"
                  f"{vr.get('window_quarters')} qtrs ahead, cum gap "
                  f"{_fmt_pp(vr.get('cum_gap_pp'))} vs live")
    return 0


if __name__ == "__main__":
    sys.exit(main())
