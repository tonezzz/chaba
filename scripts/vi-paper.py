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
alternative scorers/selectors (scorer v2, sector caps) — and tracks a
mark-only hypothetical NAV per variant under ledger['shadow'][id].
No cash, no costs: pure comparative evidence for rule-change
decisions; the live track is never touched by variant logic.
Promotion review (OPS-2409): each refresh also emits a
period['promotion_review'] block scoring every variant against the
pre-registered bar (PROMO_* constants below) — promote-candidate /
keep-racing / retire. Retire is mechanical (drops from the next
refresh). AUTO-PROMOTION (Tony directive 2026-12-14, card
vi-paper-promotion-review-delta-auto-pro-819572): when the bar fires,
the best qualifier by risk-adjusted return becomes the live selector
for THAT refresh automatically — no human gate. Kill-switch:
VI_AUTO_PROMOTE=0 -> recommend-only (pre-delta behaviour). Rollback:
`vi-paper.py selector v1` restores the v1 constant; every variant
keeps running mark-only regardless.

Carried caveats (also printed in every report): survivorship-biased
universe (today's liquid names only), overlapping forward windows in
the backtest, ~5y fundamentals depth, and score semantics = rank-based
in the backtest while the Phase-0 absolute gate is used here for
selection only.

Usage:
    vi-paper.py                  # refresh: score -> select -> rebalance -> report
    vi-paper.py status           # mark-to-market only, no trades, no writes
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
#   sector_cap : max names per sector (None = uncapped); sectors come
#             from a cached Yahoo quoteType fetch (sector is static
#             enough for a ~1y TTL)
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
# ACTION on a fired bar (Tony directive 2026-12-14 — AUTO-PROMOTION,
# hands-off): at the TOP of a refresh the review runs on completed
# history (periods through the last refresh); the best qualifier by
# risk-adjusted return (Sharpe desc, cum_gap_pp tiebreak) becomes the
# live selector for THAT refresh — ledger['live_variant'] overrides
# LIVE_VARIANT_ID. Multiple qualifiers -> top one only. Kill-switch:
# VI_AUTO_PROMOTE=0 (env) or AUTO_PROMOTE=False -> recommend-only,
# no auto-switch. Rollback: `vi-paper.py selector v1` clears the
# override (and suppresses re-auto-promotion of the reverted variant);
# every variant keeps running mark-only regardless, so reverting is
# always safe. The PROMO_* values above are PRE-REGISTERED — only the
# action changed, never the bar.
# RETIRE: cumulative gap < -PROMO_RETIRE_GAP_PP at >=PROMO_MIN_REFRESHES
# -> recommendation "retire"; the variant is flagged in
# ledger['shadow'][id] and drops out of the SAME refresh's shadow
# tracking (decision now runs at refresh top on completed history —
# the drop refresh is unchanged vs the old post-append flagging; its
# final evidence stays in ledger['periods']).
PROMO_MIN_REFRESHES = 4
PROMO_WINDOW = 4
PROMO_MIN_QUARTER_WINS = 3
PROMO_RETIRE_GAP_PP = 15.0

# Live selector: which rule picks the book each refresh. "v1" = the
# live scorer path (select_portfolio). Any SHADOW_VARIANTS id runs
# that variant's selection instead. ledger['live_variant'] holds the
# runtime override (auto-promotion or `vi-paper.py selector <id>`);
# LIVE_VARIANT_ID is the built-in default and the rollback target.
LIVE_VARIANT_ID = "v1"
AUTO_PROMOTE = os.environ.get("VI_AUTO_PROMOTE", "1").strip().lower() \
    not in ("0", "false", "no", "off")

# Promotion/retirement event notifications (OPS-2409 delta): Telegram
# via the gold-bot/relay path, card comms on the two parent cards,
# and a 'Promotion event' section in the refresh .md. Non-events send
# nothing — the quarterly review table stays report-only.
PROMO_NOTIFY_CARDS = ("OPS-2409", "DEV-2230")
BOARD_API_URLS = [u for u in (
    os.environ.get("VI_BOARD_API"),
    os.environ.get("BOARD_API"),
    "https://idc03.taila0626a.ts.net:10000",
    "http://127.0.0.1:8787",
) if u]
TG_RELAY_PORT = 8919          # devnest relay; ssh idc03 fallback inside tg_send
TG_RELAY_THREAD = 287         # DevNestHA 'ChabaGold' topic (gold_tg_report)
TG_RELAY_PROJECT = "gold-trade"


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
        gate = "GATE" if rows[-1]["gate"] else "    "
        print(f"[{i+1}/{len(thai)}] {gate} {sym:10s} "
              f"score={total:5.1f} px={px}", flush=True)
    return rows


def fetch_fundamentals_fresh(viscore, y, sym: str, args) -> dict:
    """fetch_fundamentals with an age check: refetch when the cache is
    older than --fund-max-age days (quarterly cadence => stale-by-default
    protection) or --refresh is set."""
    refresh = args.refresh
    if not refresh:
        safe = re.sub(r"[^A-Za-z0-9.]", "_", sym) + ".json"
        path = viscore.FUND_DIR / safe
        try:
            rec = json.loads(path.read_text())
            fetched = datetime.fromisoformat(rec["fetched_at"])
            age = (datetime.now(timezone.utc) - fetched).days
            if age > args.fund_max_age:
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

def variant_view(variant: dict, rows: list[dict]) -> list[dict]:
    """Project scored rows into the {sym,score,gate} view a variant's
    scorer would see. v1 reads the live fields; other scorers read the
    per-row 'alt' scores computed by fetch_scores."""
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
    return view


def shadow_select(variant: dict, rows: list[dict], bars_map: dict,
                  sectors: dict):
    """Run a shadow variant's selection. Returns
    (rule, selected_view, notes)."""
    rule, sel, notes = _select_from_view(variant_view(variant, rows),
                                         bars_map)
    cap = variant.get("sector_cap")
    if cap:
        counts: dict[str, int] = {}
        kept, dropped = [], []
        for r in sel:                      # already score-descending
            sec = sectors.get(r["sym"])
            if sec is None:
                # unknown sector -> unique bucket so the cap never
                # blocks on missing data
                sec = f"?{r['sym']}"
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
                         "for-like P&L). Promotion is AUTOMATIC "
                         "(Tony directive 2026-12-14): the best "
                         "qualifier becomes the live selector for "
                         "that refresh unless VI_AUTO_PROMOTE=0.",
        },
        "variants": variants,
    }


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
              bars_map: dict) -> dict:
    """Trade the paper book to equal-weight `selected`. Mutates ledger
    positions/cash. Returns trade stats."""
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
    cost = COST_RT * turnover
    ledger["cash"] = round(ledger["cash"] + sells - buys - cost, 2)
    return {"target_weight": (1.0 / n if n else None),
            "sells": sells, "buys": buys,
            "turnover": turnover, "cost": cost, "trades": trades}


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
            "from the next refresh). With "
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
            lines += [
                f"### {vid} — {sv.get('desc', '')}",
                "",
                f"- rule: **{sv.get('rule')}**"
                + (("; " + "; ".join(sv["notes"]))
                   if sv.get("notes") else ""),
                f"- picks (n={n_pick}, equal weight {wtxt}): "
                + (", ".join(sv.get("names") or ["—"])),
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
            "from the next refresh. AUTO-PROMOTE (2026-12-14): the "
            "best qualifier becomes the live selector for that "
            "refresh unless VI_AUTO_PROMOTE=0; rollback "
            f"`{ROLLBACK_CMD}`. With "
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
    lines += promotion_event_section(p.get("promotion_events") or [])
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
                    choices=["refresh", "status", "selector"])
    ap.add_argument("--variant", default=None,
                    help="selector cmd: variant id or 'v1' (omit = show)")
    ap.add_argument("--promo-test", action="store_true",
                    help="dry-run: force synthetic promote+retire "
                         "events through the notification pipeline "
                         "(no ledger writes, no real promotion)")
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

    if args.cmd == "status":
        return cmd_status(ledger, vietc, today)
    if args.cmd == "selector":
        return cmd_selector(ledger, args.variant)

    # ---- promotion/retire decisions on completed history (OPS-2409) --
    # Runs BEFORE scoring/selection so a fired promotion is the live
    # selector for THIS refresh. The review sees periods through the
    # last refresh; today's shadow marks join next refresh's evidence.
    # VI_AUTO_PROMOTE=0 -> promote-candidates stay recommendations.
    promo_pre = promotion_review(ledger)
    promo_events = apply_promotion_decisions(ledger, promo_pre, today)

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

    # ---- live selector: v1 constant or a promoted/pinned variant ----
    # (OPS-2409 delta: ledger['live_variant'] may hold an auto-promoted
    # or manually pinned SHADOW_VARIANTS id; every variant still runs
    # mark-only below regardless of which one is live.)
    live_vid = live_variant_id(ledger)
    live_var = (variant_by_id(live_vid)
                if live_vid != LIVE_VARIANT_ID else None)
    active_variants = [v for v in SHADOW_VARIANTS
                       if not _shadow_retired(ledger, v["id"])]
    need_sectors = (any(v.get("sector_cap") for v in active_variants)
                    or bool(live_var and live_var.get("sector_cap")))
    sectors = (fetch_sectors(viscore, sorted(r["sym"] for r in rows),
                             args.refresh) if need_sectors else {})

    # ---- selection + rebalance ----
    if live_var is None:
        rule, selected, sel_notes = select_portfolio(rows, bars_map)
    else:
        rule, selected, sel_notes = shadow_select(
            live_var, rows, bars_map, sectors)
        origin = ledger.get("live_variant_origin") or "manual"
        sel_notes = [f"live selector {live_vid} ({origin}); "
                     f"rollback: {ROLLBACK_CMD}"] + sel_notes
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
    # never touches positions/cash/kill state. `sectors`/`active_variants`
    # were resolved before live selection (a promoted variant may need
    # them too). Retired variants were already flagged at refresh top.
    live_syms = {s["sym"] for s in selected}
    shadow_out = {}
    for v in SHADOW_VARIANTS:
        if _shadow_retired(ledger, v["id"]):
            print(f"shadow {v['id']}: retired "
                  f"{ledger['shadow'][v['id']].get('retired')} — "
                  "skipped (dropped from refresh output)", flush=True)
            continue
        s_rule, s_sel, s_notes = shadow_select(
            v, rows, bars_map, sectors or {})
        s_syms = [r["sym"] for r in s_sel]
        mk = update_shadow(ledger, v["id"], s_syms, bars_map, today)
        only_sh = sorted(set(s_syms) - live_syms)
        only_lv = sorted(live_syms - set(s_syms))
        shadow_out[v["id"]] = {
            "desc": v["desc"], "scorer": v["scorer"],
            "sector_cap": v.get("sector_cap"),
            "top_n": v.get("top_n"), "rule": s_rule,
            "notes": s_notes, "n": len(s_syms),
            "names": s_syms,
            "weight": (1.0 / len(s_syms)) if s_syms else None,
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
    })
    ledger["periods"].append(period)

    # ---- shadow promotion review (OPS-2409) ----
    # Runs AFTER this period is appended so the review sees the
    # current refresh's shadow marks — display/advisory for the
    # report. ACTIONS were already applied at refresh top by
    # apply_promotion_decisions (on completed history): retire flags
    # drop the variant from THIS refresh's shadow loop, and an
    # AUTO_PROMOTE fired bar made the winner the live selector for
    # this refresh's selection. A variant crossing a bar only due to
    # today's marks is flagged + notified at the NEXT refresh top.
    promo = promotion_review(ledger)
    period["promotion_review"] = promo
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

    # promotion/retirement events -> Telegram + OPS-2409/DEV-2230 card
    # comms (the .md 'Promotion event' section was written above).
    # Non-events send nothing.
    if promo_events:
        nres = notify_promotion_events(promo_events, today)
        print(f"promotion notify: ok={nres.get('ok')} "
              f"telegram={nres.get('telegram')} cards={nres.get('cards')}",
              flush=True)

    print(f"\nrule={rule} selected={len(selected)} "
          f"nav={nav_post:,.0f} bench={ledger['bench']['nav_post']:,.0f} "
          f"kill={kill['status']}")
    print(f"wrote {LEDGER_PATH}")
    print(f"wrote {REPORT_DIR / (stem + '.md')}")
    return 0


