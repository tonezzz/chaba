#!/usr/bin/env python3
"""USD-pressure / gold-rotation regime screen for Thai large caps.

Idea: set-usd-pressure-rotation (OPS-3354). Exploratory point-in-time
screen, not a production trading model.

Data inputs:
  * Thai stocks and macro series from Yahoo chart API (adjusted closes
    where Yahoo provides them), fetched with urllib.
  * SET index from the lab's data/set.csv when present, extended with
    the current-year siamchart archive.
  * monthly SET foreign-flow archive from data/set-foreign-trade.csv
    when present.

Timing guard: US/global macro series are lagged one trading day before
joining to Thai decision dates because same-date US closes are not known
at the Thai close. Foreign flow is assigned conservatively: month-t flow
is active in month t+2 (the flow_study.py publication-lag analog).

The signed screen convention is adverse-regime support: raw diff is
mean(return|regime)-mean(return|not regime); hypothesis_effect is
-negative- of that diff because the rumor predicts weaker stock returns.
"""
import argparse
import csv
import io
import json
import math
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-screen"}
YEAR_URL = "https://siamchart.com/downloads/set-archive_EOD.zip"

STOCKS = {
    "PTT": "PTT.BK",
    "PTTGC": "PTTGC.BK",
    "IVL": "IVL.BK",
    "PTTEP": "PTTEP.BK",
    "BDMS": "BDMS.BK",
    "CPALL": "CPALL.BK",
    "DELTA": "DELTA.BK",       # reference, not a primary candidate
}
MACRO = {
    "usdthb": "THB=X",
    "dxy": "DX-Y.NYB",
    "gold": "GC=F",
    "us10y": "^TNX",
    "brent": "BZ=F",
}
PETRO = ["PTT", "PTTGC", "PTTEP", "IVL"]


