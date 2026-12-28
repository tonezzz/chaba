#!/usr/bin/env python3
"""Paper-trade ledger v3 — new-ideas gold strategy, Thai 96.5% units + volume.

Instrument: 1 baht-weight gold bar (บาททอง) = 15.244 g @ 96.5% purity
           = 0.4729 oz fine gold (BG_TO_OZ_PURITY965, verified vs GATA;
           convention per docs/kb/gold-trading-ylg.md).
xau_thb_bg  = xau_usd_close * usd_thb_close * 0.4729   [fine-gold parity;
           Thai bar premium/making charge NOT modeled — flag for Tony]

Strategy rules: unchanged (see OPS-2055 spec).
Volume overlay: GC=F daily volume / 60d rolling median (min_periods=30);
  days with volume < 1000 contracts treated as missing (Yahoo GC=F volume
  is unreliable pre-~2023 — sparse tiny values). vol5 = 5d mean ratio.
  Filters: --vol-buy-max X (buy only if vol5<=X), --vol-sell-min Y.
  Source: data/gc_f_daily_vol.csv refreshed daily by collect.py's shared
  GC=F fetch (card gold-gc-f-volume-refresh-wire); the legacy manual
  ~/gold-eval/data/gc_f_daily_vol.csv cache is the fallback — it froze
  2026-12-07 and NaN vol5 makes vol_ok() pass (ungated) silently.

Cost: --cost-rt (default 0.0012 = the measured YLG round-trip, see
  docs/kb/gold-trading-ylg.md) is charged half per side: a BUY pays
  entry*(1+rt/2), a SELL receives xau*(1-rt/2). 0 restores the old
  frictionless ledger.

Timing convention: signal computed at close of day d. Default
fill="close" transacts at that close (entry_thb = px_bg). With
fill="next-open" the signal pends and fills at the NEXT session's
open: BUY pays bg_open = xau_open*thb_open*BG_OZ, SELL_GOLD receives
xau_open USD/oz, CONVERT exchanges at thb_open. The pos column then
shows the true economic state (still FLAT/LONG overnight after a
signal). Requires data/xau_usd_ohlc.csv (collect.py SERIES entry);
opens fall back to same-day close when a bar is missing.

Run:  .venv/bin/python paper_trade.py --from 2026-11-01 --tag oos
      .venv/bin/python paper_trade.py --from 2015-06-01 --tag insample-vol \
          --vol-buy-max 1.0 --vol-sell-min 1.0
      .venv/bin/python paper_trade.py --from 2015-06-01 --tag insample-no \
          --fill next-open
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path.home() / "CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"
EV = Path.home() / "gold-eval/data"
OUT = Path.home() / "gold-eval/paper"

BG_OZ = 0.4729          # 15.244g x 0.965 / 31.1035 — Thai 96.5% baht-weight
VOL_FLOOR = 1000        # contracts/day below this = garbage (pre-2023 Yahoo)
SPIKE = 0.03
CONV_DAYS = 21
REGIME_HI = 34.85
REGIME_LO = 30.90
MED_N = 20
VOL_MED_N = 60
HYST_BUF = 0.03         # THB dead-band vs med20 — kills median-hover flapping


def thb_hyst_state(thb, med, buf=HYST_BUF):
    """Sticky above/below vs rolling median (hysteresis dead band ±buf).

    Sequential/point-in-time: 'above' once thb > med+buf, 'below' once
    thb < med-buf, holds previous inside the band, None until the first
    decisive exit. Use for the THB-vs-median gates instead of raw
    comparisons — intraday/daily noise near the median no longer flips
    signals (observed 4x flap on 2026-12-08)."""
    state = None
    out = []
    for t, m in zip(np.asarray(thb, dtype=float),
                    np.asarray(med, dtype=float)):
        if np.isnan(m):
            out.append(state)
            continue
        if t > m + buf:
            state = "above"
        elif t < m - buf:
            state = "below"
        out.append(state)
    return pd.Series(out, index=thb.index)


def live_thb_state(df, thb_now, med20_now, today, buf=HYST_BUF):
    """Hysteresis state for a live quote: daily-close state entering
    today, overlaid by today's live THB vs med20±buf."""
    comp = df[[d.date() < today for d in df.index]]
    if comp.empty:
        return None
    full = thb_hyst_state(df["thb"], df["med20"], buf)
    daily_st = full.loc[comp.index].iloc[-1]
    if thb_now > med20_now + buf:
        return "above"
    if thb_now < med20_now - buf:
        return "below"
    return daily_st


