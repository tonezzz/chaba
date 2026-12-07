#!/usr/bin/env python3
"""Intraday analysis for the gold lab — inserts == Intraday == section
into data/brief_lesson.wikitext (idempotent: replaces existing section).

Reads data/gc_f_5m.csv + data/gc_f_1h.csv (collect_intraday.py).
Deterministic, stdlib-only. Session buckets are UTC:
  Asia 00-07 · London 07-12 · NY 12-21 · Late 21-24
"""
import csv
import math
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
WIKI = DATA / "brief_lesson.wikitext"

SESSIONS = [("Asia", 0, 7), ("London", 7, 12), ("NY", 12, 21), ("Late", 21, 24)]


def load(fname):
    p = DATA / fname
    if not p.exists():
        return []
    rows = []
    with p.open() as f:
        for r in csv.DictReader(f):
            try:
                rows.append({"ts": int(r["ts"]), "o": float(r["open"]),
                             "h": float(r["high"]), "l": float(r["low"]),
                             "c": float(r["close"])})
            except (ValueError, KeyError):
                continue
    rows.sort(key=lambda r: r["ts"])
    return rows


def pct(a, b):
    return (b / a - 1) * 100 if a else 0.0


def session_pnl(rows, days_back_ts):
    """Sum of bar log returns grouped by UTC session, last N days."""
    agg = {n: 0.0 for n, _, _ in SESSIONS}
    prev_c = None
    for r in rows:
        if r["ts"] < days_back_ts:
            prev_c = r["c"]
            continue
        if prev_c is not None and r["c"] and prev_c:
            hr = datetime.fromtimestamp(r["ts"], timezone.utc).hour
            ret = math.log(r["c"] / prev_c)
            for name, lo, hi in SESSIONS:
                if lo <= hr < hi:
                    agg[name] += ret
                    break
        prev_c = r["c"]
    return {k: (math.exp(v) - 1) * 100 for k, v in agg.items()}


def realized_vol(rows, window_s):
    """Stdev of bar log returns over window -> per-day % vol."""
    rets = []
    prev = None
    for r in rows:
        if r["ts"] < window_s[0]:
            prev = r["c"]
            continue
        if prev and r["c"]:
            rets.append(math.log(r["c"] / prev))
        prev = r["c"]
    if len(rets) < 30:
        return None
    mean = sum(rets) / len(rets)
    var = sum((x - mean) ** 2 for x in rets) / (len(rets) - 1)
    # bars per day ~ 276 for 5m (23h session); scale to daily
    bars_per_day = 276
    return math.sqrt(var) * math.sqrt(bars_per_day) * 100


def streak_down(rows):
    n = 0
    for r in reversed(rows):
        if r["c"] < r["o"]:
            n += 1
        else:
            break
    return n


def f1(x):
    return f"{x:+.1f}%" if x is not None else "?"


def f0(x):
    return f"{x:,.0f}"


def main() -> int:
    m5 = load("gc_f_5m.csv")
    h1 = load("gc_f_1h.csv")
    if len(m5) < 100 or len(h1) < 100:
        print("intraday: not enough data — section skipped")
        return 0

    now_ts = m5[-1]["ts"]
    px = m5[-1]["c"]

    def close_at_or_before(ts):
        c = None
        for r in m5:
            if r["ts"] <= ts:
                c = r["c"]
            else:
                break
        return c

    def close_at_or_after(ts):
        for r in m5:
            if r["ts"] >= ts:
                return r["c"]
        return None

    r24 = pct(close_at_or_before(now_ts - 86400) or px, px)
    r5d = pct(close_at_or_before(now_ts - 5 * 86400) or px, px)

    # 20d high/low from 1h bars
    w20 = [r for r in h1 if r["ts"] >= now_ts - 20 * 86400]
    hi20 = max(r["h"] for r in w20) if w20 else px
    lo20 = min(r["l"] for r in w20) if w20 else px
    dd20 = pct(hi20, px)

    # session P&L over last 5d of 5m bars
    sess = session_pnl(m5, now_ts - 5 * 86400)
    sess_str = " · ".join(f"{k} {f1(v)}" for k, v in sess.items())

    # realized vol: last 20d vs prior 20d
    vol_now = realized_vol(m5, (now_ts - 20 * 86400, now_ts))
    vol_prev = realized_vol(m5, (now_ts - 40 * 86400, now_ts - 20 * 86400))
    vol_str = (f"{vol_now:.1f}%/day" if vol_now else "?")
    if vol_now and vol_prev:
        vol_str += f" (prior 20d {vol_prev:.1f}%)"

    streak = streak_down(h1[-200:])
    streak_str = f"{streak} consecutive down 1h bars" if streak >= 3 else "none"

    lines = [
        "",
        "== Intraday (GC=F futures, UTC) ==",
        "",
        f"* Now '''${f0(px)}''' — 24h {f1(r24)} · 5d {f1(r5d)} · "
        f"20d range ${f0(lo20)}–${f0(hi20)} (now {f1(dd20)} vs high)",
        f"* 5d P&L by session: {sess_str}",
        f"* Realized vol (5m): {vol_str}",
        f"* Momentum: {streak_str}",
        "",
        "Sessions UTC: Asia 00-07 · London 07-12 · NY 12-21 · Late 21-24. "
        "Futures ~23h/day, Sun-Fri.",
        "",
        "INTRADAY|" +
        f"px={f0(px)}|r24={r24:.1f}|r5d={r5d:.1f}|dd20={dd20:.1f}|"
        f"hi20={f0(hi20)}|lo20={f0(lo20)}|"
        f"sess={'/'.join(f'{k}:{v:.1f}' for k, v in sess.items())}|"
        f"vol={(f'{vol_now:.1f}' if vol_now else '?')}|streak={streak}",
        "",
    ]
    block = "\n".join(lines)

    if not WIKI.exists():
        print("intraday: brief_lesson.wikitext missing — run tech_snapshot first")
        return 1
    txt = WIKI.read_text()
    # idempotent: strip previous Intraday section (from '== Intraday' to
    # the line before the auto-generated footer or next '==')
    txt = re.sub(r"\n== Intraday \(GC=F futures.*?(?=\n== |\n''Auto-generated)",
                 "", txt, flags=re.S)
    # insert before the auto-generated footer paragraph
    footer = "''Auto-generated by"
    idx = txt.find(footer)
    if idx == -1:
        txt = txt.rstrip() + "\n" + block
    else:
        txt = txt[:idx].rstrip() + "\n" + block + txt[idx:]
    WIKI.write_text(txt)
    print(f"intraday: px=${f0(px)} r24={f1(r24)} r5d={f1(r5d)} "
          f"dd20={f1(dd20)} vol={vol_str} streak={streak}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
