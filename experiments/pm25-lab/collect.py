#!/usr/bin/env python3
"""PM2.5 air-quality lab — daily collect (Open-Meteo air-quality API).

Fetches hourly pm2_5/pm10/us_aqi for Bangkok, Chiang Mai, Khon Kaen and
appends to per-city CSVs (append-only, dedupe on timestamp — same
pattern as experiments/gold-thb-usd-causality/collect.py).

No API key required. Free tier, non-commercial OK.
Data: https://air-quality-api.open-meteo.com/v1/air-quality
"""
from __future__ import annotations

import csv
import json
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
API = "https://air-quality-api.open-meteo.com/v1/air-quality"
TZ = "Asia/Bangkok"
PAST_DAYS = 2
FORECAST_DAYS = 3

# slug -> (lat, lon, label)
CITIES = {
    "bkk": (13.7563, 100.5018, "Bangkok"),
    "cnx": (18.7883, 98.9853, "Chiang Mai"),
    "kk":  (16.4322, 102.8236, "Khon Kaen"),
}


def fetch(city: str) -> dict | None:
    lat, lon, _ = CITIES[city]
    url = (f"{API}?latitude={lat}&longitude={lon}"
           f"&hourly=pm2_5,pm10,us_aqi"
           f"&past_days={PAST_DAYS}&forecast_days={FORECAST_DAYS}"
           f"&timezone={TZ.replace('/', '%2F')}")
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "chaba-pm25-lab/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:
            print(f"{city}: fetch attempt {attempt+1} failed: {e}")
            time.sleep(5 * (attempt + 1))
    return None


def merge_csv(path: Path, rows: list[list[str]]) -> int:
    """Append rows not already present (keyed on timestamp col 0)."""
    existing = set()
    if path.exists():
        with path.open() as f:
            for row in csv.reader(f):
                if row:
                    existing.add(row[0])
    new = [r for r in rows if r[0] not in existing]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if not existing and not path.exists():
            pass
        for r in new:
            w.writerow(r)
    return len(new)


def main() -> int:
    total_new = 0
    for city in CITIES:
        d = fetch(city)
        if not d:
            print(f"{city}: no data — skipped")
            continue
        h = d.get("hourly") or {}
        times, pm25, pm10, aqi = (h.get(k) or [] for k in
                                  ("time", "pm2_5", "pm10", "us_aqi"))
        rows = [[t, pm25[i] if i < len(pm25) else "",
                 pm10[i] if i < len(pm10) else "",
                 aqi[i] if i < len(aqi) else ""]
                for i, t in enumerate(times)]
        n = merge_csv(DATA / f"pm25-{city}.csv", rows)
        total_new += n
        print(f"{city}: +{n} rows (total {len(rows)} fetched)")
    print(f"done: {total_new} new rows across {len(CITIES)} cities")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
