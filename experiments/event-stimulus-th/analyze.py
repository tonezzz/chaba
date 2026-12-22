#!/usr/bin/env python3
"""Thai stimulus-package event study — sector-basket CARs (OPS-2695).

For each stimulus event: EW daily log-return baskets per beneficiary
sector group, CAR = sum of (basket_ret - index_ret) over windows
(market-model-free excess; baskets are long-only groups so beta~1).

Baskets (PIT sector codes + explicit retail/hotel adds):
  consumer  = CONS+PKG+FASHION+HOME + {CPALL,BJC,HMPRO,ROBINS,M}
  tourism   = TOURISM + {AOT}
  auto_ev   = AUTO+ETRON
  energy    = ENERG+PETRO          (watch: subsidy squeezes margins)
  fin       = BANK+FIN+INSUR       (control)
  prop      = PROP+CONMAT          (control)
  broad     = SET index            (benchmark)

Outputs data/results.json + printed H1-H3 blocks.
Run (tony-dell): cd experiments/event-stimulus-th && python3 analyze.py
"""
import json, os, sys, csv
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
CAT = os.path.join(ROOT, "catalog", "events.jsonl")
DATA = os.path.expanduser(
    "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
WINDOWS = {
    "pre10": (-10, -1), "day0": (0, 0), "m1p1": (-1, 1),
    "m5p1": (-5, 1), "m5p5": (-5, 5), "m5p20": (-5, 20), "m5p60": (-5, 60),
}
SPLIT_SCREEN = 0.6

BASKETS = {
    "consumer": ({"CONS", "PKG", "FASHION", "HOME"}, {"CPALL", "BJC", "HMPRO", "ROBINS", "M"}),
    "tourism":  ({"TOURISM"}, {"AOT"}),
    "auto_ev":  ({"AUTO", "ETRON"}, set()),
    "energy":   ({"ENERG", "PETRO"}, set()),
    "fin":      ({"BANK", "FIN", "INSUR"}, set()),
    "prop":     ({"PROP", "CONMAT"}, set()),
}
BENEFIT_MAP = {   # event beneficiary_sectors -> basket names
    "consumer": ["consumer"], "tourism": ["tourism"], "auto_ev": ["auto_ev"],
    "energy_consumer": ["consumer"], "broad": ["consumer", "tourism", "auto_ev", "fin", "prop"],
}


def load_index():
    df = pd.read_csv(os.path.join(DATA, "set.csv"), parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    return df


def load_baskets():
    rows = list(csv.DictReader(open(os.path.join(DATA, "set_pit_sectors.csv"))))
    sec_of = {r["symbol"]: r.get("sector", "?").strip().upper() for r in rows}
    out = {}
    for b, (codes, extra) in BASKETS.items():
        syms = {s for s, c in sec_of.items() if c in codes} | extra
        out[b] = sorted(syms)
    return out


def load_rets(symbols):
    rets = {}
    pdir = os.path.join(DATA, "set_pit_stocks")
    for t in symbols:
        p = os.path.join(pdir, t + ".csv")
        if not os.path.exists(p):
            continue
        df = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["close"])
        df = df.sort_values("date")
        r = np.log(df["close"] / df["close"].shift(1))
        r = r.where(r.abs() <= SPLIT_SCREEN)
        rets[t] = pd.Series(r.values, index=df["date"].values)
    return rets


def wsum(s, i0, lo, hi):
    a, b = i0 + lo, i0 + hi
    if a < 0 or b >= len(s):
        return np.nan
    seg = s.iloc[a:b + 1]
    return float(seg.sum()) if not seg.isna().any() else np.nan


def main():
    events = [json.loads(l) for l in open(CAT) if l.strip()]
    idx = load_index()
    idates = pd.DatetimeIndex(idx["date"])
    iret = idx["ret"].reset_index(drop=True)
    baskets = load_baskets()
    all_syms = sorted({s for v in baskets.values() for s in v})
    print("baskets:", {b: len(v) for b, v in baskets.items()})
    rets = load_rets(all_syms)

    # EW basket daily log-ret on index calendar
    bxs = {}
    for b, syms in baskets.items():
        members = {s: rets[s] for s in syms if s in rets}
        if not members:
            continue
        M = pd.DataFrame(members)
        M.index = pd.DatetimeIndex(M.index)
        M = M.reindex(idates)
        ew = M.mean(axis=1, skipna=True)
        xs = ew - iret.values
        xs[ew.isna()] = np.nan
        bxs[b] = pd.Series(xs.values, index=idx["date"].values).reset_index(drop=True)

    rows = []
    for e in events:
        fut = np.where(idx["date"].values >= np.datetime64(e["date"]))[0]
        if len(fut) == 0:
            continue
        t0 = int(fut[0])
        if t0 < 70 or t0 + 61 >= len(idx):
            continue
        ben = set()
        for bs in e.get("beneficiary_sectors", []):
            ben |= set(BENEFIT_MAP.get(bs, []))
        for b, xs in bxs.items():
            for w, (lo, hi) in WINDOWS.items():
                rows.append({"event_id": e["id"], "date": e["date"],
                             "package": e["package"], "basket": b,
                             "beneficiary": int(b in ben),
                             "window": w, "car": wsum(xs, t0, lo, hi)})
    df = pd.DataFrame(rows)

    out = os.path.join(ROOT, "data")
    os.makedirs(out, exist_ok=True)
    df.to_csv(os.path.join(out, "basket_cars.csv"), index=False)

    # ---- H1: beneficiary vs non-beneficiary at m5p20/m5p60 ----
    print("\n=== H1: beneficiary vs control basket CAR ===")
    for w in ["day0", "m5p5", "m5p20", "m5p60"]:
        ben = df[(df.window == w) & (df.beneficiary == 1)]["car"].dropna()
        ctl = df[(df.window == w) & (df.beneficiary == 0)]["car"].dropna()
        # paired per event: mean beneficiary basket minus mean control basket
        piv = df[df.window == w].pivot_table(index="event_id", columns="beneficiary",
                                             values="car", aggfunc="mean")
        diffs = (piv.get(1, pd.Series(dtype=float)) - piv.get(0, pd.Series(dtype=float))).dropna()
        print(f"{w:6s} ben_mean={ben.mean()*100:+.2f}% ctl_mean={ctl.mean()*100:+.2f}% "
              f"paired_diff={diffs.mean()*100:+.2f}% (n={len(diffs)})")

    # ---- per event detail at m5p20 ----
    print("\n=== per-event basket CAR m5p20 (%) ===")
    p = df[df.window == "m5p20"].pivot_table(index=["event_id", "date", "package"],
                                            columns="basket", values="car")
    for (eid, dt, pkg), r in p.iterrows():
        ben_b = [b for b in BASKETS if b in
                 set(sum([BENEFIT_MAP.get(bs, []) for bs in
                          next(e for e in events if e["id"] == eid)["beneficiary_sectors"]], []))]
        marks = " ".join(f"{b}={r.get(b, np.nan)*100:+.1f}{'*' if b in ben_b else ''}"
                         for b in BASKETS if b in r.index or True)
        print(f"{eid} {dt} {pkg[:28]:28s} {marks}")

    # ---- H3: diminishing over time (|m5p20 beneficiary CAR| vs date) ----
    ben_ev = df[(df.beneficiary == 1) & (df.window == "m5p20")].groupby("event_id")["car"].mean()
    ev_dates = {e["id"]: e["date"] for e in events}
    xs_ = [pd.Timestamp(ev_dates[i]).toordinal() for i in ben_ev.index]
    ys_ = ben_ev.values
    if len(xs_) > 3:
        slope, intercept = np.polyfit(xs_, ys_, 1)
        corr = np.corrcoef(xs_, ys_)[0, 1]
        print(f"\n=== H3: beneficiary m5p20 CAR vs time — slope={slope*100:+.4f}%/day "
              f"corr={corr:+.2f} (n={len(xs_)}) ===")
        for i, y in sorted(zip(xs_, ys_), key=lambda z: z[0]):
            print(f"  {pd.Timestamp.fromordinal(i).date()} {y*100:+.2f}%")

    # ---- H2: pre10 leakage ----
    print("\n=== H2: pre10 basket CAR (leakage check) ===")
    pre = df[(df.window == "pre10") & (df.beneficiary == 1)]["car"].dropna()
    print(f"beneficiary pre10 mean={pre.mean()*100:+.2f}% (n={len(pre)}) — "
          f"telegraphed stimulus should show ~0 or anticipatory drift")

    json.dump({"events": events}, open(os.path.join(out, "results.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
