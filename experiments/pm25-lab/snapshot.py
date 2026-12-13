#!/usr/bin/env python3
"""PM2.5 lab — snapshot: compute bands/trend, write brief lesson wikitext.

Reads data/pm25-<city>.csv (collect.py output), computes per-city:
  - latest US AQI + band + PM2.5
  - today's peak AQI + hour
  - 24h avg vs prior-24h avg -> trend arrow
Writes data/brief_lesson.wikitext with a human-readable section plus an
AIRDATA|... machine line that scripts/ada/morning-brief.py parses.
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "brief_lesson.wikitext"
TZ_NAME = "Asia/Bangkok"

CITIES = {
    "bkk": "Bangkok",
    "cnx": "Chiang Mai",
    "kk":  "Khon Kaen",
}
ORDER = ["bkk", "cnx", "kk"]

BANDS = [(0, 50, "Good"), (51, 100, "Moderate"), (101, 150, "USG"),
         (151, 200, "Unhealthy"), (201, 300, "VeryUnhealthy"),
         (300, 10**9, "Hazardous")]
SHORT = {"Good": "Good", "Moderate": "Mod", "USG": "USG",
         "Unhealthy": "Unhealthy", "VeryUnhealthy": "V.Unhealthy",
         "Hazardous": "Hazardous"}


def band(aqi: float) -> str:
    for lo, hi, name in BANDS:
        if lo <= aqi <= hi:
            return name
    return "?"


def load(city: str) -> list[dict]:
    p = DATA / f"pm25-{city}.csv"
    if not p.exists():
        return []
    rows = []
    with p.open() as f:
        for r in csv.reader(f):
            if len(r) < 4 or not r[0]:
                continue
            try:
                rows.append({"t": r[0], "pm25": float(r[1] or "nan"),
                             "pm10": float(r[2] or "nan"),
                             "aqi": float(r[3] or "nan")})
            except ValueError:
                continue
    rows.sort(key=lambda r: r["t"])
    return rows


def fnum(x: float) -> str:
    return f"{x:.0f}" if x == int(x) else f"{x:.1f}"


def main() -> int:
    now = datetime.now().astimezone()
    today = now.date().isoformat()
    stats = {}
    for city in ORDER:
        rows = [r for r in load(city) if r["aqi"] == r["aqi"]]
        if not rows:
            stats[city] = None
            continue
        latest = rows[-1]
        # today's rows (local dates embedded in ISO timestamps)
        today_rows = [r for r in rows if r["t"][:10] == today]
        peak = max(today_rows, key=lambda r: r["aqi"]) if today_rows else latest
        # 24h windows ending at latest timestamp
        t_latest = datetime.fromisoformat(latest["t"])
        w1 = [r["aqi"] for r in rows
              if t_latest - timedelta(hours=48) <= datetime.fromisoformat(r["t"])
              <= t_latest - timedelta(hours=24)]
        w2 = [r["aqi"] for r in rows
              if t_latest - timedelta(hours=24) <= datetime.fromisoformat(r["t"])
              <= t_latest]
        avg1 = sum(w1) / len(w1) if w1 else latest["aqi"]
        avg2 = sum(w2) / len(w2) if w2 else latest["aqi"]
        delta = avg2 - avg1
        trend = "up" if delta > 5 else ("down" if delta < -5 else "flat")
        stats[city] = {
            "aqi": latest["aqi"], "band": band(latest["aqi"]),
            "pm25": latest["pm25"], "peak": peak["aqi"],
            "peak_h": peak["t"][11:16], "trend": trend,
            "avg24": avg2, "prev24": avg1,
        }

    live = {c: s for c, s in stats.items() if s}
    if not live:
        print("no data — lesson not written")
        return 1
    worst = max(live, key=lambda c: live[c]["aqi"])
    w = live[worst]

    lines = [
        "= Air Quality Morning Review =",
        f"Snapshot {today} (Asia/Bangkok) — US AQI, Open-Meteo.",
        "",
        f"'''Headline: {CITIES[worst]} worst at US AQI {fnum(w['aqi'])} "
        f"({w['band']})''' — PM2.5 {fnum(w['pm25'])} µg/m³.",
        "",
    ]
    for c in ORDER:
        s = stats.get(c)
        if not s:
            lines.append(f"* {CITIES[c]}: no data")
            continue
        arrow = {"up": "▲", "down": "▼", "flat": "→"}[s["trend"]]
        lines.append(
            f"* {CITIES[c]}: US AQI {fnum(s['aqi'])} ({SHORT[s['band']]}) "
            f"· PM2.5 {fnum(s['pm25'])} · peak today {fnum(s['peak'])} "
            f"@{s['peak_h']} · 24h {arrow} ({fnum(s['avg24'])} vs "
            f"{fnum(s['prev24'])})")
    lines += [
        "",
        "Bands: US AQI 0-50 Good · 51-100 Moderate · 101-150 USG · "
        "151-200 Unhealthy · 201-300 VeryUnhealthy · 300+ Hazardous.",
        "Source: air-quality-api.open-meteo.com (model-derived, "
        "not ground monitors).",
        "",
        "AIRDATA|" + "|".join(
            f"{c}={fnum(stats[c]['aqi'])}/{SHORT[stats[c]['band']]}/"
            f"{stats[c]['trend']}" for c in ORDER if stats.get(c))
        + f"|worst={worst}",
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT} — worst={worst} aqi={w['aqi']:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
