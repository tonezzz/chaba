#!/usr/bin/env python3
"""Step-ladder advisor backtest — 'buy/sell gold in steps each day'.

Question: does splitting each day's buy/sell decision into 2-3 price
rungs (or time slices) beat a single fill at the reference price,
after YLG Gold Wallet spread costs?

Advisor v1 (deterministic, point-in-time, invented params — Tony can veto):
  Trade date D = UTC date. Decision inputs = daily bars strictly before D
  (no lookahead). Ref price = last gc_f_1h close before D 00:00 UTC
  (~US close / Tony's Thai-morning check). Rungs live only for D's bars,
  expire EOD. Long-only spot (YLG has no shorts). Inventory cap.

  Bias (same gates as OPS-2055 paper strategy):
    ACCUMULATE : r5_xau <= 0 AND usd_thb <= 20d median AND thb <= 34.85
                 -> buy rungs at ref*{1.000, 0.996, 0.992}
    DISTRIBUTE : r5_xau > +3% AND usd_thb > 20d median AND 30.90<=thb<=34.85
                 -> sell rungs at ref*{1.004, 1.008, 1.012}
    else HOLD (no offers).

Variants (same signals — isolates the stepping effect):
  single  — one fill at ref
  ladder  — 3 price rungs
  twap    — 3 equal slices at 02/10/18 UTC bar closes
  grid    — control: BOTH sides every day, no signal (cost-bleed demo)
  ladder_trend — ladder + ACCUMULATE only when xau > SMA200 (bear-regime
                 knife-catch guard; invented param, flagged)

Costs: half-spread per fill; RT in {0.15%, 0.5%, 1.0%} — YLG quoted
spread measured ~0.12% RT (2026-12-09, docs/kb/gold-trading-ylg.md);
0.15% = measured+margin, 0.5%/1.0% kept as stress bounds. Fill at rung
price always (conservative: ignores gap-through improvement; a limit
would fill at open if it gapped past).

Run:  .venv/bin/python eval_steps.py --data data --start 2025-01-01
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

CLIP_BG = 5.0            # Tony's observed clip size (BG per clip)
INV_CAP_BG = 75.0        # ~his real ~66 BG position + headroom
BUY_OFFSETS = [0.0, -0.004, -0.008]
BUY_W = [0.4, 0.3, 0.3]          # fractions of CLIP_BG per rung
SELL_OFFSETS = [0.004, 0.008, 0.012]
SELL_W = [1 / 3, 1 / 3, 1 / 3]   # fractions of start-of-day holdings
TWAP_HOURS = [2, 10, 18]         # UTC slice hours
SPIKE = 0.03
REGIME_HI, REGIME_LO = 34.85, 30.90
MED_N = 20
COSTS_RT = [0.0015, 0.005, 0.010]
GRID_BUY = [0.997, 0.994, 0.991]
GRID_SELL = [1.003, 1.006, 1.009]
BG_OZ = 0.4729           # 1 BG (96.5%) in troy oz — for USD/BG display
HYST_BUF = 0.03          # THB dead-band vs med20 — kills median-hover flapping


def thb_hyst_state(thb: pd.Series, med: pd.Series,
                   buf: float = HYST_BUF) -> pd.Series:
    """Sticky above/below vs rolling median (hysteresis dead band ±buf).
    'above' once thb>med+buf, 'below' once thb<med-buf, holds inside the
    band, None until first decisive exit. Point-in-time/sequential."""
    state, out = None, []
    for t, m in zip(thb.values, med.values):
        if pd.isna(m):
            out.append(state)
            continue
        if t > m + buf:
            state = "above"
        elif t < m - buf:
            state = "below"
        out.append(state)
    return pd.Series(out, index=thb.index)


def load_daily(data: Path) -> pd.DataFrame:
    xau = pd.read_csv(data / "xau_usd.csv",
                      parse_dates=["date"]).set_index("date")["close"]
    thb = pd.read_csv(data / "usd_thb.csv",
                      parse_dates=["date"]).set_index("date")["close"]
    df = pd.DataFrame({"xau": xau, "thb": thb}).dropna().sort_index()
    df["r5_xau"] = df["xau"] / df["xau"].shift(5) - 1
    df["med20"] = df["thb"].rolling(MED_N).median()
    df["sma200"] = df["xau"].rolling(200).mean()
    df["thb_state"] = thb_hyst_state(df["thb"], df["med20"])
    return df.dropna(subset=["r5_xau", "med20"])


def load_1h(data: Path) -> pd.DataFrame:
    df = pd.read_csv(data / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df["date"] = df["ts"].dt.date
    df["hour"] = df["ts"].dt.hour
    return df.sort_values("ts").reset_index(drop=True)


def bias(row, trend_gate: bool = False) -> str:
    thb = row["thb"]
    acc = (row["r5_xau"] <= 0 and row["thb_state"] == "below"
           and thb <= REGIME_HI)
    if trend_gate and pd.notna(row.get("sma200")):
        acc = acc and row["xau"] > row["sma200"]
    if acc:
        return "ACCUMULATE"
    if (row["r5_xau"] > SPIKE and row["thb_state"] == "above"
            and REGIME_LO <= thb <= REGIME_HI):
        return "DISTRIBUTE"
    return "HOLD"


def price_offers(variant: str, b: str, ref: float, bg: float) -> list[dict]:
    """Price-rung offers for the day: {side, qty, limit, tag}."""
    off = []
    if variant == "grid":
        room = max(0.0, INV_CAP_BG - bg)
        for i, o in enumerate(GRID_BUY):
            q = min(CLIP_BG, room) / 3
            if q > 1e-9:
                off.append({"side": "BUY", "qty": q, "limit": ref * o,
                            "tag": f"gb{i}"})
        sq = min(bg, CLIP_BG) / 3
        for i, o in enumerate(GRID_SELL):
            if sq > 1e-9:
                off.append({"side": "SELL", "qty": sq, "limit": ref * o,
                            "tag": f"gs{i}"})
        return off
    if b == "ACCUMULATE":
        if variant == "single":
            offs, wts = [0.0], [1.0]
        elif variant == "ladder":
            offs, wts = BUY_OFFSETS, BUY_W
        else:
            return off
        room = max(0.0, INV_CAP_BG - bg)
        for o, w in zip(offs, wts):
            q = min(CLIP_BG * w, room)
            if q > 1e-9:
                off.append({"side": "BUY", "qty": q,
                            "limit": ref * (1 + o), "tag": f"b{o:+.3f}"})
    elif b == "DISTRIBUTE" and bg > 0:
        if variant == "single":
            offs, wts = [0.0], [1.0]
        elif variant == "ladder":
            offs, wts = SELL_OFFSETS, SELL_W
        else:
            return off
        for o, w in zip(offs, wts):
            q = bg * w
            if q > 1e-9:
                off.append({"side": "SELL", "qty": q,
                            "limit": ref * (1 + o), "tag": f"s{o:+.3f}"})
    return off


def twap_slices(b: str, bg: float) -> list[dict]:
    """TWAP offers: {side, qty, hour, tag} — fill at that hour's close."""
    if b == "ACCUMULATE":
        side, qty = "BUY", min(CLIP_BG, max(0.0, INV_CAP_BG - bg))
    elif b == "DISTRIBUTE":
        side, qty = "SELL", bg
    else:
        return []
    if qty <= 1e-9:
        return []
    return [{"side": side, "qty": qty / 3, "hour": hh, "tag": f"t{hh}"}
            for hh in TWAP_HOURS]


