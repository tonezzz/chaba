from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, timezone
import collect_set_intraday as csi  # noqa: E402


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
