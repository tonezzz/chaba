#!/usr/bin/env python3
"""Forecast resolver — scores matured ledger predictions at their
predeclared horizons (OPS-2434 / market-theory-reality-ledger).

Reads ~/gold-eval/forecast/predictions.jsonl + resolutions.jsonl and the
lab CSVs, appends one terminal resolution record per (prediction,
horizon): status=resolved with outcome+scores, or status=invalid when
the outcome data never materialises (stale/missing bars).

Outcome conventions (documented, deliberately simple for MVP):
- daily horizons: start = last daily close dated <= created date;
  end   = last daily close dated <= resolve_at date (most recent
  completed session at resolution time).
- 12h horizon: hourly bars (gc_f_1h.csv / thb_x_1h.csv); composite
  XAU_THB_BG approximated per-leg: ret_bg = (1+ret_xau)(1+ret_thb)-1.
- MFE/MAE over closes inside (start, end] (favourable/adverse excursion
  of the asset price, sign-normalised to the forecast direction).
- HOLD/flat actions: hit is |fwd_ret| <= FLAT_BAND; decision value is
  the foregone buy-hold move (opportunity cost), no roundtrip cost.
- Directional actions: decision_value_bp_net = dir*fwd_ret_bp - cost.

Env: GOLD_DATA_DIR overrides the lab data dir; FORECAST_LEDGER_DIR and
FORECAST_PG are honoured via forecast_ledger.

Run:  .venv/bin/python live/forecast_resolve.py   (from lab dir)
"""
import csv
import sys
from datetime import date as _date
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forecast_ledger as fl  # noqa: E402

DATA = Path(__import__("os").environ.get(
    "GOLD_DATA_DIR", fl.LAB / "data"))
BG_OZ = 0.4729          # Thai 96.5% baht-weight bar, fine-gold oz
FLAT_BAND = 0.003       # |fwd ret| <= 0.3% counts as a correct HOLD
INVALID_GRACE = timedelta(days=4)   # wait this long past resolve_at

UTC = timezone.utc

# asset -> daily series spec: (xau_file, thb_file, kind)
# kind "xau"/"thb" = single leg close; "bg" = xau*thb*BG_OZ composite.
DAILY_FILES = {
    "xau_usd.csv": "date,close",
    "usd_thb.csv": "date,open,high,low,close",
}


def _f(x):
    try:
        if x in (None, ""):
            return None
        v = float(x)
        return v if v == v else None
    except Exception:
        return None


def load_daily():
    """Return {'xau': {date: close}, 'thb': {date: close}}."""
    out = {"xau": {}, "thb": {}}
    for fname, key in (("xau_usd.csv", "xau"), ("usd_thb.csv", "thb")):
        p = DATA / fname
        if not p.exists():
            continue
        with p.open() as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                c = _f(r.get("close"))
                if d and c is not None:
                    out[key][d] = c
    return out


def composite_bg(daily):
    """{date: xau*thb*BG_OZ} on dates where both legs exist."""
    out = {}
    for d, x in daily["xau"].items():
        t = daily["thb"].get(d)
        if t is not None:
            out[d] = x * t * BG_OZ
    return out


