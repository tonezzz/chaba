#!/usr/bin/env python3
"""Activity regression: does monthly FDI-announcement ACTIVITY predict
next-month sector-basket returns?

TH primary (card spec: same monthly harness as OPS-2369/2446):
  - basket monthly return = close at last TRADING day of month /
    prior month-end - 1 (month_ends = last trading day per month —
    NOT calendar month-end, the documented pitfall).
  - activity(m) per basket = count of catalog events mapping to that
    basket with event month == m, plus log1p(sum value_thb).
  - regression: r_basket(m+1) ~ activity(m); Pearson r, Spearman rho,
    OLS slope + t. Also pooled across baskets.
  - outbound events included with direction flag; sensitivity run
    excludes them.

US pilot: same harness on ETF baskets (n_events=9 -> disclosed as
underpowered).

Outputs: data/activity_regression_{mkt}.json + printed table.
Run: .venv/bin/python activity_regression.py [th|us|all]
"""
import json, os, sys, math
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import event_study as es  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "data")


def month_ends(idx):
    d = pd.DatetimeIndex(np.asarray(idx))
    per = d.to_period("M")
    s = pd.Series(d, index=per)
    return pd.DatetimeIndex(s.groupby(level=0).max().values)


def basket_monthly_returns(px_panel, bench):
    """px_panel: Series of daily basket log returns on bench calendar.
    Returns monthly simple returns indexed by month-end date."""
    # basket price index from log returns, anchored at 1
    r = px_panel.fillna(0.0)
    idx_px = (1 + r).cumprod()
    cal_dates = bench["date"]
    px_on_cal = idx_px.reindex(cal_dates.values)
    me = month_ends(cal_dates)
    px_me = px_on_cal.reindex(me).ffill()
    return px_me.pct_change().dropna()


def activity_frame(events, mkt, baskets):
    """DataFrame index=month-period, columns=basket -> count; plus
    _value -> log1p(sum value_thb)."""
    recs = []
    for e in events:
        em = pd.Timestamp(e["date"]).to_period("M")
        for b in es.event_baskets(e, mkt):
            if b in baskets:
                recs.append({"month": em, "basket": b,
                             "v": e.get("value_thb") or 0.0,
                             "dir": e["direction"]})
    if not recs:
        return pd.DataFrame(), pd.DataFrame()
    df = pd.DataFrame(recs)
    cnt = df.pivot_table(index="month", columns="basket",
                         values="dir", aggfunc="count").fillna(0)
    val = df.assign(lv=np.log1p(df["v"])).pivot_table(
        index="month", columns="basket", values="lv",
        aggfunc="sum").fillna(0)
    cnt_in = df[df.dir == "inbound"].pivot_table(
        index="month", columns="basket", values="dir",
        aggfunc="count").reindex(cnt.index).fillna(0)
    for b in baskets:
        if b not in cnt.columns:
            cnt[b] = 0
            val[b] = 0.0
            cnt_in[b] = 0
    return cnt[list(baskets)], val[list(baskets)], cnt_in[list(baskets)]


def ols(y, x):
    m = np.isfinite(y) & np.isfinite(x)
    y, x = np.asarray(y)[m], np.asarray(x)[m]
    n = len(y)
    if n < 12 or np.std(x) == 0:
        return {"n": int(n), "pearson": None, "spearman": None,
                "slope": None, "t": None}
    r = float(np.corrcoef(x, y)[0, 1])
    rx = pd.Series(x).rank().values
    ry = pd.Series(y).rank().values
    rho = float(np.corrcoef(rx, ry)[0, 1])
    X = np.column_stack([np.ones(n), x])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    s2 = float(resid @ resid) / (n - 2)
    se = math.sqrt(s2 * np.linalg.inv(X.T @ X)[1, 1])
    return {"n": int(n), "pearson": r, "spearman": rho,
            "slope": float(beta[1]),
            "t": float(beta[1] / se) if se else None}


