#!/usr/bin/env python3
"""SET sector-LS paper ledger — gated dollar-neutral variant, v3 rules.

Card: sector-mom12-ls-paper-ledger (2026-12-18). Resolves the overlap
between the v2 execution-realistic ledger (card
sector-ls-v2-cover-on-demotion-rule-real-0fca7f, OPS-2621) and the
borrow-aware ledger spec: ONE forward ledger running the v2 engine
(research/set_sector_ls_v2.py) with the DECIDED borrow expression
overlaid (docs/reports/set-short-leg-feasibility-2026-12-18.md —
domestic SBL borrow basket + SSF/ETF fill-ins, same-sector
next-best-name substitution for the unborrowed residual).

Rules (registry sector-mom12-ls exact_rules):

  - stock-level baskets (EW members inside top/bottom-tercile fine
    sectors; short leg restricted to SET100-PIT members)
  - BORROW COVERAGE: a short name must additionally appear in the
    Bualuang SBL snapshot (research/set_sbl_bualuang_2026-12-04.txt)
    or the TFEX SSF underlying list
    (research/set_ssf_kasikorn_2026-12-18.txt). Snapshots are NOT
    point-in-time — rules_hash pins the exact files per row so
    staleness is auditable. Unborrowable names are substituted
    same-sector (weight re-EW across borrowable members — the v2
    basket renormalization IS the substitution); a bottom-tercile
    group with zero survivors is dropped and its weight lands in
    uncovered_notional. Substitutions/uncovered names are recorded
    per row. ETF fill-in is NOT modeled (no sector-ETF series).
  - cover-on-demotion: a shorted name leaving SET100 mid-hold is
    force-covered at the first trading day after valid_to
  - real borrow cost: 3.5%/yr accrued daily on outstanding short
    notional + 10bp per-roll short-side spread; 15% WHT on the
    lender side noted, not modeled; on-call recall unmodeled
  - no short entry across an XD/XR/XW/XB/SPLIT ex-date inside the
    hold month; uptick rule flagged per entry (penalty off)
  - regime6m gate identical to the LO ledger (flat when SET
    trailing-6m <= 0)

NOT a tradable-instruction ledger: mark-only, group/stock-level
weights. Exists to accumulate forward OOS evidence for the LS
structure; rerun monthly alongside set-sector-paper.

Ledger schema — one row per rebalance month-end `date`, position
earned over (date, earn_month]:

  date, earn_month, rules_hash
  regime_up, invested, n_long, n_short, short_notional
  groups_long, groups_short           pipe-joined sector codes
  long_holdings, short_holdings       'SYM:w' pairs, '|' joined
  short_routes                        'SYM:sbl|SYM:ssf' per short name
  substitutions                       'SYM>GRP;...' unborrowable names
                                      whose weight moved to that
                                      sector's borrowable members
  uncovered_names                     'SYM>GRP;...' unborrowable names
                                      in dropped (zero-survivor)
                                      sectors
  dropped_groups                      pipe-joined bottom-tercile
                                      sectors with zero kept names
  n_substituted, borrow_coverage_raw  pre-substitution borrowable
                                      share of intended short
                                      notional (SET100 ∩ snapshot)
  uncovered_notional                  1 - expressed short notional
  to_long, to_short, borrow_fee, roll_cost, long_cost, uptick_pen
  port_gross, port_net, cover_events, cover_drag
  uptick_flag_n, uptick_flag_w, ca_excluded
  net_mo_asym / eq_asym               short-side cost 45bp/|dw|
                                      sensitivity (vs 10bp roll)
  net_mo_borrow5 / eq_borrow5         5%/yr borrow stress
  net_mo_flat50 / eq_flat50           0.50%/leg turnover stress
  eq                                  base NAV
  bench_eq, ew_eq                     SET buy-hold + EW-all-PIT
  lo_ret_mo, lo_eq, lo_invested       sector-mom12 LO gated ledger
                                      (recomputed in-run via
                                      set_sector_paper.run — same
                                      methodology as the live ledger)
  covers detail                       demotion force-covers ->
                                      covers_ls_*.json

Rows are forward-only from --from (first eligible rebalance is the
first month-end >= --from). Run (on tony-dell, via the
set-sector-paper job, 2nd of month 07:40):

  .venv/bin/python live/set_sector_ls_paper.py --from 2007-01-01 \
      --tag sector-mom12-ls --regime6m
  .venv/bin/python live/set_sector_ls_paper.py --from 2026-12-14 \
      --tag sector-mom12-ls-oos --regime6m   # forward-only rows

Outputs ~/set-eval/paper/ledger_ls_{tag}_mom{score}_regime6m_lsv3.csv
+ summary_ls_*.json + covers_ls_*.json.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "live"))
sys.path.insert(0, str(ROOT / "research"))
import set_sector_ls_v2 as v2         # noqa: E402
import set_sector_paper as sp         # noqa: E402
import set_daily_gainer_v2 as g2      # noqa: E402  (load_sbl_symbols)

SENS_ASYM_BPS = 45.0                  # short-side |dw| cost stress
SENS_BORROW_ANN = 0.05                # 5%/yr borrow stress
SENS_FLAT_TURN = 0.005                # 0.50%/leg turnover stress


def sha256_12(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def rules_spec(sbl_path, ssf_path, borrow_ann, roll_bps):
    """Canonical frozen-rules descriptor -> rules_hash material."""
    return {
        "script": "live/set_sector_ls_paper.py",
        "engine": "research/set_sector_ls_v2.py",
        "rules_version": 3,
        "score": "mom12 = prod(1+r)-1 over trailing 12 monthly "
                 "fine-sector group returns",
        "level": v2.LEVEL_COL, "min_members": 2,
        "lookback_months": v2.LOOKBACK,
        "pick": "top tercile LONG / bottom tercile SHORT at STOCK "
                "level: group -1/n_bot (or +1/n_top) split EW across "
                "eligible member stocks (PIT member, known sector, "
                "live, finite price); short leg additionally requires "
                "SET100-PIT membership AND borrow-snapshot coverage "
                "at entry",
        "gate": "flat when SET trailing-6m return <= 0 (always on in "
                "the job)",
        "borrow_snapshots": {
            "sbl": {"file": Path(sbl_path).name,
                    "sha256_12": sha256_12(sbl_path)},
            "ssf": {"file": Path(ssf_path).name,
                    "sha256_12": sha256_12(ssf_path)},
        },
        "substitution": "unborrowable short names -> same bottom-"
                        "tercile sector, weight re-EW'd across "
                        "borrowable members; zero-survivor group "
                        "dropped to uncovered_notional",
        "execution_rules": "cover-on-SET100-demotion; no borrow "
                           "across XD/XR/XW/XB/SPLIT; uptick flagged; "
                           "ATO/ATC avoided by month-end close",
        "cost_model": {
            "long_leg": "0.15% x |dw| per rebalance",
            "short_roll": f"{roll_bps}bp x |dShortW| per rebalance",
            "borrow": f"{borrow_ann:.4f}/yr calendar-day accrued on "
                      "outstanding short notional",
            "sensitivities": {"asym_short_bps": SENS_ASYM_BPS,
                              "borrow_stress_ann": SENS_BORROW_ANN,
                              "flat_stress_turnover": SENS_FLAT_TURN},
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--pit", default="set_constituents_pit.csv")
    ap.add_argument("--sbl", default=str(
        ROOT / "research" / "set_sbl_bualuang_2026-12-04.txt"))
    ap.add_argument("--ssf", default=str(
        ROOT / "research" / "set_ssf_kasikorn_2026-12-18.txt"))
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--score", type=int, default=12)
    ap.add_argument("--regime6m", action="store_true",
                    help="flat months when SET trailing-6m <= 0")
    ap.add_argument("--borrow-ann", type=float, default=v2.BORROW_ANN)
    ap.add_argument("--roll-bps", type=float, default=v2.ROLL_BPS)
    ap.add_argument("--tag", default="sector-mom12-ls")
    ap.add_argument("--out", default=str(Path.home() / "set-eval"
                                          / "paper"))
    a = ap.parse_args()

    spec = rules_spec(a.sbl, a.ssf, a.borrow_ann, a.roll_bps)
    rules_hash = hashlib.sha256(
        json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]

    # borrowable routes: SBL snapshot primary, SSF fill-in
    borrow = {}
    for t in g2.load_sbl_symbols(a.sbl):
        borrow[t] = "sbl"
    for t in g2.load_sbl_symbols(a.ssf):
        borrow.setdefault(t, "ssf")

    prep = v2.prepare(a.data, a.stocks, a.sectors, a.pit, a.min_members)
    if a.end:
        prep["me"] = prep["me"][prep["me"] <= pd.Timestamp(a.end)]

    cfg = dict(lookback=a.score, regime_gate=bool(a.regime6m),
               cost_long=v2.COST, borrow_ann=a.borrow_ann,
               roll_bps=a.roll_bps, demote_cover=True,
               ca_exclude=True, uptick_bps=0.0,
               uptick_drop=v2.UPTICK_DROP,
               borrow=borrow, emit_holdings=True)
    led, stats, covers = v2.simulate(prep, a.start,
                                     a.end or str(prep["me"][-1]),
                                     cfg)
    if led.empty:
        print(json.dumps({"tag": a.tag, "note": "no rows"}))
        return
    led.insert(2, "rules_hash", rules_hash)

    # benchmark equity columns: SET buy-hold + EW-all-PIT (same
    # convention as set_sector_paper) + the LO gated ledger recomputed
    # in-run so lo_* columns equal the live ledger rows
    bench, ew_all, me = prep["bench"], prep["ew_all"], prep["me"]
    lo = sp.run(prep["G"], ew_all, bench, me, a.start,
                a.end or str(me[-1]), score_lookback=a.score,
                regime6m=bool(a.regime6m))
    lo_idx = {(r["date"], r["earn_month"]): r for _, r in
              lo.iterrows()} if not lo.empty else {}

    beq = eweq = 1.0
    bench_eq, ew_eq = [], []
    for _, r in led.iterrows():
        d = pd.Timestamp(r["date"])
        dn = pd.Timestamp(r["earn_month"])
        beq *= 1 + float(bench.loc[dn] / bench.loc[d] - 1)
        ewv = ew_all.get(dn, np.nan)
        eweq *= 1 + (float(ewv) if np.isfinite(ewv) else 0.0)
        bench_eq.append(round(beq, 6))
        ew_eq.append(round(eweq, 6))
    led["bench_eq"] = bench_eq
    led["ew_eq"] = ew_eq

    # sensitivity nets — recomputed from the per-row cost components
    # (gross path is identical across cost variants)
    pg = led["port_gross"].astype(float)
    lc = led["long_cost"].astype(float)
    rc = led["roll_cost"].astype(float)
    bf = led["borrow_fee"].astype(float)
    up = led["uptick_pen"].astype(float)
    tl = led["to_long"].astype(float)
    ts = led["to_short"].astype(float)
    fee5 = bf * (SENS_BORROW_ANN / a.borrow_ann) \
        if a.borrow_ann else bf * 0.0
    led["net_mo_asym"] = (pg - lc - (SENS_ASYM_BPS / 1e4) * ts
                          - bf - up).round(6)
    led["net_mo_borrow5"] = (pg - lc - rc - fee5 - up).round(6)
    led["net_mo_flat50"] = (pg - SENS_FLAT_TURN * (tl + ts)
                            - bf - up).round(6)
    def _eq_series(net):
        e, out = 1.0, []
        for v in net:
            e *= 1 + float(v)
            out.append(round(e, 6))
        return out

    led["eq_asym"] = _eq_series(led["net_mo_asym"])
    led["eq_borrow5"] = _eq_series(led["net_mo_borrow5"])
    led["eq_flat50"] = _eq_series(led["net_mo_flat50"])
    led["net_mo"] = led["port_net"]

    # LO gated-ledger benchmark columns
    led["lo_ret_mo"] = [lo_idx.get((r["date"], r["earn_month"]), {})
                        .get("port_ret_mo") for _, r in
                        led.iterrows()]
    led["lo_eq"] = [lo_idx.get((r["date"], r["earn_month"]), {})
                    .get("eq") for _, r in led.iterrows()]
    led["lo_invested"] = [lo_idx.get((r["date"], r["earn_month"]), {})
                          .get("invested") for _, r in
                          led.iterrows()]

    OUT = Path(a.out)
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = f"{a.tag}_mom{a.score}" + ("_regime6m" if a.regime6m
                                      else "") + "_lsv3"
    led.to_csv(OUT / f"ledger_ls_{suffix}.csv", index=False)

    invested = led["invested"] == 1
    yrs = (pd.Timestamp(led["earn_month"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    s = {
        "strategy": "fine-sector mom%d dollar-neutral LS (top-tercile "
                    "long / bottom-tercile short, stock-level "
                    "baskets), v2 execution rules + borrow-coverage "
                    "expression, mark-only" % a.score,
        "rules_version": 3,
        "rules_hash": rules_hash,
        "rules": spec,
        "regime6m_gate": bool(a.regime6m),
        "borrow_snapshots": {
            "sbl": {"file": Path(a.sbl).name,
                    "sha256_12": sha256_12(a.sbl),
                    "n_symbols": len(g2.load_sbl_symbols(a.sbl))},
            "ssf": {"file": Path(a.ssf).name,
                    "sha256_12": sha256_12(a.ssf),
                    "n_symbols": len(g2.load_sbl_symbols(a.ssf))},
        },
        "window": [led["date"].iloc[0], led["earn_month"].iloc[-1]],
        "n_months": int(len(led)),
        "invested_months": int(led["invested"].sum()),
        "cover_events_total": int(led["cover_events"].sum()),
        "borrow_coverage_raw_mean": round(
            float(led.loc[invested, "borrow_coverage_raw"].mean()), 4)
        if invested.any() else None,
        "uncovered_notional_mean": round(
            float(led.loc[invested, "uncovered_notional"].mean()), 4)
        if invested.any() else None,
        "months_with_dropped_groups": int(
            (led["dropped_groups"].fillna("") != "").sum()),
        "total_substitutions": int(led["n_substituted"].sum()),
        "total_ret_pct": round((led["eq"].iloc[-1] - 1) * 100, 2),
        "bench_ret_pct": round(float(
            led["bench_eq"].iloc[-1] / led["bench_eq"].iloc[0] - 1)
            * 100, 2),
        "ew_ret_pct": round(float(
            led["ew_eq"].iloc[-1] / led["ew_eq"].iloc[0] - 1) * 100, 2),
        "lo_gated_ret_pct": round(float(
            led["lo_eq"].iloc[-1] / led["lo_eq"].iloc[0] - 1) * 100, 2)
        if led["lo_eq"].notna().any() else None,
        "cagr_pct": round((led["eq"].iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "tag": a.tag,
        **{k: stats[k] for k in
           ("ann_pct", "hit_rate", "t_stat", "sharpe_mo",
            "maxdd_pct", "avg_borrow_fee_mo_pct", "avg_to_short",
            "avg_to_long", "cover_drag_total_pct") if k in stats},
    }
    with open(OUT / f"summary_ls_{suffix}.json", "w") as f:
        json.dump(s, f, indent=2)
    if covers:
        (OUT / f"covers_ls_{suffix}.json").write_text(
            json.dumps(covers, indent=2))
    print(json.dumps(s, indent=2, default=str)[:6000])


if __name__ == "__main__":
    main()
