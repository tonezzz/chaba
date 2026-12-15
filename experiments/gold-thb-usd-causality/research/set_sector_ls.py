#!/usr/bin/env python3
"""SET sector momentum — dollar-neutral long/short variant eval.

Card: set-sector-momentum-dollar-neutral-long-0bda5d (OPS-2602).

Follow-up to research/set_sector_rotation.py (eval 2026-12-14). That
eval tested long-only top-tercile EW with a SET trailing-6m regime
gate; the live sector-mom12 ledger is currently gated FLAT (SET 6m
momentum ~ -9%) while fine-sector mom12 dispersion is extreme
(CONS +149% vs FIN -1.7% / FASHION -3.0% trailing-12m). Question: does
the cross-sectional SPREAD survive in bear regimes — i.e. is the FLAT
verdict an artifact of long-only beta rather than absence of sector
signal?

Variant: long top-tercile fine sectors / short bottom-tercile,
dollar-neutral (each leg EW, sums to 1; gross 2x notional). Monthly
rebalance, mom12 signal (all lookbacks reported for completeness).
Costs: asymmetric — Thai single-stock shorting is restricted (short-
sale list + CFD/total-return-swap borrow), so the short leg is
charged more than the long leg. Scenarios:

  sym15   : 0.15% both legs   (matches set_factor_paper COST)
  asym    : 0.15% long / 0.45% short
  flat30  : 0.30% both legs
  flat50  : 0.50% both legs   (stress)

Regime conditioning: SET trailing-6m return at the rebalance month-end
> 0 vs <= 0 (tradeable, same convention as set_sector_rotation.py
H2 `regime_up_t`). Spread t-stats reported per regime, gross and net.

Also builds equity curves for:
  - LS always-on (sym15 cost)
  - LS gated-flat in down regimes (sym15)
  - LO top-tercile ungated / gated (0.15% x |dw|) for comparison with
    the live ledger set_sector_paper.py --regime6m

Usage (on tony-dell):
  python3 research/set_sector_ls.py --from 2007-01-01 \
      --out docs/reports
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

COST = sr.COST                        # 0.0015
LEVELS = {"fine": "sector", "coarse": "industry"}
LOOKBACKS = sr.LOOKBACKS              # (1, 3, 6, 12)

# (label, long_cost, short_cost) as fractions per unit turnover
COST_SCENARIOS = [
    ("sym15", 0.0015, 0.0015),
    ("asym_15_45", 0.0015, 0.0045),
    ("flat30", 0.0030, 0.0030),
    ("flat50", 0.0050, 0.0050),
]
PRIMARY_LB = 12                       # mom12 — the live ledger signal


# ------------------------------------------------------- LS engine --

def leg_turnover(rows):
    """Per-row gross/net turnover split by leg.

    rows: iterable of (top_list, bot_list) in chronological order.
    Long leg weights +1/nT per top group; short leg -1/nB per bottom.
    Returns (to_long[], to_short[]) aligned with rows.
    """
    prev = {}
    to_l, to_s = [], []
    for top, bot in rows:
        w = {g: 1.0 / len(top) for g in top} if top else {}
        w.update({g: -1.0 / len(bot) for g in bot} if bot else {})
        tl = ts = 0.0
        for g in set(w) | set(prev):
            nw, pw = w.get(g, 0.0), prev.get(g, 0.0)
            nw_l, pw_l = max(nw, 0.0), max(pw, 0.0)
            nw_s, pw_s = min(nw, 0.0), min(pw, 0.0)
            tl += abs(nw_l - pw_l)
            ts += abs(nw_s - pw_s)
        to_l.append(tl)
        to_s.append(ts)
        prev = w
    return to_l, to_s


def ls_frame(df, lb):
    """Sub-frame for one lookback with turnover columns attached."""
    d = df[df["lookback"] == lb].sort_values("date").reset_index(
        drop=True)
    if d.empty:
        return d
    rows = [(r["top"].split("|") if r["top"] else [],
             r["bot"].split("|") if r["bot"] else [])
            for _, r in d.iterrows()]
    to_l, to_s = leg_turnover(rows)
    d["to_long"] = to_l
    d["to_short"] = to_s
    return d


def gated_net(d, cl, cs):
    """LS net monthly return with regime gate: flat (zero weights) in
    down-regime months. Turnover is recomputed on the gated weight
    path so close/reopen costs are charged honestly."""
    rows = []
    for _, r in d.iterrows():
        if r["regime_up"]:
            rows.append((r["top"].split("|") if r["top"] else [],
                         r["bot"].split("|") if r["bot"] else []))
        else:
            rows.append(([], []))
    to_l, to_s = leg_turnover(rows)
    earn = d["spread"].where(d["regime_up"], 0.0)
    return earn - cl * pd.Series(to_l, index=d.index) \
        - cs * pd.Series(to_s, index=d.index)


def add_costs(d):
    """Attach net-return columns for every cost scenario."""
    for label, cl, cs in COST_SCENARIOS:
        d[f"net_{label}"] = d["spread"] - cl * d["to_long"] \
            - cs * d["to_short"]
    return d


def regime_flags(d, mkt_mom6, me):
    """Attach tradeable regime flag: SET trailing-6m > 0 at rebalance."""
    d = d.copy()
    d["regime_up"] = [
        bool(mkt_mom6.get(pd.Timestamp(x), np.nan) > 0)
        for x in d["date"]]
    return d


def equity(rows, ret_col, dates_col="next_date", flat_mask=None):
    """Compound monthly returns; flat_mask True -> earn 0 that month.

    rows: DataFrame already sorted by date. Returns (stats dict,
    equity Series indexed by earn-date).
    """
    eq = 1.0
    curve = []
    for i, r in rows.iterrows():
        ret = float(r[ret_col]) if np.isfinite(r[ret_col]) else 0.0
        if flat_mask is not None and flat_mask.iloc[i]:
            ret = 0.0
        eq *= 1.0 + ret
        curve.append((pd.Timestamp(r[dates_col]), eq))
    s = pd.Series(dict(curve)).sort_index()
    if len(s) < 2:
        return {}, s
    dr = s.pct_change().dropna()
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    stats = {
        "total_ret_pct": round((s.iloc[-1] - 1) * 100, 2),
        "cagr_pct": round((s.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe_mo": round(float(dr.mean() / dr.std() * np.sqrt(12)), 2)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((s / s.cummax() - 1).min()) * 100, 2),
        "n_months": int(len(s)),
        "window": [str(s.index[0].date()), str(s.index[-1].date())],
    }
    return stats, s


def lo_frame(df, lb, regime_gated):
    """Long-only top-tercile equity inputs: monthly r_top and the
    turnover of the top-tercile weight vector (for cost)."""
    d = df[df["lookback"] == lb].sort_values("date").reset_index(
        drop=True)
    if d.empty:
        return d
    prev = {}
    tos = []
    for _, r in d.iterrows():
        top = r["top"].split("|") if r["top"] else []
        w = {g: 1.0 / len(top) for g in top}
        tos.append(sum(abs(w.get(g, 0.0) - prev.get(g, 0.0))
                       for g in set(w) | set(prev)))
        prev = w
    d["to"] = tos
    d["net_lo"] = d["r_top"] - COST * d["to"]
    if regime_gated and "regime_up" in d:
        # gated path: flat in down months, turnover on the gated
        # weight path (close/reopen costs charged honestly)
        grows = [(r["top"].split("|") if r["top"] else [],)
                 if r["regime_up"] else ([],)
                 for _, r in d.iterrows()]
        prev = {}
        gt = []
        for (top,) in grows:
            w = {g: 1.0 / len(top) for g in top}
            gt.append(sum(abs(w.get(g, 0.0) - prev.get(g, 0.0))
                          for g in set(w) | set(prev)))
            prev = w
        d["net_lo_gated"] = d["r_top"].where(d["regime_up"], 0.0) \
            - COST * pd.Series(gt, index=d.index)
    return d


# ---------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--stocks", default="set_pit_stocks")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--from", dest="start", default="2007-01-01")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--min-members", type=int, default=2)
    ap.add_argument("--live-days", type=int, default=sr.LIVE_DAYS)
    ap.add_argument("--out", default="/tmp/set-sector-ls")
    a = ap.parse_args()
    sr.LIVE_DAYS = a.live_days
    data = Path(a.data)

    sectors = {}
    sdf = pd.read_csv(data / a.sectors)
    for _, r in sdf.iterrows():
        sectors[r["symbol"]] = {"sector": r["sector"],
                                "industry": r["industry"],
                                "name": r.get("name", "")}

    uni = sr.load_symbols(data, a.stocks)
    want = set(uni) | set(sectors)
    P, L, bench, cal = sr.load_prices(data, a.stocks, want)
    me = sr.month_ends(cal)
    me = me[(me >= pd.Timestamp("2005-01-01"))]
    if a.end:
        me = me[me <= pd.Timestamp(a.end)]

    # SET monthly returns + trailing-6m momentum at rebalance dates
    mkt_me = pd.Series(
        [float(bench.loc[d] / bench.loc[me[i - 1]] - 1)
         if i > 0 else np.nan for i, d in enumerate(me)],
        index=me)
    mkt_mom6 = (1 + mkt_me.fillna(0)).rolling(6).apply(
        np.prod, raw=True) - 1

    results = {"meta": {
        "generated": str(pd.Timestamp.now()),
        "card": "set-sector-momentum-dollar-neutral-long-0bda5d",
        "variant": "dollar-neutral LS: long top-tercile / short "
                   "bottom-tercile fine sector groups, monthly EW",
        "universe": "union of SET50+SET100 PIT members",
        "classification": "CURRENT snapshot (set_pit_sectors.csv)",
        "cost_scenarios": {k: {"long": cl, "short": cs}
                           for k, cl, cs in COST_SCENARIOS},
        "regime": "SET trailing-6m return at rebalance month-end > 0",
        "window": [a.start, a.end or str(me[-1].date())],
        "pitfall_avoidance": "month-ends = last trading day per month",
    }, "levels": {}, "benchmarks": {}}

    for level_name, col in LEVELS.items():
        G, cnt, R = sr.build_group_returns(
            P, L, uni, sectors, col, me, a.min_members)
        ew_all = sr.ew_all_monthly(R, uni, me)
        recs = sr.run_sorts(G, ew_all, a.start,
                            a.end or str(me[-1].date()))
        df = pd.DataFrame(recs)
        lvl = {"n_groups": int(G.shape[1]), "lookbacks": {}}
        for lb in LOOKBACKS:
            d = ls_frame(df, lb)
            if d.empty:
                continue
            d = add_costs(d)
            d = regime_flags(d, mkt_mom6, me)
            entry = {"gross": sr.perf_stats(d, ret_col="spread")}
            # per-regime gross + net (base sym15 + asym)
            for regime_name, mask in (("up", d["regime_up"]),
                                      ("down", ~d["regime_up"])):
                sub = d[mask]
                rg = {"gross": sr.perf_stats(sub, ret_col="spread")}
                for label, _, _ in COST_SCENARIOS:
                    rg[f"net_{label}"] = sr.perf_stats(
                        sub, ret_col=f"net_{label}")
                entry[f"regime_{regime_name}"] = rg
            # net stats across all scenarios (full window)
            for label, _, _ in COST_SCENARIOS:
                entry[f"net_{label}"] = sr.perf_stats(
                    d, ret_col=f"net_{label}")
                entry[f"net_{label}"]["avg_turnover"] = {
                    "long": round(float(d["to_long"].mean()), 4),
                    "short": round(float(d["to_short"].mean()), 4)}
            # equity curves (sym15 cost); gated variant charges honest
            # close/reopen turnover via gated_net()
            st_always, eq_always = equity(d, "net_sym15")
            d["net_gated_sym15"] = gated_net(d, 0.0015, 0.0015)
            st_gated, eq_gated = equity(d, "net_gated_sym15")
            d["net_gated_asym"] = gated_net(d, 0.0015, 0.0045)
            st_gated_a, _ = equity(d, "net_gated_asym")
            entry["gated_stats"] = {
                "sym15": sr.perf_stats(
                    d.assign(spread=d["net_gated_sym15"]),
                    ret_col="spread"),
                "asym_15_45": sr.perf_stats(
                    d.assign(spread=d["net_gated_asym"]),
                    ret_col="spread")}
            entry["equity"] = {
                "ls_always_on": st_always,
                "ls_gated_flat_down_sym15": st_gated,
                "ls_gated_flat_down_asym": st_gated_a,
            }
            # long-only comparison (ungated + regime-gated); d already
            # carries regime_up from regime_flags() above
            lo = lo_frame(d, lb, regime_gated=True)
            st_lo_u, _ = equity(lo, "net_lo")
            st_lo_g, _ = equity(lo, "net_lo_gated")
            entry["long_only"] = {
                "ungated": st_lo_u, "gated_regime6m": st_lo_g}
            lvl["lookbacks"][f"mom{lb}"] = entry
        results["levels"][level_name] = lvl
        # keep fine-level frame for benchmarks reuse
        if level_name == "fine":
            G_fine = G
            ew_fine = ew_all

    # benchmarks
    b = bench.loc[(bench.index >= pd.Timestamp(a.start))
                  & (bench.index <= pd.Timestamp(a.end or me[-1]))]
    if len(b) > 1:
        results["benchmarks"]["set_buyhold"] = {
            "total_ret_pct": round(float(b.iloc[-1] / b.iloc[0] - 1)
                                   * 100, 2),
            "window": [str(b.index[0].date()), str(b.index[-1].date())]}
    ewm = ew_fine.loc[ew_fine.index >= pd.Timestamp(a.start)]
    ewr = (1 + ewm.fillna(0)).cumprod()
    if len(ewr) > 1:
        results["benchmarks"]["ew_all_pit"] = {
            "total_ret_pct": round(float(ewr.iloc[-1] - 1) * 100, 2),
            "n_months": int(ewm.notna().sum())}

    # live gated ledger comparison (sector-mom12 regime6m)
    led = Path.home() / "set-eval/paper" / \
        "ledger_sector_sector-mom12_mom12_regime6m.csv"
    summ = Path.home() / "set-eval/paper" / \
        "summary_sector_sector-mom12_mom12_regime6m.json"
    if led.exists():
        ldf = pd.read_csv(led)
        # discover return column
        retcol = None
        for c in ldf.columns:
            if "ret" in c.lower() or c in ("r", "port_ret"):
                retcol = c
        if retcol is None and "equity" in ldf.columns:
            eq = pd.to_numeric(ldf["equity"], errors="coerce")
            ldf["_r"] = eq.pct_change()
            retcol = "_r"
        elif retcol is None:
            num = ldf.select_dtypes("number")
            retcol = num.columns[-1] if len(num.columns) else None
        results["live_ledger"] = {
            "path": str(led), "columns": list(ldf.columns),
            "n_rows": int(len(ldf))}
        if retcol:
            r = pd.to_numeric(ldf[retcol], errors="coerce").dropna()
            results["live_ledger"]["ret_col"] = retcol
            results["live_ledger"]["mean_mo_pct"] = round(
                float(r.mean()) * 100, 3)
            results["live_ledger"]["ann_pct"] = round(
                float(r.mean()) * 12 * 100, 2)
            results["live_ledger"]["hit_rate"] = round(
                float((r > 0).mean()), 3)
            results["live_ledger"]["t_stat"] = round(
                float(r.mean() / (r.std() / np.sqrt(len(r)))), 2) \
                if len(r) > 2 and r.std() else None
    if summ.exists():
        results["live_ledger"]["summary"] = json.loads(
            summ.read_text())

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jpath = out / "set-sector-ls-2026-12-15.json"
    with open(jpath, "w") as f:
        json.dump(results, f, indent=2, default=str)
    write_md(results, out / "set-sector-ls-2026-12-15.md")
    print(json.dumps({"wrote": [str(jpath),
                                str(out / "set-sector-ls-2026-12-15.md")]},
                     indent=2))


def fmt(st):
    if not st:
        return "n/a"
    return (f"n={st.get('n_months','?')} ann={st.get('ann_pct','?')}% "
            f"hit={st.get('hit_rate','?')} t={st.get('t_stat','?')}")


def write_md(res, path):
    L = []
    L.append("# SET sector momentum — dollar-neutral LS eval — "
             "2026-12-15\n")
    L.append("Card: set-sector-momentum-dollar-neutral-long-0bda5d "
             "(OPS-2602). Sibling of set_sector_rotation.py; tests "
             "whether the sector-momentum SPREAD survives in bear "
             "regimes where the long-only gated ledger sits FLAT.\n")
    m = res["meta"]
    L.append(f"Variant: {m['variant']}. Window {m['window']}. "
             f"Regime: {m['regime']}. Costs: {m['cost_scenarios']}.\n")
    for lvl_name, lvl in res["levels"].items():
        L.append(f"## {lvl_name} level ({lvl['n_groups']} groups)\n")
        L.append("| lookback | gross ann% (t) | "
                 "net sym15 ann% (t) | net asym15/45 ann% (t) | "
                 "net flat30 ann% (t) | net flat50 ann% (t) |")
        L.append("|---|---|---|---|---|---|")
        for lb_name, e in lvl["lookbacks"].items():
            g = e["gross"]
            row = [lb_name, f"{g.get('ann_pct')} ({g.get('t_stat')})"]
            for lab in ("sym15", "asym_15_45", "flat30", "flat50"):
                n = e.get(f"net_{lab}", {})
                row.append(f"{n.get('ann_pct')} ({n.get('t_stat')})")
            L.append("| " + " | ".join(row) + " |")
        # regime split for primary lookback + all lookbacks summary
        L.append("\nRegime-conditioned spread (ann% / t; net = sym15 "
                 "unless noted):\n")
        L.append("| lookback | regime | n | gross ann% (t) | "
                 "net sym15 ann% (t) | net asym ann% (t) |")
        L.append("|---|---|---|---|---|---|")
        for lb_name, e in lvl["lookbacks"].items():
            for reg in ("up", "down"):
                rg = e.get(f"regime_{reg}", {})
                gr, ns, na = rg.get("gross", {}), \
                    rg.get("net_sym15", {}), rg.get("net_asym_15_45", {})
                L.append(
                    f"| {lb_name} | {reg} | {gr.get('n_months','?')} | "
                    f"{gr.get('ann_pct')} ({gr.get('t_stat')}) | "
                    f"{ns.get('ann_pct')} ({ns.get('t_stat')}) | "
                    f"{na.get('ann_pct')} ({na.get('t_stat')}) |")
        # equity comparison for primary lookback
        pe = lvl["lookbacks"].get(f"mom{PRIMARY_LB}")
        if pe:
            L.append(f"\nEquity curves — mom{PRIMARY_LB} "
                     f"({pe['gross'].get('window')}):\n")
            L.append("| variant | total% | CAGR% | Sharpe(mo) | "
                     "maxDD% | n |")
            L.append("|---|---|---|---|---|---|")
            eqs = {**pe.get("equity", {}),
                   **{f"LO_{k}": v for k, v in
                      pe.get("long_only", {}).items()}}
            for name, st in eqs.items():
                if not st:
                    continue
                L.append(f"| {name} | {st.get('total_ret_pct')} | "
                         f"{st.get('cagr_pct')} | "
                         f"{st.get('sharpe_mo')} | "
                         f"{st.get('maxdd_pct')} | "
                         f"{st.get('n_months')} |")
            gs = pe.get("gated_stats", {})
            for glab, gst in gs.items():
                L.append(f"- gated monthly stats ({glab}): {fmt(gst)}")
    L.append("\n## Benchmarks\n")
    for k, v in res["benchmarks"].items():
        L.append(f"- {k}: {v}")
    ll = res.get("live_ledger")
    if ll:
        L.append("\n## Live gated ledger (sector-mom12 regime6m)\n")
        L.append(f"- path: {ll.get('path')} rows={ll.get('n_rows')} "
                 f"cols={ll.get('columns')}")
        for k in ("ret_col", "mean_mo_pct", "ann_pct", "hit_rate",
                  "t_stat"):
            if k in ll:
                L.append(f"- {k}: {ll[k]}")
        if "summary" in ll:
            L.append(f"- summary keys: {list(ll['summary'])[:12]}")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
