from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import pandas as pd
import shadow_alerts as sa  # noqa: E402
sw = sa.sw
from .intraday import _intraday_close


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
