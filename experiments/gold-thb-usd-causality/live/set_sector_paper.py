#!/usr/bin/env python3
"""SET sector-rotation paper ledger — pilot for card
set-sector-rotation-eval (2026-12-14).

Mark-only monthly ledger for the surviving eval variant: fine-level
SET sector (industry-group) momentum, top-tercile equal weight, with an
optional SET trailing-6m regime gate (hold flat when the market is not
in an uptrend — the H2 interaction that doubled the spread in-sample).

This is NOT a tradable instrument ledger: weights are at SECTOR level
(EW across the top-tercile groups' PIT member stocks would be the
implementation); turnover cost is approximated at group level with the
same 0.15% x |dw| convention as set_factor_paper.py. It exists to
accumulate forward OOS evidence cheaply — rerun monthly.

Rules (must match research/set_sector_rotation.py exactly):
  score   : mom12 = prod(1+r)-1 over trailing 12 monthly group returns
  groups  : fine level = set.or.th `sector` code (~15 usable groups)
  pick    : top tercile of groups by score each month-end (>=6 groups)
  gate    : --regime6m -> flat month when SET trailing-6m return <= 0
  cost    : COST x sum|dw| on group weights at each rebalance
  bench   : SET index buy-hold + EW-all-PIT-members monthly

Run (on tony-dell):
  .venv/bin/python live/set_sector_paper.py --from 2007-01-01 \
      --tag sector-mom12 --regime6m
  .venv/bin/python live/set_sector_paper.py --from 2026-12-14 \
      --tag sector-mom12-oos --regime6m   # forward-only rows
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
import set_sector_rotation as sr       # noqa: E402

COST = sr.COST


def tercile_top(sig):
    s = sig.dropna().sort_values(ascending=False)
    if len(s) < 6:
        return []
    k = max(1, int(round(len(s) / 3)))
    return list(s.index[:k])


def _px_at_or_before(px, d):
    i = px.index.searchsorted(d, side="right") - 1
    return px.iloc[i] if i >= 0 else np.nan


def series_ret_over(px, d, dn):
    """Close-to-close return of `px` over (d, dn]; NaN if px has no
    observation at-or-before d (same convention as the flat-regime
    defensive eval, research/set_flat_regime_defensive.py)."""
    p0, p1 = _px_at_or_before(px, d), _px_at_or_before(px, dn)
    if not (np.isfinite(p0) and np.isfinite(p1)) or p0 == 0:
        return np.nan
    return float(p1 / p0 - 1)


def load_sleeve(data, name):
    """Resolve --flat-sleeve to a price/TR index series for monthly
    marks. Only sleeves whose inputs live in data/ are supported;
    cash-rate sleeves need the harvested BOT tables (see
    docs/reports/set-flat-regime-defensive-2026-12-18.md)."""
    def lab_csv(fn):
        return pd.read_csv(data / fn, parse_dates=["date"]) \
            .set_index("date")["close"].astype(float).sort_index()

    if name == "none":
        return None
    if name == "gold_usd":
        return lab_csv("xau_usd_spliced.csv")
    if name == "gold_thb":
        xau = lab_csv("xau_usd_spliced.csv")
        fx = lab_csv("usd_thb_extended.csv")
        fx = fx.reindex(fx.index.union(xau.index)).ffill() \
            .reindex(xau.index).ffill()
        return (xau * fx).dropna()
    if name == "sethd":
        return lab_csv("sethd.csv")
    if name == "mai":
        return lab_csv("mai.csv")
    if name == "usd_carry":
        # long USD vs THB: USDTHB FX return + USD cash yield (EFFR,
        # ACT/360 daily accrual). tri_t = (fx_t/fx_0) * prod(1+e_i).
        fx = lab_csv("usd_thb_extended.csv")
        effr = lab_csv("fred_EFFR.csv") / 36000.0  # ann pct -> /day dec
        effr = effr.reindex(fx.index.union(effr.index)).ffill() \
            .reindex(fx.index).ffill()
        return (fx / fx.iloc[0]) * (1 + effr).cumprod()
    raise ValueError(f"unknown flat sleeve {name}")


def run(G, ew_all, bench, me, start, end, score_lookback=12,
        regime6m=False, sleeve=None):
    """Monthly mark-only ledger rows for top-tercile sector momentum.

    `sleeve`: optional price/TR index held during FLAT (regime-down)
    months in place of literal cash — candidate overlay from
    research/set_flat_regime_defensive.py. Costs: the sector-weight
    turnover convention is unchanged; the flat leg adds one unit of
    |dw| per flat-boundary crossing (sell sectors AND buy sleeve),
    same 0.15% x |dw| convention."""
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1
    eq = beq = eweq = 1.0
    prev_w = {}
    prev_sw = 0.0
    rows = []
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < pd.Timestamp(start) or d > pd.Timestamp(end):
            continue
        sig = sr.momentum(G, d, score_lookback)
        top = tercile_top(sig) if sig is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        invest = bool(top) and (regime_up or not regime6m)
        w = {g: 1.0 / len(top) for g in top} if invest else {}
        to = sum(abs(w.get(g, 0.0) - prev_w.get(g, 0.0))
                 for g in set(w) | set(prev_w))
        # flat-leg sleeve: weight 1 while flat & sleeve has a mark,
        # else 0 (literal cash). Earned over (d, dn] below.
        sw = 0.0
        sret = 0.0
        if sleeve is not None and not invest:
            sret = series_ret_over(sleeve, d, dn)
            if np.isfinite(sret):
                sw = 1.0
            else:
                sret = 0.0
        eq *= 1 - COST * (to + abs(sw - prev_sw))
        prev_w = w
        prev_sw = sw
        # realized next-month group returns (known at dn)
        nxt = G.loc[dn]
        vals = [nxt[g] for g in top if np.isfinite(nxt.get(g, np.nan))]
        port_r = float(np.mean(vals)) if invest and vals else sret
        eq *= 1 + port_r
        beq *= 1 + float(bench.loc[dn] / bench.loc[d] - 1)
        ewv = ew_all.get(dn, np.nan)
        eweq *= 1 + (float(ewv) if np.isfinite(ewv) else 0.0)
        rows.append(dict(
            date=str(d.date()), earn_month=str(dn.date()),
            regime_up=int(regime_up), invested=int(invest),
            n_groups=len(top), groups="|".join(top),
            port_ret_mo=round(port_r, 6), turnover=round(to, 4),
            sleeve_w=sw, sleeve_ret_mo=round(sret, 6),
            eq=round(eq, 6), bench_eq=round(beq, 6),
            ew_eq=round(eweq, 6)))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--score", type=int, default=12,
                    help="momentum lookback in months (default 12)")
    ap.add_argument("--regime6m", action="store_true",
                    help="flat months when SET trailing-6m <= 0")
    ap.add_argument("--flat-sleeve", default="none",
                    choices=["none", "gold_usd", "gold_thb", "sethd",
                             "mai", "usd_carry"],
                    help="defensive sleeve held during FLAT months "
                         "(candidate overlay — see "
                         "docs/reports/set-flat-regime-defensive-"
                         "2026-12-18.md); 'none' = literal cash")
    ap.add_argument("--tag", default="sector-mom12")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    a = ap.parse_args()
    data = Path(a.data)

    sectors = {}
    sec_file = data / a.sectors
    if not sec_file.exists():
        sys.exit(f"missing {sec_file} — run live/fetch_set_sectors.py")
    for _, r in pd.read_csv(sec_file).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}

    uni = sr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]
    G, cnt, R = sr.build_group_returns(
        P, L, uni, sectors, "sector", me, 2)
    ew_all = sr.ew_all_monthly(R, uni, me)

    sleeve = load_sleeve(data, a.flat_sleeve)
    led = run(G, ew_all, bench, me, a.start,
              a.end or str(me[-1].date()),
              score_lookback=a.score, regime6m=a.regime6m,
              sleeve=sleeve)
    if led.empty:
        print(json.dumps({"tag": a.tag, "note": "no rows"}))
        return
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = f"{a.tag}_mom{a.score}" + ("_regime6m" if a.regime6m else "")
    if a.flat_sleeve != "none":
        suffix += f"_flat-{a.flat_sleeve}"
    led.to_csv(OUT / f"ledger_sector_{suffix}.csv", index=False)
    eqs = led["eq"].astype(float)
    dr = eqs.pct_change().dropna()
    yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    s = {
        "strategy": "fine-sector mom%d top-tercile EW, mark-only "
                    "sector-level weights" % a.score,
        "regime6m_gate": bool(a.regime6m),
        "flat_sleeve": a.flat_sleeve,
        "cost": COST, "window": [led["date"].iloc[0],
                                 led["earn_month"].iloc[-1]],
        "n_months": int(len(led)),
        "invested_months": int(led["invested"].sum()),
        "total_ret_pct": round((eqs.iloc[-1] - 1) * 100, 2),
        "cagr_pct": round((eqs.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eqs / eqs.cummax() - 1).min()) * 100, 2),
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1] / led["bench_eq"].iloc[0] - 1) * 100, 2),
        "ew_ret_pct": round(float(
            led["ew_eq"].iloc[-1] / led["ew_eq"].iloc[0] - 1) * 100, 2),
        "tag": a.tag,
    }
    with open(OUT / f"summary_sector_{suffix}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
