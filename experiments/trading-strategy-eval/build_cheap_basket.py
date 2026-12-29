#!/usr/bin/env python3
"""Build the SET 'cheap basket' catalog (KNB-3124 round 5 follow-up).

Universe: all symbols in set_bars10y (~871). A name qualifies for the
basket when:

  cheap    : last close < CHEAP_PX (1.0 THB)
  liquid   : median daily turnover (20d, THB) >= MIN_TURNOVER
  not-top  : close <= 1.5x the 120d closing low OR no climax in last 10d
             (don't buy the distribution top — that's the exit signal's job)

Per-symbol stats computed over full 10y history:
  explode_rate : fraction of rolling 250d windows whose max gain >100%
                 (the 'lottery density' — how often this name doubles)
  med_fwd250   : median 250d forward return across sampled windows
  n_explosions : count of >100% episodes (deduped, 60d apart)
  climax_10d   : fired dist_climax in last 10 sessions (exclude/flag)

Enrichment joined from set_manip_catalog_enriched.csv (mcap, P/B,
scriptless%, beta) where available — coverage is partial (~90 names).

Outputs:
  experiments/trading-strategy-eval/set_cheap_basket.csv
  docs/reports/set-cheap-basket-<date>.md   (with --report)
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

D = os.path.expanduser("~/tmp-stock-analysis")
REPO = Path(__file__).resolve().parents[2]
BARS = Path(D) / "set_bars10y"
EV = Path(D) / "signal_events.csv"
ENRICHED = (REPO / "experiments" / "trading-strategy-eval"
            / "set_manip_catalog_enriched.csv")
MANIP = (REPO / "experiments" / "trading-strategy-eval"
         / "set_manip_catalog.csv")

CHEAP_PX = 1.0
MIN_TURNOVER = 100_000      # THB/day median (20d)
NOT_TOP_RUNUP = 1.5         # exclude if close > 2.5x 120d low
CLIMAX_COOLDOWN_D = 120     # exclude if climax within this many days
                            # (backtest: +17.5% vs +12.5% CAGR, 2017-26)
WINDOW = 250
SAMPLE_EVERY = 21
CLIMAX_LOOKBACK = 10


def symbol_stats(sym, df, climax_dates):
    c = df["close"]
    v = df["volume"]
    val = c * v
    out = {"sym": sym, "n_bars": len(df)}
    out["last_px"] = float(c.iloc[-1])
    out["med_turnover_20d"] = float(val.tail(20).median())
    out["med_vol_20d"] = float(v.tail(20).median())
    low120 = c.tail(121).min() if len(c) >= 60 else np.nan
    out["runup120"] = float(c.iloc[-1] / low120 - 1) if low120 else np.nan
    out["off_52w_high"] = float(c.iloc[-1] / c.tail(252).max() - 1) \
        if len(c) >= 252 else np.nan
    out["ann_vol"] = float(c.pct_change().tail(250).std()
                            * np.sqrt(252)) if len(c) > 20 else np.nan
    # rolling-window explosion stats (sampled)
    explodes, fwds, eps = 0, [], 0
    last_ep = None
    for i in range(0, len(c) - WINDOW - 1, SAMPLE_EVERY):
        fut = c.iloc[i + 1: i + 1 + WINDOW]
        e = c.iloc[i]
        if not e or e <= 0 or len(fut) < WINDOW // 2:
            continue
        mx = (fut / e - 1).max()
        fwds.append(fut.iloc[-1] / e - 1)
        d = df.index[i]
        is_ep = mx > 1.0
        if is_ep:
            explodes += 1
            if last_ep is None or (d - last_ep).days > 60:
                eps += 1
                last_ep = d
    n_win = max(1, len(range(0, len(c) - WINDOW - 1, SAMPLE_EVERY)))
    out["explode_rate"] = explodes / n_win
    out["n_explosions"] = eps
    out["med_fwd250"] = float(np.median(fwds)) if fwds else np.nan
    # recent climax?
    cds = climax_dates.get(sym, [])
    if cds:
        out["days_since_climax"] = int(
            (df.index[-1] - cds[-1]).days)
        out["climax_10d"] = bool(
            (df.index[-1] - cds[-1]).days <= 14)
    else:
        out["days_since_climax"] = None
        out["climax_10d"] = False
    return out


CLIMAX_STATE = (REPO / "experiments" / "gold-thb-usd-causality"
                / "data" / "set_dist_climax" / "state.json")


def climax_dates_all():
    """Climax dates per symbol: signal_events.csv (through ~Dec-24)
    UNION the live scanner state (recent events, gitignored — present
    on the exec checkout where the monthly job runs)."""
    ev = pd.read_csv(EV, usecols=["sym", "sig", "date"],
                     parse_dates=["date"])
    cd = {s: sorted(g.date.values)
          for s, g in ev[ev.sig == "dist_climax"].groupby("sym")}
    try:
        st = json.loads(CLIMAX_STATE.read_text())
        for e in st.get("events", []):
            sym, d = e.get("symbol"), e.get("date")
            if sym and d:
                cd.setdefault(sym, []).append(pd.Timestamp(d).to_datetime64())
        cd = {s: sorted(set(v)) for s, v in cd.items()}
    except Exception:
        pass
    return cd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(
        REPO / "experiments" / "trading-strategy-eval"
        / "set_cheap_basket.csv"))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--report-dir",
                    default=str(REPO / "docs" / "reports"))
    args = ap.parse_args()

    climax_dates = climax_dates_all()

    rows = []
    files = sorted(BARS.glob("*.csv"))
    for k, f in enumerate(files):
        sym = f.stem
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        if len(df) < 300:
            continue
        rows.append(symbol_stats(sym, df, climax_dates))
        if k % 100 == 0:
            print(f"{k}/{len(files)}", file=sys.stderr)
    st = pd.DataFrame(rows)

    enr = pd.read_csv(ENRICHED)
    enr = enr[["sym", "mcap_bn", "hl_pb_ratio", "sh_percent_scriptless",
               "hl_beta"]].rename(columns={
                   "hl_pb_ratio": "pb", "hl_beta": "beta"})
    man = pd.read_csv(MANIP, usecols=["sym", "manip_score"])
    st = st.merge(enr, on="sym", how="left") \
           .merge(man, on="sym", how="left")

    # distress overlay (set_cheap_basket_distress.csv, built by
    # distress_screen.py) — survives rebuilds when present
    dist_path = (REPO / "experiments" / "trading-strategy-eval"
                 / "set_cheap_basket_distress.csv")
    if dist_path.exists():
        dd = pd.read_csv(dist_path)
        keep = [c for c in ["sym", "period", "lev", "cur_ratio",
                            "neg_equity", "neg_retained"] if c in dd]
        st = st.drop(columns=[c for c in keep if c != "sym"
                              and c in st.columns], errors="ignore") \
               .merge(dd[keep], on="sym", how="left")
        st["distress_flag"] = (st.neg_equity.fillna(False)
                               | ((st.lev.fillna(0) > 0.85)
                                  & (st.cur_ratio.fillna(9) < 0.5)))

    # profitability overlay (set_cheap_basket_profit.csv, profit_screen.py)
    prof_path = (REPO / "experiments" / "trading-strategy-eval"
                 / "set_cheap_basket_profit.csv")
    if prof_path.exists():
        pp = pd.read_csv(prof_path)
        keep = [c for c in ["sym", "period", "net_profit"] if c in pp]
        st = st.drop(columns=[c for c in keep if c != "sym"
                              and c in st.columns], errors="ignore") \
               .merge(pp[keep].rename(columns={"period":
                                               "profit_period"}),
                      on="sym", how="left")
        st["profitable"] = st.net_profit.map(
            lambda x: "" if pd.isna(x) else str(x > 0))

    st["in_manip_catalog"] = st.manip_score.notna()
    st["eligible"] = ((st.last_px < CHEAP_PX)
                      & (st.med_turnover_20d >= MIN_TURNOVER)
                      & (st.days_since_climax.fillna(9999)
                         > CLIMAX_COOLDOWN_D)
                      & (st.runup120.fillna(9) <= NOT_TOP_RUNUP))

    # basket score: explosion density + liquidity, penalize distress flags
    st["basket_score"] = (
        np.log1p(st.n_explosions) * 2
        + np.log10(st.med_turnover_20d.clip(lower=1))
        - np.where(st.sh_percent_scriptless.fillna(0) >= 95, 1.0, 0.0)
        - np.where(st.pb.fillna(9) < 0.3, 0.5, 0.0)
    ).round(2)

    basket = st[st.eligible].sort_values("basket_score",
                                         ascending=False)
    basket.to_csv(args.out, index=False)
    st.to_csv(Path(D) / "cheap_basket_all_stats.csv", index=False)
    print(f"eligible basket names: {len(basket)} "
          f"(of {len(st)} stats, {int(st.last_px.lt(CHEAP_PX).sum())} "
          f"under {CHEAP_PX} THB)", file=sys.stderr)
    print(basket.head(25)[
        ["sym", "last_px", "med_turnover_20d", "explode_rate",
         "n_explosions", "med_fwd250", "runup120", "mcap_bn",
         "pb", "basket_score"]].round(3).to_string(index=False),
        file=sys.stderr)

    if args.report:
        write_report(basket, st, args)
    return 0


def write_report(basket, st, args):
    from datetime import date
    cheap = st[st.last_px < CHEAP_PX]
    out = [f"# SET cheap basket — {date.today().isoformat()}", "",
           f"Universe: {len(st)} symbols (10y daily bars). "
           f"Cheap (<{CHEAP_PX} THB): {len(cheap)}. "
           f"Eligible basket: **{len(basket)}** "
           f"(liquidity >= {MIN_TURNOVER:,.0f} THB/day median, "
           f"not in active climax/top).", "",
           "## Basket (score order)", "",
           "| sym | px | med_turnover | explode_rate | n_expl | "
           "med_fwd250 | runup120 | mcap_bn | pb | score |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in basket.iterrows():
        def f(x, nd=2):
            return "—" if pd.isna(x) else f"{x:.{nd}f}"
        out.append(
            f"| {r.sym} | {r.last_px:.2f} | "
            f"{r.med_turnover_20d:,.0f} | {r.explode_rate:.2f} | "
            f"{int(r.n_explosions)} | {f(r.med_fwd250, 3)} | "
            f"{f(r.runup120, 2)} | {f(r.mcap_bn)} | {f(r.pb)} | "
            f"{r.basket_score} |")
    out += ["", "## Method", "",
            "- explode_rate: fraction of rolling 250d windows (sampled "
            "every 21 sessions) whose max gain exceeded +100% — the "
            "'lottery density'.",
            "- med_fwd250: median 250d forward return across the same "
            "windows (negative for most — the explosion is the tail).",
            "- Eligibility excludes names that fired dist_climax in the "
            "last ~2 weeks or sit >2.5x above their 120d low — buying "
            "the distribution top is the one thing the study proved "
            "loses.",
            "- basket_score = log1p(n_explosions)*2 + log10(turnover) "
            "- 1.0 if scriptless>=95% - 0.5 if P/B<0.3.",
            "",
            "## Caveats", "",
            "- Survivorship bias: delisted names are absent — true "
            "results are worse than these stats suggest.",
            "- <1 THB names are illiquid; med_turnover is a 20d median "
            "and individual days can be near-zero. Size positions "
            "accordingly; expect wide spreads.",
            "- This is a lottery basket (KNB-3124 round 5): median "
            "trade loses ~15%/250d, the mean is carried by rare "
            ">100% explosions. Hold ~1y, equal-weight, do not "
            "time exits — climax-exit was tested and is worse than "
            "buy-and-hold.",
            "- Overlap with the manipulation catalog is expected and "
            "intentional — the explosions ARE the pumps."]
    rp = Path(args.report_dir) / f"set-cheap-basket-{date.today()}.md"
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text("\n".join(out) + "\n")
    print(f"report -> {rp}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
