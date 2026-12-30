from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import pandas as pd
import shadow_alerts as sa  # noqa: E402
sw = sa.sw
from .intraday import _ict_date_of_ts, _intraday_close, _intraday_symbol
from .util import SHADOW_COST, _now_iso

SHADOW_CARRY_DAYS = 10                # member-mark staleness (SET days)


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
