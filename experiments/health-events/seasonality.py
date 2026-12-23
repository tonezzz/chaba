#!/usr/bin/env python3
"""Dengue-seasonality test for the health-event study.

Question (card task 4): is there a predictable May-Oct admission beta —
do hospital names earn abnormal returns during dengue season vs off-season?

Method:
  - daily log returns on close (siamchart, no adjclose — disclosed)
  - per-name OLS beta vs SET over the FULL sample (single beta; the
    seasonality question is about mean AR, not beta drift)
  - daily abnormal return AR_d = r_stock - (alpha + beta*r_SET)
  - for each year: seasonal CAR = sum(AR) over May 1 .. Oct 31
    (trading days inside window); off-season CAR = Nov 1 .. Apr 30
    (spanning year boundary: Nov Y-1 .. Apr Y attributed to year Y)
  - high-dengue years flag: BoE suspected-case totals >100k
    (2015,2016,2019,2023,2024,2025-partial)
  - pooled OLS: AR ~ name + year FE + high_dengue*season interaction
    reported as mean seasonal-minus-offseason AR per name.

Outputs:
  data/seasonality_yearly.csv   per (ticker, year): seas_car, off_car
  data/seasonality_summary.json pooled stats for the report
Run: ../../.venv/bin/python seasonality.py
"""
import json, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
PDIR = os.path.join(ROOT, "data", "set_stocks")
OUT = os.path.join(ROOT, "data")
TICKERS = ["PR9", "CHG", "BDMS", "BCH"]
MARKET = "SET"
HIGH_DENGUE = {2015, 2016, 2019, 2023, 2024}  # >100k suspected cases


def adjust_splits(close):
    c = close.astype(float).copy()
    r = np.log(c[1:] / c[:-1])
    jumps = np.where(np.abs(r) > 0.5)[0]
    for j in jumps[::-1]:
        f = c[j + 1] / c[j]
        c[:j + 1] *= f
    return c


def load(t):
    df = pd.read_csv(os.path.join(PDIR, t + ".csv"), parse_dates=["date"])
    df = df.dropna(subset=["close"]).sort_values("date")
    df["close"] = adjust_splits(df["close"].values)
    df["ret"] = np.log(df["close"] / df["close"].shift(1))
    return df.set_index("date")


def main():
    mkt = load(MARKET)[["ret"]].rename(columns={"ret": "mret"})
    rows = []
    pooled = []
    for t in TICKERS:
        df = load(t).join(mkt, how="inner").dropna(subset=["ret", "mret"])
        x, y = df["mret"].values, df["ret"].values
        b, a = np.polyfit(x, y, 1)
        df["ar"] = df["ret"] - (a + b * df["mret"])
        df["yr"] = df.index.year
        df["mo"] = df.index.month
        yr, mo = df["yr"], df["mo"]
        # seasonal window May-Oct of calendar year
        seas = df[(mo >= 5) & (mo <= 10)]
        # off-season: Nov-Dec of Y-1 plus Jan-Apr of Y -> attribute to Y
        off = df[((mo >= 11) | (mo <= 4))]
        # build per-year seasonal CAR
        seas_car = seas.groupby("yr")["ar"].sum()
        # off-season for year Y = Nov(Y-1)..Apr(Y): compute by shifting
        off["off_year"] = np.where(off.index.month >= 11,
                                   off.index.year + 1,
                                   off.index.year)
        off_car = off.groupby("off_year")["ar"].sum()
        for y in sorted(set(seas_car.index) | set(off_car.index)):
            sc = seas_car.get(y, np.nan)
            oc = off_car.get(y, np.nan)
            rows.append({"ticker": t, "year": int(y),
                         "seas_car": sc, "off_car": oc,
                         "diff": (sc - oc) if
                         np.isfinite(sc) and np.isfinite(oc) else np.nan,
                         "high_dengue": int(y in HIGH_DENGUE)})
            # pooled daily obs: season flag per row
        df2 = df.copy()
        df2["season"] = ((mo >= 5) & (mo <= 10)).astype(int)
        df2["year"] = yr
        df2["ticker"] = t
        pooled.append(df2[["ar", "season", "year", "ticker"]])
    ydf = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    ydf.to_csv(os.path.join(OUT, "seasonality_yearly.csv"), index=False)

    pdf = pd.concat(pooled)
    pdf = pdf[(pdf["year"] >= 2015) & (pdf["year"] <= 2026)]
    summ = {}
    for t in TICKERS:
        g = pdf[pdf["ticker"] == t]
        seas = g[g["season"] == 1]["ar"]
        off = g[g["season"] == 0]["ar"]
        # Welch t
        from scipy import stats
        tt = stats.ttest_ind(seas, off, equal_var=False)
        summ[t] = {
            "mean_daily_ar_season_pct": float(seas.mean() * 100),
            "mean_daily_ar_off_pct": float(off.mean() * 100),
            "seasonal_lift_pct_yr": float(
                (seas.mean() - off.mean()) * 126),  # ~126 trading days May-Oct
            "n_season_days": int(len(seas)),
            "welch_t": float(tt.statistic),
            "welch_p": float(tt.pvalue),
        }
    # high-dengue-year seasonal CAR means per ticker
    hd = {}
    for t in TICKERS:
        g = ydf[(ydf["ticker"] == t) & ydf["diff"].notna()]
        hd[t] = {
            "mean_diff_all": float(g["diff"].mean()),
            "mean_diff_high_dengue": float(
                g[g["high_dengue"] == 1]["diff"].mean()),
            "mean_diff_normal": float(
                g[g["high_dengue"] == 0]["diff"].mean()),
            "n_years": int(len(g)),
        }
    json.dump({"daily_ar_stats": summ, "yearly_season_diff": hd,
               "note": "AR = stock logret - (alpha+beta*SET logret), "
                       "beta per name on full sample; season=May-Oct"},
              open(os.path.join(OUT, "seasonality_summary.json"), "w"),
              indent=2)
    print(ydf.pivot_table(index="year", columns="ticker",
                          values="diff").round(3).to_string())
    print(json.dumps({"daily": summ, "yearly": hd}, indent=1))


if __name__ == "__main__":
    main()
