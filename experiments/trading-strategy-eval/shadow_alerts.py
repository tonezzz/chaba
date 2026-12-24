#!/usr/bin/env python3
"""Shadow opportunity alerts — Wave-1 Gods pilot.

Card trading-strategy-evaluation-program, Tony-approved lane
"shadow-alerts" (2026-12-14): staged paper/advisory alerts for the
active Wave-1 Gods fan out to Telegram (DevNest 'SET stocks' topic via
the board-api /publish door), card comms audit, a machine opportunity
journal, and the Reports: wiki journal page.

Daily job (trading-shadow-alerts.timer on tony_dell, after the ~07:40
SET data refresh):

1. refreshes data/set100_stocks from the siamchart current-year EOD zip
   (same harvest/upsert convention as live/set_stock_screen.py, which
   owns set50_stocks) so the primary basket universe is never stale;
2. recomputes each shadow-alert roster strategy's signal state from the
   gold-lab data dir using the frozen score_wave1.py engines — no
   re-implemented rules. The roster is registry wave_1 UNION every
   strategy at an active status (candidate|incubate-paper — the same
   set daily_loop plans); it is no longer frozen to wave_1 (card
   trading-tg-report-trendline-integration, 2026-12-19). Strategies
   without a per-sid signal adapter below log 'no shadow-alert
   adapter' and emit nothing — the adapter dispatch is the real
   activation gate, so a newly registered God gets transition alerts
   the moment an adapter exists, with zero roster edits;
3. diffs against state.json and, on material transitions only
   (month-end basket membership changes, MAI BUY/SELL flips), appends
   opportunity-journal records, POSTs a staged alert card to
   board-api /publish (kind=milestone -> telegram+board+json), and
   rebuilds Reports:Trading-Strategy-Evaluation-Program/Journal via
   /wiki/page when the content changed.

The FIRST run against an empty state dir is a bootstrap: it captures
the current signal state and opens journal entries for positions
already held, but emits no alerts — the pilot alerts only on
transitions observed after baseline.

Advisory/paper only — there is no order path anywhere in this file.
Real execution remains Tony-gated (program locked decision).

State (runtime, not committed): --state-dir, default ~/set-eval/shadow-alerts
  state.json    last signal snapshot + open position episodes
  journal.jsonl append-only opportunity journal (schema
                trading-opportunity-journal/v1); entry and exit are
                separate records sharing journal_id — readers fold by
                journal_id, latest record wins for status/outcome
  job.log       stdout/stderr

Run:
  .venv/bin/python experiments/trading-strategy-eval/shadow_alerts.py \
      --data experiments/gold-thb-usd-causality/data \
      --state-dir ~/set-eval/shadow-alerts [--dry-run] [--no-refresh] \
      [--no-publish] [--no-wiki]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import score_wave1 as sw  # noqa: E402
import trendline_eval as te  # noqa: E402  (frozen T1 state machine —
# the live Donchian adapter reuses donchian_position verbatim, never
# re-implements the rules)

LIVE = ROOT.parent / "gold-thb-usd-causality" / "live"
sys.path.insert(0, str(LIVE))
try:
    from fetch_set100_stocks import EXTRA as SET_EXTRA_TICKERS
    from fetch_set100_stocks import TICKERS as SET100_TICKERS
except Exception:  # pragma: no cover - import guard for scratch runs
    SET100_TICKERS, SET_EXTRA_TICKERS = [], []

STATE_SCHEMA = "trading-shadow-alerts-state/v1"
JOURNAL_SCHEMA = "trading-opportunity-journal/v1"
MARKS_SCHEMA = "trading-daily-marks/v1"
WIKI_JOURNAL_TITLE = "Reports:Trading-Strategy-Evaluation-Program/Journal"
WIKI_JOURNAL_URL = ("https://wiki.surf-thailand.com/index.php?title="
                    "Reports:Trading-Strategy-Evaluation-Program/Journal")
PROGRAM_CARD = "trading-strategy-evaluation-program"
TG_PROJECT = "set-stocks"          # DevNest 'SET stocks' topic (thread 393)

YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"
YEAR_PATH = Path("/tmp/set-archive-year.zip")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

BASKET_START = "2016-01-04"        # same window as score_wave1
MAI_START = "2015-06-01"

# Active registry statuses that join the shadow-alert roster alongside
# wave_1 — keep in sync with daily_loop.ACTIVE_STATUSES (same set:
# strategies that get a daily plan also get transition alerts once an
# adapter exists).
ALERT_STATUSES = {"candidate", "incubate-paper"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def board_api_base() -> str:
    return (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
            or "https://idc03.taila0626a.ts.net:10000").rstrip("/")


def post_json(url: str, body: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "User-Agent": "chaba-shadow-alerts/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# --- set100_stocks daily refresh ---------------------------------------------

def _ensure_year_zip(log) -> Path | None:
    """Current-year siamchart EOD zip, cached per calendar day — the same
    cache live/set_stock_screen.py uses, so the 07:20 screen run normally
    leaves a fresh file for this job."""
    today = date.today().isoformat()
    if YEAR_PATH.exists() and time.strftime(
            "%Y-%m-%d", time.localtime(YEAR_PATH.stat().st_mtime)) == today:
        return YEAR_PATH
    log(f"downloading {YEAR_URL} ...")
    req = urllib.request.Request(YEAR_URL, headers=UA)
    tmp = YEAR_PATH.with_suffix(".tmp")
    try:
        with urllib.request.urlopen(req, timeout=600) as r, \
                open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
        tmp.replace(YEAR_PATH)
    except Exception as e:
        log(f"year zip download failed: {e}")
        try:
            tmp.unlink()
        except OSError:
            pass
        return YEAR_PATH if YEAR_PATH.exists() else None
    return YEAR_PATH


def refresh_set100_stocks(data_dir: Path, log=print) -> dict:
    """Upsert data/set100_stocks/<T>.csv from the current-year zip.

    Same harvest convention as live/set_stock_screen.py: zip day-files
    carry TICKER,YYYYMMDD,open,high,low,close,volume rows; existing CSV
    dates are kept and new dates appended (merged.update semantics — a
    same-date revision in the zip wins, matching the screen job).
    """
    if not SET100_TICKERS:
        return {"skipped": "fetch_set100_stocks import failed"}
    out = Path(data_dir) / "set100_stocks"
    zpath = _ensure_year_zip(log)
    if zpath is None:
        return {"error": "no year zip available"}
    watch = set(SET100_TICKERS) | set(SET_EXTRA_TICKERS)
    rows: dict[str, dict[str, list[str]]] = {t: {} for t in watch}
    bad = 0
    try:
        z = zipfile.ZipFile(zpath)
        names = sorted(n for n in z.namelist() if n.endswith(".csv"))
        for name in names:
            try:
                with z.open(name) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8",
                                            errors="replace")
                    for line in text:
                        p = line.rstrip("\n").split(",")
                        if len(p) < 7 or p[0] not in watch:
                            continue
                        dt = p[1]
                        iso = f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}"
                        rows[p[0]][iso] = p[2:7]
            except Exception:
                bad += 1
        log(f"harvested {len(names)} day-files ({bad} bad), "
            f"{sum(len(v) for v in rows.values())} watch rows")
    except Exception as e:
        return {"error": f"year zip harvest failed: {e}"}
    out.mkdir(parents=True, exist_ok=True)
    added = {}
    for t, new_rows in rows.items():
        if not new_rows:
            continue
        path = out / f"{t}.csv"
        merged: dict[str, list[str]] = {}
        if path.exists():
            try:
                with open(path) as f:
                    f.readline()
                    for ln in f:
                        p = ln.rstrip("\n").split(",")
                        if len(p) >= 6:
                            merged[p[0]] = p[1:6]
            except OSError:
                merged = {}
        n_new = sum(d not in merged for d in new_rows)
        merged.update(new_rows)
        if n_new == 0 and path.exists():
            continue
        with open(path, "w", newline="") as f:
            f.write("date,open,high,low,close,volume\n")
            for d in sorted(merged):
                f.write(d + "," + ",".join(merged[d]) + "\n")
        added[t] = n_new
    total_new = sum(added.values())
    log(f"set100_stocks refresh: +{total_new} rows across "
        f"{len(added)} files")
    return {"files_touched": len(added), "rows_added": total_new,
            "bad_zip_files": bad}


# --- signal state -------------------------------------------------------------

def _close_at(P: pd.DataFrame, d, ticker) -> float | None:
    try:
        d = pd.Timestamp(d)
        if d not in P.index or ticker not in P.columns:
            return None
        v = float(P.loc[d, ticker])
        return v if np.isfinite(v) and v > 0 else None
    except Exception:
        return None


def basket_signal(data_dir: Path, defn: dict, stocks_sub: str,
                  start: str = BASKET_START):
    """(picks, P, as_of) from the frozen score_wave1 engine.

    picks = {rebalance_date_str: [tickers]} exactly as
    run_monthly_score produces them — including its month-end-is-a-
    trading-day convention — so alerts can never diverge from the scored
    ledgers. P is the ffilled close panel used for entry/exit/mark
    prices (same series build_position_lots calls close_oracle)."""
    P, L, bench, _raw, _dir = sw.load_stock_panel(
        data_dir, stocks_sub, defn["universe"]["benchmarks"][stocks_sub])
    warm = pd.Timestamp(start) - pd.DateOffset(years=2)
    P = P[P.index >= warm]
    L = L[L.index >= warm]
    bench = bench[bench.index >= warm]
    if defn["id"] == "neglect-liquidity":
        score = -L
    elif defn["id"] == "liquidity-gated-momentum":
        mom6 = P.pct_change(sw.MOM_N)
        score = mom6.where(L.ge(sw.LIQUIDITY_FLOOR))
    else:
        raise ValueError(f"not a basket strategy: {defn['id']}")
    _led, _eq, picks = sw.run_monthly_score(P, bench, score, start)
    return picks, P, str(P.index[-1].date())


def mai_signal(data_dir: Path, start: str = MAI_START):
    """MAI dual-momentum state from the frozen run_mai engine."""
    df = sw.load_mai(data_dir)
    led, trades, _eq = sw.run_mai(df, start)
    last = led.iloc[-1]
    return {"pos": str(last["pos"]), "as_of": str(last["date"]),
            "px": float(last["px"]), "trades": trades, "df": df}


# --- trend-donchian-index live signal (card
# trading-trendline-live-signal-adapters, 2026-12-19) -------------------
#
# The T4 God is the index-only variant of T1: three index expressions
# (idx-set50/set50.csv, idx-set100/set100.csv, idx-mai/mai.csv) x the
# frozen grid entry_n {55,120} x exit {low-10, low-20, atr-trail-3}.
# The live adapter tracks ONE declared cell per leg — the family's
# flagship n120-donchian-low-20 (best basket cell phase-1, strong on
# all three index legs, matches the card's 'close above 120d high /
# below 20d low' examples). This is a visibility/alert surface, not a
# scored claim: the scored grid stays in the registry and the forward
# holdout accrues by retrospective re-score. Widening the tracked
# cells is a config change (DONCHIAN_LIVE_CELLS), never a rule change.

DONCHIAN_LIVE_CELLS = {
    # leg -> (cell_label, entry_n, exit_kind, exit_m)
    "idx-set50": ("n120-donchian-low-20", 120, "donchian-low-20", 20),
    "idx-set100": ("n120-donchian-low-20", 120, "donchian-low-20", 20),
    "idx-mai": ("n120-donchian-low-20", 120, "donchian-low-20", 20),
}
DONCHIAN_INDEX_CSV = {"idx-set50": "set50.csv",
                      "idx-set100": "set100.csv",
                      "idx-mai": "mai.csv"}
# journal/mark pseudo-tickers for the index legs (eod_mark +
# _intraday_symbol resolve these to the index CSVs / *_bk_1h.csv bars)
DONCHIAN_LEG_TICKER = {"idx-set50": "SET50", "idx-set100": "SET100",
                       "idx-mai": "MAI"}
INDEX_TICKER_CSV = {"SET": "set.csv", "SET50": "set50.csv",
                    "SET100": "set100.csv", "MAI": "mai.csv"}


def donchian_index_signal(data_dir: Path,
                          overlay: dict | None = None) -> dict:
    """Frozen T1 Donchian state per index leg, evaluated at the last
    close — the live-signal adapter for trend-donchian-index (T4).

    Reuses trendline_eval.donchian_position VERBATIM (start=None: the
    state machine runs over full index history so state reflects the
    actual trend regime — same convention as the donchian-overlay
    gate). Indicators are causal (bars <= t); a transition at close t
    earns from close t -> t+1.

    overlay: optional {leg: {"date": ISO, "close": px}} — appends
    today's intraday-sourced index close as a synthetic final bar
    (the regime_postclose path); the EOD path passes None.

    Returns {leg: {..., "trades": [...]}} where each leg dict carries
    the spec keys {state: flat|long, entry_trigger, exit_trigger,
    dist_to_channel, as_of} plus close/cell/entry_date/n_trades and
    the engine's full trade list for the diff engine. dist_to_channel
    is the signed fraction from close to the GOVERNING trigger: flat
    -> close/entry_trigger - 1 (entry fires when it goes > 0); long ->
    close/exit_trigger - 1 (exit fires when it goes < 0)."""
    out = {}
    for leg, csv_name in DONCHIAN_INDEX_CSV.items():
        cell_label, n, exit_kind, m = DONCHIAN_LIVE_CELLS[leg]
        entry = {"cell": cell_label, "entry_n": n, "exit_kind": exit_kind,
                 "exit_m": m, "state": None}
        try:
            df = te.load_index(Path(data_dir), csv_name)
        except Exception as e:
            entry["error"] = f"{csv_name}: {e}"
            out[leg] = entry
            continue
        ov = (overlay or {}).get(leg)
        if ov and ov.get("close") is not None:
            try:
                d = pd.Timestamp(ov["date"])
                px = float(ov["close"])
                if d > df.index[-1]:
                    add = pd.DataFrame(
                        {"open": px, "high": px, "low": px,
                         "close": px}, index=pd.DatetimeIndex([d]))
                    df = pd.concat([df, add]).sort_index()
            except Exception as e:
                entry["overlay_error"] = str(e)
        close = df["close"].astype(float)
        atr = te.atr14(df) if exit_kind == "atr-trail-3" else None
        try:
            pos, trades = te.donchian_position(
                close, n, exit_kind, m=m, atr=atr, start=None)
        except Exception as e:
            entry["error"] = f"donchian_position: {e}"
            out[leg] = entry
            continue
        vals = close.values
        i = len(vals) - 1
        px = float(vals[i]) if i >= 0 else None
        state = "long" if (i >= 0 and int(pos.iloc[i]) == 1) else "flat"
        # channel levels at the last close — prior n/m bars EXCLUDING
        # bar t (the frozen convention: arr[t-n:t] / arr[t-m:t])
        entry_trigger = exit_trigger = dist = None
        if i >= n:
            entry_trigger = float(np.nanmax(vals[i - n:i]))
        if m and i >= m:
            exit_trigger = float(np.nanmin(vals[i - m:i]))
        if px is not None and np.isfinite(px):
            if state == "long" and exit_trigger:
                dist = px / exit_trigger - 1
            elif state == "flat" and entry_trigger:
                dist = px / entry_trigger - 1
        last_buy = next((t for t in reversed(trades)
                         if t["side"] == "BUY"), None)
        entry.update({
            "state": state,
            "close": px if px is not None and np.isfinite(px) else None,
            "as_of": str(df.index[-1].date()),
            "entry_trigger": entry_trigger,
            "exit_trigger": exit_trigger,
            "dist_to_channel": dist,
            "entry_date": last_buy["date"] if state == "long"
            and last_buy else None,
            "last_trade": trades[-1] if trades else None,
            "n_trades": len(trades),
            "trades": trades,
        })
        out[leg] = entry
    return out


def _donchian_outcome(ep: dict, exit_px, exit_date) -> dict:
    """Closed-episode outcome for an index-leg Donchian round trip —
    same 0.15%/side convention as _basket_outcome (sw.COST_BASKET)."""
    out = {"exit_date": exit_date, "exit_px": exit_px,
           "exit_reason": "donchian-low-break"}
    try:
        e = float(ep.get("entry_px"))
        x = float(exit_px)
    except (TypeError, ValueError):
        out["exit_reason"] = "missing-close"
        return out
    if not (np.isfinite(e) and np.isfinite(x)) or e <= 0:
        out["exit_reason"] = "missing-close"
        return out
    gross = x / e - 1
    net = (1 + gross) * (1 - sw.COST_BASKET) ** 2 - 1
    out.update({
        "entry_date": ep.get("entry_date"),
        "entry_px": e,
        "actual_gross_return_pct": round(gross * 100, 4),
        "actual_net_return_pct": round(net * 100, 4),
        "oracle_capture": None,
        "oracle_note": "single-instrument index leg — no per-episode "
                       "oracle bound (program convention)",
    })
    return out


def diff_donchian_index(defn, sig, strat_state: dict, events: list,
                        journal_new: list):
    """Per-leg Donchian transition diff — mirrors diff_mai's
    trades_seen bootstrap: the first run marks all history seen and
    opens episodes for legs already LONG (no alerts); afterwards each
    new BUY/SELL in the frozen engine's trade list emits a journal
    record + staged alert event."""
    sid = defn["id"]
    seen = set(strat_state.get("trades_seen") or [])
    open_eps = strat_state.setdefault("open_episodes", {})
    legs_state = strat_state.setdefault("legs", {})
    bootstrap = "trades_seen" not in strat_state

    for leg, s in sig.items():
        if not isinstance(s, dict) or s.get("state") is None:
            continue
        ticker = DONCHIAN_LEG_TICKER.get(leg, leg)
        cell = s.get("cell")
        for tr in s.get("trades") or []:
            key = f"{leg}:{tr['date']}:{tr['side']}"
            if key in seen:
                continue
            seen.add(key)
            if bootstrap:
                continue
            if tr["side"] == "BUY":
                jid = _jid(sid, "entry", tr["date"], ticker)
                detail = {"instrument": f"{leg} index ({cell})",
                          "cell": cell, "entry_px": tr.get("px"),
                          "entry_trigger": s.get("entry_trigger"),
                          "note": "index leg — price-return, "
                                  "signal-quality/benchmark expression, "
                                  "not independently tradable"}
                journal_new.append(_journal_rec(
                    sid, defn, "entry", tr["date"], ticker,
                    "donchian-enter", detail, "open"))
                open_eps[leg] = {"journal_id": jid,
                                 "entry_date": tr["date"],
                                 "entry_px": tr.get("px")}
                events.append({
                    "kind": "donchian-entry", "strategy_id": sid,
                    "as_of": tr["date"], "ticker": ticker, "leg": leg,
                    "title": f"{defn['name']}: {ticker} Donchian LONG "
                             f"{tr['date']}",
                    "trade": tr, "signal": _leg_signal_view(s)})
            elif tr["side"] == "SELL":
                ep = open_eps.pop(leg, None)
                outcome = _donchian_outcome(ep or {}, tr.get("px"),
                                            tr["date"])
                rec = _journal_rec(
                    sid, defn, "exit", tr["date"], ticker,
                    "donchian-exit",
                    {"exit_px": tr.get("px"), "cell": cell,
                     "exit_trigger": s.get("exit_trigger")},
                    "closed", outcome=outcome)
                if ep:
                    rec["journal_id"] = ep["journal_id"]
                journal_new.append(rec)
                events.append({
                    "kind": "donchian-exit", "strategy_id": sid,
                    "as_of": tr["date"], "ticker": ticker, "leg": leg,
                    "title": f"{defn['name']}: {ticker} Donchian FLAT "
                             f"{tr['date']}",
                    "trade": {**tr,
                              "pnl_pct": outcome.get(
                                  "actual_net_return_pct"),
                              "days_held": _days_held(ep, tr["date"])},
                    "signal": _leg_signal_view(s)})

    if bootstrap:
        # baseline: open episodes for legs already LONG (entry = last
        # BUY in the trade list); no alert — it predates the pilot
        for leg, s in sig.items():
            if not isinstance(s, dict) or s.get("state") != "long":
                continue
            last_buy = next((t for t in reversed(s.get("trades") or [])
                             if t["side"] == "BUY"), None)
            if not last_buy:
                continue
            ticker = DONCHIAN_LEG_TICKER.get(leg, leg)
            rec = _journal_rec(
                sid, defn, "entry", last_buy["date"], ticker,
                "donchian-enter",
                {"instrument": f"{leg} index ({s.get('cell')})",
                 "cell": s.get("cell"), "entry_px": last_buy.get("px"),
                 "bootstrap": True},
                "open", bootstrap=True)
            journal_new.append(rec)
            open_eps[leg] = {"journal_id": rec["journal_id"],
                             "entry_date": last_buy["date"],
                             "entry_px": last_buy.get("px")}

    strat_state["trades_seen"] = sorted(seen)[-600:]
    strat_state["as_of"] = max(
        (str(s.get("as_of")) for s in sig.values()
         if isinstance(s, dict) and s.get("as_of")), default=None)
    # compact per-leg state snapshot — daily_loop's plan builder reads
    # this via strat_state (never the heavy trades list)
    for leg, s in sig.items():
        if not isinstance(s, dict) or s.get("state") is None:
            continue
        legs_state[leg] = {
            "state": s.get("state"), "cell": s.get("cell"),
            "close": s.get("close"), "as_of": s.get("as_of"),
            "entry_trigger": s.get("entry_trigger"),
            "exit_trigger": s.get("exit_trigger"),
            "dist_to_channel": s.get("dist_to_channel"),
            "entry_date": s.get("entry_date")}
    strat_state["legs_summary"] = " ".join(
        f"{leg}:{legs_state[leg]['state']}"
        for leg in DONCHIAN_INDEX_CSV if leg in legs_state)
    return strat_state


def _leg_signal_view(s: dict) -> dict:
    """Compact leg snapshot carried on alert events (no trades list)."""
    return {k: s.get(k) for k in
            ("cell", "entry_n", "exit_kind", "exit_m", "state", "close",
             "as_of", "entry_trigger", "exit_trigger",
             "dist_to_channel", "entry_date")}


def _days_held(ep: dict | None, exit_date: str) -> int | None:
    if not ep or not ep.get("entry_date"):
        return None
    try:
        return (pd.Timestamp(exit_date)
                - pd.Timestamp(ep["entry_date"])).days
    except Exception:
        return None


# --- state / journal ------------------------------------------------------------

def load_state(state_dir: Path) -> dict:
    p = state_dir / "state.json"
    if p.exists():
        try:
            st = json.loads(p.read_text())
            if st.get("schema") == STATE_SCHEMA:
                return st
        except (OSError, ValueError):
            pass
    return {"schema": STATE_SCHEMA, "created_at": _now_iso(),
            "strategies": {}, "wiki_journal": {}}


def save_state(state_dir: Path, st: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "state.json.tmp"
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(state_dir / "state.json")


def journal_append(state_dir: Path, rec: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    with open(state_dir / "journal.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def journal_read(state_dir: Path) -> list[dict]:
    p = state_dir / "journal.jsonl"
    if not p.exists():
        return []
    out = []
    for ln in p.read_text().splitlines():
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
    return out


# --- daily marks (written by daily_loop.py reconcile; read here so the
# wiki 'last' column never regresses to yesterday's EOD after an
# intraday-sourced mark landed) -----------------------------------------

def marks_append(state_dir: Path, marks: list[dict]) -> None:
    if not marks:
        return
    state_dir.mkdir(parents=True, exist_ok=True)
    with open(state_dir / "marks.jsonl", "a") as f:
        for m in marks:
            f.write(json.dumps({"schema": MARKS_SCHEMA, **m},
                               ensure_ascii=False) + "\n")


def marks_latest(state_dir: Path) -> dict:
    """{(strategy_id, ticker): record} — latest dated mark wins;
    unmarked (close=None) records never shadow a real mark."""
    p = state_dir / "marks.jsonl"
    out = {}
    if not p.exists():
        return out
    for ln in p.read_text().splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("close") is None:
            continue
        key = (r.get("strategy_id"), r.get("ticker"))
        if key[0] is None or key[1] is None:
            continue
        cur = out.get(key)
        if cur is None or str(r.get("date")) >= str(cur.get("date")):
            out[key] = r
    return out


def overlay_marks(panel_marks: dict, state_dir: Path,
                  panel_asof: str | None) -> dict:
    """Stored daily marks (daily_loop reconcile, intraday-sourced) win
    over the EOD panel mark when they are at least as fresh."""
    out = dict(panel_marks)
    for (sid, tk), m in marks_latest(state_dir).items():
        if panel_asof and str(m.get("date")) < str(panel_asof):
            continue
        try:
            out[(sid, tk)] = float(m["close"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def eod_mark(data_dir: Path, ticker) -> float | None:
    """Latest EOD close for a journal ticker — cheap per-file read, no
    panel load. set100_stocks first (the basket universe), set50_stocks
    fallback, index CSVs for the index pseudo-tickers (MAI/SET/SET50/
    SET100 — trendline-God legs)."""
    data_dir = Path(data_dir)
    t = str(ticker).upper()
    if t in INDEX_TICKER_CSV:
        p = data_dir / INDEX_TICKER_CSV[t]
    else:
        p = data_dir / "set100_stocks" / f"{t}.csv"
        if not p.exists():
            p = data_dir / "set50_stocks" / f"{t}.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p)
        v = float(df["close"].astype(float).iloc[-1])
        return v if np.isfinite(v) and v > 0 else None
    except Exception:
        return None


def _jid(strategy_id: str, kind: str, as_of: str, key: str) -> str:
    return f"{strategy_id}:{kind}:{as_of}:{key}"


def _journal_rec(sid, defn, kind, as_of, ticker, action, detail,
                 status, outcome=None, bootstrap=False) -> dict:
    rec = {
        "schema": JOURNAL_SCHEMA,
        "journal_id": _jid(sid, kind.split("-")[0], as_of,
                           ticker or "basket"),
        "strategy_id": sid, "god": defn["name"],
        "horizon": defn["primary_horizon"],
        "kind": kind, "as_of": as_of, "ticker": ticker,
        "action": action, "detail": detail,
        "status": status, "outcome": outcome,
        "at": _now_iso(),
    }
    if bootstrap:
        rec["detail"]["bootstrap"] = True
    return rec


# --- diff engines -----------------------------------------------------------------

def _basket_outcome(ep: dict, exit_close, exit_date) -> dict:
    out = {"exit_date": exit_date, "exit_close": exit_close,
           "exit_reason": "rebalance-drop"}
    try:
        e = float(ep.get("entry_close"))
        x = float(exit_close)
    except (TypeError, ValueError):
        out["exit_reason"] = "missing-close"
        return out
    if not (np.isfinite(e) and np.isfinite(x)) or e <= 0:
        out["exit_reason"] = "missing-close"
        return out
    gross = x / e - 1
    net = (1 + gross) * (1 - sw.COST_BASKET) ** 2 - 1
    out.update({
        "entry_date": ep.get("entry_date"),
        "entry_close": e,
        "actual_gross_return_pct": round(gross * 100, 4),
        "actual_net_return_pct": round(net * 100, 4),
        "oracle_capture": None,
        "oracle_note": "hindsight bound lives in wave1-oracle-replay "
                       "(basket-position-episodes lane), not recomputed "
                       "per-alert",
    })
    return out


def _open_basket_episode(strat_state, defn, d, ticker, P, bootstrap,
                         basket=None):
    basket = basket if basket is not None else \
        (strat_state.get("basket") or [])
    entry_close = _close_at(P, d, ticker)
    sid = defn["id"]
    jid = _jid(sid, "entry", d, ticker)
    weight = 1.0 / len(basket) if basket else 0.0
    detail = {"universe": defn["universe"]["primary"],
              "entry_weight": weight, "basket_size": len(basket),
              "entry_close": entry_close, "rebalance": d}
    return {
        "journal_id": jid, "entry_date": d, "entry_close": entry_close,
        "universe": detail["universe"], "entry_weight": weight,
        "held_rebalances": 1,
        "rec": _journal_rec(sid, defn, "entry", d, ticker,
                            "basket-enter", detail, "open",
                            bootstrap=bootstrap),
    }


def diff_basket(defn, picks, P, strat_state: dict, events: list,
                journal_new: list):
    """Advance basket state through every rebalance newer than stored.

    Bootstrap (no rebalances_seen yet): mark all history seen, open
    episodes for the current basket with entry at each name's streak
    start, emit NO alert events — only open journal records."""
    sid = defn["id"]
    all_dates = sorted(picks)
    if not all_dates:
        strat_state["as_of"] = str(P.index[-1].date())
        return strat_state
    open_eps = strat_state.setdefault("open_episodes", {})
    seen = set(strat_state.get("rebalances_seen") or [])
    bootstrap = "rebalances_seen" not in strat_state

    if bootstrap:
        last = all_dates[-1]
        basket = list(picks[last])
        for t in basket:
            # streak of consecutive rebalances containing t, ending at last
            streak = 0
            entry_d = last
            for d in reversed(all_dates):
                if t in picks[d]:
                    streak += 1
                    entry_d = d
                else:
                    break
            ep = _open_basket_episode(strat_state, defn, entry_d, t, P,
                                      bootstrap=True, basket=basket)
            ep["held_rebalances"] = streak
            ep["rec"]["detail"]["held_rebalances"] = streak
            open_eps[t] = {k: v for k, v in ep.items() if k != "rec"}
            journal_new.append(ep["rec"])
        strat_state.update({
            "rebalances_seen": all_dates,
            "last_rebalance": last,
            "basket": basket,
            "as_of": str(P.index[-1].date()),
        })
        return strat_state

    cur_basket = list(strat_state.get("basket") or [])
    new_rebals = [d for d in all_dates if d not in seen]
    for d in new_rebals:
        basket = list(picks[d])
        basket_set = set(basket)
        prev_set = set(cur_basket)
        entered = [t for t in basket if t not in prev_set]
        exited = [t for t in cur_basket if t not in basket_set]
        kept = [t for t in basket if t in prev_set]

        for t in exited:
            ep = open_eps.pop(t, None)
            if ep is None:
                continue
            exit_close = _close_at(P, d, t)
            rec = _journal_rec(
                sid, defn, "exit", d, t, "basket-drop",
                {"exit_rebalance": d,
                 "held_rebalances": ep.get("held_rebalances", 1)},
                "closed",
                outcome=_basket_outcome(ep, exit_close, d))
            rec["journal_id"] = ep["journal_id"]
            journal_new.append(rec)
            events.append({
                "kind": "basket-exit", "strategy_id": sid, "as_of": d,
                "ticker": t, "title": f"{defn['name']}: {t} leaves "
                                      f"SET100 basket {d}",
            })

        for t in entered:
            ep = _open_basket_episode(strat_state, defn, d, t, P,
                                      bootstrap=False, basket=basket)
            open_eps[t] = {k: v for k, v in ep.items() if k != "rec"}
            journal_new.append(ep["rec"])
            events.append({
                "kind": "basket-entry", "strategy_id": sid, "as_of": d,
                "ticker": t,
                "title": f"{defn['name']}: {t} enters SET100 basket {d}",
            })

        for t in kept:
            if t in open_eps:
                open_eps[t]["held_rebalances"] = \
                    open_eps[t].get("held_rebalances", 1) + 1

        events.append({
            "kind": "basket-rebalance", "strategy_id": sid, "as_of": d,
            "ticker": None,
            "title": f"{defn['name']}: SET100 basket rebalance {d} "
                     f"(+{len(entered)}/-{len(exited)})",
            "entered": entered, "exited": exited, "kept": kept,
            "basket": basket, "prev_basket": cur_basket,
        })
        seen.add(d)
        cur_basket = basket

    strat_state["rebalances_seen"] = sorted(seen)
    strat_state["last_rebalance"] = max(seen) if seen else None
    strat_state["basket"] = cur_basket
    strat_state["as_of"] = str(P.index[-1].date())
    return strat_state


def diff_mai(defn, sig, strat_state: dict, events: list,
             journal_new: list):
    sid = defn["id"]
    horizon = defn["primary_horizon"]
    seen = set(strat_state.get("trades_seen") or [])
    open_ep = strat_state.get("open_episode")
    bootstrap = "trades_seen" not in strat_state

    for tr in sig["trades"]:
        key = f"{tr['date']}:{tr['side']}"
        if key in seen:
            continue
        seen.add(key)
        if bootstrap:
            continue
        if tr["side"] == "BUY":
            jid = _jid(sid, "entry", tr["date"], "MAI")
            rec = _journal_rec(
                sid, defn, "entry", tr["date"], "MAI", "go-long",
                {"entry_px": tr.get("px"),
                 "instrument": "MAI index (signal-quality only; "
                                "not directly tradable)"},
                "open")
            journal_new.append(rec)
            open_ep = {"journal_id": jid, "entry_date": tr["date"],
                       "entry_px": tr.get("px")}
            events.append({
                "kind": "mai-entry", "strategy_id": sid,
                "as_of": tr["date"], "ticker": "MAI",
                "title": f"{defn['name']}: MAI go-long {tr['date']}",
                "trade": tr,
            })
        elif tr["side"] == "SELL":
            rec = _journal_rec(
                sid, defn, "exit", tr["date"], "MAI", "go-flat",
                {"exit_px": tr.get("px"), "pnl_pct": tr.get("pnl_pct"),
                 "days_held": tr.get("days_held")},
                "closed",
                outcome={"exit_date": tr["date"],
                         "exit_px": tr.get("px"),
                         "actual_net_return_pct": tr.get("pnl_pct"),
                         "days_held": tr.get("days_held"),
                         "exit_reason": "sma200/momentum-exit",
                         "oracle_capture": None,
                         "oracle_note": "canonical per-roundtrip oracle "
                                        "lives in wave1-oracle-replay"})
            if open_ep:
                rec["journal_id"] = open_ep["journal_id"]
            journal_new.append(rec)
            open_ep = None
            events.append({
                "kind": "mai-exit", "strategy_id": sid,
                "as_of": tr["date"], "ticker": "MAI",
                "title": f"{defn['name']}: MAI go-flat {tr['date']}",
                "trade": tr,
            })

    if bootstrap:
        # baseline: if the strategy is currently LONG, open a journal
        # episode for the holding position (no alert — it predates pilot)
        if sig["pos"] == "LONG":
            last_buy = next((t for t in reversed(sig["trades"])
                             if t["side"] == "BUY"), None)
            if last_buy:
                rec = _journal_rec(
                    sid, defn, "entry", last_buy["date"], "MAI",
                    "go-long",
                    {"entry_px": last_buy.get("px"),
                     "instrument": "MAI index (signal-quality only; "
                                    "not directly tradable)"},
                    "open", bootstrap=True)
                journal_new.append(rec)
                open_ep = {"journal_id": rec["journal_id"],
                           "entry_date": last_buy["date"],
                           "entry_px": last_buy.get("px")}
        else:
            open_ep = None

    strat_state["trades_seen"] = sorted(seen)[-400:]
    strat_state["pos"] = sig["pos"]
    strat_state["open_episode"] = open_ep
    strat_state["as_of"] = sig["as_of"]
    return strat_state


# --- alert cards + publish ---------------------------------------------------------

def alert_text_basket_rebalance(defn, as_of, entered, exited, kept,
                                basket) -> str:
    god = defn["name"]
    enters = ", ".join(entered) if entered else "none"
    exits = ", ".join(exited) if exited else "none"
    kept_s = ", ".join(kept) if kept else "none"
    n = len(basket)
    return f"""[SETUP] H3 / {god} / SET100 basket / rebalance {as_of}