def cmd_status(ledger: dict, vietc, today: str) -> int:
    need = set(ledger.get("positions") or {})
    need |= set((ledger.get("bench") or {}).get("names") or [])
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
    print(f"kill state: {ledger.get('kill')}")
    for vid, sh in sorted((ledger.get("shadow") or {}).items()):
        nav0 = sh.get("nav0") or ledger.get("nav0") or NAV0_DEFAULT
        print(f"shadow {vid}: nav {sh.get('nav', 0):,.0f} THB "
              f"({(sh.get('nav', nav0)/nav0-1)*100:+.2f}% cum, "
              f"asof {sh.get('date','—')}, "
              f"{len(sh.get('names') or [])} names"
              + (" RETIRED" if sh.get("retired") else "") + ")")
    promo = promotion_review(ledger)
    pvars = promo.get("variants") or {}
    if pvars:
        print("promotion review (AUTO-PROMOTE on unless "
              "VI_AUTO_PROMOTE=0; rollback: "
              f"{ROLLBACK_CMD}):")
        for vid, vr in sorted(pvars.items()):
            print(f"  {vid}: {vr.get('recommendation')} — "
                  f"{vr.get('tracked_refreshes')} refreshes, "
                  f"{vr.get('quarter_wins')}/"
                  f"{vr.get('window_quarters')} qtrs ahead, cum gap "
                  f"{_fmt_pp(vr.get('cum_gap_pp'))} vs live")
    return 0


if __name__ == "__main__":
    sys.exit(main())
