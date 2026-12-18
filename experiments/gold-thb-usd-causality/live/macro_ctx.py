#!/usr/bin/env python3
"""Macro index snapshot for desk surfaces (BEN-2588).

Reads the lab's date,close CSVs (fetch_global_indexes*.py outputs) and
returns a compact per-series snapshot: last close, 5-bar return, and
for equity indexes the SMA200 trend flag. Shared by set_stock_screen
(wiki page) and forecast_report (TG desk digest) so both surfaces quote
the same numbers.

Run: imported, not executed.
"""
import csv
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

# series key -> (csv file, kind)   kind: "eq" gets sma200 flag,
# "px" shows level+r5 only
SERIES = {
    "SPX":   ("us_spx.csv",  "eq"),
    "VIX":   ("us_vix.csv",  "px"),
    "DXY":   ("dxy.csv",     "px"),
    "US10Y": ("us10y.csv",   "px"),   # stored as yield percent already
    "ASX200": ("asx200.csv", "eq"),
    "AUDUSD": ("audusd.csv", "px"),
}

# display decimals per key (FX needs 4, yields 2, vol/index 1-2)
DECIMALS = {"SPX": 0, "VIX": 1, "DXY": 1, "US10Y": 2,
            "ASX200": 0, "AUDUSD": 4}
PCT_SUFFIX = {"US10Y"}


def _load(path):
    rows = []
    try:
        with open(path) as f:
            for r in csv.reader(f):
                if len(r) >= 2:
                    try:
                        rows.append((r[0], float(r[1])))
                    except ValueError:
                        pass
    except OSError:
        return []
    return rows


def snapshot():
    """-> {key: {px, r5, above?, sma200?}} or {} on missing data."""
    out = {}
    for key, (fname, kind) in SERIES.items():
        rows = _load(DATA / fname)
        if len(rows) < 30:
            continue
        closes = [c for _, c in rows[-220:]]
        px = closes[-1]
        r5 = px / closes[-6] - 1 if len(closes) >= 6 else None
        d = {"px": px, "r5": r5}
        if kind == "eq" and len(closes) >= 200:
            sma = sum(closes[-200:]) / 200
            d["sma200"] = sma
            d["above"] = px > sma
        out[key] = d
    return out


def fmt(key, d):
    """Display string for one series: 'SPX 7,197' / 'AUDUSD 0.6472'."""
    dec = DECIMALS.get(key, 2)
    px = f"{d['px']:,.{dec}f}"
    if key in PCT_SUFFIX:
        px += "%"
    return px


def seg(key, d):
    """One-line segment: 'SPX 7,197 +2.1% >sma200'."""
    s = f"{key} {fmt(key, d)}"
    if d.get("r5") is not None:
        s += f" {d['r5'] * 100:+.1f}%"
    if "above" in d:
        s += ">sma200" if d["above"] else "<sma200"
    return s
