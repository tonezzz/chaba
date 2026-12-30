#!/usr/bin/env python3
"""Daily trading loop — Phase 1: pre-open brief + post-close reconcile,
Phase 2: intraday tracking.

Card daily-trading-loop-pre-open-opportunitie-726e7d (Tony directive
2026-12-16): 'generate top investment opportunities (what, when, why,
methods) before and after each market open, analyze reality while it's
going on, summarize when closed — evaluate/benchmark our god/strategies,
close the loop as we learn.' Phase 2 card
daily-trading-loop-phase-2-intraday-trac-d39c3e (OPS-2640).

Orchestration layer ON TOP of trading-shadow-alerts (shadow_alerts.py),
which stays the single writer of signal-transition journal records
(entry/exit) and staged alerts. This script adds the daily loop:

  brief      ~08:45 ICT — after shadow-alerts' 07:45 state refresh,
             before the 09:30 SET pre-open. For every active registry
             strategy/god (status incubate-paper|candidate) emit a
             structured 'plan' record {what, when, why (which
             conditioners fired), method, invalidation} into the shared
             opportunity journal, publish the consolidated brief via
             board-api /publish (kind=milestone -> board comms +
             DevNestHA project topic + json ledger), and post ONE
             consolidated market message to the ChabaGold Telegram
             group — market_chart PNG photo-with-caption carrying the
             brief card + the 07:20 buy-zone screen digest + a news
             section from the wiki-market-news-digest leaf (card
             tg-market-brief-consolidation). The message is the day's
             market-thread anchor: track + reconcile replies chain
             under it (reply_parameters; the 'market' forum topic once
             ChabaGold Topics are enabled). NO-OP days are explicit
             plans ('flat — regime gate'), never silence.

             Two-tier brief (V2, card
             trading-tg-report-trendline-integration): the TG + /publish
             body is the <=8-line card from brief_card_text — one
             plain-language regime sentence, only actionable/non-flat
             plans expanded, flats collapsed to a count + journal
             link. The full 4-line-per-strategy detail stays in the
             wiki journal 'Daily plan' table, the reconcile body, and
             loop_state.briefs[day].full_body. Generic rule plans (V1):
             any active registry strategy declaring
             plan:{cadence,gate_inputs,entry_text,exit_text,
             review_note} gets a mechanical plan_declared record —
             no bespoke plan_<sid> needed (trendline Gods OPS-2660).

  reconcile  ~17:30 ICT — after collect_set_intraday's 17:15 run lands
             today's 1h bars. Mark open journal episodes at today's
             close (set_intraday archive -> EOD fallback -> stored
             mark), re-check each morning plan against post-close
             conditioner state (today's index closes overlaid onto the
             EOD regime inputs), append one 'reconcile' record per day
             carrying the per-strategy scoreboard snapshot (hit rate,
             mean net vs benchmark, outcome/attribution classes),
             refresh the wiki journal page, and publish a milestone
             ONLY on material deviation — quiet days stay
             journal+wiki+ChabaGold only.

  track      ~12:45 + ~16:00 ICT (Phase 2) — while the session is live,
             mark every open plan position vs plan: fill quality vs the
             assumed price (plan-bridge entries vs the pre-fill EOD
             close), unrealized P&L vs entry, and invalidation hits
             (bridge exit rules, plan conditioners that can flip
             intraday). The set_intraday archive only refreshes at
             17:15, so track tops up JUST the tracked names + SET/MAI
             through collect_set_intraday's own fetch/merge (same
             append/dedupe convention). Every check appends a
             kind=track journal record + marks.jsonl rows; ChabaGold TG
             and /publish fire ONLY on material deviation AND only when
             the material set changes (episode-scoped throttle in
             loop_state.json) — quiet checks never heartbeat.

Phase 3 (weekly learning digest) is deliberately not in this file yet —
the journal schema and state layout leave room for it.

v2 (card daily-trading-loop-v2-shadow-book-for-ga-2518e8, Phase-1
review gaps):

  shadow book  each reconcile marks what each regime-gated strategy
               WOULD hold without its gate — counterfactual books in
               loop_state.json, journal kind=shadow-position snapshots
               daily. sector-mom12 tracks the UNGATED top-tercile
               fine-sector book (ledger `groups` picks + PIT members +
               set_pit_stocks/set_intraday marks); mai-dual-momentum
               tracks always-long MAI (the opportunity cost of flat).
               kind=shadow-position stays OUTSIDE the position family
               so the real scoreboard is never contaminated.
  plan bridge  a non-flat plan registers a pending hypothetical entry
               in loop_state; the next reconcile fills it at that
               session's first 1h-bar open (set_intraday/<sym>_bk_1h.csv)
               and marks/exits it like a real position — execution
               realism vs the close-fill convention, cost 0.15%/side.
  triggers     every brief carries distance-to-trigger lines: the SET
               % move that flips mom6/regime6m, days to the next
               month-end rebalance, per-strategy gate value vs
               threshold and what would un-gate it.

Advisory/paper only — there is no order path anywhere in this file.

State (runtime, shared dir with shadow-alerts, default
~/set-eval/shadow-alerts):
  journal.jsonl   append-only trading-opportunity-journal records —
                  kind=plan (one per active strategy per day),
                  kind=reconcile (one per day, scoreboard snapshot) and
                  kind=shadow-position (v2 counterfactual book snapshots
                  + plan-bridge episodes — never real positions)
  marks.jsonl     append-only daily marks {date, strategy_id, ticker,
                  close, source} — latest mark per (sid,ticker) wins;
                  shadow_alerts overlays these onto its EOD panel marks
                  so the wiki 'last' column never regresses
  loop_state.json this job's own state — state.json remains
                  shadow-alerts-owned. v2 adds shadow_book{} (counter-
                  factual NAV/groups/member marks) and bridge_pending{}
                  (plan->paper hypothetical entries awaiting a fill);
                  Phase 2 adds track{} (per-slot summaries + the
                  episode-scoped alert throttle signature)

Run:
  .venv/bin/python experiments/trading-strategy-eval/daily_loop.py \
      brief|reconcile|track [--slot midday|close] --data <gold-lab data dir> \
      --state-dir ~/set-eval/shadow-alerts [--dry-run] [--no-publish] \
      [--no-wiki] [--no-tg]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import shadow_alerts as sa  # noqa: E402  (brings sw + journal/publish/wiki helpers)
import collect_set_intraday as csi  # noqa: E402  (1h fetch/merge for track)
import registry_milestones as rm  # noqa: E402  (registry diff -> TG milestones)

sw = sa.sw
LIVE = sa.LIVE

LOOP_STATE_SCHEMA = "trading-daily-loop-state/v1"
LOOP_DAEMON = "trading-daily-loop"
PROGRAM_CARD = sa.PROGRAM_CARD
TG_PROJECT = sa.TG_PROJECT
WIKI_JOURNAL_URL = sa.WIKI_JOURNAL_URL

# Registry statuses that get a daily plan. dead/retire/reject are
# excluded — retired strategies keep provenance but no live intent.
# Shared with shadow_alerts.ALERT_STATUSES (same active set drives the
# transition-alert roster there).
ACTIVE_STATUSES = sa.ALERT_STATUSES

# SET session anchors (session_intraday_baseline.py verified calendar,
# ICT=UTC+7): pre-open 09:30, continuous open ~10:00, lunch 12:30-13:30,
# afternoon ~14:30, close auction 16:30-16:40.
SESSION = {"preopen": "09:30", "open": "~10:00", "lunch": "12:30-13:30",
           "pm": "~14:30", "close_auction": "16:30-16:40"}

# Benchmark series per strategy for scoreboard excess-return math.
# None -> no benchmark comparison (selection/monitor strategies).
BENCH_CSV = {
    "mai-dual-momentum": "mai.csv",
    "neglect-liquidity": "set100.csv",
    "liquidity-gated-momentum": "set100.csv",
    "sector-mom12": "set.csv",
    "sector-mom12-ls": "set.csv",
    "set-daily-gainer-ls": "set.csv",
    "vi-quality-value": None,
    "session-intraday": None,
    # multi-leg index signal — no single benchmark; per-leg episodes
    # score net-of-cost without a bench overlay
    "trend-donchian-index": None,
}

# exit_reason -> (outcome class, attribution note) for the scoreboard.
ATTRIBUTION = {
    "rebalance-drop": ("signal", "signal exit per frozen rules"),
    "sma200/momentum-exit": ("signal", "signal exit per frozen rules"),
    "strategy-retired": ("invalidated", "administrative retire — "
                                    "unscored tombstone"),
    "missing-close": ("invalidated", "unmarkable series — data gap"),
    "regime-flip": ("regime-flip", "position flattened by regime gate"),
    "donchian-low-break": ("signal", "signal exit per frozen "
                                      "Donchian rules"),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ict_today() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=7)
            ).date().isoformat()


def _pct(x, nd=1) -> str:
    """fraction -> signed percent string ('+5.2%'); '—' on missing."""
    try:
        if x is None or (isinstance(x, float) and not np.isfinite(x)):
            return "—"
        return f"{float(x) * 100:+.{nd}f}%"
    except (TypeError, ValueError):
        return "—"


def _pp(x, nd=1) -> str:
    """percentage points -> signed string ('+5.2pp'); '—' on missing."""
    try:
        if x is None:
            return "—"
        return f"{float(x):+.{nd}f}pp"
    except (TypeError, ValueError):
        return "—"


# --- loop state -----------------------------------------------------------------

def load_loop_state(state_dir: Path) -> dict:
    p = state_dir / "loop_state.json"
    if p.exists():
        try:
            st = json.loads(p.read_text())
            if st.get("schema") == LOOP_STATE_SCHEMA:
                return st
        except (OSError, ValueError):
            pass
    return {"schema": LOOP_STATE_SCHEMA, "created_at": _now_iso(),
            "briefs": {}, "reconciles": {}}


def save_loop_state(state_dir: Path, st: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "loop_state.json.tmp"
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(state_dir / "loop_state.json")


# --- regime inputs ---------------------------------------------------------------

def _close_series(path: Path) -> pd.Series:
    df = pd.read_csv(path, parse_dates=["date"])
    return df.set_index("date")["close"].astype(float).sort_index()


def regime_inputs(data_dir: Path) -> dict:
    """Shared conditioner/regime snapshot for the brief.

    SET mom6 (126 trading days), SET trailing-6m monthly regime (the
    sector-mom12 gate convention — month-end marks only), USDTHB mom6m
    and MAI dual-momentum conditioners — all from the same frozen CSVs
    the engines use."""
    data_dir = Path(data_dir)
    out = {"as_of": None, "errors": []}
    try:
        setc = _close_series(data_dir / "set.csv")
        mom6 = float(setc.pct_change(sw.MOM_N).iloc[-1])
        me = setc.resample("ME").last().dropna()
        regime6m = (float(me.iloc[-1] / me.iloc[-7] - 1)
                    if len(me) >= 7 else None)
        out["set"] = {"close": float(setc.iloc[-1]),
                      "as_of": str(setc.index[-1].date()),
                      "mom6_126d": mom6, "regime6m": regime6m}
    except Exception as e:
        out["errors"].append(f"set.csv: {e}")
        out["set"] = {}
    try:
        mai = sw.load_mai(data_dir)
        last = mai.iloc[-1]
        out["mai"] = {"px": float(last["px"]),
                      "sma200": float(last["sma200"]),
                      "mom6m": float(last["mom6m"]),
                      "thb_mom6m": float(last["thb_mom6m"]),
                      "dist_sma200": float(last["px"] / last["sma200"] - 1),
                      "as_of": str(mai.index[-1].date())}
    except Exception as e:
        out["errors"].append(f"mai/usd_thb: {e}")
        out["mai"] = {}
    try:
        # trend-donchian-index (T4) live signal — frozen T1 Donchian
        # state per index leg at the last EOD close (shadow_alerts'
        # adapter owns the transition journal; this is the brief's
        # conditioner snapshot).
        out["donchian_index"] = sa.donchian_index_signal(data_dir)
    except Exception as e:
        out["errors"].append(f"donchian_index: {e}")
        out["donchian_index"] = {}
    dates = [v.get("as_of") for v in (out.get("set") or {},
                                      out.get("mai") or {})
             if isinstance(v, dict)]
    out["as_of"] = min(dates) if dates else None
    return out


def regime_postclose(data_dir: Path, day: str) -> dict:
    """EOD regime inputs extended with today's index closes from the
    set_intraday archive — the reconcile-time reality check.

    set.mom6_126d and the MAI conditioners are recomputed with today's
    close appended; regime6m stays on the month-end convention (today's
    partial month is not a month-end mark); USDTHB has no intraday feed
    so thb_mom6m remains the last EOD value (noted, not silently stale).
    """
    base = regime_inputs(data_dir)
    intraday = Path(data_dir) / "set_intraday"
    set_today, _ = _intraday_close(intraday, "SET", day)
    mai_today, _ = _intraday_close(intraday, "MAI", day)
    if set_today is not None:
        try:
            setc = _close_series(Path(data_dir) / "set.csv")
            ext = pd.concat([setc, pd.Series(
                [set_today], index=[pd.Timestamp(day)])]).sort_index()
            ext = ext[~ext.index.duplicated(keep="last")]
            base.setdefault("set", {}).update({
                "close": float(ext.iloc[-1]),
                "as_of": day, "close_source": "set_intraday_1h",
                "mom6_126d": float(ext.pct_change(sw.MOM_N).iloc[-1])})
        except Exception as e:
            base.setdefault("errors", []).append(f"set postclose: {e}")
    if mai_today is not None:
        try:
            mai = sw.load_mai(data_dir)
            px = pd.concat([mai["px"], pd.Series(
                [mai_today], index=[pd.Timestamp(day)])])
            px = px[~px.index.duplicated(keep="last")].sort_index()
            sma = float(px.rolling(sw.SMA_N).mean().iloc[-1])
            base.setdefault("mai", {}).update({
                "px": float(px.iloc[-1]), "sma200": sma,
                "mom6m": float(px.pct_change(sw.MOM_N).iloc[-1]),
                "dist_sma200": float(px.iloc[-1] / sma - 1),
                "as_of": day, "close_source": "set_intraday_1h",
                "thb_mom6m_note": "USDTHB EOD only — no intraday feed"})
        except Exception as e:
            base.setdefault("errors", []).append(f"mai postclose: {e}")
    # Donchian index legs: overlay today's 1h-archive closes onto each
    # leg's series and re-run the frozen state machine — the reconcile/
    # track-time reality check for trend-donchian-index transitions.
    try:
        legs_ov = {}
        for leg, tk in sa.DONCHIAN_LEG_TICKER.items():
            px, _ = _intraday_close(intraday, tk, day)
            if px is not None:
                legs_ov[leg] = {"date": day, "close": px}
        if legs_ov:
            base["donchian_index"] = sa.donchian_index_signal(
                data_dir, overlay=legs_ov)
            for leg in legs_ov:
                s = (base.get("donchian_index") or {}).get(leg) or {}
                s["close_source"] = "set_intraday_1h"
    except Exception as e:
        base.setdefault("errors", []).append(f"donchian postclose: {e}")
    return base


# --- intraday / EOD marks ---------------------------------------------------------

def _ict_date_of_ts(ts) -> str:
    return (datetime.fromtimestamp(float(ts), tz=timezone.utc)
            + timedelta(hours=7)).date().isoformat()


def _intraday_symbol(ticker: str) -> str:
    """journal ticker -> set_intraday filename stem.

    'MOSHI' -> 'moshi_bk'; 'MAI' -> 'mai_bk' (the collector stores
    ^MAI.BK as mai_bk_*)."""
    sym = str(ticker).upper().lstrip("^").replace(".", "_")
    if not sym.endswith("_BK"):
        sym += "_BK"
    return sym.lower()


def _intraday_close(intraday_dir: Path, ticker: str,
                    day: str) -> tuple[float | None, str | None]:
    """Close for a SET ticker from the set_intraday 1h archive — last bar
    whose ICT date == day. (None, None) when unavailable."""
    if not intraday_dir or not Path(intraday_dir).exists():
        return None, None
    f = Path(intraday_dir) / f"{_intraday_symbol(ticker)}_1h.csv"
    if not f.exists():
        return None, None
    try:
        df = pd.read_csv(f)
        df["d"] = [_ict_date_of_ts(t) for t in df["ts"]]
        day_rows = df[df["d"] == day]
        if day_rows.empty:
            return None, None
        return float(day_rows.iloc[-1]["close"]), "set_intraday_1h"
    except Exception:
        return None, None


def eod_marks_for_positions(records: list[dict], data_dir: Path) -> dict:
    """EOD-panel marks {(sid,ticker): close} for open positions — cheap
    per-file reads (set100_stocks/<T>.csv, set50 fallback, mai.csv for
    MAI), no full panel load."""
    folded = sa._fold_journal(records)
    data_dir = Path(data_dir)
    marks = {}
    for r in folded:
        if r.get("status") != "open":
            continue
        sid, tk = r.get("strategy_id"), r.get("ticker")
        if not sid or not tk:
            continue
        px = sa.eod_mark(data_dir, tk)
        if px is not None:
            marks[(sid, tk)] = px
    return marks


def collect_marks(state_dir: Path, records: list[dict], data_dir: Path,
                  day: str) -> tuple[dict, list[dict]]:
    """Mark every open journal position. Source priority:
    set_intraday today-bar -> EOD last close -> stored mark -> unmarked.
    Returns (marks {(sid,ticker): px}, mark_records for marks.jsonl)."""
    folded = sa._fold_journal(records)
    intraday_dir = Path(data_dir) / "set_intraday"
    stored = sa.marks_latest(state_dir)
    marks: dict = {}
    mark_records: list[dict] = []
    for r in folded:
        if r.get("status") != "open":
            continue
        sid, tk = r.get("strategy_id"), r.get("ticker")
        if not sid or not tk:
            continue
        rec = {"date": day, "strategy_id": sid, "ticker": tk}
        px, src = _intraday_close(intraday_dir, tk, day)
        if px is None:
            px = sa.eod_mark(Path(data_dir), tk)
            src = "eod" if px is not None else None
        if px is None:
            st = stored.get((sid, tk))
            if st and st.get("close") is not None:
                px = float(st["close"])
                src = "stored:" + str(st.get("source"))
        rec["source"] = src or "unmarked"
        rec["close"] = px
        if px is not None:
            marks[(sid, tk)] = px
        mark_records.append(rec)
    return marks, mark_records


# --- strategy plan builders ---------------------------------------------------------

def _open_positions(folded: list[dict], sid: str) -> list[str]:
    return [r.get("journal_id") for r in folded
            if r.get("strategy_id") == sid and r.get("status") == "open"
            and r.get("kind") in ("entry", "exit", "position")
            and r.get("journal_id")]


def _plan(sid, defn, what, when, why, invalidation, conditioners,
          positions, notes=None, bridge=None):
    return {"strategy_id": sid, "god": defn.get("name") or sid,
            "horizon": defn.get("primary_horizon"),
            "what": what, "when": when, "why": why,
            "method": sid, "invalidation": invalidation,
            "conditioners": conditioners, "positions": positions,
            "notes": notes or [], "bridge": bridge}


def plan_mai_dual_momentum(defn, strat_state, regime, folded):
    sid = defn["id"]
    mai = regime.get("mai") or {}
    pos = (strat_state or {}).get("pos") or "FLAT"
    cond = {"mom6m_mai": mai.get("mom6m"),
            "mom6m_usdthb": mai.get("thb_mom6m"),
            "px_vs_sma200": mai.get("dist_sma200")}
    entry_armed = (mai.get("mom6m") or -1) > 0 and \
        (mai.get("thb_mom6m") or 1) < 0
    if pos == "LONG":
        return _plan(
            sid, defn,
            "hold MAI long (paper/advisory — no executable proxy yet)",
            "evaluated at each close; exit effective next session",
            f"dual-momentum entry fired earlier; MAI {mai.get('px')} "
            f"vs SMA200 {mai.get('sma200')} "
            f"({_pct(mai.get('dist_sma200'))})",
            f"MAI close < SMA200 ({mai.get('sma200')}) -> exit",
            cond, _open_positions(folded, sid),
            ["signal-quality only; proxy study found no adequate "
             "tradable instrument (executable_proxy verdict)"],
            bridge={"instrument": "MAI", "side": "long",
                    "exit_rule": "px<sma200",
                    "fill": "next-session first 1h-bar open"})
    armed = "ENTRY CONDITION MET — go-long signal expected" \
        if entry_armed else \
        f"entry needs mom6m(MAI)>0 AND mom6m(USDTHB)<0 — now " \
        f"{_pct(mai.get('mom6m'))} / {_pct(mai.get('thb_mom6m'))}"
    return _plan(
        sid, defn, "stay flat", "evaluated at each close",
        armed, "n/a while flat — the dual-momentum entry IS the trigger",
        cond, _open_positions(folded, sid))


def _set_regime_up(regime) -> bool | None:
    v = (regime.get("set") or {}).get("regime6m")
    return None if v is None else bool(v > 0)


def plan_sector_mom12(defn, strat_state, regime, folded, ledger_tail):
    sid = defn["id"]
    # authoritative gate = last mark-only ledger row (produced by the
    # set-sector-paper job with the frozen convention); the recomputed
    # regime6m is context/fallback only.
    ledger_up = (ledger_tail or {}).get("regime_up")
    up = bool(ledger_up) if ledger_up is not None else _set_regime_up(regime)
    groups = (ledger_tail or {}).get("groups") or ""
    invested = (ledger_tail or {}).get("invested")
    led_date = (ledger_tail or {}).get("date")
    reg6 = (regime.get("set") or {}).get("regime6m")
    gate_src = f"ledger {led_date}" if ledger_up is not None else \
        "recomputed SET month-end marks"
    if up:
        what = (f"hold top-tercile sector book ({groups}) — mark-only, "
                "not a tradable instrument") if groups else \
            "hold top-tercile sector book — mark-only"
        why = f"regime gate UP per {gate_src} " \
              f"(SET trailing-6m {_pct(reg6)})"
    elif up is False:
        what = "flat — regime gate down"
        why = f"regime gate DOWN per {gate_src} " \
              f"(SET trailing-6m {_pct(reg6)})"
    else:
        what, why = "gate state unknown — SET series missing", "n/a"
    return _plan(
        sid, defn, what,
        "next rebalance 2026-12-31 month-end (if a trading day); gate "
        "re-checked at each month-end",
        why, "SET trailing-6m <= 0 at a month-end -> flat following month",
        {"set_regime6m": reg6, "ledger_invested": invested,
         "ledger_regime_up": ledger_up, "ledger_date": led_date},
        _open_positions(folded, sid),
        ["mark-only sector-level ledger; execution mapping undecided",
         "frozen holdout 2026-12-14 -> 2027-03-31"])


def plan_regime_gated_daily(defn, strat_state, regime, folded):
    """set-daily-gainer-ls — candidate, gate = SET trailing-126d > 0."""
    sid = defn["id"]
    mom6 = (regime.get("set") or {}).get("mom6_126d")
    up = None if mom6 is None else bool(mom6 > 0)
    if up is True:
        what = ("armed — scan for >=+3% daily gainers each close "
                "(1-day hold only)")
        why = f"SET mom6 {_pct(mom6)} -> regime gate UP"
    elif up is False:
        what = "flat — regime gate down"
        why = f"SET mom6 {_pct(mom6)} -> regime gate DOWN"
    else:
        what, why = "gate state unknown — SET series missing", "n/a"
    return _plan(
        sid, defn, what, "each close while gate is up",
        why, "SET trailing-126d <= 0 -> flat",
        {"set_mom6_126d": mom6}, _open_positions(folded, sid),
        ["candidate — no live paper ledger; short-leg borrow "
         "feasibility unproven"])


def plan_regime_gated_monthly(defn, strat_state, regime, folded):
    """sector-mom12-ls — candidate LS variant, same regime gate."""
    sid = defn["id"]
    up = _set_regime_up(regime)
    reg6 = (regime.get("set") or {}).get("regime6m")
    gate = "UP" if up else "DOWN" if up is False else "?"
    return _plan(
        sid, defn,
        "monitor only — dollar-neutral LS variant; mark-only v2 ledger "
        "wired 2026-12-18 (set-sector-paper job, ledger_ls_*_lsv2.csv), "
        "forward OOS accumulating",
        "monthly, alongside sector-mom12",
        f"SET trailing-6m {_pct(reg6)} -> gate {gate}",
        "same regime6m gate as sector-mom12",
        {"set_regime6m": reg6}, _open_positions(folded, sid),
        ["v2 rules: cover-on-demotion + real SBL borrow + CA-exclusion; "
         "Sharpe ~par with LO in-sample (0.53 vs 0.55), maxDD better"])


def plan_vi_quality_value(defn, strat_state, regime, folded):
    sid = defn["id"]
    return _plan(
        sid, defn,
        "no daily action — quarterly selector, not a timing trigger",
        "next quarterly refresh in the 2026-12-31 quarter-end window",
        "selection input (score>=60 & price<=0.77*IV); forward OOS "
        "accumulating via vi-paper ledger since 2026-12-13",
        "kill criteria: 2 consecutive refreshes trailing bench, or "
        "score-vs-forward Spearman <= 0 for 2+ refreshes",
        {}, _open_positions(folded, sid),
        ["TH paper book v1abs; PIT rescore bounds survivorship bias"])


def plan_session_intraday(defn, strat_state, regime, folded):
    sid = defn["id"]
    return _plan(
        sid, defn,
        "no live book — research candidate (H0 intraday)",
        "intraday windows; Phase-2 tracking lane",
        "eval1 2026-12-15: no setup survived the 30bp RT bar; only "
        "CAND-1 breadth-conditioned pm tilt remains a watch sub-signal",
        "n/a — discovery pass, forward re-run ~2027-01 is the OOS "
        "arbiter",
        {}, _open_positions(folded, sid),
        ["set_intraday archive accumulating 5m/15m/1h forward"])


def _donchian_ticker(leg: str) -> str:
    return sa.DONCHIAN_LEG_TICKER.get(leg, leg)


def _donchian_leg_snapshot(s: dict) -> dict:
    """Compact per-leg conditioner snapshot for plan journal detail —
    never the heavy trades list."""
    lt = s.get("last_trade") or {}
    return {"state": s.get("state"), "cell": s.get("cell"),
            "close": s.get("close"), "as_of": s.get("as_of"),
            "entry_trigger": s.get("entry_trigger"),
            "exit_trigger": s.get("exit_trigger"),
            "dist_to_channel": s.get("dist_to_channel"),
            "entry_date": s.get("entry_date"),
            "last_trade": ({"date": lt.get("date"),
                            "side": lt.get("side"),
                            "px": lt.get("px")} if lt else None)}


def plan_trend_donchian_index(defn, strat_state, regime, folded):
    """trend-donchian-index (T4) — first trendline God with a live
    signal adapter (card trading-trendline-live-signal-adapters).

    State comes from regime_inputs' frozen-engine snapshot
    (sa.donchian_index_signal — trendline_eval.donchian_position
    verbatim, full-history state machine, causal indicators). A leg
    'transition' is self-dating: the engine's last trade landed on the
    last evaluated close, so no dependence on shadow-alerts state."""
    sid = defn["id"]
    sig = regime.get("donchian_index") or {}
    legs = {leg: s for leg, s in sig.items()
            if isinstance(s, dict) and s.get("state") in ("flat", "long")}
    if not legs:
        return _plan(
            sid, defn,
            "monitor — Donchian signal unavailable (index CSVs missing)",
            "n/a", "signal inputs missing", "n/a", {},
            _open_positions(folded, sid),
            ["check data dir has set50.csv/set100.csv/mai.csv"])

    long_legs = [l for l, s in legs.items() if s["state"] == "long"]

    def _fresh(leg, side):
        lt = legs[leg].get("last_trade") or {}
        return lt.get("side") == side and lt.get("date") == \
            legs[leg].get("as_of")

    entered = [l for l in long_legs if _fresh(l, "BUY")]
    exited = [l for l, s in legs.items()
              if s["state"] == "flat" and _fresh(l, "SELL")]

    parts = []
    for l in entered:
        s = legs[l]
        parts.append(
            f"ENTER — {_donchian_ticker(l)} close {s.get('close')} > "
            f"prior {s.get('entry_n')}-day high {s.get('entry_trigger')}")
    for l in exited:
        s = legs[l]
        parts.append(
            f"EXIT — {_donchian_ticker(l)} close {s.get('close')} < "
            f"prior {s.get('exit_m')}-day low {s.get('exit_trigger')}")
    holding = [l for l in long_legs if l not in entered]
    if holding:
        parts.append(
            "LONG " + "+".join(_donchian_ticker(l) for l in holding)
            + " — hold; 20d-low exits armed")
    if not parts:
        parts.append("flat — monitor")
    elif not long_legs:
        parts.append("all legs flat — monitor")
    what = "; ".join(parts)

    why_parts = []
    for l, s in legs.items():
        tk = _donchian_ticker(l)
        if s["state"] == "long":
            why_parts.append(
                f"{tk} long since {s.get('entry_date') or '?'}; close "
                f"{s.get('close')} vs 20d-low exit "
                f"{s.get('exit_trigger')}")
        else:
            why_parts.append(
                f"{tk} flat; close {s.get('close')} vs 120d-high entry "
                f"{s.get('entry_trigger')}")
    why = "; ".join(why_parts)

    if long_legs:
        invalidation = "; ".join(
            f"{_donchian_ticker(l)} close < prior 20d low "
            f"{legs[l].get('exit_trigger')} -> flat"
            for l in long_legs)
    else:
        invalidation = ("n/a while all legs flat — the Donchian "
                        "breakout IS the trigger")

    cond = {"donchian_legs": {l: _donchian_leg_snapshot(s)
                              for l, s in legs.items()}}
    return _plan(
        sid, defn, what, PLAN_CADENCE_WHEN["daily-close"], why,
        invalidation, cond, _open_positions(folded, sid),
        ["index legs are price-return signal-quality/benchmark "
         "expressions — not independently tradable (registry)",
         "canonical live cell n120-donchian-low-20 on all 3 legs; "
         "scored grid n{55,120} x {low10,low20,atr3} stays in the "
         "registry — this adapter is visibility, not a scored claim",
         "forward holdout 2026-12-19 -> 2027-06-30 accrues by "
         "retrospective re-score",
         "no plan-bridge: index legs untradable + exit level is a "
         "trailing channel, not a fixed rule"])


# Cadence -> plain 'when' text for registry-declared rule plans
# (plan:{cadence,gate_inputs,entry_text,exit_text,review_note}).
PLAN_CADENCE_WHEN = {
    "daily-close": "signal evaluated at each close; any transition "
                   "effective from the next session",
    "monthly": "evaluated at each month-end rebalance",
    "quarterly": "evaluated at each quarter-end refresh",
    "intraday": "evaluated on intraday windows (Phase-2 track lane)",
}


def plan_declared(defn, strat_state, regime, folded):
    """Generic rule-plan builder (card
    trading-tg-report-trendline-integration, V1): a registry strategy
    that declares plan:{cadence,gate_inputs,entry_text,exit_text,
    review_note} gets a mechanical daily plan with zero new Python —
    the trendline Gods (OPS-2660 T1-T4) ride this path. Rendered
    monitor-only by design: the declared rule is the contract, but
    live flat/armed state still needs a per-strategy signal adapter
    before the plan can say more than 'monitor'."""
    sid = defn["id"]
    spec = defn.get("plan") or {}
    cadence = str(spec.get("cadence") or "unspecified")
    gates = [str(g) for g in (spec.get("gate_inputs") or [])]
    entry = spec.get("entry_text") or "n/a"
    exit_ = spec.get("exit_text") or "n/a"
    review = spec.get("review_note") or ""
    notes = []
    if gates:
        notes.append("gate inputs: " + "; ".join(gates))
    if review:
        notes.append(review)
    return _plan(
        sid, defn,
        "monitor — declared rule plan (no live signal adapter)",
        PLAN_CADENCE_WHEN.get(cadence, f"cadence: {cadence}"),
        f"entry when {entry}",
        exit_,
        {"declared_cadence": cadence, "gate_inputs": gates},
        _open_positions(folded, sid),
        notes)


PLAN_BUILDERS = {
    "mai-dual-momentum": plan_mai_dual_momentum,
    "sector-mom12": plan_sector_mom12,
    "set-daily-gainer-ls": plan_regime_gated_daily,
    "sector-mom12-ls": plan_regime_gated_monthly,
    "vi-quality-value": plan_vi_quality_value,
    "session-intraday": plan_session_intraday,
    "trend-donchian-index": plan_trend_donchian_index,
}


def active_strategies(registry: dict) -> list[dict]:
    return [s for s in registry.get("strategies", [])
            if s.get("status") in ACTIVE_STATUSES]


def sector_ledger_tail() -> dict | None:
    """Last row of the sector-mom12 mark-only ledger (~/set-eval/paper)
    for current gate/groups context — never recomputes the ledger."""
    p = Path.home() / "set-eval" / "paper" / \
        "ledger_sector_sector-mom12_mom12_regime6m.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
        r = df.iloc[-1]
        return {"date": str(r.get("date")),
                "earn_month": str(r.get("earn_month")),
                "regime_up": int(r.get("regime_up") or 0),
                "invested": int(r.get("invested") or 0),
                "groups": str(r.get("groups") or "")}
    except Exception:
        return None


RADAR_SCAN_MAX_AGE_DAYS = 4  # anomaly scan is daily; tolerate weekends


def _radar_scan_groups() -> tuple[list[str], str] | None:
    """Top-tercile fine sectors from the freshest set-anomaly-scan
    report (docs/reports/set-anomaly-scan-*.json, recomputed daily)
    — the live mom12 ranking, vs the sector-mom12 ledger tail which
    only refreshes on ledger earn dates (OPS-3329). Returns
    (groups, scan_date) or None when missing/stale."""
    try:
        rdir = REPO_ROOT / "docs" / "reports"
        files = sorted(rdir.glob("set-anomaly-scan-*.json"))
        if not files:
            return None
        p = files[-1]
        m = re.search(r"set-anomaly-scan-(\d{4}-\d{2}-\d{2})\.json$",
                      p.name)
        if not m:
            return None
        age = (pd.Timestamp.now().normalize()
               - pd.Timestamp(m.group(1))).days
        if age > RADAR_SCAN_MAX_AGE_DAYS:
            return None
        d = json.loads(p.read_text())
        groups = [str(r["sector"]) for r in
                  d.get("sector_mom12_ranking") or []
                  if r.get("top_tercile") and r.get("sector")]
        return (groups, m.group(1)) if groups else None
    except Exception:
        return None


def _vi_score_map() -> dict:
    """{ticker: {'score', 'gate', 'date'}} — newest-wins merge across
    committed docs/reports/vi-score-*.json scorecards (phase-0 full
    runs + vi-score-incremental deltas). Missing/unreadable -> {}."""
    out: dict[str, tuple] = {}
    try:
        rdir = REPO_ROOT / "docs" / "reports"
        for p in sorted(rdir.glob("vi-score-*.json")):
            m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
            d8 = m.group(1) if m else ""
            try:
                d = json.loads(p.read_text())
            except Exception:
                continue
            for r in d.get("results") or []:
                sym = str(r.get("symbol") or "")
                if not sym:
                    continue
                tick = sym.split(".")[0]
                cur = out.get(tick)
                if cur and cur[0] >= d8:
                    continue
                out[tick] = (d8, {"score": r.get("score"),
                                  "gate": bool(r.get("gate"))})
    except Exception:
        pass
    return {t: v[1] for t, v in out.items()}


JUMP_SCORES_PATHS = [
    # shared data tier (OPS-3523): regenerated by
    # experiments/gold-thb-usd-causality/research/set_jump_hazard.py
    # phase-2; repo-local data/ is checked first so a future in-repo
    # refresh wins.
    "set_jump_risk_scores.csv",
    str(Path.home() / "CascadeProjects" / "chaba-data" /
        "gold-thb-usd-causality" / "data" /
        "set_jump_risk_scores.csv"),
]


def _jump_score_map(data_dir: Path | None = None) -> dict:
    """{symbol: {score, emp, streak, date}} — latest row per symbol from
    set_jump_risk_scores.csv (OPS-3331/3523). score_h5 is the model-
    selected h5 jump probability; emp/streak are the empirical
    component diagnostics. Missing file -> {} (radar degrades)."""
    out: dict[str, dict] = {}
    paths = []
    if data_dir is not None:
        paths.append(Path(data_dir) / JUMP_SCORES_PATHS[0])
    paths += [Path(p) for p in JUMP_SCORES_PATHS[1:]]
    for p in paths:
        if not p.exists():
            continue
        try:
            df = pd.read_csv(
                p, usecols=["date", "symbol", "score_h5",
                            "score_emp_h5", "streak_h5"])
            df = df.sort_values("date")
            last = df.groupby("symbol").tail(1)
            for _, r in last.iterrows():
                out[str(r["symbol"])] = {
                    "score": r.get("score_h5"),
                    "emp": r.get("score_emp_h5"),
                    "streak": r.get("streak_h5"),
                    "date": str(r.get("date"))}
            return out
        except Exception:
            continue
    return out


def _jump_tag(n: dict) -> str:
    """Compact jump-hazard suffix: ' j0.75' when elevated, ' j0.9!' at
    hot. Quiet scores (<0.5) stay silent to keep the line readable —
    the overlay flags risk, not safety."""
    j = n.get("jump") or {}
    s = j.get("score")
    if s is None:
        return ""
    try:
        s = float(s)
    except (TypeError, ValueError):
        return ""
    if s >= 0.8:
        return f" j{s:.2f}!"
    if s >= 0.6:
        return f" j{s:.2f}"
    return ""


# --- sector radar (card sector-potential-analysis-across-all-ton-2269f8,
# Tony 2026-12-25): sector-mom12 top-tercile fine sectors x SET screen
# buy-zone -> per-sector top picks with ladder+support bids. Advisory
# only — bids are mechanical levels off the screen EOD px, never orders.

RADAR_SUPPORT_DAYS = 20      # trading days for the support low
RADAR_MAX_PER_SECTOR = 2     # names shown per sector in the full body
RADAR_CARD_SECTORS = 3       # sectors condensed onto the TG card line
RADAR_BOOK_FILES = [         # VI books folded in as fallback candidates
    ("vi-th", "vi-paper-ledger.json"),
    ("vi-pilot", "vi-rank-pilot-ledger.json"),
]
REPO_ROOT = Path(__file__).resolve().parents[2]


def _radar_book_names() -> dict[str, str]:
    """{ticker: book_label} union of VI book holdings — vi-th
    positions keys 'XXX.BK', pilot holdings[].sym 'XXX.BK'. Missing
    or malformed ledgers degrade to {}."""
    out: dict[str, str] = {}
    for label, fname in RADAR_BOOK_FILES:
        try:
            d = json.loads(
                (REPO_ROOT / "docs" / "reports" / fname).read_text())
            if label == "vi-th":
                for k in (d.get("positions") or {}):
                    out[str(k).split(".")[0]] = label
            else:
                for h in d.get("holdings") or []:
                    s = str(h.get("sym") or "")
                    if s:
                        out[s.split(".")[0]] = label
        except Exception:
            continue
    return out


def _pit_tail_stats(path: Path) -> dict | None:
    """px/sma200/dist_sma/pos52/low20 from the tail of a
    set_pit_stocks CSV — the book-fallback quote source (screen
    universe only covers SET50+EXTRA). None on missing/thin data."""
    try:
        df = pd.read_csv(path).tail(260)
        c = pd.to_numeric(df["close"], errors="coerce").dropna()
        if len(c) < 60:
            return None
        px = float(c.iloc[-1])
        sma = float(c.tail(200).mean()) if len(c) >= 200 \
            else float(c.mean())
        lows = pd.to_numeric(df["low"], errors="coerce").dropna()
        highs = pd.to_numeric(df["high"], errors="coerce").dropna()
        w = df.tail(252)
        lo52 = pd.to_numeric(w["low"], errors="coerce").min()
        hi52 = pd.to_numeric(w["high"], errors="coerce").max()
        pos52 = ((px - lo52) / (hi52 - lo52)
                 if pd.notna(lo52) and pd.notna(hi52) and hi52 > lo52
                 else None)
        low20 = float(lows.tail(RADAR_SUPPORT_DAYS).min()) \
            if len(lows) else None
        return {"px": px, "sma200": sma,
                "dist_sma": (px / sma - 1) if sma else None,
                "pos52": pos52, "low20": low20,
                "zone": "ABOVE" if sma and px >= sma else "BELOW"}
    except Exception:
        return None


def _tail_col(path: Path, col: str, n: int) -> list[float]:
    """Last n numeric values of one CSV column — plain csv parse, no
    pandas cost for a ~20-ticker daily scan."""
    try:
        vals = []
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                v = r.get(col)
                if v not in (None, ""):
                    try:
                        vals.append(float(v))
                    except ValueError:
                        pass
        return vals[-n:]
    except Exception:
        return []


RADAR_BID_OFFSETS = (0.015, 0.02, 0.03)  # low/mid/high vol terciles


def _daily_vol(path: Path) -> float | None:
    """Stdev of daily close-to-close returns over the last ~60 bars —
    relative vol only (tercile-ranked across candidates), so no
    annualization needed. None when <20 returns."""
    c = _tail_col(path, "close", 61)
    if len(c) < 21:
        return None
    rets = [c[i] / c[i - 1] - 1 for i in range(1, len(c))
            if c[i - 1] > 0]
    if len(rets) < 20:
        return None
    m = sum(rets) / len(rets)
    return (sum((r - m) ** 2 for r in rets) / (len(rets) - 1)) ** 0.5


def _assign_bid_offsets(cands: list[dict]) -> None:
    """OPS-3340: scale the near-bid offset by realized-vol tercile —
    -1.5% low-vol / -2% mid / -3% high-vol. Study
    (docs/reports/limit-order-study-2026-12-25.md): fixed -3% bids fill
    only 14-22%/5d on low-vol names vs 55-65% on high-vol; ±1.5-2% is
    the expectation sweet spot. Sets bid_near/bid_deep in place;
    unknown vol falls to the middle offset."""
    vols = sorted(c["vol"] for c in cands if c.get("vol") is not None)
    t1 = vols[len(vols) // 3] if vols else None
    t2 = vols[2 * len(vols) // 3] if vols else None
    for c in cands:
        v = c.get("vol")
        k = (RADAR_BID_OFFSETS[0] if v is not None and t1 is not None
             and v <= t1 else
             RADAR_BID_OFFSETS[2] if v is not None and t2 is not None
             and v > t2 else RADAR_BID_OFFSETS[1])
        px = c["px"]
        c["bid_off"] = k
        c["bid_near"] = round(px * (1 - k), 2)
        deep = max(px * (1 - k - 0.01), c.get("low20") or 0) or None
        c["bid_deep"] = (round(min(c["bid_near"], deep), 2)
                         if deep else c["bid_near"])


def _apply_jump_bid_widening(cands: list[dict]) -> None:
    """OPS-3523: compose jump-hazard with the vol offset — names whose
    h5 jump score is elevated get a wider near-bid (>=0.75 -> 3%,
    >=0.6 -> 2.5%) because the score predicts move MAGNITUDE, so hi-
    jump names need deeper rungs to keep the same fill odds. Recomputes
    bid_near/bid_deep in place; quiet names untouched."""
    for c in cands:
        j = c.get("jump") or {}
        s = j.get("score")
        if s is None:
            continue
        try:
            s = float(s)
        except (TypeError, ValueError):
            continue
        k = 0.03 if s >= 0.75 else 0.025 if s >= 0.6 else None
        if k is None:
            continue
        px = c["px"]
        if k <= (c.get("bid_off") or 0):
            continue
        c["bid_off"] = k
        c["bid_near"] = round(px * (1 - k), 2)
        deep = max(px * (1 - k - 0.01), c.get("low20") or 0) or None
        c["bid_deep"] = (round(min(c["bid_near"], deep), 2)
                         if deep else c["bid_near"])


def _vi_tag(n: dict) -> str:
    """Compact vi-score suffix for radar names: ' s72' or ' s61g'
    (g = passed the score+MOS gate)."""
    v = n.get("vi") or {}
    s = v.get("score")
    if s is None:
        return ""
    try:
        return f" s{float(s):.0f}" + ("g" if v.get("gate") else "")
    except Exception:
        return ""


def sector_potential_block(data_dir: Path, ledger: dict | None,
                           regime: dict | None = None) -> dict | None:
    """Sector radar block for the daily brief.

    Top-tercile fine sectors come from the live sector-mom12 ledger
    tail (`groups`, e.g. ETRON|PETRO|ENERG|BANK|TOURISM). Candidates
    are SET-screen names (set50_stock_screen.json) whose fine sector
    (set_pit_sectors.csv) is in that tercile; BUY_ZONE names rank
    first, then pos52 desc (closest to 52w high = strongest); each
    pick carries its zone so non-buy-zone fallbacks stay honest.
    Bids (OPS-3340 vol-adjusted): near = px*(1-k) where k is the
    name's realized-vol tercile offset (1.5%/2%/3% low/mid/high),
    deep = max(px*(1-k-1%), 20d low) capped at near. Returns None on any missing input; the brief degrades
    silently rather than breaking on radar data."""
    try:
        scan = _radar_scan_groups()
        if scan:
            groups, groups_src = scan[0], f"anomaly-scan {scan[1]}"
        else:
            groups = [g for g in
                      str((ledger or {}).get("groups") or "")
                      .split("|") if g]
            groups_src = "ledger-tail"
        if not groups:
            return None
        data_dir = Path(data_dir)
        vi_map = _vi_score_map()
        jmap = _jump_score_map(data_dir)
        smap = {}
        with open(data_dir / "set_pit_sectors.csv", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("symbol") and r.get("sector"):
                    smap[r["symbol"]] = r["sector"]
        scr = json.loads(
            (data_dir / "set50_stock_screen.json").read_text())
        scr_date = scr.get("date")
        cands = []
        for s in scr.get("stocks") or []:
            t = s.get("t")
            if not t or s.get("px") is None:
                continue
            sec = smap.get(t)
            if sec not in groups:
                continue
            px = float(s["px"])
            px_path = data_dir / "set50_stocks" / f"{t}.csv"
            lows = _tail_col(px_path, "low", RADAR_SUPPORT_DAYS)
            low20 = min(lows) if lows else None
            cands.append({
                "t": t, "sector": sec, "px": px, "zone": s.get("zone"),
                "src": "screen",
                "pos52": s.get("pos52"), "dist_sma": s.get("dist_sma"),
                "low20": low20, "vol": _daily_vol(px_path),
                "vi": vi_map.get(t), "jump": jmap.get(t)})
        # v2 (OPS-3314): VI-book names outside the screen universe get
        # quotes/zone from the set_pit_stocks panel — coverage for
        # TOA/MEGA/ICHI/OSP/AMATA/AP/TTB/PRM etc.
        have = {c["t"] for c in cands}
        n_book = 0
        for t, blog in sorted(_radar_book_names().items()):
            sec = smap.get(t)
            if t in have or sec not in groups:
                continue
            st = _pit_tail_stats(
                data_dir / "set_pit_stocks" / f"{t}.csv")
            if not st:
                continue
            px = st["px"]
            px_path = data_dir / "set_pit_stocks" / f"{t}.csv"
            cands.append({
                "t": t, "sector": sec, "px": px, "zone": st["zone"],
                "src": blog, "pos52": st["pos52"],
                "dist_sma": st["dist_sma"], "low20": st["low20"],
                "vol": _daily_vol(px_path),
                "vi": vi_map.get(t), "jump": jmap.get(t)})
            n_book += 1
        _assign_bid_offsets(cands)
        _apply_jump_bid_widening(cands)
        by_sec: dict[str, list] = {}
        for c in cands:
            by_sec.setdefault(c["sector"], []).append(c)
        for sec in by_sec:
            by_sec[sec].sort(
                key=lambda c: (c.get("zone") != "BUY_ZONE",
                               -(c.get("pos52") or -1), c["t"]))
        picks = [{"sector": sec,
                  "names": by_sec[sec][:RADAR_MAX_PER_SECTOR]}
                 for sec in groups if sec in by_sec]
        reg = (regime or {}).get("set") or {}
        r6 = reg.get("regime6m")
        return {"screen_date": scr_date, "groups": groups,
                "groups_src": groups_src,
                "regime6m": r6,
                "counter_regime": (r6 is not None and r6 <= 0),
                "picks": picks,
                "no_candidate": [g for g in groups if g not in by_sec],
                "n_candidates": len(cands),
                "n_book_candidates": n_book,
                "screen_universe_note":
                    "screen names (SET50+EXTRA) + VI-book names priced "
                    "from set_pit_stocks panel; book px = last EOD "
                    "close, zone = vs own SMA200 (no screen BUY_ZONE "
                    "verdict outside the screen universe)"}
    except Exception:
        return None


# --- v2: shadow book + plan bridge + distance-to-trigger -------------------------
#
# kind="shadow-position" records are deliberately OUTSIDE the position
# family (entry/exit/position): _fold_journal keeps them as their own
# rows, collect_marks only picks up bridge positions (they carry a
# ticker), and compute_scoreboard never sees counterfactuals. Shadow
# state lives in loop_state.json — state.json stays shadow-alerts-owned.

SHADOW_COST = sw.COST_BASKET          # 0.15% — sf.COST convention
SHADOW_CARRY_DAYS = 10                # member-mark staleness (SET days)
PIT_CSV = "set_constituents_pit.csv"
SECTORS_CSV = "set_pit_sectors.csv"
PIT_STOCKS_SUB = "set_pit_stocks"
BRIDGE_MAX_PENDING_DAYS = 7

# Counterfactual books marked every reconcile. `variant` is the
# journal-visible label; the real strategy's gated ledger stays the
# scored record — these answer "what did flat cost / what would the
# ungated rule have done".
SHADOW_BOOKS = {
    "sector-mom12": {
        "variant": "ungated-regime6m",
        "desc": "top-tercile fine-sector book EW (group-balanced, "
                "members EW inside), NO regime6m gate — the ungated "
                "ledger variant of set-sector-paper",
    },
    "mai-dual-momentum": {
        "variant": "buyhold",
        "desc": "always-long MAI index — the opportunity cost of the "
                "strategy's flat periods",
    },
}


def _pit_intervals(data_dir: Path) -> dict:
    """{symbol: [(valid_from, valid_to), ...]} — union of SET50+SET100
    PIT membership intervals (set_constituents_pit.csv)."""
    p = Path(data_dir) / PIT_CSV
    out: dict[str, list] = {}
    if not p.exists():
        return out
    try:
        df = pd.read_csv(p, dtype=str)
    except Exception:
        return out
    for _, r in df.iterrows():
        if r.get("index") not in ("SET50", "SET100"):
            continue
        sym = str(r.get("symbol") or "").strip().upper()
        if not sym:
            continue
        out.setdefault(sym, []).append(
            (str(r.get("valid_from")), str(r.get("valid_to"))))
    return out


def _members_at(intervals: dict, datestr) -> set:
    ds = str(pd.Timestamp(datestr).date())
    return {s for s, ivs in intervals.items()
            if any(a <= ds <= b for a, b in ivs)}


def _sector_map(data_dir: Path) -> dict:
    """{symbol: fine sector} from set_pit_sectors.csv — current snapshot,
    the same bounded caveat the registered strategy carries."""
    p = Path(data_dir) / SECTORS_CSV
    out = {}
    if not p.exists():
        return out
    try:
        df = pd.read_csv(p, dtype=str)
    except Exception:
        return out
    for _, r in df.iterrows():
        sym = str(r.get("symbol") or "").strip().upper()
        if sym:
            out[sym] = str(r.get("sector") or "UNKNOWN").strip()
    return out


def sector_shadow_roster(data_dir: Path, groups: list,
                         asof) -> dict:
    """{group: [tickers]} — PIT members at `asof` classified into the
    top-tercile groups (fine level = set.or.th `sector` code)."""
    want = set(groups)
    if not want:
        return {}
    intervals = _pit_intervals(data_dir)
    sectors = _sector_map(data_dir)
    mem = _members_at(intervals, asof)
    roster: dict[str, list] = {g: [] for g in want}
    for t in mem:
        g = sectors.get(t)
        if g in roster:
            roster[g].append(t)
    return {g: sorted(ts) for g, ts in roster.items() if ts}


def _pit_stock_mark(data_dir: Path, intraday_dir: Path, ticker: str,
                    day: str) -> tuple[float | None, str | None]:
    """Best mark for a PIT member: today's set_intraday 1h close ->
    latest set_pit_stocks EOD close <= day (same priority as
    collect_marks)."""
    px, _src = _intraday_close(intraday_dir, ticker, day)
    if px is not None:
        return px, day
    p = Path(data_dir) / PIT_STOCKS_SUB / f"{ticker}.csv"
    if not p.exists():
        return None, None
    try:
        df = pd.read_csv(p, parse_dates=["date"])
        df = df[df["date"] <= pd.Timestamp(day)]
        if df.empty:
            return None, None
        v = float(df.iloc[-1]["close"])
        if not np.isfinite(v) or v <= 0:
            return None, None
        return v, str(df.iloc[-1]["date"].date())
    except Exception:
        return None, None


def _cal_between(cal, d0, d1) -> int:
    """Trading days in (d0, d1] on the SET calendar; huge on failure so
    callers treat unparseable dates as stale."""
    try:
        a, b = pd.Timestamp(d0), pd.Timestamp(d1)
        return int(((cal > a) & (cal <= b)).sum())
    except Exception:
        return 10 ** 6


def _drifted_weights(sb: dict) -> dict:
    """Current group weights = w0 * px/anchor (buy&hold drift between
    monthly rebalances), normalized to 1."""
    raw = {}
    for g, gs in (sb.get("groups") or {}).items():
        try:
            raw[g] = float(gs.get("w0") or 0.0) * \
                float(gs.get("px") or 1.0) / float(gs.get("anchor") or 1.0)
        except (TypeError, ValueError, ZeroDivisionError):
            raw[g] = 0.0
    tot = sum(raw.values())
    if tot <= 0:
        return {g: 0.0 for g in raw}
    return {g: v / tot for g, v in raw.items()}


def sector_shadow_step(loop: dict, data_dir: Path, day: str, cal,
                       ledger: dict | None, intraday_dir: Path,
                       log) -> tuple[dict, dict]:
    """Advance the ungated sector-mom12 shadow book to `day`'s marks.

    Holdings = the gated ledger's top-tercile `groups` (recorded even
    on regime-gated-off months — the ledger is the shared information
    set), group-balanced with members EW inside, PIT membership at the
    ledger decision date, NO regime6m gate. Rebalances when the ledger
    decision date advances; cost 0.15% x |dw| (sf.COST). Member marks:
    set_intraday today -> set_pit_stocks EOD -> carried <=
    SHADOW_CARRY_DAYS trading days (delisted names drop out of the EW
    mean, weights renormalize).
    """
    sid = "sector-mom12"
    variant = SHADOW_BOOKS[sid]["variant"]
    key = f"{sid}@{variant}"
    sb = loop.setdefault("shadow_book", {}).setdefault(key, {
        "strategy_id": sid, "variant": variant,
        "nav": 1.0, "inception": None, "as_of": None,
        "groups": {}, "member_marks": {},
        "last_ledger_date": None,
        "n_rebalances": 0, "turnover_cost_paid": 0.0,
        "last_day_ret": 0.0,
    })
    detail = {"variant": variant, "counterfactual": True,
              "desc": SHADOW_BOOKS[sid]["desc"]}
    if ledger is None:
        detail["note"] = "sector ledger missing — shadow stale"
        return sb, detail
    groups = [g for g in str(ledger.get("groups") or "").split("|") if g]
    led_date = ledger.get("date")
    first = sb.get("inception") is None
    if first:
        sb["inception"] = day
    if led_date and led_date != sb.get("last_ledger_date"):
        roster = sector_shadow_roster(data_dir, groups, led_date) \
            if groups else {}
        n = len(roster)
        old_w = _drifted_weights(sb)
        new_w = {g: 1.0 / n for g in roster} if n else {}
        to = sum(abs(new_w.get(g, 0.0) - old_w.get(g, 0.0))
                 for g in set(new_w) | set(old_w))
        if not first:
            sb["nav"] = float(sb["nav"]) * (1 - SHADOW_COST * to)
            sb["turnover_cost_paid"] = \
                float(sb.get("turnover_cost_paid") or 0.0) + to
        sb["n_rebalances"] = int(sb.get("n_rebalances") or 0) + 1
        new_groups = {}
        for g, members in roster.items():
            cur = sb["groups"].get(g) or {}
            new_groups[g] = {
                "w0": new_w[g], "anchor": cur.get("px", 1.0),
                "px": cur.get("px", 1.0), "members": members,
            }
        sb["groups"] = new_groups
        sb["last_ledger_date"] = led_date
        detail["rebalance"] = {"ledger_date": led_date, "n_groups": n,
                               "turnover": round(to, 4)}
    # daily member marks -> group returns -> NAV
    member_rets: dict[str, float] = {}
    n_marked = n_fresh = 0
    for gs in (sb.get("groups") or {}).values():
        for t in gs.get("members") or []:
            px, mdate = _pit_stock_mark(data_dir, intraday_dir, t, day)
            st = sb["member_marks"].get(t)
            fresh = bool(px) and mdate and \
                _cal_between(cal, mdate, day) <= SHADOW_CARRY_DAYS
            if not fresh:
                continue
            n_fresh += 1
            ret = 0.0
            if st and st.get("mark") and st.get("date") and \
                    mdate > st["date"]:
                try:
                    ret = px / float(st["mark"]) - 1
                except (TypeError, ValueError, ZeroDivisionError):
                    ret = 0.0
            if np.isfinite(ret):
                member_rets[t] = float(ret)
            if not st or not st.get("date") or mdate > st["date"]:
                sb["member_marks"][t] = {"mark": px, "date": mdate}
            n_marked += 1
    group_rets = {}
    for g, gs in (sb.get("groups") or {}).items():
        rets = [member_rets[t] for t in gs.get("members") or []
                if t in member_rets]
        group_rets[g] = float(np.mean(rets)) if rets else 0.0
    w = _drifted_weights(sb)
    port_ret = float(sum(w.get(g, 0.0) * group_rets.get(g, 0.0)
                         for g in (sb.get("groups") or {})))
    if not first:
        sb["nav"] = float(sb["nav"]) * (1 + port_ret)
    for g, gs in (sb.get("groups") or {}).items():
        gs["px"] = float(gs.get("px") or 1.0) * \
            (1 + group_rets.get(g, 0.0))
    # prune marks of members no longer in the roster (monthly churn)
    roster_set = {t for gs in (sb.get("groups") or {}).values()
                  for t in gs.get("members") or []}
    for t in list(sb.get("member_marks") or {}):
        if t not in roster_set:
            del sb["member_marks"][t]
    sb["last_day_ret"] = port_ret
    sb["as_of"] = day
    # persisted on the book (not just journal detail) so the TG
    # scoreboard/brief lines can surface which mark fed the NAV
    # (card tg-report-event-schema-freshness — mark_src was tracked
    # internally but never reached the text)
    sb["mark_src"] = ("set_intraday_1h -> set_pit_stocks EOD -> "
                      f"carry<={SHADOW_CARRY_DAYS}d")
    detail.update({
        "nav": round(float(sb["nav"]), 6),
        "day_ret_pct": round(port_ret * 100, 4),
        "total_ret_pct": round((float(sb["nav"]) - 1) * 100, 3),
        "inception": sb.get("inception"),
        "n_groups": len(sb.get("groups") or {}),
        "members_marked": n_marked, "members_fresh": n_fresh,
        "groups": {g: {"weight": round(w.get(g, 0.0), 4),
                       "day_ret_pct": round(group_rets.get(g, 0.0)
                                            * 100, 3),
                       "px": round(float(gs.get("px") or 1.0), 4)}
                   for g, gs in (sb.get("groups") or {}).items()},
        "n_rebalances": sb.get("n_rebalances"),
        "cost_model": "0.15% x |dw| at monthly rebalance (sf.COST)",
        "mark_src": sb["mark_src"],
    })
    return sb, detail


def mai_shadow_step(loop: dict, day: str, px) -> tuple[dict, dict]:
    """Always-long MAI shadow — marks the opportunity cost of the real
    strategy's flat periods. px = post-close MAI (intraday-overlaid)."""
    sid = "mai-dual-momentum"
    variant = SHADOW_BOOKS[sid]["variant"]
    key = f"{sid}@{variant}"
    sb = loop.setdefault("shadow_book", {}).setdefault(key, {
        "strategy_id": sid, "variant": variant,
        "nav": 1.0, "inception": None, "as_of": None,
        "last_px": None, "last_date": None, "last_day_ret": 0.0,
    })
    detail = {"variant": variant, "counterfactual": True,
              "desc": SHADOW_BOOKS[sid]["desc"],
              "instrument": "MAI index (mai.csv)", "weight": 1.0,
              "cost_model": "mark-only — no turnover"}
    first = sb.get("inception") is None
    if first:
        sb["inception"] = day
    day_ret = 0.0
    if px is not None:
        try:
            px = float(px)
        except (TypeError, ValueError):
            px = None
    if px is not None:
        if sb.get("last_px"):
            try:
                day_ret = px / float(sb["last_px"]) - 1
            except (TypeError, ValueError, ZeroDivisionError):
                day_ret = 0.0
            if not np.isfinite(day_ret):
                day_ret = 0.0
        if not first:
            sb["nav"] = float(sb["nav"]) * (1 + day_ret)
        sb["last_px"] = px
        sb["last_date"] = day
        sb["as_of"] = day
    sb["last_day_ret"] = day_ret
    # px arrives post-close intraday-overlaid when the 1h archive has
    # today's MAI bar, else the last mai.csv EOD close — name the mix
    sb["mark_src"] = "set_intraday_1h -> mai.csv EOD"
    detail.update({
        "nav": round(float(sb["nav"]), 6),
        "day_ret_pct": round(day_ret * 100, 4),
        "total_ret_pct": round((float(sb["nav"]) - 1) * 100, 3),
        "inception": sb.get("inception"),
        "last_px": sb.get("last_px"), "last_date": sb.get("last_date"),
        "mark_src": sb["mark_src"],
    })
    return sb, detail


