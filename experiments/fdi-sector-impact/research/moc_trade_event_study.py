#!/usr/bin/env python3
"""CAR event study: MOC monthly trade releases -> Thai stocks + USD/THB.

Card lab-macro-release-events (OPS-2596 increment 5). Tony ask:
"Thailand export increase significantly in many areas — evaluate how
this event historically affected stocks; how efficiently can we
collect government reports, catalog it, add to trade project?"

Events: catalog/macro_events_th.jsonl (research/macro_release_events.py)
— official MOC press-release dates 2022-01..2026-10 (~54 monthly
releases; pre-2022 only exists as annual bulk republications).

CAR engine: event_study.car() unchanged — market model vs SET index,
estimation [-60,-11], min 30 obs, all 8 WINDOWS.

Panels (equal-weight daily log returns, close-to-close, siamchart
archive harvest — dividends not adjusted, disclosed):
  electronics  DELTA HANA KCE COM7
  autos        TOYOTA80 HONDA19 SAT TOA
               (NVDRs listed 2024-06/09 -> pre-2024H2 those members
               are absent; basket still trades on SAT/TOA. Disclosed.)
  food         CPALL CPF OSP MINT TCC CPN GLOBAL MTC HMPRO
  petrochem    IRPC IVL PTT PTTEP PTTGC TOP BCP
  bench        SET index (market model benchmark AND reported basket)
  fx           USDTHB (USD per THB basket proxy = THB per USD rate;
               strong exports -> THB appreciation hypothesis predicts
               NEGATIVE USDTHB CAR)

Event sets compared (the "does surprise predict" test):
  all          every release
  surprise+    surprise.sign == +1   (export y/y beat trailing trend)
  surprise-    surprise.sign == -1
  strong_exp   flag strong_export (y/y > +5%)
  top_decile   flag top_decile
  bottom_dec      flag bottom_decile
  breadth_high flag breadth_high
  breadth_low  flag breadth_low

Outputs (data/, gitignored):
  moc_trade_event_study.csv     event x panel x window CARs
  moc_trade_es_summary.json     per-set/panel/window stats + sign tests
Run: python3 research/moc_trade_event_study.py
"""
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
sys.path.insert(0, EXP)
import event_study as es  # noqa: E402

CAT = os.path.join(EXP, "catalog", "macro_events_th.jsonl")
OUT = os.path.join(EXP, "data")

PANELS = {
    "electronics": ["DELTA", "HANA", "KCE", "COM7"],
    "autos": ["TOYOTA80", "HONDA19", "SAT", "TOA"],
    "food": ["CPALL", "CPF", "OSP", "MINT", "TCC", "CPN", "GLOBAL",
             "MTC", "HMPRO"],
    "petrochem": ["IRPC", "IVL", "PTT", "PTTEP", "PTTGC", "TOP", "BCP"],
    "SET": ["SET"],
    "SET50": ["SET50"],
    "USDTHB": ["USDTHB"],
}

EVENT_SETS = {
    "all": lambda e: True,
    "surprise+": lambda e: e["surprise"]["sign"] == 1,
    "surprise-": lambda e: e["surprise"]["sign"] == -1,
    "strong_exp": lambda e: "strong_export" in e["flags"],
    "top_decile": lambda e: "top_decile" in e["flags"],
    "bottom_decile": lambda e: "bottom_decile" in e["flags"],
    "breadth_high": lambda e: "breadth_high" in e["flags"],
    "breadth_low": lambda e: "breadth_low" in e["flags"],
}


def build_panel(tickers, cal):
    pxs = {}
    for t in tickers:
        s = es.load_px_th(t, cal)
        if s is not None and len(s.dropna()) > 100:
            s = s.copy()
            s.name = t
            pxs[t] = s
    if not pxs:
        return None, []
    P = pd.DataFrame(pxs)
    R = np.log(P / P.shift(1))
    min_mem = max(1, int(math.ceil(len(pxs) / 2)))
    n_ok = R.notna().sum(axis=1)
    return R.mean(axis=1, skipna=True).where(n_ok >= min_mem), \
        sorted(pxs)


def t0_index(bench_dates, datestr):
    ed = np.datetime64(pd.Timestamp(datestr))
    fut = bench_dates[bench_dates >= ed]
    if len(fut) == 0:
        return None
    return int(np.where(bench_dates == fut[0])[0][0])


def main():
    events = [json.loads(l) for l in open(CAT) if l.strip()]
    bench = es.load_bench_th().reset_index(drop=True)
    cal = bench["date"]
    bench_ret = bench["ret"]
    bench_dates = bench["date"].values

    panels, members = {}, {}
    for name, ts in PANELS.items():
        p, mem = build_panel(ts, cal)
        if p is None:
            print(f"!! panel {name}: no data")
            continue
        panels[name] = p.reset_index(drop=True)
        members[name] = mem
        print(f"panel {name:11s} members={mem}")

    rows = []
    for setname, pred in EVENT_SETS.items():
        evs = [e for e in events if pred(e)]
        for e in evs:
            t0i = t0_index(bench_dates, e["date"])
            if t0i is None or t0i < 70:
                continue
            for pname, pret in panels.items():
                cars = es.car(pret, bench_ret.reset_index(drop=True), t0i)
                if cars is None:
                    continue
                for w, v in cars.items():
                    if v is None or (isinstance(v, float)
                                     and np.isnan(v)):
                        continue
                    rows.append({
                        "event_set": setname, "event_id": e["id"],
                        "data_month": e["data_month"], "date": e["date"],
                        "panel": pname, "window": w, "car": v,
                        "surprise_pp": e["surprise"]["exports_yoy_pp"],
                        "exports_yoy": e["actual"]["exports_yoy_pct"],
                        "breadth": e["actual"]["breadth_pos_country"],
                        "flags": "|".join(e["flags"])})

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "moc_trade_event_study.csv"),
              index=False)

    summ = {"n_events": len(events), "panels": members, "sets": {}}
    focus = ["m5_0", "d0", "p5", "p20", "p63", "m5p20", "m5p63", "m5p126"]
    for (s, p), g in df[df.window.isin(focus)].groupby(
            ["event_set", "panel"]):
        entry = summ["sets"].setdefault(s, {}).setdefault(p, {})
        for w, x in g.groupby("window"):
            entry[w] = {
                "n": int(len(x)),
                "mean_car": float(x.car.mean()),
                "median_car": float(x.car.median()),
                "t": (float(x.car.mean() / (x.car.std() /
                                            math.sqrt(len(x))))
                      if len(x) > 2 and x.car.std() else None)}
    json.dump(summ, open(os.path.join(OUT, "moc_trade_es_summary.json"),
                         "w"), indent=1)

    # console digest: p20/p63 mean CAR per set x panel
    print(f"\nobs={len(df)}")
    for s in EVENT_SETS:
        for p in PANELS:
            e20 = summ["sets"].get(s, {}).get(p, {}).get("p20")
            e63 = summ["sets"].get(s, {}).get(p, {}).get("p63")
            if not e20:
                continue
            t20 = f"{e20['t']:+.2f}" if e20["t"] is not None else "  -  "
            t63 = f"{e63['t']:+.2f}" if e63 and e63["t"] is not None \
                else "  -  "
            print(f"{s:13s} {p:11s} n={e20['n']:2d} "
                  f"p20={e20['mean_car']*100:+6.2f}% (t={t20}) "
                  f"p63={(e63['mean_car']*100 if e63 else float('nan')):+6.2f}% "
                  f"(t={t63})")
        print()


if __name__ == "__main__":
    main()
