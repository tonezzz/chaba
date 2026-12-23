#!/usr/bin/env python3
"""Secondary benchmark for microstructure_factor_study: equal-weight
mean daily return across the live eligible universe (gross, no cost)
— the 'average all-listed stock' reference alongside SET50 BH.

Reads the same data dirs as microstructure_factor_study.py and writes
<data>/microstructure_study/ew_bench_<universe>.csv + prints stats.
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(ROOT)
FDI_DATA = os.path.join(EXP, "data")
GOLD_DATA = os.path.join(EXP, "..", "gold-thb-usd-causality", "data")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import microstructure_factor_study as m  # noqa: E402

START = "2001-10-01"


def main():
    outdir = os.path.join(FDI_DATA, "microstructure_study")
    os.makedirs(outdir, exist_ok=True)
    bench = pd.read_csv(os.path.join(GOLD_DATA, "set50.csv"),
                        parse_dates=["date"]).set_index("date")[
        "close"].astype(float).sort_index()
    bench = bench[bench.index >= pd.Timestamp(START)
                  - pd.DateOffset(years=3)]
    cal = bench.index

    for uname, udir in [("pit", os.path.join(GOLD_DATA,
                                             "set_pit_stocks_tr")),
                        ("fdi", os.path.join(FDI_DATA, "set_stocks"))]:
        panels, native, first, last = m.load_universe(udir, bench)
        tickers = list(panels["trp"].columns)
        TRPV = panels["trp"].to_numpy(dtype=float)
        # daily TR returns from scrubbed tr series (already scrubbed
        # inside load_stock_csv -> tr is the scrubbed series)
        R = np.full(TRPV.shape, np.nan)
        R[1:] = TRPV[1:] / TRPV[:-1] - 1.0
        R[np.abs(R) > 0.35] = 0.0
        elig = m.make_eligible(first, last, cal)
        tidx = {t: i for i, t in enumerate(tickers)}
        elig_idx = {str(d.date()): np.array(
            [tidx[t] for t in elig(d) if t in tidx], dtype=int)
            for d in cal[cal >= pd.Timestamp(START)]}
        rows = []
        eq = 1.0
        beq = bench / bench.iloc[0]
        for i, d in enumerate(cal):
            if d < pd.Timestamp(START):
                continue
            idx = elig_idx[str(d.date())]
            r = float(np.nanmean(R[i, idx])) if len(idx) else 0.0
            if not np.isfinite(r):
                r = 0.0
            eq *= 1 + r
            rows.append({"date": d, "eq_ew": eq,
                         "bench_eq": float(beq.loc[d])})
        led = pd.DataFrame(rows)
        led.to_csv(os.path.join(outdir, f"ew_bench_{uname}.csv"),
                   index=False)
        seg = led[led["date"] >= pd.Timestamp("2001-10-01")]
        dr = seg["eq_ew"].pct_change().dropna()
        print(f"{uname}: EW-universe total={seg['eq_ew'].iloc[-1]-1:+.1%} "
              f"sharpe={dr.mean()/dr.std()*np.sqrt(252):.2f} "
              f"(SET50 {seg['bench_eq'].iloc[-1]-1:+.1%})")


if __name__ == "__main__":
    main()
