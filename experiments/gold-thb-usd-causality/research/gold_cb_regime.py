#!/usr/bin/env python3
"""Central-bank gold-buying REGIME study (card
lab-fx-intervention-gold-politics, prereg research/prereg/
gold_politics.yml).

Regime-shaped, not event CAR: WGC quarterly CB net gold demand
conditions the XAU return/vol distribution.

Data:
  WGC goldhub central-bank dashboard backing API (OPEN — the xlsx
  downloads are auth-gated but the JSON API is not):
    GET https://fsapi.gold.org/api/cbd/v11/charts/getPage
        ?page=date_range&periodicity=QTD_FULL&startDate=..&endDate=..
  -> quarterly official gold reserves (tonnes) per country,
     2000-12-31..latest. Raw JSON archived at
     data/wgc/cbd_qtd_full_2026-12-19.json by wgc_cb_gold_fetch.py.
  CB net demand (tonnes/quarter) = sum over countries of QoQ diff
  in gold_reserves_tns (global official-sector net purchases).
  NOTE: WGC's published "central bank demand" adds other-official-
  institution adjustments; our series is the reserves-diff proxy —
  direction/magnitude cross-checked vs reported GDT totals.

Method (pre-registered):
  per quarter: XAU log-return sum, daily-return vol (ann.),
  up-day share; regime labels = sign split (net>0 vs <=0) and
  tercile split of net demand; era split pre-2022 vs 2022+;
  placebo = label-permutation test (B=10000) on the tercile
  mean-difference statistic. Same stats on the XAU-THB leg.

Outputs:
  data/gold_cb_quarterly.csv      per-quarter panel (gitignored)
  data/gold_cb_regime.json       stats + permutation p-values

Run:
  python3 experiments/gold-thb-usd-causality/research/gold_cb_regime.py
      [--data-dir DIR] [--wgc-json PATH]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
REPO = HERE.parents[2]
DATA = ROOT / "data"
WGC_JSON = DATA / "wgc" / "cbd_qtd_full_2026-12-19.json"
B_PERM = 10000
SEED = 7


def load_cb_demand(path):
    """WGC QTD_FULL JSON -> quarterly global net CB gold demand (t)."""
    d = json.load(open(path))
    series = d["chartData"]["linechart"]["QTD_FULL"]["gold_reserves_tns"]["data"]
    rows = []
    for c in series:
        iso3 = c["name"]
        for ms, tns in c["data"]:
            if tns is None:
                continue
            dt = pd.Timestamp(ms, unit="ms").normalize()
            rows.append((dt, iso3, float(tns)))
    df = pd.DataFrame(rows, columns=["qdate", "iso3", "tns"])
    wide = df.pivot_table(index="qdate", columns="iso3",
                          values="tns", aggfunc="last").sort_index()
    wide = wide.ffill()                       # late reporters carry fwd
    diff = wide.diff()
    global_net = diff.sum(axis=1, min_count=50)   # tonnes/quarter
    # per-country coverage sanity
    n_cty = diff.notna().sum(axis=1)
    return global_net, n_cty, wide


def load_xau(data_dir):
    xau = pd.read_csv(data_dir / "xau_usd_spliced.csv",
                      parse_dates=["date"]).set_index("date").sort_index()
    xau = xau[~xau.index.duplicated()]
    r = np.log(xau["close"] / xau["close"].shift(1)).dropna()
    return r, xau["close"]


def load_xau_thb(data_dir):
    thb = pd.read_csv(data_dir / "usd_thb_extended.csv",
                      parse_dates=["date"]).set_index("date").sort_index()
    xau = pd.read_csv(data_dir / "xau_usd_spliced.csv",
                      parse_dates=["date"]).set_index("date").sort_index()
    px = (xau["close"] * thb["close"]).dropna()
    px = px[~px.index.duplicated()].sort_index()
    return np.log(px / px.shift(1)).dropna()


def quarterize(rets, qdates):
    """Aggregate daily log rets into WGC quarter-end buckets.
    Quarter Q covers (prev_q_end, q_end]."""
    out = []
    prev = None
    for q in qdates:
        if prev is None:
            seg = rets[rets.index <= q]
        else:
            seg = rets[(rets.index > prev) & (rets.index <= q)]
        if len(seg) < 20:
            out.append((q, np.nan, np.nan, np.nan, 0))
        else:
            out.append((q, float(seg.sum()),
                        float(seg.std() * np.sqrt(252)),
                        float((seg > 0).mean()), len(seg)))
        prev = q
    return pd.DataFrame(out, columns=["qdate", "qret", "qvol", "qhit", "ndays"])


def regime_stats(q, label_col):
    """Compare XAU stats across regimes defined by label_col."""
    res = {}
    for lab, g in q.groupby(label_col):
        res[str(lab)] = {
            "n_q": int(len(g)),
            "mean_qret": float(g["qret"].mean()),
            "med_qret": float(g["qret"].median()),
            "mean_qvol": float(g["qvol"].mean()),
            "mean_qhit": float(g["qhit"].mean()),
            "tot_qret": float(g["qret"].sum()),
        }
    return res


def perm_pvalue(q, stat_fn, B=B_PERM, seed=SEED):
    """Permutation p for |stat| under shuffled tercile labels."""
    rng = np.random.default_rng(seed)
    real = abs(stat_fn(q))
    vals = q["cb_net_t"].values.copy()
    terc = pd.qcut(q["cb_net_t"].rank(method="first"), 3,
                   labels=[0, 1, 2])
    cnt = 0
    for _ in range(B):
        q2 = q.copy()
        q2["_t"] = rng.permutation(terc)
        if abs(stat_fn(q2, col="_t")) >= real:
            cnt += 1
    return real, (cnt + 1) / (B + 1)


def tercile_gap(q, col="tercile"):
    """mean qret top-tercile minus bottom-tercile."""
    g = q.groupby(col)["qret"].mean()
    if len(g) < 3 or g.isna().any():
        return np.nan
    return float(g.iloc[2] - g.iloc[0])


def sign_gap(q):
    g = q.groupby(q["cb_net_t"] > 0)["qret"].mean()
    if len(g) < 2 or g.isna().any():
        return np.nan
    return float(g.get(True, np.nan) - g.get(False, np.nan))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--wgc-json", default=str(WGC_JSON))
    args = ap.parse_args()

    import os
    data_dir = Path(args.data_dir) if args.data_dir else DATA
    if os.environ.get("DATA_DIR") and not args.data_dir:
        cand = Path(os.environ["DATA_DIR"]) / "gold-thb-usd-causality" / "data"
        if cand.is_dir():
            data_dir = cand

    net, n_cty, wide = load_cb_demand(Path(args.wgc_json))
    print(f"WGC quarters: {net.index.min().date()}..{net.index.max().date()} "
          f"n={len(net)}  countries/qtr ~{int(n_cty.median())}")
    # yearly totals for the GDT cross-check
    yearly = net.groupby(net.index.year).sum()
    print("CB net demand by year (tonnes):")
    print(yearly.round(0).to_string())

    r_xau, px_xau = load_xau(data_dir)
    r_thb, _ = (None, None)
    try:
        r_thb = load_xau_thb(data_dir)
    except Exception as e:
        print(f"XAU-THB leg skipped: {e}")

    qdates = net.index
    qx = quarterize(r_xau, qdates)
    qx["cb_net_t"] = qx["qdate"].map(net)
    qx = qx.dropna(subset=["cb_net_t", "qret"])
    qx["sign"] = np.where(qx["cb_net_t"] > 0, "buy", "sell_flat")
    qx["tercile"] = pd.qcut(qx["cb_net_t"].rank(method="first"), 3,
                            labels=["low", "mid", "high"])
    qx["era"] = np.where(qx["qdate"] >= "2022-01-01", "2022+", "pre-2022")

    out = {"n_quarters": int(len(qx)),
           "q_range": [str(qx["qdate"].min().date()),
                       str(qx["qdate"].max().date())],
           "cb_net_by_year": {int(k): float(v)
                              for k, v in yearly.items()},
           "xau_usd": {}}

    for era_name, sub in [("all", qx), ("pre-2022", qx[qx.era == "pre-2022"]),
                          ("2022+", qx[qx.era == "2022+"])]:
        out["xau_usd"][era_name] = {
            "sign_split": regime_stats(sub, "sign"),
            "tercile_split": regime_stats(sub, "tercile"),
            "n": int(len(sub)),
        }

    # permutation tests on full sample + era halves
    def stat_terc(q, col="tercile"):
        return tercile_gap(q, col)

    def stat_sign(q):
        return sign_gap(q)

    perms = {}
    for era_name, sub in [("all", qx), ("pre-2022", qx[qx.era == "pre-2022"]),
                          ("2022+", qx[qx.era == "2022+"])]:
        if len(sub) < 12:
            continue
        real_t, p_t = perm_pvalue(sub.assign(_t=sub["tercile"]),
                                  lambda q, col="_t": tercile_gap(q, col))
        # sign-gap permutation: shuffle sign labels
        rng = np.random.default_rng(SEED)
        real_s = abs(sign_gap(sub))
        signs = (sub["cb_net_t"] > 0).values
        cnt = 0
        B = B_PERM
        qret = sub["qret"].values
        for _ in range(B):
            sh = rng.permutation(signs)
            if sh.sum() in (0, len(sh)):
                continue
            gap = qret[sh].mean() - qret[~sh].mean()
            if abs(gap) >= real_s:
                cnt += 1
        perms[era_name] = {
            "tercile_gap_mean_qret": real_t,
            "tercile_perm_p": p_t,
            "sign_gap_mean_qret": real_s,
            "sign_perm_p": (cnt + 1) / (B + 1),
        }
    out["xau_usd"]["permutation"] = perms

    # XAU-THB leg
    if r_thb is not None and len(r_thb) > 500:
        qt = quarterize(r_thb, qdates)
        qt["cb_net_t"] = qt["qdate"].map(net)
        qt = qt.dropna(subset=["cb_net_t", "qret"])
        qt["sign"] = np.where(qt["cb_net_t"] > 0, "buy", "sell_flat")
        qt["tercile"] = pd.qcut(qt["cb_net_t"].rank(method="first"), 3,
                                labels=["low", "mid", "high"])
        qt["era"] = np.where(qt["qdate"] >= "2022-01-01", "2022+", "pre-2022")
        out["xau_thb"] = {"n_quarters": int(len(qt))}
        for era_name, sub in [("all", qt), ("pre-2022", qt[qt.era == "pre-2022"]),
                              ("2022+", qt[qt.era == "2022+"])]:
            out["xau_thb"][era_name] = {
                "sign_split": regime_stats(sub, "sign"),
                "tercile_split": regime_stats(sub, "tercile"),
                "n": int(len(sub)),
            }
        rng = np.random.default_rng(SEED)
        perms_t = {}
        for era_name, sub in [("all", qt), ("pre-2022", qt[qt.era == "pre-2022"]),
                              ("2022+", qt[qt.era == "2022+"])]:
            if len(sub) < 12:
                continue
            real_t, p_t = perm_pvalue(
                sub.assign(_t=sub["tercile"]),
                lambda q, col="_t": tercile_gap(q, col))
            perms_t[era_name] = {"tercile_gap_mean_qret": real_t,
                                 "tercile_perm_p": p_t}
        out["xau_thb"]["permutation"] = perms_t

    # save quarterly panel + json
    qx.to_csv(DATA / "gold_cb_quarterly.csv", index=False)
    json.dump(out, open(DATA / "gold_cb_regime.json", "w"), indent=1)

    # console summary
    print("\n=== XAUUSD regime splits (mean quarterly log-ret / ann vol / hit) ===")
    for era_name in ("all", "pre-2022", "2022+"):
        blk = out["xau_usd"][era_name]
        print(f"-- {era_name} (n={blk['n']})")
        for lab, s in blk["tercile_split"].items():
            print(f"   tercile {lab:4s} n={s['n_q']:3d} "
                  f"qret={s['mean_qret']*100:+.2f}% vol={s['mean_qvol']*100:.1f}% "
                  f"hit={s['mean_qhit']*100:.0f}%")
        for lab, s in blk["sign_split"].items():
            print(f"   sign {lab:9s} n={s['n_q']:3d} "
                  f"qret={s['mean_qret']*100:+.2f}% vol={s['mean_qvol']*100:.1f}% "
                  f"hit={s['mean_qhit']*100:.0f}%")
    print("\npermutation:", json.dumps(perms, indent=1))
    if "xau_thb" in out:
        print("\n=== XAU-THB tercile (all) ===")
        for lab, s in out["xau_thb"]["all"]["tercile_split"].items():
            print(f"   {lab:4s} n={s['n_q']} qret={s['mean_qret']*100:+.2f}% "
                  f"vol={s['mean_qvol']*100:.1f}%")
    print(f"\nwrote {DATA/'gold_cb_quarterly.csv'} + gold_cb_regime.json")


if __name__ == "__main__":
    main()