def shadow_snapshot_record(sid: str, defn: dict | None, day: str,
                           detail: dict) -> dict:
    variant = detail.get("variant")
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"{sid}:{variant}:snapshot:{day}",
        "strategy_id": sid,
        "god": (defn or {}).get("name") or sid,
        "horizon": (defn or {}).get("primary_horizon"),
        "kind": "shadow-position", "as_of": day, "ticker": None,
        "action": "shadow-mark",
        "detail": {"shadow": detail},
        "status": "open", "outcome": None, "at": _now_iso(),
    }


# --- plan -> paper bridge ---------------------------------------------------------

def _plan_is_flat(detail: dict) -> bool:
    w = str((detail or {}).get("what") or "").lower()
    return any(k in w for k in
               ("flat", "no daily", "monitor", "no live", "no action"))


def _session_open_px(intraday_dir: Path, ticker: str,
                     day: str) -> tuple[float | None, str | None]:
    """Open of the first 1h bar on `day` (ICT date) — the realistic
    next-session fill for plan-bridge shadow positions."""
    if not intraday_dir or not Path(intraday_dir).exists():
        return None, None
    f = Path(intraday_dir) / f"{_intraday_symbol(ticker)}_1h.csv"
    if not f.exists():
        return None, None
    try:
        df = pd.read_csv(f)
        df["d"] = [_ict_date_of_ts(t) for t in df["ts"]]
        rows = df[df["d"] == day].sort_values("ts")
        if rows.empty:
            return None, None
        return float(rows.iloc[0]["open"]), "set_intraday_1h_open"
    except Exception:
        return None, None