def yahoo(sym, rng="10y"):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?range={rng}&interval=1d&events=history")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        js = json.loads(resp.read().decode())["chart"]
    if js.get("error"):
        raise RuntimeError(f"{sym}: {js['error']}")
    res = js["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    close = adj if adj and any(x is not None for x in adj) else q["close"]
    rows = []
    for t, c in zip(ts, close):
        if c is not None:
            rows.append((pd.Timestamp(datetime.fromtimestamp(t, timezone.utc).date()),
                         float(c)))
    s = pd.Series(dict(rows)).sort_index()
    return s[~s.index.duplicated(keep="last")]


def load_set(data_dir, tmpdir):
    out = None
    p = Path(data_dir) / "set.csv"
    if p.exists():
        out = pd.read_csv(p, parse_dates=["date"]).set_index("date")["close"]
        out = out.astype(float).sort_index()
    # The curated CSV often lags the current year. siamchart's year zip is
    # small enough to fetch per run and carries index rows in the same files.
    try:
        zp = Path(tmpdir) / "set-archive-year.zip"
        if not zp.exists():
            req = urllib.request.Request(YEAR_URL, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as resp:
                zp.write_bytes(resp.read())
        rows = []
        with zipfile.ZipFile(zp) as z:
            for name in z.namelist():
                with z.open(name) as fh:
                    for row in csv.reader(io.TextIOWrapper(fh, encoding="utf-8")):
                        if len(row) >= 6 and row[0] == "SET":
                            d = pd.Timestamp(f"{row[1][:4]}-{row[1][4:6]}-{row[1][6:8]}")
                            rows.append((d, float(row[5])))
        if rows:
            yr = pd.Series(dict(rows)).sort_index()
            out = yr if out is None else pd.concat([out, yr]).sort_index()
            out = out[~out.index.duplicated(keep="last")]
    except Exception as e:
        print(f"warn: siamchart year extension unavailable: {e}")
    if out is None:
        out = yahoo("^SET.BK")
    return out.astype(float)


def load_flow_state(data_dir, idx):
    """Conservative monthly foreign-sell state aligned to trading dates.

    fz12 is computed from trailing-inclusive monthly net intensity. Month-t
    flow becomes active in month t+2, approximating the publication-lagged
    entry convention used by research/flow_study.py.
    """
    p = Path(data_dir) / "set-foreign-trade.csv"
    state = pd.Series(False, index=idx)
    diag = {"available": False, "path": str(p)}
    if not p.exists():
        return state, diag
    f = pd.read_csv(p, parse_dates=["date"]).set_index("date").sort_index()
    buy = f["set_buy_mbath"].astype(float)
    sell = f["set_sell_mbath"].astype(float)
    net_int = (buy - sell) / (buy + sell)
    mu = net_int.rolling(12, min_periods=6).mean()
    sd = net_int.rolling(12, min_periods=6).std(ddof=1)
    fz12 = (net_int - mu) / sd
    active = {}
    for dt, z in fz12.items():
        if not np.isfinite(z):
            continue
        per = (dt.to_period("M") + 2).to_timestamp()
        active[per] = bool(z < -1.5)
    months = idx.to_period("M").to_timestamp()
    state = pd.Series([active.get(pd.Timestamp(m), False) for m in months], index=idx)
    diag.update({
        "available": True,
        "rows": int(len(f)),
        "first": str(f.index[0].date()),
        "last": str(f.index[-1].date()),
        "n_active_months": int(sum(active.values())),
        "lag_convention": "flow month t active in calendar month t+2",
    })
    return state.astype(bool), diag


def cstats(df, sig, outcome):
    x = df[[sig, outcome]].dropna()
    a = x.loc[x[sig], outcome]
    b = x.loc[~x[sig], outcome]
    if len(a) < 3 or len(b) < 3:
        return None
    diff = a.mean() - b.mean()
    se = math.sqrt(a.var() / len(a) + b.var() / len(b))
    return {
        "n_true": int(len(a)), "n_false": int(len(b)),
        "mean_true": float(a.mean()), "mean_false": float(b.mean()),
        "median_true": float(a.median()), "median_false": float(b.median()),
        "hit_true": float((a > 0).mean()), "hit_false": float((b > 0).mean()),
        "diff": float(diff),
        "t_approx": float(diff / se) if se and se > 0 else None,
    }


def nonoverlap_stats(df, sig, outcome, horizon):
    x = df[[sig, outcome]].dropna().iloc[::horizon]
    return cstats(x, sig, outcome)


def split_nonoverlap(df, sig, outcome, horizon):
    x = df[[sig, outcome]].dropna().iloc[::horizon]
    if len(x) < 20:
        return {"available": False}
    half = len(x) // 2
    out = {}
    for label, z in [("first", x.iloc[:half]), ("second", x.iloc[half:])]:
        st = cstats(z, sig, outcome)
        out[label] = None if st is None else {"diff": st["diff"], "t_approx": st["t_approx"], "n_true": st["n_true"]}
    vals = [out[k]["diff"] for k in ("first", "second") if out.get(k)]
    out["adverse_replicates"] = bool(len(vals) == 2 and all(v < 0 for v in vals))
    out["available"] = True
    return out


def build_asset_frame(asset, series, flow_state):
    px = series[asset]
    idx = px.index
    df = pd.DataFrame({"px": px}, index=idx)
    for k in ["set", "usdthb", "dxy", "gold", "us10y", "brent"]:
        ser = series[k] if k == "set" else series[k].shift(1)
        df[k] = ser.reindex(idx, method="ffill")
    for k in ["px", "set", "usdthb", "dxy", "gold", "us10y", "brent"]:
        df[f"{k}_r21"] = df[k].pct_change(21)
        df[f"{k}_r63"] = df[k].pct_change(63)

    # Petro basket diagnostic: EW mean of constituent daily returns, then
    # compounded. It includes the target where applicable; use as a sector
    # context diagnostic, not as a perfect independently tradable control.
    rets = []
    for t in PETRO:
        if t in series:
            rets.append(series[t].pct_change().reindex(idx, method=None))
    if rets:
        pr = pd.concat(rets, axis=1).mean(axis=1, skipna=True)
        df["petro"] = (1 + pr.fillna(0)).cumprod()
    else:
        df["petro"] = np.nan

    # Drop dates before the macro inputs are actually available. Without
    # this, NaN macro comparisons become False and contaminate the
    # "regime not active" control group.
    df = df.dropna(subset=["usdthb_r21", "dxy_r21", "gold_r21", "set_r21"]).copy()
    fs = flow_state.reindex(df.index, fill_value=False)
    df["usd_pressure"] = (df["usdthb_r21"] > 0) & (df["dxy_r21"] > 0)
    df["gold_rotation"] = (df["gold_r21"] > 0) & (df["set_r21"] < 0)
    df["foreign_sell"] = fs.astype(bool)
    df["usd_x_foreign"] = df["usd_pressure"] & df["foreign_sell"]
    for h in (21, 63):
        df[f"abs_fwd{h}"] = df["px"].shift(-h) / df["px"] - 1
        set_fwd = df["set"].shift(-h) / df["set"] - 1
        petro_fwd = df["petro"].shift(-h) / df["petro"] - 1
        df[f"exset_fwd{h}"] = df[f"abs_fwd{h}"] - set_fwd
        df[f"expetro_fwd{h}"] = df[f"abs_fwd{h}"] - petro_fwd
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data", help="lab data dir for set.csv/flow CSV")
    ap.add_argument("--out", required=True)
    ap.add_argument("--end", default=None, help="optional inclusive end date")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory(prefix="usd-pressure-") as td:
        series = {}
        errors = {}
        for k, sym in {**STOCKS, **MACRO}.items():
            try:
                series[k] = yahoo(sym)
            except Exception as e:
                errors[k] = str(e)
                print(f"warn: {k}/{sym} fetch failed: {e}")
        try:
            series["set"] = load_set(args.data, td)
        except Exception as e:
            errors["set"] = str(e)
            raise

        if args.end:
            end = pd.Timestamp(args.end)
            series = {k: s.loc[:end] for k, s in series.items()}
        missing = [k for k in ["set", "usdthb", "dxy", "gold", "brent"] if k not in series]
        if missing:
            raise RuntimeError(f"missing required series: {missing}")

        # Use the intersection-safe stock calendar per asset rather than a
        # single calendar; flow state only needs a superset index.
        all_idx = series["set"].index
        flow_state, flow_diag = load_flow_state(args.data, all_idx)

        cells = []
        for asset in STOCKS:
            if asset not in series:
                continue
            df = build_asset_frame(asset, series, flow_state)
            for sig in ["usd_pressure", "gold_rotation", "foreign_sell", "usd_x_foreign"]:
                for h in (21, 63):
                    for outcome in (f"abs_fwd{h}", f"exset_fwd{h}", f"expetro_fwd{h}"):
                        base = cstats(df, sig, outcome)
                        non = nonoverlap_stats(df, sig, outcome, h)
                        if not base or not non:
                            continue
                        cells.append({
                            "asset": asset, "signal": sig, "horizon": h,
                            "outcome": outcome.replace(f"_fwd{h}", ""),
                            **{f"overlap_{k}": v for k, v in base.items()},
                            **{f"nonoverlap_{k}": v for k, v in non.items()},
                            "split": split_nonoverlap(df, sig, outcome, h),
                        })

        # PTT confound diagnostic: does the USD-pressure effect survive when
        # Brent's own 21d trend is positive vs negative? Small-n diagnostic only.
        oil_diag = []
        if "PTT" in series:
            df = build_asset_frame("PTT", series, flow_state)
            for oil_state, mask in [("brent_up", df["brent_r21"] > 0),
                                    ("brent_down", df["brent_r21"] <= 0)]:
                z = df.loc[mask]
                st = cstats(z, "usd_pressure", "abs_fwd21")
                non = nonoverlap_stats(z, "usd_pressure", "abs_fwd21", 21)
                oil_diag.append({"state": oil_state, "overlap": st, "nonoverlap": non})

        out = {
            "meta": {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "script": "research/usd_pressure_rotation.py",
                "end": args.end,
                "data_end": str(max(s.index[-1] for s in series.values()).date()),
                "stocks": STOCKS,
                "macro": MACRO,
                "timing": "non-SET macro lagged one trading day; decision at Thai close",
                "foreign_flow": flow_diag,
                "errors": errors,
                "caveats": [
                    "exploratory screen; multiple comparisons not decision-grade",
                    "Yahoo adjusted closes may embed feed/corporate-action errors",
                    "foreign-flow state is monthly and conservatively lagged",
                    "petro basket includes the target where applicable",
                ],
            },
            "cells": cells,
            "oil_diag": oil_diag,
        }
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=2))
        print(f"wrote {args.out}: {len(cells)} cells")
        for c in cells:
            if c["asset"] == "PTT" and c["outcome"] in ("abs", "exset") and c["horizon"] == 21:
                print("PTT", c["signal"], c["outcome"],
                      "nonoverlap diff/t", round(c["nonoverlap_diff"] * 100, 2),
                      round(c["nonoverlap_t_approx"] or 0, 2),
                      "nT", c["nonoverlap_n_true"])


if __name__ == "__main__":
    main()
