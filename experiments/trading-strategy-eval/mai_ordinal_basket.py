#!/usr/bin/env python3
"""MAI ordinal-grammar -> PIT small-cap basket sim (card
edge-exhaust-mai-ordinal-basket, OPS-2622; follow-up to OPS-2562
tradable mapping and OPS-2578 ordinal-grammar screen).

Question: do the two MAI index-level ordinal phenomena survive when
"trade MAI" becomes "hold the PIT small-cap basket" with realistic
per-name costs?

Phenomena (a=3 letters, n=3, pattern strings newest-first exactly as
ordinal_grammar.py emits them):
  A) pattern '100' end  = let[t]=1, let[t-1]=0, let[t-2]=0
     (mid-bucket day after two bottom-tercile days — "post-drop-stall")
     -> go FLAT for next 20 trading days.
  B) up-letter runs     = let[t]=2 and let[t-1]=2 ('2' repeated >=2)
     -> LONG basket for next h trading days, h in {1,3,5}.
     Secondary variant: the exact FDR-passing cited patterns
     {'221','211','212'} (newest-first) -> LONG h days.

Basket = OPS-2562 tradable mapping, upgraded to TR prices:
  EW basket of PIT SET100-minus-SET50 members at each month-end
  (BoP membership via set_constituents.members_on), liveness <=45d,
  trailing-252d median turnover >= 25M THB/day, monthly rebalance.
  Prices = tr_close (total-return build 2026-12-15); turnover floor
  still uses raw close*volume. Same day-coverage quirk as
  /tmp/mai_tradable.py: month-end days themselves earn 0.

Costs: per-name per-date cost-model-v2 panel (data/cost-model-v2/
cost_panel.pkl, bps/side) when present; else flat 15bps/side.
--cost-scales runs gross / 1x / 2x.

Benchmarks: always-long basket, MAI dual-mom LONG/FLAT (canonical
set_paper_trade rules mapped to the basket, same as OPS-2562), and
the same exposures applied to the MAI index itself (gross, not
tradable — mirage reference).

Run (on tony-dell):
  ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
    experiments/trading-strategy-eval/mai_ordinal_basket.py \
    --lab ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality \
    --cost-panel data/cost-model-v2 \
    --out ../../docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.json
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

Z_WIN = 252
MIN_TO = 25e6          # THB/day median turnover floor (OPS-2562)
LIVE_DAYS = 45
FLAT_COST = 0.0015     # fallback per-side fraction (=15bps)
FLAT_BPS = 15.0
START = "2016-01-01"   # OPS-2562 window


# ---------------------------------------------------------------- letters
def letters_for(r: pd.Series, a: int = 3) -> np.ndarray:
    """Exact replica of ordinal_grammar.py::letters_for — trailing-252d
    z-score of daily log returns into equal-probability Gaussian
    buckets. Letter known at close of the return day (mu/sd shifted
    one day -> no lookahead)."""
    mu = r.rolling(Z_WIN, min_periods=Z_WIN).mean().shift(1)
    sd = r.rolling(Z_WIN, min_periods=Z_WIN).std().shift(1)
    z = (r - mu) / sd.replace(0, np.nan)
    from scipy.stats import norm
    qs = norm.ppf(np.linspace(0, 1, a + 1)[1:-1])
    let = np.digitize(z.values, qs)
    let[np.isnan(z.values)] = -1
    return let.astype(int)


def trigger_masks(let: np.ndarray):
    """Boolean trigger arrays aligned to let (len T). A trigger at
    position t completes at the close of r.index[t]."""
    T = len(let)
    valid = let >= 0
    trig_100 = np.zeros(T, bool)      # '100' newest-first: 1,0,0
    trig_run2 = np.zeros(T, bool)     # trailing run of '2' >= 2
    trig_cited = np.zeros(T, bool)    # {'221','211','212'} newest-first
    for t in range(2, T):
        if not (valid[t] and valid[t - 1] and valid[t - 2]):
            continue
        a, b, c = let[t], let[t - 1], let[t - 2]
        if a == 1 and b == 0 and c == 0:
            trig_100[t] = True
        if a == 2 and b == 2:
            trig_run2[t] = True
        if (a, b, c) in ((2, 2, 1), (2, 1, 1), (2, 1, 2)):
            trig_cited[t] = True
    return trig_100, trig_run2, trig_cited


# ------------------------------------------------------------------ data
def load_tr_panel(data: Path, bench_csv: str):
    """TR close panel + raw-close*volume turnover panel, reindexed to
    the bench calendar — mirrors sf.load() but px=tr_close."""
    STK = data / "set_pit_stocks_tr"
    px, tv = {}, {}
    last_raw = {}
    for f in sorted(STK.glob("*.csv")):
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        if df.empty:
            continue
        px[f.stem] = df["tr_close"].astype(float) \
            if "tr_close" in df.columns else df["close"].astype(float)
        if "volume" in df.columns:
            tv[f.stem] = (df["close"].astype(float)
                          * df["volume"].astype(float)) \
                .replace([np.inf, -np.inf], np.nan).dropna()
        last_raw[f.stem] = df.index[-1]
    P = pd.DataFrame(px).sort_index()
    bench = pd.read_csv(data / bench_csv, parse_dates=["date"])
    bench = bench.set_index("date")["close"].astype(float).sort_index()
    cal = bench.index
    P = P.reindex(cal, method="ffill")
    T = pd.DataFrame(tv).sort_index() if tv else None
    L = None
    if T is not None:
        L = T.rolling(252, min_periods=126).median() \
            .reindex(cal, method="ffill").reindex(columns=P.columns)
    return P, bench, L, last_raw


def build_elig(P, L, last_raw, month_ends):
    """elig[m] = EW-eligible tickers for the period after month-end m:
    PIT SET100-SET50 members, live (<=45d since last raw row),
    trailing median turnover >= MIN_TO."""
    import set_constituents as sc  # from lab live dir on sys.path
    elig = {}
    for m in month_ends:
        ds = str(m.date())
        s100 = set(sc.members_on("SET100", ds))
        s50 = set(sc.members_on("SET50", ds))
        small = s100 - s50
        med_to = L.loc[:m].iloc[-1] if L is not None else None
        keep = []
        for t in small:
            if t not in P.columns:
                continue
            ld = last_raw.get(t)
            if ld is None or (m - ld).days > LIVE_DAYS:
                continue
            if med_to is not None:
                v = med_to.get(t)
                if v is None or (isinstance(v, float)
                                 and np.isnan(v)) or v < MIN_TO:
                    continue
            keep.append(t)
        elig[m] = sorted(keep)
    return elig


def basket_returns(P, elig, month_ends):
    """OPS-2562 day-coverage convention: cohort elig[m] earns on days
    strictly between m and the next month-end; month-end days earn 0."""
    R = P.pct_change()
    basket_ret = pd.Series(np.nan, index=P.index)
    for i, m in enumerate(month_ends):
        nxt = month_ends[i + 1] if i + 1 < len(month_ends) \
            else P.index[-1] + pd.Timedelta(days=1)
        tick = elig[m]
        if not tick:
            continue
        sub = R.loc[(R.index > m) & (R.index < nxt), tick]
        basket_ret.loc[sub.index] = sub.mean(axis=1, skipna=True)
    return basket_ret.fillna(0.0)


# ------------------------------------------------------------- exposures
def exposure_from_triggers(cal: pd.DatetimeIndex, trig_dates,
                           horizon: int):
    """E[d]=1 for the `horizon` trading days AFTER each trigger date
    (trigger known at that date's close -> first earning day is the
    next trading day)."""
    E = np.zeros(len(cal), dtype=float)
    pos = np.searchsorted(cal.values, np.array(
        [np.datetime64(d) for d in trig_dates]), side="right")
    for p in pos:
        E[p:min(p + horizon, len(E))] = 1.0
    return pd.Series(E, index=cal)


def clip_start(E, start_ts):
    return E.where(E.index >= start_ts, 0.0)


# ----------------------------------------------------------------- costs
class CostLookup:
    """Per-name per-date cost in fraction-of-notional per side.
    Panel = cost-model-v2 bps/side; fallback = day cross-sectional
    median, then FLAT_BPS."""

    def __init__(self, panel: pd.DataFrame | None, cal: pd.DatetimeIndex):
        if panel is not None:
            self.panel = panel.reindex(cal, method="ffill")
            self.day_med = self.panel.median(axis=1)
        else:
            self.panel = None
            self.day_med = pd.Series(FLAT_BPS, index=cal)

    def frac(self, d, names) -> float:
        """Mean per-name cost fraction for an EW trade into `names`."""
        if not names:
            return 0.0
        if self.panel is None:
            return FLAT_COST
        row = self.panel.loc[d] if d in self.panel.index else None
        if row is None:
            # nearest prior panel date
            prior = self.panel.index[self.panel.index < d]
            row = self.panel.loc[prior[-1]] if len(prior) else None
        if row is None:
            return FLAT_COST
        v = row.reindex(names)
        med = self.day_med.get(d, FLAT_BPS)
        bps = v.fillna(med).fillna(FLAT_BPS).values
        return float(np.mean(bps) / 1e4)

    def turnover_frac(self, d, delta_w: pd.Series) -> float:
        """Sum |dw_n| * cost_n for a rebalance weight change."""
        if self.panel is None:
            return FLAT_COST * float(delta_w.abs().sum())
        row = self.panel.loc[d] if d in self.panel.index else None
        if row is None:
            prior = self.panel.index[self.panel.index < d]
            row = self.panel.loc[prior[-1]] if len(prior) else None
        if row is None:
            return FLAT_COST * float(delta_w.abs().sum())
        names = delta_w.index
        v = row.reindex(names)
        med = self.day_med.get(d, FLAT_BPS)
        bps = v.fillna(med).fillna(FLAT_BPS).values / 1e4
        return float((delta_w.abs().values * bps).sum())


# ------------------------------------------------------------------ sim
def simulate(E, basket_ret, cal, elig, month_ends, costs: CostLookup,
             scale: float, start_ts):
    """Daily equity sim. E[d] in {0,1} earns basket_ret[d] (close
    d-1 -> d). Costs:
      - exposure flip: full enter/exit of current cohort at close d-1
      - month-end me: if invested next period and held_w exists, charge
        turnover elig[prev]->elig[me]; if E=1 but held_w empty (e.g.
        pre-first-elig January), charge establishment.
    Returns (eq_series, stats-dict-parts)."""
    me_list = list(month_ends)
    me_pos = {m: i for i, m in enumerate(me_list)}
    # cohort names for each day = elig[latest ME < d]  (day d itself is
    # a ME -> still the OLD cohort, since the roll happens at its close)
    me_index = np.array([np.searchsorted(
        np.array([np.datetime64(m) for m in me_list]),
        np.datetime64(d), side="left") - 1 for d in cal])

    def cohort_names(dpos):
        mi = me_index[dpos]
        if mi < 0 or mi >= len(me_list):
            return []
        return elig[me_list[mi]]

    eq = 1.0
    held_w = None           # pd.Series weights or None (flat)
    prev_E = 0.0
    total_to = 0.0
    cost_paid = 0.0
    eqs, tos, cds = [], [], []
    days = np.where(cal >= start_ts)[0]
    for di in days:
        d = cal[di]
        E_d = float(E.iloc[di]) if isinstance(E, pd.Series) else E[di]
        r_d = float(basket_ret.iloc[di])
        eq *= 1.0 + E_d * r_d

        # --- exposure flip: trade executed at close of previous day ---
        if E_d != prev_E:
            exec_d = cal[di - 1] if di > 0 else d
            if E_d > prev_E:      # enter: buy current cohort EW
                names = cohort_names(di)
                if names:
                    w = pd.Series(1.0 / len(names), index=names)
                    c = costs.frac(exec_d, names) * scale
                    eq *= 1.0 - c
                    cost_paid += c
                    total_to += 1.0
                    held_w = w
                else:
                    held_w = None
            else:                 # exit: sell held cohort
                if held_w is not None and len(held_w):
                    c = costs.turnover_frac(exec_d, -held_w) * scale
                    eq *= 1.0 - c
                    cost_paid += c
                    total_to += float(held_w.abs().sum())
                held_w = None
            prev_E = E_d

        # --- month-end roll (trade at close of d = me) ---
        if d in me_pos:
            mi = me_pos[d]
            # next trading day exposure
            nxt_di = di + 1
            E_next = float(E.iloc[nxt_di]) if nxt_di < len(cal) else 0.0
            if E_next > 0.5:
                new_names = elig[me_list[mi]]
                if held_w is not None and len(held_w):
                    new_w = pd.Series(
                        0.0, index=P_cols_union(held_w.index,
                                                list(new_names)))
                    new_w.loc[new_names] = 1.0 / max(len(new_names), 1)
                    delta = (new_w.fillna(0.0)
                             - held_w.reindex(new_w.index)
                             .fillna(0.0))
                    delta = delta[delta.abs() > 0]
                    if len(delta):
                        c = costs.turnover_frac(d, delta) * scale
                        eq *= 1.0 - c
                        cost_paid += c
                        total_to += float(delta.abs().sum())
                    held_w = new_w[new_w > 0]
                elif E_d > 0.5 and new_names:
                    # invested but nothing held (pre-first-elig gap):
                    # establish now
                    w = pd.Series(1.0 / len(new_names), index=new_names)
                    c = costs.frac(d, new_names) * scale
                    eq *= 1.0 - c
                    cost_paid += c
                    total_to += 1.0
                    held_w = w
        eqs.append(eq)
        tos.append(total_to)
        cds.append(cost_paid)
    out = pd.DataFrame({"date": [str(x.date()) for x in cal[days]],
                        "eq": eqs, "to_cum": tos, "cost_cum": cds},
                       index=cal[days])
    return out


def P_cols_union(a, b):
    return list(dict.fromkeys(list(a) + list(b)))


def metrics(eq: pd.Series, to_cum: pd.Series, cost_cum: pd.Series,
            cal_days: pd.DatetimeIndex):
    yrs = (cal_days[-1] - cal_days[0]).days / 365.25 if len(cal_days) else 0
    dr = eq.pct_change().dropna()
    sharpe = float(dr.mean() / dr.std() * np.sqrt(252)) \
        if len(dr) > 2 and dr.std() else None
    return dict(
        total_ret_pct=round((float(eq.iloc[-1]) - 1) * 100, 2),
        cagr_pct=round((float(eq.iloc[-1]) ** (1 / yrs) - 1) * 100, 2)
        if yrs > 0 else None,
        sharpe=round(sharpe, 2) if sharpe is not None else None,
        maxdd_pct=round(float((eq / eq.cummax() - 1).min()) * 100, 2),
        turnover_ann=round(float(to_cum.iloc[-1]) / yrs, 2) if yrs else None,
        cost_drag_pct=round(float(cost_cum.iloc[-1]) * 100, 3)
        if len(cost_cum) else 0.0,
    )


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lab", default=str(
        Path.home() / "CascadeProjects/chaba/experiments"
        / "gold-thb-usd-causality"),
        help="gold-thb-usd-causality dir holding data/ + live/ modules")
    ap.add_argument("--cost-panel", default=None,
                    help="dir containing cost_panel.pkl "
                         "(default: <lab>/../../data/cost-model-v2)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default=START)
    ap.add_argument("--bench", default="set50.csv")
    ap.add_argument("--cost-scales", default="0,1,2")
    a = ap.parse_args()

    lab = Path(a.lab)
    data = lab / "data"
    sys.path.insert(0, str(lab / "live"))
    import set_paper_trade as spt  # noqa: E402

    start_ts = pd.Timestamp(a.start)

    # ---- MAI index: letters, triggers, dual-mom signal ----
    mai = pd.read_csv(data / "mai.csv", parse_dates=["date"])
    mai = mai.set_index("date")["close"].astype(float).sort_index()
    logc = np.log(mai.values)
    r = pd.Series(np.diff(logc), index=mai.index[1:])
    let = letters_for(r, 3)
    trig_100, trig_run2, trig_cited = trigger_masks(let)
    trig_dates = {
        "ord100": r.index[trig_100],
        "up_run": r.index[trig_run2],
        "up_cited": r.index[trig_cited],
    }
    n_letters_valid = int((let >= 0).sum())

    mai_df = spt.load()
    led, trades, eq_idx = spt.run(mai_df, a.start)
    pos = led.set_index(pd.to_datetime(led["date"]))["pos"]

    # ---- TR basket panel ----
    P, bench, L, last_raw = load_tr_panel(data, a.bench)
    P_full = P
    warm = pd.DateOffset(years=1)
    P = P[P.index >= start_ts - warm]
    if L is not None:
        L = L[L.index >= start_ts - warm]
    cal = P.index
    month_ends = P.loc[P.index >= start_ts] \
        .resample("ME").last().index
    elig = build_elig(P, L, last_raw, month_ends)
    sizes = [len(v) for v in elig.values()]
    basket_ret = basket_returns(P_full, elig, month_ends)
    basket_ret = basket_ret.reindex(cal).fillna(0.0)

    # ---- exposures on basket calendar ----
    E = {}
    E["always_long"] = pd.Series(1.0, index=cal)
    sig = pos.reindex(cal).ffill().fillna("FLAT")
    E["dual_mom"] = clip_start(sig.shift(1).eq("LONG")
                               .astype(float), start_ts)
    for h in (1, 3, 5):
        E[f"up_run_h{h}"] = clip_start(
            exposure_from_triggers(cal, trig_dates["up_run"], h),
            start_ts)
        E[f"up_cited_h{h}"] = clip_start(
            exposure_from_triggers(cal, trig_dates["up_cited"], h),
            start_ts)
    # '100' -> FLAT 20d: exposure = 1 minus active windows
    act100 = exposure_from_triggers(cal, trig_dates["ord100"], 20)
    E["ord100_flat20"] = clip_start(1.0 - act100, start_ts)

    # ---- cost lookup ----
    cpdir = Path(a.cost_panel) if a.cost_panel else \
        Path(a.lab).parent.parent / "data" / "cost-model-v2"
    panel = None
    if (cpdir / "cost_panel.pkl").exists():
        panel = pd.read_pickle(cpdir / "cost_panel.pkl")
    costs = CostLookup(panel, cal)

    scales = [float(x) for x in a.cost_scales.split(",")]
    results = {}
    ledgers = {}
    for name, e in E.items():
        e = e.reindex(cal).fillna(0.0)
        for s in scales:
            key = f"{name}|cost{s:g}"
            led = simulate(e, basket_ret, cal, elig, month_ends,
                           costs, s, start_ts)
            m = metrics(led["eq"].astype(float), led["to_cum"],
                        led["cost_cum"], led.index)
            m["exposure_pct"] = round(
                float(e[e.index >= start_ts].mean()) * 100, 1)
            results[key] = m
            if s == 1.0:
                ledgers[name] = led

    # ---- index-level reference (gross, not tradable) ----
    mai_ret = mai.pct_change().reindex(cal).fillna(0.0)
    idx = {}
    for name in ("always_long", "dual_mom", "ord100_flat20",
                 "up_run_h1", "up_run_h3", "up_run_h5",
                 "up_cited_h1", "up_cited_h3", "up_cited_h5"):
        e = E[name].reindex(cal).fillna(0.0)
        seg = e[e.index >= start_ts]
        rr = mai_ret[e.index >= start_ts]
        idx_eq = (1 + seg * rr).cumprod()
        yrs = (seg.index[-1] - seg.index[0]).days / 365.25
        dr = idx_eq.pct_change().dropna()
        idx[name] = dict(
            total_ret_pct=round((float(idx_eq.iloc[-1]) - 1) * 100, 2),
            sharpe=round(float(dr.mean() / dr.std() * np.sqrt(252)), 2)
            if dr.std() else None,
            maxdd_pct=round(float(
                (idx_eq / idx_eq.cummax() - 1).min()) * 100, 2),
        )
    mai_bh = float(mai.loc[start_ts:].iloc[-1]
                   / mai.loc[start_ts:].iloc[0] - 1)

    out = dict(
        card="edge-exhaust-mai-ordinal-basket",
        generated=str(pd.Timestamp.now()),
        window=[str(cal[cal >= start_ts][0].date()),
                str(cal[-1].date())],
        method={
            "letters": "ordinal_grammar.py exact: trailing-252d z of "
                       "daily log ret, a=3 Gaussian terciles, mu/sd "
                       "shift(1)",
            "basket": "PIT SET100-SET50 EW, BoP month-end members_on, "
                      "live<=45d, to>=25M THB/d med252, TR prices "
                      "(tr_close), month-end days earn 0 (OPS-2562 "
                      "convention)",
            "cost": "cost-model-v2 per-name bps/side panel"
                    if panel is not None else
                    f"flat {FLAT_BPS}bps/side fallback",
            "cost_panel": str(cpdir) if panel is not None else None,
            "scales": scales,
        },
        universe=dict(
            n_elig_min=int(min(sizes)) if sizes else None,
            n_elig_med=int(np.median(sizes)) if sizes else None,
            n_elig_max=int(max(sizes)) if sizes else None,
            n_months=len(month_ends)),
        triggers=dict(
            letters_valid_days=n_letters_valid,
            ord100=int(trig_100.sum()),
            up_run=int(trig_run2.sum()),
            up_cited=int(trig_cited.sum()),
            ord100_active_days=int(act100.sum()),
        ),
        basket=dict(
            strategies=results,
            index_level_reference=idx,
            mai_buyhold_pct=round(mai_bh * 100, 2),
            mai_dual_mom_index_pct=round((eq_idx - 1) * 100, 2),
        ),
    )
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1))
    # console summary
    for k in sorted(results):
        m = results[k]
        print(f"{k:32s} ret={m['total_ret_pct']:>8} cagr={m['cagr_pct']:>7} "
              f"sr={m['sharpe']} dd={m['maxdd_pct']} "
              f"to/yr={m['turnover_ann']} expo={m['exposure_pct']}%")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
