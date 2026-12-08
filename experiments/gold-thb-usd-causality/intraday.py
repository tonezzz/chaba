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
                             "c": float(r["close"]),
                             "v": float(r.get("volume") or 0)})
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


def session_volume(rows, cutoff):
    """Volume share % by UTC session since cutoff."""
    agg = {n: 0.0 for n, _, _ in SESSIONS}
    for r in rows:
        if r["ts"] < cutoff or not r.get("v"):
            continue
        hr = datetime.fromtimestamp(r["ts"], timezone.utc).hour
        for name, lo, hi in SESSIONS:
            if lo <= hr < hi:
                agg[name] += r["v"]
                break
    tot = sum(agg.values())
    return {k: v / tot * 100 for k, v in agg.items()} if tot else {}


def down_vol_share(rows, cutoff):
    """% of volume transacted on down-close bars since cutoff."""
    up = down = 0.0
    for r in rows:
        if r["ts"] < cutoff or not r.get("v"):
            continue
        if r["c"] < r["o"]:
            down += r["v"]
        else:
            up += r["v"]
    return down / (up + down) * 100 if up + down else None


def vol_anomaly(rows, now_ts):
    """Last-24h volume / mean of prior 20 daily volumes."""
    v24 = sum(r.get("v", 0) for r in rows
              if now_ts - 86400 <= r["ts"] <= now_ts)
    daily = []
    for d in range(1, 21):
        lo, hi = now_ts - (d + 1) * 86400, now_ts - d * 86400
        daily.append(sum(r.get("v", 0) for r in rows
                         if lo <= r["ts"] < hi))
    # baseline = full sessions only (weekends/partials run ~5-30k vs
    # 120-200k contracts) so the ratio means 'vs a real trading day'
    daily = [x for x in daily if x > 50000]
    return v24 / (sum(daily) / len(daily)) if daily and v24 else None


def today_sessions(rows, day_start_ts, now_ts):
    """Session returns for the current (partial) UTC day —
    first-open -> last-close per session bucket."""
    out = {}
    for name, lo, hi in SESSIONS:
        seg = [r for r in rows
               if day_start_ts + lo * 3600 <= r["ts"]
               < min(day_start_ts + hi * 3600, now_ts)]
        if len(seg) >= 2:
            out[name] = seg[-1]["c"] / seg[0]["o"] - 1
    return out


def day_vol_ratio(rows, day_start_ts, now_ts):
    """Today's volume / median of prior 20 UTC-day volumes."""
    today_v = sum(r.get("v", 0) for r in rows
                  if day_start_ts <= r["ts"] <= now_ts)
    daily = []
    for d in range(1, 21):
        lo, hi = day_start_ts - (d + 1) * 86400, day_start_ts - d * 86400
        daily.append(sum(r.get("v", 0) for r in rows
                         if lo <= r["ts"] < hi))
    daily = [x for x in daily if x > 50000]
    if not daily or not today_v:
        return None
    return today_v / (sum(daily) / len(daily))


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


def rolling_vwap(rows, window_s):
    """VWAP over trailing window using typical price (h+l+c)/3."""
    pv = v = 0.0
    for r in rows:
        if r["ts"] < window_s[0] or not r.get("v"):
            continue
        tp = (r["h"] + r["l"] + r["c"]) / 3
        pv += tp * r["v"]
        v += r["v"]
    return pv / v if v else None


