#!/usr/bin/env python3
"""cost_model_v2.py — per-name trading-cost model for SET PIT universe
(card trading-cost-model-v2-pername, OPS-2585, edge-exhaust program).

Flat cost assumptions (0.15%/side SET, 0.4% RT VI) are the biggest known
measurement flaw: surviving strategies pick the LEAST liquid names where
flat costs are most wrong. This builds a per-name, per-date cost estimate
from the PIT price/volume panel and re-scores the surviving books.

Model (spec):  cost_bps(d,s) = a + b*illiq_z(d,s) + c*vol_z(d,s)
  illiq  = Amihud illiquidity: rolling 60-trading-day mean of
           |ret_d| / (close_d * volume_d)  [ret per THB traded],
           log-transformed before z-scoring (Amihud is ~lognormal).
  vol    = rolling 60d std of daily close-to-close returns.
  *_z    = cross-sectional z-score per calendar date across all PIT
           names with valid metrics (ffill limit 10 trading days so
           halted names drop out of the cross-section).
  a,b,c  = calibration constants (CLI-tunable). a is set so the median
           cost across the LIQUID cohort (SET50 members at date, or
           top-tercile trailing turnover when membership is absent)
           lands on --target-bps (default 15bps/side).
  clip   = [floor, cap] bps per side.

No SET bid/ask spread data exists in the repo (checked: no spread
tapes), so b/c are judgement-set dispersion slopes; the 1x/2x
sensitivity runs downstream bound the uncertainty. Documented in the
report.

Artifacts (all under --out, default data/cost-model-v2/ — gitignored):
  metrics.pkl        per-name native-index metric panel
  cost_panel.pkl     DataFrame[date x sym] cost in BPS per side
  cost_panel_long.csv.gz   long format (date,sym,cost_bps,illiq,vol,to)
  calibration.json   fit constants + achieved medians by cohort
  per_name_costs.csv per-symbol summary (median/p10/p90 cost etc.)

Usage:
  python3 experiments/trading-strategy-eval/cost_model_v2.py
  python3 experiments/trading-strategy-eval/cost_model_v2.py --b 20 --c 8
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments" / "gold-thb-usd-causality"
DATA = EXP / "data"
PIT_DIR = DATA / "set_pit_stocks"
SECTORS = DATA / "set_pit_sectors.csv"
PIT_CSV = DATA / "set_constituents_pit.csv"
OUT = ROOT / "data" / "cost-model-v2"

ILLIQ_WIN = 60
ILLIQ_MIN = 40
VOL_WIN = 60
VOL_MIN = 40
TO_WIN = 252
TO_MIN = 126
FFILL_LIMIT = 10          # trading days a stale metric may persist
MIN_XSECT = 20            # min names for a valid per-date z-score
INDEX_SYMS = {"SET", "SET50", "SET100", "SETHD", "MAI", "TDEX",
              "SETESG", "SETWB", "SSET"}


def load_metrics() -> dict[str, pd.DataFrame]:
    """sym -> DataFrame[ret, tv, illiq, vol, to_med] on native dates."""
    out = {}
    for f in sorted(PIT_DIR.glob("*.csv")):
        sym = f.stem
        if sym in INDEX_SYMS:
            continue
        df = pd.read_csv(f, usecols=["date", "close", "volume"],
                         parse_dates=["date"]).set_index("date") \
            .sort_index()
        if df.empty:
            continue
        close = df["close"].astype(float)
        vol = df["volume"].astype(float)
        ret = close.pct_change()
        tv = (close * vol).replace([np.inf, -np.inf], np.nan)
        tv = tv.where(tv > 0)
        amihud = (ret.abs() / tv).replace([np.inf, -np.inf], np.nan)
        m = pd.DataFrame({
            "ret": ret,
            "tv": tv,
            "illiq": amihud.rolling(ILLIQ_WIN, min_periods=ILLIQ_MIN)
            .mean(),
            "vol": ret.rolling(VOL_WIN, min_periods=VOL_MIN).std(),
            "to_med": tv.rolling(TO_WIN, min_periods=TO_MIN).median(),
        })
        out[sym] = m.dropna(how="all")
    return out


def master_calendar(metrics: dict) -> pd.DatetimeIndex:
    days = set()
    for m in metrics.values():
        days.update(m.index)
    return pd.DatetimeIndex(sorted(days))


def panel_frame(metrics: dict, col: str, cal: pd.DatetimeIndex
                ) -> pd.DataFrame:
    cols = {}
    for s, m in metrics.items():
        if col in m.columns:
            cols[s] = m[col].reindex(cal, method="ffill",
                                      limit=FFILL_LIMIT)
    return pd.DataFrame(cols, index=cal)


def zscore_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional z per row (date); NaN where < MIN_XSECT valid."""
    mu = df.mean(axis=1)
    sd = df.std(axis=1)
    n = df.notna().sum(axis=1)
    z = (df.sub(mu, axis=0)).div(sd.replace(0, np.nan), axis=0)
    return z.where(n >= MIN_XSECT)