def _bridge_exit_hit(rule: str, regime: dict) -> bool:
    """Today's post-close regime says the bridge position's exit rule
    fired (evaluated at close — exit fills at that close, the same
    convention the real ledgers use)."""
    if rule == "px<sma200":
        m = regime.get("mai") or {}
        px, sma = m.get("px"), m.get("sma200")
        return px is not None and sma is not None and px < sma
    return False


def _bridge_mark(data_dir: Path, intraday_dir: Path, ticker,
                 day: str, regime: dict) -> tuple[float | None, str | None]:
    """Today's close for a bridge instrument — MAI uses the
    intraday-overlaid postclose value; stocks use the standard
    intraday -> EOD priority."""
    if str(ticker).upper() == "MAI":
        px = (regime.get("mai") or {}).get("px")
        if px is not None:
            return float(px), "postclose_mai"
    px, src = _intraday_close(intraday_dir, ticker, day)
    if px is not None:
        return px, src
    px = sa.eod_mark(Path(data_dir), ticker)
    return (float(px), "eod") if px is not None else (None, None)


def bridge_open_record(sid: str, defn: dict, instrument: str, side: str,
                       plan_date: str, entry_date: str, entry_px: float,
                       fill_src: str, exit_rule) -> dict:
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"{sid}:bridge:{plan_date}:{instrument}",
        "strategy_id": sid,
        "god": (defn or {}).get("name") or sid,
        "horizon": (defn or {}).get("primary_horizon"),
        "kind": "shadow-position", "as_of": entry_date,
        "ticker": instrument, "action": "bridge-enter",
        "detail": {"shadow": {
            "variant": "plan-bridge", "counterfactual": True,
            "instrument": instrument, "side": side,
            "plan_date": plan_date, "entry_date": entry_date,
            "entry_px": entry_px, "fill_source": fill_src,
            "exit_rule": exit_rule,
            "cost_model": "0.15% per side (sw.COST_BASKET)",
            "note": "hypothetical plan execution at next-session open "
                    "— NOT a real position"}},
        "status": "open", "outcome": None, "at": _now_iso(),
    }