1. OBSERVE — month-end rebalance: +{len(entered)} entered ({enters}), -{len(exited)} exited ({exits}), {len(kept)} kept ({kept_s}). Basket now {n} names, ~{round(100 / n, 1)}% each.
2. PREPARE — advisory only, no execution path. Names are the lowest trailing-252d median-turnover stocks in the current SET100; check spread/lot size before any real order.
3. CONFIRM — frozen rule: weights effective from the next trading day after the {as_of} close; 0.15% x portfolio-turnover cost at rebalance.
4. ENTRY PLAN — entered names carry equal weight from {as_of} close.
5. INVALIDATION — a held name leaves the bottom-10 turnover set at a later month-end, or its price series gaps.
6. EXIT PLAN — automatic at the next month-end rebalance when rank exits bottom 10; no stop-loss in the frozen rules.
7. REVIEW TIME — next month-end rebalance (~2026-12-31 if a trading day).

Evidence: wiki journal + ledger_neglect-liquidity_set100_stocks.csv + basket-position-episodes.csv"""


def alert_text_mai(defn, trade) -> str:
    god = defn["name"]
    side = trade["side"]
    px = trade.get("px")
    if side == "BUY":
        return f"""[SETUP] H2–H3 / {god} / MAI index / LONG signal {trade['date']}

