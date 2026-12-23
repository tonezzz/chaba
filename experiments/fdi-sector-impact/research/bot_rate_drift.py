#!/usr/bin/env python3
"""BOT/SEC rate-decision drift study (card ops-scheduled-events-alpha,
anomaly 5).

Events: BOT MPC decision dates (research/event_classes.yml bot_mpc,
38 dates) joined to the official BOT policy-rate/decision table
(data/bot_policy_rate.xlsx, scraped from bot.or.th 2026-12-18) for
Hold/Raise/Cut labels. 'SEC' in the card is read as the Thai SEC —
it sets no policy rate; the rate-decision channel is BOT (BOT/MPC).
US FOMC anticipation drift was already tested NULL by
research/event_calendar.py + the scheduled-event preposition backtest
(docs/reports/2026-12-18-scheduled-event-preposition-backtest.md) —
cited, not re-run.

Baskets (sector_map.yml): banks, estates (SET property proxy),
utilities + SET50 index level. CAR engine: scheduled_events_lib.car
(market model vs SET index, est [-60,-11], min 30 obs).

Pre-registered hypotheses:
  H1 decision-day drift: CAR[d0] on rate-CHANGE meetings differs by
     direction (hikes vs cuts) on banks/estates
  H2 post-drift: CAR[p5]/[p20]/[p63] continuation or reversal
  H3 hold meetings are inert (placebo-like)

Placebo: per event, CAR at t0 shifted +/-63 and +/-126 trading days
(same basket), pooled — controls calendar drift.

Run: ../../.venv-lab/bin/python research/bot_rate_drift.py
Outputs: data/bot_rate_drift.json + _events.csv
"""
import json
import os
import sys

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scheduled_events_lib as L  # noqa: E402

OUT = os.path.join(L.EXP, "data")
CLASSES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "event_classes.yml")
SMAP = yaml.safe_load(open(os.path.join(L.EXP, "sector_map.yml")))
RATE_XLSX = os.path.join(OUT, "bot_policy_rate.xlsx")
WIN = {"m10_0": (-10, 0), "m5_0": (-5, 0), "d0": (0, 0), "p1": (0, 1),
       "p5": (0, 5), "p10": (0, 10), "p20": (0, 20), "p63": (0, 63),
       "m5p20": (-5, 20)}


def load_decisions():
    df = pd.read_excel(RATE_XLSX, header=1)
    df.columns = ["seq", "date_th", "date", "org", "meeting",
                  "decision_th", "decision", "rate",
                  "v_hold", "v_raise25", "v_raise50", "v_cut25",
                  "v_cut50", "v_absent"]
    df["d"] = pd.to_datetime(df["date_th"], errors="coerce")
    df = df.dropna(subset=["d"])
    mpc = df[df["meeting"].astype(str).str.contains("MPC", na=False)]
    out = {}
    for _, r in mpc.iterrows():
        dec = str(r["decision"])
        if "Raise" in dec:
            lab = "hike"
        elif "Cut" in dec:
            lab = "cut"
        elif "Hold" in dec or "คง" in str(r["decision_th"]):
            lab = "hold"
        else:
            lab = "other"
        out[r["d"].date().isoformat()] = {
            "decision": dec, "label": lab, "rate": r["rate"]}
    return out


