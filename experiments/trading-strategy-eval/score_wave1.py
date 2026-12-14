#!/usr/bin/env python3
"""Wave-1 unified scorecards for the Trading Strategy Evaluation Program.

Scores the three approved Wave-1 Gods from strategy-registry.json using
the existing SET daily-data conventions:

* monthly score-sorted baskets follow research/liquidity_premium_test.py:
  month-end close rebalance, top-N equal weight, drift between rebalances,
  0.15% x portfolio turnover cost;
* MAI dual-momentum follows live/set_paper_trade.py: close-signal
  transition, 0.15% per side, long/flat only.

The script deliberately uses JSON, not YAML, so the gold-lab pandas venv
can run it without adding PyYAML.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REGISTRY = ROOT / "strategy-registry.json"
IDX = {"SET", "SET50", "SET100", "SETHD", "MAI"}
COST_BASKET = 0.0015
COST_MAI_SIDE = 0.0015
TOPN = 10
TURNOVER_WIN = 252
TURNOVER_MIN_PERIODS = 126
MOM_N = 126
SMA_N = 200
LIQUIDITY_FLOOR = 50_000_000


def r2(x, nd=2):
    if x is None:
        return None
    try:
        if pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


def load_registry(path=REGISTRY):
    return json.loads(Path(path).read_text())


def strategy_def(registry, sid):
    return next(s for s in registry["strategies"] if s["id"] == sid)


def def_hash(defn):
    blob = json.dumps(defn["exact_rules"], sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def load_stock_panel(data_dir, stocks_sub, bench_csv):
    """Close panel P, trailing-turnover panel L, benchmark — same conventions
    as research/liquidity_premium_test.py."""
    data_dir = Path(data_dir)
    px, tv = {}, {}
    for f in sorted((data_dir / stocks_sub).glob("*.csv")):
        ticker = f.stem
        if ticker in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
        close = df["close"].astype(float)
        vol = df["volume"].astype(float)
        px[ticker] = close
        tv[ticker] = (close * vol).replace([np.inf, -np.inf], np.nan).dropna()
    if not px:
        raise FileNotFoundError(f"no stock CSVs under {data_dir / stocks_sub}")
    bench = pd.read_csv(data_dir / bench_csv, parse_dates=["date"])
    bench = bench.set_index("date")["close"].astype(float).sort_index()
    cal = bench.index
    P = pd.DataFrame(px).sort_index().reindex(cal, method="ffill")
    T = pd.DataFrame(tv).sort_index()
    L = T.rolling(TURNOVER_WIN, min_periods=TURNOVER_MIN_PERIODS).median()
    L = L.reindex(cal, method="ffill").reindex(columns=P.columns)
    return P, L, bench


def run_monthly_score(P, bench, score, start, end=None, topn=TOPN,
                      cost=COST_BASKET):
    """Monthly top-N equal-weight score basket, matching the existing
    liquidity/momentum paper engines."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    bidx = bench.index[bench.index >= start_ts]
    if not len(bidx):
        raise ValueError("benchmark has no rows at/after start")
    bench_b0 = float(bench.loc[bidx[0]])
    prev_px = None
    rows, picks = [], {}
    for d in P.index:
        if end_ts is not None and d > end_ts:
            break
        if prev_px is not None and d >= start_ts:
            ret = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * ret).sum())
            rows.append({
                "date": str(d.date()), "eq": round(eq, 6),
                "bench_eq": round(float(bench.loc[d] / bench_b0), 6),
                "n_hold": int((cur_w > 0).sum()),
                "holdings": ",".join(cur_w[cur_w > 0].index)[:240],
            })
        prev_px = P.loc[d]
        if d in rebal:
            sc = score.loc[d].dropna()
            pick = sc.nlargest(topn).index
            picks[str(d.date())] = list(pick)
            new_w = pd.Series(0.0, index=P.columns)
            if len(pick):
                new_w[pick] = 1.0 / len(pick)
            turnover = float((new_w - cur_w).abs().sum())
            eq *= 1 - cost * turnover
            cur_w = new_w
            if rows:
                rows[-1]["turnover_bps"] = round(turnover * 1e4, 1)
                rows[-1]["eq"] = round(eq, 6)
    for row in rows:
        row.setdefault("turnover_bps", 0.0)
    return pd.DataFrame(rows), eq, picks