1. OBSERVE — mom6m(MAI) > 0 and mom6m(USD/THB) < 0 at the {trade['date']} close; dual-momentum entry condition met.
2. PREPARE — advisory only. MAI index is not directly tradable; execution proxy (MAI ETF/constituents) undecided — signal-quality evidence only.
3. CONFIRM — frozen rule: long from the next close-to-close return; 0.15% per side.
4. ENTRY PLAN — reference px {px} at {trade['date']} close.
5. INVALIDATION — MAI close < SMA200(MAI) exits the position.
6. EXIT PLAN — SELL on the SMA200 break per frozen rules.
7. REVIEW TIME — daily after the SET/FX refresh.

Evidence: wiki journal + ledger_mai-dual-momentum.csv"""
    pnl = trade.get("pnl_pct")
    held = trade.get("days_held")
    return f"""[EXIT] H2–H3 / {god} / MAI index / flat signal {trade['date']}

1. OBSERVE — exit condition fired at the {trade['date']} close (MAI below SMA200 per frozen rules).
2. PREPARE — advisory only; round-trip closed, pnl {pnl}% over {held} days (net of 0.15%/side).
3. CONFIRM — position returns to FLAT from the next close-to-close return.
4. ENTRY PLAN — n/a; waiting for the next dual-momentum entry setup.
5. INVALIDATION — n/a while flat.
6. EXIT PLAN — already executed in the paper ledger.
7. REVIEW TIME — next signal transition.

