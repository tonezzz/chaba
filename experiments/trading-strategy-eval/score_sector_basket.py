#!/usr/bin/env python3
"""sector-mom12 basket-Oracle scorer — card god-sector-rotation-contract
(2026-12-15).

The registered sector-mom12 rules are mark-only SECTOR-level weights
(set_sector_paper.py). This script builds the tradeable stock-level
expression the basket-Oracle machinery (score_wave1.build_position_lots
-> build_position_episodes -> oracle_replay.basket_position_episodes)
can score:

  at each month-end d (rebalance close):
    score   = mom12 over trailing 12 monthly group returns (fine level,
              set.or.th `sector` code) on the BoP (point-in-time
              membership at the rebalance date) group panel — the
              set_sector_pit_audit.py lag=1 convention, i.e. the same
              gate set_pit_factor_paper.py applies;
    pick    = top tercile of groups (>=6 groups); weights are
              group-balanced: each invested group 1/n_groups, members
              equal weight inside the group (matches "equal weight"
              across the top tercile of GROUPS in exact_rules);
    members = PIT members_on(d) with a known sector classification,
              liveness <=45d raw-row recency at d, priced in the panel;
    gate    = flat when SET trailing-6m month-end return <= 0
              (the registered --regime6m gate);
    cost    = 0.15% x sum|dw| at each rebalance (COST_BASKET).

Outputs (to --out):
  ledger_sector_bop_mom12_regime6m_<tag>.csv   mark-only group ledger
      (sanity: should reproduce the audit's BoP base ~+362.7%/0.56)
  ledger_sector_basket_daily.csv              daily stock-basket equity
  basket-position-lots.csv / -paths.csv / -episodes.csv
  sector-basket-oracle.json                    canonical Oracle replay
  sector-basket-scorecard.json                 unified metrics

Run on tony-dell (data lives there):
  python3 score_sector_basket.py \
      --repo ~/CascadeProjects/chaba \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --out /tmp/sector-basket
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def find_repo(explicit=None):
    if explicit:
        return Path(explicit).resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "experiments/gold-thb-usd-causality").is_dir():
            return parent
    sys.exit("cannot locate repo root — pass --repo")


def r2(x, nd=2):
    try:
        if x is None or pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


def daily_stats(led):
    """Metrics for the daily stock-basket ledger."""
    eqs = led["eq"].astype(float)
    dr = eqs.pct_change().dropna()
    be = led["bench_eq"].astype(float)
    b0 = be.iloc[0]
    bench_ret = float(be.iloc[-1] / b0 - 1) * 100 if len(be) else None
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    total = float(eqs.iloc[-1] - 1) * 100
    return {
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
        "n_days": int(len(led)),
        "total_ret_pct": r2(total),
        "cagr_pct": r2((eqs.iloc[-1] ** (1 / yrs) - 1) * 100)
        if yrs else None,
        "sharpe_daily": r2(float(dr.mean() / dr.std() * np.sqrt(252)))
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": r2(float((eqs / eqs.cummax() - 1).min()) * 100),
        "bench_ret_pct": r2(bench_ret),
        "excess_total_vs_bench_pp": r2(total - bench_ret)
        if bench_ret is not None else None,
        "invested_days_pct": r2(
            float(led["invested"].astype(int).mean()) * 100, 1),
        "n_rebalances": int((led["turnover_bps"].astype(float) > 0).sum()),
        "avg_rebal_turnover_pct": r2(
            float(led.loc[led["turnover_bps"].astype(float) > 0,
                           "turnover_bps"].astype(float).mean()) / 100, 2),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None,
                    help="repo root containing experiments/ (default: "
                         "auto-detect from script location)")
    ap.add_argument("--data", required=True,
                    help="gold-lab data dir (set_pit_stocks/, set.csv, "
                         "set_pit_sectors.csv, set_constituents_pit.csv)")
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--bench-csv", default="set.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--score", type=int, default=12,
                    help="momentum lookback in months (default 12)")
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--live-days", type=int, default=45)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    repo = find_repo(a.repo)
    tse = repo / "experiments/trading-strategy-eval"
    gold = repo / "experiments/gold-thb-usd-causality"
    for p in (str(tse), str(gold / "live"), str(gold / "research")):
        if p not in sys.path:
            sys.path.insert(0, p)

    import set_sector_rotation as sr          # noqa: E402
    import set_sector_paper as ssp            # noqa: E402
    import set_sector_pit_audit as audit      # noqa: E402
    import score_wave1 as sw                  # noqa: E402
    import oracle_replay as oracle            # noqa: E402

    if a.live_days != 45:
        sys.exit("--live-days other than 45 not wired; sr.load_prices "
                 "uses the module constant")

    data = Path(a.data)
    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)

    # ---------------- inputs ----------------
    sectors = {}
    sec_file = data / a.sectors
    if not sec_file.exists():
        sys.exit(f"missing {sec_file}")
    for _, r in pd.read_csv(sec_file).iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"]}

    # BoP (point-in-time membership) monthly group panel — audit lag=1
    uni = sr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    Pm, Lm, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[me >= pd.Timestamp("2005-01-01")]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]
    R = audit.stock_monthly_returns(Pm, Lm, me)
    G_bop, _cnt_bop, groups_bop = audit.group_panel(
        R, uni, sectors, "sector", me, a.min_members, lag=1)
    ew_bop = audit.ew_panel(R, uni, me, lag=1)

    # daily stock panel on the canonical missing-close policy
    # (60-row bounded carry; raw_close marks feed the Oracle paths)
    P, _Lto, _bench2, raw_close, _dir_sub = sw.load_stock_panel(
        data, a.stocks, a.bench_csv)

    start_ts = pd.Timestamp(a.start)
    end_ts = pd.Timestamp(a.end) if a.end else P.index[-1]

    # regime gate identical to ssp.run
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1

    # ---------------- picks + group-balanced weights ----------------
    # decision dates = month-ends me[k] that have a next month-end and
    # fall inside [start, end] — the same rows ssp.run emits. EVERY
    # decision date is a picks key (empty list when flat) so position
    # lots exit at the right rebalance boundary.
    picks, weight_rows = {}, []
    for k in range(len(me) - 1):
        d, dn = me[k], me[k + 1]
        if d < start_ts or d > end_ts:
            continue
        sig = sr.momentum(G_bop, d, a.score)
        top = ssp.tercile_top(sig) if sig is not None else []
        regime_up = bool(mkt_mom6.get(d, np.nan) > 0)
        invest = bool(top) and regime_up
        # groups_bop[k+1] = {ticker: group} for members_at(me[k]) =
        # members_at(d) — the BoP roster that earns (d -> dn].
        elig = {}
        if invest:
            for t, g in groups_bop[k + 1].items():
                if g not in top or t not in P.columns:
                    continue
                if not bool(Lm.loc[d].get(t, False)):
                    continue
                if not np.isfinite(P.loc[d].get(t, np.nan)):
                    continue
                elig[t] = g
        names = sorted(elig)
        picks[str(d.date())] = names
        groups_present = sorted(set(elig.values()))
        w = pd.Series(0.0, index=P.columns)
        for g in groups_present:
            members = [t for t, gg in elig.items() if gg == g]
            for t in members:
                w[t] = (1.0 / len(groups_present)) / len(members)
        weight_rows.append({
            "date": d, "w": w, "n_groups_invested": len(groups_present),
            "regime_up": regime_up, "invested": invest,
            "n_groups_top": len(top)})

    # ---------------- daily stock-basket equity ----------------
    # Same loop shape as score_wave1.run_monthly_score_pit: day-d row
    # earns with the weights set at the previous close; a rebalance at
    # d's close charges cost and patches the d row's turnover/eq.
    wmap = {r["date"]: r["w"] for r in weight_rows}
    meta = {r["date"]: r for r in weight_rows}
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    cur_invested = 0
    bench_b0 = float(bench.loc[bench.index[bench.index >= start_ts][0]])
    prev_px = None
    rows = []
    for d in P.index:
        if d < start_ts:
            prev_px = P.loc[d]
            continue
        if d > end_ts:
            break
        if prev_px is not None:
            ret = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * ret).sum())
            rows.append({
                "date": str(d.date()), "eq": round(eq, 6),
                "bench_eq": round(float(bench.loc[d] / bench_b0), 6),
                "n_hold": int((cur_w > 0).sum()),
                "holdings": ",".join(cur_w[cur_w > 0].index)[:240],
                "invested": cur_invested,
            })
        prev_px = P.loc[d]
        if d in wmap:
            new_w = wmap[d]
            turnover = float((new_w - cur_w).abs().sum())
            eq *= 1 - sw.COST_BASKET * turnover
            cur_w = new_w
            m = meta[d]
            cur_invested = int(m["invested"])
            if rows:
                rows[-1].update({
                    "turnover_bps": round(turnover * 1e4, 1),
                    "eq": round(eq, 6),
                    "invested": cur_invested,
                    "regime_up": int(m["regime_up"]),
                    "n_groups_top": m["n_groups_top"],
                    "n_groups_invested": m["n_groups_invested"],
                })
    for row in rows:
        row.setdefault("turnover_bps", 0.0)
        row.setdefault("invested", 0)
        row.setdefault("regime_up", 0)
        row.setdefault("n_groups_top", 0)
        row.setdefault("n_groups_invested", 0)
    led = pd.DataFrame(rows)
    led.to_csv(OUT / "ledger_sector_basket_daily.csv", index=False)
    basket_stats = daily_stats(led) if len(led) else {}

    # ---------------- mark-only group ledger (sanity vs audit) --------
    tag = f"bop-mom{a.score}-regime6m"
    mled = ssp.run(G_bop, ew_bop, bench, me, a.start,
                   a.end or str(me[-1].date()),
                   score_lookback=a.score, regime6m=True)
    if not mled.empty:
        mled.to_csv(OUT / f"ledger_sector_{tag}_{pd.Timestamp.now():%Y%m%d}"
                          f".csv", index=False)
        eqs = mled["eq"].astype(float)
        dr = eqs.pct_change().dropna()
        yrs = (pd.Timestamp(mled["earn_month"].iloc[-1])
               - pd.Timestamp(mled["date"].iloc[0])).days / 365.25
        mark_only = {
            "window": [mled["date"].iloc[0], mled["earn_month"].iloc[-1]],
            "n_months": int(len(mled)),
            "invested_months": int(mled["invested"].sum()),
            "total_ret_pct": r2((eqs.iloc[-1] - 1) * 100),
            "cagr_pct": r2((eqs.iloc[-1] ** (1 / yrs) - 1) * 100)
            if yrs else None,
            "sharpe_mo": r2(float(dr.mean() / dr.std() * np.sqrt(12)))
            if len(dr) > 2 and dr.std() else None,
            "maxdd_pct": r2(float(
                (eqs / eqs.cummax() - 1).min()) * 100),
            "bench_ret_pct": r2(float(
                mled["bench_eq"].iloc[-1] / mled["bench_eq"].iloc[0]
                - 1) * 100),
            "ew_ret_pct": r2(float(
                mled["ew_eq"].iloc[-1] / mled["ew_eq"].iloc[0] - 1) * 100),
        }
    else:
        mark_only = {"note": "no rows"}

    # ---------------- position lots -> episodes -> oracle -------------
    end_for_lots = str(P.index[-1].date())
    lots, paths, n_skipped = sw.build_position_lots(
        P, raw_close, picks, "sector-mom12", "pit_sector_basket",
        end_for_lots)
    episodes = sw.build_position_episodes(lots, paths)
    lots.to_csv(OUT / "basket-position-lots.csv", index=False)
    paths.to_csv(OUT / "basket-position-paths.csv", index=False)
    episodes.to_csv(OUT / "basket-position-episodes.csv", index=False)
    pos_eps = oracle.basket_position_episodes(episodes, paths)
    oracle_agg = oracle.aggregate(pos_eps)
    oracle_df = pd.DataFrame(pos_eps)
    oracle_df.to_csv(OUT / "sector-basket-oracle-episodes.csv",
                     index=False)
    oracle_payload = {
        "schema_version": "trading-strategy-oracle-replay/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "method": "canonical closed economic-position replay over "
                  "chained constituent close_oracle paths; actual and "
                  "oracle returns net of 0.15%-per-side cost",
        "strategy": "sector-mom12",
        "universe": "pit_sector_basket (BoP members of top-tercile "
                    "fine sectors, group-balanced, regime6m gated)",
        "window": [a.start, a.end or end_for_lots],
        "summaries": {"pit_sector_basket": oracle_agg},
    }
    (OUT / "sector-basket-oracle.json").write_text(
        json.dumps(oracle_payload, indent=2) + "\n")

    # ---------------- scorecard --------------------------------------
    n_pick_names = [len(v) for v in picks.values()]
    scorecard = {
        "schema_version": "sector-basket-scorecard/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "strategy": "sector-mom12",
        "card": "god-sector-rotation-contract",
        "window": [a.start, a.end or end_for_lots],
        "conventions": {
            "membership": "BoP — members_on at the rebalance date "
                          "(set_sector_pit_audit.py lag=1; the PIT-"
                          "correct gate, vs the live ledger's EoP)",
            "sector_map": "set_pit_sectors.csv CURRENT snapshot — not "
                          "point-in-time (bounded residual quantified "
                          "in the PIT audit coverage block)",
            "weights": "group-balanced: each invested top-tercile group "
                       "1/n_groups, members EW inside (matches "
                       "exact_rules 'equal weight' across groups)",
            "gate": "flat when SET trailing-6m month-end return <= 0",
            "cost": "0.15% x sum|dw| at rebalance (daily ledger); "
                    "0.15% x 2 per episode (oracle, canonical)",
            "liveness": "raw price row within 45d at the rebalance date",
            "delist": "canonical missing-close policy: bounded 60-row "
                      "carry, unmarkable series break, no terminal loss",
        },
        "mark_only_group_ledger": mark_only,
        "stock_basket_daily": basket_stats,
        "positions": {
            "lots": int(len(lots)),
            "episodes": int(len(episodes)),
            "path_rows": int(len(paths)),
            "lots_skipped_unmarkable_entry": int(n_skipped),
            "oracle_episodes_closed": int(len(pos_eps)),
        },
        "oracle": oracle_agg,
        "picks_summary": {
            "n_rebalances": int(len(picks)),
            "mean_names_per_invested_month": r2(
                float(np.mean([n for n, r in zip(
                    n_pick_names, weight_rows) if r["invested"]
                    and n]))),
            "invested_months": int(sum(1 for r in weight_rows
                                       if r["invested"])),
        },
    }
    (OUT / "sector-basket-scorecard.json").write_text(
        json.dumps(scorecard, indent=2) + "\n")
    print(json.dumps({
        "mark_only": mark_only,
        "basket_daily": basket_stats,
        "positions": scorecard["positions"],
        "oracle": {k: oracle_agg.get(k) for k in
                   ("episodes", "actual_return_pct",
                    "hindsight_capture_pct", "constrained_capture_pct")},
    }, indent=2))


if __name__ == "__main__":
    main()
