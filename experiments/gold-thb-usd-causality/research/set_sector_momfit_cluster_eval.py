#!/usr/bin/env python3
"""SET sector-momfit-cluster event study — card
set-anomaly-sector-bank (anomaly rule R1 of live/set_anomaly_scan.py).

Anomaly: >=3 momentum-fit (stock mom6>0) gainers in one fine sector
within a trailing 7d window across >=2 scan runs. First fired
2026-12-22 (BANK x5, TRANS x5, FOOD x3 since 2026-12-15) in a FLAT
regime (SET mom6 -8.4%).

Question (card spec): does the clustered sector or dominant phenotype
carry forward-return edge net of 0.15%/leg?

Event (atomic, day-level): a sector-day is a CLUSTER DAY when >=3
eligible PIT-member stocks in that fine sector have daily ret >= +3%
AND stock mom6 > 0. REPEAT cluster = cluster day with another cluster
day in the same sector within the prior 7 calendar days (the R1
recurrence requirement, approximated at day resolution).

Outcomes:
  * member stocks: fwd returns h=1/5/21 (delisting-gated, same
    convention as set_daily_gainer_eval.py) vs baseline = all
    mom6>0 >=+3% gainers that day;
  * sector: EW sector fwd returns h=5/21 after cluster days vs all
    covered sector-days;
  * tradeable single-leg daily sim: long EW basket of cluster
    members for h days, regime-gated (SET mom6 lagged 1d), net of
    COST x turnover. Same convention as dge.daily_ls_sim.

Usage:
  .venv/bin/python research/set_sector_momfit_cluster_eval.py \
      --data "$DATA_DIR/gold-thb-usd-causality/data" \
      --from 2007-01-01 --out docs/reports
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_constituents as sc          # noqa: E402
import set_factor_paper as sf          # noqa: E402
import set_sector_rotation as ssr      # noqa: E402
import set_daily_gainer_eval as dge    # noqa: E402

COST = sf.COST
HORIZONS = (1, 5, 21)
GAIN_THRESH = 0.03
CLUSTER_MIN = 3
REPEAT_WINDOW_DAYS = 7


# ---------------------------------------------------------------- data --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--out", default="/tmp/set-cluster")
    a = ap.parse_args()
    data = Path(a.data)

    sectors = {}
    sdf = pd.read_csv(data / a.sectors)
    for _, r in sdf.iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"],
                                "name": r.get("name", "")}

    uni = ssr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = ssr.load_prices(data, a.stocks, want)
    cal = cal[cal >= pd.Timestamp(a.start)]
    P = P.reindex(cal)
    L = L.reindex(cal)

    # conditioners (same as dge)
    live_both = L & L.shift(1)
    mom6 = P / P.shift(dge.MOM6_LB) - 1
    mom6pos = mom6 > 0
    bench_c = bench.reindex(cal).ffill()
    mkt_mom6 = bench_c / bench_c.shift(dge.MOM6_LB) - 1
    regime_up = (mkt_mom6 > 0)

    col_sector = {c: sectors.get(c, {}).get("sector")
                  for c in P.columns}
    known_sec = {s for s in col_sector.values()
                 if s and s != "UNKNOWN"}

    R = P.pct_change()
    elig = (live_both & mom6.notna()
            & pd.DataFrame(
                {c: col_sector[c] in known_sec for c in P.columns},
                index=cal, columns=P.columns))
    gainer_momfit = (R >= GAIN_THRESH) & mom6pos & elig

    # --- cluster days ----------------------------------------------------
    # count of mom6>0 >=+3% gainers per sector per day
    sec_of_stock = pd.Series(col_sector)
    cluster_day = {}          # (date, sector) -> count
    member_mask = pd.DataFrame(False, index=cal, columns=P.columns)
    for sec in sorted(known_sec):
        cols = [c for c in P.columns if col_sector[c] == sec]
        if not cols:
            continue
        cnt = gainer_momfit[cols].sum(axis=1)
        cd = cnt >= CLUSTER_MIN
        for d in cal[cd.values]:
            cluster_day[(d, sec)] = int(cnt.loc[d])
        member_mask.loc[cd, cols] = gainer_momfit.loc[cd, cols]

    # repeat-cluster flag: another cluster day in same sector within
    # prior 7 calendar days
    by_sec = {}
    for (d, s) in cluster_day:
        by_sec.setdefault(s, []).append(d)
    repeat_keys = set()
    for s, ds in by_sec.items():
        ds = sorted(ds)
        for i, d in enumerate(ds):
            if any((d - pd.Timestamp(p)).days <= REPEAT_WINDOW_DAYS
                   and (d - pd.Timestamp(p)).days > 0
                   for p in ds[:i]):
                repeat_keys.add((d, s))

    repeat_mask = pd.DataFrame(False, index=cal, columns=P.columns)
    for (d, s) in repeat_keys:
        cols = [c for c in P.columns if col_sector[c] == s]
        repeat_mask.loc[d, cols] = member_mask.loc[d, cols]

    # --- member-stock forward returns ------------------------------------
    F = {}
    for h in HORIZONS:
        fwd = P.shift(-h) / P - 1
        live_h = L.shift(-h).fillna(False)
        F[h] = fwd.where(live_h & fwd.notna())

    base_gain = (R >= GAIN_THRESH) & mom6pos & elig   # all momfit gainers

    # sector daily returns + mom12 terciles (needed by member baselines
    # and the sector-level section below)
    S = dge.sector_daily_returns(P, L, uni, sectors, cal)
    Ter, _mom12 = dge.build_terciles(S)

    def stats(vals):
        v = np.asarray(vals, dtype=float)
        v = v[np.isfinite(v)]
        if len(v) == 0:
            return {"n": 0}
        mean = float(v.mean())
        return {"n": int(len(v)),
                "mean_pct": round(mean * 100, 3),
                "median_pct": round(float(np.median(v)) * 100, 3),
                "hit": round(float((v > 0).mean()), 3),
                "mean_net_pct": round((mean - COST) * 100, 3)}

    # stock->sector-tercile map (same construction as dge.main)
    Ter_stock = pd.DataFrame(index=cal, columns=P.columns,
                             dtype=object)
    for sec in Ter.columns:
        cols = [c for c in P.columns if col_sector[c] == sec]
        if cols:
            Ter_stock[cols] = pd.DataFrame(
                np.repeat(Ter[sec].values[:, None].astype(object),
                          len(cols), axis=1),
                index=cal, columns=cols)
    base_topterc = (base_gain & (Ter_stock == "top"))

    member = {}
    for ev_name, ev in (("cluster", member_mask),
                        ("repeat_cluster", repeat_mask)):
        for h in HORIZONS:
            for reg_name, regv in (("up", True), ("dn", False)):
                reg_m = pd.DataFrame(
                    np.broadcast_to(regime_up.values[:, None], P.shape),
                    index=cal, columns=P.columns) == regv
                m = ev & reg_m
                member.setdefault(ev_name, {}).setdefault(
                    f"fwd{h}", {})[reg_name] = {
                    "event": stats(F[h].values[m.values]),
                    "baseline_all_momfit_gainers": stats(
                        F[h].values[(base_gain & reg_m).values]),
                    "baseline_topterc_momfit_gainers": stats(
                        F[h].values[(base_topterc & reg_m).values]),
                    "baseline_all_eligible": stats(
                        F[h].values[(elig & reg_m).values]),
                }

    # --- sector-level forward returns ------------------------------------
    sec_fwd = {}
    for h in (5, 21):
        sec_fwd[h] = (1 + S.fillna(0.0)).rolling(h).apply(
            np.prod, raw=True).shift(-h) - 1  # approx endpoint fwd
    sector_rows = []
    for (d, s), n in sorted(cluster_day.items()):
        row = {"date": str(d.date()), "sector": s, "n_gainers": n,
               "repeat": (d, s) in repeat_keys,
               "regime_up": bool(regime_up.loc[d])}
        for h in (5, 21):
            fv = sec_fwd[h].get(s)
            row[f"sec_fwd{h}_pct"] = (round(float(fv.loc[d]) * 100, 2)
                                     if fv is not None
                                     and np.isfinite(fv.loc[d]) else None)
        sector_rows.append(row)

    # sector baseline: all sector-days with coverage, split by regime
    # and by the sector's own mom12 tercile (hot-sector control —
    # clusters mechanically occur in strong sectors, so the fair
    # baseline is top-tercile sector-days, not all sector-days)
    sec_base = {}
    for h in (5, 21):
        fv = sec_fwd[h].stack()
        fv = fv[np.isfinite(fv)]
        days = fv.index.get_level_values(0)
        secs = fv.index.get_level_values(1)
        reg_up_days = regime_up.reindex(days)
        ter_map = Ter.stack()
        ter_vals = np.array([
            ter_map.get((d, s)) for d, s in zip(days, secs)],
            dtype=object)
        ter_top = ter_vals == "top"
        sec_base[f"fwd{h}"] = {
            "all": stats(fv.values),
            "up": stats(fv.values[reg_up_days.values]),
            "dn": stats(fv.values[(~reg_up_days).values]),
            "topterc_up": stats(
                fv.values[reg_up_days.values & ter_top]),
            "topterc_dn": stats(
                fv.values[(~reg_up_days).values & ter_top]),
        }

    # --- tradeable single-leg daily sim -----------------------------------
    R_live = R.where(live_both)

    def leg_sim(E, h, regime_gate=True):
        O = (E.shift(1, fill_value=False)
             .rolling(h, min_periods=1).sum() > 0)
        if regime_gate:
            reg_prev = regime_up.shift(1).fillna(False)
            O = O & reg_prev.values[:, None]
        n_open = O.sum(axis=1)
        prev = O.shift(1, fill_value=False)
        entries = (O & ~prev).sum(axis=1)
        exits = (prev & ~O).sum(axis=1)
        with np.errstate(invalid="ignore"):
            daily = R_live.where(O).mean(axis=1)
        denom = np.maximum(
            np.maximum(n_open.shift(1).fillna(0), n_open), 1)
        to = (entries + exits) / denom
        gross = daily
        net = gross - COST * to
        out = {}
        for tag, s in (("gross", gross), ("net", net)):
            s = s.dropna()
            if len(s) < 60:
                out[tag] = {"n_days": int(len(s))}
                continue
            eq = (1 + s.fillna(0)).cumprod()
            dd = float((eq / eq.cummax() - 1).min())
            ann = float(eq.iloc[-1] ** (252 / len(s)) - 1)
            sharpe = float(s.mean() / s.std() * np.sqrt(252)) \
                if s.std() > 0 else None
            out[tag] = {"n_days": int(len(s)),
                        "ann_pct": round(ann * 100, 2),
                        "sharpe": round(sharpe, 2) if sharpe else None,
                        "maxdd_pct": round(dd * 100, 2),
                        "mean_bp": round(float(s.mean()) * 1e4, 2)}
        out["avg_names"] = float(n_open.mean())
        return out

    sim = {}
    for ev_name, ev in (("cluster", member_mask),
                        ("repeat_cluster", repeat_mask)):
        for h in HORIZONS:
            sim.setdefault(ev_name, {})[f"h{h}"] = leg_sim(ev, h)

    # BANK cluster detail (the card's trigger)
    bank_rows = [r for r in sector_rows if r["sector"] == "BANK"]

    out = {
        "meta": {"asof": str(cal[-1].date()),
                 "window": f"{cal[0].date()} -> {cal[-1].date()}",
                 "n_cal_days": int(len(cal)),
                 "event_def": (f">={CLUSTER_MIN} mom6>0 gainers "
                               f"ret>={GAIN_THRESH:.0%} same fine-sector "
                               f"per day; repeat = cluster within "
                               f"{REPEAT_WINDOW_DAYS}d"),
                 "cost": COST, "horizons": HORIZONS},
        "n_cluster_days": len(cluster_day),
        "n_repeat_cluster_days": len(repeat_keys),
        "sectors_with_clusters": sorted({s for _, s in cluster_day}),
        "member_stats": member,
        "sector_fwd_baseline": sec_base,
        "cluster_days": sector_rows,
        "bank_clusters": bank_rows,
        "single_leg_sim_gated": sim,
    }

    op = Path(a.out)
    op.mkdir(parents=True, exist_ok=True)
    stem = f"set-sector-momfit-cluster-{cal[-1].date()}"
    (op / f"{stem}.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("n_cluster_days", "n_repeat_cluster_days",
                       "sectors_with_clusters", "bank_clusters")},
                     indent=1))
    print("wrote", op / f"{stem}.json")


if __name__ == "__main__":
    main()
