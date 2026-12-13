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

# Shadow variants (card vi-paper-shadow-book-run-rule-variants-i-b1cbb8):
# every refresh also runs alternative selection rules in parallel and
# marks a hypothetical book — mark-only, zero costs, zero contamination
# of the live track. scorer = vi-score.py scorer version; sector_cap =
# max names per assetProfile sector (names with unknown sector exempt).
SHADOW_VARIANTS = [
    {"name": "scorer-v2", "scorer": "v2", "sector_cap": None},
    {"name": "scorer-v2-cap2", "scorer": "v2", "sector_cap": 2},
]
SHADOW_SCORERS = sorted({v["scorer"] for v in SHADOW_VARIANTS})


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
        "shadow": {},             # variant -> mark-only book state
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
            "shadow": "mark-only variant books (SHADOW_VARIANTS) — "
                      "same bars, zero costs, evidence only",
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

def _score_scorer(viscore, rec: dict, scorer: str) -> dict | None:
    """Score one fundamentals rec under a named vi-score.py scorer —
    same score/gate/IV semantics as the live v1 path, for shadow
    variants."""
    m = viscore.compute_metrics(rec, scorer=scorer)
    if not m.get("price"):
        return None
    total, _comps = viscore.score(m, "TH", scorer)
    iv, iv_fcf, iv_earn = viscore.intrinsic_value(m, "TH", scorer)
    px = m["price"]
    return {
        "score": round(total, 1), "iv": iv, "iv_fcf": iv_fcf,
        "iv_earn": iv_earn,
        "mos_ratio_actual": (px / iv) if iv else None,
        "gate": bool(total >= GATE_SCORE
                     and iv and px <= MOS_RATIO * iv),
    }


def fetch_scores(viscore, thai: list[str], args) -> list[dict]:
    """Live vi-score.py scoring, TH only. Returns per-name rows."""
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
        rows.append({
            "sym": sym, "region": "TH", "score": round(total, 1),
            "components": {k: round(v, 3) for k, v in comps.items()},
            "price": px, "iv": iv, "iv_fcf": iv_fcf, "iv_earn": iv_earn,
            "mos_ratio_actual": (px / iv) if iv else None,
            "mos_flag": bool(iv and px <= MOS_RATIO * iv),
            "gate": bool(total >= GATE_SCORE
                         and iv and px <= MOS_RATIO * iv),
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

def _effective_row(r: dict, scorer: str | None) -> dict | None:
    """Row view under a scorer: live v1 rows carry score/gate/iv at top
    level; alt scorers live in r['alt'][scorer]. Returns None when the
    scorer produced no score for this name."""
    if scorer is None:
        return r
    a = (r.get("alt") or {}).get(scorer)
    if not a or a.get("score") is None:
        return None
    out = dict(r)
    out["score"] = a["score"]
    out["gate"] = a.get("gate")
    out["iv"] = a.get("iv")
    out["iv_fcf"] = a.get("iv_fcf")
    out["iv_earn"] = a.get("iv_earn")
    out["mos_ratio_actual"] = a.get("mos_ratio_actual")
    out["_scorer"] = scorer
    return out


def _apply_sector_cap(sel: list[dict], cap: int):
    """Keep at most `cap` names per assetProfile sector, preserving
    score-desc order (the lowest-score names in an over-cap sector
    drop). Names with unknown sector are exempt."""
    counts: dict[str, int] = {}
    kept, dropped = [], []
    for r in sel:
        sec = r.get("sector")
        if sec and counts.get(sec, 0) >= cap:
            dropped.append(r)
            continue
        if sec:
            counts[sec] = counts.get(sec, 0) + 1
        kept.append(r)
    return kept, dropped


def select_portfolio(rows: list[dict], bars_map: dict,
                     scorer: str | None = None,
                     sector_cap: int | None = None):
    """Apply the card's selection rule. Returns
    (rule, selected, notes, cap_dropped).

    scorer=None selects on the live v1 fields; scorer=<ver> selects on
    the shadow alt-score block (same gate/quintile rule). Only names
    with usable bars are tradable.
    """
    eff = [e for e in (_effective_row(r, scorer) for r in rows)
           if e is not None and e.get("score") is not None
           and _bars_arrays(bars_map.get(e["sym"]))[0]]
    gated = [r for r in eff if r.get("gate")]
    notes = []
    if len(gated) >= MIN_GATE:
        sel = sorted(gated, key=lambda r: -r["score"])
        rule = "gate"
    else:
        # widen to top quintile of the TH score distribution
        k = max(3, math.ceil(QUINTILE * len(eff)))
        sel = sorted(eff, key=lambda r: -r["score"])[:k]
        who = (f"vi-score.py scorer={scorer}" if scorer
               else "vi-score.py")
        notes.append(
            f"gate produced {len(gated)} name(s) (<{MIN_GATE}) -> "
            f"widened to top quintile: top {len(sel)} of {len(eff)} "
            f"scored TH names by {who} score")
        rule = "top-quintile"
    cap_dropped = []
    if sector_cap:
        sel, cap_dropped = _apply_sector_cap(sel, sector_cap)
        if cap_dropped:
            notes.append(
                f"sector cap {sector_cap}/sector dropped "
                + ", ".join(f"{r['sym']}({r.get('sector') or '?'})"
                            for r in cap_dropped))
    return rule, sel, notes, cap_dropped


# ------------------------------------------------------------- rebalance --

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
                    choices=["refresh", "status"])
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

    viscore = _load("vi_score", ROOT / "scripts" / "vi-score.py")
    vietc = _load("vi_backtest", ROOT / "scripts" / "vi-backtest.py")

    today = _today()
    ledger = load_ledger() or new_ledger(args.nav)
    first_run = ledger.get("nav_post") is None

    if args.cmd == "status":
        return cmd_status(ledger, vietc, today)

    # ---------------- refresh ----------------
    thai = viscore.thai_universe(args.thai, args.refresh)
    if args.limit:
        thai = thai[: args.limit]
    print(f"TH universe: {len(thai)} names", flush=True)

    rows = fetch_scores(viscore, thai, args)
    print(f"scored: {len(rows)}", flush=True)

    # bars for scored names + anything still held / benchmarked.
    # Always refetched: adjclose is retroactively re-based on new
    # dividends, so stale caches silently corrupt mark-to-market.
    need = {r["sym"] for r in rows}
    need |= set(ledger.get("positions") or {})
    need |= set((ledger.get("bench") or {}).get("names") or [])
    for st in (ledger.get("shadow") or {}).values():
        need |= set((st or {}).get("positions") or {})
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

    # ---- selection + rebalance ----
    rule, selected, sel_notes, _live_cap_drop = select_portfolio(
        rows, bars_map)
    period["rule"] = rule
    period["notes"] += sel_notes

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
    })
    ledger["periods"].append(period)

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

    print(f"\nrule={rule} selected={len(selected)} "
          f"nav={nav_post:,.0f} bench={ledger['bench']['nav_post']:,.0f} "
          f"kill={kill['status']}")
    print(f"wrote {LEDGER_PATH}")
    print(f"wrote {REPORT_DIR / (stem + '.md')}")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