Evidence: wiki journal + ledger_mai-dual-momentum.csv"""


def alert_text_donchian_index(defn, ev) -> str:
    """Staged alert card for a trend-donchian-index leg transition —
    same 7-point staged shape as alert_text_mai."""
    god = defn["name"]
    leg = ev.get("leg") or ev.get("ticker")
    ticker = ev.get("ticker") or leg
    trade = ev.get("trade") or {}
    sig = ev.get("signal") or {}
    cell = sig.get("cell") or "n120-donchian-low-20"
    n = sig.get("entry_n") or 120
    m = sig.get("exit_m") or 20
    px = trade.get("px")
    entry_trig = sig.get("entry_trigger")
    exit_trig = sig.get("exit_trigger")
    horizon = defn.get("primary_horizon") or "H2-H3"
    if ev["kind"] == "donchian-entry":
        return f"""[SETUP] {horizon} / {god} / {ticker} index / LONG signal {trade['date']}

1. OBSERVE — {ticker} close {px} broke above the prior {n}-day closing high {entry_trig} at the {trade['date']} close; Donchian channel breakout ({cell}), frozen T1 rules.
2. PREPARE — advisory only. Index legs are price-return benchmark/signal-quality expressions, not independently tradable — no separate paper path per registry.
3. CONFIRM — frozen rule: long from the next close-to-close return; 0.15% per side on flips.
4. ENTRY PLAN — reference px {px} at {trade['date']} close.
5. INVALIDATION — {ticker} close < prior {m}-day closing low {exit_trig} exits the position.
6. EXIT PLAN — SELL on the {m}d-low break per frozen rules; re-entry allowed, no cooldown, max one position.
7. REVIEW TIME — daily after the SET/FX refresh; sibling legs idx-set50/idx-set100/idx-mai tracked independently.

