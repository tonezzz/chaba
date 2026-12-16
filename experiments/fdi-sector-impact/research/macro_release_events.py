#!/usr/bin/env python3
"""MOC monthly trade release -> macro_events_th.jsonl (OPS-2596 incr.5).

Reads data/moc_trade_monthly.csv (fetch_moc_trade.py) +
data/moc_trade_releases.csv and emits catalog/macro_events_th.jsonl —
one row per MONTHLY press release (range/annual consolidated rows in
the publication table are excluded upstream).

Event date = official publication date (tradereport documentpublish
table; press conference ~10:30 Bangkok, so the release day IS the
reaction day). t0 convention matches the rest of the lab: first
benchmark trading day >= date.

Surprise definitions (no economist consensus feed exists for Thai
trade prints — proxies are disclosed, not hidden):
  consensus_exports_yoy = trailing mean of the prior 12 monthly
      exports_yoy_pct values (min 6 obs; expanding early on)
  surprise_pp          = actual exports_yoy_pct - consensus
  surprise_sign        = sign(surprise_pp)  (+1 beat / -1 miss)

Flags (a release can carry several):
  strong_export   exports_yoy_pct > +5%
  top_decile      exports_yoy_pct >= sample 90th percentile
  bottom_decile   exports_yoy_pct <= sample 10th percentile
  breadth_high    breadth_pos_country >= sample 75th percentile
                  (share of ~271 partners with export y/y > 0)
  breadth_low     breadth_pos_country <= sample 25th percentile

Schema (superset of news_events_th fields the CAR engines need, plus
macro fields the news schema lacks):
  id, market, date, data_month, event_class, kind, approx,
  headline, source, note,
  actual{exports_usd, exports_thb, imports_usd, exports_yoy_pct,
         breadth_pos_country, breadth_pos_chapter},
  consensus{exports_yoy_trail12},
  surprise{exports_yoy_pp, sign},
  flags[], baskets[]

Baskets (export-exposed map per card spec):
  electronics -> DELTA/HANA/KCE/COM7      autos -> TOYOTA80/HONDA19/SAT/TOA
  food        -> operations+suppliers SMAP baskets
  petrochem   -> utilities SMAP basket (PTT complex) + IRPC/IVL
  fx          -> USDTHB (single ticker, THB-per-USD; strong exports ->
                 THB appreciation hypothesis = negative USDTHB CAR)

Run: python3 research/macro_release_events.py
"""
import csv
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
DATA = os.path.join(EXP, "data")
CATDIR = os.path.join(EXP, "catalog")

MONTHLY_CSV = os.path.join(DATA, "moc_trade_monthly.csv")
RELEASES_CSV = os.path.join(DATA, "moc_trade_releases.csv")
OUT_JSONL = os.path.join(CATDIR, "macro_events_th.jsonl")

# export-exposed basket groups (names resolved by the study script;
# SMAP names = sector_map.yml baskets, TICK: = raw ticker lists)
EVENT_BASKETS = ["electronics", "autos", "operations", "suppliers",
                 "utilities", "SET50", "USDTHB"]


def load_monthly():
    df = pd.read_csv(MONTHLY_CSV, dtype={"date": str})
    for c in ("exports_yoy_pct", "imports_yoy_pct", "breadth_pos_country",
              "breadth_pos_chapter"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("exports_usd", "exports_thb", "imports_usd", "imports_thb",
              "balance_usd"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    # zero/empty months (e.g. future placeholders) are not observations
    df = df[df["exports_usd"].fillna(0) > 0].reset_index(drop=True)
    return df


def consensus_trail(yoy):
    """Trailing mean of prior up-to-12 monthly y/y (min 6 obs)."""
    out = []
    vals = yoy.values
    for i in range(len(vals)):
        hist = vals[max(0, i - 12):i]
        hist = hist[~np.isnan(hist)]
        out.append(float(hist.mean()) if len(hist) >= 6 else np.nan)
    return np.array(out)


def main():
    df = load_monthly()
    rel = {}
    if os.path.exists(RELEASES_CSV):
        for r in csv.DictReader(open(RELEASES_CSV)):
            rel[r["data_month"]] = r

    df["consensus_yoy"] = consensus_trail(df["exports_yoy_pct"])
    df["surprise_pp"] = df["exports_yoy_pct"] - df["consensus_yoy"]

    p90 = df["exports_yoy_pct"].quantile(0.90)
    p10 = df["exports_yoy_pct"].quantile(0.10)
    b75 = df["breadth_pos_country"].quantile(0.75)
    b25 = df["breadth_pos_country"].quantile(0.25)

    events = []
    for _, r in df.iterrows():
        pub = rel.get(r["date"], {})
        pub_date = pub.get("pub_date") or ""
        if not pub_date:
            continue  # no official release date -> not an event
        flags = []
        yoy = r["exports_yoy_pct"]
        if pd.notna(yoy):
            if yoy > 5:
                flags.append("strong_export")
            if yoy >= p90:
                flags.append("top_decile")
            if yoy <= p10:
                flags.append("bottom_decile")
        bc = r["breadth_pos_country"]
        if pd.notna(bc):
            if bc >= b75:
                flags.append("breadth_high")
            if bc <= b25:
                flags.append("breadth_low")
        sp = r["surprise_pp"]
        events.append({
            "id": f"th-moc-trade-{r['date'].replace('-', '')}",
            "market": "TH",
            "date": pub_date,
            "data_month": r["date"],
            "event_class": "moc_trade_monthly",
            "kind": "scheduled",
            "approx": False,
            "headline": (f"MOC trade data {r['date']}: exports "
                         f"${r['exports_usd']/1e9:.1f}bn "
                         f"({yoy:+.1f}% y/y)" if pd.notna(yoy) else
                         f"MOC trade data {r['date']}"),
            "direction": "neutral",
            "source": "https://tradereport.moc.go.th/en/documentpublish",
            "note": ("Official monthly press-release date; values are "
                     "customs-based totals summed over ~271 partners "
                     "(tradereport API). Consensus = trailing-12m mean "
                     "y/y proxy (no economist feed)."),
            "actual": {
                "exports_usd": round(float(r["exports_usd"]), 0),
                "exports_thb": round(float(r["exports_thb"]), 0),
                "imports_usd": round(float(r["imports_usd"]), 0),
                "exports_yoy_pct": (round(float(yoy), 2)
                                    if pd.notna(yoy) else None),
                "breadth_pos_country": (round(float(bc), 4)
                                        if pd.notna(bc) else None),
                "breadth_pos_chapter": (
                    round(float(r["breadth_pos_chapter"]), 4)
                    if pd.notna(r["breadth_pos_chapter"]) else None),
            },
            "consensus": {
                "exports_yoy_trail12": (round(float(r["consensus_yoy"]), 2)
                                        if pd.notna(r["consensus_yoy"])
                                        else None),
            },
            "surprise": {
                "exports_yoy_pp": (round(float(sp), 2)
                                   if pd.notna(sp) else None),
                "sign": (1 if pd.notna(sp) and sp > 0
                         else -1 if pd.notna(sp) and sp < 0 else 0),
            },
            "flags": flags,
            "baskets": EVENT_BASKETS,
        })

    os.makedirs(CATDIR, exist_ok=True)
    with open(OUT_JSONL, "w") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    n_flag = sum(1 for e in events if e["flags"])
    print(f"months={len(df)} events={len(events)} flagged={n_flag} "
          f"p90={p90:.1f} p10={p10:.1f} b75={b75:.2f} b25={b25:.2f}")
    print(f"wrote {OUT_JSONL}")


if __name__ == "__main__":
    main()