def main():
    dec = load_decisions()
    cls = yaml.safe_load(open(CLASSES))
    bot = next(c for c in cls["classes"] if c["id"] == "bot_mpc")
    events = []
    for e in bot["dates"]:
        dt = e["date"]
        if dt >= "2026-12-23":          # future announced meeting
            continue
        d = dec.get(dt)
        events.append({"date": dt,
                       "label": d["label"] if d else "unknown",
                       "decision": d["decision"] if d else None,
                       "rate": d["rate"] if d else None})
    ev = pd.DataFrame(events)
    print("MPC events:", len(ev), ev["label"].value_counts().to_dict())

    bench = L.bench_frame("SET")
    cal = bench["date"]
    bpos = {d: i for i, d in enumerate(cal)}
    bench_ret = bench["ret"]

    # panels: banks, estates, utilities baskets + SET50 index level
    panels = {}
    panels["SET50"] = (L.load_px("SET50"), "index")
    for b in ("banks", "estates", "utilities"):
        tickers = SMAP["th"][b]
        ret, _ = L.basket_returns(tickers, bench="SET")
        panels[b] = (ret, "basket")

    rows = []
    for name, (ser, kind) in panels.items():
        if ser is None:
            continue
        if kind == "index":
            s = ser.reindex(cal).ffill()
            px = s.values.astype(float)
            r = np.full(len(px), np.nan)
            r[1:] = np.log(px[1:] / px[:-1])
            ser2 = pd.Series(r, index=cal)
        else:
            ser2 = ser.reindex(cal)
        br = pd.Series(bench_ret.values, index=cal)
        for _, e in ev.iterrows():
            xd = pd.Timestamp(e["date"])
            i0 = bpos.get(xd)
            if i0 is None:
                later = [d for d in cal if d >= xd]
                if not later:
                    continue
                i0 = bpos[later[0]]
            if i0 - 60 < 0 or i0 + 63 >= len(cal):
                continue
            cars = L.car(ser2, br, i0, WIN)
            if not cars:
                continue
            row = {"basket": name, "date": e["date"],
                   "label": e["label"], "rate": e["rate"],
                   **{f"car_{k}": v for k, v in cars.items()}}
            # placebos at +-63, +-126 td
            for sh in (-126, -63, 63, 126):
                j0 = i0 + sh
                if 0 <= j0 < len(cal):
                    c2 = L.car(ser2, br, j0, WIN)
                    if c2:
                        for w, v in c2.items():
                            row[f"pl{sh}_{w}"] = v
            rows.append(row)

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "bot_rate_drift_events.csv"), index=False)

    def agg(sub, col):
        v = sub[col].values.astype(float)
        m, t, n = L.ols_t(v)
        return {"n": n, "mean": m, "t": t}

    res = {"n_events": len(ev),
           "labels": ev["label"].value_counts().to_dict(),
           "span": [ev["date"].min(), ev["date"].max()],
           "baskets": {}}
    for b in df["basket"].unique():
        sub = df[df["basket"] == b]
        entry = {"n": len(sub)}
        for lab in ("all", "hold", "hike", "cut"):
            s2 = sub if lab == "all" else sub[sub["label"] == lab]
            if len(s2) < 3:
                entry[lab] = {"n": len(s2)}
                continue
            entry[lab] = {
                w: agg(s2, f"car_{w}") for w in
                ("m5_0", "d0", "p5", "p20", "p63", "m5p20")}
        # placebo pool: all pl* columns for key windows
        for w in ("d0", "p5", "p20", "m5_0"):
            cols = [c for c in sub.columns
                    if c.startswith("pl") and c.endswith(f"_{w}")]
            if cols:
                pv = sub[cols].values.flatten()
                pv = pv[np.isfinite(pv)]
                m, t, n = L.ols_t(pv)
                entry.setdefault("placebo", {})[w] = {
                    "n": int(n), "mean": float(m), "t": float(t)}
        res["baskets"][b] = entry

    # direction test: hike-minus-cut CAR spread per basket/window
    res["direction_spreads"] = {}
    for b in df["basket"].unique():
        sub = df[df["basket"] == b]
        h = sub[sub["label"] == "hike"]
        c = sub[sub["label"] == "cut"]
        if len(h) < 3 or len(c) < 3:
            continue
        sp = {}
        for w in ("d0", "p5", "p20", "p63", "m5p20"):
            hv = h[f"car_{w}"].values.astype(float)
            cv = c[f"car_{w}"].values.astype(float)
            hv, cv = hv[np.isfinite(hv)], cv[np.isfinite(cv)]
            if len(hv) > 2 and len(cv) > 2:
                se = np.sqrt(hv.var(ddof=1) / len(hv)
                             + cv.var(ddof=1) / len(cv))
                sp[w] = {"hike_mean": float(hv.mean()),
                         "cut_mean": float(cv.mean()),
                         "diff": float(hv.mean() - cv.mean()),
                         "t": float((hv.mean() - cv.mean()) / se)
                         if se > 0 else None,
                         "n_hike": len(hv), "n_cut": len(cv)}
        res["direction_spreads"][b] = sp

    # decay: early vs late halves of change-meetings
    ch = df[df["label"].isin(["hike", "cut"])].copy()
    ch["d"] = pd.to_datetime(ch["date"])
    med = ch["d"].median()
    res["decay"] = {}
    for lab, s2 in (("early", ch[ch["d"] <= med]),
                    ("late", ch[ch["d"] > med])):
        res["decay"][lab] = {"n": len(s2),
                             "span": [str(s2["date"].min()),
                                      str(s2["date"].max())]}
        for b in s2["basket"].unique():
            sb = s2[s2["basket"] == b]
            res["decay"][lab][b] = {
                w: agg(sb, f"car_{w}") for w in ("d0", "p20", "m5p20")}

    with open(os.path.join(OUT, "bot_rate_drift.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)

    print("\n=== BOT rate-decision drift ===")
    for b, e in res["baskets"].items():
        print(f"-- {b} (n={e['n']})")
        for lab in ("all", "hold", "hike", "cut"):
            if lab in e and "d0" in e[lab]:
                d0 = e[lab]["d0"]; p20 = e[lab]["p20"]
                print(f"  {lab:>5} n={d0['n']:>3} d0={d0['mean']:+.4f}"
                      f"(t{d0['t']:+.1f}) p20={p20['mean']:+.4f}"
                      f"(t{p20['t']:+.1f})")
        if "placebo" in e:
            print("  placebo:", {k: round(v["mean"], 4)
                                 for k, v in e["placebo"].items()})
    print("direction spreads:", json.dumps(
        {b: {w: round(v["diff"], 4) for w, v in sp.items()}
         for b, sp in res["direction_spreads"].items()}, indent=1))


if __name__ == "__main__":
    main()