def load(hyst=HYST_BUF):
    xau = pd.read_csv(LAB / "xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
    thb = pd.read_csv(LAB / "usd_thb.csv", parse_dates=["date"]).set_index("date")
    df = pd.DataFrame({"xau": xau, "thb": thb["close"]}).dropna()
    df["xau_thb_bg"] = df["xau"] * df["thb"] * BG_OZ   # THB per baht-weight bar
    df["r5_xau"] = df["xau"] / df["xau"].shift(5) - 1
    df["med20"] = df["thb"].rolling(MED_N).median()
    # vol source: prefer the collect.py-refreshed lab copy; the manual
    # ~/gold-eval cache is the legacy fallback (frozen 2026-12-07)
    vp = LAB / "gc_f_daily_vol.csv"
    if not vp.exists():
        vp = EV / "gc_f_daily_vol.csv"
    if vp.exists():
        vol = pd.read_csv(vp, parse_dates=["date"]).set_index("date")["volume"].astype(float)
        vol = vol[~vol.index.duplicated(keep="last")]
        vol = vol.where(vol >= VOL_FLOOR)          # drop garbage days
        df["volume"] = vol.reindex(df.index)
        vmed = df["volume"].rolling(VOL_MED_N, min_periods=30).median()
        df["vol_ratio_d"] = df["volume"] / vmed
        df["vol5"] = df["vol_ratio_d"].rolling(5, min_periods=3).mean()
    else:
        df["vol5"] = np.nan
    df["thb_state"] = thb_hyst_state(df["thb"], df["med20"], hyst)
    # next-open fill prices: per-leg opens of the composite instrument.
    # xau leg needs GC=F OHLC (xau_usd_ohlc.csv); thb leg already OHLC.
    ohlc = LAB / "xau_usd_ohlc.csv"
    if ohlc.exists():
        xau_o = pd.read_csv(ohlc, parse_dates=["date"]
                            ).set_index("date")["open"].astype(float)
        df["xau_open"] = xau_o.reindex(df.index, method="ffill") \
            .fillna(df["xau"])
        df["thb_open"] = thb["open"].reindex(df.index, method="ffill") \
            .fillna(df["thb"])
        df["bg_open"] = df["xau_open"] * df["thb_open"] * BG_OZ
    else:
        print("WARN: xau_usd_ohlc.csv missing — --fill next-open disabled",
              file=sys.stderr)
        df["xau_open"] = df["thb_open"] = df["bg_open"] = np.nan
    return df.dropna(subset=["r5_xau", "med20"])


def run(df, start, vol_buy_max=None, vol_sell_min=None, mtf_gate=None,
        mtf_sell_max=None, fill="close", trail_pct=None,
        max_hold_days=None, cost_rt=0.0, ext_flat=None):
    pos = "FLAT"
    half = cost_rt / 2.0
    pay, recv = 1 + half, 1 - half   # buy pays the spread half, sell nets it
    entry_thb = sell_xau = sell_date = conv_deadline = None
    entry_date = peak_px = None     # LONG-leg risk bounds state
    pending = None          # next-open: (kind, signal_date) awaiting fill
    trades = []
    rows = []

    # ext_flat (card signal-geom-regime-overlay): optional bool Series
    # indexed like df.index — True forces the book flat (blocks buys,
    # sells LONG -> USD_LEG -> normal convert path). Research overlay
    # only; default None = live behavior unchanged.
    ef = None
    if ext_flat is not None:
        if isinstance(ext_flat, pd.Series):
            ef = ext_flat.reindex(df.index).fillna(False) \
                .astype(bool).to_numpy()
        else:
            ef = np.asarray(ext_flat, dtype=bool)

    def vol_ok(side, v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return True
        if side == "BUY" and vol_buy_max is not None:
            return v <= vol_buy_max
        if side == "SELL" and vol_sell_min is not None:
            return v >= vol_sell_min
        return True

    def fillable(r, col):
        v = r.get(col)
        return not (v is None or (isinstance(v, float) and np.isnan(v)))

    for i, (d, r) in enumerate(df.iterrows()):
        if d < pd.Timestamp(start):
            continue
        flat_now = bool(ef[i]) if ef is not None else False
        px_bg = r["xau_thb_bg"]
        thb = r["thb"]
        action = ""

        # next-open: yesterday's signal fills at THIS session's open.
        # pos/mtm then reflect the true economic state all along.
        if fill == "next-open" and pending is not None:
            kind, sig_d, trig = pending
            pending = None
            if kind == "BUY":
                pos = "LONG"
                entry_thb = float(r["bg_open"]) * pay
                entry_date, peak_px = d, px_bg
                action = "BUY"
                trades.append(dict(
                    date=str(d.date()), sig_date=str(sig_d.date()),
                    side="BUY", xau_thb_bg=round(entry_thb, 2),
                    thb=round(float(r["thb_open"]), 4)))
            elif kind == "SELL":
                pos = "USD_LEG"
                sell_xau = float(r["xau_open"]) * recv
                sell_date = d
                conv_deadline = d + pd.Timedelta(days=CONV_DAYS)
                action = "SELL->USD_LEG"
                trades.append(dict(
                    date=str(d.date()), sig_date=str(sig_d.date()),
                    side="SELL_GOLD", xau=round(sell_xau, 2),
                    thb=round(float(r["thb_open"]), 4),
                    xau_thb_bg=round(float(r["bg_open"]), 2),
                    trigger=trig, note="convert within 21d"))
            elif kind == "CONVERT":
                conv_thb = float(r["thb_open"])
                proceeds_thb = sell_xau * BG_OZ * conv_thb
                pnl = proceeds_thb - entry_thb
                trades.append(dict(
                    date=str(d.date()), sig_date=str(sig_d.date()),
                    side="CONVERT", days_held=int((d - sell_date).days),
                    conv_thb=round(conv_thb, 4),
                    proceeds_thb=round(proceeds_thb, 2),
                    entry_thb=round(entry_thb, 2),
                    pnl_thb=round(pnl, 2),
                    pnl_pct=round(pnl / entry_thb * 100, 2)))
                pos = "FLAT"
                entry_thb = entry_date = peak_px = None
                action = "CONVERT->FLAT"

        weak = thb > REGIME_HI
        strong = thb < REGIME_LO
        regime = "weak-baht" if weak else ("strong-baht" if strong else "neutral")
        v5 = r.get("vol5", np.nan)
        v5 = None if (isinstance(v5, float) and np.isnan(v5)) else float(v5)

        if pos == "FLAT":
            if flat_now and pending is not None and pending[0] == "BUY":
                pending = None
            buy_ok = (r["r5_xau"] <= 0 and r["thb_state"] == "below" and not weak
                      and vol_ok("BUY", v5) and not flat_now)
            if mtf_gate is not None:
                ms = r.get("mtf_score")
                ms = 0.0 if (ms is None or (isinstance(ms, float) and np.isnan(ms))) else float(ms)
                buy_ok = buy_ok and ms >= mtf_gate
            if buy_ok:
                if fill == "next-open":
                    if fillable(r, "bg_open"):
                        pending = ("BUY", d, "sig")
                else:
                    pos = "LONG"
                    entry_thb = px_bg * pay
                    entry_date, peak_px = d, px_bg
                    action = "BUY"
                    trades.append(dict(date=str(d.date()), side="BUY",
                                       xau_thb_bg=round(px_bg, 2), thb=round(thb, 4),
                                       vol5=round(v5, 2) if v5 is not None else None))

        elif pos == "LONG":
            peak_px = max(peak_px, px_bg)
            signal_sell = (r["r5_xau"] > SPIKE and r["thb_state"] == "above"
                           and not weak and not strong and vol_ok("SELL", v5))
            cap_ok = True
            if mtf_sell_max is not None:
                ms = r.get("mtf_score")
                if not (ms is None or (isinstance(ms, float) and np.isnan(ms))):
                    cap_ok = float(ms) <= mtf_sell_max
            # giveback bounds OVERRIDE the sell-cap: trail from peak
            # close, or time-stop — the whole point of the bound
            bound = ""
            if trail_pct is not None and px_bg <= peak_px * (1 - trail_pct / 100):
                bound = "trail"
            if max_hold_days is not None and (d - entry_date).days > max_hold_days:
                bound = bound + "+maxhold" if bound else "maxhold"
            sell_ok = (signal_sell and cap_ok) or bool(bound) or flat_now
            if sell_ok:
                parts = (["sig"] if signal_sell and cap_ok else []) + \
                        ([bound] if bound else [])
                if flat_now:
                    parts.append("extflat")
                trigger = "+".join(parts)
                if fill == "next-open":
                    if fillable(r, "xau_open"):
                        pending = ("SELL", d, trigger)
                else:
                    pos = "USD_LEG"
                    sell_xau = r["xau"] * recv
                    sell_date = d
                    conv_deadline = d + pd.Timedelta(days=CONV_DAYS)
                    action = "SELL->USD_LEG"
                    trades.append(dict(date=str(d.date()), side="SELL_GOLD",
                                       xau=r["xau"], thb=round(thb, 4),
                                       xau_thb_bg=round(px_bg, 2),
                                       vol5=round(v5, 2) if v5 is not None else None,
                                       trigger=trigger,
                                       note="convert within 21d"))

        elif pos == "USD_LEG":
            if r["thb_state"] == "above" or d >= conv_deadline:
                if fill == "next-open":
                    if fillable(r, "thb_open"):
                        pending = ("CONVERT", d, "sig")
                else:
                    proceeds_thb = sell_xau * BG_OZ * thb   # USD proceeds -> THB per BG
                    pnl = proceeds_thb - entry_thb
                    trades.append(dict(
                        date=str(d.date()), side="CONVERT",
                        days_held=int((d - sell_date).days),
                        conv_thb=round(thb, 4),
                        proceeds_thb=round(proceeds_thb, 2),
                        entry_thb=round(entry_thb, 2),
                        pnl_thb=round(pnl, 2),
                        pnl_pct=round(pnl / entry_thb * 100, 2)))
                    pos = "FLAT"
                    entry_thb = entry_date = peak_px = None
                    action = "CONVERT->FLAT"

        if pos == "LONG":
            mtm = px_bg - entry_thb
        elif pos == "USD_LEG":
            mtm = sell_xau * BG_OZ * thb - entry_thb
        else:
            mtm = trades[-1]["pnl_thb"] if trades and "pnl_thb" in trades[-1] else 0.0

        row = dict(date=str(d.date()), xau=round(r["xau"], 2),
                   thb=round(thb, 4), xau_thb_bg=round(px_bg, 2),
                   r5_xau=round(r["r5_xau"], 4),
                   thb_gt_med=bool(thb > r["med20"]),
                   thb_state=r["thb_state"],
                   vol5=round(v5, 3) if v5 is not None else "",
                   regime=regime, pos=pos, action=action,
                   mtm_thb=round(float(mtm), 2))
        if "mtf_score" in df.columns:
            for c in ("mtf_w", "mtf_m", "mtf_q", "mtf_y", "mtf_score",
                      "mtf_voters"):
                mv = r.get(c)
                row[c] = ("" if mv is None or (isinstance(mv, float)
                                               and np.isnan(mv))
                          else round(float(mv), 3))
        rows.append(row)

    return pd.DataFrame(rows), trades


def summarize(led, trades):
    pnls = [t["pnl_thb"] for t in trades if t.get("side") == "CONVERT"]
    bh = led["xau_thb_bg"].iloc[-1] / led["xau_thb_bg"].iloc[0] - 1
    return {
        "unit": "1 baht-weight bar (96.5% purity, 0.4729 oz fine)",
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
        "n_trades": len([t for t in trades if t["side"] == "BUY"]),
        "n_roundtrips": len(pnls),
        "total_pnl_thb": round(sum(pnls), 2) if pnls else 0.0,
        "mean_pnl_thb": round(float(np.mean(pnls)), 2) if pnls else None,
        "win_rate": round(sum(1 for p in pnls if p > 0) / len(pnls), 3) if pnls else None,
        "buyhold_xau_thb_bg_ret": round(float(bh * 100), 2),
        "final_pos": led["pos"].iloc[-1],
        "final_mtm_thb": led["mtm_thb"].iloc[-1],
    }


VARIANT_THEORY = {
    "oos": "gold-paper-oos",
    "oos-vol": "gold-paper-oos-vol",
    "oos-sm2t15mh730": "gold-paper-oos-sm2t15mh730",
}


def _record_forecast(led, tag, args):
    """OPS-2434 — freeze the variant's latest daily decision into the
    forecast ledger (once per tag per ledger date; HOLD included).
    Never fatal."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import forecast_ledger as fl
        last = led.iloc[-1]
        act = str(last.get("action") or "")
        pos = str(last.get("pos") or "FLAT")
        if act.startswith("BUY"):
            action, direction = "BUY", "up"
        elif act.startswith("SELL"):
            action, direction = "SELL_GOLD", "down"
        elif act.startswith("CONVERT"):
            action, direction = "CONVERT->FLAT", "flat"
        else:
            action, direction = f"HOLD({pos})", "flat"
        fl.record_prediction(
            theory_id=VARIANT_THEORY.get(tag, f"gold-paper-{tag}"),
            variant_id=tag,
            producer="paper_trade.py",
            asset="XAU_THB_BG",
            action=action,
            direction=direction,
            decision_timeframe="1d",
            horizons=["1d", "3d", "5d", "10d", "21d", "63d"],
            input_snapshot={
                "date": str(last.get("date")),
                "xau": last.get("xau"), "thb": last.get("thb"),
                "xau_thb_bg": last.get("xau_thb_bg"),
                "r5_xau": last.get("r5_xau"),
                "thb_state": last.get("thb_state"),
                "vol5": last.get("vol5") or None,
                "regime": last.get("regime"),
                "pos": pos, "mtm_thb": last.get("mtm_thb"),
            },
            forecast_extra={
                "fill": args.fill,
                "vol_buy_max": args.vol_buy_max,
                "vol_sell_min": args.vol_sell_min,
                "mtf_gate": args.mtf_gate,
                "mtf_sell_max": args.mtf_sell_max,
                "trail_pct": args.trail_pct,
                "max_hold_days": args.max_hold_days,
                "hyst_buf": args.hyst,
                "cost_rt": args.cost_rt,
            },
            dedupe_key=f"pt:{tag}:{last.get('date')}",
        )
    except Exception as e:
        print(f"forecast ledger skip: {e}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", default="2026-11-01")
    ap.add_argument("--tag", default="oos")
    ap.add_argument("--vol-buy-max", type=float, default=None)
    ap.add_argument("--vol-sell-min", type=float, default=None)
    ap.add_argument("--hyst", type=float, default=HYST_BUF,
                    help="THB dead-band vs med20; 0 disables hysteresis")
    ap.add_argument("--to", dest="end", default=None,
                    help="last date included (YYYY-MM-DD); default = data end")
    ap.add_argument("--mtf-log", action="store_true",
                    help="log mtf_* columns to the ledger (no gate)")
    ap.add_argument("--mtf-gate", type=float, default=None,
                    help="FLAT->BUY requires mtf_score >= N (implies --mtf-log)")
    ap.add_argument("--mtf-sell-max", type=float, default=None,
                    help="block SELL_GOLD while mtf_score > N (implies --mtf-log)")
    ap.add_argument("--fill", choices=["close", "next-open"],
                    default="close",
                    help="execution convention: signal-close fill (default) "
                         "or next-session open (PIT; needs xau_usd_ohlc.csv)")
    ap.add_argument("--trail-pct", type=float, default=None,
                    help="exit LONG if px_bg drops this %% below peak close "
                         "(giveback bound; overrides --mtf-sell-max)")
    ap.add_argument("--max-hold-days", type=int, default=None,
                    help="exit LONG after this many calendar days held "
                         "(time stop; overrides --mtf-sell-max)")
    ap.add_argument("--cost-rt", type=float, default=0.0012,
                    help="round-trip cost as a fraction, charged half per "
                         "side (default 0.0012 = measured YLG round-trip; "
                         "0 = frictionless)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    df = load(hyst=a.hyst)
    if a.end:
        df = df[df.index <= pd.Timestamp(a.end)]
    if a.mtf_log or a.mtf_gate is not None or a.mtf_sell_max is not None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import mtf as mtf_mod
        df = df.join(mtf_mod.mtf_features(df))
    if a.fill == "next-open" and df["bg_open"].isna().all():
        sys.exit("ERROR: --fill next-open needs data/xau_usd_ohlc.csv "
                 "(run collect.py first)")
    led, trades = run(df, a.start, a.vol_buy_max, a.vol_sell_min,
                      mtf_gate=a.mtf_gate, mtf_sell_max=a.mtf_sell_max,
                      fill=a.fill, trail_pct=a.trail_pct,
                      max_hold_days=a.max_hold_days, cost_rt=a.cost_rt)
    tag = a.tag
    led.to_csv(OUT / f"ledger_{tag}.csv", index=False)
    with open(OUT / f"trades_{tag}.json", "w") as f:
        json.dump(trades, f, indent=2)
    s = summarize(led, trades)
    s["tag"] = tag
    _record_forecast(led, tag, a)
    s["vol_buy_max"] = a.vol_buy_max
    s["vol_sell_min"] = a.vol_sell_min
    s["hyst_buf"] = a.hyst
    s["cost_rt"] = a.cost_rt
    s["mtf_gate"] = a.mtf_gate
    s["mtf_sell_max"] = a.mtf_sell_max
    s["fill"] = a.fill
    s["trail_pct"] = a.trail_pct
    s["max_hold_days"] = a.max_hold_days
    s["end"] = a.end or str(df.index[-1].date())
    with open(OUT / f"summary_{tag}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