def volume_profile(rows, lookback_s, bin_width=10.0):
    """Price-bin volume histogram -> POC + 70% value area.

    Bars contribute their full volume to the bin containing their
    typical price (standard approximation for OHLCV bar data).
    Returns dict(poc, vah, val, total) or None.
    """
    hist = {}
    for r in rows:
        if r["ts"] < lookback_s[0] or not r.get("v"):
            continue
        tp = (r["h"] + r["l"] + r["c"]) / 3
        b = int(tp // bin_width) * bin_width
        hist[b] = hist.get(b, 0.0) + r["v"]
    if not hist:
        return None
    total = sum(hist.values())
    poc = max(hist, key=hist.get)
    need = total * 0.70
    lo = hi = poc
    acc = hist[poc]
    keys = sorted(hist)
    while acc < need and (lo > keys[0] or hi < keys[-1]):
        lo_vol = hist.get(lo - bin_width, 0.0) if lo - bin_width >= keys[0] else -1
        hi_vol = hist.get(hi + bin_width, 0.0) if hi + bin_width <= keys[-1] else -1
        if hi_vol >= lo_vol:
            hi += bin_width
            acc += max(hi_vol, 0.0)
        else:
            lo -= bin_width
            acc += max(lo_vol, 0.0)
    return {"poc": poc + bin_width / 2, "vah": hi + bin_width,
            "val": lo, "total": total}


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

    # volume structure (5m bars carry contracts; spot has none)
    sess_vol = session_volume(m5, now_ts - 5 * 86400)
    dvol = down_vol_share(m5, now_ts - 5 * 86400)
    v24x = vol_anomaly(m5, now_ts)
    # VWAP (24h) + volume profile (10d, $10 bins)
    vw = rolling_vwap(m5, (now_ts - 86400, now_ts))
    vp = volume_profile(m5, (now_ts - 10 * 86400, now_ts))
    vwap_s = f"{vw:.0f}" if vw else "?"
    poc_s = f"{vp['poc']:.0f}" if vp else "?"
    vah_s = f"{vp['vah']:.0f}" if vp else "?"
    val_s = f"{vp['val']:.0f}" if vp else "?"

    # OPS-2057: intraday-aware bounce early-warning — descriptive
    # only, never changes the deterministic daily bias label.
    # Fires only inside the fragile HOLD-bounce state (call_bias
    # def: r5d > +2% while r20d < -3%) when today's Asia AND London
    # sessions are both negative and price sits below prior close.
    day_start = now_ts - (now_ts % 86400)
    prior_close = close_at_or_before(day_start - 1)
    r20d = pct(close_at_or_before(now_ts - 20 * 86400) or px, px)
    bounce_state = r5d > 2 and r20d < -3
    today_sess = today_sessions(m5, day_start, now_ts)
    day_vr = day_vol_ratio(m5, day_start, now_ts)
    warn = None
    if bounce_state:
        asia, lon = today_sess.get("Asia"), today_sess.get("London")
        if (asia is not None and lon is not None
                and asia < 0 and lon < 0
                and prior_close and px < prior_close):
            heavy = (f", vol {day_vr:.1f}x avg" if day_vr else "")
            warn = ("bounce-stress — Asia+London negative, "
                    f"price below prior close{heavy}")
    warn_line = (f"* Bias watch: {warn} — early warning only; "
                 "daily bias label unchanged") if warn else None

    vol_line = None
    if sess_vol:
        order = [n for n, _, _ in SESSIONS]
        vol_line = " · ".join(
            f"{n} {sess_vol.get(n, 0):.0f}%" for n in order)
        if dvol is not None:
            vol_line += f" · down-bar share {dvol:.0f}%"
        if v24x is not None:
            vol_line += f" · last-24h vol {v24x:.1f}x avg"

    lines = [
        "",
        "== Intraday (GC=F futures, UTC) ==",
        "",
        f"* Now '''${f0(px)}''' — 24h {f1(r24)} · 5d {f1(r5d)} · "
        f"20d range ${f0(lo20)}–${f0(hi20)} (now {f1(dd20)} vs high)",
        f"* 5d P&L by session: {sess_str}",
        f"* Realized vol (5m): {vol_str}",
        f"* Momentum: {streak_str}",
        *((f"* Volume (5d): {vol_line}",) if vol_line else ()),
        *([(
            f"* VWAP/value: ${f0(px)} vs 24h VWAP ${f0(vw)} "
            f"({pct(vw, px):+.1f}%) · POC ${poc_s} · value "
            f"area ${val_s}–${vah_s} (10d)"
        )] if vw and vp else []),
        *((warn_line,) if warn_line else ()),
        "",
        "Sessions UTC: Asia 00-07 · London 07-12 · NY 12-21 · Late 21-24. "
        "Futures ~23h/day, Sun-Fri.",
        "",
        "INTRADAY|" +
        f"px={f0(px)}|r24={r24:.1f}|r5d={r5d:.1f}|dd20={dd20:.1f}|"
        f"hi20={f0(hi20)}|lo20={f0(lo20)}|"
        f"sess={'/'.join(f'{k}:{v:.1f}' for k, v in sess.items())}|"
        f"vol={(f'{vol_now:.1f}' if vol_now else '?')}|streak={streak}|"
        f"dvol={(f'{dvol:.0f}' if dvol is not None else '?')}|"
        f"v24={(f'{v24x:.1f}' if v24x is not None else '?')}|"
        f"vwap={vwap_s}|poc={poc_s}|vah={vah_s}|val={val_s}|"
        f"warn={(warn.split(' ')[0] if warn else 'none')}",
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