def bridge_exit_record(open_rec: dict, exit_date: str, exit_px,
                       exit_src: str, exit_reason: str) -> dict:
    sh = dict(((open_rec.get("detail") or {}).get("shadow") or {}))
    sh.update({"exit_date": exit_date, "exit_px": exit_px,
               "exit_source": exit_src, "exit_reason": exit_reason})
    out = {"exit_date": exit_date, "exit_px": exit_px,
           "exit_source": exit_src, "exit_reason": exit_reason}
    try:
        e, x = float(sh.get("entry_px")), float(exit_px)
        gross = x / e - 1
        net = (1 + gross) * (1 - SHADOW_COST) ** 2 - 1
        out.update({"actual_gross_return_pct": round(gross * 100, 4),
                    "actual_net_return_pct": round(net * 100, 4)})
    except (TypeError, ValueError, ZeroDivisionError):
        out["exit_reason"] = "missing-close"
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": open_rec["journal_id"],
        "strategy_id": open_rec.get("strategy_id"),
        "god": open_rec.get("god"),
        "horizon": open_rec.get("horizon"),
        "kind": "shadow-position", "as_of": exit_date,
        "ticker": open_rec.get("ticker"), "action": "bridge-exit",
        "detail": {"shadow": sh},
        "status": "closed", "outcome": out, "at": _now_iso(),
    }


def _is_open_bridge(r: dict) -> bool:
    return (r.get("kind") == "shadow-position"
            and r.get("status") == "open"
            and ((r.get("detail") or {}).get("shadow") or {})
            .get("variant") == "plan-bridge")


# --- distance-to-trigger ----------------------------------------------------------

def _flip_needed_frac(mom) -> float | None:
    """Signed price move that takes a pct_change momentum to exactly 0:
    mom = px/px_n - 1 -> px' = px_n -> move = 1/(1+mom) - 1."""
    try:
        m = float(mom)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(m) or m <= -1:
        return None
    return -m / (1 + m)


def _month_ends(cal) -> pd.DatetimeIndex:
    """Last TRADING day per month (the pitfall-safe convention — NOT
    resample('ME').last(), which yields calendar month-ends)."""
    s = pd.Series(cal, index=cal)
    return pd.DatetimeIndex(s.groupby(cal.to_period("M")).max().values)


def _next_month_end(cal, day):
    me = _month_ends(cal)
    nxt = me[me >= pd.Timestamp(day)]
    return nxt[0] if len(nxt) else None


def _next_quarter_end(cal, day):
    me = _month_ends(cal)
    qe = [d for d in me
          if d.month in (3, 6, 9, 12) and d >= pd.Timestamp(day)]
    return qe[0] if qe else None


def _tdays_until(cal, day, target) -> int | None:
    if cal is None or target is None:
        return None
    try:
        return int(((cal > pd.Timestamp(day))
                    & (cal <= pd.Timestamp(target))).sum())
    except Exception:
        return None


def _project_cal(cal, periods: int = 45):
    """Extend the trading calendar ~45 business days past its last date
    — the month-end/quarter-end LOOKAHEAD approximation (SET holidays
    can shift the true last trading day by a day; the trigger text says
    'next month-end', not an exact date promise)."""
    if cal is None:
        return None
    try:
        ext = pd.bdate_range(cal[-1] + pd.Timedelta(days=1),
                             periods=periods)
        return cal.union(pd.DatetimeIndex(ext))
    except Exception:
        return cal


def trigger_metrics(data_dir: Path, regime: dict, day: str,
                    ledger: dict | None = None) -> dict:
    """Distance-to-trigger one-liner per active strategy — 'what would
    un-gate this' for every brief. `ledger` = sector_ledger_tail() —
    its regime_up is the authoritative gate (same source the plan
    builder uses)."""
    out = {}
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    try:
        setc = _close_series(Path(data_dir) / "set.csv")
        cal = setc.index
    except Exception:
        setc, cal = None, None
    cal_x = _project_cal(cal)          # lookahead calendar
    me_next = _next_month_end(cal_x, day) if cal_x is not None else None
    me_str = str(me_next.date()) if me_next is not None else "?"
    me_days = _tdays_until(cal_x, day, me_next)
    me_days_s = f"~{me_days} trading days" if me_days is not None else "?"
    qe_next = _next_quarter_end(cal_x, day) if cal_x is not None else None
    qe_str = str(qe_next.date()) if qe_next is not None else "?"
    qe_days = _tdays_until(cal_x, day, qe_next)
    qe_days_s = f"~{qe_days} trading days" if qe_days is not None else "?"
    # gate value on the REAL convention — last trading day per month,
    # not resample('ME') calendar month-ends (the known pitfall)
    reg6 = s.get("regime6m")
    if setc is not None:
        try:
            me_px = setc.reindex(_month_ends(cal)).dropna()
            if len(me_px) >= 7:
                reg6 = float(me_px.iloc[-1] / me_px.iloc[-7] - 1)
        except Exception:
            pass
    mom6 = s.get("mom6_126d")
    flip6 = _flip_needed_frac(mom6)
    direction = "positive" if (mom6 is not None and mom6 <= 0) \
        else "negative"
    out["_market"] = (
        f"SET mom6 {_pct(mom6)} — {_pct(flip6)} flips it {direction}; "
        f"next month-end rebalance {me_str} ({me_days_s})")

    reg6 = s.get("regime6m")
    ledger_up = (ledger or {}).get("regime_up")
    led_date = (ledger or {}).get("date")
    if ledger_up is not None:
        gate_state = "UP" if ledger_up else "DOWN"
        gate_line = (f"gate {gate_state} per sector ledger {led_date} "
                     f"(SET trailing-6m {_pct(reg6)} recomputed); "
                     f"re-checked at month-end {me_str} ({me_days_s})")
    else:
        gate = "UP" if (reg6 is not None and reg6 > 0) else \
            "DOWN" if reg6 is not None else "?"
        gate_line = (f"SET trailing-6m {_pct(reg6)} -> gate {gate}; "
                     f"re-checked at month-end {me_str} ({me_days_s})")
    gate_down = (not bool(ledger_up)) if ledger_up is not None else \
        (reg6 is not None and reg6 <= 0)
    ungate_txt = ("; un-gate needs regime6m>0 at that mark — the "
                  "ungated shadow book is measuring what flat costs"
                  if gate_down else
                  "; gate UP — invested; shadow book tracks the "
                  "ungated variant for comparison")
    out["sector-mom12"] = gate_line + ungate_txt
    out["sector-mom12-ls"] = (gate_line + ungate_txt +
                              "; dollar-neutral LS stays monitor-only "
                              "(short leg unproven)")

    mm, tm = m.get("mom6m"), m.get("thb_mom6m")
    fm, ft = _flip_needed_frac(mm), _flip_needed_frac(tm)
    mm_state = "met" if (mm is not None and mm > 0) else \
        (f"{_pct(fm)} to flip" if fm is not None else "?")
    tm_state = "met" if (tm is not None and tm < 0) else \
        (f"{_pct(ft)} to reach 0" if ft is not None else "?")
    dist = m.get("dist_sma200")
    out["mai-dual-momentum"] = (
        f"entry needs MAI mom6m>0 ({_pct(mm)} — {mm_state}) AND "
        f"USDTHB mom6m<0 ({_pct(tm)} — {tm_state}); exit armed if MAI "
        f"< SMA200 ({_pct(dist)}); always-long shadow measuring the "
        "flat cost")

    out["vi-quality-value"] = (
        f"quarterly selector — next refresh window {qe_str} "
        f"({qe_days_s}); gate score>=60 & px<=0.77*IV evaluated at "
        "refresh, not a daily trigger")
    out["session-intraday"] = (
        "no daily gate — H0 research candidate; forward re-run "
        "~2027-01 is the OOS arbiter")

    # trend-donchian-index: per-leg distance to the governing trigger
    dj = regime.get("donchian_index") or {}
    dj_parts = []
    for leg in ("idx-set50", "idx-set100", "idx-mai"):
        s = dj.get(leg) or {}
        if s.get("state") not in ("flat", "long"):
            continue
        tk = _donchian_ticker(leg)
        n = s.get("entry_n") or 120
        m = s.get("exit_m") or 20
        if s["state"] == "flat" and s.get("entry_trigger"):
            dj_parts.append(
                f"{tk} {_pct(s.get('dist_to_channel'))} vs {n}d-high "
                f"{s.get('entry_trigger')}")
        elif s["state"] == "long" and s.get("exit_trigger"):
            dj_parts.append(
                f"{tk} {_pct(s.get('dist_to_channel'))} vs {m}d-low "
                f"{s.get('exit_trigger')}")
    if dj_parts:
        out["trend-donchian-index"] = "; ".join(dj_parts)
    return out


def trigger_order() -> list:
    return ["_market", "sector-mom12", "sector-mom12-ls",
            "mai-dual-momentum", "vi-quality-value",
            "session-intraday", "trend-donchian-index"]


# --- shadow scoreboard ------------------------------------------------------------

def shadow_scoreboard(folded: list, loop: dict,
                      marks: dict | None = None) -> dict:
    """Counterfactual scoreboard — book NAV snapshots + plan-bridge
    episodes. Kept OUT of compute_scoreboard on purpose."""
    books = {}
    for key in sorted(loop.get("shadow_book") or {}):
        sb = loop["shadow_book"][key]
        try:
            nav = float(sb.get("nav"))
        except (TypeError, ValueError):
            nav = None
        spec = SHADOW_BOOKS.get(sb.get("strategy_id")) or {}
        books[key] = {
            "strategy_id": sb.get("strategy_id"),
            "variant": sb.get("variant"), "desc": spec.get("desc"),
            "nav": round(nav, 6) if nav is not None else None,
            "inception": sb.get("inception"), "as_of": sb.get("as_of"),
            "total_ret_pct": round((nav - 1) * 100, 3)
            if nav is not None else None,
            "day_ret_pct": round(float(sb.get("last_day_ret") or 0)
                                 * 100, 3),
            "mark_src": sb.get("mark_src"),
        }
        if sb.get("strategy_id") == "sector-mom12":
            books[key]["n_groups"] = len(sb.get("groups") or {})
            books[key]["n_rebalances"] = sb.get("n_rebalances")
    per: dict[str, dict] = {}
    for r in folded:
        if r.get("kind") != "shadow-position":
            continue
        sh = (r.get("detail") or {}).get("shadow") or {}
        if sh.get("variant") != "plan-bridge":
            continue
        sid = r.get("strategy_id") or "?"
        st = per.setdefault(sid, {"open": 0, "closed": 0, "hits": 0,
                                  "misses": 0, "net_sum": 0.0, "n_net": 0,
                                  "unrealized": []})
        if r.get("status") == "open":
            st["open"] += 1
            try:
                ep = float(sh.get("entry_px"))
                mk = (marks or {}).get((sid, r.get("ticker")))
                if ep > 0 and mk:
                    st["unrealized"].append(
                        round((float(mk) / ep - 1) * 100, 3))
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            continue
        st["closed"] += 1
        net = (r.get("outcome") or {}).get("actual_net_return_pct")
        if net is None:
            continue
        st["n_net"] += 1
        st["net_sum"] += float(net)
        st["hits" if float(net) > 0 else "misses"] += 1
    bridges = {}
    for sid, st in per.items():
        n = st["n_net"]
        bridges[sid] = {
            "open": st["open"], "closed": st["closed"],
            "hit_rate_pct": round(st["hits"] / n * 100, 1) if n else None,
            "mean_net_pct": round(st["net_sum"] / n, 3) if n else None,
            "unrealized_pct": st["unrealized"][-3:] or None,
        }
    return {"books": books, "bridges": bridges}


