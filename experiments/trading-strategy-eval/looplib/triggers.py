from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import numpy as np
import pandas as pd
from .regime import _close_series
from .util import _pct
from strategies.trend_donchian_index import _donchian_ticker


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