def equity_metrics(led, final_eq, picks=None):
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    bench_eq = pd.Series(led["bench_eq"].astype(float).values,
                         index=eq.index)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    dr = eq.pct_change().dropna()
    bdr = bench_eq.pct_change().dropna()
    total = float(eq.iloc[-1] / eq.iloc[0] - 1)
    bench_total = float(bench_eq.iloc[-1] / bench_eq.iloc[0] - 1)
    out = {
        "window": [str(eq.index[0].date()), str(eq.index[-1].date())],
        "years": r2(yrs),
        "total_ret_pct": r2(total * 100),
        "cagr_pct": r2(((1 + total) ** (1 / yrs) - 1) * 100) if yrs else None,
        "sharpe": r2(dr.mean() / dr.std() * np.sqrt(252))
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": r2((eq / eq.cummax() - 1).min() * 100),
        "exposure_pct": r2((led["n_hold"].astype(float).gt(0)).mean() * 100),
        "benchmark": {
            "total_ret_pct": r2(bench_total * 100),
            "cagr_pct": r2(((1 + bench_total) ** (1 / yrs) - 1) * 100)
            if yrs else None,
            "sharpe": r2(bdr.mean() / bdr.std() * np.sqrt(252))
            if len(bdr) > 2 and bdr.std() else None,
            "maxdd_pct": r2((bench_eq / bench_eq.cummax() - 1).min() * 100),
        },
        "excess_total_vs_benchmark_pct": r2((total - bench_total) * 100),
        "final_holdings": led["holdings"].iloc[-1],
    }
    if picks is not None:
        out["n_rebalances"] = len(picks)
        tos = led["turnover_bps"].astype(float)
        tos = tos[tos > 0]
        out["avg_rebal_turnover_pct"] = r2(tos.mean() / 100) if len(tos) else None
    return out


def evaluate_basket(data_dir, defn, stocks_sub, start="2016-01-04",
                    end=None, write_ledgers=None):
    P, L, bench = load_stock_panel(data_dir, stocks_sub,
                                   defn["universe"]["benchmarks"][stocks_sub])
    # Same two-year warmup convention as liquidity_premium_test.py.
    warm_start = pd.Timestamp(start) - pd.DateOffset(years=2)
    P = P[P.index >= warm_start]
    L = L[L.index >= warm_start]
    bench = bench[bench.index >= warm_start]
    mom6 = P.pct_change(MOM_N)
    if defn["id"] == "neglect-liquidity":
        score = -L
    elif defn["id"] == "liquidity-gated-momentum":
        score = mom6.where(L.ge(LIQUIDITY_FLOOR))
    else:
        raise ValueError(f"not a basket strategy: {defn['id']}")
    end = end or str(P.index[-1].date())
    led, final_eq, picks = run_monthly_score(P, bench, score, start, end)
    metrics = equity_metrics(led, final_eq, picks)
    metrics["n_names"] = int(P.shape[1])
    metrics["cost_model"] = "0.15% x portfolio turnover at rebalance"
    metrics["rebalance"] = "month-end close; new weights earn next day"
    if write_ledgers:
        write_ledgers(led, f"{defn['id']}_{stocks_sub}")
    # Diagnostic: median liquidity of picks at selection time.
    l_at_pick = []
    for ds, names in picks.items():
        d = pd.Timestamp(ds)
        if names and d in L.index:
            vals = L.loc[d, names].dropna()
            if len(vals):
                l_at_pick.append(float(vals.median()))
    if l_at_pick:
        metrics["pick_median_turnover_m_thb"] = {
            "median": r2(np.median(l_at_pick) / 1e6, 1),
            "p10": r2(np.percentile(l_at_pick, 10) / 1e6, 1),
        }
    return metrics


def load_mai(data_dir):
    data_dir = Path(data_dir)
    mai = pd.read_csv(data_dir / "mai.csv", parse_dates=["date"])
    mai = mai.set_index("date")["close"].astype(float).sort_index()
    thb = pd.read_csv(data_dir / "usd_thb.csv", parse_dates=["date"])
    thb = thb.set_index("date")["close"].astype(float).sort_index()
    df = pd.DataFrame(index=mai.index)
    df["px"] = mai
    df["sma200"] = mai.rolling(SMA_N).mean()
    df["mom6m"] = mai.pct_change(MOM_N)
    t = thb.reindex(df.index, method="ffill")
    df["thb"] = t
    df["thb_mom6m"] = t.pct_change(MOM_N)
    return df.dropna(subset=["mom6m", "thb_mom6m", "sma200"])


