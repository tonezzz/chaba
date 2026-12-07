#!/usr/bin/env python3'
"""Phase A: replay call_bias() over daily history -> forward returns.

Point-in-time: label at day t uses only data <= t. Forward returns
measured at +5d/+20d. Replicates tech_snapshot.py's trend-rule regime,
rolling-sum returns, and call_bias branch order exactly.

Run: .venv/bin/python eval_bias.py   (pandas required)
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA = ROOT / "data"


def label_row(px, sma50, sma200, r5, r20):
    """call_bias() branch order, minus the position-floor reason."""
    above200 = px > sma200
    above50 = px > sma50
    bounce = r5 > 2 and r20 < -3
    if above200 and sma50 > sma200:
        return "BUY/ADD zone"
    if bounce:
        return "HOLD-bounce"
    if (not above200) and (not (sma50 > sma200)) and not above50:
        return "SELL/TRIM"
    return "HOLD-mixed"


def main():
    df = pd.read_csv(DATA / "xau_usd.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    close = pd.to_numeric(df["close"], errors="coerce").dropna()

    sma = {n: close.rolling(n).mean() for n in (20, 50, 100, 200)}
    ret = close.pct_change()
    r5 = ret.rolling(5).sum() * 100
    r20 = ret.rolling(20).sum() * 100

    fwd5 = close.shift(-5) / close - 1
    fwd20 = close.shift(-20) / close - 1

    rows = []
    for i, (dt, px) in enumerate(close.items()):
        if np.isnan(sma[200].iloc[i]) or np.isnan(r20.iloc[i]):
            continue
        lab = label_row(px, sma[50].iloc[i], sma[200].iloc[i],
                        r5.iloc[i], r20.iloc[i])
        rows.append({
            "date": dt.strftime("%Y-%m-%d"), "label": lab,
            "fwd5": fwd5.iloc[i], "fwd20": fwd20.iloc[i],
        })
    ev = pd.DataFrame(rows).dropna(subset=["fwd20"])

    def agg(g):
        return {
            "n": int(len(g)),
            "fwd5_avg": round(g["fwd5"].mean() * 100, 2),
            "fwd5_win": round((g["fwd5"] > 0).mean() * 100, 1),
            "fwd20_avg": round(g["fwd20"].mean() * 100, 2),
            "fwd20_win": round((g["fwd20"] > 0).mean() * 100, 1),
            "fwd20_med": round(g["fwd20"].median() * 100, 2),
        }

    out = {"unconditional": agg(ev), "by_label": {}}
    for lab, g in ev.groupby("label"):
        out["by_label"][lab] = agg(g)

    # era split: last 5y vs earlier (regime diversity check)
    ev["era"] = np.where(ev["date"] >= "2021-01-01", "2021+", "pre-2021")
    out["by_era"] = {e: {lab: agg(g) for lab, g in
                         ev[ev["era"] == e].groupby("label")}
                     for e in ("pre-2021", "2021+")}

    (DATA / "bias_eval.json").write_text(json.dumps(out, indent=2))

    print(f"{'label':<14} {'n':>5} {'fwd5%':>7} {'w5%':>5} "
          f"{'fwd20%':>7} {'w20%':>5} {'med20%':>7}")
    print(f"{'(all)':<14} {out['unconditional']['n']:>5} "
          f"{out['unconditional']['fwd5_avg']:>7} "
          f"{out['unconditional']['fwd5_win']:>5} "
          f"{out['unconditional']['fwd20_avg']:>7} "
          f"{out['unconditional']['fwd20_win']:>5} "
          f"{out['unconditional']['fwd20_med']:>7}")
    for lab, a in out["by_label"].items():
        print(f"{lab:<14} {a['n']:>5} {a['fwd5_avg']:>7} {a['fwd5_win']:>5} "
              f"{a['fwd20_avg']:>7} {a['fwd20_win']:>5} {a['fwd20_med']:>7}")
    print("\nwrote data/bias_eval.json")


if __name__ == "__main__":
    main()
