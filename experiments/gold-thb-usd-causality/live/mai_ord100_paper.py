#!/usr/bin/env python3
"""MAI ord100 flat-overlay -> PIT small-cap basket paper ledger
(card edge-exhaust-mai-ord100-paper, edge-exhaust-signal-geometry).

Forward-OOS accumulation for the '100'-pattern flat overlay that
survived the edge-exhaust basket eval
(docs/reports/edge-exhaust/mai-ordinal-basket-2026-12-15.{md,json}):
+182%/SR 0.80 @1x cost vs +7.6%/0.13 always-long and +18.6%/0.25
dual-mom on the same basket — in-sample same-regime transfer, so the
forward ledger is the arbiter. Status: candidate (registry
mai-ord100-flat); NOT promoted, complementary to the live dual-mom
book (~54% invested vs ~26% exposure; combined book is a noted
future experiment, not built here).

Signal (EXACT construction from
experiments/trading-strategy-eval/mai_ordinal_basket.py):
  letters_for(r, a=3) — daily log-return z-score vs trailing-252d
  mean/std (shift(1), no lookahead) into equal-probability Gaussian
  terciles -> letters {0,1,2}; trigger_masks '100' newest-first
  (let[t]=1, let[t-1]=0, let[t-2]=0) -> FLAT the basket for the next
  20 trading days, else LONG.

Execution mapping identical to mai_ordinal_basket.py (same functions,
not copies): BoP month-end PIT SET100-SET50 membership
(set_constituents.members_on), liveness <=45d, trailing-252d median
turnover >=25M THB/day, tr_close prices, month-end days earn 0
(inherited OPS-2562 convention), cost-model-v2 per-name bps/side panel
with flat-15bps fallback, --cost-scale multiplier (canonical = 1.0).

Ledger schema mirrors live/set_paper_trade.py (same column names where
they apply):
  ~/set-eval/paper/ledger_{tag}_ord100.csv    daily rows
  ~/set-eval/paper/summary_{tag}_ord100.json

Columns: date, px (basket TR index level), letter (MAI ordinal letter
known at that close, -1/0/1/2), trig100 (1 on the first flat day of a
'100' window), pos (LONG/FLAT), action (BUY/SELL/""), mtm_pct
(basket-index mark since last entry), eq (strategy equity net of
costs).

Month-end cohort continuity: month_ends spans the whole warm window
(not just >= --from) so a forward run keeps holding the cohort chosen
at the last month-end before --from — no dead zone at activation.

Prereq: data/set_pit_stocks_tr must be fresh — the set-ord100-paper
job rebuilds it via build_total_return.py before each run.

Run (on tony-dell, from the lab dir):
  .venv/bin/python live/mai_ord100_paper.py --from 2015-06-01 --tag insample
  .venv/bin/python live/mai_ord100_paper.py --from 2026-12-19 --tag oos
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path.home() / "set-eval" / "paper"
FLAT_DAYS = 20            # '100' -> flat next 20 trading days (eval)


def _f(v):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) \
        else round(float(v), 4)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lab", default=str(
        Path.home() / "CascadeProjects/chaba/experiments"
        / "gold-thb-usd-causality"),
        help="gold-thb-usd-causality dir holding data/ + live/ modules")
    ap.add_argument("--from", dest="start", default="2015-06-01")
    ap.add_argument("--tag", default="oos")
    ap.add_argument("--bench", default="set50.csv",
                    help="calendar/liquidity benchmark csv (eval used "
                         "set50.csv)")
    ap.add_argument("--cost-panel", default=None,
                    help="dir containing cost_panel.pkl (default: "
                         "<repo>/data/cost-model-v2)")
    ap.add_argument("--cost-scale", type=float, default=1.0,
                    help="cost multiplier; 1.0 = evaluated spec")
    a = ap.parse_args()

    lab = Path(a.lab)
    data = lab / "data"
    repo = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(repo / "experiments"
                            / "trading-strategy-eval"))
    sys.path.insert(0, str(lab / "live"))
    import mai_ordinal_basket as mob  # noqa: E402

    start_ts = pd.Timestamp(a.start)

    # ---- MAI index: ordinal letters + '100' triggers (exact eval) ----
    mai = pd.read_csv(data / "mai.csv", parse_dates=["date"])
    mai = mai.set_index("date")["close"].astype(float).sort_index()
    logc = np.log(mai.values)
    r = pd.Series(np.diff(logc), index=mai.index[1:])
    let = mob.letters_for(r, 3)
    trig_100, _, _ = mob.trigger_masks(let)
    trig_dates = r.index[trig_100]

    # ---- TR basket panel (same loader as the eval) ----
    P_full, bench, L_full, last_raw = mob.load_tr_panel(data, a.bench)
    warm = pd.DateOffset(years=1)
    P = P_full[P_full.index >= start_ts - warm]
    L = L_full[L_full.index >= start_ts - warm] \
        if L_full is not None else None
    cal = P.index
    # all month-ends in the warm window (not only >= start) so the
    # cohort active at --from is defined — forward continuity
    month_ends = P.resample("ME").last().index
    elig = mob.build_elig(P, L, last_raw, month_ends)
    basket_ret = mob.basket_returns(P_full, elig, month_ends) \
        .reindex(cal).fillna(0.0)

    # ---- ord100 exposure: 1 - flat windows after '100' triggers ----
    act100 = mob.exposure_from_triggers(cal, trig_dates, FLAT_DAYS)
    E = mob.clip_start(1.0 - act100, start_ts)

    # ---- costs: cost-model-v2 panel, flat-15bps fallback ----
    cpdir = Path(a.cost_panel) if a.cost_panel else \
        Path(a.lab).resolve().parent.parent / "data" / "cost-model-v2"
    panel = None
    if (cpdir / "cost_panel.pkl").exists():
        panel = pd.read_pickle(cpdir / "cost_panel.pkl")
    costs = mob.CostLookup(panel, cal)

    led = mob.simulate(E, basket_ret, cal, elig, month_ends, costs,
                       a.cost_scale, start_ts)
    if led.empty:
        print(json.dumps({"tag": a.tag, "start": a.start,
                          "note": "no rows >= --from yet"}, indent=2))
        return

    # ---- ledger rows (set_paper_trade.py column conventions) ----
    px_idx = (1.0 + basket_ret).cumprod()
    dates = led.index
    pos = E.reindex(dates).fillna(0.0).gt(0.5)
    flat_state = (~pos).astype(int)
    # first flat day of each '100' window = flat_state 0->1 edge
    prev_flat = flat_state.shift(1, fill_value=0)
    trig100 = ((flat_state == 1) & (prev_flat == 0)).astype(int)
    letter_s = pd.Series(let, index=r.index) \
        .reindex(dates, method="ffill")

    actions = []
    entry_px = None
    mtm = []
    last_pos = False
    frozen_mtm = 0.0           # last closed trade's final mark (FLAT)
    for i, d in enumerate(dates):
        p = bool(pos.iloc[i])
        if p and not last_pos:
            actions.append("BUY")
            entry_px = float(px_idx.loc[d])
        elif not p and last_pos:
            actions.append("SELL")
            frozen_mtm = round(
                (float(px_idx.loc[d]) / entry_px - 1.0) * 100, 2) \
                if entry_px else 0.0
        else:
            actions.append("")
        last_pos = p
        if p and entry_px:
            mtm.append(round(
                (float(px_idx.loc[d]) / entry_px - 1.0) * 100, 2))
        elif p:
            mtm.append(0.0)
        else:
            mtm.append(frozen_mtm)

    out = pd.DataFrame({
        "date": [str(x.date()) for x in dates],
        "px": [round(float(px_idx.loc[d]), 4) for d in dates],
        "letter": ["" if pd.isna(letter_s.loc[d]) else int(letter_s.loc[d])
                   for d in dates],
        "trig100": trig100.values,
        "pos": ["LONG" if p else "FLAT" for p in pos],
        "action": actions,
        "mtm_pct": mtm,
        "eq": led["eq"].astype(float).round(6).values,
    })

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT / f"ledger_{a.tag}_ord100.csv", index=False)

    m = mob.metrics(led["eq"].astype(float), led["to_cum"],
                    led["cost_cum"], dates)
    n_flat_days = int(((act100 > 0) & (cal >= start_ts)).sum())
    s = dict(
        tag=a.tag,
        strategy="ord100-flat20: MAI '100' pattern -> FLAT PIT "
                 "SET100-SET50 EW basket 20d else LONG; "
                 f"cost-scale {a.cost_scale:g}",
        window=[str(dates[0].date()), str(dates[-1].date())],
        cost_panel=str(cpdir),
        cost_panel_present=bool(panel is not None),
        bench=a.bench,
        n_flat_days=n_flat_days,
        exposure_pct=round(float(E.reindex(dates).mean()) * 100, 1),
        n_buys=int(sum(1 for x in actions if x == "BUY")),
        n_sells=int(sum(1 for x in actions if x == "SELL")),
        **m,
    )
    with open(OUT / f"summary_{a.tag}_ord100.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