def run(mkt):
    cat = os.path.join(ROOT, "catalog", f"events_{mkt}.jsonl")
    events = [json.loads(l) for l in open(cat) if l.strip()]
    bench, panels = es.build_panels(mkt)
    bench = bench.reset_index(drop=True)
    baskets = list(panels.keys())
    # monthly returns per basket
    mrets = {b: basket_monthly_returns(panels[b], bench)
             for b in baskets}
    allyears = sorted(set().union(*[set(s.index.to_period("M"))
                                    for s in mrets.values()]))
    # activity
    cnt, val, cnt_in = activity_frame(events, mkt, baskets)
    # regression window: catalog coverage +/- 6m buffer. Months inside
    # the window with no events are genuine quiet months; months outside
    # are excluded because collectors were not yet live (pre-catalog
    # history would falsely read as zero activity).
    if len(cnt.index):
        lo, hi = cnt.index.min() - 6, cnt.index.max() + 6
        win = pd.period_range(lo, hi, freq="M")
    else:
        win = pd.PeriodIndex([], freq="M")
    cnt = cnt.reindex(win).fillna(0.0)
    val = val.reindex(win).fillna(0.0)
    cnt_in = cnt_in.reindex(win).fillna(0.0)
    out = {"market": mkt.upper(), "n_events": len(events),
           "window": [str(min(allyears)), str(max(allyears))],
           "reg_window": [str(win.min()), str(win.max())],
           "baskets": {}, "pooled": {}}
    pool_x, pool_y = [], []
    for b in baskets:
        mr = mrets[b]
        mr_per = mr.index.to_period("M")
        # align activity months to return months; next-month return
        rows = []
        for per in win:
            nxt = per + 1
            locs = mr_per == nxt
            if not locs.any():
                continue
            rows.append({"act": cnt.loc[per, b],
                         "actv": val.loc[per, b],
                         "act_in": cnt_in.loc[per, b],
                         "r_next": float(mr[locs].iloc[0])})
        if not rows:
            continue
        d = pd.DataFrame(rows)
        st_cnt = ols(d.r_next.values, d.act.values)
        st_val = ols(d.r_next.values, d.actv.values)
        st_in = ols(d.r_next.values, d.act_in.values)
        out["baskets"][b] = {"count": st_cnt, "log_value": st_val,
                             "inbound_only": st_in,
                             "n_active_months": int((d.act > 0).sum()),
                             "mean_next_ret_active":
                                 float(d[d.act > 0].r_next.mean())
                                 if (d.act > 0).any() else None,
                             "mean_next_ret_quiet":
                                 float(d[d.act == 0].r_next.mean())
                                 if (d.act == 0).any() else None}
        pool_x += list(d.act.values)
        pool_y += list(d.r_next.values)
    if pool_x:
        out["pooled"] = {"count_all_baskets": ols(np.array(pool_y),
                                                  np.array(pool_x))}
    json.dump(out, open(os.path.join(OUT,
                                     f"activity_regression_{mkt}.json"),
                        "w"), indent=1, default=str)
    print(f"[{mkt}] activity regression over "
          f"{out['window'][0]}..{out['window'][1]}")
    for b, s in out["baskets"].items():
        c = s["count"]
        print(f"  {b:14s} act_months={s['n_active_months']:2d} "
              f"pearson={c['pearson'] if c['pearson'] is None else round(c['pearson'],3)} "
              f"t={c['t'] if c['t'] is None else round(c['t'],2)} "
              f"ret|active={s['mean_next_ret_active'] and round(s['mean_next_ret_active']*100,2)}% "
              f"ret|quiet={s['mean_next_ret_quiet'] and round(s['mean_next_ret_quiet']*100,2)}%")
    p = out["pooled"].get("count_all_baskets", {})
    print(f"  POOLED n={p.get('n')} pearson={p.get('pearson') and round(p['pearson'],3)} t={p.get('t') and round(p['t'],2)}")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    for m in (["th", "us"] if which == "all" else [which]):
        run(m)