def load_intraday():
    """{'xau': {epoch_hour: close}, 'thb': {...}} from the 1h CSVs."""
    out = {"xau": {}, "thb": {}}
    for fname, key in (("gc_f_1h.csv", "xau"), ("thb_x_1h.csv", "thb")):
        p = DATA / fname
        if not p.exists():
            continue
        with p.open() as f:
            for r in csv.DictReader(f):
                t = _f(r.get("ts"))
                c = _f(r.get("close"))
                if t is not None and c is not None:
                    # bucket to the hour so the two legs align
                    out[key][int(t) // 3600] = c
    return out


def _hour(ts):
    return int(ts.timestamp()) // 3600


def series_for_asset(asset, daily, intra):
    """Uniform accessor: kind + lookups for one asset.

    Returns dict with:
      kind: 'daily'|'hourly'|'hourly_pair'
      daily_series: {date: price}   (for daily kind)
      legs: {'xau': {hour: px}, 'thb': {hour: px}}  (hourly kinds)
    """
    if asset == "XAU_USD" or asset == "GC=F":
        return {"kind": "daily", "series": daily["xau"],
                "legs": {"xau": intra["xau"]}}
    if asset == "USD_THB" or asset == "THB=X":
        return {"kind": "daily", "series": daily["thb"],
                "legs": {"thb": intra["thb"]}}
    if asset.startswith(("SET:", "DR80:")):
        # advisor benchmark (BEN-2588): SET:<T> / DR80:<T> resolve on
        # the siamchart EOD store — close-only series, same convention
        # as the gold legs. DR80 tickers live in the same dir
        # (fetch_set50_stocks WATCH), so the path is unchanged.
        # NB: split on the first colon — asset[4:] strips only "SET:"
        # and turned "DR80:<T>" into ":<T>" (no series -> terminal
        # invalid; dr80-us-stock-screen, fixed 2027-01-01).
        return {"kind": "daily",
                "series": set_series(asset.split(":", 1)[1]),
                "legs": {}}
    # default composite baht-gold
    return {"kind": "daily", "series": composite_bg(daily),
            "legs": {"xau": intra["xau"], "thb": intra["thb"]}}


_SET_CACHE = {}


def set_series(ticker):
    """{date: close} for one SET ticker from data/set50_stocks/<T>.csv.
    Cached per process — the resolver sees many predictions per ticker."""
    if ticker in _SET_CACHE:
        return _SET_CACHE[ticker]
    out = {}
    p = DATA / "set50_stocks" / f"{ticker}.csv"
    if p.exists():
        try:
            with p.open() as f:
                for r in csv.DictReader(f):
                    d = (r.get("date") or "").strip()[:10]
                    c = _f(r.get("close"))
                    if d and c is not None:
                        out[d] = c
        except Exception:
            pass
    _SET_CACHE[ticker] = out
    return out


def _level_fills(dlist, closes, start_px, levels):
    """Per-level fill check over the resolved window (close-only —
    conservative: intra-day wick touches are missed, disclosed via
    level_fill_method). Buy fills when a close <= level px, sell when
    a close >= level px; px = start_px * (1 + offset_pct/100)."""
    out = []
    for lv in levels or []:
        if not isinstance(lv, dict):
            continue
        side = lv.get("side")
        off = _f(lv.get("offset_pct"))
        if side not in ("buy", "sell") or off is None or not start_px:
            continue
        px = start_px * (1 + off / 100.0)
        hit = None
        for d, v in zip(dlist, closes):
            if (side == "buy" and v <= px) or \
                    (side == "sell" and v >= px):
                hit = d
                break
        out.append({"side": side, "offset_pct": off,
                    "label": lv.get("label"), "weight": lv.get("weight"),
                    "px": round(px, 4),
                    "filled": hit is not None,
                    "first_fill_date": hit})
    return out


def _last_le(sorted_keys, key):
    """last key <= given key (sorted list of str/int)."""
    import bisect
    i = bisect.bisect_right(sorted_keys, key) - 1
    return sorted_keys[i] if i >= 0 else None


def _first_ge(sorted_keys, key):
    import bisect
    i = bisect.bisect_left(sorted_keys, key)
    return sorted_keys[i] if i < len(sorted_keys) else None


def daily_outcome(asset_spec, created, resolve_at, horizon, levels=None):
    """Resolve one daily-horizon prediction. Returns outcome dict or
    (None, reason)."""
    series = asset_spec["series"]
    if not series:
        return None, "no daily series"
    dates = asset_spec.get("_dates")
    if dates is None:
        dates = sorted(series)
        asset_spec["_dates"] = dates  # cache for batch callers (backtest)
    cdate = created.date().isoformat()
    rdate = resolve_at.date().isoformat()
    # start: last close dated on/before the prediction date
    s_key = _last_le(dates, cdate)
    if s_key is None:
        return None, "no start bar"
    # end: first session close dated on/after the resolution date —
    # weekend/holiday resolve_at rolls forward to the next trading
    # session (the "next comparable session" convention). Bounded to
    # rdate+5d so a data hole can't stretch a horizon silently.
    e_key = _first_ge(dates, rdate)
    if e_key is None or e_key <= s_key:
        return None, "no end bar yet"
    rd = _date.fromisoformat(rdate)
    if (_date.fromisoformat(e_key) - rd).days > 5:
        return None, "end bar too far past resolve date"
    # window closes for MFE/MAE: dates in (s_key, e_key]
    i0 = dates.index(s_key)
    i1 = dates.index(e_key)
    window = [series[d] for d in dates[i0 + 1:i1 + 1]]
    start, end = series[s_key], series[e_key]
    out = {
        "start_ts": f"{s_key}T00:00:00+00:00",
        "end_ts": f"{e_key}T00:00:00+00:00",
        "start_price": round(start, 4),
        "end_price": round(end, 4),
        "window_closes": [round(v, 4) for v in window],
        "forward_return_pct": round((end / start - 1) * 100, 4)
        if start else None,
    }
    if levels:
        fills = _level_fills(dates[i0 + 1:i1 + 1], window, start, levels)
        out["level_fills"] = fills
        out["level_fill_method"] = "close_only"
        # ladder edge vs holding each tranche to the horizon-end mark:
        # sell rung filled at px_f -> edge = px_f - end; buy rung ->
        # end - px_f. bp of start notional, weight-normalised over the
        # filled rungs only (unfilled tranches = held, zero edge).
        pnl = 0.0
        wsum = 0.0
        for f in fills:
            if not f.get("filled"):
                continue
            w = f.get("weight") or (1.0 / max(len(fills), 1))
            diff = ((f["px"] - end) if f["side"] == "sell"
                    else (end - f["px"]))
            pnl += w * diff / start * 1e4 if start else 0.0
            wsum += w
        out["level_pnl_bp_vs_end"] = round(pnl, 2) if fills else None
        out["level_pnl_weight"] = round(wsum, 4) if fills else None
    return out, None


def hourly_outcome(asset_spec, created, resolve_at):
    """Resolve the 12h horizon from 1h bars. Composite asset uses the
    per-leg approximation ret=(1+rx)(1+rt)-1."""
    legs = asset_spec["legs"]
    if "xau" not in legs and "thb" not in legs:
        return None, "no hourly legs"
    # no intraday collection at all -> stay pending, never invalidate
    # (the 12h lane is optional until collect_intraday covers the window)
    if not any(legs.get(k) for k in ("xau", "thb")):
        return None, "intraday collection absent"
    c_h, r_h = _hour(created), _hour(resolve_at)

    def leg_ret(leg):
        s = legs.get(leg) or {}
        if not s:
            return None, None, None
        keys = sorted(s)
        sk = _last_le(keys, c_h)
        ek = _last_le(keys, r_h)
        if sk is None or ek is None or ek <= sk:
            return None, None, None
        closes = [s[k] for k in keys[keys.index(sk) + 1:keys.index(ek) + 1]]
        return s[sk], s[ek], closes

    xs, xe, xc = leg_ret("xau")
    ts_, te, tc = leg_ret("thb")
    if xs is None and ts_ is None:
        return None, "no hourly bars"
    # composite return: whichever legs exist combine multiplicatively
    rx = (xe / xs - 1) if xs else 0.0
    rt = (te / ts_ - 1) if ts_ else 0.0
    ret = (1 + rx) * (1 + rt) - 1
    # price-level proxy for start/end: composite of leg prices when both
    # exist, else the single leg scaled — kept informational only
    start_px = (xs * ts_ * BG_OZ) if (xs and ts_) else (xs or ts_)
    end_px = (xe * te * BG_OZ) if (xe and te) else (xe or te)
    # MFE/MAE on the xau leg closes (dominant mover); thb leg is slow
    mfe = mae = None
    if xc:
        path = [v / xs - 1 for v in xc] if xs else []
        if path:
            mfe, mae = max(path), min(path)
    return {
        "start_ts": datetime.fromtimestamp(c_h * 3600, UTC).isoformat(),
        "end_ts": datetime.fromtimestamp(r_h * 3600, UTC).isoformat(),
        "start_price": round(start_px, 4) if start_px else None,
        "end_price": round(end_px, 4) if end_px else None,
        "forward_return_pct": round(ret * 100, 4),
        "mfe_leg_ret_pct": round(mfe * 100, 4) if mfe is not None else None,
        "mae_leg_ret_pct": round(mae * 100, 4) if mae is not None else None,
        "legs": {"xau_ret_pct": round(rx * 100, 4) if xs else None,
                 "thb_ret_pct": round(rt * 100, 4) if ts_ else None},
        "approximation": "per-leg multiplicative composite",
    }, None


def score_outcome(pred, outcome):
    """Turn raw outcome into hit/decision scores for one prediction."""
    f = pred.get("forecast") or {}
    direction = f.get("direction") or "flat"
    action = f.get("action")
    ret = outcome.get("forward_return_pct")
    scores = {"brier": None, "log_loss": None, "interval_covered": None}
    decision_bp = None
    opportunity_bp = None
    if ret is None:
        return scores, decision_bp, opportunity_bp, None
    ret_frac = ret / 100.0
    cost = ((pred.get("cost_model") or {}).get("roundtrip_pct")
            or fl.DEFAULT_COST["roundtrip_pct"])
    cost_bp = cost * 1e4
    if direction == "up":
        hit = ret > 0
        s = 1
    elif direction == "down":
        hit = ret < 0
        s = -1
    else:  # flat / HOLD — correct if the market stayed inside the band
        hit = abs(ret_frac) <= FLAT_BAND
        s = 0
    scores["direction_correct"] = int(hit) if hit is not None else None
    scores["flat_band"] = FLAT_BAND if s == 0 else None
    if s == 0:
        # HOLD: no cost; opportunity cost = what buy-hold made
        decision_bp = 0.0
        opportunity_bp = ret * 100.0  # pct -> bp
    else:
        decision_bp = s * ret * 100.0 - cost_bp  # pct*100=bp
        opportunity_bp = None
    # MFE/MAE sign-normalised to direction (favourable = direction win)
    mfe = outcome.get("mfe_pct")
    mae = outcome.get("mae_pct")
    if mfe is None:
        mfe = outcome.get("mfe_leg_ret_pct")
    if mae is None:
        mae = outcome.get("mae_leg_ret_pct")
    if mfe is not None:
        outcome["mfe_pct_dir"] = round(s * mfe, 4) if s else mfe
    if mae is not None:
        outcome["mae_pct_dir"] = round(s * mae, 4) if s else mae
    outcome["decision_value_bp_net"] = (
        round(decision_bp, 2) if decision_bp is not None else None)
    outcome["opportunity_cost_bp"] = (
        round(opportunity_bp, 2) if opportunity_bp is not None else None)
    outcome["execution_assumption"] = (
        "next_open_or_live_quote_match" if pred.get("variant_id")
        and "sm2t15mh730" in str(pred.get("variant_id"))
        else "signal_close_or_live_quote_match")
    return scores, decision_bp, opportunity_bp, hit


def _derive_mfe_mae(outcome):
    """Daily path: window closes -> mfe/mae vs start price."""
    if outcome.get("mfe_pct") is not None:
        return
    wc = outcome.pop("window_closes", None)
    sp = outcome.get("start_price")
    if wc and sp:
        rets = [v / sp - 1 for v in wc]
        outcome["mfe_pct"] = round(max(rets) * 100, 4)
        outcome["mae_pct"] = round(min(rets) * 100, 4)


def resolve_prediction(pred, asset_spec, now):
    """Resolve all due horizons for one prediction. Returns list of
    (horizon, status) written."""
    written = []
    horizons = pred.get("horizons") or []
    resolve_at = pred.get("resolve_at") or {}
    done = fl.resolved_keys()
    created = datetime.fromisoformat(pred["created_ts"])
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    for h in horizons:
        if (pred["prediction_id"], h) in done:
            continue
        rat = resolve_at.get(h)
        if not rat:
            continue
        rat_dt = datetime.fromisoformat(rat)
        if rat_dt.tzinfo is None:
            rat_dt = rat_dt.replace(tzinfo=UTC)
        if now < rat_dt:
            continue  # not mature yet
        if h == "12h":
            outcome, err = hourly_outcome(asset_spec, created, rat_dt)
        else:
            levels = (pred.get("forecast") or {}).get("levels")
            outcome, err = daily_outcome(asset_spec, created, rat_dt, h,
                                         levels=levels)
        if outcome is None:
            if err == "intraday collection absent":
                continue  # feature not deployed — leave open, no invalid
            if now > rat_dt + INVALID_GRACE:
                fl.record_resolution(
                    pred["prediction_id"], h, status="invalid",
                    reason=err or "outcome data missing",
                    resolved_ts=now)
                written.append((h, "invalid"))
            continue  # else: data not in yet, retry next run
        _derive_mfe_mae(outcome)
        scores, dbp, obp, hit = score_outcome(pred, outcome)
        rec = fl.record_resolution(
            pred["prediction_id"], h, status="resolved",
            outcome=outcome, scores=scores, resolved_ts=now)
        if rec:
            written.append((h, "resolved"))
    return written


def main():
    now = datetime.now(UTC)
    daily = load_daily()
    intra = load_intraday()
    asset_spec = series_for_asset("XAU_THB_BG", daily, intra)
    preds = fl.load_predictions()
    done = fl.resolved_keys()
    n_new = 0
    for pred in preds:
        pid = pred.get("prediction_id")
        if not pid or "created_ts" not in pred:
            continue
        asset = pred.get("asset") or "XAU_THB_BG"
        spec = series_for_asset(asset, daily, intra)
        wrote = resolve_prediction(pred, spec, now)
        n_new += len(wrote)
    # summary line for cron logs
    n_pred = len(preds)
    n_res = len(done)
    print(f"forecast_resolve: {n_pred} predictions, "
          f"{n_res} resolutions on file, {n_new} new this run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