def simulate(variant: str, bars: pd.DataFrame, daily: pd.DataFrame,
             rt: float, start: str) -> dict:
    h = rt / 2
    by_date = {d: g for d, g in bars.groupby("date")}
    ts_np = bars["ts"].dt.tz_localize(None).values
    close_np = bars["close"].values

    bg = cost = realized = 0.0
    trades = []
    eq_rows = []
    rung = {}          # tag -> [offers, fills]
    last_bias = last_ref = None
    last_row = None

    for d in sorted(by_date):
        d_ts = pd.Timestamp(d)
        if d_ts < pd.Timestamp(start):
            continue
        prior = daily.loc[daily.index < d_ts]
        if prior.empty:
            continue
        row = prior.iloc[-1]
        b = bias(row, trend_gate=variant == "ladder_trend")
        i = int(np.searchsorted(ts_np, d_ts.to_datetime64())) - 1
        if i < 0:
            continue
        ref_xau = float(close_np[i])
        ref = ref_xau * BG_OZ          # USD per baht-weight bar (YLG quote)
        g = by_date[d]
        bg0 = bg

        def fill(side, qty, px_net, tag):
            nonlocal bg, cost, realized
            if side == "BUY":
                new_bg = bg + qty
                cost = ((cost * bg + px_net * qty) / new_bg
                        if new_bg > 0 else 0.0)
                bg = new_bg
            else:
                realized += qty * (px_net - cost)
                bg = max(0.0, bg - qty)
                if bg < 1e-9:
                    bg, cost = 0.0, 0.0
            trades.append({"date": str(d), "side": side, "qty": round(qty, 4),
                           "px": round(px_net, 2), "tag": tag,
                           "bg_after": round(bg, 4)})
            st = rung.setdefault(tag, [0, 0])
            st[1] += 1

        eff = "ladder" if variant == "ladder_trend" else variant
        if eff == "twap":
            for o in twap_slices(b, bg):
                rung.setdefault(o["tag"], [0, 0])[0] += 1
                hit = g[g["hour"] == o["hour"]]
                if hit.empty:
                    continue
                px = float(hit["close"].iloc[-1]) * BG_OZ
                net = px * (1 + h) if o["side"] == "BUY" else px * (1 - h)
                fill(o["side"], o["qty"], net, o["tag"])
        else:
            offers = price_offers(eff, b, ref, bg)
            for o in offers:
                rung.setdefault(o["tag"], [0, 0])[0] += 1
            active = [dict(o) for o in offers]
            for _, bar in g.iterrows():
                for o in active:
                    if o.get("done"):
                        continue
                    # bar prices are XAU USD/oz; limits are USD/BG — convert
                    if o["side"] == "BUY" and bar["low"] * BG_OZ <= o["limit"]:
                        fill("BUY", o["qty"], o["limit"] * (1 + h), o["tag"])
                        o["done"] = True
                    elif o["side"] == "SELL" and bar["high"] * BG_OZ >= o["limit"]:
                        fill("SELL", o["qty"], o["limit"] * (1 - h), o["tag"])
                        o["done"] = True

        mark = float(g["close"].iloc[-1]) * BG_OZ
        unreal = bg * (mark - cost) if bg > 0 else 0.0
        eq_rows.append({"date": str(d), "bias": b, "ref": round(ref, 2),
                        "ref_xau": round(ref_xau, 2),
                        "xau": round(row["xau"], 2), "thb": round(row["thb"], 4),
                        "bg": round(bg, 3), "mark": round(mark, 2),
                        "pnl_usd": round(realized + unreal, 2),
                        "fills": sum(1 for t in trades if t["date"] == str(d))})
        last_bias, last_ref, last_ref_xau, last_row, last_d = \
            b, ref, ref_xau, row, d

    eq = pd.DataFrame(eq_rows)
    if eq.empty:
        return {"variant": variant, "rt": rt, "error": "no data"}
    pnl = eq["pnl_usd"]
    peak = pnl.cummax()
    maxdd = float((pnl - peak).min())
    mid = len(eq) // 2
    h1 = float(pnl.iloc[mid]) if mid > 0 else 0.0
    h2 = float(pnl.iloc[-1] - (pnl.iloc[mid] if mid > 0 else 0.0))
    buys = [t for t in trades if t["side"] == "BUY"]
    sells = [t for t in trades if t["side"] == "SELL"]
    # avg fill vs ref for buys (negative = improvement)
    ref_map = {r["date"]: r["ref"] for _, r in eq.iterrows()}
    imp = [ (t["px"] / ref_map[t["date"]] - 1) * 1e4
            for t in buys if t["date"] in ref_map ]
    sell_imp = [ (t["px"] / ref_map[t["date"]] - 1) * 1e4
                 for t in sells if t["date"] in ref_map ]
    out = {
        "variant": variant, "rt": rt,
        "window": [eq["date"].iloc[0], eq["date"].iloc[-1]],
        "days": int(len(eq)),
        "bias_days": eq["bias"].value_counts().to_dict(),
        "n_buy_fills": len(buys), "n_sell_fills": len(sells),
        "bg_bought": round(sum(t["qty"] for t in buys), 2),
        "bg_sold": round(sum(t["qty"] for t in sells), 2),
        "total_pnl_usd": round(float(pnl.iloc[-1]), 2),
        "h1_pnl": round(h1, 2), "h2_pnl": round(h2, 2),
        "maxdd_usd": round(maxdd, 2),
        "final_bg": round(float(eq["bg"].iloc[-1]), 3),
        "buy_fill_vs_ref_bps": round(float(np.mean(imp)), 1) if imp else None,
        "sell_fill_vs_ref_bps": round(float(np.mean(sell_imp)), 1) if sell_imp else None,
        "rung_fill_rate": {k: f"{v[1]}/{v[0]}" for k, v in sorted(rung.items())},
    }
    return {"summary": out, "equity": eq.to_dict("records"),
            "trades": trades, "last": {
                "date": str(last_d),
                "bias": last_bias, "ref_xau": round(last_ref_xau, 2),
                "ref_bg": round(last_ref, 2),
                "xau": round(float(last_row["xau"]), 2),
                "thb": round(float(last_row["thb"]), 4),
                "bg": round(bg, 3)}}


