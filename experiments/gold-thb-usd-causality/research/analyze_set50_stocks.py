#!/usr/bin/env python3
"""SET50 stock-level analysis — OPS-2222 stock-picking path.

Panel built from data/set50_stocks/<T>.csv (fetch_set50_stocks.py,
siamchart full archive + current-year zip) joined to lab series
(data/set50.csv index, usd_thb.csv, xau_usd.csv).

Per stock (last --years, default 10):
  coverage     rows, first/last date, missing days vs SET50 calendar
  corr         pearson of daily returns vs SET50 / USDTHB / XAU
  leadlag      max |corr| of stock ret vs SET50 ret at lags -5..+5
               (negative lag = stock leads index)
  momentum     6m & 12m total return, up-day fraction, lag-1 autocorr
  risk         daily vol (ann.), max drawdown over window
  liquidity    median daily turnover THB = close * volume
  strat        trend-pullback backtest (px>sma200 & r5<=0 enter;
               r5>+3% or px<sma200 exit; 0.15%/side) vs buy-hold

Writes data/set50_stock_analysis.json + prints ranked tables.

Run on tony-dell: .venv/bin/python analyze_set50_stocks.py [--years 10]
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STK = DATA / "set50_stocks"
COST = 0.0015
SPIKE = 0.03


def load_px(fn):
    df = pd.read_csv(fn, parse_dates=["date"]).set_index("date")
    return df["close"].astype(float).sort_index()


def load_all():
    px = {}
    for f in sorted(STK.glob("*.csv")):
        px[f.stem] = load_px(f)
    idx = load_px(DATA / "set50.csv")
    thb = load_px(DATA / "usd_thb.csv")
    xau = load_px(DATA / "xau_usd.csv")
    return px, idx, thb, xau


def trend_backtest(px, start):
    """Same rules as set_backtest A_trend_pullback; returns dict."""
    p = px.loc[px.index >= start]
    if len(p) < 220:
        return None
    sma = p.rolling(200).mean()
    r5 = p.pct_change(5)
    pos, entry, trades = False, None, []
    eq = 1.0
    prev = None
    for d, cp, s in zip(p.index, p.values, sma.values):
        rr = r5.loc[d]
        if np.isnan(rr) or np.isnan(s):
            prev = cp
            continue
        if prev is not None and pos:
            eq *= cp / prev
        if not pos and cp > s and rr <= 0:
            pos, entry = True, cp
            eq *= 1 - COST
        elif pos and (rr > SPIKE or cp < s):
            pnl = cp / entry - 1 - 2 * COST
            eq *= 1 - COST
            trades.append(pnl)
            pos = False
        prev = cp
    yrs = (p.index[-1] - p.index[0]).days / 365.25
    bh = p.iloc[-1] / p.iloc[0] - 1
    rets = p.pct_change().dropna()
    dd = (p / p.cummax() - 1).min()
    return dict(
        strat_ret=round((eq - 1) * 100, 1),
        bh_ret=round(bh * 100, 1),
        n_trades=len(trades),
        win=round(float(np.mean([t > 0 for t in trades])), 2)
        if trades else None,
        vol_ann=round(float(rets.std() * np.sqrt(252) * 100), 1),
        maxdd=round(float(dd * 100), 1),
        up_frac=round(float((rets > 0).mean()), 3),
        ac1=round(float(rets.autocorr(1)), 3))


def leadlag(j, max_lag=5):
    """corr(stock_ret[t], idx_ret[t+k]) on the aligned frame.
    k>0 = stock's return today vs index k days later -> stock leads.
    Same-close daily data: treat nonzero-lag hits as hints only."""
    out = {}
    for k in range(-max_lag, max_lag + 1):
        c = j["s"].corr(j["i"].shift(-k))
        if not np.isnan(c):
            out[k] = round(float(c), 3)
    if not out:
        return None, None
    best_lag = max(out, key=lambda k: abs(out[k]))
    return out[best_lag], best_lag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=float, default=10)
    a = ap.parse_args()
    px, idx, thb, xau = load_all()
    cal = idx.index
    cutoff = cal[-1] - pd.DateOffset(years=a.years)

    idx_ret = idx.pct_change()
    thb_ret = thb.pct_change()
    xau_ret = xau.pct_change()

    results = {}
    for t in sorted(px):
        if t in ("SET", "SET50", "SET100", "SETHD", "MAI"):
            continue
        s = px[t]
        common = s.index.intersection(cal)
        common = common[common >= cutoff]
        if len(common) < 200:
            results[t] = {"error": f"only {len(common)} rows in window"}
            continue
        sp = s.loc[common]
        sret = sp.pct_change()
        iret = idx_ret.reindex(common)
        # align thb/xau returns to stock calendar
        tret = thb_ret.reindex(common, method="ffill")
        xret = xau_ret.reindex(common, method="ffill")

        j = pd.concat([sret.rename("s"), iret.rename("i"),
                       tret.rename("t"), xret.rename("x")], axis=1,
                      sort=False).dropna()
        ll_val, ll_lag = leadlag(j)
        mom6 = sp.iloc[-1] / sp.iloc[-126] - 1 if len(sp) > 126 else np.nan
        mom12 = sp.iloc[-1] / sp.iloc[-252] - 1 if len(sp) > 252 else np.nan
        # liquidity: need volume — reload with volume
        vol = pd.read_csv(STK / f"{t}.csv", parse_dates=["date"]
                          ).set_index("date")
        v = vol["volume"].reindex(common).astype(float)
        turnover = (sp * v).dropna()
        bt = trend_backtest(s, cutoff)
        results[t] = dict(
            n=len(common),
            first=str(common[0].date()), last=str(common[-1].date()),
            corr_set50=round(float(j["s"].corr(j["i"])), 3),
            corr_usdthb=round(float(j["s"].corr(j["t"])), 3),
            corr_xau=round(float(j["s"].corr(j["x"])), 3),
            leadlag_val=ll_val, leadlag_lag=ll_lag,
            mom6m=round(float(mom6), 3) if not np.isnan(mom6) else None,
            mom12m=round(float(mom12), 3) if not np.isnan(mom12) else None,
            med_turnover_thb_m=round(float(turnover.median() / 1e6), 1),
            backtest=bt)

    out = DATA / "set50_stock_analysis.json"
    out.write_text(json.dumps({"years": a.years, "stocks": results},
                              indent=2))

    # ---- printed summary tables ----
    ok = {t: r for t, r in results.items() if "error" not in r}
    print(f"== SET50 stock panel, last {a.years}y "
          f"({cutoff.date()} -> {cal[-1].date()}), {len(ok)} stocks ==")

    def table(rows, key, n=12, rev=False):
        rows = sorted(rows, key=lambda r: r[key] if r[key] is not None
                      else -9e9, reverse=rev)
        print(f"\n-- top {n} by {key} {'(asc)' if rev else ''}")
        for r in rows[:n]:
            print("   %-7s %s=%s" % (r["t"], key, r[key]))

    flat = []
    for t, r in ok.items():
        bt = r["backtest"] or {}
        flat.append(dict(t=t, corr=r["corr_set50"],
                         corr_thb=r["corr_usdthb"], ll=r["leadlag_val"],
                         ll_lag=r["leadlag_lag"], mom6=r["mom6m"],
                         mom12=r["mom12m"], mturn=r["med_turnover_thb_m"],
                         sret=bt.get("strat_ret"), bh=bt.get("bh_ret"),
                         win=bt.get("win"), vol=bt.get("vol_ann"),
                         dd=bt.get("maxdd"), up=bt.get("up_frac"),
                         ac1=bt.get("ac1"), ntr=bt.get("n_trades")))
    for r in flat:
        r["excess"] = round((r["sret"] or 0) - (r["bh"] or 0), 1)

    print("\n-- excess return of trend strat vs buy-hold (last "
          f"{a.years}y), min 5 trades --")
        # (indented block continues below)
    good = [r for r in flat if (r["ntr"] or 0) >= 5]
    for r in sorted(good, key=lambda r: r["excess"], reverse=True)[:15]:
        print("   %-7s strat=%6.1f%% bh=%6.1f%% xs=%+6.1f%% n=%2d win=%s "
              "vol=%s dd=%s" % (r["t"], r["sret"], r["bh"], r["excess"],
                                r["ntr"], r["win"], r["vol"], r["dd"]))
    print("\n-- worst excess --")
    for r in sorted(good, key=lambda r: r["excess"])[:8]:
        print("   %-7s strat=%6.1f%% bh=%6.1f%% xs=%+6.1f%% n=%2d" %
              (r["t"], r["sret"], r["bh"], r["excess"], r["ntr"]))

    print("\n-- lowest corr to SET50 (diversifiers) --")
    for r in sorted(flat, key=lambda r: r["corr"])[:10]:
        print("   %-7s corr=%.2f corr_thb=%.2f mom6=%s mturn=%sM" %
              (r["t"], r["corr"], r["corr_thb"], r["mom6"], r["mturn"]))
    print("\n-- strongest leadlag vs SET50 (|corr|, lag!=0) --")
    llr = [r for r in flat if r["ll"] is not None and r["ll_lag"] != 0]
    for r in sorted(llr, key=lambda r: abs(r["ll"]), reverse=True)[:10]:
        print("   %-7s ll=%+.3f @lag%+d corr=%.2f" %
              (r["t"], r["ll"], r["ll_lag"], r["corr"]))
    print("\n-- highest 6m momentum --")
    for r in sorted([r for r in flat if r["mom6"] is not None],
                    key=lambda r: r["mom6"], reverse=True)[:10]:
        print("   %-7s mom6=%+.1f%% mom12=%+.1f%% corr=%.2f mturn=%sM" %
              (r["t"], r["mom6"] * 100, (r["mom12"] or 0) * 100,
               r["corr"], r["mturn"]))
    print("\n-- most liquid (median THB mn/day) --")
    for r in sorted(flat, key=lambda r: r["mturn"] or 0,
                    reverse=True)[:10]:
        print("   %-7s %8.0fM  corr=%.2f mom6=%s" %
              (r["t"], r["mturn"], r["corr"], r["mom6"]))
    errs = {t: r for t, r in results.items() if "error" in r}
    if errs:
        print("\n-- skipped --")
        for t, r in errs.items():
            print(f"   {t}: {r['error']}")
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