def shadow_book_lines(loop: dict, folded: list) -> list:
    """One line per counterfactual book + open bridge count — the
    'FLAT days are measurement days' surface of the brief."""
    lines = []
    for key in sorted(loop.get("shadow_book") or {}):
        sb = loop["shadow_book"][key]
        try:
            nav = float(sb.get("nav"))
            nav_s = f"{nav:.4f}"
            tot = f"{(nav - 1) * 100:+.2f}%"
        except (TypeError, ValueError):
            nav_s, tot = "—", "—"
        day_s = _pct(sb.get("last_day_ret"))
        extra = ""
        if sb.get("strategy_id") == "sector-mom12":
            extra = f", {len(sb.get('groups') or {})} groups"
        lines.append(
            f"{sb.get('strategy_id')} [{sb.get('variant')}] — nav "
            f"{nav_s} ({tot} since {sb.get('inception') or '?'}, "
            f"day {day_s}{extra})"
            + (f" | marks {sb['mark_src']}"
               if sb.get("mark_src") else ""))
    n_open = sum(1 for r in folded if _is_open_bridge(r))
    if n_open:
        lines.append(f"plan-bridge positions open: {n_open} "
                     "(hypothetical next-open fills — journal "
                     "kind=shadow-position)")
    return lines


def shadow_summary_for_plan(loop: dict) -> dict:
    """{strategy_id: compact shadow snapshot} for plan detail."""
    out = {}
    for sb in (loop.get("shadow_book") or {}).values():
        sid = sb.get("strategy_id")
        try:
            nav = float(sb.get("nav"))
        except (TypeError, ValueError):
            nav = None
        out[sid] = {"variant": sb.get("variant"), "nav": nav,
                    "inception": sb.get("inception"),
                    "total_ret_pct": round((nav - 1) * 100, 3)
                    if nav is not None else None}
    return out


# --- journal records ----------------------------------------------------------------

def plan_record(plan: dict, day: str) -> dict:
    sid = plan["strategy_id"]
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"{sid}:plan:{day}:day",
        "strategy_id": sid, "god": plan["god"],
        "horizon": plan.get("horizon"),
        "kind": "plan", "as_of": day, "ticker": None,
        "action": "plan",
        "detail": {"plan_date": day, "what": plan["what"],
                   "when": plan["when"], "why": plan["why"],
                   "method": plan["method"],
                   "invalidation": plan["invalidation"],
                   "conditioners": plan["conditioners"],
                   "positions": plan["positions"],
                   "trigger": plan.get("trigger"),
                   "shadow_book": plan.get("shadow_book"),
                   "bridge": plan.get("bridge"),
                   "notes": plan["notes"]},
        "status": "planned", "outcome": None, "at": _now_iso(),
    }


def reconcile_record(day: str, marks_summary: dict, plan_checks: list,
                     closures: list, deviations: list,
                     scoreboard: dict, shadow: dict | None = None,
                     bridge_activity: dict | None = None) -> dict:
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"daily-loop:reconcile:{day}",
        "strategy_id": "daily-loop",
        "god": "Daily Trading Loop",
        "horizon": "H0-day",
        "kind": "reconcile", "as_of": day, "ticker": None,
        "action": "reconcile",
        "detail": {"reconcile_date": day,
                   "marks": marks_summary,
                   "plan_checks": plan_checks,
                   "closures": closures,
                   "deviations": deviations,
                   "scoreboard": scoreboard,
                   "shadow": shadow,
                   "bridge_activity": bridge_activity,
                   "scoreboard_as_of": day},
        "status": "closed", "outcome": None, "at": _now_iso(),
    }


# --- scoreboard ---------------------------------------------------------------------

def _bench_ret_pct(bench: pd.Series, entry_d, exit_d) -> float | None:
    try:
        b = bench.dropna()
        e = b.asof(pd.Timestamp(entry_d))
        x = b.asof(pd.Timestamp(exit_d))
        if e is None or x is None or float(e) <= 0:
            return None
        return (float(x) / float(e) - 1) * 100
    except Exception:
        return None


def _bench_series(data_dir: Path, sid: str):
    csv_name = BENCH_CSV.get(sid)
    if not csv_name:
        return None
    p = Path(data_dir) / csv_name
    if not p.exists():
        return None
    try:
        return _close_series(p)
    except Exception:
        return None


def outcome_class(rec: dict) -> tuple[str, str]:
    """(open|hit|miss|invalidated, attribution) for a folded position."""
    if rec.get("status") == "open":
        return "open", "—"
    out = rec.get("outcome") or {}
    reason = str(out.get("exit_reason") or "")
    cls, why = ATTRIBUTION.get(reason, ("signal", "signal exit"))
    net = out.get("actual_net_return_pct")
    if cls == "invalidated" or net is None:
        return "invalidated", why if cls == "invalidated" \
            else "unscored outcome"
    return ("hit" if float(net) > 0 else "miss"), why


def compute_scoreboard(records: list[dict], data_dir: Path) -> dict:
    """Per-strategy scoreboard from the folded journal.

    hit rate / mean net over CLOSED episodes; bench-relative excess uses
    the strategy's benchmark series over the same entry->exit window,
    cost-adjusted at the same 0.15%/side convention so the comparison is
    net-vs-net."""
    folded = sa._fold_journal(records)
    bench_cache: dict[str, pd.Series | None] = {}
    per: dict[str, dict] = {}
    for r in folded:
        if r.get("kind") not in ("entry", "exit", "position"):
            continue
        sid = r.get("strategy_id") or "?"
        st = per.setdefault(sid, {"god": r.get("god"), "closed": 0,
                                  "open": 0, "hits": 0, "misses": 0,
                                  "invalidated": 0, "net_sum": 0.0,
                                  "bench_sum": 0.0, "n_bench": 0,
                                  "attr": {}})
        cls, attr = outcome_class(r)
        st["attr"][attr] = st["attr"].get(attr, 0) + 1
        if cls == "open":
            st["open"] += 1
            continue
        st["closed"] += 1
        if cls == "hit":
            st["hits"] += 1
        elif cls == "miss":
            st["misses"] += 1
        else:
            st["invalidated"] += 1
        out = r.get("outcome") or {}
        net = out.get("actual_net_return_pct")
        if net is None:
            continue
        st["net_sum"] += float(net)
        st["n_net"] = st.get("n_net", 0) + 1
        if sid not in bench_cache:
            bench_cache[sid] = _bench_series(data_dir, sid)
        bench = bench_cache[sid]
        if bench is not None:
            bg = _bench_ret_pct(bench, out.get("entry_date"),
                                out.get("exit_date"))
            if bg is not None:
                b = ((1 + bg / 100) * (1 - sw.COST_BASKET) ** 2
                     - 1) * 100
                st["bench_sum"] += b
                st["n_bench"] += 1
    for sid, st in per.items():
        n = st.get("n_net", 0)
        st["hit_rate_pct"] = round(st["hits"] / n * 100, 1) if n else None
        st["mean_net_pct"] = round(st["net_sum"] / n, 3) if n else None
        st["mean_bench_net_pct"] = round(
            st["bench_sum"] / st["n_bench"], 3) if st["n_bench"] else None
        st["excess_mean_pp"] = round(
            st["mean_net_pct"] - st["mean_bench_net_pct"], 3) \
            if st["mean_net_pct"] is not None and \
            st["mean_bench_net_pct"] is not None else None
        for k in ("net_sum", "bench_sum", "n_net", "n_bench"):
            st.pop(k, None)
    return {"as_of": _now_iso(), "strategies": per}


# --- brief / reconcile text ---------------------------------------------------------

def _plan_is_passive(p) -> bool:
    w = p["what"].lower()
    return any(k in w for k in
               ("flat", "no daily", "monitor", "no live"))


def _plan_sort_key(p):
    return (1 if _plan_is_passive(p) else 0, p["god"])


def brief_text(day: str, plans: list[dict], regime: dict,
               n_open: int, errors: list[str],
               shadow_lines: list | None = None,
               trigger_lines_: list | None = None,
               sector: dict | None = None) -> str:
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    lines = [f"SET daily brief — {day} (pre-open {SESSION['preopen']} ICT)",
             f"Regime: SET {s.get('close', '—')} "
             f"(mom6 {_pct(s.get('mom6_126d'))}, 6m "
             f"{_pct(s.get('regime6m'))}) | USDTHB mom6m "
             f"{_pct(m.get('thb_mom6m'))} | MAI {m.get('px', '—')} vs "
             f"SMA200 {_pct(m.get('dist_sma200'))}",
             f"Plans — {len(plans)} active strategies, {n_open} open "
             "journal positions:"]
    for p in sorted(plans, key=_plan_sort_key):
        lines.append(f"• {p['god']} — {p['what']}")
        lines.append(f"  when: {p['when']}")
        lines.append(f"  why: {p['why']}")
        lines.append(f"  invalidation: {p['invalidation']}")
    if shadow_lines:
        lines.append("Shadow book (counterfactual — NOT real "
                     "positions):")
        for ln in shadow_lines:
            lines.append("• " + ln)
    if trigger_lines_:
        lines.append("Distance to trigger:")
        for ln in trigger_lines_:
            lines.append("• " + ln)
    if sector:
        lines.append("Sector radar (sector-mom12 top-tercile × "
                     f"buy-zone, screen {sector.get('screen_date')}, "
                     f"groups: {sector.get('groups_src') or '?'}):")
        if sector.get("counter_regime"):
            lines.append("• counter-regime (SET 6m "
                         f"{_pct(sector.get('regime6m'))}) — size small")
        for p in sector.get("picks") or []:
            names = " · ".join(
                f"{n['t']}{_vi_tag(n)}{_jump_tag(n)}"
                + ("" if n.get("zone") == "BUY_ZONE"
                   and n.get("src") == "screen"
                   else "[" + "·".join(
                       x for x in (
                           None if n.get("src") == "screen"
                           else n.get("src"),
                           n.get("zone")) if x) + "]")
                + f" px {n['px']} bid {n['bid_near']}"
                f"/deep {n['bid_deep']}" for n in p["names"])
            lines.append(f"• {p['sector']}: {names}")
        if sector.get("no_candidate"):
            lines.append("• no screen candidate: "
                         + ", ".join(sector["no_candidate"]))
    if errors:
        lines.append("DATA WARNINGS: " + "; ".join(errors))
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


# --- two-tier brief: slim TG card (V2, card
# trading-tg-report-trendline-integration) ---------------------------------
#
# brief_text stays the FULL detail body (kept in loop_state + the wiki
# journal plan table carries the same 4 fields per strategy). The
# TG-facing message is brief_card_text: <=8 lines — one plain-language
# regime sentence, only actionable/non-flat plans expanded, flats
# collapsed to a count + journal link. NO-OP days still post (never
# silence); a quiet day simply renders slim.

BRIEF_CARD_MAX_ACTIONABLE = 5


def _regime_sentence(regime: dict) -> str:
    """One plain-language regime line for the slim TG card."""
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    parts = []
    r6 = s.get("regime6m")
    if r6 is not None:
        parts.append(f"SET {'uptrend' if r6 > 0 else 'downtrend'} "
                     f"(6m {_pct(r6)})")
    m6 = s.get("mom6_126d")
    if m6 is not None:
        parts.append(f"126d {_pct(m6)}")
    mai = m.get("dist_sma200")
    if mai is not None:
        parts.append("MAI " + ("above" if mai > 0 else "below")
                     + f" SMA200 ({_pct(mai)})")
    thb = m.get("thb_mom6m")
    if thb is not None:
        parts.append(f"USDTHB 6m {_pct(thb)}")
    return "; ".join(parts) if parts else "regime inputs unavailable"


def brief_card_text(day: str, plans: list[dict], regime: dict,
                    n_open: int, errors: list[str],
                    sector: dict | None = None,
                    extra_lines: list | None = None,
                    max_actionable: int = BRIEF_CARD_MAX_ACTIONABLE
                    ) -> str:
    """The <=9-line TG card. Worst case: 1 regime + 5 actionable +
    1 flats/link + 1 radar + 1 data-warning = 9 lines. extra_lines
    (market consolidation: screen + news sections) insert before the
    footer; max_actionable shrinks the plan list for the caption
    budget."""
    actionable = sorted((p for p in plans if not _plan_is_passive(p)),
                        key=lambda p: p["god"])
    passive = [p for p in plans if _plan_is_passive(p)]
    lines = [f"SET brief {day} — {_regime_sentence(regime)}"]
    shown = actionable[:max_actionable]
    for p in shown:
        tail = f" | when: {p['when']}" \
            if p.get("when") not in (None, "", "n/a") else ""
        lines.append(f"• {p['god']} — {p['what']}{tail}")
    extra = len(actionable) - len(shown)
    if extra_lines:
        lines.extend(extra_lines)
    note = f"{len(passive)} flat/passive plans, {n_open} open positions"
    if extra:
        note += f", +{extra} actionable in journal"
    lines.append(f"{note} — full detail: {WIKI_JOURNAL_URL}")
    if sector and sector.get("picks"):
        parts = []
        for p in sector["picks"][:RADAR_CARD_SECTORS]:
            n = p["names"][0]
            parts.append(f"{p['sector']} {n['t']}@{n['bid_near']}"
                         f"{_jump_tag(n)}")
        cr = " counter-regime" if sector.get("counter_regime") else ""
        lines.append("🎯 radar" + cr + ": " + " · ".join(parts))
    if errors:
        lines.append("DATA WARNINGS: " + "; ".join(errors))
    return "\n".join(lines)


def reconcile_text(day: str, marks_summary: dict, plan_checks: list,
                   closures: list, deviations: list,
                   scoreboard: dict, shadow: dict | None = None,
                   bridge_activity: dict | None = None) -> str:
    src_s = ", ".join(f"{k}×{v}" for k, v in sorted(
        (marks_summary.get("src") or {}).items()))
    lines = [f"SET daily reconcile — {day} (post-close)",
             f"Marks: {marks_summary.get('marked', 0)} positions marked "
             f"({marks_summary.get('stale', 0)} stale/unmarked"
             + (f"; src {src_s}" if src_s else "") + ")"]
    for c in closures:
        net = c.get("net_pct")
        lines.append(
            f"• closed {c.get('ticker') or c.get('journal_id')}: "
            f"{c.get('outcome_class')} net "
            f"{_pct(net / 100) if net is not None else '—'}"
            f" ({c.get('attribution')})")
    for d in deviations:
        lines.append(f"• DEVIATION {d}")
    if not closures and not deviations:
        lines.append("No closures or plan deviations — all plans held.")
    sb = scoreboard.get("strategies") or {}
    if sb:
        lines.append("Scoreboard:")
        for sid, st in sb.items():
            mean_net = st.get("mean_net_pct")
            excess = st.get("excess_mean_pp")
            lines.append(
                f"• {st.get('god') or sid}: {st.get('closed', 0)} closed "
                f"({st.get('open', 0)} open), hit "
                f"{st.get('hit_rate_pct', '—')}%, mean net "
                f"{_pct(mean_net / 100) if mean_net is not None else '—'}, "
                f"excess {_pp(excess) if excess is not None else '—'}")
    sh = shadow or {}
    if sh.get("books") or sh.get("bridges"):
        lines.append("Shadow book (counterfactual):")
        for key, b in (sh.get("books") or {}).items():
            tot = b.get("total_ret_pct")
            day_ret = b.get("day_ret_pct")
            extra = ""
            if b.get("n_groups") is not None:
                extra = f", {b['n_groups']} groups"
            lines.append(
                f"• {key}: nav {b.get('nav')} "
                f"({_pct(tot / 100) if tot is not None else '—'} "
                f"since {b.get('inception') or '?'}, day "
                f"{_pct(day_ret / 100) if day_ret is not None else '—'}"
                f"{extra})"
                + (f" [marks {b['mark_src']}]"
                   if b.get("mark_src") else ""))
        for sid, br in (sh.get("bridges") or {}).items():
            unrl = br.get("unrealized_pct") or []
            unrl_s = f", unrealized {unrl[-1]:+.2f}%" \
                if unrl else ""
            lines.append(
                f"• bridge {sid}: {br.get('open', 0)} open / "
                f"{br.get('closed', 0)} closed, hit "
                f"{br.get('hit_rate_pct', '—')}%, mean net "
                f"{_pct(br['mean_net_pct'] / 100) if br.get('mean_net_pct') is not None else '—'}"
                f"{unrl_s}")
    ba = bridge_activity or {}
    for f in ba.get("filled") or []:
        lines.append(
            f"• bridge filled {f.get('strategy_id')} "
            f"{f.get('instrument')} @ {f.get('entry_px')} "
            f"({f.get('fill')})")
    for x in ba.get("exits") or []:
        lines.append(
            f"• bridge exited {x.get('strategy_id')} "
            f"{x.get('instrument')}: {x.get('exit_reason')} net "
            f"{_pct(x['net_pct'] / 100) if x.get('net_pct') is not None else '—'}")
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


# --- publish + telegram ---------------------------------------------------------------

def _tg_send(text: str, reply_to: int | None = None,
             thread_id: int | None = None) -> dict:
    """ChabaGold Telegram via tg_send.py — gold bot direct (market
    topic + reply-chain under the day's brief anchor), ssh-idc03 relay
    fallback. Never raises (Tony routing directive 2026-12-16: every
    loop output posts to ChabaGold)."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        resp = tg.send_gold_bot(text, thread_id=thread_id,
                                reply_to=reply_to)
        if resp is not None:
            return resp
        return tg.send_relay(8919, text, thread_id=287,
                             project_id="gold-trade") or {"ok": False}
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] chabagold tg failed: {e}", file=sys.stderr)
        return {"ok": False, "error": str(e)}


def _tg_send_photo(path, caption: str = "", thread_id=None,
                   reply_to=None):
    """ChabaGold photo via tg_send.send_gold_bot_photo — the market
    chart rides the 08:45 brief as a photo-with-caption. None when the
    gold-bot creds are absent (caller falls back to a text send);
    {ok, message_id} otherwise."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        return tg.send_gold_bot_photo(path, caption=caption,
                                      thread_id=thread_id,
                                      reply_to=reply_to)
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] chabagold photo failed: {e}",
              file=sys.stderr)
        return None