def suggestion_card(res: dict) -> str:
    """Render what the advisor would say 'this morning' (ladder variant)."""
    last = res["last"]
    ref_bg = last["ref_xau"] * BG_OZ
    lines = [
        f"# Gold step-advisor — last replayed day {last['date']}",
        "",
        f"**Bias: {last['bias']}** — XAU ${last['xau']:,.2f} | "
        f"USD/THB {last['thb']:.2f} | ref ${last['ref_xau']:,.2f} "
        f"(~${ref_bg:,.0f}/BG)",
        f"Sim position: {last['bg']:.1f} BG",
        "",
    ]
    if last["bias"] == "ACCUMULATE":
        lines.append("**Suggestion: BUY ladder — 5 BG clip, 3 rungs**")
        for w, o in zip(BUY_W, BUY_OFFSETS):
            px = last["ref_xau"] * (1 + o)
            lines.append(f"- {CLIP_BG*w:.1f} BG @ ${px:,.2f} XAU "
                         f"(~${px*BG_OZ:,.0f}/BG, {o*100:+.1f}%)")
    elif last["bias"] == "DISTRIBUTE" and last["bg"] > 0:
        lines.append(f"**Suggestion: SELL ladder — thirds of {last['bg']:.0f} BG**")
        for w, o in zip(SELL_W, SELL_OFFSETS):
            px = last["ref_xau"] * (1 + o)
            lines.append(f"- {last['bg']*w:.1f} BG @ ${px:,.2f} XAU "
                         f"(~${px*BG_OZ:,.0f}/BG, {o*100:+.1f}%)")
    else:
        lines.append("**Suggestion: HOLD** — no ladder armed.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--start", default="2025-01-01")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    data = Path(a.data)
    daily = load_daily(data)
    bars = load_1h(data)
    print(f"daily rows {len(daily)} ({daily.index[0].date()}.."
          f"{daily.index[-1].date()}); 1h bars {len(bars)} "
          f"({bars['date'].min()}..{bars['date'].max()})")

    results = {}
    eq_out = {}
    for variant in ("single", "ladder", "twap", "grid", "ladder_trend"):
        for rt in COSTS_RT:
            res = simulate(variant, bars, daily, rt, a.start)
            key = f"{variant}_rt{rt}"
            results[key] = res["summary"]
            eq_out[key] = {"equity": res["equity"], "trades": res["trades"]}
            if variant == "ladder" and rt == 0.005:
                card = suggestion_card(res)
                (data / "step_suggestion_latest.md").write_text(card + "\n")

    # buy-hold benchmark: CLIP_BG at first ref, hold to end
    first = bars[bars["date"] >= pd.Timestamp(a.start).date()]["close"].iloc[0]
    last = bars["close"].iloc[-1]
    bh = {"total_pnl_usd": round(CLIP_BG * (last - first) * BG_OZ, 2),
          "note": f"{CLIP_BG} BG-equiv bought at first close, held "
                  f"(USD/BG = XAU*{BG_OZ})"}

    out = {"meta": {"clip_bg": CLIP_BG, "inv_cap_bg": INV_CAP_BG,
                    "buy_offsets": BUY_OFFSETS, "sell_offsets": SELL_OFFSETS,
                    "twap_hours_utc": TWAP_HOURS, "costs_rt": COSTS_RT,
                    "bias_rules": "ACCUMULATE r5<=0&thb<=med20&thb<=34.85; "
                                  "DISTRIBUTE r5>3%&thb>med20&30.90<=thb<=34.85",
                    "generated": str(pd.Timestamp.now())},
           "buy_hold": bh, "results": results}
    outdir = Path(a.out) if a.out else data
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "step_eval.json").write_text(json.dumps(out, indent=2))
    (outdir / "step_trades.json").write_text(json.dumps(eq_out, indent=2))

    print(f"\nbuy-hold benchmark: {bh['total_pnl_usd']} USD "
          f"({CLIP_BG} BG-equiv, {bars['date'].min()}..{bars['date'].max()})")
    print(f"\n{'variant':<14}{'RT':>7}{'pnl$':>10}{'h1':>9}{'h2':>9}"
          f"{'maxdd':>9}{'fills':>13}{'imp_bps':>9}")
    for k, s in results.items():
        v, rt = k.rsplit("_rt", 1)
        fills = f"{s['n_buy_fills']}b/{s['n_sell_fills']}s"
        imp = s["buy_fill_vs_ref_bps"]
        print(f"{v:<14}{float(rt)*100:>6.1f}%{s['total_pnl_usd']:>10.0f}"
              f"{s['h1_pnl']:>9.0f}{s['h2_pnl']:>9.0f}{s['maxdd_usd']:>9.0f}"
              f"{fills:>13}{(imp if imp is not None else 0):>9.1f}")
    print(f"\nwrote {outdir}/step_eval.json + step_trades.json "
          f"+ step_suggestion_latest.md")


if __name__ == "__main__":
    main()
