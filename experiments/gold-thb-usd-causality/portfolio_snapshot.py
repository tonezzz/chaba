#!/usr/bin/env python3
"""Daily portfolio advice snapshot — every tracked asset -> one lesson.

Reads the lab data dir (fund NAVs, SET indices, TDEX ETF, FX, gold) and
emits data/portfolio_brief.wikitext with a PORTFOLIO| machine line per
asset plus human-readable sections. Filed as
Education:Portfolio-Morning-Review by the portfolio-morning-advice job
(tony_dell ~07:00, after thai-assets-lab 06:50 + gold-paper-trade
06:45); consumed by scripts/ada/morning-brief.py portfolio_status()
into Tony's TG brief.

V1 RULES — deliberately simple and documented; this is a monitoring
surface, NOT validated alpha (PIT verdict 2026-12-13: no stock-level
factor survives; index/fund trend state is what we report):

  trend state per asset (daily closes/NAV):
    above SMA50 AND above SMA200 -> "uptrend"   -> HOLD / add dips
    below SMA50 AND below SMA200 -> "downtrend" -> AVOID new buys
    otherwise                     -> "mixed"    -> HOLD
  funds use NAV (end-of-day, no intraday); indices/ETF use close.
  gold: pos state from the newest OOS ledger + spot vs GATA floor;
        bias from tech_snapshot.step_advisor() when importable.
  usd_thb: level vs paper_trade REGIME_LO 30.90 / REGIME_HI 34.85.

Stdlib + pandas (run with the lab .venv). Missing files degrade to a
"no data" line — never kill the brief.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"
OUT_WT = DATA / "portfolio_brief.wikitext"
OUT_JSON = DATA / "portfolio_snapshot.json"

REGIME_LO, REGIME_HI = 30.90, 34.85   # paper_trade.py USD/THB bands
GATA_FLOOR_THB = 60750.0             # 96.5% baht-gold buy-back floor
BG_TO_OZ_965 = 0.4729                # baht-gold -> gold-oz purity factor

# (key, file, value-col-or-None, kind) — kind: fund|price|index
ASSETS = [
    ("K-FA",  "k-fixed-a.csv",      "nav",   "fund"),
    ("K-WP",  "k-wpbalanced.csv",  "nav",   "fund"),
    ("K-TR",  "k-treasury.csv",    "nav",   "fund"),
    ("K-FX",  "k-fixedpro.csv",    "nav",   "fund"),
    ("TDX",   "tdex-set50.csv",    "close", "etf"),
    ("SET",   "set.csv",           "close", "index"),
    ("S50",   "set50.csv",         "close", "index"),
    ("MAI",   "mai.csv",           "close", "index"),
]
ASSET_LABEL = {
    "K-FA": "K-FIXED-A", "K-WP": "K-WPBALANCED", "K-TR": "K-TREASURY",
    "K-FX": "K-FIXEDPRO", "TDX": "TDEX SET50 ETF", "SET": "SET index",
    "S50": "SET50 index", "MAI": "MAI index",
}


def load_series(fname, col):
    """-> pd.Series of closes/NAV indexed by date, or None."""
    p = DATA / fname
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p, parse_dates=["date"])
        df = df.set_index("date").sort_index()
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        return s if len(s) else None
    except Exception:
        return None


def trend_state(s):
    """V1 trend label + stats dict from a price/NAV series."""
    if s is None or len(s) < 30:
        return {"state": "nodata", "n": 0 if s is None else len(s)}
    px = float(s.iloc[-1])
    sma50 = float(s.rolling(50).mean().iloc[-1]) if len(s) >= 50 else np.nan
    sma200 = (float(s.rolling(200).mean().iloc[-1])
              if len(s) >= 200 else np.nan)
    r20 = float(s.iloc[-1] / s.iloc[-21] - 1) * 100 if len(s) > 21 else np.nan
    r60 = float(s.iloc[-1] / s.iloc[-61] - 1) * 100 if len(s) > 61 else np.nan
    hi = float(s.iloc[-252:].max()) if len(s) > 30 else float(s.max())
    dd = (px / hi - 1) * 100
    a50 = px > sma50 if sma50 == sma50 else None
    a200 = px > sma200 if sma200 == sma200 else None
    if a50 is None or a200 is None:
        state = "warming"
    elif a50 and a200:
        state = "uptrend"
    elif not a50 and not a200:
        state = "downtrend"
    else:
        state = "mixed"
    return {"state": state, "px": px, "date": str(s.index[-1].date()),
            "sma50": sma50, "sma200": sma200,
            "vs50": (px / sma50 - 1) * 100 if sma50 == sma50 else np.nan,
            "vs200": (px / sma200 - 1) * 100 if sma200 == sma200 else np.nan,
            "r20": r20, "r60": r60, "dd52": dd}


def advice_for(state):
    return {"uptrend": "HOLD (add dips)",
            "downtrend": "AVOID new buys",
            "mixed": "HOLD",
            "warming": "HOLD (short history)",
            "nodata": "no data"}[state["state"]]


def gold_line():
    """Gold YLG line: OOS-ledger pos + step-advisor bias when available."""
    out = {"key": "GOLD", "label": "Gold (YLG)"}
    try:
        sys.path.insert(0, str(ROOT))
        import tech_snapshot as ts
        adv = ts.step_advisor() or {}
        if not adv.get("error"):
            out.update({"bias": adv.get("bias"),
                        "pos_hint": adv.get("bias"),
                        "xau": adv.get("xau"), "thb": adv.get("usd_thb"),
                        "conf": adv.get("confidence")})
    except Exception:
        pass
    # ledger pos state (newest oos ledger wins)
    try:
        led = sorted((Path.home() / "gold-eval" / "paper")
                     .glob("ledger_oos*.csv"))
        if led:
            df = pd.read_csv(led[-1])
            row = df.iloc[-1]
            out["pos"] = str(row.get("pos", "?"))
            out["ledger"] = led[-1].name
            out.setdefault("xau", None)
            if out.get("xau") is None and "xau" in row:
                out["xau"] = float(row["xau"])
            if "thb" in row:
                out["thb"] = float(row["thb"])
    except Exception:
        pass
    # spot vs GATA floor
    try:
        xau = load_series("xau_usd.csv", "close")
        thb = load_series("usd_thb.csv", "close")
        if xau is not None and thb is not None:
            spot_bg = float(xau.iloc[-1]) * BG_TO_OZ_965 * float(thb.iloc[-1])
            out["spot_thb_bg"] = round(spot_bg, 0)
            out["floor_pct"] = round((spot_bg / GATA_FLOOR_THB - 1) * 100, 1)
    except Exception:
        pass
    bias = out.get("bias") or ("LONG" if out.get("pos") == "LONG"
                             else "FLAT" if out.get("pos") else "?")
    out["advice"] = {"ACCUMULATE": "ADD on ladder",
                     "DISTRIBUTE": "TRIM on ladder",
                     "HOLD": "HOLD"}.get(bias, "HOLD")
    out["state"] = "signal"
    return out


def fx_line():
    thb = load_series("usd_thb.csv", "close")
    if thb is None or not len(thb):
        return {"key": "FX", "label": "USD/THB", "state": "nodata"}
    px = float(thb.iloc[-1])
    if px < REGIME_LO:
        zone = "cheap-USD"
    elif px > REGIME_HI:
        zone = "weak-THB"
    else:
        zone = "mid"
    return {"key": "FX", "label": "USD/THB", "state": "signal",
            "px": px, "date": str(thb.index[-1].date()), "zone": zone,
            "advice": {"cheap-USD": "USD cheap vs THB",
                       "weak-THB": "THB weak — import cost up",
                       "mid": "mid-range"}[zone]}


def short_state(st):
    """Compact state word for the PORTFOLIO| line + TG render."""
    m = {"uptrend": "up", "downtrend": "dn", "mixed": "mix",
         "warming": "warm", "nodata": "n/a", "signal": "sig"}
    return m.get(st["state"], st["state"])


def main():
    rows = []
    for key, fname, col, kind in ASSETS:
        st = trend_state(load_series(fname, col))
        st.update({"key": key, "label": ASSET_LABEL[key], "kind": kind,
                   "advice": advice_for(st)})
        rows.append(st)
    gold = gold_line()
    fx = fx_line()

    snap = {"generated": datetime.now().isoformat(timespec="seconds"),
            "assets": [{k: (round(v, 4) if isinstance(v, float) else v)
                        for k, v in r.items()
                        if k not in ("sma50", "sma200")}
                       for r in rows],
            "gold": gold, "fx": fx}
    OUT_JSON.write_text(json.dumps(snap, indent=2, default=str))

    # ---- wikitext ----
    today = datetime.now().strftime("%Y-%m-%d")
    L = [f"=== Portfolio morning advice — {today} ===", "",
         "''V1 trend rules (close vs SMA50/SMA200, 20d/60d ret, 52w "
         "drawdown) — monitoring surface, not validated alpha. "
         "Funds = KAsset NAV (EOD); gold = OOS-ledger signal state; "
         "FX = USD/THB vs 30.90/34.85 bands.''", ""]
    L.append("PORTFOLIO-DATA")
    for r in rows:
        L.append(
            f"PORTFOLIO|{r['key']}|{short_state(r)}|{r['advice']}"
            f"|px={r.get('px', 0):.4g}|vs200={r.get('vs200', 0):+.1f}"
            f"|r20={r.get('r20', 0):+.1f}|dd52={r.get('dd52', 0):+.1f}"
            f"|{r.get('date', '?')}")
    g = gold
    gsig = (f"pos={g.get('pos', '?')}|bias={g.get('bias', '?')}"
            f"|xau={g.get('xau')}|thb={g.get('thb')}"
            f"|spot_bg={g.get('spot_thb_bg')}"
            f"|floor={g.get('floor_pct')}%")
    L.append(f"PORTFOLIO|GOLD|{short_state(g)}|{g['advice']}|{gsig}")
    L.append(f"PORTFOLIO|FX|sig|{fx['advice']}|px={fx.get('px', 0):.2f}"
             f"|zone={fx.get('zone', '?')}|{fx.get('date', '?')}")
    L.append("PORTFOLIO-END")
    L.append("")

    L += ["=== Detail ===", "",
          "{| class=\"wikitable\" style=\"font-size:0.9em\"",
          "! asset !! state !! advice !! px/NAV !! vs SMA200 !! "
          "20d !! 52w dd !! date"]
    for r in rows:
        L.append(
            f"|-\n| {r['label']} || {r['state']} || {r['advice']} || "
            f"{r.get('px', 0):.4g} || {r.get('vs200', 0):+.1f}% || "
            f"{r.get('r20', 0):+.1f}% || {r.get('dd52', 0):+.1f}% || "
            f"{r.get('date', '?')}")
    L.append(f"|-\n| Gold (YLG) || signal || {g['advice']} || "
             f"XAU {g.get('xau', '?')} / THB {g.get('thb', '?')} || "
             f"spot ฿{g.get('spot_thb_bg', '?')}/BG || "
             f"{g.get('floor_pct', '?')}% vs floor || || "
             f"{g.get('date', today)}")
    L.append(f"|-\n| USD/THB || signal || {fx['advice']} || "
             f"{fx.get('px', '?')} || {fx.get('zone', '?')} || || || "
             f"{fx.get('date', '?')}")
    L += ["|}", "",
          "''Auto-generated by experiments/gold-thb-usd-causality/"
          "portfolio_snapshot.py — v1 rules, research surface not "
          "financial advice. Gold detail: [[Education:Gold-Morning-Review]]; "
          "holdings: [[Education:My-Portfolio]].''"]
    OUT_WT.write_text("\n".join(L) + "\n")

    n_up = sum(1 for r in rows if r["state"] == "uptrend")
    print(f"portfolio snapshot {today}: {n_up}/{len(rows)} uptrend | "
          f"gold={g.get('bias', g.get('pos', '?'))} fx={fx.get('zone', '?')} "
          f"-> {OUT_WT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