# --- market surface consolidation (card tg-market-brief-consolidation,
# parent tg-report-system-consolidation phase 3) -------------------------
#
# One ChabaGold 'market' surface carries the whole trading day as a
# thread: the 08:45 brief photo (market_chart PNG + consolidated
# caption = brief card + buy-zone screen + news digest) is the anchor;
# track-midday/close and the reconcile post as reply_parameters
# replies under it — reply-chaining works WITHOUT forum Topics, and
# once Tony enables Topics on ChabaGold market_topic_id() additionally
# routes the anchor into the literal 'market' topic. The 07:20
# set-stock-screen no longer posts standalone — its card_text is
# persisted in SCREEN_JSON and absorbed into the brief; the news
# section reads the wiki-market-news-digest leaf
# News/Desks/Markets/<day>.

MARKET_NEWS_API = os.environ.get(
    "WIKI_API_URL", "https://wiki.h3.gizmo-thailand.com/api.php")
MARKET_NEWS_LEAF = "News/Desks/Markets"
SCREEN_JSON_NAME = "set50_stock_screen.json"
SCREEN_STALE_S = 26 * 3600   # screen job runs 07:20 ICT daily
TG_CAPTION_CAP = 1000        # sendPhoto caption hard limit
MARKET_BRIEF_MAX_ACTIONABLE = 4


