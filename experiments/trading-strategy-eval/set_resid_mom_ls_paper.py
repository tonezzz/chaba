#!/usr/bin/env python3
"""set_resid_mom_ls_paper.py — forward paper ledger for
set-resid-mom-ls (OPS-2713 PHASE E).

Emits one row per monthly rebalance in the set_sector_ls_paper.py
convention: date, earn_month, rules_hash, regime_ok, holdings,
short_notional, costs, monthly net return, benchmark equity columns
(SET buy-hold, EW-all-PIT). Forward-only from --from; the in-sample
seed (2007->) is reproduced by resid_mom_book.py, this ledger is the
OOS evidence accumulator for the marginal TRL verdict.

Pairs-level paper (set-pairs-zfade) is NOT built: the variant was
rejected at TRL verdict 2027-01-01 (stage-6 dead) — no forward
evidence needed.

Run:
  python3 experiments/trading-strategy-eval/set_resid_mom_ls_paper.py \
      --data experiments/gold-thb-usd-causality/data \
      --cost-panel data/cost-model-v2/cost_panel.pkl \
      --from 2026-12-14 --out ~/set-eval/paper
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pairs_screen as ps  # noqa: E402
import pairs_eval as pe  # noqa: E402
import resid_mom_book as rb  # noqa: E402


def rules_spec(cost_panel_path, borrowable_n):
    return {
        "script": "experiments/trading-strategy-eval/"
                  "set_resid_mom_ls_paper.py",
        "engine": "experiments/trading-strategy-eval/resid_mom_book.py",
        "strategy": "set-resid-mom-ls",
        "rules_version": 1,
        "signal": "monthly EW top/bottom-tercile on 252d sum of "
                  "sector-beta-stripped residual returns (252d rolling "
                  "OLS beta vs own-sector EW return)",
        "pick": "long top tercile / short bottom tercile at stock "
                "level; shorts require SBL+SSF borrow coverage else "
                "next-best same-tercile substitution",
        "gate": "flat when SET trailing-126d return <= 0 (regime6m)",
        "sizing": "gross=1.0 (50% long + 50% short notional EW)",
        "borrow_snapshots": {"note": "SBL 2026-12-04 + SSF 2026-12-18 "
                             "union, NOT PIT",
                             "n_names": borrowable_n},
        "cost_model": {"per_side": "cost-model-v2 bps/side on every "
                       "leg trade",
                       "borrow": "3.5%/yr calendar-day on short "
                                 "notional"},
        "cost_panel": Path(cost_panel_path).name,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(
        ROOT / "experiments" / "gold-thb-usd-causality" / "data"))
    ap.add_argument("--cost-panel", default=str(
        ROOT / "data" / "cost-model-v2" / "cost_panel.pkl"))
    ap.add_argument("--from", dest="start", default="2026-12-14")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    ap.add_argument("--tag", default="resid-mom-ls-oos")
    a = ap.parse_args()

    data = Path(a.data)
    print("loading ...", flush=True)
    logp, ret = ps.load_tr_panel(data)
    px, lut = pe._px_lookup(logp)
    sectors = ps.load_sectors(data)
    borrowable = ps.load_borrowable(ROOT)
    cost_panel = pd.read_pickle(a.cost_panel)
    set_idx = pd.read_csv(data / "set.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float)
    mom, _ = rb.build_signals(ret, sectors)

    all_days = px.index[px.index >= pd.Timestamp("2000-01-01")]
    if a.end:
        all_days = all_days[all_days <= pd.Timestamp(a.end)]
    trading_days = list(all_days)
    me_labels = list(pd.date_range(all_days[0], all_days[-1],
                                   freq="ME"))
    nav, ledger, stats = rb.simulate_book(
        px, lut, mom, me_labels, trading_days, set_idx, cost_panel,
        borrowable, cost_mode="v2", gross=1.0,
        start=a.start, end=a.end)

    spec = rules_spec(a.cost_panel, len(borrowable))
    rules_hash = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]

    # monthly net returns from daily nav + benchmark equity cols
    nav = nav.copy()
    mo_last = nav.groupby(nav.index.to_period("M")).last()
    mo_ret = mo_last.pct_change()
    mo_ret.index = mo_ret.index.to_timestamp("M")

    bench = set_idx.reindex(nav.index).ffill()
    ew = ret.mean(axis=1).add(1).cumprod() \
        if ret.notna().any(axis=1).any() else None

    beq = eweq = 1.0
    rows = []
    for _, r in ledger.iterrows():
        if r["event"] != "rebalance":
            continue
        d = pd.Timestamp(r["day"])
        m = d.to_period("M").to_timestamp("M")
        net = float(mo_ret.get(m, np.nan))
        # benchmark return over (prev rebalance day, this day]
        prev_rows = [x for x in rows]
        b0 = bench.asof(d)
        # find prior row's date for window return
        pdate = pd.Timestamp(rows[-1]["date"]) if rows else None
        b_ret = float(bench.asof(d) / bench.asof(pdate) - 1) \
            if pdate is not None and np.isfinite(b0) else np.nan
        ew_ret = np.nan
        if ew is not None:
            e1 = ew.asof(d)
            e0 = ew.asof(pdate) if pdate is not None else np.nan
            if np.isfinite(e1) and np.isfinite(e0) and e0 > 0:
                ew_ret = float(e1 / e0 - 1)
        beq *= 1 + (b_ret if np.isfinite(b_ret) else 0.0)
        eweq *= 1 + (ew_ret if np.isfinite(ew_ret) else 0.0)
        rows.append({
            "date": str(d.date()),
            "earn_month": str(d.date()),
            "rules_hash": rules_hash,
            "regime_ok": bool(r["regime_ok"]),
            "invested": 1 if r["regime_ok"] else 0,
            "n_long": int(r["n_long"]),
            "n_short": int(r["n_short"]),
            "short_notional": float(r["short_notional"]),
            "long_holdings": r["long_holdings"],
            "short_holdings": r["short_holdings"],
            "net_mo": round(net, 6) if np.isfinite(net) else None,
            "bench_ret_mo": round(b_ret, 6)
            if np.isfinite(b_ret) else None,
            "ew_ret_mo": round(ew_ret, 6)
            if np.isfinite(ew_ret) else None,
            "bench_eq": round(beq, 6),
            "ew_eq": round(eweq, 6),
        })

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    path = out / f"ledger_ls_{a.tag}_residmom_regime6m.csv"
    df.to_csv(path, index=False)
    summary = {
        "strategy": "set-resid-mom-ls",
        "rules_version": 1,
        "rules_hash": rules_hash,
        "rules": spec,
        "window": [a.start, a.end or "latest"],
        "n_months": int(len(df)),
        "invested_months": int(df["invested"].sum()) if len(df) else 0,
        "tag": a.tag,
        "note": "forward-only paper ledger; in-sample seed in "
                "docs/reports/trading-lifecycle/"
                "trading-pairs-hedged-groups-explore/",
    }
    sp = out / f"summary_ls_{a.tag}_residmom_regime6m.json"
    sp.write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1)[:2500])
    print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
