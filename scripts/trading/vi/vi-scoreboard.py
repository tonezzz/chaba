#!/usr/bin/env python3
"""vi-scoreboard.py — unified scoreboard across all live paper variants.

Tony directive 2026-12-15 (card
strategy-scoreboard-unified-benchmark-re-f75fd8): "what does our VI
strategy say about the market so far, how accurate? how to
eval/benchmark?" — one report answering that at a glance.

READ-ONLY over every source — nothing here mutates a ledger, fetches
network data, or writes outside --out-dir:

  * docs/reports/vi-paper-ledger.json      — VI TH book v1 + shadow
    variants under ledger['shadow'] once seeded (SHADOW_VARIANTS /
    PROMO_* promotion bar imported from scripts/trading/vi/vi-paper.py)
  * docs/reports/vi-us-paper-ledger.json   — US shadow book (mark-only,
    no promotion path by design)
  * ~/set-eval/paper/{ledger,summary}_*.{csv,json} — SET/MAI eval
    tracks: MAI dual-mom insample+oos(+mtf-g0), PIT mom6 factor
    insample/oos/oos-liqgate, stock dualmom/trend insample, sector
    mom12 + global-overlay (monthly mark-only)
  * ~/gold-eval/paper/{ledger,summary}_*.{csv,json} — gold XAU/THB
    paper tracks (adjacent program, included for a truly unified
    board; strategy % is approximated as pnl-to-date / unit notional
    at window start)
  * docs/reports/vi-verdict-report-*.json  — verdict calibration
    (latest file wins)
  * experiments/trading-strategy-eval/strategy-registry.json —
    strategy lifecycle status (incubate-paper / dead / retire)

Honesty rules (the point of the scoreboard):
  * in-sample rows are labeled "selected-in-sample (optimism
    expected)"; forward rows are labeled "true forward (OOS)" — the
    two are NEVER mixed in one table.
  * honest nulls: 'insufficient forward data' / '—' is a valid cell,
    not an error. Sharpe only shown with >=20 observations.
  * mark-only: returns come from the ledgers as last written; this
    script does not re-mark positions against live prices.

Usage:
    vi-scoreboard.py                     # write dated .md + .json
    vi-scoreboard.py --date 2026-12-15 --out-dir /tmp/vi
    vi-scoreboard.py --json-only         # machine output only
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORTS = ROOT / "docs" / "reports"
REGISTRY_PATH = (ROOT / "experiments" / "trading-strategy-eval"
                 / "strategy-registry.json")
VI_PAPER = ROOT / "scripts" / "trading" / "vi" / "vi-paper.py"
LEDGERS = {
    "vi-th": REPORTS / "vi-paper-ledger.json",
    "vi-us": REPORTS / "vi-us-paper-ledger.json",
}
PAPER_DIRS = {
    "set-eval": Path.home() / "set-eval" / "paper",
    "gold-eval": Path.home() / "gold-eval" / "paper",
}

INSUFFICIENT = "insufficient forward data"


# ------------------------------------------------------------------ utils --

def _jload(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        print(f"warn: {path} unreadable ({e})", file=sys.stderr)
        return None


def _d(s) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _days(a: date | None, b: date | None) -> int | None:
    return (b - a).days if a and b else None


def _f(x) -> float | None:
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _pct(x) -> float | None:
    """fraction -> percent, None-safe."""
    v = _f(x)
    return round(v * 100.0, 2) if v is not None else None


def _pp(a, b) -> float | None:
    """excess in percentage points from two percents."""
    return round(a - b, 2) if a is not None and b is not None else None


def _r2(x) -> str:
    return "—" if x is None else f"{x:+.2f}"


def _r2u(x) -> str:
    return "—" if x is None else f"{x:.2f}"


def _read_csv(path: Path) -> list[dict]:
    try:
        with path.open(newline="") as f:
            return list(csv.DictReader(f))
    except OSError as e:
        print(f"warn: {path} unreadable ({e})", file=sys.stderr)
        return []


def _load_vi_paper():
    """Import scripts/trading/vi/vi-paper.py for SHADOW_VARIANTS / PROMO_* /
    promotion_review — pure-read helpers, no side effects."""
    try:
        spec = importlib.util.spec_from_file_location("vi_paper", VI_PAPER)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["vi_paper"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:  # noqa: BLE001
        print(f"warn: vi-paper.py import failed ({e}); shadow/promo "
              "sections degrade to ledger-only", file=sys.stderr)
        return None


# ------------------------------------------------------- paper-dir scan ----

def _sharpe_fallback(rows: list[dict]) -> float | None:
    """Ann. Sharpe from an 'eq' equity column when the summary lacks
    one. Needs >=20 obs; annualization inferred from median spacing."""
    if len(rows) < 20:
        return None
    eq = [_f(r.get("eq")) for r in rows]
    eq = [v for v in eq if v is not None and v > 0]
    if len(eq) < 20:
        return None
    rets = [eq[i] / eq[i - 1] - 1.0 for i in range(1, len(eq))
            if eq[i - 1] > 0]
    if len(rets) < 20:
        return None
    mu = sum(rets) / len(rets)
    var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
    sd = math.sqrt(var)
    if sd <= 0:
        return None
    dates = [_d(r.get("date")) for r in rows]
    dates = [d for d in dates if d]
    per_year = 252.0
    if len(dates) >= 2:
        diffs = sorted((dates[i] - dates[i - 1]).days
                       for i in range(1, len(dates)))
        med = diffs[len(diffs) // 2]
        per_year = 252.0 if med <= 10 else (12.0 if med <= 40 else 1.0)
    return round(mu / sd * math.sqrt(per_year), 2)


def _holdings_str(summary: dict, rows: list[dict]) -> str:
    for k in ("final_holdings", "final_active", "final_pos"):
        v = summary.get(k)
        if v:
            return str(v)
    if rows:
        last = rows[-1]
        for k in ("holdings", "active", "groups", "pos"):
            v = last.get(k)
            if v:
                return str(v)
        n_hold = _f(last.get("n_hold"))
        if n_hold is not None:
            return f"{int(n_hold)} holdings" + (
                " (flat)" if n_hold == 0 else "")
    return "—"


def _family_for(book: str, key: str, summary: dict) -> str:
    if book == "vi-th":
        return "vi-book-v1"
    if book == "vi-us":
        return "vi-us-book"
    if book == "gold-eval":
        return "gold-xau-thb"
    # set-eval
    if key.startswith("sector_"):
        return "sector-mom12"
    if "MAI" in str(summary.get("instrument") or ""):
        return "mai-dual-momentum"
    if summary.get("score"):
        return f"stock-{summary['score']}"
    strat = summary.get("strategy")
    if strat in ("dualmom", "trend"):
        return f"stock-{strat}"
    return key


def _status_for(tag: str, family: str, fam_status: str | None,
                book: str) -> str:
    if book == "vi-th":
        return "accumulating"      # kill/live_selector handled upstream
    if book == "vi-us":
        return "accumulating"      # mark-only shadow, no promotion path
    if fam_status in ("dead", "retire"):
        return "killed"
    if tag.startswith("oos") or tag.endswith("-oos"):
        return "accumulating"
    if fam_status == "incubate-paper" and not tag.startswith("insample"):
        return "accumulating"
    return "insample-only"


def scan_paper_dir(dirpath: Path, book: str,
                   registry: dict) -> list[dict]:
    """Pair summary_*.json with ledger_*.csv by stem; emit variant rows."""
    out = []
    if not dirpath.is_dir():
        print(f"warn: paper dir {dirpath} missing — skipped",
              file=sys.stderr)
        return out
    summaries = {p.name[len("summary_"):-5]: p
                 for p in dirpath.glob("summary_*.json")}
    ledgers = {p.name[len("ledger_"):-4]: p
               for p in dirpath.glob("ledger_*.csv")}
    for key in sorted(set(summaries) | set(ledgers)):
        s_path, l_path = summaries.get(key), ledgers.get(key)
        summary = _jload(s_path) if s_path else {}
        summary = summary or {}
        rows = _read_csv(l_path) if l_path else []

        # --- returns / benchmark ---
        ret_pct = _f(summary.get("total_ret_pct"))
        bench_pct = _f(summary.get("bench_ret_pct"))
        bench_label = "SET index buy-hold"
        maxdd = _f(summary.get("maxdd_pct"))
        # nested-stats summaries (e.g. sector global-overlay): the
        # headline numbers live under overlay_stats / bench_buyhold
        if ret_pct is None and isinstance(summary.get("overlay_stats"),
                                          dict):
            ov = summary["overlay_stats"]
            ret_pct = _f(ov.get("total_ret_pct"))
            bench_pct = _f((summary.get("bench_buyhold") or {})
                           .get("total_ret_pct"))
            if sharpe_src := _f(ov.get("sharpe")):
                summary = dict(summary, sharpe=sharpe_src)
            maxdd = _f(ov.get("maxdd_pct"))
        if bench_pct is None:
            bench_pct = _f(summary.get("buyhold_ret_pct"))
            bench_label = "MAI buy-hold"
        pnl_note = None
        if ret_pct is None and "total_pnl_thb" in summary:
            # gold trade-ledger: realized CONVERT pnl + unrealized MTM
            # of an open leg (FLAT mtm_thb is the sticky last-trade
            # pnl — already inside total_pnl_thb, do not double count)
            pnl = _f(summary.get("total_pnl_thb")) or 0.0
            pos = summary.get("final_pos")
            if pos not in (None, "FLAT"):
                pnl += _f(summary.get("final_mtm_thb")) or 0.0
            unit0 = None
            if rows and rows[0].get("xau_thb_bg"):
                unit0 = _f(rows[0]["xau_thb_bg"])
            if unit0:
                ret_pct = round(pnl / unit0 * 100.0, 2)
                pnl_note = ("strategy % approx = pnl-to-date / unit "
                            "notional at window start")
            else:
                ret_pct = None
        if bench_pct is None:
            bench_pct = _f(summary.get("buyhold_xau_thb_bg_ret"))
            bench_label = "gold buy-hold (XAU/THB bg)"

        # --- window / obs / sharpe ---
        win = summary.get("window") or []
        d0 = _d(win[0]) if len(win) > 0 else (_d(rows[0].get("date"))
                                             if rows else None)
        d1 = _d(win[1]) if len(win) > 1 else (_d(rows[-1].get("date"))
                                             if rows else None)
        n_obs = len(rows) if rows else None
        sharpe = _f(summary.get("sharpe"))
        if sharpe is None:
            sharpe = _sharpe_fallback(rows)
        if n_obs is not None and n_obs < 20:
            sharpe = None
        tag = str(summary.get("tag") or key)
        family = _family_for(book, key, summary)
        fam = (registry.get("strategies") or {}).get(family) or {}
        fam_status = fam.get("status")
        is_forward = tag.startswith("oos") or tag.endswith("-oos")

        v = {
            "id": f"{book}:{key}",
            "book": book,
            "family": family,
            "label": (summary.get("strategy")
                      or summary.get("instrument")
                      or summary.get("universe")
                      or key),
            "tag": tag,
            "evidence": "forward" if is_forward else "insample",
            "window": [str(d0) if d0 else None,
                       str(d1) if d1 else None],
            "days_live": _days(d0, d1),
            "n_obs": n_obs,
            "ret_pct": ret_pct,
            "bench_pct": bench_pct,
            "bench_label": bench_label,
            "excess_pp": _pp(ret_pct, bench_pct),
            "sharpe": sharpe,
            "maxdd_pct": maxdd,
            "holdings": _holdings_str(summary, rows),
            "status": _status_for(tag, family, fam_status, book),
            "registry_status": fam_status,
            "notes": [n for n in
                      (pnl_note,
                       ("ledger still accruing post-mortem"
                        if fam_status in ("dead", "retire")
                        and tag.startswith("oos") else None))
                      if n],
        }
        out.append(v)
    return out


# ------------------------------------------------------------- vi books ----

def _vi_book(ledger: dict, vp) -> tuple:
    periods = {}
    for p in ledger.get("periods") or []:
        if p.get("date"):
            periods[p["date"]] = p
    dates = sorted(periods)
    last = periods[dates[-1]] if dates else {}
    first = periods[dates[0]] if dates else {}

    nav0 = _f(ledger.get("nav0")) or 0.0
    nav_post = _f(ledger.get("nav_post"))
    ret_pct = _pct(last.get("cum_ret"))
    if ret_pct is None and nav_post is not None and nav0:
        ret_pct = round((nav_post / nav0 - 1.0) * 100.0, 2)
    bench_pct = _pct(last.get("cum_bench_ret"))
    if bench_pct is None:
        b = ledger.get("bench") or {}
        bn, bd = _f(b.get("nav_post")), _d(b.get("date"))
        if bn is not None and nav0:
            bench_pct = round((bn / nav0 - 1.0) * 100.0, 2)

    # days-live: earliest evidence date (lot/period/created) -> nav_date
    starts = [_d(d) for d in dates] + [
        _d(lot.get("d"))
        for pos in (ledger.get("positions") or {}).values()
        for lot in (pos.get("lots") or [])]
    starts.append(_d(str(ledger.get("created_at") or "")[:10]))
    starts = [s for s in starts if s]
    d0 = min(starts) if starts else None
    d1 = _d(ledger.get("nav_date")) or (_d(dates[-1]) if dates else None)

    # daily_marks (OPS-3992): vi-paper.py mark persists {eff_date:
    # {port_nav, bench_nav}} — when present they are the freshest truth and
    # extend the forward window/obs beyond quarterly refresh periods.
    dm = ledger.get("daily_marks") or {}
    dm_dates = sorted(k for k in dm if _d(k))
    if dm_dates and nav0:
        last_dm = dm[dm_dates[-1]]
        pn = _f(last_dm.get("port_nav"))
        bn = _f(last_dm.get("bench_nav"))
        if pn is not None:
            ret_pct = round((pn / nav0 - 1.0) * 100.0, 2)
        if bn is not None:
            bench_pct = round((bn / nav0 - 1.0) * 100.0, 2)
        d1 = _d(dm_dates[-1]) or d1

    n_obs = max(len(ledger.get("periods") or []), len(dm_dates))
    sharpe = None
    if len(dm_dates) >= 20:
        rets = []
        prev = None
        for k in dm_dates:
            pn = _f((dm.get(k) or {}).get("port_nav"))
            if pn is None:
                continue
            if prev:
                rets.append(pn / prev - 1.0)
            prev = pn
        if len(rets) >= 20:
            mu = sum(rets) / len(rets)
            var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
            sd = math.sqrt(var)
            sharpe = round(mu / sd * math.sqrt(252), 2) if sd > 0 else None
    if sharpe is None and n_obs >= 20:
        rets = [_f(periods[d].get("port_ret")) for d in dates]
        rets = [r for r in rets if r is not None]
        if len(rets) >= 20:
            mu = sum(rets) / len(rets)
            var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
            sd = math.sqrt(var)
            sharpe = round(mu / sd * math.sqrt(4), 2) if sd > 0 else None

    positions = ledger.get("positions") or {}
    kill = ledger.get("kill") or {}
    live_sel = ledger.get("live_selector") or "v1"
    status = ("killed" if kill.get("status") not in (None, "alive")
              else "promoted" if live_sel != "v1" else "accumulating")

    shadow = ledger.get("shadow") or {}
    v = {
        "id": "vi-th:book",
        "book": "vi-th",
        "family": "vi-book-v1",
        "label": f"VI TH book (live selector {live_sel})",
        "tag": "live",
        "evidence": "forward",
        "window": [str(d0) if d0 else None,
                   str(d1) if d1 else None],
        "days_live": _days(d0, d1),
        "n_obs": n_obs,
        "ret_pct": ret_pct,
        "bench_pct": bench_pct,
        "bench_label": "79-name TH scored universe (EW, gross)",
        "excess_pp": _pp(ret_pct, bench_pct),
        "sharpe": sharpe,
        "maxdd_pct": None,
        "holdings": (f"{len(positions)} positions: "
                     + ", ".join(sorted(positions))
                     if positions else "—"),
        "status": status,
        "registry_status": None,
        "kill": {"status": kill.get("status"),
                 "trail_streak": kill.get("trail_streak"),
                 "spearman_streak": kill.get("spearman_streak")},
        "notes": ["quarterly refresh cadence; mark-only between "
                  "refreshes (vi-paper-monitor.py weekly watch)",
                  "first refresh 2026-12-13 was baseline — no prior "
                  "NAV"],
    }
    return v, shadow, live_sel, kill


def _vi_shadow_rows(ledger: dict, shadow: dict, vp) -> list[dict]:
    """Shadow variant rows — real state if ledger['shadow'] seeded,
    else pending-seed placeholders from SHADOW_VARIANTS."""
    rows = []
    specs = {v["id"]: v for v in (getattr(vp, "SHADOW_VARIANTS", None)
                                  or [])} if vp else {}
    live_cum = None
    periods = sorted((p for p in (ledger.get("periods") or [])
                      if p.get("date")),
                     key=lambda x: x["date"])
    if periods:
        live_cum = _pct(periods[-1].get("cum_ret"))
    nav0 = _f(ledger.get("nav0")) or 0.0

    ids = sorted(set(specs) | set(shadow))
    if not ids:
        return rows
    seeded = bool(shadow)
    for vid in ids:
        st = shadow.get(vid) or {}
        nav = _f(st.get("nav"))
        ret_pct = (round((nav / nav0 - 1.0) * 100.0, 2)
                   if nav is not None and nav0 else None)
        # unseeded variants have no book yet — don't imply a benchmark
        # comparison against the live book
        bench_pct = live_cum if (seeded and ret_pct is not None) \
            else None
        d1 = _d(ledger.get("nav_date")) or _d(str(
            ledger.get("created_at") or "")[:10])
        # first tracked date from periods[].shadow if present
        d0 = None
        for p in sorted(periods, key=lambda x: x.get("date") or ""):
            sobs = (p.get("shadow") or {}).get(vid)
            if sobs is not None:
                d0 = _d(p.get("date"))
                break
        rows.append({
            "id": f"vi-th:shadow:{vid}",
            "book": "vi-th",
            "family": "vi-book-shadow",
            "label": f"shadow {vid} — {(specs.get(vid) or {}).get('desc') or st.get('desc') or ''}",
            "tag": "shadow",
            "evidence": "forward",
            "window": [str(d0) if d0 else None,
                       str(d1) if d1 else None],
            "days_live": _days(d0, d1),
            "n_obs": None,
            "ret_pct": ret_pct,
            "bench_pct": bench_pct,
            "bench_label": ("live v1 book (cum ret over same window "
                            "approx)" if bench_pct is not None else
                            "—"),
            "excess_pp": _pp(ret_pct, bench_pct),
            "sharpe": None,
            "maxdd_pct": None,
            "holdings": (f"{len(st.get('names') or [])} picks"
                         if st.get("names") else "—"),
            "status": ("accumulating" if seeded and not st.get("retired")
                       else "killed" if st.get("retired")
                       else "pending-seed"),
            "registry_status": None,
            "notes": ([] if seeded else
                      ["not yet seeded — first shadow tracking starts "
                       "at the next vi-paper refresh"]),
        })
    return rows


def _us_book(ledger: dict) -> dict:
    book, bench = ledger.get("book") or {}, ledger.get("bench") or {}
    nav0 = _f(book.get("nav0")) or _f(ledger.get("nav0")) or 0.0
    nav = _f(book.get("nav"))
    bnav = _f(bench.get("nav"))
    ret_pct = (round((nav / nav0 - 1.0) * 100.0, 2)
               if nav is not None and nav0 else None)
    bench_pct = (round((bnav / nav0 - 1.0) * 100.0, 2)
                 if bnav is not None and nav0 else None)
    periods = [p for p in (ledger.get("periods") or []) if p.get("date")]
    dates = sorted(p["date"] for p in periods)
    d0 = _d(dates[0]) if dates else _d(str(
        ledger.get("created_at") or "")[:10])
    d1 = _d(book.get("date")) or (_d(dates[-1]) if dates else None)
    names = book.get("names") or []
    return {
        "id": "vi-us:book",
        "book": "vi-us",
        "family": "vi-us-book",
        "label": "VI US shadow book (mark-only, no promotion path)",
        "tag": "live",
        "evidence": "forward",
        "window": [str(d0) if d0 else None,
                   str(d1) if d1 else None],
        "days_live": _days(d0, d1),
        "n_obs": len(periods) or None,
        "ret_pct": ret_pct,
        "bench_pct": bench_pct,
        "bench_label": "equal-weight scored US universe (79 names)",
        "excess_pp": _pp(ret_pct, bench_pct),
        "sharpe": None,
        "maxdd_pct": None,
        "holdings": f"{len(names)} positions: " + ", ".join(names[:8]) \
            + ("…" if len(names) > 8 else "") if names else "—",
        "status": "accumulating",
        "registry_status": None,
        "notes": ["weekly refresh (Sun 06:30); degenerate-flagged "
                  "names gate-ineligible"],
    }


# ------------------------------------------------------- verdict reports ----

def _verdict_section() -> dict:
    files = sorted(REPORTS.glob("vi-verdict-report-*.json"))
    if not files:
        return {"available": False,
                "note": "no vi-verdict-report-*.json found"}
    d = _jload(files[-1]) or {}
    rows = []
    for r in d.get("rows") or []:
        ret = r.get("returns") or {}
        fwd = ret.get("fwd") or {}
        rows.append({
            "sym": r.get("sym"),
            "verdict": r.get("verdict"),
            "verdict_date": r.get("verdict_date") or r.get("date"),
            "ret_to_date_pct": _pct(ret.get("ret_to_date")),
            "days": ret.get("days"),
            "fwd_matured": {k: _pct(v) for k, v in fwd.items()
                            if isinstance(v, (int, float))},
            "watch_triggers": {
                "price_below": r.get("watch_price_below"),
                "price_above": r.get("watch_price_above"),
                "n_peers": len(r.get("watch_peers") or []),
            } if r.get("verdict") == "watch" else None,
        })
    return {
        "available": True,
        "file": files[-1].name,
        "generated_at": d.get("generated_at"),
        "n_verdicts": d.get("n_verdicts"),
        "n_symbols": d.get("n_symbols"),
        "n_open_watch": d.get("n_open_watch"),
        "rows": rows,
        "note": "verdict-to-date returns are adjclose total return vs "
                "first bar on/after verdict_date; +3/6/12m horizons "
                "mature over time",
    }


# --------------------------------------------------------- kill/promotion --

def _kill_promotion(variants: list[dict], ledger: dict | None,
                    shadow: dict, vp, promo: dict | None) -> list[dict]:
    rows = []
    # VI book kill state
    v = next((x for x in variants if x["id"] == "vi-th:book"), None)
    if v and v.get("kill"):
        k = v["kill"]
        rows.append({
            "variant": "vi-book-v1 (live)",
            "bar": "kill: 2 consecutive refreshes trailing bench OR "
                   "score-vs-forward Spearman <=0 for 2+ refreshes",
            "progress": (f"trail_streak {k.get('trail_streak')}/2, "
                         f"spearman_streak "
                         f"{k.get('spearman_streak')}/2, "
                         f"status={k.get('status')}"),
            "distance": "alive — no kill signal",
        })
    # shadow promotion review (pre-registered PROMO_* bar)
    if promo:
        crit = promo.get("criteria") or {}
        for vid, vr in sorted((promo.get("variants") or {}).items()):
            rows.append({
                "variant": f"vi-shadow:{vid}",
                "bar": (f"promote: >={crit.get('min_refreshes')} "
                        f"refreshes tracked + cum gap >0 + Sharpe not "
                        f"worse + >={crit.get('min_quarter_wins')}/"
                        f"{crit.get('window_quarters')} quarters; "
                        f"retire: gap <-{crit.get('retire_gap_pp')}pp"),
                "progress": (f"tracked {vr.get('tracked_refreshes')}/"
                             f"{crit.get('min_refreshes')} refreshes, "
                             f"wins {vr.get('quarter_wins')}/"
                             f"{vr.get('window_quarters')}, "
                             f"gap {_r2u(vr.get('cum_gap_pp'))}pp, "
                             f"rec={vr.get('recommendation')}"),
                "distance": ("bar not reached" if not vr.get("eligible")
                             else str(vr.get("recommendation"))),
            })
    else:
        for vid in sorted(shadow) or [s.get("id") for s in
                                      getattr(vp, "SHADOW_VARIANTS", [])
                                      or []]:
            rows.append({
                "variant": f"vi-shadow:{vid}",
                "bar": "promotion bar not evaluable (vi-paper.py "
                       "import failed)",
                "progress": "—", "distance": "—"})
    rows.append({
        "variant": "vi-us-book",
        "bar": "none — mark-only shadow book; a future card decides "
               "US weight",
        "progress": "weekly marks accumulating", "distance": "n/a",
    })
    return rows


# ------------------------------------------------------------------ main --

def build_scoreboard(set_dir: Path, gold_dir: Path,
                     include_gold: bool) -> dict:
    vp = _load_vi_paper()
    registry = _jload(REGISTRY_PATH) or {}
    registry_idx = {s.get("id"): s for s in registry.get("strategies") or []}

    variants = []
    ledger_vi = _jload(LEDGERS["vi-th"]) or {}
    v, shadow, live_sel, kill = _vi_book(ledger_vi, vp)
    variants.append(v)
    variants.extend(_vi_shadow_rows(ledger_vi, shadow, vp))
    us_ledger = _jload(LEDGERS["vi-us"]) or {}
    if us_ledger:
        variants.append(_us_book(us_ledger))

    variants.extend(scan_paper_dir(set_dir, "set-eval", registry_idx))
    if include_gold:
        variants.extend(scan_paper_dir(gold_dir, "gold-eval",
                                       registry_idx))

    # pending-seed: sector oos tag declared in ssot.jobs.yml but no
    # forward-only ledger on disk yet
    if not any(v["family"] == "sector-mom12"
               and "oos" in v["tag"] for v in variants):
        variants.append({
            "id": "set-eval:sector-mom12-oos",
            "book": "set-eval", "family": "sector-mom12",
            "label": "SET sector mom12 — forward-only OOS tag",
            "tag": "oos", "evidence": "forward",
            "window": [None, None], "days_live": None, "n_obs": None,
            "ret_pct": None, "bench_pct": None,
            "bench_label": "SET index buy-hold",
            "excess_pp": None, "sharpe": None, "maxdd_pct": None,
            "holdings": "—", "status": "pending-seed",
            "registry_status": "incubate-paper",
            "notes": ["declared in ssot.jobs.yml set-sector-paper "
                      "(--tag sector-mom12-oos, monthly) — first "
                      "month-end mark pending"],
        })

    promo = None
    if vp is not None and ledger_vi:
        try:
            promo = vp.promotion_review(ledger_vi)
        except Exception as e:  # noqa: BLE001
            print(f"warn: promotion_review failed ({e})",
                  file=sys.stderr)

    fwd = [v for v in variants
           if v.get("evidence") == "forward"
           and v.get("status") in ("accumulating", "promoted")]
    scored = [v for v in fwd if v.get("excess_pp") is not None]
    ahead = [v for v in scored if v["excess_pp"] > 0]
    thin = [v for v in fwd if v.get("excess_pp") is None]
    oldest = max((v["days_live"] or 0 for v in fwd), default=0)
    headline = (f"{len(ahead)} of {len(scored)} forward-tracked "
                f"variants ahead of their benchmark; oldest forward "
                f"window = {oldest}d"
                + (f"; {len(thin)} still insufficient data"
                   if thin else ""))

    return {
        "generated_at": datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "headline": headline,
        "variants": variants,
        "verdicts": _verdict_section(),
        "kill_promotion": _kill_promotion(
            variants, ledger_vi or None, shadow, vp, promo),
        "registry": {sid: {"status": s.get("status"),
                           "decision": (s.get("decision") or {}).get(
                               "outcome")}
                     for sid, s in registry_idx.items()},
        "sources": [str(p) for p in
                    list(LEDGERS.values())] + [str(set_dir),
                                               str(gold_dir),
                                               str(REGISTRY_PATH)],
        "method": [
            "read-only: no ledger mutation, no network, no re-marking "
            "— figures are as last written by the producer jobs",
            "evidence=forward rows are true OOS/live tracks; "
            "evidence=insample rows are selected-in-sample "
            "(optimism expected) — never mixed",
            "Sharpe shown only with >=20 observations (summary value "
            "preferred; eq-column fallback with inferred annualization)",
            "gold-eval strategy % is approximated (pnl-to-date / unit "
            "notional at window start); gold has no Sharpe (trade "
            "ledger, not equity curve)",
            "excess_pp = strategy ret% - benchmark ret% over the same "
            "ledger window; benchmarks differ per book (see "
            "bench_label)",
        ],
    }


# ------------------------------------------------------------------ render --

def _md_table(rows: list[dict], cols: list[tuple[str, str]]) -> str:
    head = "| " + " | ".join(c[1] for c in cols) + " |"
    sep = "|" + "|".join("---" for _ in cols) + "|"
    lines = [head, sep]
    for r in rows:
        cells = []
        for key, _ in cols:
            v = r.get(key)
            cells.append(str(v) if v is not None else "—")
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_md(sb: dict) -> str:
    L = []
    L.append(f"# VI strategy scoreboard — {sb.get('date') or ''}")
    L.append("")
    L.append(f"**{sb['headline']}**")
    L.append("")
    L.append("> Mark-only, read-only rollup. In-sample figures carry "
             "optimism; forward figures are the honest read. Generated "
             f"{sb['generated_at']} by `scripts/trading/vi/vi-scoreboard.py`.")
    L.append("")

    # ---- section 1: live variants master table ----
    L.append("## 1. Live variants — all tracked books")
    L.append("")
    cols = [("book", "book"), ("id", "variant"), ("evidence", "evidence"),
            ("window", "window"), ("days_live", "days"),
            ("n_obs", "obs"), ("ret_pct", "ret %"),
            ("bench_pct", "bench %"), ("excess_pp", "excess pp"),
            ("sharpe", "Sharpe"), ("holdings", "holdings/status"),
            ("status", "status")]
    table_rows = []
    for v in sb["variants"]:
        vr = dict(v)
        vr["ret_pct"] = _r2(v.get("ret_pct"))
        vr["bench_pct"] = _r2(v.get("bench_pct"))
        vr["excess_pp"] = _r2(v.get("excess_pp"))
        vr["sharpe"] = _r2u(v.get("sharpe"))
        vr["days_live"] = v.get("days_live")
        vr["window"] = (f"{v['window'][0]} → {v['window'][1]}"
                        if v.get("window") and v["window"][0]
                        else "—")
        vr["holdings"] = str(v.get("holdings"))[:60]
        table_rows.append(vr)
    # group order: vi books, set-eval, gold-eval; forward first inside
    order = {"vi-th": 0, "vi-us": 1, "set-eval": 2, "gold-eval": 3}
    table_rows.sort(key=lambda r: (order.get(r["book"], 9),
                                   r["evidence"] != "forward",
                                   r["id"]))
    L.append(_md_table(table_rows, cols))
    L.append("")
    L.append("Benchmarks differ per book — see `bench_label` in the "
             "JSON. `insufficient forward data` = honest null, not an "
             "error.")
    L.append("")

    # ---- section 2: in-sample vs out-of-sample split ----
    L.append("## 2. In-sample vs out-of-sample — never mixed")
    L.append("")
    fwd = [v for v in sb["variants"]
           if v.get("evidence") == "forward"]
    ins = [v for v in sb["variants"]
           if v.get("evidence") == "insample"]
    for title, group, tag in (
            ("Forward — true OOS / live marks", fwd,
             "rules were NOT fitted on this window"),
            ("In-sample — selected-in-sample (optimism expected)", ins,
             "rules were chosen on this window — read with discount")):
        L.append(f"### {title}")
        L.append("")
        L.append(f"*{tag}*")
        L.append("")
        grows = []
        for v in group:
            grows.append({
                "variant": v["id"], "window":
                (f"{v['window'][0]} → {v['window'][1]}"
                 if v.get("window") and v["window"][0] else "—"),
                "days": v.get("days_live"),
                "ret %": _r2(v.get("ret_pct")),
                "bench %": _r2(v.get("bench_pct")),
                "excess pp": _r2(v.get("excess_pp")),
                "Sharpe": _r2u(v.get("sharpe")),
                "status": v.get("status"),
            })
        L.append(_md_table(grows, [("variant", "variant"),
                                   ("window", "window"),
                                   ("days", "days"),
                                   ("ret %", "ret %"),
                                   ("bench %", "bench %"),
                                   ("excess pp", "excess pp"),
                                   ("Sharpe", "Sharpe"),
                                   ("status", "status")]))
        L.append("")

    # ---- section 3: verdict calibration ----
    vd = sb.get("verdicts") or {}
    L.append("## 3. Verdict calibration")
    L.append("")
    if not vd.get("available"):
        L.append(f"_{vd.get('note', 'unavailable')}_")
    else:
        L.append(f"Source: `{vd['file']}` (generated "
                 f"{vd.get('generated_at')}). {vd.get('n_verdicts')} "
                 f"verdict(s), {vd.get('n_open_watch')} open watch.")
        L.append("")
        vrows = [{
            "sym": r["sym"], "verdict": r["verdict"],
            "date": r["verdict_date"], "days": r.get("days"),
            "ret→date %": _r2(r.get("ret_to_date_pct")),
            "fwd matured": (", ".join(f"{k} {_r2(vv)}"
                                      for k, vv in
                                      (r.get("fwd_matured") or {}).items())
                             or "—"),
            "watch triggers": (
                "price≤" + str((r["watch_triggers"] or {}).get(
                    "price_below"))
                if (r.get("watch_triggers") or {}).get("price_below")
                else (f"{(r['watch_triggers'] or {}).get('n_peers')}"
                      " peer-earnings watchers"
                      if (r.get("watch_triggers") or {}).get("n_peers")
                      else "—")),
        } for r in vd.get("rows") or []]
        L.append(_md_table(vrows, [("sym", "sym"), ("verdict", "verdict"),
                                   ("date", "verdict date"),
                                   ("days", "days"),
                                   ("ret→date %", "ret→date %"),
                                   ("fwd matured", "+3/6/12m matured"),
                                   ("watch triggers", "watch trigger")]))
        L.append("")
        L.append(f"_{vd.get('note')}._")
    L.append("")

    # ---- section 4: kill / promotion ----
    L.append("## 4. Kill / promotion status")
    L.append("")
    krows = [{"variant": r["variant"], "pre-registered bar": r["bar"],
              "progress": r["progress"],
              "distance": r["distance"]}
             for r in sb.get("kill_promotion") or []]
    L.append(_md_table(krows, [("variant", "variant"),
                               ("pre-registered bar", "bar"),
                               ("progress", "progress"),
                               ("distance", "distance")]))
    L.append("")
    reg = sb.get("registry") or {}
    if reg:
        L.append("Strategy registry (`strategy-registry.json`): "
                 + ", ".join(f"{k}={v.get('status')}"
                             + (f"({v['decision']})"
                                if v.get("decision") else "")
                             for k, v in sorted(reg.items())))
        L.append("")

    # ---- section 5: method ----
    L.append("## 5. Method & caveats")
    L.append("")
    for m in sb.get("method") or []:
        L.append(f"- {m}")
    L.append("")
    L.append("### Scheduling")
    L.append("")
    L.append("Wired 2026-12-15 as `vi-scoreboard-weekly` "
             "(docs/ssot/infrastructure/ssot.jobs.yml): Sunday 08:00 "
             "Asia/Bangkok on tony_dell — after vi-us-paper-refresh "
             "(Sun 06:30) and the daily 07:45 trading-shadow-alerts "
             "run. Exec `python3 scripts/trading/vi/vi-scoreboard.py` + "
             "vi-scoreboard-commit.sh pathspec-commit of "
             "docs/reports/vi-scoreboard-* (vi-paper-commit.sh twin). "
             "Runbook: docs/ssot/jobs/trading/"
             "2026-12-15-vi-scoreboard-weekly.yml.")
    L.append("")
    return "\n".join(L)


def _checkout_role(root: Path) -> str:
    import subprocess
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            gdir = Path(r.stdout.strip())
            if not gdir.is_absolute():
                gdir = (root / gdir).resolve()
            rf = gdir / "chaba-role"
            if rf.exists():
                return rf.read_text().strip()
    except Exception:
        pass
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", default=None,
                    help="report date tag (default: today, local)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--set-dir", default=str(PAPER_DIRS["set-eval"]))
    ap.add_argument("--gold-dir", default=str(PAPER_DIRS["gold-eval"]))
    ap.add_argument("--no-gold", action="store_true",
                    help="skip ~/gold-eval/paper (adjacent program)")
    ap.add_argument("--json-only", action="store_true")
    args = ap.parse_args()

    tag = args.date or date.today().isoformat()
    sb = build_scoreboard(Path(args.set_dir).expanduser(),
                          Path(args.gold_dir).expanduser(),
                          not args.no_gold)
    sb["date"] = tag

    if args.out_dir is not None:
        out_dir = Path(args.out_dir)
    elif _checkout_role(REPO) in ("exec", "readonly", "job"):
        out_dir = REPO / "reports"
    else:
        out_dir = REPORTS
    out_dir.mkdir(parents=True, exist_ok=True)
    js_path = out_dir / f"vi-scoreboard-{tag}.json"
    md_path = out_dir / f"vi-scoreboard-{tag}.md"
    js_path.write_text(json.dumps(sb, indent=1, default=str) + "\n")
    if not args.json_only:
        md_path.write_text(render_md(sb) + "\n")
    print(f"wrote {js_path}" + ("" if args.json_only else f" + {md_path}"))
    print(sb["headline"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
