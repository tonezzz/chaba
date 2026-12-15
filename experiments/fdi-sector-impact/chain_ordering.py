#!/usr/bin/env python3
"""Chain-ordering test (Tony's 'follow with different pace and size'
applied to investment cycles).

Two analyses on TH data:

A) EVENT CAR TEMPO — from data/event_study_th.csv: mean CAR per
   (basket, window) across events; per basket find the window with the
   largest |mean CAR| (its "peak horizon"). Report peak horizon by
   chain tier — do tier-0/1 baskets peak earlier than tier-3/4?

B) MONTHLY LEAD-LAG — aggregate inbound announcement count per month
   A(m) (all events, basket-blind); for each basket regress its monthly
   return at t+h on A(t), h=0..6. Report per basket the lag with max
   |t| and the sign pattern; compare peak lag across tiers.

Outputs: data/chain_ordering.json + printed tables.
Run: .venv/bin/python chain_ordering.py
"""
import json, os, sys, math
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_study as es  # noqa: E402
import activity_regression as ar  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "data")
LAGS = list(range(0, 7))


def part_a(res):
    """Mean CAR by basket x window -> peak window per basket."""
    g = res.groupby(["basket", "window"]).car.agg(
        ["mean", "count"]).reset_index()
    g = g[g["count"] >= 3]
    rows = []
    for b, gb in g.groupby("basket"):
        gb = gb.assign(absmean=gb["mean"].abs())
        pk = gb.loc[gb.absmean.idxmax()]
        rows.append({"basket": b, "tier": es.BASKET_TIER.get(b),
                     "peak_window": pk["window"],
                     "peak_mean_car": float(pk["mean"]),
                     "peak_abs": float(pk["absmean"]),
                     "n": int(pk["count"]),
                     "mean_by_window": {
                         r.window: {"mean": float(r.mean_),
                                    "n": int(r.count)}
                         for r in gb.rename(columns={"mean": "mean_"})
                         .itertuples()}})
    # tier-level: mean CAR per window pooled within tier
    res2 = res.copy()
    res2["tier"] = res2.basket.map(es.BASKET_TIER)
    trows = []
    for tier, gt in res2.groupby("tier"):
        for w, gw in gt.groupby("window"):
            if len(gw) >= 5:
                trows.append({"tier": int(tier), "window": w,
                              "n": int(len(gw)),
                              "mean_car": float(gw.car.mean())})
    return rows, trows


def part_b(events, bench, panels):
    """Monthly A(m) -> basket return at t+h."""
    # monthly announcement count (inbound only), basket-blind
    recs = []
    for e in events:
        if e["direction"] != "inbound":
            continue
        recs.append({"month": pd.Timestamp(e["date"]).to_period("M"),
                     "v": e.get("value_thb") or 0.0})
    if not recs:
        return {}
    df = pd.DataFrame(recs)
    act = df.groupby("month").agg(n=("v", "size"),
                                  lv=("v", lambda s: np.log1p(s).sum()))
    # window = catalog coverage +/- 6m (same rule as activity_regression)
    win = pd.period_range(act.index.min() - 6, act.index.max() + 6,
                          freq="M")
    act = act.reindex(win).fillna(0.0)
    out = {}
    for b, px in panels.items():
        mr = ar.basket_monthly_returns(px, bench)
        mr = mr.copy()
        mr.index = mr.index.to_period("M")
        # build aligned dataset for each lag over ALL window months
        # (quiet months carry x=0 — pre-catalog history excluded)
        best = None
        per_lag = {}
        for h in LAGS:
            xs, ys = [], []
            for per in win:
                tgt = per + h
                if tgt in mr.index:
                    xs.append(act.loc[per, "n"])
                    ys.append(mr.loc[tgt])
            st = ar.ols(np.array(ys, dtype=float), np.array(xs, dtype=float))
            per_lag[h] = st
            if st["t"] is not None and (best is None or
                                        abs(st["t"]) > abs(best[1]["t"])):
                best = (h, st)
        out[b] = {"tier": es.BASKET_TIER.get(b),
                  "by_lag": {str(h): per_lag[h] for h in LAGS},
                  "peak_lag": best[0] if best else None,
                  "peak_t": best[1]["t"] if best else None,
                  "peak_pearson": best[1]["pearson"] if best else None,
                  "n_months": int(len(mr))}
    return out


def main():
    res = pd.read_csv(os.path.join(OUT, "event_study_th.csv"),
                      parse_dates=["date"])
    events = [json.loads(l) for l in open(
        os.path.join(ROOT, "catalog", "events_th.jsonl")) if l.strip()]
    bench, panels = es.build_panels("th")
    bench = bench.reset_index(drop=True)

    rows, trows = part_a(res)
    pb = part_b(events, bench, panels)

    out = {"part_a_peak_window_by_basket": rows,
           "part_a_mean_car_by_tier_window": trows,
           "part_b_monthly_leadlag": pb}
    json.dump(out, open(os.path.join(OUT, "chain_ordering.json"), "w"),
              indent=1, default=str)

    print("== A) peak CAR window by basket (|mean|, n>=3) ==")
    for r in sorted(rows, key=lambda x: (x["tier"] or 9, x["basket"])):
        print(f"  tier{r['tier']} {r['basket']:14s} peak={r['peak_window']:7s} "
              f"car={r['peak_mean_car']*100:+6.2f}% n={r['n']}")
    print("\n== A2) mean CAR by tier x window ==")
    tw = {}
    for r in trows:
        tw.setdefault(r["tier"], {})[r["window"]] = r["mean_car"]
    for tier in sorted(tw):
        print(f"  tier{tier}: " + "  ".join(
            f"{w}={v*100:+.2f}%" for w, v in sorted(tw[tier].items())))
    print("\n== B) monthly lead-lag: peak |t| lag per basket ==")
    for b, s in sorted(pb.items(), key=lambda kv: (kv[1]["tier"] or 9,
                                                   kv[0])):
        lags = " ".join(f"h{h}:{s['by_lag'][str(h)]['t'] and round(s['by_lag'][str(h)]['t'],2)}"
                        for h in LAGS)
        print(f"  tier{s['tier']} {b:14s} peak_lag={s['peak_lag']} "
              f"t={s['peak_t'] and round(s['peak_t'],2)} | {lags}")


if __name__ == "__main__":
    main()