def market_topic_id() -> int | None:
    """ChabaGold 'market' forum topic id, or None — Topics not enabled
    on the group yet (board request pending); callers then reply-chain
    in the main chat instead."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        return tg.market_thread_id()
    except Exception:
        return None


def ensure_market_topic_id() -> int | None:
    """market_topic_id() plus createForumTopic self-heal — the 08:45
    brief (the day's anchor) owns topic creation; once Tony enables
    Topics on ChabaGold the first brief run creates + binds 'market'.
    None while the group is a plain chat (reply-chain covers it)."""
    tid = market_topic_id()
    if tid is not None:
        return tid
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        return tg.ensure_market_topic()
    except Exception:
        return None


def _market_anchor(loop: dict, day: str) -> dict:
    """Today's market-thread anchor — the 08:45 brief message
    {message_id, topic, at} that tracks + reconcile reply under."""
    return ((loop.get("market") or {}).get(day) or {})


def _market_anchor_set(loop: dict, day: str, resp: dict,
                       topic: int | None) -> None:
    mid = (resp or {}).get("message_id")
    if mid is None:
        return
    loop.setdefault("market", {})[day] = {
        "message_id": int(mid), "topic": topic, "at": _now_iso()}


def screen_summary(data_dir: Path) -> dict | None:
    """Buy-zone screen snapshot absorbed from set_stock_screen's json —
    None on missing/stale/unparseable. Freshness is file mtime (the
    job runs 07:20 ICT daily; its `date` field is the last TRADING
    day, which legitimately lags over weekends)."""
    p = Path(data_dir) / SCREEN_JSON_NAME
    try:
        if time.time() - p.stat().st_mtime > SCREEN_STALE_S:
            return None
        j = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    stocks = [s for s in (j.get("stocks") or [])
              if isinstance(s, dict)]
    if not stocks:
        return None
    bz = sorted((s for s in stocks if s.get("zone") == "BUY_ZONE"),
                key=lambda s: -(s.get("mom6") or -9))
    return {"date": j.get("date"), "index": j.get("index") or {},
            "buy_zone": bz, "card_text": j.get("card_text")}


def screen_brief_line(scr: dict) -> str:
    """One-line screen digest for the consolidated caption."""
    idx = scr.get("index") or {}
    bz = scr.get("buy_zone") or []
    names = ", ".join(s["t"] for s in bz[:4])
    if len(bz) > 4:
        names += f" +{len(bz) - 4}"
    reg = ("above" if idx.get("above") else "BELOW") + " sma200"
    return (f"Screen {scr.get('date')}: {len(bz)} BUY ZONE"
            + (f" ({names})" if names else "")
            + f" · SET50 {reg}")


def _shift_day(day: str, delta: int) -> str:
    return (datetime.strptime(day, "%Y-%m-%d").date()
            + timedelta(days=delta)).isoformat()


def _news_leaf_items(day: str) -> list[dict]:
    """Parse the wiki-market-news-digest leaf News/Desks/Markets/<day>
    wikitext into [{section,title,source,link}] in page order."""
    q = urllib.parse.urlencode({
        "action": "query", "prop": "revisions",
        "titles": f"{MARKET_NEWS_LEAF}/{day}",
        "rvprop": "content", "rvslots": "main", "format": "json"})
    with urllib.request.urlopen(MARKET_NEWS_API + "?" + q,
                                timeout=20) as r:
        d = json.loads(r.read())
    pages = (d.get("query") or {}).get("pages") or {}
    page = next(iter(pages.values()), {})
    if "missing" in page:
        return []
    text = str((((page.get("revisions") or [{}])[0])
                .get("slots") or {}).get("main", {}).get("*", ""))
    items, section = [], None
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("==="):
            section = ln.strip("= ").strip() or section
            continue
        m = re.match(r"^\*\s+\[([^\]]+)\](.*)$", ln)
        if not m:
            continue
        link_title, tail = m.groups()
        url, _, title = link_title.partition(" ")
        src = ""
        sm = re.search(r"—\s*([^·—]+?)\s*(?:·|$)", tail)
        if sm:
            src = sm.group(1).strip()
        items.append({"section": section or "News", "title": title,
                      "source": src, "link": url})
    return items


def news_items(day: str, limit: int = 3) -> list[dict]:
    """Top market-news items for the brief — today's digest leaf,
    falling back to the previous day (the digest runs 07:30 ICT; a
    missing/empty leaf on a holiday weekend carries Friday's). At most
    one item per section so the caption spans Gold/FX-THB/SET rather
    than three gold headlines."""
    for d in (day, _shift_day(day, -1)):
        try:
            items = _news_leaf_items(d)
        except Exception as e:  # noqa: BLE001 — news is additive
            print(f"[daily-loop] news leaf {d} fetch failed: {e}",
                  file=sys.stderr)
            items = []
        if not items:
            continue
        seen, picked = set(), []
        for it in items:
            if it["section"] in seen:
                continue
            seen.add(it["section"])
            picked.append(it)
            if len(picked) >= limit:
                break
        return picked
    return []


def _news_caption_line(items: list[dict]) -> str | None:
    if not items:
        return None
    def _t(it):
        title = it["title"]
        return title if len(title) <= 60 else title[:57].rstrip() + "…"
    return "News: " + " · ".join(
        f"{_t(it)} — {it.get('source') or it['section']}"
        for it in items)


def market_brief_text(day: str, plans: list[dict], regime: dict,
                      n_open: int, errors: list[str],
                      sector: dict | None = None,
                      screen: dict | None = None,
                      news: list | None = None) -> str:
    """The consolidated 08:45 message — brief card + buy-zone screen +
    news digest, trimmed to the TG photo-caption budget. News items
    drop first (3 -> 0), then actionable plans shrink; hard-truncate
    only as a last resort."""
    scr_line = screen_brief_line(screen) if screen else None
    news = news or []
    txt = ""
    for n_news in range(min(len(news), 3), -1, -1):
        for n_act in (MARKET_BRIEF_MAX_ACTIONABLE, 3, 2):
            extra = [x for x in (scr_line,
                                 _news_caption_line(news[:n_news]))
                     if x]
            txt = brief_card_text(day, plans, regime, n_open, errors,
                                  sector=sector, extra_lines=extra,
                                  max_actionable=n_act)
            if len(txt) <= TG_CAPTION_CAP:
                return txt
    return txt[:TG_CAPTION_CAP - 1].rstrip() + "…"


def _market_chart_png(data_dir: Path, day: str) -> str | None:
    """Render market_chart.py (NW/XAU-THB/SET50 sparklines + zone bar)
    via SYSTEM python3 — the lab .venv has no matplotlib (the
    portfolio_digest precedent: system python carries it). Returns the
    PNG path, or None on any failure — the text card always delivers."""
    try:
        out = Path(data_dir) / f"market_chart-{day}.png"
        r = subprocess.run(
            ["python3", str(LIVE / "market_chart.py"),
             "--data", str(data_dir), "--out", str(out)],
            capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not out.exists():
            print(f"[daily-loop] market chart failed: "
                  f"{(r.stderr or r.stdout or '')[-300:]}",
                  file=sys.stderr)
            return None
        return str(out)
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] market chart failed: {e}", file=sys.stderr)
        return None


def _trendlines_photo(regime: dict, data_dir: Path, day: str,
                      state_dir: Path) -> str | None:
    """Render the T1b trendline status card (docs/kb/tg-card-catalog.md)
    to PNG via scripts/ops/tg_card_render.py — returns the PNG path for
    publish meta tg_photo_path, or None on any failure (image cards are
    additive; the text card always delivers)."""
    try:
        sig = regime.get("donchian_index") or {}
        if not any(isinstance(s, dict) and s.get("state") in ("flat", "long")
                   for s in sig.values()):
            return None
        repo = ROOT.parent.parent
        sys.path.insert(0, str(repo / "scripts" / "ops"))
        import tg_card_render as tcr  # noqa: PLC0415
        closes_by_leg = {}
        for leg, csv_name in sa.DONCHIAN_INDEX_CSV.items():
            try:
                df = sa.te.load_index(Path(data_dir), csv_name)
                closes_by_leg[leg] = [
                    float(x) for x in df["close"].astype(float).tail(30)]
            except Exception:
                continue
        variables = tcr.trendlines_vars(
            sig, closes_by_leg=closes_by_leg, day=day,
            journal_url=WIKI_JOURNAL_URL)
        out_dir = Path(state_dir).parent / "tg-cards"
        out_dir.mkdir(parents=True, exist_ok=True)
        png = tcr.render_card(
            "trendlines", variables, fmt="portrait",
            out=out_dir / f"trendlines-{day}.png")
        # The telegram sink + devnest relay both run on idc03 — the
        # photo_path must be readable THERE, so push the PNG over ssh
        # and hand the sink the remote path. ssh failure -> no photo
        # (text card still delivers).
        remote = f"set-eval/tg-cards/trendlines-{day}.png"
        r = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes",
             "idc03", f"mkdir -p set-eval/tg-cards && cat > {remote}"],
            input=Path(png).read_bytes(), capture_output=True, timeout=30)
        if r.returncode != 0:
            print(f"[daily-loop] photo push to idc03 failed: "
                  f"{r.stderr.decode()[:200]}", file=sys.stderr)
            return None
        return f"/home/tony/{remote}"
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] trendlines photo failed: {e}",
              file=sys.stderr)
        return None


def publish_event(title: str, body: str, idem: str, dry_run: bool,
                  meta_extra: dict | None = None,
                  freshness: dict | None = None,
                  sources: list | None = None,
                  parent: str | None = None) -> dict:
    meta = {"summary": title[:80], "daily_loop": True,
            "advisory_only": True}
    meta.update(meta_extra or {})
    payload = {
        "from": LOOP_DAEMON,
        "kind": "milestone",
        "title": title,
        "body": body,
        "source": LOOP_DAEMON,
        "confidence": "measured",
        "visibility": "members",
        "evidence": [WIKI_JOURNAL_URL],
        "project": TG_PROJECT,
        "card": PROGRAM_CARD,
        "sinks": ["board", "telegram", "json"],
        "idempotency_key": idem,
        "occurred_at": _now_iso(),
        "meta": meta,
    }
    # ReportEvent schema v2 (card tg-report-event-schema-freshness):
    # freshness{as_of,kind} drives the ·live/·EOD badge suffix the
    # TelegramSink renderer puts on every number line; sources names
    # the data provenance.
    if freshness:
        payload["freshness"] = freshness
    if sources:
        payload["sources"] = sources
    if parent:
        payload["parent"] = parent
    if dry_run:
        return {"dry_run": True, "would_post": title}
    return sa.post_json(f"{sa.board_api_base()}/publish", payload)


def push_journal_wiki(records: list[dict], marks: dict,
                      loop_state: dict):
    """Render + push the shared journal page. The dedupe hash lives in
    loop_state.json (this job's own state) — state.json stays purely
    shadow-alerts-owned; a redundant same-content push by the other job
    is cheap and rare."""
    text = sa.render_journal_page(records, marks)
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    wj = loop_state.setdefault("wiki_journal", {})
    if digest == wj.get("hash"):
        return None
    r = sa.post_json(f"{sa.board_api_base()}/wiki/page",
                     {"from": LOOP_DAEMON,
                      "title": sa.WIKI_JOURNAL_TITLE, "wikitext": text,
                      "summary": f"daily-loop journal regen "
                                 f"({len(records)} entries)"},
                     timeout=90)
    wj.update({"title": sa.WIKI_JOURNAL_TITLE, "hash": digest,
               "pushed_at": _now_iso(), "result": r})
    return r


# --- Phase 2: intraday tracking ------------------------------------------------------
#
# kind="track" records are journal evidence only — they sit outside the
# position family like plan/reconcile, so _fold_journal keeps them as
# their own rows and no scoreboard/mark path consumes them. marks.jsonl
# rows use the same trading-daily-marks/v1 schema as reconcile marks;
# same-date ordering keeps the freshest appended mark winning
# (midday < close < reconcile).

# The 17:15 collector is the bulk refresher; track tops up only the
# tracked names + index conditioners through the same fetch/merge.
TRACK_FETCH_DAYS = 10
# Material-deviation thresholds (noise policy: these are the ONLY
# classes that may reach TG//publish).
TRACK_UNREALIZED_MATERIAL_PCT = 5.0   # |unrealized vs entry|
TRACK_DAY_MOVE_MATERIAL_PCT = 4.0     # |mark vs prev-session close|
TRACK_FILL_MATERIAL_PCT = 2.0         # bridge fill vs assumed (pre-fill EOD)
# Escalation bands for the throttle signature — a worsening deviation
# re-alerts, a persisting one does not (progress throttled, never a
# heartbeat).
TRACK_UNREALIZED_BANDS = (5.0, 10.0)
TRACK_DAYMOVE_BANDS = (4.0, 7.0)
# Index conditioners always refreshed for plan checks even when no
# positions are open.
TRACK_INDEX_SYMBOLS = ("^SET.BK", "^MAI.BK")


ICT = timezone(timedelta(hours=7))


def _ict_ts_iso(ts) -> str:
    return datetime.fromtimestamp(
        float(ts), tz=ICT).isoformat(timespec="minutes")


def _yahoo_symbol(ticker: str) -> str:
    """journal ticker -> Yahoo symbol for the 1h top-up fetch."""
    t = str(ticker).upper().lstrip("^")
    if t.endswith(".BK"):
        t = t[:-3]
    if t == "MAI":
        return "^MAI.BK"
    if t in ("SET", "SET50", "SET100", "SETHD"):
        return f"^{t}.BK"
    return f"{t}.BK"


def _refresh_intraday(data_dir: Path, symbols: list, log) -> dict:
    """Top up data/set_intraday 1h CSVs for `symbols` (Yahoo form) via
    collect_set_intraday's own fetch_chart + merge_csv — the same
    append/dedupe convention the 17:15 collector uses, scoped to the
    tracked names so a track run stays a handful of requests."""
    intraday = Path(data_dir) / "set_intraday"
    intraday.mkdir(parents=True, exist_ok=True)
    out = {}
    for sym in symbols:
        try:
            rows, _meta = csi.fetch_chart(sym, "1h", TRACK_FETCH_DAYS)
            stem = csi.safe_symbol(sym)
            added, total = csi.merge_csv(
                intraday / f"{stem}_1h.csv", rows)
            out[sym] = {"rows_fetched": len(rows), "added": added,
                        "rows_total": total}
        except Exception as e:  # noqa: BLE001 — one bad name can't kill the pass
            out[sym] = {"error": str(e)[:160]}
            log(f"intraday refresh {sym}: {e}")
    return out


def _intraday_session(intraday_dir: Path, ticker: str,
                      day: str) -> dict:
    """1h-bar session view for `day` (ICT date).

    mark/mark_ts = last bar close on `day` — None when the archive has
    no bars for `day` (non-trading day, pre-open run, fetch failure);
    latest_px/latest_day always carry the freshest bar for stale
    display. prev_close = last bar of the previous session in the file
    (day-move baseline)."""
    out = {"mark": None, "mark_ts": None, "mark_day": None,
           "prev_close": None, "n_bars": 0,
           "latest_px": None, "latest_day": None}
    if not intraday_dir or not Path(intraday_dir).exists():
        return out
    f = Path(intraday_dir) / f"{_intraday_symbol(ticker)}_1h.csv"
    if not f.exists():
        return out
    try:
        df = pd.read_csv(f)
        df["d"] = [_ict_date_of_ts(t) for t in df["ts"]]
        df = df.sort_values("ts")
    except Exception:
        return out
    if df.empty:
        return out
    out["latest_day"] = str(df["d"].iloc[-1])
    try:
        out["latest_px"] = float(df["close"].iloc[-1])
    except (TypeError, ValueError):
        pass
    today = df[df["d"] == day]
    out["n_bars"] = int(len(today))
    if today.empty:
        return out
    last = today.iloc[-1]
    try:
        out["mark"] = float(last["close"])
        out["mark_ts"] = _ict_ts_iso(last["ts"])
        out["mark_day"] = day
    except (TypeError, ValueError):
        pass
    prev_days = sorted(d for d in df["d"].unique() if str(d) < day)
    if prev_days:
        try:
            out["prev_close"] = float(
                df[df["d"] == prev_days[-1]].iloc[-1]["close"])
        except (TypeError, ValueError):
            pass
    return out


def _eod_close_before(data_dir: Path, ticker: str,
                      before: str) -> float | None:
    """Latest EOD close strictly before `before` (ISO date) — the
    'assumed price' a plan/bridge entry was written against. Same file
    chain as eod_mark (set100 -> set50 -> pit_stocks; mai.csv for MAI)
    but date-filtered, unlike eod_mark's latest-close shortcut."""
    data_dir = Path(data_dir)
    t = str(ticker).upper()
    cands = ([data_dir / "mai.csv"] if t == "MAI" else [
        data_dir / "set100_stocks" / f"{t}.csv",
        data_dir / "set50_stocks" / f"{t}.csv",
        data_dir / "set_pit_stocks" / f"{t}.csv"])
    for p in cands:
        if not p.exists():
            continue
        try:
            df = pd.read_csv(p, parse_dates=["date"])
            df = df[df["date"] < pd.Timestamp(before)]
            if df.empty:
                continue
            v = float(df.iloc[-1]["close"])
            if np.isfinite(v) and v > 0:
                return v
        except Exception:
            continue
    return None


def _tracked_positions(folded: list[dict]) -> list[dict]:
    """Open plan positions — real journal positions plus open
    plan-bridge episodes (the paper executions of the day's plans).
    Same (sid,ticker) scope as collect_marks, but keeps the record so
    entry/fill/invalidation fields survive."""
    out = []
    for r in folded:
        if r.get("status") != "open":
            continue
        sid, tk = r.get("strategy_id", ""), r.get("ticker")
        if not sid or not tk:
            continue
        det = r.get("detail") or {}
        sh = det.get("shadow") or {}
        out.append({
            "journal_id": r.get("journal_id"),
            "strategy_id": sid, "god": r.get("god"), "ticker": tk,
            "kind": "bridge" if _is_open_bridge(r) else "position",
            "entry_px": det.get("entry_close") or det.get("entry_px")
                        or sh.get("entry_px"),
            "entry_date": sh.get("entry_date")
                          or det.get("entry_date") or r.get("as_of"),
            "plan_date": sh.get("plan_date"),
            "exit_rule": sh.get("exit_rule"),
            "side": sh.get("side") or "long",
        })
    return out


def _band(abs_pct: float, bands) -> int:
    return sum(1 for b in bands if abs_pct >= b)


def _position_track_row(pos: dict, sess: dict, data_dir: Path) -> dict:
    """One tracked position's intraday row: mark, unrealized P&L,
    day move, fill quality vs assumed."""
    row = dict(pos)
    row.update(sess)
    fresh = sess.get("mark") is not None
    row["fresh"] = fresh
    try:
        e = float(pos.get("entry_px"))
        if fresh and e > 0:
            row["unrealized_pct"] = round(
                (float(sess["mark"]) / e - 1) * 100, 3)
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    try:
        pc = float(sess.get("prev_close"))
        if fresh and pc > 0:
            row["day_ret_pct"] = round(
                (float(sess["mark"]) / pc - 1) * 100, 3)
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    if pos.get("kind") == "bridge" and pos.get("entry_px") \
            and pos.get("entry_date"):
        assumed = _eod_close_before(data_dir, pos["ticker"],
                                    str(pos["entry_date"]))
        row["assumed_px"] = assumed
        try:
            e = float(pos["entry_px"])
            if assumed and e > 0:
                row["fill_vs_assumed_pct"] = round(
                    (e / float(assumed) - 1) * 100, 3)
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    return row


def _deviation(kind: str, sid: str, ticker, detail: str,
               sig: str) -> dict:
    return {"kind": kind, "strategy_id": sid, "ticker": ticker,
            "detail": detail, "sig": sig}


def _position_deviations(rows: list[dict], regime: dict) -> list[dict]:
    """Material deviations from fresh position marks. Stale marks
    (mark_day != today / no bars) produce nothing — a quiet or
    non-trading check must never alert on yesterday's prices."""
    out = []
    sma200 = ((regime.get("mai") or {}).get("sma200"))
    for row in rows:
        if not row.get("fresh"):
            continue
        sid, tk = row.get("strategy_id"), row.get("ticker")
        unreal = row.get("unrealized_pct")
        if unreal is not None and abs(unreal) >= \
                TRACK_UNREALIZED_MATERIAL_PCT:
            out.append(_deviation(
                "unrealized", sid, tk,
                f"{tk} unrealized {_pct(unreal / 100)} vs entry "
                f"{row.get('entry_px')} (mark {row.get('mark')})",
                f"unreal:{sid}:{tk}:b{_band(abs(unreal), TRACK_UNREALIZED_BANDS)}"))
        dm = row.get("day_ret_pct")
        if dm is not None and abs(dm) >= TRACK_DAY_MOVE_MATERIAL_PCT:
            out.append(_deviation(
                "day-move", sid, tk,
                f"{tk} {_pct(dm / 100)} vs prev close "
                f"{row.get('prev_close')} (mark {row.get('mark')})",
                f"daymove:{sid}:{tk}:b{_band(abs(dm), TRACK_DAYMOVE_BANDS)}"))
        fqa = row.get("fill_vs_assumed_pct")
        if fqa is not None and abs(fqa) >= TRACK_FILL_MATERIAL_PCT:
            out.append(_deviation(
                "fill-quality", sid, tk,
                f"{tk} bridge fill {row.get('entry_px')} vs assumed "
                f"{row.get('assumed_px')} ({_pct(fqa / 100)})",
                f"fill:{sid}:{tk}"))
        # bridge exit rules evaluated at the fresh mark
        if row.get("exit_rule") == "px<sma200" and sma200 is not None:
            try:
                if float(row["mark"]) < float(sma200):
                    out.append(_deviation(
                        "invalidation", sid, tk,
                        f"{tk} {row['mark']} < SMA200 "
                        f"{round(float(sma200), 2)} intraday — bridge "
                        "exit rule px<sma200",
                        f"invalid:{sid}:{tk}"))
            except (TypeError, ValueError):
                pass
    return out


def _track_plan_checks(positions: list[dict], records: list[dict],
                       regime: dict, day: str) -> tuple[list, list]:
    """Re-check today's plan conditioners against the live overlay.

    Only FRESH overlays count (regime_postclose marks the overlay
    close_source=set_intraday_1h when today's bar landed) — an
    invalidation verdict on stale EOD data would be a false alert.
    Returns (checks, deviations); arm-flips stay informational — the
    17:30 reconcile makes the authoritative close call."""
    mai = regime.get("mai") or {}
    setr = regime.get("set") or {}
    mai_fresh = mai.get("close_source") == "set_intraday_1h"
    set_fresh = setr.get("close_source") == "set_intraday_1h"
    mai_breach = mai_fresh and mai.get("px") is not None \
        and mai.get("sma200") is not None and mai["px"] < mai["sma200"]
    mom6 = setr.get("mom6_126d")
    mom6_down = set_fresh and mom6 is not None and mom6 <= 0
    checks, deviations = [], []
    todays_plans = [r for r in records
                    if r.get("kind") == "plan" and r.get("as_of") == day]
    for pr in todays_plans:
        sid = pr.get("strategy_id")
        det = pr.get("detail") or {}
        what = str(det.get("what") or "")
        planned_flat = _plan_is_flat(det)
        check = {"strategy_id": sid, "planned_what": det.get("what"),
                 "invalidation_hit": False, "notes": []}
        if sid == "mai-dual-momentum":
            if not planned_flat:
                if mai_breach:
                    check["invalidation_hit"] = True
                    deviations.append(_deviation(
                        "invalidation", sid, "MAI",
                        f"MAI {mai['px']} < SMA200 "
                        f"{round(float(mai['sma200']), 2)} intraday — "
                        "plan invalidation 'MAI close < SMA200 -> "
                        "exit' breached",
                        f"invalid:{sid}:MAI"))
                elif not mai_fresh:
                    check["notes"].append("no fresh MAI bars — "
                                          "invalidation not evaluated")
            elif mai_fresh and mai.get("mom6m") is not None \
                    and mai.get("mom6m") > 0 \
                    and (mai.get("thb_mom6m") or 1) < 0:
                check["notes"].append(
                    "entry conditioners met intraday — reconcile "
                    "confirms at close")
        elif sid == "set-daily-gainer-ls":
            if not planned_flat:
                if mom6_down:
                    check["invalidation_hit"] = True
                    deviations.append(_deviation(
                        "invalidation", sid, "SET",
                        f"SET mom6 {_pct(mom6)} <= 0 intraday — plan "
                        "invalidation 'SET trailing-126d <= 0 -> flat' "
                        "breached",
                        f"invalid:{sid}:SET"))
                elif not set_fresh:
                    check["notes"].append("no fresh SET bars — "
                                          "invalidation not evaluated")
            elif set_fresh and mom6 is not None and mom6 > 0:
                check["notes"].append(
                    "SET mom6 gate armed intraday — reconcile "
                    "confirms at close")
        else:
            check["notes"].append("no intraday invalidation rule — "
                                  "month-end/selection gates only")
        checks.append(check)
    return checks, deviations


def track_record(day: str, slot: str, rows: list[dict],
                 plan_checks: list, deviations: list,
                 material: bool, refresh: dict,
                 regime_asof: str | None) -> dict:
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"daily-loop:track:{day}:{slot}",
        "strategy_id": "daily-loop",
        "god": "Daily Trading Loop",
        "horizon": "H0-day",
        "kind": "track", "as_of": day, "ticker": None,
        "action": "track",
        "detail": {"track_date": day, "slot": slot,
                   "positions": rows,
                   "plan_checks": plan_checks,
                   "deviations": deviations,
                   "material": material,
                   "refresh": refresh,
                   "regime_as_of": regime_asof},
        "status": "closed", "outcome": None, "at": _now_iso(),
    }


def track_text(day: str, slot: str, rows: list[dict],
               plan_checks: list, deviations: list,
               regime: dict) -> str:
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    n_fresh = sum(1 for r in rows if r.get("fresh"))
    lines = [f"SET intraday track — {day} {slot} ICT "
             f"({n_fresh}/{len(rows)} positions fresh)",
             f"SET {s.get('close', '—')} "
             f"(mom6 {_pct(s.get('mom6_126d'))}) | MAI {m.get('px', '—')}"
             f" vs SMA200 {_pct(m.get('dist_sma200'))}"]
    for r in rows:
        if not r.get("fresh"):
            continue
        bits = [f"{_pct(r['unrealized_pct'] / 100)} vs entry"
                if r.get("unrealized_pct") is not None else "—",
                f"day {_pct(r['day_ret_pct'] / 100)}"
                if r.get("day_ret_pct") is not None else ""]
        if r.get("kind") == "bridge":
            fqa = r.get("fill_vs_assumed_pct")
            bits.append("fill " + (_pct(fqa / 100)
                                   if fqa is not None else "n/a"))
        lines.append(
            f"• {r.get('ticker')} ({r.get('strategy_id')}) "
            f"{r.get('mark')} @ {r.get('mark_ts') or '?'} ICT — "
            + ", ".join(b for b in bits if b))
    if deviations:
        lines.append("MATERIAL DEVIATIONS:")
        for d in deviations:
            lines.append(f"• [{d['kind']}] {d['detail']}")
    else:
        inv = [c for c in plan_checks if c.get("invalidation_hit")]
        lines.append("No material deviation"
                     + (f"; {len(inv)} invalidation hit(s) pending"
                        if inv else " — quiet check"))
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


def _track_sig(deviations: list) -> str | None:
    """Episode-scoped material signature — sorted categorical sig keys
    (kind+sid+ticker+band). Same material set -> same sig -> throttled;
    any change (new/worse/resolved-then-recurring) -> new sig -> fire."""
    if not deviations:
        return None
    keys = sorted(d["sig"] for d in deviations)
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()[:12]


def run_track(a, log) -> int:
    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    day = _ict_today()
    now_ict = datetime.now(timezone.utc) + timedelta(hours=7)
    slot = a.slot or ("midday" if now_ict.hour < 14 else "close")

    records = sa.journal_read(state_dir)
    folded = sa._fold_journal(records)
    existing_ids = {r.get("journal_id") for r in records}
    positions = _tracked_positions(folded)
    intraday_dir = Path(data_dir) / "set_intraday"

    # top up the archive: tracked names + index conditioners
    fetch_syms = []
    for p in positions:
        ys = _yahoo_symbol(p["ticker"])
        if ys not in fetch_syms:
            fetch_syms.append(ys)
    for ys in TRACK_INDEX_SYMBOLS:
        if ys not in fetch_syms:
            fetch_syms.append(ys)
    if a.dry_run or a.no_fetch:
        refresh = {"skipped": ("dry-run" if a.dry_run else "--no-fetch")
                   + " — archive as-is"}
    else:
        refresh = _refresh_intraday(data_dir, fetch_syms, log)

    regime = regime_postclose(data_dir, day)
    rows, mark_records = [], []
    for pos in positions:
        sess = _intraday_session(intraday_dir, pos["ticker"], day)
        row = _position_track_row(pos, sess, data_dir)
        rows.append(row)
        mark_records.append({
            "date": day, "strategy_id": pos["strategy_id"],
            "ticker": pos["ticker"], "slot": slot,
            "mark_ts": sess.get("mark_ts"),
            "close": sess.get("mark"),
            "source": "set_intraday_1h" if sess.get("mark")
                      else "unmarked"})

    pos_devs = _position_deviations(rows, regime)
    plan_checks, plan_devs = _track_plan_checks(
        positions, records, regime, day)
    deviations = pos_devs + plan_devs
    material = bool(deviations)
    sig = _track_sig(deviations)

    loop = load_loop_state(state_dir)
    track_state = loop.setdefault("track", {})
    last_sig = ((track_state.get("alert") or {}).get("sig"))
    fire = material and sig != last_sig
    body = track_text(day, slot, rows, plan_checks, deviations, regime)
    title = (f"SET intraday track {day} {slot} — "
             f"{len(deviations)} material deviation(s)")
    idem = "daily-track:" + day + ":" + slot + ":" + (sig or "quiet")

    results = {"slot": slot, "n_positions": len(rows),
               "n_fresh": sum(1 for r in rows if r.get("fresh")),
               "plan_checks": len(plan_checks),
               "deviations": deviations,
               "material": material, "sig": sig,
               "alert_fire": fire}
    if not a.dry_run:
        rec = track_record(day, slot, rows, plan_checks, deviations,
                           material, refresh, regime.get("as_of"))
        if rec["journal_id"] in existing_ids:
            results["journal_appended"] = 0
            log(f"track {day}:{slot} journal record exists — "
                "first run wins (marks/publish still evaluated)")
        else:
            sa.journal_append(state_dir, rec)
            records = records + [rec]
            results["journal_appended"] = 1
        # marks.jsonl is append-only — skip rows already landed verbatim
        # (same bar -> same mark_ts) so manual reruns don't duplicate.
        seen = set()
        mp = state_dir / "marks.jsonl"
        if mp.exists():
            for ln in mp.read_text().splitlines():
                try:
                    m = json.loads(ln)
                except ValueError:
                    continue
                seen.add((m.get("date"), m.get("strategy_id"),
                          m.get("ticker"), m.get("slot"),
                          m.get("mark_ts"), m.get("close"),
                          m.get("source")))
        fresh_marks = [m for m in mark_records
                       if (m["date"], m["strategy_id"], m["ticker"],
                           m["slot"], m.get("mark_ts"), m.get("close"),
                           m.get("source")) not in seen]
        results["marks_appended"] = len(fresh_marks)
        sa.marks_append(state_dir, fresh_marks)
        if fire:
            if not a.no_tg:
                # market consolidation: reply under the day's 08:45
                # brief anchor (reply-chain; market topic when enabled)
                anch = _market_anchor(loop, day)
                results["chabagold"] = _tg_send(
                    body, reply_to=anch.get("message_id"),
                    thread_id=market_topic_id())
                log(f"chabagold: {results['chabagold']}")
            if not a.no_publish:
                try:
                    results["publish"] = publish_event(
                        title, body[:3500], idem, dry_run=False,
                        meta_extra={"deviations": [
                            d["detail"] for d in deviations[:10]],
                            "slot": slot,
                            "market_anchor":
                                (_market_anchor(loop, day)
                                 .get("message_id"))},
                        freshness={"kind": "live", "as_of": day},
                        sources=["set_intraday_1h", "yahoo-1h"],
                        parent=f"daily-brief-{day}")
                except Exception as e:
                    results["publish_error"] = str(e)
                    log(f"publish FAILED: {e}")
            track_state["alert"] = {"sig": sig, "at": _now_iso(),
                                    "day": day, "slot": slot,
                                    "n_deviations": len(deviations)}
        elif material:
            results["publish"] = ("throttled — unchanged material "
                                  "deviation set")
            results["chabagold"] = "skipped — unchanged material set"
        else:
            results["publish"] = "skipped — no material deviation"
            track_state["alert"] = None
        marks_overlay = sa.overlay_marks(
            eod_marks_for_positions(records, data_dir), state_dir,
            regime.get("as_of"))
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records,
                                                    marks_overlay, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        track_state[f"{day}:{slot}"] = {
            "at": _now_iso(), "positions": len(rows),
            "fresh": results["n_fresh"],
            "deviations": len(deviations),
            "material": material, "sig": sig,
            "refresh_errors": sum(
                1 for v in (refresh or {}).values()
                if isinstance(v, dict) and v.get("error"))}
        save_loop_state(state_dir, loop)
    else:
        log("dry-run: no journal/marks/refresh/publish/tg/wiki writes")

    print(json.dumps({"mode": "track", "date": day,
                      "regime_as_of": regime.get("as_of"),
                      "positions": rows,
                      "plan_checks": plan_checks,
                      **results}, indent=2, ensure_ascii=False))
    return 0


# --- modes -----------------------------------------------------------------------------

def run_brief(a, log) -> int:
    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    day = _ict_today()

    shadow_state = sa.load_state(state_dir)
    records = sa.journal_read(state_dir)
    existing_ids = {r.get("journal_id") for r in records}
    registry = sw.load_registry()
    regime = regime_inputs(data_dir)
    folded = sa._fold_journal(records)
    ledger = sector_ledger_tail()
    loop = load_loop_state(state_dir)
    triggers = trigger_metrics(data_dir, regime, day, ledger)
    shadow_summaries = shadow_summary_for_plan(loop)

    # Registry milestone check (card trading-program-tg-milestone-events):
    # diff strategy-registry.json status/verdict signatures + declared
    # holdout windows against loop_state; when anything fires, ONE
    # aggregated /publish milestone goes out (board+telegram+json sinks)
    # — milestone-only, never a heartbeat. First run seeds silently.
    ms_events, ms_state = rm.diff(loop.get("registry_milestones"),
                                  registry, day)
    ms_summary = ([f"{e['kind']}:{e['label']}" for e in ms_events]
                  if ms_events else "quiet")

    plans, plan_recs = [], []
    for defn in active_strategies(registry):
        sid = defn["id"]
        strat_state = (shadow_state.get("strategies") or {}).get(sid) or {}
        builder = PLAN_BUILDERS.get(sid)
        try:
            if builder is None and defn.get("plan"):
                # V1 generic rule-plan: registry-declared
                # plan:{cadence,gate_inputs,entry_text,exit_text,
                # review_note} rendered mechanically — trendline Gods
                # need zero new Python.
                plan = plan_declared(defn, strat_state, regime, folded)
            elif builder is None:
                plan = _plan(sid, defn, "monitor — no daily adapter yet",
                             "n/a", "active registry strategy without a "
                             "brief adapter", "n/a",
                             {}, _open_positions(folded, sid))
            elif sid == "sector-mom12":
                plan = builder(defn, strat_state, regime, folded, ledger)
            else:
                plan = builder(defn, strat_state, regime, folded)
            plan["trigger"] = triggers.get(sid)
            plan["shadow_book"] = shadow_summaries.get(sid)
            plans.append(plan)
            rec = plan_record(plan, day)
            if rec["journal_id"] not in existing_ids:
                plan_recs.append(rec)
        except Exception as e:
            log(f"{sid}: plan build failed: {e}")
            plans.append(_plan(sid, defn, f"plan error: {e}", "n/a",
                               "builder exception", "n/a", [], []))

    n_open = sum(1 for r in folded
                 if r.get("status") == "open"
                 and r.get("kind") in ("entry", "position"))
    trig_lines = [("SET" if k == "_market" else k) + ": " + triggers[k]
                  for k in trigger_order() if triggers.get(k)]
    sh_lines = shadow_book_lines(loop, folded)
    radar = sector_potential_block(data_dir, ledger, regime)
    body_full = brief_text(day, plans, regime, n_open,
                           regime.get("errors"),
                           shadow_lines=sh_lines, trigger_lines_=trig_lines,
                           sector=radar)
    # market consolidation (tg-market-brief-consolidation): the one
    # 08:45 message absorbs the 07:20 buy-zone screen card + the
    # wiki-market-news-digest items — screen card_text + sectioned
    # news links ride the long-form /publish body.
    screen = screen_summary(data_dir)
    news = news_items(day)
    if screen and screen.get("card_text"):
        body_full += "\n\n" + str(screen["card_text"])
    if news:
        body_full += "\n\nMarket news (wiki desk):\n" + "\n".join(
            f"- [{it['title']}]({it.get('link') or ''}) — "
            f"{it.get('source') or it.get('section')}"
            for it in news)
    body_full = body_full[:3400]
    # V2 two-tier brief: TG + /publish carry the consolidated market
    # card (brief + screen + news, photo-caption budget); the full
    # detail body is kept in loop_state for audit (the wiki journal
    # plan table + reconcile body carry it durably).
    body = market_brief_text(day, plans, regime, n_open,
                             regime.get("errors"), sector=radar,
                             screen=screen, news=news)
    title = f"SET daily brief {day} — pre-open"
    idem = "daily-brief:" + day + ":" + hashlib.sha256(
        body.encode()).hexdigest()[:8]

    results = {"n_plans": len(plans), "journal_appended": len(plan_recs),
               "registry_milestones": ms_summary}
    if not a.dry_run:
        for rec in plan_recs:
            sa.journal_append(state_dir, rec)
        records = records + plan_recs
        # plan->paper bridge: register hypothetical entries for non-flat
        # plans; the reconcile fills them at the next session's 1h open
        pend = loop.setdefault("bridge_pending", {})
        open_keys = {f"{r.get('strategy_id')}:{r.get('ticker')}"
                     for r in folded if _is_open_bridge(r)}
        n_pending_new = 0
        for p in plans:
            b = p.get("bridge")
            if not b:
                continue
            key = f"{p['strategy_id']}:{b['instrument']}"
            if key in pend or key in open_keys:
                continue
            pend[key] = {
                "strategy_id": p["strategy_id"],
                "instrument": b["instrument"],
                "side": b.get("side", "long"),
                "exit_rule": b.get("exit_rule"),
                "plan_date": day, "created": _now_iso(),
                "god": p.get("god")}
            n_pending_new += 1
        if n_pending_new:
            log(f"bridge: {n_pending_new} pending hypothetical "
                f"entr{'y' if n_pending_new == 1 else 'ies'} registered")
            results["bridge_pending_new"] = n_pending_new
        topic = ensure_market_topic_id()
        if not a.no_tg:
            # ONE market message: market_chart PNG as a
            # photo-with-caption; text-only fallback keeps the day's
            # thread anchor alive when the chart/photo path fails.
            chart = _market_chart_png(data_dir, day)
            resp = _tg_send_photo(chart, caption=body,
                                  thread_id=topic) if chart else None
            if not (resp and resp.get("ok")):
                resp = _tg_send(body, thread_id=topic)
            results["chabagold"] = resp
            _market_anchor_set(loop, day, resp, topic)
            log(f"chabagold: {results['chabagold']}")
        if not a.no_publish:
            try:
                photo = _trendlines_photo(regime, data_dir, day,
                                          state_dir)
                results["publish"] = publish_event(
                    title, body_full, idem, dry_run=False,
                    meta_extra=({"tg_photo_path": photo,
                                 "market_topic": topic,
                                 "market_anchor": True}
                                if photo else
                                {"market_topic": topic,
                                 "market_anchor": True}),
                    # pre-open brief: regime conditioners are the last
                    # completed daily rows — prior-session EOD marks
                    freshness={"kind": "eod",
                               "as_of": regime.get("as_of")},
                    sources=["set.csv", "mai.csv", "donchian-index",
                             "sector-ledger", "journal"])
            except Exception as e:
                results["publish_error"] = str(e)
                log(f"publish FAILED: {e}")
        # Registry milestones: ONE aggregated /publish when the diff
        # fired (holdout close / verdict flip / promote-retire). State
        # commits only on publish success (or --no-publish) so a failed
        # post retries next run instead of being swallowed.
        ms_ok = True
        if ms_events and not a.no_publish:
            try:
                mt, mb = rm.summarize(ms_events)
                results["registry_milestone_publish"] = rm.publish(
                    mt, mb, ms_events, day)
                log(f"registry milestones: {mt}")
            except Exception as e:
                ms_ok = False
                results["registry_milestone_publish_error"] = str(e)
                log(f"registry milestone publish FAILED: {e}")
        if ms_ok or a.no_publish:
            loop["registry_milestones"] = ms_state
        marks = sa.overlay_marks(
            eod_marks_for_positions(records, data_dir), state_dir,
            regime.get("as_of"))
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records, marks, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        loop["briefs"][day] = {"at": _now_iso(), "plans": len(plans),
                               "card_lines": len(body.splitlines()),
                               "regime_as_of": regime.get("as_of"),
                               "errors": regime.get("errors"),
                               "triggers": triggers,
                               "sector_radar": (
                                   {"screen_date": radar.get("screen_date"),
                                    "groups_src": radar.get("groups_src"),
                                    "n_picks": len(radar.get("picks") or []),
                                    "counter_regime":
                                        radar.get("counter_regime")}
                                   if radar else None),
                               "full_body": body_full,
                               "market": {"topic": topic,
                                          "screen": bool(screen),
                                          "news_items": len(news)},
                               "shadow_books": list(
                                   (loop.get("shadow_book") or {}).keys())}
        save_loop_state(state_dir, loop)
    else:
        log("dry-run: no journal/publish/tg/wiki writes")

    print(json.dumps({"mode": "brief", "date": day,
                      "regime_as_of": regime.get("as_of"),
                      "regime_errors": regime.get("errors"),
                      "plans": [{"sid": p["strategy_id"],
                                 "what": p["what"],
                                 "when": p["when"]} for p in plans],
                      **results}, indent=2, ensure_ascii=False))
    return 0


def run_reconcile(a, log) -> int:
    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    day = _ict_today()

    records = sa.journal_read(state_dir)
    folded = sa._fold_journal(records)
    regime = regime_postclose(data_dir, day)

    marks, mark_records = collect_marks(state_dir, records, data_dir, day)
    src_counts: dict[str, int] = {}
    for m in mark_records:
        s = str(m.get("source") or "unmarked")
        src_counts[s] = src_counts.get(s, 0) + 1
    marks_summary = {
        "marked": sum(1 for m in mark_records if m.get("close") is not None),
        "stale": sum(1 for m in mark_records if m.get("close") is None),
        "as_of": day, "src": src_counts,
    }

    # plan checks: re-evaluate each of today's plan conditioners with
    # post-close marks where possible
    plan_checks, deviations = [], []
    todays_plans = [r for r in records
                    if r.get("kind") == "plan" and r.get("as_of") == day]
    for pr in todays_plans:
        sid = pr.get("strategy_id")
        det = pr.get("detail") or {}
        check = {"strategy_id": sid,
                 "planned_what": det.get("what"),
                 "deviation": False, "note": ""}
        if sid == "mai-dual-momentum":
            mai_now = regime.get("mai") or {}
            planned_flat = "flat" in str(det.get("what") or "").lower()
            # invalidation: plan said hold/long and MAI closed < SMA200
            if not planned_flat and mai_now.get("sma200") and \
                    mai_now.get("px") is not None and \
                    mai_now["px"] < mai_now["sma200"]:
                check["deviation"] = True
                check["note"] = (f"MAI {mai_now['px']} < SMA200 "
                                 f"{mai_now['sma200']} post-close — "
                                 "invalidation likely")
                deviations.append(
                    f"{sid}: MAI {mai_now['px']} < SMA200 "
                    f"{mai_now['sma200']} — invalidation likely")
            # entry arm: plan said flat but conditioners now met
            elif planned_flat and mai_now.get("mom6m") is not None and \
                    mai_now.get("thb_mom6m") is not None and \
                    mai_now["mom6m"] > 0 and mai_now["thb_mom6m"] < 0:
                check["deviation"] = True
                check["note"] = ("dual-momentum entry conditioners met "
                                 "post-close — go-long expected at next "
                                 "signal refresh")
                deviations.append(
                    f"{sid}: MAI entry conditioners met post-close "
                    f"(mom6m {_pct(mai_now['mom6m'])}, thb "
                    f"{_pct(mai_now['thb_mom6m'])})")
            if not check["note"]:
                check["note"] = "plan conditions unchanged post-close"
        elif sid == "set-daily-gainer-ls":
            mom6 = (regime.get("set") or {}).get("mom6_126d")
            planned_flat = "flat" in str(det.get("what") or "").lower()
            now_flat = mom6 is not None and mom6 <= 0
            if mom6 is not None and planned_flat != now_flat:
                check["deviation"] = True
                check["note"] = (f"mom6 gate flipped post-close: plan "
                                 f"{'flat' if planned_flat else 'armed'}, "
                                 f"now {'flat' if now_flat else 'armed'}")
                deviations.append(
                    f"{sid}: SET mom6 {_pct(mom6)} flipped gate state")
            else:
                check["note"] = "plan conditions unchanged post-close"
        elif sid == "trend-donchian-index":
            plan_legs = ((det.get("conditioners") or {})
                         .get("donchian_legs") or {})
            now_legs = regime.get("donchian_index") or {}
            flips = [f"{leg} {pl.get('state')}->{(now_legs.get(leg) or {}).get('state')}"
                     for leg, pl in plan_legs.items()
                     if pl.get("state")
                     and (now_legs.get(leg) or {}).get("state")
                     and pl["state"] != now_legs[leg]["state"]]
            if flips:
                check["deviation"] = True
                check["note"] = ("Donchian leg state flipped post-close: "
                                 + ", ".join(flips))
                deviations.append(
                    f"{sid}: Donchian transition at today's close — "
                    + ", ".join(flips))
            else:
                check["note"] = "plan conditions unchanged post-close"
        else:
            check["note"] = "plan conditions unchanged post-close"
        plan_checks.append(check)

    # closures since last reconcile (bootstrap: last 7d on first run)
    loop = load_loop_state(state_dir)
    recon_days = sorted(loop.get("reconciles") or {})
    last_recon = recon_days[-1] if recon_days else None
    floor = (datetime.now(timezone.utc) + timedelta(hours=7)
             - timedelta(days=7)).date().isoformat()
    closures = []
    for r in folded:
        if r.get("kind") not in ("entry", "exit", "position"):
            continue
        out = r.get("outcome") or {}
        exd = out.get("exit_date")
        if not exd or exd > day:
            continue
        if last_recon:
            if exd <= last_recon:
                continue
        elif exd < floor:
            continue
        cls, attr = outcome_class(r)
        closures.append({
            "journal_id": r.get("journal_id"),
            "strategy_id": r.get("strategy_id"),
            "ticker": r.get("ticker"), "exit_date": exd,
            "outcome_class": cls,
            "net_pct": out.get("actual_net_return_pct"),
            "attribution": attr,
            "exit_reason": out.get("exit_reason")})

    # --- v2: plan->paper bridge + shadow books --------------------------
    intraday_dir = Path(data_dir) / "set_intraday"
    pend = loop.setdefault("bridge_pending", {})
    try:
        registry = sw.load_registry()
    except Exception:
        registry = {"strategies": []}

    def _defn(sid):
        try:
            return sw.strategy_def(registry, sid)
        except Exception:
            return {}

    # 1) cancel pendings whose latest plan went flat; expire stale ones;
    #    fill survivors at today's first 1h-bar open
    todays_plan_flat = {}
    for pr in records:
        if pr.get("kind") == "plan" and pr.get("as_of") == day:
            todays_plan_flat[pr.get("strategy_id")] = _plan_is_flat(
                pr.get("detail") or {})
    cancelled, filled, bridge_open_recs = [], [], []
    for key, pd_ in list(pend.items()):
        sid = pd_.get("strategy_id")
        if sid in todays_plan_flat and todays_plan_flat[sid]:
            del pend[key]
            cancelled.append(key)
            continue
        try:
            age = (pd.Timestamp(day)
                   - pd.Timestamp(pd_.get("plan_date"))).days
        except Exception:
            age = 0
        if age > BRIDGE_MAX_PENDING_DAYS:
            del pend[key]
            cancelled.append(key + " (expired)")
            continue
        px, src = _session_open_px(intraday_dir,
                                   pd_.get("instrument"), day)
        if px is None:
            continue  # not a trading day / no bars — stays pending
        rec_b = bridge_open_record(
            sid, _defn(sid), pd_.get("instrument"),
            pd_.get("side", "long"), pd_.get("plan_date"), day, px,
            src, pd_.get("exit_rule"))
        bridge_open_recs.append(rec_b)
        del pend[key]
        filled.append({"strategy_id": sid,
                       "instrument": pd_.get("instrument"),
                       "entry_px": px, "fill": src})
        log(f"bridge filled {sid} {pd_.get('instrument')} @ {px} ({src})")

    # 2) shadow books: daily counterfactual marks
    existing_jids = {r.get("journal_id") for r in records}
    shadow_recs = []
    try:
        set_cal = _close_series(Path(data_dir) / "set.csv").index
    except Exception:
        set_cal = None
    ledger = sector_ledger_tail()
    mai_px = (regime.get("mai") or {}).get("px")
    for sid in SHADOW_BOOKS:
        try:
            if sid == "sector-mom12":
                if set_cal is None:
                    continue
                _sb, det = sector_shadow_step(
                    loop, data_dir, day, set_cal, ledger,
                    intraday_dir, log)
            elif sid == "mai-dual-momentum":
                _sb, det = mai_shadow_step(loop, day, mai_px)
            else:
                continue
            rec_s = shadow_snapshot_record(sid, _defn(sid), day, det)
            if rec_s["journal_id"] not in existing_jids:
                shadow_recs.append(rec_s)
        except Exception as e:
            log(f"shadow {sid} failed: {e}")

    # 3) bridge exits: open plan-bridge positions vs their exit rules
    folded_v2 = sa._fold_journal(records + bridge_open_recs)
    bridge_exit_recs, bridge_exits = [], []
    marks_for_shadow = dict(marks)
    for r in folded_v2:
        if not _is_open_bridge(r):
            continue
        sid, tk = r.get("strategy_id"), r.get("ticker")
        sh = (r.get("detail") or {}).get("shadow") or {}
        rule = sh.get("exit_rule")
        if not rule:
            continue
        px, src = _bridge_mark(data_dir, intraday_dir, tk, day, regime)
        if px is not None:
            marks_for_shadow[(sid, tk)] = px
        if not _bridge_exit_hit(rule, regime):
            continue
        reason = {"px<sma200": "sma200/momentum-exit"}.get(
            rule, "bridge-exit")
        bridge_exit_recs.append(
            bridge_exit_record(r, day, px, src, reason))
        net_pct = None
        try:
            e = float(sh.get("entry_px"))
            if px is not None and e:
                net_pct = round(((1 + (float(px) / e - 1))
                                 * (1 - SHADOW_COST) ** 2 - 1) * 100, 4)
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        bridge_exits.append({"strategy_id": sid, "instrument": tk,
                             "exit_reason": reason,
                             "net_pct": net_pct})
        log(f"bridge exited {sid} {tk}: {reason}")

    folded_v2 = sa._fold_journal(records + bridge_open_recs
                                 + bridge_exit_recs)
    shadow = shadow_scoreboard(folded_v2, loop, marks_for_shadow)
    bridge_activity = {"filled": filled, "cancelled": cancelled,
                       "exits": bridge_exits,
                       "pending": len(pend)}

    scoreboard = compute_scoreboard(records, data_dir)
    rec = reconcile_record(day, marks_summary, plan_checks, closures,
                           deviations, scoreboard,
                           shadow=shadow, bridge_activity=bridge_activity)
    results = {"marks": marks_summary, "closures": len(closures),
               "deviations": len(deviations),
               "plan_checks": len(plan_checks),
               "shadow_books": len(shadow.get("books") or {}),
               "bridge_filled": len(filled),
               "bridge_exits": len(bridge_exits)}

    if not a.dry_run:
        sa.journal_append(state_dir, rec)
        records = records + [rec]
        for r in bridge_open_recs + shadow_recs + bridge_exit_recs:
            sa.journal_append(state_dir, r)
        records = records + bridge_open_recs + shadow_recs \
            + bridge_exit_recs
        sa.marks_append(state_dir, mark_records)
        body = reconcile_text(day, marks_summary, plan_checks, closures,
                              deviations, scoreboard, shadow=shadow,
                              bridge_activity=bridge_activity)
        if not a.no_tg:
            # market consolidation: post-close update replies under
            # the day's 08:45 brief anchor in the market thread.
            anch = _market_anchor(loop, day)
            results["chabagold"] = _tg_send(
                body, reply_to=anch.get("message_id"),
                thread_id=market_topic_id())
            log(f"chabagold: {results['chabagold']}")
        material = bool(closures or deviations)
        if material and not a.no_publish:
            title = f"SET daily reconcile {day} — {len(closures)} " \
                    f"closed, {len(deviations)} deviations"
            idem = "daily-reconcile:" + day + ":" + hashlib.sha256(
                body.encode()).hexdigest()[:8]
            try:
                results["publish"] = publish_event(
                    title, body[:3500], idem, dry_run=False,
                    meta_extra={"deviations": deviations[:10],
                                "market_anchor":
                                    (_market_anchor(loop, day)
                                     .get("message_id"))},
                    # post-close marks prefer today's set_intraday 1h
                    # bars (EOD/stored carry fallback — mark_src line
                    # in the body names the mix)
                    freshness={"kind": "live", "as_of": day},
                    sources=["set_intraday_1h", "set_pit_stocks",
                             "journal-marks"],
                    parent=f"daily-brief-{day}")
            except Exception as e:
                results["publish_error"] = str(e)
                log(f"publish FAILED: {e}")
        elif not material:
            results["publish"] = "skipped — no material deviation"
        marks_overlay = sa.overlay_marks(marks, state_dir,
                                         regime.get("as_of"))
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records,
                                                    marks_overlay, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        loop["reconciles"][day] = {"at": _now_iso(),
                                   "closures": len(closures),
                                   "deviations": deviations,
                                   "marks": marks_summary,
                                   "shadow_books": len(
                                       shadow.get("books") or {}),
                                   "bridge_filled": len(filled),
                                   "bridge_exits": len(bridge_exits)}
        save_loop_state(state_dir, loop)
    else:
        log("dry-run: no journal/marks/publish/tg/wiki writes")

    print(json.dumps({"mode": "reconcile", "date": day,
                      "regime_as_of": regime.get("as_of"),
                      "plan_checks": plan_checks,
                      "closures": closures,
                      "deviations": deviations,
                      **results}, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["brief", "reconcile", "track"])
    ap.add_argument("--slot", choices=["midday", "close"], default=None,
                    help="track slot label (journal_id + idem key); "
                         "default derives from ICT hour (<14 -> midday)")
    ap.add_argument("--data", required=True,
                    help="gold-lab data directory (live CSVs)")
    ap.add_argument("--state-dir", default="~/set-eval/shadow-alerts")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print; no state/journal/marks/"
                         "publish/tg/wiki writes")
    ap.add_argument("--no-publish", action="store_true",
                    help="skip board-api /publish (tg/wiki still run)")
    ap.add_argument("--no-wiki", action="store_true",
                    help="skip the Reports journal page push")
    ap.add_argument("--no-tg", action="store_true",
                    help="skip the ChabaGold Telegram post")
    ap.add_argument("--no-fetch", action="store_true",
                    help="track only: skip the live 1h-bar top-up fetch "
                         "(marks come from the archive as-is)")
    a = ap.parse_args()

    def log(msg):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

    if a.mode == "brief":
        return run_brief(a, log)
    if a.mode == "track":
        return run_track(a, log)
    return run_reconcile(a, log)


if __name__ == "__main__":
    sys.exit(main())
