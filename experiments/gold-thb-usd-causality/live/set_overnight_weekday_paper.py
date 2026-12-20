#!/usr/bin/env python3
"""SET overnight-weekday anomaly — forward OOS monitor (OPS-2748).

Signal-quality ledger, NOT a trade recommendation. The Tue-overnight
edge (long Mon close -> Tue open) decayed below cost on the tradable
instrument in backtest (S50 futures +6.9bps t=1.10, Dec2024-2026 — see
docs/reports/chirp-matched-filter-pilot-2026-12-19.md addendum 6).
This ledger exists to let forward data arbitrate: if the window
revives, the ledger shows it; if it stays dead, we stop thinking about
it.

Instrument note: fills proxied by SET index OHLC (data/set.csv). The
real instrument would be SET50 futures (TFEX S50*, ~5-10bps round-trip
all-in est.) — index-vs-futures overnight corr was 0.86 in the Dec2024+
sample, so index is an acceptable signal proxy but NOT a fill proxy.

Rule under observation (calendar, no discretion):
  every Tuesday: hypothetical LONG from Monday close -> Tuesday open
  cost grid reported at 0/10/15/25 bps round-trip

Run:
    .venv/bin/python live/set_overnight_weekday_paper.py \
        --from 2020-01-01 --tag full
    .venv/bin/python live/set_overnight_weekday_paper.py \
        --from 2026-12-19 --tag forward
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parent.parent / "data"
OUT = Path.home() / "set-eval" / "paper" / "set_overnight_weekday"
COST_GRID_BPS = (0, 10, 15, 25)


def load():
    df = pd.read_csv(LAB / "set.csv", parse_dates=["date"])
    df = df.set_index("date").sort_index()
    df["overnight"] = np.log(df["open"] / df["close"].shift(1))
    df["intraday"] = np.log(df["close"] / df["open"])
    df["dow"] = df.index.day_of_week
    return df.dropna(subset=["overnight", "intraday"])


def run(df, start, end=None):
    start_ts, end_ts = pd.Timestamp(start), \
        pd.Timestamp(end) if end else None
    rows, trades = [], []
    for d, r in df.iterrows():
        if d < start_ts:
            continue
        if end_ts is not None and d > end_ts:
            break
        is_tue = r["dow"] == 1
        on_bps = float(r["overnight"]) * 1e4
        trade = {"date": str(d.date()), "dow": int(r["dow"]),
                 "overnight_bps": round(on_bps, 2),
                 "intraday_bps": round(float(r["intraday"]) * 1e4, 2)}
        if is_tue:
            for c in COST_GRID_BPS:
                trade[f"net_{c}bps"] = round(on_bps - c, 2)
            trades.append(trade)
        rows.append(dict(date=str(d.date()), dow=int(r["dow"]),
                         overnight_bps=round(on_bps, 2),
                         intraday_bps=round(float(r["intraday"]) * 1e4, 2),
                         tue_window=int(is_tue)))
    return pd.DataFrame(rows), trades


def summarize(led, trades):
    tdf = pd.DataFrame(trades)
    out = {"days": int(len(led)),
           "tue_windows": int(len(tdf)),
           "overnight_by_dow_bps": {
               int(d): round(float(g.overnight_bps.mean()), 1)
               for d, g in led.groupby("dow")}}
    if len(tdf):
        r = tdf["overnight_bps"].values
        out["tue_overnight"] = {
            "n": int(len(r)), "mean_bps": round(float(r.mean()), 1),
            "hit_rate": round(float((r > 0).mean()), 3),
            "t": round(float(r.mean() / (r.std(ddof=1) /
                                          np.sqrt(len(r)))), 2),
            "worst_bps": round(float(r.min()), 0)}
        for c in COST_GRID_BPS:
            net = r - c
            out[f"tue_net_{c}bps"] = {
                "mean_bps": round(float(net.mean()), 1),
                "t": round(float(net.mean() / (net.std(ddof=1) /
                                                np.sqrt(len(net)))), 2)}
        # forward-relevant: last 26 weeks only
        tdf2 = tdf.tail(26)
        r2 = tdf2["overnight_bps"].values
        out["tue_overnight_last26"] = {
            "n": int(len(r2)), "mean_bps": round(float(r2.mean()), 1),
            "t": round(float(r2.mean() / (r2.std(ddof=1) /
                                          np.sqrt(len(r2)))), 2)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="run")
    a = ap.parse_args()

    df = load()
    led, trades = run(df, a.start, a.end)
    if not len(led):
        print("no rows in window")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    tag = a.tag
    led.to_csv(OUT / f"led_{tag}.csv", index=False)
    (OUT / f"trades_{tag}.jsonl").write_text(
        "\n".join(json.dumps(t) for t in trades) + "\n")
    summary = summarize(led, trades)
    summary.update({"tag": tag, "from": a.start, "to": a.end or "latest",
                    "generated": str(pd.Timestamp.now()),
                    "note": "signal-quality monitor only; index proxy, "
                            "not fills"})
    (OUT / f"summary_{tag}.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