Evidence: wiki journal + strategy-registry.json trend-donchian-index + trendline-phase1 scorecards"""
    pnl = trade.get("pnl_pct")
    held = trade.get("days_held")
    return f"""[EXIT] {horizon} / {god} / {ticker} index / flat signal {trade['date']}

1. OBSERVE — exit condition fired at the {trade['date']} close ({ticker} below the prior {m}-day closing low {exit_trig} per frozen {cell} rules).
2. PREPARE — advisory only; round-trip closed, pnl {pnl}% over {held} days (net of 0.15%/side).
3. CONFIRM — leg returns to FLAT from the next close-to-close return.
4. ENTRY PLAN — n/a; waiting for the next {n}d-high breakout.
5. INVALIDATION — n/a while flat.
6. EXIT PLAN — already executed in the paper journal.
7. REVIEW TIME — next signal transition on any of the three index legs.

Evidence: wiki journal + strategy-registry.json trend-donchian-index + trendline-phase1 scorecards"""


def _evidence_links(strategy_id: str) -> list[str]:
    return [WIKI_JOURNAL_URL,
            f"docs/reports/trading-strategy-eval/ledger_{strategy_id}.csv",
            "experiments/trading-strategy-eval/strategy-registry.json"]


def publish_event(ev: dict, dry_run: bool) -> dict:
    body = {
        "from": "trading-shadow-alerts",
        "kind": "milestone",
        "title": ev["title"],
        "body": ev.get("card_text") or ev["title"],
        "source": "trading-shadow-alerts",
        "confidence": "measured",
        "visibility": "members",
        "evidence": ev.get("evidence") or [WIKI_JOURNAL_URL],
        "project": TG_PROJECT,
        "card": PROGRAM_CARD,
        "sinks": ["job", "board", "telegram", "json"],
        "idempotency_key": ev["idem"],
        "occurred_at": _now_iso(),
        "meta": {"summary": ev["title"][:80],
                 "shadow_alert": True,
                 "strategy_id": ev.get("strategy_id"),
                 "as_of": ev.get("as_of"),
                 "advisory_only": True},
    }
    if dry_run:
        return {"dry_run": True, "would_post": body["title"]}
    return post_json(f"{board_api_base()}/publish", body)


# --- wiki journal page ---------------------------------------------------------------

def _fold_journal(records: list[dict]) -> list[dict]:
    """Fold append-only entry/exit records into one row per journal_id —
    latest record wins for status/outcome, entry detail preserved."""
    order, folded = [], {}
    for r in records:
        jid = r.get("journal_id") or id(r)
        if jid not in folded:
            order.append(jid)
            folded[jid] = dict(r)
        else:
            cur = folded[jid]
            cur.update({k: v for k, v in r.items()
                        if k in ("kind", "as_of", "status", "outcome",
                                 "at", "action")})
            if r.get("detail"):
                cur.setdefault("detail", {}).update(r["detail"])
            # only position-family records fold into 'position' —
            # plan/reconcile journal records keep their own kind even
            # when they carry status=closed.
            if r.get("kind") in ("entry", "exit", "position") and \
                    (r.get("kind") == "exit" or
                     r.get("status") == "closed"):
                cur["kind"] = "position"
    return [folded[j] for j in order]


def _fmt_pct(v) -> str:
    try:
        if v in (None, ""):
            return "—"
        return f"{float(v):+.2f}%"
    except (TypeError, ValueError):
        return "—"


def _wiki_cell(v, limit=90) -> str:
    s = "" if v is None else str(v)
    s = s.replace("|", "\\|").replace("\n", " ")
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _wt_row(cells) -> str:
    """One wikitable row — '|-' separator is REQUIRED: without it every
    row merges into a single <tr> (the 2026-12-23 wiki table breakage)."""
    return "|-\n| " + " || ".join(str(c) for c in cells)


def render_journal_page(records: list[dict], marks: dict) -> str:
    folded = _fold_journal(records)
    # kind buckets: position records drive the open/resolved tables;
    # plan (daily_loop brief) and reconcile (daily_loop post-close)
    # records get their own sections — they are not positions.
    pos = [r for r in folded
           if r.get("kind") in ("entry", "exit", "position")]
    plans = [r for r in folded if r.get("kind") == "plan"]
    recons = [r for r in folded if r.get("kind") == "reconcile"]
    open_rows, closed_rows = [], []
    for r in pos:
        det = r.get("detail") or {}
        out = r.get("outcome") or {}
        sid, tk = r.get("strategy_id"), r.get("ticker")
        mark = marks.get((sid, tk))
        entry_px = det.get("entry_close") or det.get("entry_px")
        unreal = ""
        try:
            if mark and entry_px:
                unreal = _fmt_pct((float(mark) / float(entry_px) - 1)
                                  * 100)
        except (TypeError, ValueError, ZeroDivisionError):
            unreal = ""
        weight = det.get("entry_weight")
        row_open = _wt_row([
            str(r.get("as_of") or ""),
            str(r.get("god") or sid or ""),
            str(tk or ""),
            str(r.get("action") or ""),
            _fmt_pct(weight * 100) if weight else "—",
            str(entry_px or ""),
            str(mark if mark is not None else ""),
            unreal,
            str(r.get("journal_id") or ""),
        ])
        row_closed = _wt_row([
            str(r.get("as_of") or ""),
            str(r.get("god") or sid or ""),
            str(tk or ""),
            str(r.get("action") or ""),
            str(out.get("exit_date") or ""),
            _fmt_pct(out.get("actual_net_return_pct")),
            str(out.get("exit_reason") or ""),
            str(r.get("journal_id") or ""),
        ])
        (open_rows if r.get("status") == "open" else closed_rows
         ).append(row_open if r.get("status") == "open"
                  else row_closed)
    n_open = len(open_rows)
    # daily-loop sections: latest plan date's plans + latest reconcile's
    # scoreboard snapshot (carried inside the reconcile journal record,
    # so every renderer sees identical content).
    plan_days = sorted({str(r.get("as_of")) for r in plans
                        if r.get("as_of")})
    latest_plan_day = plan_days[-1] if plan_days else None
    plan_rows = []
    if latest_plan_day:
        for r in plans:
            if str(r.get("as_of")) != latest_plan_day:
                continue
            det = r.get("detail") or {}
            plan_rows.append(_wt_row([
                str(r.get("god") or r.get("strategy_id") or ""),
                _wiki_cell(det.get("what"), 110),
                _wiki_cell(det.get("when"), 70),
                _wiki_cell(det.get("why"), 110),
                _wiki_cell(det.get("invalidation"), 90),
            ]))
    recon = recons[-1] if recons else None
    recon_det = (recon or {}).get("detail") or {}
    scoreboard = recon_det.get("scoreboard") or {}
    sb_rows = []
    for sid, st in sorted((scoreboard.get("strategies") or {}).items()):
        def _f(v, nd=1, suf=""):
            try:
                return "—" if v is None else f"{float(v):+.{nd}f}{suf}"
            except (TypeError, ValueError):
                return "—"
        sb_rows.append(_wt_row([
            str(st.get("god") or sid),
            str(st.get("closed", 0)), str(st.get("open", 0)),
            _f(st.get("hit_rate_pct"), 1, "%"),
            _f(st.get("mean_net_pct"), 2, "%"),
            _f(st.get("mean_bench_net_pct"), 2, "%"),
            _f(st.get("excess_mean_pp"), 2, "pp"),
        ]))
    lines = [
        "= Trading Strategy Evaluation — Opportunity Journal =", "",
        "<div style=\"border-left:4px solid #4f46e5;padding:.6rem 1rem;"
        "margin:.8rem 0;background:#f8fafc\">",
        "'''Machine-owned page — regenerated by the "
        "<code>trading-shadow-alerts</code> + <code>daily_loop.py</code> "
        "jobs (tony_dell). Do not hand-edit; corrections go through the "
        "card comms.</div>", "",
        f"'''Program:''' [[Reports:Trading-Strategy-Evaluation-Program|"
        f"master benchmark]] · card <code>{PROGRAM_CARD}</code> · "
        "'''advisory/paper only — no real-money execution without Tony's "
        "explicit approval.'''", "",
        f"Last regenerated: <code>{_now_iso()}</code> · open setups: "
        f"'''{n_open}''' · journal positions: '''{len(pos)}'''", "",
        "== Open setups ==", "",
        "{| class=\"wikitable sortable\"",
        "! as_of !! God !! ticker !! action !! weight !! entry !! "
        "last !! unrealized !! journal_id",
    ]
    lines += open_rows + ["|}", "", "== Resolved entries ==", "",
                          "{| class=\"wikitable sortable\"",
                          "! as_of !! God !! ticker !! action !! "
                          "exit_date !! net_return !! reason !! "
                          "journal_id"]
    lines += closed_rows[-200:] + ["|}", ""]
    if len(closed_rows) > 200:
        lines.append(f"Showing latest 200 of {len(closed_rows)} resolved "
                     "entries; full history lives in the job's "
                     "journal.jsonl on tony-dell.")
        lines.append("")
    lines += ["== Daily plan ==", ""]
    if plan_rows:
        lines += [f"Latest plan date: <code>{latest_plan_day}</code> "
                  f"({len(plan_rows)} active strategies — written by "
                  "the 08:45 ICT <code>trading-daily-brief</code> "
                  "job; 'flat — regime gate' is an explicit "
                  "plan, not silence).", "",
                  "{| class=\"wikitable\"",
                  "! God !! what !! when !! why !! invalidation"]
        lines += plan_rows
        lines.append("|}")
    else:
        lines.append("No plan records yet — the daily-loop brief job "
                     "writes them each morning.")
    lines.append("")
    lines += ["== Daily reconcile + scoreboard ==", ""]
    if recon is not None:
        rd = recon_det
        ms = rd.get("marks") or {}
        lines.append(
            f"Latest reconcile: <code>{rd.get('reconcile_date')}</code>"
            f" — {ms.get('marked', 0)} marks, "
            f"{len(rd.get('closures') or [])} closures, "
            f"{len(rd.get('deviations') or [])} deviations "
            "(17:30 ICT <code>trading-daily-reconcile</code> job).")
        devs = rd.get("deviations") or []
        if devs:
            lines.append("")
            lines.append("Deviations: " + "; ".join(
                _wiki_cell(d, 140) for d in devs[:10]))
        lines.append("")
        if sb_rows:
            lines += ["Per-strategy scoreboard (closed journal "
                      "episodes; bench = strategy benchmark over the "
                      "same window, net of the same 0.15%/side cost):", "",
                      "{| class=\"wikitable sortable\"",
                      "! God !! closed !! open !! hit% !! mean net !! "
                      "bench net !! excess !!",
                      ] + sb_rows + ["|}", ""]
    else:
        lines.append("No reconcile records yet — the daily-loop "
                     "reconcile job writes them each evening.")
        lines.append("")
    # --- intraday tracking (daily_loop track mode, OPS-2640 Phase 2) --
    tracks = [r for r in folded if r.get("kind") == "track"]
    lines += ["== Intraday tracking ==", ""]
    if tracks:
        lines.append(
            "Live marks vs plan from the 12:45/16:00 ICT "
            "<code>trading-daily-track-*</code> jobs — quiet checks stay "
            "in the journal; ChabaGold/publish fire only on material "
            "deviation:")
        lines.append("")
        lines += ["{| class=\"wikitable sortable\"",
                  "! track !! slot !! as_of !! marked !! deviations "
                  "!! material !!"]
        for r in tracks[-6:]:
            det = r.get("detail") or {}
            tpos = det.get("positions") or []
            n_fresh = sum(1 for p in tpos if p.get("fresh"))
            devs = det.get("deviations") or []
            lines.append(_wt_row([
                _wiki_cell(r.get("journal_id"), 60),
                str(det.get("slot") or ""),
                str(r.get("as_of") or ""),
                f"{n_fresh}/{len(tpos)}",
                str(len(devs)),
                "YES" if det.get("material") else "no",
            ]))
        lines.append("|}")
        latest = tracks[-1]
        ldet = latest.get("detail") or {}
        ldevs = ldet.get("deviations") or []
        if ldevs:
            lines.append("")
            lines.append("Latest deviations: " + "; ".join(
                _wiki_cell(d.get("detail"), 140) for d in ldevs[:10]))
        lines.append("")
    else:
        lines.append("No intraday track records yet — the Phase-2 "
                     "track jobs write them at ~12:45/16:00 ICT.")
        lines.append("")
    # --- v2 shadow book (daily_loop counterfactuals) -------------------
    shadows = [r for r in folded if r.get("kind") == "shadow-position"]
    snaps: dict = {}
    bridge_rows = []
    for r in shadows:
        sh = (r.get("detail") or {}).get("shadow") or {}
        if sh.get("variant") == "plan-bridge":
            bridge_rows.append(r)
            continue
        key = (r.get("strategy_id"), sh.get("variant"))
        if r.get("as_of") and (
                key not in snaps
                or str(r["as_of"]) > str(snaps[key].get("as_of"))):
            snaps[key] = r
    lines += ["== Shadow book (counterfactual — NOT real positions) ==",
              ""]
    if snaps:
        lines += ["Ungated / always-long counterfactual books marked "
                  "daily by the 17:30 reconcile — FLAT days are "
                  "measurement days:", "",
                  "{| class=\"wikitable\"",
                  "! book !! as_of !! nav !! total !! day !! detail"]
        for (sid, var), r in sorted(snaps.items()):
            sh = (r.get("detail") or {}).get("shadow") or {}
            nav = sh.get("nav")
            tot = sh.get("total_ret_pct")
            dayr = sh.get("day_ret_pct")
            det = ""
            if sh.get("n_groups") is not None:
                det = (f"{sh.get('n_groups')} groups, "
                       f"{sh.get('members_fresh', '—')} members fresh")
            elif sh.get("instrument"):
                det = str(sh.get("instrument"))
            def _f2(v, suf=""):
                try:
                    return "—" if v is None else f"{float(v):+.2f}{suf}"
                except (TypeError, ValueError):
                    return "—"
            lines.append(_wt_row([
                f"{sid} [{var}]",
                str(r.get("as_of") or ""),
                str(nav if nav is not None else "—"),
                _f2(tot, "%"), _f2(dayr, "%"),
                _wiki_cell(det, 80),
            ]))
        lines.append("|}")
        lines.append("")
    if bridge_rows:
        lines += ["Plan-bridge episodes — hypothetical entries filled "
                  "at the next session's first 1h-bar open, marked "
                  "and exited like real positions (0.15%/side):", "",
                  "{| class=\"wikitable sortable\"",
                  "! as_of !! God !! ticker !! status !! entry !! "
                  "exit !! net !! reason !! journal_id"]
        for r in sorted(bridge_rows,
                        key=lambda x: str(x.get("as_of") or ""))[-40:]:
            sh = (r.get("detail") or {}).get("shadow") or {}
            out = r.get("outcome") or {}
            lines.append(_wt_row([
                str(r.get("as_of") or ""),
                str(r.get("god") or r.get("strategy_id") or ""),
                str(r.get("ticker") or ""),
                str(r.get("status") or ""),
                str(sh.get("entry_px") or ""),
                str(out.get("exit_px") or ""),
                _fmt_pct(out.get("actual_net_return_pct")),
                str(out.get("exit_reason") or ""),
                str(r.get("journal_id") or ""),
            ]))
        lines.append("|}")
        lines.append("")
    if not snaps and not bridge_rows:
        lines.append("No shadow records yet — they start with the "
                     "first v2 reconcile run.")
        lines.append("")
    lines += [
        "== How to read ==", "",
        "* Rows are the strategy's own signal events (basket month-end "
        "membership changes, MAI dual-momentum flips) — shadow/paper "
        "positions, never orders.",
        "* Basket episodes chain across rebalances while a ticker stays "
        "selected — a 'kept' name is the same economic position; only "
        "enter/exit events open/close journal rows.",
        "* Net returns use the frozen cost model (0.15% per side).",
        "* Oracle hindsight bounds are not recomputed per alert; the "
        "canonical capture/regret layer is <code>wave1-oracle-replay</code> "
        "over <code>basket-position-episodes.csv</code> / "
        "<code>wave1-oracle-episodes.csv</code>.",
        "* 'Daily plan' rows are the pre-open intended actions "
        "(what/when/why/invalidation) — explicit NO-OP plans are the "
        "point: silence is not a plan.",
        "* 'Daily reconcile' is the post-close check: marks vs plan, "
        "closures with outcome class (hit/miss/invalidated) and "
        "attribution (signal vs regime-flip vs data), plus the "
        "scoreboard snapshot.",
        "* 'Shadow book' rows are counterfactuals (kind="
        "shadow-position), never real positions: ungated sector book "
        "+ always-long MAI measure what regime-gating costs on FLAT "
        "days; plan-bridge rows are hypothetical next-open fills of "
        "non-flat plans measuring execution realism.", "",
        "[[Category:Reports]]", "[[Category:Trading]]",
    ]
    return "\n".join(lines) + "\n"


def push_wiki_page(title: str, text: str, summary: str) -> dict:
    return post_json(f"{board_api_base()}/wiki/page",
                     {"from": "trading-shadow-alerts",
                      "title": title, "wikitext": text,
                      "summary": summary}, timeout=90)


# --- main -------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True,
                    help="gold-lab data directory (live CSVs)")
    ap.add_argument("--state-dir", default="~/set-eval/shadow-alerts")
    ap.add_argument("--start-baskets", default=BASKET_START)
    ap.add_argument("--start-mai", default=MAI_START)
    ap.add_argument("--refresh", dest="refresh", action="store_true",
                    default=True)
    ap.add_argument("--no-refresh", dest="refresh",
                    action="store_false",
                    help="skip the set100_stocks year-zip upsert")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print events; no state/journal/wiki/"
                         "publish writes")
    ap.add_argument("--no-publish", action="store_true",
                    help="write state/journal/wiki but skip /publish")
    ap.add_argument("--no-wiki", action="store_true",
                    help="skip the Reports journal page push")
    a = ap.parse_args()

    def log(msg):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)

    refresh_info = None
    if a.refresh:
        refresh_info = refresh_set100_stocks(data_dir, log=log)
        log(f"refresh: {refresh_info}")

    registry = sw.load_registry()
    state = load_state(state_dir)
    records = journal_read(state_dir)
    events: list[dict] = []
    journal_new: list[dict] = []
    marks: dict = {}
    bootstrap = not state.get("strategies")

    # Roster = wave_1 (the scored/scoring set) UNION active-status
    # strategies, deduped, wave_1 first. Per-sid adapter dispatch below
    # decides what actually computes — roster membership alone emits
    # nothing.
    roster = list(dict.fromkeys(
        list(registry.get("wave_1") or []) +
        [s.get("id") for s in registry.get("strategies", [])
         if s.get("status") in ALERT_STATUSES]))
    for sid in roster:
        defn = sw.strategy_def(registry, sid)
        if defn.get("status") == "dead":
            continue
        strat_state = state["strategies"].setdefault(sid, {})
        try:
            if sid in ("neglect-liquidity", "liquidity-gated-momentum"):
                picks, P, as_of = basket_signal(
                    data_dir, defn, defn["universe"]["primary"],
                    start=a.start_baskets)
                strat_state = diff_basket(defn, picks, P, strat_state,
                                           events, journal_new)
                last_px = P.iloc[-1]
                for t in (strat_state.get("basket") or []):
                    try:
                        marks[(sid, t)] = float(last_px[t])
                    except Exception:
                        pass
            elif sid == "mai-dual-momentum":
                sig = mai_signal(data_dir, start=a.start_mai)
                strat_state = diff_mai(defn, sig, strat_state,
                                       events, journal_new)
                marks[(sid, "MAI")] = sig["px"]
            elif sid == "trend-donchian-index":
                sig = donchian_index_signal(data_dir)
                strat_state = diff_donchian_index(
                    defn, sig, strat_state, events, journal_new)
                for leg, s in sig.items():
                    tk = DONCHIAN_LEG_TICKER.get(leg)
                    if tk and s.get("close") is not None:
                        marks[(sid, tk)] = float(s["close"])
            else:
                log(f"{sid}: no shadow-alert adapter, skipped")
                continue
            log(f"{sid}: as_of={strat_state.get('as_of')} "
                f"state={ {k: v for k, v in strat_state.items() if k in ('pos', 'last_rebalance', 'basket', 'legs_summary')} }")
        except Exception as e:
            log(f"{sid}: signal computation failed: {e}")
            strat_state["last_error"] = f"{_now_iso()} {e}"
        state["strategies"][sid] = strat_state

    # daily_loop reconcile marks (set_intraday-sourced, may be fresher
    # than the EOD panel) win when at least as fresh — keeps the wiki
    # 'last' column monotonic across the two jobs' renders.
    panel_asof = max((str(s.get("as_of") or "")
                      for s in state["strategies"].values()), default="")
    marks = overlay_marks(marks, state_dir, panel_asof or None)

    # --- emit ---------------------------------------------------------------------
    published = []
    alert_events = []
    for ev in events:
        if ev["kind"] in ("basket-entry", "basket-exit"):
            continue  # journal detail only — the consolidated rebalance
            # card carries the alert (one TG card per rebalance, not per name)
        if ev["kind"] == "basket-rebalance":
            defn = sw.strategy_def(registry, ev["strategy_id"])
            ev["card_text"] = alert_text_basket_rebalance(
                defn, ev["as_of"], ev["entered"], ev["exited"],
                ev["kept"], ev["basket"])
        elif ev["kind"] in ("mai-entry", "mai-exit"):
            defn = sw.strategy_def(registry, ev["strategy_id"])
            ev["card_text"] = alert_text_mai(defn, ev["trade"])
        elif ev["kind"] in ("donchian-entry", "donchian-exit"):
            defn = sw.strategy_def(registry, ev["strategy_id"])
            ev["card_text"] = alert_text_donchian_index(defn, ev)
        ev["idem"] = "shadow-alert:" + ":".join(
            str(x) for x in (ev["strategy_id"], ev["kind"], ev["as_of"],
                             ev.get("ticker") or "basket"))
        ev["evidence"] = _evidence_links(ev["strategy_id"])
        alert_events.append(ev)

    if alert_events and not bootstrap:
        for ev in alert_events:
            if a.no_publish:
                published.append({"skipped": "no-publish",
                                  "title": ev["title"]})
                continue
            try:
                r = publish_event(ev, dry_run=a.dry_run)
                published.append({"title": ev["title"], "result": r})
                log(f"publish: {ev['title']} -> "
                    f"{r.get('message', r)}")
            except Exception as e:
                published.append({"title": ev["title"], "error": str(e)})
                log(f"publish FAILED {ev['title']}: {e}")
    elif alert_events and bootstrap:
        log(f"bootstrap run: {len(alert_events)} alert events suppressed "
            "(baseline capture — alerts start on the next transition)")

    if not a.dry_run:
        for rec in journal_new:
            journal_append(state_dir, rec)
        all_records = records + journal_new
        state["last_run"] = {"at": _now_iso(),
                             "events": len(events),
                             "alert_events": len(alert_events),
                             "bootstrap": bootstrap,
                             "refresh": refresh_info}
        if not a.no_wiki:
            text = render_journal_page(all_records, marks)
            digest = hashlib.sha256(text.encode()).hexdigest()[:16]
            wj = state.setdefault("wiki_journal", {})
            if digest != wj.get("hash"):
                try:
                    r = push_wiki_page(
                        WIKI_JOURNAL_TITLE, text,
                        f"shadow alerts journal regen "
                        f"({len(all_records)} entries)")
                    wj.update({"title": WIKI_JOURNAL_TITLE,
                               "hash": digest, "pushed_at": _now_iso(),
                               "result": r})
                    log(f"wiki journal pushed: revid={r.get('revid')}")
                except Exception as e:
                    log(f"wiki journal push FAILED: {e}")
                    wj["last_error"] = str(e)
            else:
                log("wiki journal unchanged — skip push")
        save_state(state_dir, state)
    else:
        log("dry-run: no state/journal/wiki/publish writes")

    print(json.dumps({
        "bootstrap": bootstrap,
        "data_end": {sid: st.get("as_of")
                     for sid, st in state["strategies"].items()},
        "events": [{"kind": e["kind"], "strategy": e["strategy_id"],
                    "as_of": e["as_of"], "ticker": e.get("ticker"),
                    "title": e["title"]} for e in events],
        "alert_events": [e["title"] for e in alert_events],
        "published": published,
        "refresh": refresh_info,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
