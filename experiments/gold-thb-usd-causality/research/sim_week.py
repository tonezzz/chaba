#!/usr/bin/env python3
"""7-day intraday trade simulation on gc_f_5m.csv — what our rules
WOULD have done, bar by bar. Simulation only, not advice.

Rules (from eval_intraday/eval_structure findings):
  two_neg_ny : Asia<0 & London<0 -> SHORT NY session (only +EV cell)
  vwap_mom   : |close/24h-VWAP-1| > 2% -> enter WITH deviation,
               exit on |dev|<0.5% or 24h timeout (momentum, not fade)
  sess_mom   : |session ret| > 0.5% -> next session same direction
Costs: 0.1% round-trip per trade.
"""
import csv
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
TC = 0.001
SESS = [("Asia", 0, 7), ("London", 7, 12), ("NY", 12, 21), ("Late", 21, 24)]


def load():
    rows = []
    with open(DATA / "gc_f_5m.csv") as f:
        for r in csv.DictReader(f):
            rows.append({"ts": int(r["ts"]), "o": float(r["open"]),
                         "h": float(r["high"]), "l": float(r["low"]),
                         "c": float(r["close"]), "v": float(r["volume"] or 0)})
    rows.sort(key=lambda r: r["ts"])
    return rows


def hr(ts):
    return datetime.fromtimestamp(ts, timezone.utc).hour


def sess_of(ts):
    h = hr(ts)
    for n, lo, hi in SESS:
        if lo <= h < hi:
            return n
    return None


def session_returns(rows):
    """date -> {sess: ret} using first-open -> last-close per session."""
    days = {}
    for r in rows:
        d = datetime.fromtimestamp(r["ts"], timezone.utc).date().isoformat()
        s = sess_of(r["ts"])
        if not s:
            continue
        days.setdefault(d, {}).setdefault(s, []).append(r)
    out = {}
    for d, ss in days.items():
        out[d] = {}
        for s, bars in ss.items():
            if len(bars) >= 2:
                out[d][s] = bars[-1]["c"] / bars[0]["o"] - 1
    return out


def sim_two_neg_ny(rows, sret):
    trades = []
    for d in sorted(sret):
        g = sret[d]
        if "Asia" in g and "London" in g and "NY" in g:
            if g["Asia"] < 0 and g["London"] < 0:
                # short NY: enter at NY start, exit at NY end
                ny_bars = [r for r in rows
                           if datetime.fromtimestamp(r["ts"], timezone.utc)
                           .date().isoformat() == d and sess_of(r["ts"]) == "NY"]
                if len(ny_bars) >= 2:
                    e, x = ny_bars[0]["o"], ny_bars[-1]["c"]
                    pnl = -(x / e - 1) - TC
                    trades.append({"rule": "two_neg_ny", "date": d,
                                   "side": "short", "pnl": pnl,
                                   "ret%": round(-(x / e - 1) * 100, 2)})
    return trades


def sim_vwap_mom(rows):
    trades = []
    pos = None  # {dir, entry_px, entry_ts, dev}
    for i, r in enumerate(rows):
        # rolling 24h VWAP
        win = [b for b in rows[max(0, i - 288):i + 1] if b["v"] > 0]
        if len(win) < 50:
            continue
        pv = sum((b["h"] + b["l"] + b["c"]) / 3 * b["v"] for b in win)
        vv = sum(b["v"] for b in win)
        if not vv:
            continue
        vwap = pv / vv
        dev = r["c"] / vwap - 1
        if pos is None:
            if abs(dev) > 0.02:
                pos = {"dir": 1 if dev > 0 else -1, "entry": r["c"],
                       "ts": r["ts"], "dev": dev}
        else:
            held = r["ts"] - pos["ts"]
            if (pos["dir"] == 1 and dev <= 0.005) or \
               (pos["dir"] == -1 and dev >= -0.005) or held > 86400:
                pnl = pos["dir"] * (r["c"] / pos["entry"] - 1) - TC
                trades.append({"rule": "vwap_mom", "date": datetime
                               .fromtimestamp(r["ts"], timezone.utc)
                               .date().isoformat(),
                               "side": "long" if pos["dir"] > 0 else "short",
                               "pnl": pnl,
                               "ret%": round(pos["dir"] *
                                             (r["c"] / pos["entry"] - 1)
                                             * 100, 2),
                               "entry_dev%": round(pos["dev"] * 100, 2)})
                pos = None
    if pos is not None:
        pnl = pos["dir"] * (rows[-1]["c"] / pos["entry"] - 1) - TC
        trades.append({"rule": "vwap_mom", "date": "open",
                       "side": "long" if pos["dir"] > 0 else "short",
                       "pnl": pnl, "ret%": round(pos["dir"] *
                                     (rows[-1]["c"] / pos["entry"] - 1)
                                     * 100, 2),
                       "entry_dev%": round(pos["dev"] * 100, 2)})
    return trades


def sim_sess_mom(rows, sret):
    trades = []
    order = ["Asia", "London", "NY", "Late"]
    for d in sorted(sret):
        g = sret[d]
        for a, b in zip(order, order[1:]):
            if a in g and b in g and abs(g[a]) > 0.005:
                ny_bars = [r for r in rows
                           if datetime.fromtimestamp(r["ts"], timezone.utc)
                           .date().isoformat() == d and sess_of(r["ts"]) == b]
                if len(ny_bars) >= 2:
                    e, x = ny_bars[0]["o"], ny_bars[-1]["c"]
                    d_ir = 1 if g[a] > 0 else -1
                    pnl = d_ir * (x / e - 1) - TC
                    trades.append({"rule": "sess_mom", "date": d,
                                   "side": "long" if d_ir > 0 else "short",
                                   "sess": b, "pnl": pnl,
                                   "ret%": round(d_ir * (x / e - 1)
                                                 * 100, 2)})
    return trades


def main():
    rows = load()
    last7 = sorted({datetime.fromtimestamp(r["ts"], timezone.utc)
                    .date().isoformat() for r in rows})[-7:]
    rows7 = [r for r in rows
             if datetime.fromtimestamp(r["ts"], timezone.utc)
             .date().isoformat() in last7]
    sret = {d: v for d, v in session_returns(rows).items() if d in last7}

    print(f"=== 7-day simulation {last7[0]} .. {last7[-1]} "
          f"({len(rows7)} 5m bars) ===\n")
    print("session returns (%):")
    for d in last7:
        g = sret.get(d, {})
        print("  " + d + "  " + "  ".join(
            f"{s} {g[s]*100:+.2f}" for s in ("Asia", "London", "NY", "Late")
            if s in g))

    all_trades = []
    for name, fn in (("two_neg_ny", lambda: sim_two_neg_ny(rows7, sret)),
                     ("vwap_mom", lambda: sim_vwap_mom(rows7)),
                     ("sess_mom", lambda: sim_sess_mom(rows7, sret))):
        trades = fn()
        all_trades += trades
        tot = sum(t["pnl"] for t in trades)
        wins = sum(1 for t in trades if t["pnl"] > 0)
        print(f"\n--- {name}: {len(trades)} trades, "
              f"{wins} wins, net {tot*100:+.2f}% ---")
        for t in trades:
            print(f"  {t['date']} {t['side']:>5} {t.get('sess',''):>6} "
                  f"ret {t['ret%']:+.2f}%  pnl {t['pnl']*100:+.2f}%")

    # buy-hold benchmark on same window
    if len(rows7) > 1:
        bh = rows7[-1]["c"] / rows7[0]["o"] - 1
        print(f"\nbuy-hold same window: {bh*100:+.2f}%")


if __name__ == "__main__":
    main()
