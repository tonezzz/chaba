#!/usr/bin/env python3
"""Daily trading loop — Phase 1: pre-open brief + post-close reconcile.

Card daily-trading-loop-pre-open-opportunitie-726e7d (Tony directive
2026-12-16): 'generate top investment opportunities (what, when, why,
methods) before and after each market open, analyze reality while it's
going on, summarize when closed — evaluate/benchmark our god/strategies,
close the loop as we learn.'

Orchestration layer ON TOP of trading-shadow-alerts (shadow_alerts.py),
which stays the single writer of signal-transition journal records
(entry/exit) and staged alerts. This script adds the daily loop:

  brief      ~08:45 ICT — after shadow-alerts' 07:45 state refresh,
             before the 09:30 SET pre-open. For every active registry
             strategy/god (status incubate-paper|candidate) emit a
             structured 'plan' record {what, when, why (which
             conditioners fired), method, invalidation} into the shared
             opportunity journal, publish the consolidated brief via
             board-api /publish (kind=milestone -> 'SET stocks' TG topic
             + board comms + json ledger), post the same summary to the
             ChabaGold Telegram group (Tony routing directive
             2026-12-16, card comms), and refresh the Reports journal
             wiki page. NO-OP days are explicit plans ('flat — regime
             gate'), never silence.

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

Phase 2 (intraday tracking ~12:45/16:00) and Phase 3 (weekly learning
digest) are deliberately not in this file yet — the journal schema and
state layout leave room for them.

Advisory/paper only — there is no order path anywhere in this file.

State (runtime, shared dir with shadow-alerts, default
~/set-eval/shadow-alerts):
  journal.jsonl   append-only trading-opportunity-journal records —
                  now also kind=plan (one per active strategy per day)
                  and kind=reconcile (one per day, carries the
                  scoreboard snapshot the wiki page renders)
  marks.jsonl     append-only daily marks {date, strategy_id, ticker,
                  close, source} — latest mark per (sid,ticker) wins;
                  shadow_alerts overlays these onto its EOD panel marks
                  so the wiki 'last' column never regresses
  loop_state.json this job's own state — state.json remains
                  shadow-alerts-owned

Run:
  .venv/bin/python experiments/trading-strategy-eval/daily_loop.py \
      brief|reconcile --data <gold-lab data dir> \
      --state-dir ~/set-eval/shadow-alerts [--dry-run] [--no-publish] \
      [--no-wiki] [--no-tg]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import shadow_alerts as sa  # noqa: E402  (brings sw + journal/publish/wiki helpers)

sw = sa.sw
LIVE = sa.LIVE

LOOP_STATE_SCHEMA = "trading-daily-loop-state/v1"
LOOP_DAEMON = "trading-daily-loop"
PROGRAM_CARD = sa.PROGRAM_CARD
TG_PROJECT = sa.TG_PROJECT
WIKI_JOURNAL_URL = sa.WIKI_JOURNAL_URL

# Registry statuses that get a daily plan. dead/retire/reject are
# excluded — retired strategies keep provenance but no live intent.
ACTIVE_STATUSES = {"incubate-paper", "candidate"}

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
}

# exit_reason -> (outcome class, attribution note) for the scoreboard.
ATTRIBUTION = {
    "rebalance-drop": ("signal", "signal exit per frozen rules"),
    "sma200/momentum-exit": ("signal", "signal exit per frozen rules"),
    "strategy-retired": ("invalidated", "administrative retire — "
                                    "unscored tombstone"),
    "missing-close": ("invalidated", "unmarkable series — data gap"),
    "regime-flip": ("regime-flip", "position flattened by regime gate"),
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
            and r.get("journal_id")]


def _plan(sid, defn, what, when, why, invalidation, conditioners,
          positions, notes=None):
    return {"strategy_id": sid, "god": defn.get("name") or sid,
            "horizon": defn.get("primary_horizon"),
            "what": what, "when": when, "why": why,
            "method": sid, "invalidation": invalidation,
            "conditioners": conditioners, "positions": positions,
            "notes": notes or []}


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
             "tradable instrument (executable_proxy verdict)"])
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
        "monitor only — dollar-neutral LS variant evaluated in-sample; "
        "NOT wired to a paper ledger (short feasibility pending)",
        "monthly, alongside sector-mom12",
        f"SET trailing-6m {_pct(reg6)} -> gate {gate}",
        "same regime6m gate as sector-mom12",
        {"set_regime6m": reg6}, _open_positions(folded, sid),
        ["structure-level evidence only until short expression is "
         "feasible"])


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


PLAN_BUILDERS = {
    "mai-dual-momentum": plan_mai_dual_momentum,
    "sector-mom12": plan_sector_mom12,
    "set-daily-gainer-ls": plan_regime_gated_daily,
    "sector-mom12-ls": plan_regime_gated_monthly,
    "vi-quality-value": plan_vi_quality_value,
    "session-intraday": plan_session_intraday,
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
                   "notes": plan["notes"]},
        "status": "planned", "outcome": None, "at": _now_iso(),
    }


def reconcile_record(day: str, marks_summary: dict, plan_checks: list,
                     closures: list, deviations: list,
                     scoreboard: dict) -> dict:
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

def _plan_sort_key(p):
    w = p["what"].lower()
    passive = any(k in w for k in
                  ("flat", "no daily", "monitor", "no live"))
    return (1 if passive else 0, p["god"])


def brief_text(day: str, plans: list[dict], regime: dict,
               n_open: int, errors: list[str]) -> str:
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
    if errors:
        lines.append("DATA WARNINGS: " + "; ".join(errors))
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


def reconcile_text(day: str, marks_summary: dict, plan_checks: list,
                   closures: list, deviations: list,
                   scoreboard: dict) -> str:
    lines = [f"SET daily reconcile — {day} (post-close)",
             f"Marks: {marks_summary.get('marked', 0)} positions marked "
             f"({marks_summary.get('stale', 0)} stale/unmarked)"]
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
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


# --- publish + telegram ---------------------------------------------------------------

def _tg_send(text: str) -> dict:
    """ChabaGold Telegram via tg_send.py — gold bot direct, ssh-idc03
    relay fallback. Never raises (Tony routing directive 2026-12-16:
    every loop output posts to ChabaGold)."""
    try:
        tg = _load("tg_send", LIVE / "tg_send.py")
        resp = tg.send_gold_bot(text)
        if resp is not None:
            return resp
        return tg.send_relay(8919, text, thread_id=287,
                             project_id="gold-trade") or {"ok": False}
    except Exception as e:  # noqa: BLE001
        print(f"[daily-loop] chabagold tg failed: {e}", file=sys.stderr)
        return {"ok": False, "error": str(e)}


def publish_event(title: str, body: str, idem: str, dry_run: bool,
                  meta_extra: dict | None = None) -> dict:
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

    plans, plan_recs = [], []
    for defn in active_strategies(registry):
        sid = defn["id"]
        strat_state = (shadow_state.get("strategies") or {}).get(sid) or {}
        builder = PLAN_BUILDERS.get(sid)
        try:
            if builder is None:
                plan = _plan(sid, defn, "monitor — no daily adapter yet",
                             "n/a", "active registry strategy without a "
                             "brief adapter", "n/a",
                             {}, _open_positions(folded, sid))
            elif sid == "sector-mom12":
                plan = builder(defn, strat_state, regime, folded, ledger)
            else:
                plan = builder(defn, strat_state, regime, folded)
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
    body = brief_text(day, plans, regime, n_open, regime.get("errors"))
    title = f"SET daily brief {day} — pre-open"
    idem = "daily-brief:" + day + ":" + hashlib.sha256(
        body.encode()).hexdigest()[:8]

    results = {"n_plans": len(plans), "journal_appended": len(plan_recs)}
    if not a.dry_run:
        for rec in plan_recs:
            sa.journal_append(state_dir, rec)
        records = records + plan_recs
        if not a.no_tg:
            results["chabagold"] = _tg_send(body)
            log(f"chabagold: {results['chabagold']}")
        if not a.no_publish:
            try:
                results["publish"] = publish_event(
                    title, body[:3500], idem, dry_run=False)
            except Exception as e:
                results["publish_error"] = str(e)
                log(f"publish FAILED: {e}")
        marks = sa.overlay_marks(
            eod_marks_for_positions(records, data_dir), state_dir,
            regime.get("as_of"))
        loop = load_loop_state(state_dir)
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records, marks, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        loop["briefs"][day] = {"at": _now_iso(), "plans": len(plans),
                               "regime_as_of": regime.get("as_of"),
                               "errors": regime.get("errors")}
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
    marks_summary = {
        "marked": sum(1 for m in mark_records if m.get("close") is not None),
        "stale": sum(1 for m in mark_records if m.get("close") is None),
        "as_of": day,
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
        else:
            check["note"] = "plan conditions unchanged post-close"
        plan_checks.append(check)

    # closures since last reconcile (bootstrap: last 7d on first run)
    loop_prev = load_loop_state(state_dir)
    recon_days = sorted(loop_prev.get("reconciles") or {})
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

    scoreboard = compute_scoreboard(records, data_dir)
    rec = reconcile_record(day, marks_summary, plan_checks, closures,
                           deviations, scoreboard)
    results = {"marks": marks_summary, "closures": len(closures),
               "deviations": len(deviations),
               "plan_checks": len(plan_checks)}

    if not a.dry_run:
        sa.journal_append(state_dir, rec)
        records = records + [rec]
        sa.marks_append(state_dir, mark_records)
        body = reconcile_text(day, marks_summary, plan_checks, closures,
                              deviations, scoreboard)
        if not a.no_tg:
            results["chabagold"] = _tg_send(body)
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
                    meta_extra={"deviations": deviations[:10]})
            except Exception as e:
                results["publish_error"] = str(e)
                log(f"publish FAILED: {e}")
        elif not material:
            results["publish"] = "skipped — no material deviation"
        marks_overlay = sa.overlay_marks(marks, state_dir,
                                         regime.get("as_of"))
        loop = load_loop_state(state_dir)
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
                                   "marks": marks_summary}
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
    ap.add_argument("mode", choices=["brief", "reconcile"])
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
    a = ap.parse_args()

    def log(msg):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

    if a.mode == "brief":
        return run_brief(a, log)
    return run_reconcile(a, log)


if __name__ == "__main__":
    sys.exit(main())
