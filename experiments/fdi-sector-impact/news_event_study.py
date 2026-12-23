#!/usr/bin/env python3
"""Market-model event study for GENERAL news events (OPS-2596).

Sibling of event_study.py (which is catalog-locked to FDI/project
announcements). Same CAR engine, same data/ panels, same sector_map —
but reads catalog/news_events_{th,us}.jsonl: everyday events (motor
shows, central-bank moves, macro prints) mapped to sector baskets or
explicit single tickers.

Event schema (JSONL, superset of the FDI fields the CAR engine needs):
  id, date (YYYY-MM-DD; t0 = first bench trading day >= date),
  headline, event_type, source, note,
  direction  expected sign for mapped baskets: bullish|bearish
             (recorded as expected_dir; sign_hit = did CAR agree)
  dir_map    optional {basket: bullish|bearish|neutral} overriding
             direction per basket (e.g. gold leg bearish, FX leg neutral)
  sector_tags  FDI tag -> TAG2BASKET (th) / US_TAG2ETF (us) expansion,
             same as event_study.event_baskets
  baskets      explicit basket names (SMAP keys) OR single tickers
             resolvable in data/us_prices (us) / data/set_stocks (th)
             e.g. GLD, AUDUSD=X

Differences vs event_study.run():
  - no right-edge guard: recent events are the norm; car() already
    yields NaN for windows beyond the data end.
  - single-ticker panels are augmented on demand (GLD, AUDUSD=X, any
    fetched us_prices/set_stocks name).

Outputs:
  data/news_event_study_{th,us}.csv     event x basket x window
  data/news_es_summary_{th,us}.json     per-basket/window stats +
                                        sign_hit rate vs expected_dir
Run: .venv/bin/python news_event_study.py [th|us|all]
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_study as es

ROOT = os.path.dirname(os.path.abspath(__file__))
CATDIR = os.path.join(ROOT, "catalog")
OUT = os.path.join(ROOT, "data")

DIRECTIONS = {"bullish": 1, "bearish": -1, "neutral": 0}


def news_baskets(e, mkt):
    """Explicit baskets + sector_tags expansion (es.event_baskets)."""
    out = []
    for b in e.get("baskets", []):
        if b not in out:
            out.append(b)
    for b in es.event_baskets(e, mkt):
        if b not in out:
            out.append(b)
    return out


def single_panel(mkt, t, cal_dates, loader, pxcol):
    """One-ticker return panel aligned to bench dates (us_prices or
    set_stocks filename convention)."""
    s = loader(t, cal_dates)
    if s is None or len(s.dropna()) <= 100:
        return None
    px = s.copy()
    px.name = t
    return np.log(px / px.shift(1))


def augment_panels(mkt, bench, panels, needed):
    """Add single-ticker panels for basket names not in SMAP panels."""
    cal = bench["date"]
    missing = [b for b in needed if b not in panels]
    if not missing:
        return panels
    if mkt == "th":
        loader, pxcol = es.load_px_th, "close"
    else:
        loader, pxcol = es.load_px_us, "adjclose"
    for t in missing:
        ret = single_panel(mkt, t, cal, loader, pxcol)
        if ret is not None:
            panels[t] = ret
            print(f"  +panel {t} (single ticker)")
        else:
            print(f"  !no data for {t} — event rows for it will miss")
    return panels


def expected_sign(e, basket):
    dm = e.get("dir_map") or {}
    d = dm.get(basket, e.get("direction", "neutral"))
    return DIRECTIONS.get(d, 0)


def run(mkt):
    cat = os.path.join(CATDIR, f"news_events_{mkt}.jsonl")
    events = [json.loads(l) for l in open(cat) if l.strip()]
    bench, panels = es.build_panels(mkt)
    bench = bench.reset_index(drop=True)
    all_baskets = sorted({b for e in events for b in news_baskets(e, mkt)})
    panels = augment_panels(mkt, bench, panels, all_baskets)
    bench_ret = bench["ret"]
    bench_dates = bench["date"].values
    bmap = {d: i for i, d in enumerate(bench_dates)}

    rows, misses = [], []
    for e in events:
        ed = pd.Timestamp(e["date"])
        fut = bench_dates[bench_dates >= np.datetime64(ed)]
        if len(fut) == 0:
            misses.append((e["id"], "beyond-data"))
            continue
        t0i = bmap[fut[0]]
        if t0i < 70:
            misses.append((e["id"], "est-window"))
            continue
        for b in news_baskets(e, mkt):
            if b not in panels:
                misses.append((e["id"], b + ":no-panel"))
                continue
            cars = es.car(panels[b].reset_index(drop=True), bench_ret, t0i)
            if cars is None:
                misses.append((e["id"], b + ":est-fail"))
                continue
            exp = expected_sign(e, b)
            for w, v in cars.items():
                rows.append({
                    "event_id": e["id"], "date": e["date"],
                    "event_type": e.get("event_type"),
                    "headline": e.get("headline"),
                    "basket": b, "window": w, "car": v,
                    "expected_dir": e.get("direction"),
                    "expected_sign": exp,
                    "sign_hit": (int(np.sign(v) == exp)
                                 if exp and not np.isnan(v) else ""),
                    "source": e.get("source"),
                })
    res = pd.DataFrame(rows, columns=[
        "event_id", "date", "event_type", "headline", "basket",
        "window", "car", "expected_dir", "expected_sign", "sign_hit",
        "source"])
    res.to_csv(os.path.join(OUT, f"news_event_study_{mkt}.csv"),
               index=False)

    summ = {"market": mkt.upper(), "n_events": len(events),
            "n_obs": int(len(res)), "n_misses": len(misses),
            "misses": misses[:300], "baskets": {}}
    if res.empty:
        json.dump(summ, open(os.path.join(OUT, f"news_es_summary_{mkt}.json"),
                             "w"), indent=1)
        print(f"[{mkt}] events={len(events)} obs=0 misses={len(misses)}")
        for mid, why in misses[:10]:
            print(f"  miss {mid}: {why}")
        return
    focus_w = ["m5_0", "d0", "p5", "p20", "p63", "m5p20", "m5p63", "m5p126"]
    sub = res[res.window.isin(focus_w)] if len(res) else res
    for b, g in sub.groupby("basket"):
        hits = g[g.sign_hit != ""]
        summ["baskets"][b] = {
            "n_events": int(g.event_id.nunique()),
            "sign_hits": int((hits.sign_hit == 1).sum()),
            "sign_scored": int(len(hits)),
            "windows": {w: {"n": int(len(x)),
                            "mean_car": float(x.car.mean()),
                            "median_car": float(x.car.median()),
                            "t": (float(x.car.mean() /
                                        (x.car.std() / math.sqrt(len(x))))
                                  if len(x) > 2 and x.car.std() else None)}
                        for w, x in g.groupby("window")}}
    json.dump(summ, open(os.path.join(OUT, f"news_es_summary_{mkt}.json"),
                         "w"), indent=1)
    print(f"[{mkt}] events={len(events)} obs={len(res)} "
          f"misses={len(misses)}")
    for b, s in summ["baskets"].items():
        w5 = s["windows"].get("p5", {})
        w20 = s["windows"].get("p20", {})
        print(f"  {b:14s} n={s['n_events']:2d} sign={s['sign_hits']}/"
              f"{s['sign_scored']} p5={w5.get('mean_car', 0)*100:+.2f}% "
              f"p20={w20.get('mean_car', 0)*100:+.2f}%")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    for m in (["th", "us"] if which == "all" else [which]):
        run(m)
