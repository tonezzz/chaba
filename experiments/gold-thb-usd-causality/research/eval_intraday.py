#!/usr/bin/env python3
"""Phase B: session-strategy backtest on 1h GC=F bars (~2y).

Point-in-time: signal at session S uses only sessions before it.
Costs: TC round-trip per trade. No parameter fitting — fixed grid.

Strategies:
  session_edge   — unconditional mean return per UTC session
  mom_follow     — trade session S in direction of prior session P
                   when |ret(P)| > thr
  mom_fade       — same, opposite direction
  two_neg_ny     — Asia+London both negative -> short NY (continuation)
  vwap_fade      — fade |close/rolling-24h-VWAP - 1| > dev into VWAP

Run: .venv/bin/python eval_intraday.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
TC = 0.001          # 0.1% round-trip (GC futures ~1-2 ticks + slip)
SESSIONS = [("Asia", 0, 7), ("London", 7, 12), ("NY", 12, 21),
            ("Late", 21, 24)]
ORDER = [n for n, _, _ in SESSIONS]


def sess_name(hour):
    for n, lo, hi in SESSIONS:
        if lo <= hour < hi:
            return n
    return None


def load_sessions():
    df = pd.read_csv(DATA / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df["sess"] = df["ts"].dt.hour.map(sess_name)
    df = df.dropna(subset=["sess"])
    df["date"] = df["ts"].dt.date.astype(str)
    # session return = first open -> last close; needs >=2 bars
    out = []
    for (d, sn), g in df.groupby(["date", "sess"], sort=True):
        if len(g) < 2:
            continue
        out.append({"date": d, "sess": sn,
                    "ret": g["close"].iloc[-1] / g["open"].iloc[0] - 1,
                    "n": len(g)})
    return pd.DataFrame(out)


def backtest_pairs(ss, thr, follow=True):
    """Within-day consecutive session pairs; position in S = dir * sign(ret P)."""
    trades = []
    for d, g in ss.groupby("date"):
        g = g.set_index("sess").reindex(ORDER)
        for a, b in zip(ORDER, ORDER[1:]):
            if pd.isna(g.loc[a, "ret"]) or pd.isna(g.loc[b, "ret"]):
                continue
            r_p = g.loc[a, "ret"]
            if abs(r_p) <= thr:
                continue
            d_ir = 1 if r_p > 0 else -1
            if not follow:
                d_ir = -d_ir
            trades.append({"date": d, "sess": b, "dir": d_ir,
                           "pnl": d_ir * g.loc[b, "ret"] - TC})
    return pd.DataFrame(trades)


def stats(trades, label):
    if trades.empty:
        return {"label": label, "n": 0}
    pnl = trades["pnl"]
    eq = (1 + pnl).cumprod()
    dd = float((eq / eq.cummax() - 1).min())
    return {"label": label, "n": int(len(pnl)),
            "win": round(float((pnl > 0).mean() * 100), 1),
            "avg": round(float(pnl.mean() * 100), 3),
            "total": round(float(eq.iloc[-1] - 1) * 100, 1),
            "maxdd": round(dd * 100, 1)}


def two_neg_ny(ss):
    """Asia & London both < 0 -> short NY next."""
    rows = []
    for d, g in ss.groupby("date"):
        g = g.set_index("sess")
        if all(s in g.index for s in ("Asia", "London", "NY")):
            if g.loc["Asia", "ret"] < 0 and g.loc["London", "ret"] < 0:
                rows.append({"date": d, "pnl": -g.loc["NY", "ret"] - TC})
    return pd.DataFrame(rows)


def vwap_fade():
    """Fade |dev| > 1% from rolling 24h VWAP; exit |dev| < 0.3% or 24h."""
    df = pd.read_csv(DATA / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.dropna(subset=["volume"]).sort_values("ts")
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(24, min_periods=12).sum()
    vv = df["volume"].rolling(24, min_periods=12).sum()
    df["vwap"] = pv / vv
    df["dev"] = df["close"] / df["vwap"] - 1
    trades, pos, entry_dev = [], 0, 0.0
    for i, r in df.iterrows():
        if np.isnan(r["dev"]):
            continue
        if pos == 0 and abs(r["dev"]) > 0.01:
            pos = -1 if r["dev"] > 0 else 1
            entry_dev = r["dev"]
            entry_i = i
        elif pos != 0:
            if (pos == -1 and r["dev"] <= 0.003) or \
               (pos == 1 and r["dev"] >= -0.003) or \
               i - entry_i >= 24:
                trades.append({"date": str(r["ts"].date()),
                               "pnl": pos * (r["close"] /
                               df.loc[entry_i, "close"] - 1) - TC})
                pos = 0
    if pos != 0:
        last = df.iloc[-1]
        trades.append({"date": str(last["ts"].date()),
                       "pnl": pos * (last["close"] /
                       df.loc[entry_i, "close"] - 1) - TC})
    return pd.DataFrame(trades)


def main():
    ss = load_sessions()
    print(f"sessions loaded: {len(ss)} over "
          f"{ss['date'].min()}..{ss['date'].max()}")

    out = {"meta": {"bars_1h": int(len(ss)),
                    "span": [ss["date"].min(), ss["date"].max()],
                    "tc": TC}}

    # unconditional session edge
    edge = ss.groupby("sess")["ret"].agg(["mean", "count"])
    edge["win"] = ss.groupby("sess")["ret"].apply(lambda x: (x > 0).mean())
    out["session_edge"] = {k: {"avg_pct": round(v["mean"] * 100, 3),
                               "win_pct": round(v["win"] * 100, 1),
                               "n": int(v["count"])}
                           for k, v in edge.iterrows()}

    # momentum follow/fade across thresholds
    for thr in (0.003, 0.005, 0.01):
        for follow, name in ((True, "mom_follow"), (False, "mom_fade")):
            t = backtest_pairs(ss, thr, follow)
            key = f"{name}_thr{thr}"
            out[key] = stats(t, key)

    out["two_neg_ny_short"] = stats(two_neg_ny(ss), "two_neg_ny_short")
    out["vwap_fade"] = stats(vwap_fade(), "vwap_fade")

    # buy-hold benchmark over same span
    df = pd.read_csv(DATA / "gc_f_1h.csv")
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df = df.sort_values("ts")
    span_ret = df["close"].iloc[-1] / df["close"].iloc[0] - 1
    out["buy_hold"] = {"total_pct": round(span_ret * 100, 1)}

    (DATA / "session_eval.json").write_text(json.dumps(out, indent=2))

    print("\n== session edge (unconditional) ==")
    for k, v in out["session_edge"].items():
        print(f"  {k:<7} avg {v['avg_pct']:+.3f}%  win {v['win_pct']}%  n={v['n']}")
    print("\n== strategies ==")
    for k, v in out.items():
        if isinstance(v, dict) and "n" in v and v["n"]:
            print(f"  {k:<22} n={v['n']:>4} win={v['win']}% "
                  f"avg={v['avg']}% total={v['total']}% maxdd={v['maxdd']}%")
    print(f"\nbuy-hold over span: {out['buy_hold']['total_pct']}%")
    print("wrote data/session_eval.json")


if __name__ == "__main__":
    main()