def member_frame(cal: pd.DatetimeIndex) -> tuple[pd.DataFrame, ...]:
    """(set50_mask, set100_mask) bool frames on cal via interval check."""
    df = pd.read_csv(PIT_CSV)
    df["valid_from"] = pd.to_datetime(df["valid_from"])
    df["valid_to"] = pd.to_datetime(df["valid_to"])
    syms = sorted(df["symbol"].unique())
    out = {}
    for idx_name in ("SET50", "SET100"):
        sub = df[df["index"] == idx_name]
        mask = pd.DataFrame(False, index=cal, columns=syms)
        # vectorized per symbol
        for s, g in sub.groupby("symbol"):
            if s not in mask.columns:
                continue
            col = np.zeros(len(cal), dtype=bool)
            vf = g["valid_from"].values
            vt = g["valid_to"].values
            cf = cal.values
            # member on d if any vf <= d <= vt (vt NaT -> open end)
            for a, b in zip(vf, vt):
                lo = np.datetime64(a)
                hi = np.datetime64(b) if pd.notna(b) else np.datetime64("2262-01-01")
                col |= (cf >= lo) & (cf <= hi)
            mask[s] = col
        out[idx_name] = mask
    return out["SET50"], out["SET100"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--b", type=float, default=15.0,
                    help="bps per 1 z of log-Amihud")
    ap.add_argument("--c", type=float, default=6.0,
                    help="bps per 1 z of realized vol")
    ap.add_argument("--target-bps", type=float, default=15.0,
                    help="median per-side cost for the liquid cohort")
    ap.add_argument("--floor-bps", type=float, default=6.0)
    ap.add_argument("--cap-bps", type=float, default=400.0)
    ap.add_argument("--cal-start", default="2005-01-01")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    metrics_path = out / "metrics.pkl"
    if metrics_path.exists():
        metrics = pd.read_pickle(metrics_path)
        print(f"metrics cache: {len(metrics)} syms", flush=True)
    else:
        metrics = load_metrics()
        pd.to_pickle(metrics, metrics_path)
        print(f"metrics built: {len(metrics)} syms", flush=True)

    cal = master_calendar(metrics)
    cal = cal[cal >= pd.Timestamp(a.cal_start)]
    print(f"calendar {cal[0].date()}..{cal[-1].date()} "
          f"({len(cal)} days)", flush=True)

    illiq_f = panel_frame(metrics, "illiq", cal)
    vol_f = panel_frame(metrics, "vol", cal)
    to_f = panel_frame(metrics, "to_med", cal)
    tv_f = panel_frame(metrics, "tv", cal)
    print("frames built; z-scoring ...", flush=True)

    # log-Amihud z and vol z per date
    ln_illiq = np.log10(illiq_f.where(illiq_f > 0))
    z_illiq = zscore_rows(ln_illiq)
    z_vol = zscore_rows(vol_f)
    raw_cost = a.b * z_illiq + a.c * z_vol          # excl. intercept

    # liquid cohort mask: SET50 member that date (fallback: top-tercile
    # trailing turnover among names with metrics)
    m50, m100 = member_frame(cal)
    m50 = m50.reindex(columns=illiq_f.columns, fill_value=False)
    m100 = m100.reindex(columns=illiq_f.columns, fill_value=False)
    to_rank = to_f.rank(axis=1, pct=True)
    liquid = (m50 & illiq_f.notna()) | \
        ((~m50) & (to_rank >= 0.67) & illiq_f.notna())

    # intercept a: median raw_cost over liquid-cohort name-days -> target
    lc_vals = raw_cost.where(liquid).stack()
    lc_vals = lc_vals[np.isfinite(lc_vals)]
    intercept = a.target_bps - float(lc_vals.median()) if len(lc_vals) \
        else a.target_bps
    cost = (intercept + raw_cost).clip(lower=a.floor_bps,
                                       upper=a.cap_bps)

    caljson = {
        "generated": str(pd.Timestamp.now()),
        "model": "cost_bps = a + b*z(log10 Amihud_60d) + c*z(vol_60d)",
        "params": {"a_intercept_bps": round(intercept, 3),
                   "b": a.b, "c": a.c,
                   "illiq_win": ILLIQ_WIN, "illiq_min": ILLIQ_MIN,
                   "vol_win": VOL_WIN, "vol_min": VOL_MIN,
                   "ffill_limit": FFILL_LIMIT,
                   "floor_bps": a.floor_bps, "cap_bps": a.cap_bps,
                   "target_bps": a.target_bps,
                   "cal_start": a.cal_start},
        "n_syms": len(metrics), "n_days": len(cal),
    }

    # ---- achieved medians by cohort (name-days, pooled) ----
    def _med(mask):
        v = cost.where(mask).stack()
        v = v[np.isfinite(v)]
        return {"n": int(len(v)),
                "median_bps": round(float(v.median()), 2) if len(v) else None,
                "p10_bps": round(float(v.quantile(0.10)), 2) if len(v) else None,
                "p90_bps": round(float(v.quantile(0.90)), 2) if len(v) else None,
                "mean_bps": round(float(v.mean()), 2) if len(v) else None}

    valid = illiq_f.notna() & vol_f.notna()
    caljson["medians"] = {
        "all_names": _med(valid),
        "liquid_cohort": _med(valid & liquid),
        "set50_member": _med(valid & m50),
        "set100_only": _med(valid & m100 & ~m50),
        "nonmember_topto": _med(valid & ~m50 & ~m100 & liquid),
        "nonmember_rest": _med(valid & ~m50 & ~m100 & ~liquid),
    }
    # per-date median distribution (time-series stability)
    dm = cost.where(valid).median(axis=1).dropna()
    caljson["date_median_bps"] = {
        "p10": round(float(dm.quantile(0.10)), 2),
        "median": round(float(dm.median()), 2),
        "p90": round(float(dm.quantile(0.90)), 2),
        "min": round(float(dm.min()), 2),
        "max": round(float(dm.max()), 2),
    }

    # ---- per-name summary ----
    recent = cost.loc[cost.index >= pd.Timestamp("2024-01-01")]
    rows = []
    for s in cost.columns:
        c = recent[s].dropna()
        if len(c) < 60:
            continue
        tvs = to_f[s].dropna()
        vs = vol_f[s].dropna()
        rows.append({
            "sym": s,
            "cost_med_bps": round(float(c.median()), 2),
            "cost_p10_bps": round(float(c.quantile(0.10)), 2),
            "cost_p90_bps": round(float(c.quantile(0.90)), 2),
            "cost_max_bps": round(float(c.max()), 2),
            "to_med_thb": (round(float(tvs.median() / 1e6), 1)
                           if len(tvs) else None),
            "vol_ann_pct": (round(float(vs.median() * np.sqrt(252) * 100), 1)
                            if len(vs) else None),
            "illiq_med": (float(np.log10(
                illiq_f[s].dropna().median()))
                if illiq_f[s].dropna().size else None),
            "n_days": int(len(c)),
        })
    pname = pd.DataFrame(rows).sort_values("cost_med_bps",
                                           ascending=False)
    pname.to_csv(out / "per_name_costs.csv", index=False)

    # long format for downstream sims
    long = cost.stack().rename("cost_bps").reset_index()
    long.columns = ["date", "sym", "cost_bps"]
    for extra, src in (("illiq", illiq_f), ("vol", vol_f),
                       ("to_med", to_f), ("tv", tv_f)):
        lv = src.stack().rename(extra).reset_index()
        lv.columns = ["date", "sym", extra]
        long = long.merge(lv, on=["date", "sym"], how="left")
    long.to_csv(out / "cost_panel_long.csv.gz", index=False,
                compression="gzip")

    cost.to_pickle(out / "cost_panel.pkl")
    caljson["files"] = {
        "cost_panel": "cost_panel.pkl (date x sym, bps/side)",
        "metrics": "metrics.pkl",
        "long": "cost_panel_long.csv.gz",
        "per_name": "per_name_costs.csv",
    }
    (out / "calibration.json").write_text(
        json.dumps(caljson, indent=1))
    print(json.dumps(caljson["medians"], indent=1))
    print(json.dumps(caljson["date_median_bps"], indent=1))
    print(f"wrote {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
