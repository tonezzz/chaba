#!/usr/bin/env python3
"""In-sample eval harness for the MTF trend overlay (card
mtf-trend-overlay-gold-strategy / OPS-2214).

Runs live/paper_trade.py's run()/summarize() over variants of the
--mtf-* flags, entirely in-memory with lab data paths pointed at this
checkout. No variant passes --vol-buy-max/--vol-sell-min, so the vol5
column is inert here whether or not data/gc_f_daily_vol.csv exists
(collect.py refreshes it daily since OPS-2437 wire-up; before that the
manual ~/gold-eval cache was absent on tony-macbook -> vol5 NaN).

Usage (from repo root):
    uv run --no-project --with pandas --with numpy \
        python experiments/gold-thb-usd-causality/eval_mtf.py

Window: --from 2015-06-01 --to 2026-10-31 (spec eval window).
"""
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "live"))

import paper_trade as pt  # noqa: E402
import mtf as mtf_mod  # noqa: E402

# Point the loader at this checkout's data; EV/OUT unused for in-memory eval.
pt.LAB = HERE / "data"
pt.EV = HERE / "data"          # vol file may exist here post-wire-up;
                               # unused — no variant gates on vol5
pt.OUT = HERE / ".eval-tmp"    # never written; run() returns frames

START = "2015-06-01"
END = "2026-10-31"

VARIANTS = [
    ("base",        {}),
    ("mtf-log",     {"log": True}),
    ("mtf-g0",      {"gate": 0.0}),
    ("mtf-g-1.5",   {"gate": -1.5}),
    ("mtf-g2",      {"gate": 2.0}),
    ("mtf-sellmax2", {"sell_max": 2.0}),
    ("mtf-sellmax5", {"sell_max": 5.0}),
    # giveback-bounded sell-cap grid (v2 spec candidates, invented
    # params — flag for Tony veto before any live use)
    ("sm2-trail15",  {"sell_max": 2.0, "trail": 15.0}),
    ("sm2-trail25",  {"sell_max": 2.0, "trail": 25.0}),
    ("sm2-mh730",    {"sell_max": 2.0, "maxhold": 730}),
    ("sm5-trail15",  {"sell_max": 5.0, "trail": 15.0}),
    ("sm5-mh730",    {"sell_max": 5.0, "maxhold": 730}),
    ("base-trail15", {"trail": 15.0}),
    ("base-trail25", {"trail": 25.0}),
    ("sm2-t15-mh730", {"sell_max": 2.0, "trail": 15.0, "maxhold": 730}),
    # inverted-MTF variants (edge-exhaust-gold-regime-map, OPS-2541):
    # "neg" flips mtf_score sign before gating, so gate=+X becomes a
    # buy-only-when-score<=-X (counter-trend) condition and sell_max=-X
    # becomes sell-only-when-score>=X.
    ("inv-g-2",   {"gate": 2.0,  "neg": True}),   # buy iff ms <= -2
    ("inv-g-1",   {"gate": 1.0,  "neg": True}),   # buy iff ms <= -1
    ("inv-g0",    {"gate": 0.0,  "neg": True}),   # buy iff ms <= 0
    ("inv-g1",    {"gate": -1.0, "neg": True}),   # buy iff ms <= 1
    ("inv-g2",    {"gate": -2.0, "neg": True}),   # buy iff ms <= 2
    ("inv-sm2",   {"sell_max": -2.0, "neg": True}),  # sell iff ms >= 2
    ("inv-sm0",   {"sell_max": 0.0,  "neg": True}),  # sell iff ms >= 0
]


FILL = sys.argv[1] if len(sys.argv) > 1 else "close"  # or "next-open"
DUMP = next((a.split("=", 1)[1] for a in sys.argv[2:]
             if a.startswith("--dump=")), None)


def main():
    df = pt.load()
    df = df[df.index <= pd.Timestamp(END)]
    feats = mtf_mod.mtf_features(df)

    results = {}
    for name, kw in VARIANTS:
        fv = feats
        if kw.get("neg"):
            fv = feats.copy()
            fv["mtf_score"] = -fv["mtf_score"]
        d = df.join(fv) if kw else df
        led, trades = pt.run(d, START,
                             mtf_gate=kw.get("gate"),
                             mtf_sell_max=kw.get("sell_max"),
                             fill=FILL,
                             trail_pct=kw.get("trail"),
                             max_hold_days=kw.get("maxhold"))
        s = pt.summarize(led, trades)
        results[name] = s
        if DUMP:
            import json
            out = Path(DUMP)
            out.mkdir(parents=True, exist_ok=True)
            (out / f"trades_{name}-{FILL}.json").write_text(
                json.dumps(trades, indent=1, default=float))
        print(f"{name:14s} rt={s['n_roundtrips']:3d} "
              f"trades={s['n_trades']:3d} pnl={s['total_pnl_thb']:>12,.2f} "
              f"win={s['win_rate']} mtm={s['final_mtm_thb']:>12,.2f} "
              f"pos={s['final_pos']}")

    # Sanity: observe-only logging must reproduce baseline exactly.
    b, lg = results["base"], results["mtf-log"]
    assert (b["n_roundtrips"], b["total_pnl_thb"], b["win_rate"]) == \
           (lg["n_roundtrips"], lg["total_pnl_thb"], lg["win_rate"]), \
        "mtf-log diverged from baseline!"
    print("\nmtf-log == baseline: OK")

    # Look-ahead check (spec's example): Monday's mtf_w must equal the
    # trend state of the W-FRI week that closed the previous Friday —
    # i.e. the still-forming week is never visible on its own days.
    px = df["xau_thb_bg"].astype(float)
    spec = mtf_mod.TF["w"]
    r = px.resample(spec["rule"]).last().dropna()
    sma = r.rolling(spec["sma"]).mean()
    ma = mtf_mod._state((r / sma - 1).to_numpy(), spec["band"])
    ma.index = r.index
    mom = r.shift(spec["lag"]) / r.shift(spec["lag"] + spec["look"]) - 1
    mo = mtf_mod._state(mom.to_numpy(), spec["band"])
    mo.index = r.index
    both = pd.concat([ma, mo], axis=1)
    cnt = both.notna().sum(axis=1)
    wk_state = both.sum(axis=1, min_count=1).div(cnt.where(cnt > 0))
    # every Monday's mtf_w == last Friday-label weekly state (completed)
    mon = df.index[df.index.day_of_week == 0]
    bad = 0
    for m in mon:
        prev_fri = px.index[(px.index < m) & (px.index.day_of_week == 4)]
        if len(prev_fri) == 0:
            continue
        fri = prev_fri[-1]
        wk_lbl = r.index[r.index <= fri][-1]
        exp = wk_state.loc[wk_lbl]
        got = feats.loc[m, "mtf_w"]
        if pd.isna(exp):
            continue                      # weekly warmup
        if pd.isna(got) or abs(exp - got) > 1e-9:
            bad += 1
    print(f"monday-vs-last-completed-week mismatches: {bad} / {len(mon)}")
    assert bad == 0, "look-ahead leak detected in mtf_w!"


if __name__ == "__main__":
    main()