def run_mai(df, start, end=None):
    """live/set_paper_trade.py D_dual_mom semantics, plus ledger metrics."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rows, trades = [], []
    pos = "FLAT"
    entry_px = entry_date = None
    equity = 1.0
    prev_px = None
    for d, row in df.iterrows():
        if end_ts is not None and d > end_ts:
            break
        px = float(row["px"])
        if prev_px is not None and pos == "LONG":
            equity *= px / prev_px
        if d < start_ts:
            prev_px = px
            continue
        action = ""
        if pos == "FLAT":
            if row["mom6m"] > 0 and row["thb_mom6m"] < 0:
                pos = "LONG"
                entry_px, entry_date = px, d
                equity *= 1 - COST_MAI_SIDE
                action = "BUY"
                trades.append({"date": str(d.date()), "side": "BUY",
                               "px": round(px, 2)})
        elif px < row["sma200"]:
            pnl = px / entry_px - 1 - 2 * COST_MAI_SIDE
            equity *= 1 - COST_MAI_SIDE
            action = "SELL"
            trades.append({"date": str(d.date()), "side": "SELL",
                           "px": round(px, 2), "pnl_pct": round(pnl * 100, 2),
                           "days_held": int((d - entry_date).days)})
            pos, entry_px, entry_date = "FLAT", None, None
        bench_eq = px / float(df.loc[df.index >= start_ts, "px"].iloc[0])
        rows.append({"date": str(d.date()), "eq": round(equity, 6),
                     "bench_eq": round(bench_eq, 6),
                     "n_hold": 1 if pos == "LONG" else 0,
                     "pos": pos, "action": action,
                     "px": round(px, 2),
                     "holdings": "MAI" if pos == "LONG" else ""})
        prev_px = px
    return pd.DataFrame(rows), trades, equity


def evaluate_mai(data_dir, start="2015-06-01", end=None, write_ledgers=None):
    df = load_mai(data_dir)
    end_ts = pd.Timestamp(end) if end else df.index[-1]
    df = df[df.index <= end_ts]
    led, trades, final_eq = run_mai(df, start, end)
    if led.empty:
        raise ValueError("MAI ledger empty")
    metrics = equity_metrics(led, final_eq)
    sells = [t for t in trades if t["side"] == "SELL"]
    metrics.update({
        "n_trades": len([t for t in trades if t["side"] == "BUY"]),
        "n_roundtrips": len(sells),
        "win_rate_pct": r2(np.mean([t["pnl_pct"] > 0 for t in sells]) * 100)
        if sells else None,
        "mean_roundtrip_pct": r2(np.mean([t["pnl_pct"] for t in sells]))
        if sells else None,
        "cost_model": "0.15% per side",
        "fill_convention": "close signal; new position earns next close-to-close return",
        "final_pos": led["pos"].iloc[-1],
    })
    if write_ledgers:
        write_ledgers(led, "mai-dual-momentum")
    # Sensitivity: trailing 10y window.
    end_d = pd.Timestamp(metrics["window"][1])
    y10_start = (end_d - pd.DateOffset(years=10)).date().isoformat()
    led10, trades10, eq10 = run_mai(df, y10_start, end)
    sens = None
    if not led10.empty:
        sens = equity_metrics(led10, eq10)
        sells10 = [t for t in trades10 if t["side"] == "SELL"]
        sens.update({
            "label": "trailing-10y",
            "n_roundtrips": len(sells10),
            "win_rate_pct": r2(np.mean([t["pnl_pct"] > 0 for t in sells10]) * 100)
            if sells10 else None,
        })
    return metrics, ([sens] if sens else [])


def verdict_for(defn, metrics, sensitivities):
    caveats = []
    if "universe" in defn and defn["universe"].get("survivorship_caveat"):
        caveats.append(defn["universe"]["survivorship_caveat"])
    if defn["id"] == "mai-dual-momentum":
        caveats.append(defn["universe"]["execution_caveat"])
    total = metrics.get("total_ret_pct")
    bench = metrics.get("benchmark", {}).get("total_ret_pct")
    sharpe = metrics.get("sharpe")
    reasons = []
    if total is not None and bench is not None:
        reasons.append(f"total return {total:+.1f}% vs benchmark {bench:+.1f}% over the tested window")
    if sharpe is not None:
        reasons.append(f"Sharpe {sharpe:.2f} under the baseline daily close-to-close engine")
    excess = metrics.get("excess_total_vs_benchmark_pct")
    if defn["id"] == "mai-dual-momentum":
        state = "incubate"
        reasons.append("mild positive historical candidate, but execution proxy unresolved and forward OOS remains the deciding evidence")
    elif defn["id"] == "liquidity-gated-momentum" and excess is not None and excess <= 0:
        state = "incubate"
        reasons.append("primary SET100 test did not beat its benchmark; SET50 sensitivity is positive, so the universe effect must be understood before paper priority is justified")
    else:
        state = "paper"
        reasons.append("worth forward paper tracking, not yet promotion-grade because universe and execution caveats are material")
    if metrics.get("maxdd_pct") is not None and metrics["maxdd_pct"] <= -50:
        caveats.append("severe historical drawdown: return quality cannot be judged by CAGR/Sharpe alone; sizing and regime gates are mandatory before any pilot")
    return {"state": state, "reasons": reasons, "caveats": caveats}


def validate_scorecard(scorecard):
    """Small structural validator for scorecard-schema.json's required core.
    Kept dependency-free because the gold-lab venv intentionally lacks
    jsonschema/PyYAML."""
    if scorecard.get("schema_version") != "trading-strategy-scorecard/v1":
        raise ValueError("bad schema_version")
    for key in ("generated_at", "data", "strategies"):
        if key not in scorecard:
            raise ValueError(f"missing top-level {key}")
    states = {"reject", "incubate", "paper", "pilot", "adopt", "retire"}
    for st in scorecard["strategies"]:
        for key in ("id", "name", "wave", "horizon", "status",
                    "definition_hash", "evidence", "verdict"):
            if key not in st:
                raise ValueError(f"{st.get('id', '?')} missing {key}")
        ev = st["evidence"]
        for key in ("window", "total_ret_pct", "cagr_pct", "sharpe",
                    "maxdd_pct", "benchmark"):
            if key not in ev:
                raise ValueError(f"{st['id']} evidence missing {key}")
        if len(ev["window"]) != 2:
            raise ValueError(f"{st['id']} evidence.window must have 2 entries")
        if st["verdict"].get("state") not in states:
            raise ValueError(f"{st['id']} bad verdict state")
        for key in ("reasons", "caveats"):
            if not isinstance(st["verdict"].get(key), list):
                raise ValueError(f"{st['id']} verdict.{key} must be a list")


def md_table(rows):
    headers = ["God", "window", "return", "benchmark", "excess", "CAGR", "Sharpe", "MaxDD", "verdict"]
    out = ["| " + " | ".join(headers) + " |",
           "|" + "---|" * len(headers)]
    for r in rows:
        ev = r["evidence"]
        out.append("| " + " | ".join([
            r["name"], f"{ev['window'][0]} → {ev['window'][1]}",
            f"{ev.get('total_ret_pct')}%", f"{ev['benchmark'].get('total_ret_pct')}%",
            f"{ev.get('excess_total_vs_benchmark_pct')}%",
            f"{ev.get('cagr_pct')}%", str(ev.get("sharpe")),
            f"{ev.get('maxdd_pct')}%", r["verdict"]["state"],
        ]) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="gold-lab data directory")
    ap.add_argument("--out", required=True, help="report output directory")
    ap.add_argument("--start-baskets", default="2016-01-04")
    ap.add_argument("--start-mai", default="2015-06-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    def write_ledgers(led, slug):
        led.to_csv(outdir / f"ledger_{slug}.csv", index=False)

    registry = load_registry()
    strategies = []
    for sid in registry["wave_1"]:
        defn = strategy_def(registry, sid)
        if sid in ("neglect-liquidity", "liquidity-gated-momentum"):
            primary_univ = defn["universe"]["primary"]
            metrics = evaluate_basket(a.data, defn, primary_univ,
                                      start=a.start_baskets, end=a.end,
                                      write_ledgers=write_ledgers)
            sens = []
            for univ in defn["universe"].get("sensitivity", []):
                sm = evaluate_basket(a.data, defn, univ,
                                     start=a.start_baskets, end=a.end,
                                     write_ledgers=write_ledgers)
                sm["label"] = f"sensitivity:{univ}"
                sens.append(sm)
            metrics["sensitivities"] = sens
        elif sid == "mai-dual-momentum":
            metrics, sens = evaluate_mai(a.data, start=a.start_mai,
                                         end=a.end,
                                         write_ledgers=write_ledgers)
            metrics["sensitivities"] = sens
        else:
            raise ValueError(sid)
        strategies.append({
            "id": defn["id"], "name": defn["name"], "wave": defn["wave"],
            "horizon": defn["primary_horizon"], "status": defn["status"],
            "definition_hash": def_hash(defn), "evidence": metrics,
            "verdict": verdict_for(defn, metrics, metrics.get("sensitivities", [])),
        })

    data_end = max(s["evidence"]["window"][1] for s in strategies)
    scorecard = {
        "schema_version": "trading-strategy-scorecard/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data": {
            "path": a.data, "end": data_end,
            "notes": [
                "SET stock data are current-constituent siamchart EOD CSVs; survivorship bias remains.",
                "Generated by score_wave1.py; see strategy-registry.json for exact frozen rules.",
            ],
        },
        "strategies": strategies,
    }
    validate_scorecard(scorecard)
    json_path = outdir / "wave1-scorecards.json"
    json_path.write_text(json.dumps(scorecard, indent=2) + "\n")

    lines = [
        "# Wave 1 strategy scorecards — baseline daily evidence",
        "",
        f"Generated: `{scorecard['generated_at']}`",
        f"Data end: `{data_end}`",
        "Canonical brief: `Reports:Trading-Strategy-Evaluation-Program`",
        "",
        md_table(strategies),
        "",
        "## Reading guardrails",
        "",
        "- Basket universes are current constituents only; survivorship bias inflates absolute returns.",
        "- Basket scores use the existing month-end close rebalance convention, not a full intraday execution model.",
        "- MAI dual-momentum is signal-quality evidence only because MAI index is not directly tradable.",
        "- These are baseline scorecards for comparison and paper prioritization, not real-money promotion decisions.",
        "",
        "## Sensitivity notes",
        "",
    ]
    for s in strategies:
        lines.append(f"### {s['name']}")
        lines.append(f"- verdict: `{s['verdict']['state']}`; definition `{s['definition_hash']}`")
        for reason in s["verdict"]["reasons"]:
            lines.append(f"- evidence: {reason}")
        for caveat in s["verdict"]["caveats"]:
            lines.append(f"- caveat: {caveat}")
        ev = s["evidence"]
        detail = []
        if ev.get("exposure_pct") is not None:
            detail.append(f"exposure {ev['exposure_pct']}%")
        if ev.get("n_rebalances") is not None:
            detail.append(f"rebalances {ev['n_rebalances']}")
        if ev.get("n_roundtrips") is not None:
            detail.append(f"roundtrips {ev['n_roundtrips']}")
        if ev.get("win_rate_pct") is not None:
            detail.append(f"win {ev['win_rate_pct']}%")
        if detail:
            lines.append("- detail: " + "; ".join(detail))
        for sens in s["evidence"].get("sensitivities", []):
            lines.append(
                f"- `{sens.get('label', 'sensitivity')}`: return {sens.get('total_ret_pct')}% "
                f"vs bench {sens['benchmark'].get('total_ret_pct')}%, Sharpe {sens.get('sharpe')}, "
                f"MaxDD {sens.get('maxdd_pct')}%, window {sens['window'][0]} → {sens['window'][1]}"
            )
        lines.append("")
    (outdir / "wave1-scorecards.md").write_text("\n".join(lines))
    print(json.dumps({
        "wrote": [str(json_path), str(outdir / "wave1-scorecards.md")],
        "strategies": {s["id"]: {
            "return": s["evidence"]["total_ret_pct"],
            "benchmark": s["evidence"]["benchmark"]["total_ret_pct"],
            "sharpe": s["evidence"]["sharpe"],
            "verdict": s["verdict"]["state"],
        } for s in strategies},
    }, indent=2))


if __name__ == "__main__":
    main()
