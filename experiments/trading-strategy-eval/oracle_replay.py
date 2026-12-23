#!/usr/bin/env python3
"""Oracle replay postprocessor for Wave-1 trading-strategy ledgers.

Two evidence tiers are intentionally kept separate:

* MAI round-trips use the underlying MAI price series recorded in the
  ledger. This is the first canonical Oracle replay: actual signal entry/exit
  versus pure-hindsight and constrained-menu best entry/exit.
* Basket strategies use continuous economic position episodes emitted by
  score_wave1.py. Episodes chain rebalance allocation lots while the same
  ticker remains selected, so entry means joining the basket and exit means
  leaving it. Oracle replay runs over the chained raw constituent close path.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DEFAULT_REPORT_DIR = REPO / "docs" / "reports" / "trading-strategy-eval"
COST_MAI_SIDE = 0.0015
COST_BASKET_SIDE = 0.0015


def r2(x, nd=2):
    if x is None:
        return None
    try:
        if pd.isna(x) or np.isinf(x):
            return None
    except TypeError:
        pass
    return round(float(x), nd)


def load_ledger(path):
    df = pd.read_csv(path, parse_dates=["date"])
    return df.sort_values("date").reset_index(drop=True)


def best_trade(dates, values, entry_menu=None, exit_menu=None):
    """Best positive same-window long trade; returns None when flat is best."""
    n = len(values)
    if n < 2:
        return None
    entry_idx = list(entry_menu) if entry_menu is not None else list(range(n - 1))
    exit_idx = list(exit_menu) if exit_menu is not None else list(range(1, n))
    best = None
    best_ret = 0.0
    for i in entry_idx:
        if i < 0 or i >= n - 1:
            continue
        for j in exit_idx:
            if j <= i or j >= n:
                continue
            ret = float(values[j] / values[i] - 1)
            if ret > best_ret:
                best_ret = ret
                best = {
                    "entry_date": str(pd.Timestamp(dates[i]).date()),
                    "exit_date": str(pd.Timestamp(dates[j]).date()),
                    "entry_value": float(values[i]),
                    "exit_value": float(values[j]),
                    "return_pct": ret * 100,
                    "entry_offset_days": int(i),
                    "exit_offset_days": int(j),
                }
    if best is None or best["return_pct"] <= 0:
        return None
    return best


def window_episode(df, start_i, end_i, price_col, episode_id, kind,
                   strategy_id, holdings="", tradable=None):
    w = df.iloc[start_i:end_i + 1].copy()
    if len(w) < 2:
        return None
    dates = w["date"].tolist()
    vals = w[price_col].astype(float).values
    v0, v1 = float(vals[0]), float(vals[-1])
    actual_ret = (v1 / v0 - 1) * 100
    rel = vals / v0 - 1
    n = len(w)
    # Missing-close policy: carried-forward marks (is_ffilled days inside
    # trading halts/suspensions) are for path continuity and MFE/MAE only —
    # they are not executable prices, so Oracle entry/exit candidates are
    # restricted to days with an observed print.
    tradable_idx = None
    if tradable is not None:
        tradable_idx = [i for i, ok in enumerate(tradable) if ok]
    edge = min(5, max(1, n // 3))
    entry_menu = list(range(min(edge, n - 1)))
    exit_menu = list(range(max(1, n - edge), n))
    if tradable_idx is not None:
        tset = set(tradable_idx)
        entry_menu = [i for i in entry_menu if i in tset]
        exit_menu = [i for i in exit_menu if i in tset]
    constrained = best_trade(dates, vals,
                             entry_menu=entry_menu, exit_menu=exit_menu)
    hindsight = best_trade(
        dates, vals,
        entry_menu=tradable_idx, exit_menu=tradable_idx)
    out = {
        "episode_id": episode_id,
        "strategy_id": strategy_id,
        "kind": kind,
        "start_date": str(pd.Timestamp(dates[0]).date()),
        "end_date": str(pd.Timestamp(dates[-1]).date()),
        "trading_days": int(n),
        "holdings": holdings,
        "actual_entry_date": str(pd.Timestamp(dates[0]).date()),
        "actual_exit_date": str(pd.Timestamp(dates[-1]).date()),
        "actual_return_pct": r2(actual_ret, 4),
        "mfe_pct": r2(float(np.max(rel)) * 100, 4),
        "mae_pct": r2(float(np.min(rel)) * 100, 4),
        "hindsight_entry_date": None,
        "hindsight_exit_date": None,
        "hindsight_return_pct": None,
        "hindsight_capture_pct": None,
        "hindsight_regret_pp": None,
        "constrained_entry_date": None,
        "constrained_exit_date": None,
        "constrained_return_pct": None,
        "constrained_capture_pct": None,
        "constrained_regret_pp": None,
    }
    for prefix, oracle in (("hindsight", hindsight),
                           ("constrained", constrained)):
        if oracle:
            ret_pct = r2(oracle["return_pct"], 4)
            out[f"{prefix}_entry_date"] = oracle["entry_date"]
            out[f"{prefix}_exit_date"] = oracle["exit_date"]
            out[f"{prefix}_return_pct"] = ret_pct
            out[f"{prefix}_capture_pct"] = r2(actual_ret / ret_pct * 100, 2)
            out[f"{prefix}_regret_pp"] = r2(ret_pct - actual_ret, 4)
    return out


def apply_roundtrip_cost(ep, net_actual, cost_side):
    """Convert gross actual/oracle fields in ep to like-for-like net fields."""
    ep["actual_return_pct"] = r2(net_actual, 4)
    for prefix in ("hindsight", "constrained"):
        gross = ep.get(f"{prefix}_return_pct")
        if gross is None:
            continue
        ep[f"{prefix}_gross_return_pct"] = gross
        net_oracle = ((1 + gross / 100) * (1 - cost_side) ** 2 - 1) * 100
        if net_oracle <= 0:
            ep[f"{prefix}_return_pct"] = None
            ep[f"{prefix}_capture_pct"] = None
            ep[f"{prefix}_regret_pp"] = None
            ep[f"{prefix}_entry_date"] = None
            ep[f"{prefix}_exit_date"] = None
            continue
        ret_pct = r2(net_oracle, 4)
        ep[f"{prefix}_return_pct"] = ret_pct
        ep[f"{prefix}_capture_pct"] = r2(net_actual / ret_pct * 100, 2)
        ep[f"{prefix}_regret_pp"] = r2(ret_pct - net_actual, 4)


def mai_episodes(df):
    eps = []
    open_i = None
    for i, row in df.iterrows():
        action = str(row.get("action") or "")
        if action == "BUY":
            open_i = int(i)
        elif action == "SELL" and open_i is not None:
            ep = window_episode(
                df, open_i, int(i), "px", f"mai-r{len(eps)+1:03d}",
                "canonical-roundtrip-oracle", "mai-dual-momentum", "MAI")
            if ep:
                gross_actual = ep["actual_return_pct"]
                eq_before = float(df.loc[open_i - 1, "eq"]) if open_i > 0 else 1.0
                eq_exit = float(df.loc[int(i), "eq"])
                net_actual = (eq_exit / eq_before - 1) * 100
                ep["actual_gross_return_pct"] = gross_actual
                ep["actual_return_pct"] = r2(net_actual, 4)
                for prefix in ("hindsight", "constrained"):
                    gross = ep.get(f"{prefix}_return_pct")
                    if gross is None:
                        continue
                    ep[f"{prefix}_gross_return_pct"] = gross
                    net_oracle = ((1 + gross / 100) *
                                  (1 - COST_MAI_SIDE) ** 2 - 1) * 100
                    if net_oracle <= 0:
                        ep[f"{prefix}_return_pct"] = None
                        ep[f"{prefix}_capture_pct"] = None
                        ep[f"{prefix}_regret_pp"] = None
                        ep[f"{prefix}_entry_date"] = None
                        ep[f"{prefix}_exit_date"] = None
                        continue
                    ret_pct = r2(net_oracle, 4)
                    ep[f"{prefix}_return_pct"] = ret_pct
                    ep[f"{prefix}_capture_pct"] = r2(net_actual / ret_pct * 100, 2)
                    ep[f"{prefix}_regret_pp"] = r2(ret_pct - net_actual, 4)
                eps.append(ep)
            open_i = None
    return eps


def basket_episodes(df, strategy_id, universe):
    turns = list(df.index[df["turnover_bps"].astype(float) > 0])
    eps = []
    for k, start_i in enumerate(turns):
        end_i = int(turns[k + 1]) if k + 1 < len(turns) else int(df.index[-1])
        if end_i <= int(start_i) + 1:
            continue
        hold_i = min(int(start_i) + 1, int(df.index[-1]))
        holdings = str(df.loc[hold_i, "holdings"] or "")[:240]
        ep = window_episode(
            df, int(start_i), end_i, "eq",
            f"{strategy_id}-{universe}-w{len(eps)+1:03d}",
            "coarse-rebalance-window-diagnostic", strategy_id, holdings)
        if ep:
            ep["universe"] = universe
            eps.append(ep)
    return eps


def chained_position_path(row, path_groups):
    """Rebuild one continuous episode path from its referenced lot paths."""
    pieces = []
    last_date = None
    for lot_id in str(row.lot_ids).split(";"):
        if not lot_id or lot_id == "nan":
            continue
        g = path_groups.get(lot_id)
        if g is None or g.empty:
            continue
        if last_date is not None:
            g = g[g["date"] > last_date]
        if g.empty:
            continue
        last_date = g["date"].max()
        pieces.append(g)
    if not pieces:
        return None
    return pd.concat(pieces, ignore_index=True).sort_values("date").reset_index(drop=True)


def basket_position_episodes(position_episodes, paths):
    """Canonical closed economic-position Oracle episodes for baskets."""
    groups = {k: g.sort_values("date").reset_index(drop=True)
              for k, g in paths.groupby("lot_id", sort=False)}
    eps = []
    for row in position_episodes.itertuples(index=False):
        if str(row.status) != "closed":
            continue
        w = chained_position_path(row, groups)
        if w is None or len(w) < 2:
            continue
        tradable = (w["is_ffilled"].astype(int) == 0).tolist() \
            if "is_ffilled" in w.columns else None
        ep = window_episode(
            w, 0, len(w) - 1, "close_oracle", row.episode_id,
            "canonical-position-episode-oracle", row.strategy_id, row.ticker,
            tradable=tradable)
        if not ep:
            continue
        ep["universe"] = row.universe
        ep["ticker"] = row.ticker
        ep["entry_weight"] = float(row.entry_weight)
        ep["n_lots"] = int(row.n_lots)
        ep["lot_ids"] = str(row.lot_ids)
        ep["end_reason"] = str(row.end_reason)
        ep["n_missing_close_days"] = int(row.n_missing_close_days)
        gross_actual = ep["actual_return_pct"]
        net_actual = ((1 + gross_actual / 100) *
                      (1 - COST_BASKET_SIDE) ** 2 - 1) * 100
        ep["actual_gross_return_pct"] = gross_actual
        apply_roundtrip_cost(ep, net_actual, COST_BASKET_SIDE)
        eps.append(ep)
    return eps


def aggregate(episodes):
    def vals(key):
        return np.array([e[key] for e in episodes if e.get(key) is not None], dtype=float)
    out = {"episodes": len(episodes)}
    if not episodes:
        return out
    for key in ("actual_return_pct", "mfe_pct", "mae_pct",
                "hindsight_capture_pct", "constrained_capture_pct",
                "hindsight_regret_pp", "constrained_regret_pp"):
        arr = vals(key)
        if len(arr):
            out[key] = {"mean": r2(float(np.mean(arr)), 2),
                        "median": r2(float(np.median(arr)), 2),
                        "p25": r2(float(np.percentile(arr, 25)), 2),
                        "p75": r2(float(np.percentile(arr, 75)), 2)}
    hor = [e["hindsight_return_pct"] for e in episodes if e.get("hindsight_return_pct") is not None]
    cor = [e["constrained_return_pct"] for e in episodes if e.get("constrained_return_pct") is not None]
    if hor:
        out["hindsight_oracle_return_pct"] = {"mean": r2(float(np.mean(hor)), 2),
                                               "median": r2(float(np.median(hor)), 2)}
    if cor:
        out["constrained_oracle_return_pct"] = {"mean": r2(float(np.mean(cor)), 2),
                                                 "median": r2(float(np.median(cor)), 2)}
    regrets = sorted((e for e in episodes if e.get("hindsight_regret_pp") is not None),
                     key=lambda e: e["hindsight_regret_pp"], reverse=True)
    out["top_hindsight_regret"] = [
        {"episode_id": e["episode_id"], "start_date": e["start_date"],
         "end_date": e["end_date"], "ticker": e.get("ticker"),
         "universe": e.get("universe"),
         "actual_return_pct": e["actual_return_pct"],
         "oracle_return_pct": e["hindsight_return_pct"],
         "regret_pp": e["hindsight_regret_pp"]}
        for e in regrets[:5]
    ]
    return out


def md_table(rows):
    if not rows:
        return ""
    cols = list(rows[0].keys())
    lines = ["| " + " | ".join(cols) + " |",
             "|" + "|".join(["---"] * len(cols)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return "\n".join(lines)


def write_outputs(all_episodes, summaries, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    epdf = pd.DataFrame(all_episodes)
    epdf.to_csv(outdir / "wave1-oracle-episodes.csv", index=False)
    payload = {
        "schema_version": "trading-strategy-oracle-replay/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": {
            "pure_hindsight_oracle": "best positive long entry/exit inside each closed signal window; flat is allowed when no positive pair exists",
            "constrained_oracle": "same search restricted to entries in the first edge slice and exits in the last edge slice of the window",
            "mai": "canonical round-trip replay over ledger px series; actual and oracle returns are net of the same 0.15%-per-side cost model",
            "baskets": "canonical closed economic-position replay over chained constituent close_oracle paths when basket-position artifacts exist; positions remain open across rebalances while the ticker stays selected. Carried-forward marks (is_ffilled days) are excluded from Oracle entry/exit candidacy — they are untradable stale prices used only for path continuity. Actual and oracle returns are net of the same simple 0.15%-per-side timing-cost model. Portfolio-equity windows remain only a fallback diagnostic.",
        },
        "summaries": summaries,
    }
    (outdir / "wave1-oracle-replay.json").write_text(json.dumps(payload, indent=2) + "\n")
    rows = []
    for sid, s in summaries.items():
        rows.append({
            "strategy": sid,
            "episodes": s.get("episodes"),
            "actual median %": (s.get("actual_return_pct") or {}).get("median"),
            "oracle median %": (s.get("hindsight_oracle_return_pct") or {}).get("median"),
            "capture median %": (s.get("hindsight_capture_pct") or {}).get("median"),
            "regret median pp": (s.get("hindsight_regret_pp") or {}).get("median"),
            "constrained capture median %": (s.get("constrained_capture_pct") or {}).get("median"),
        })
    md = [
        "# Wave 1 Oracle replay — first postprocessor output",
        "",
        f"Generated: `{payload['generated_at']}`",
        "",
        "Pure-hindsight Oracle is an upper-bound teacher, never a live signal. Basket rows are canonical closed economic-position episodes: positions stay open across rebalances while the same ticker remains selected. Medians are shown because capture ratios are skewed when actual returns cross zero.",
        "",
        md_table(rows),
        "",
        "Basket aggregate rows use the primary SET100 lane only; SET50 sensitivity aggregates are nested in `wave1-oracle-replay.json` so overlapping sensitivity positions do not double-count in the headline medians.",
        "",
        "See `wave1-oracle-replay.json` for aggregate detail and `wave1-oracle-episodes.csv` for every episode.",
        "",
    ]
    (outdir / "wave1-oracle-replay.md").write_text("\n".join(md))
    return payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    ap.add_argument("--outdir", default=str(DEFAULT_REPORT_DIR))
    args = ap.parse_args()
    report_dir = Path(args.report_dir)
    all_eps = []
    summaries = {}

    mai = load_ledger(report_dir / "ledger_mai-dual-momentum.csv")
    eps = mai_episodes(mai)
    all_eps.extend(eps)
    summaries["mai-dual-momentum"] = aggregate(eps)

    episodes_path = report_dir / "basket-position-episodes.csv"
    paths_path = report_dir / "basket-position-paths.csv"
    if episodes_path.exists() and paths_path.exists():
        position_episodes = pd.read_csv(episodes_path)
        paths = pd.read_csv(paths_path, parse_dates=["date"])
        pos_eps = basket_position_episodes(position_episodes, paths)
        all_eps.extend(pos_eps)
        for sid in ("neglect-liquidity", "liquidity-gated-momentum"):
            rows = [e for e in pos_eps if e["strategy_id"] == sid]
            primary = [e for e in rows if e.get("universe") == "set100_stocks"]
            agg = aggregate(primary)
            agg["primary_universe"] = "set100_stocks"
            agg["sensitivities"] = {
                "set50_stocks": aggregate(
                    [e for e in rows if e.get("universe") == "set50_stocks"])
            }
            summaries[sid] = agg
    else:
        for sid in ("neglect-liquidity", "liquidity-gated-momentum"):
            combined = []
            for universe in ("set100_stocks", "set50_stocks"):
                path = report_dir / f"ledger_{sid}_{universe}.csv"
                df = load_ledger(path)
                eps = basket_episodes(df, sid, universe)
                combined.extend(eps)
                all_eps.extend(eps)
            summaries[sid] = aggregate(combined)

    payload = write_outputs(all_eps, summaries, args.outdir)
    print(json.dumps({"ok": True, "episodes": len(all_eps),
                      "summaries": {k: v.get("episodes") for k, v in summaries.items()},
                      "outdir": args.outdir}, indent=2))


if __name__ == "__main__":
    main()
