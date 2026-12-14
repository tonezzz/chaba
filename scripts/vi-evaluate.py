#!/usr/bin/env python3
"""vi-evaluate.py — systematic strategy evaluation harness (DEV-2430 slice 1).

One metrics contract for every strategy, so decisions rest on comparable
numbers instead of one-off backtest reports. Reuses vi-backtest.py's
point-in-time data infra (cached Yahoo fundamentals-timeseries + daily
bars, 150d publication lag, adjclose total-return forward returns).

Model:
  * A STRATEGY is a declarative signal spec (see STRATEGIES). Every
    strategy produces one raw numeric signal per (symbol, score_date);
    the harness converts it to cross-sectional percentile ranks per date
    and evaluates everything downstream identically — no strategy gets
    its own bespoke scoring path.
  * Signal kinds: "rank_combo" (weighted directional percentile ranks of
    PIT fundamental metrics, optionally two-level vi-style component
    aggregation), "price" (momentum/volatility features computed PIT
    from bars), "random" (seeded control).
  * EVALUATION per strategy per horizon (3/6/12m forward):
      - per-date Spearman IC: mean, t, ICIR, fraction positive
      - IC by calendar year (decay detection)
      - quintile mean/median/excess returns, Q5-Q1 spread, hit rate
      - portfolio sim: quarterly-rebalanced top-quintile equal weight,
        compounded 3m forward returns vs equal-weight universe bench;
        CAGR, excess CAGR, Sharpe, max drawdown, mean turnover, and
        net-of-cost excess at COST_RATES round-trip assumptions
  * Floors: a date needs >=8 ranked names to enter IC stats; a strategy
    needs >=MIN_OBS observations overall, else INSUFFICIENT-DATA.
  * The scoreboard ranks strategies by net-of-cost excess CAGR at the
    base cost rate. Deflated-Sharpe multiple-testing correction is
    slice 2 — until then, treat any single winner as provisional and
    read the random-control row for what luck looks like.

Usage:
    vi-evaluate.py                 # full run -> docs/reports/vi-eval-<date>.{json,md}
    vi-evaluate.py --limit 12      # smoke test on first N universe names
    vi-evaluate.py --refresh       # refetch fundamentals/bars
    vi-evaluate.py --strategy vi-v1,mom-12-1   # subset
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import math
import statistics
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "data" / "vi-eval"
SCORE_START = "2022-06-30"
SCORE_END = "2026-09-30"
HORIZONS = (3, 6, 12)
MIN_PER_DATE = 8
MIN_OBS = 60
MIN_SIM_DATES = 8
COST_RATES = (0.0015, 0.0030)   # round-trip per unit turnover
BASE_COST = 0.0015
TOP_N_MIN = 5                   # portfolio floor even if quintile smaller


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vib = _load("vi_backtest", ROOT / "scripts" / "vi-backtest.py")
viscore = _load("vi_score", ROOT / "scripts" / "vi-score.py")

# ------------------------------------------------------- strategy specs --
# flat: {metric: (weight, direction)} — direction +1 higher-is-better.
# two_level: uses vi component structure (METRIC_MAP + WEIGHTS) with an
# optional component drop-list and metric override map.

VI_COMPONENTS = dict(vib.WEIGHTS)


def _vi_metric_map(v2: bool) -> dict:
    return dict(vib.METRIC_MAP_V2 if v2 else vib.METRIC_MAP)


STRATEGIES: dict[str, dict] = {
    "vi-v1": {
        "kind": "rank_combo", "mode": "two_level", "v2": False,
        "desc": "validated vi rank score (Phase-2 weights, v1 earnings)"},
    "vi-v2": {
        "kind": "rank_combo", "mode": "two_level", "v2": True,
        "desc": "v1 + ni_swing in consistency, mid-cycle earnings yield"},
    "vi-v1-no-valuation": {
        "kind": "rank_combo", "mode": "two_level", "v2": False,
        "drop_components": ["valuation"],
        "desc": "v1 minus valuation component — tests where the edge lives"},
    "vi-v1-no-quality": {
        "kind": "rank_combo", "mode": "two_level", "v2": False,
        "drop_components": ["profitability", "consistency", "moat"],
        "desc": "v1 minus quality pillars (verdict said edge is NOT here)"},
    "valuation-only": {
        "kind": "rank_combo", "mode": "flat",
        "metrics": {"earnings_yield": (1, +1), "fcf_yield": (1, +1),
                    "pe": (1, -1), "pb": (1, -1)},
        "min_metrics": 2,
        "desc": "pure value: earnings/fcf yield, low pe/pb"},
    "quality-profitability": {
        "kind": "rank_combo", "mode": "flat",
        "metrics": {"roe": (1, +1), "roic": (1, +1), "op_margin": (1, +1),
                    "gp_margin": (1, +1), "op_roa": (1, +1)},
        "min_metrics": 3,
        "desc": "pure quality/profitability ranks"},
    "consistency-only": {
        "kind": "rank_combo", "mode": "flat",
        "metrics": {"ni_frac_pos": (1, +1), "fcf_frac_pos": (1, +1),
                    "ocf_frac_pos": (1, +1)},
        "min_metrics": 2,
        "desc": "positive-year fractions only"},
    "balance-sheet-only": {
        "kind": "rank_combo", "mode": "flat",
        "metrics": {"nd_ebitda": (1, -1), "int_coverage": (1, +1),
                    "net_debt_assets": (1, -1)},
        "min_metrics": 2,
        "desc": "leverage/coverage ranks only"},
    "dividend-owner": {
        "kind": "rank_combo", "mode": "flat",
        "metrics": {"div_yield_ttm": (1, +1), "div_consistency": (1, +1)},
        "min_metrics": 1,
        "desc": "dividend yield + consistency (owner-proxy)"},
    "mom-12-1": {
        "kind": "price", "signal": "mom_12_1", "direction": +1,
        "desc": "12-1 month price momentum"},
    "mom-6-1": {
        "kind": "price", "signal": "mom_6_1", "direction": +1,
        "desc": "6-1 month price momentum"},
    "low-vol": {
        "kind": "price", "signal": "vol_12m", "direction": -1,
        "desc": "low 12m daily-return volatility"},
    "random-control": {
        "kind": "random", "seed": 42,
        "desc": "seeded hash of symbol+date, reshuffled each quarter — the null hypothesis"},
}


# --------------------------------------------------------- price features --

def price_features(bars: list, sd_ts: int) -> dict:
    """PIT momentum/volatility features at a score date from adjclose."""
    times = [b[0] for b in bars]
    adj = [b[6] for b in bars]
    end = bisect.bisect_right(times, sd_ts) - 1
    if end < 30:
        return {}
    out = {}

    def adj_at(ts_target: int) -> float | None:
        i = bisect.bisect_right(times, ts_target) - 1
        if i < 0:
            return None
        return adj[i]

    one_m = sd_ts - 31 * 86400
    a_end, a_1m = adj[end], adj_at(one_m)
    for months, key in ((12, "mom_12_1"), (6, "mom_6_1")):
        a_start = adj_at(sd_ts - (months + 1) * 31 * 86400)
        if a_start and a_1m and a_start > 0 and a_1m > 0:
            out[key] = a_1m / a_start - 1.0
    # vol: stdev of daily log returns over trailing 12m ending at sd
    lo = sd_ts - 366 * 86400
    rets = []
    for i in range(1, end + 1):
        if times[i] < lo:
            continue
        if adj[i - 1] > 0 and adj[i] > 0:
            rets.append(math.log(adj[i] / adj[i - 1]))
    if len(rets) >= 100:
        out["vol_12m"] = statistics.stdev(rets) * math.sqrt(252)
    return out


# ------------------------------------------------------------ panel build --

def build_panel(per_sym: dict[str, dict], score_dates: list[str],
                refresh: bool) -> list[dict]:
    """Raw PIT metric rows per (sym, date), cached — strategy-independent."""
    cache = EVAL_DIR / "panel-th.json"
    want_syms = sorted(per_sym)
    if cache.exists() and not refresh:
        try:
            blob = json.loads(cache.read_text())
            rows = blob.get("rows") if isinstance(blob, dict) else blob
            cached_syms = sorted(blob.get("syms") or []) \
                if isinstance(blob, dict) else []
            if rows and rows[0].get("_v") == 2 \
                    and cached_syms == want_syms:
                print(f"panel cache hit: {len(rows)} rows", flush=True)
                return rows
            print("panel cache stale (universe changed) — rebuilding",
                  flush=True)
        except (OSError, json.JSONDecodeError, AttributeError, IndexError):
            pass
    rows = []
    for sym, rec in sorted(per_sym.items()):
        bars = rec["bars"].get("bars") or []
        for sd in score_dates:
            m = vib.metrics_at(rec["ts"], rec["bars"], sd, scorer="v1")
            if not m:
                continue
            # v2 mid-cycle earnings variant as a separate field
            if m.get("ni_swing") and m["ni_swing"] > 2.0 \
                    and m.get("ni_mid") and m.get("mktcap"):
                m["earnings_yield_v2"] = m["ni_mid"] / m["mktcap"]
            else:
                m["earnings_yield_v2"] = m.get("earnings_yield")
            sd_ts = vib._ts(sd)
            m.update(price_features(bars, sd_ts))
            m.update({"sym": sym, "date": sd, "_v": 2})
            rows.append(m)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"syms": want_syms, "rows": rows}))
    print(f"panel built: {len(rows)} rows "
          f"({len({r['sym'] for r in rows})} syms, "
          f"{len({r['date'] for r in rows})} dates)", flush=True)
    return rows


# --------------------------------------------------------------- signals --

def _rank_map(vals: list[tuple[str, float]]) -> dict[str, float]:
    """Average-tie percentile ranks in (0,1] keyed by row id."""
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i][1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]][1] == vals[order[i]][1]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = r / n
        i = j + 1
    return {vals[i][0]: ranks[i] for i in range(n)}


def compute_signals(rows: list[dict], strat_id: str, spec: dict) -> dict:
    """{(sym,date): raw signal}. Missing/None = excluded."""
    by_date: dict[str, list[dict]] = {}
    for r in rows:
        by_date.setdefault(r["date"], []).append(r)
    out: dict[tuple, float] = {}

    if spec["kind"] == "random":
        seed = spec.get("seed", 42)
        for r in rows:
            h = zlib.crc32(f"{seed}:{r['sym']}:{r['date']}".encode()) % 10000
            out[(r["sym"], r["date"])] = float(h)
        return out

    if spec["kind"] == "price":
        key, direc = spec["signal"], spec.get("direction", +1)
        for sd, grp in by_date.items():
            vals = [(r["sym"], r[key])
                    for r in grp
                    if isinstance(r.get(key), (int, float))
                    and math.isfinite(r[key])]
            for sym, v in vals:
                out[(sym, sd)] = direc * v
        return out

    # rank_combo: directional percentile ranks per date, weighted mean
    if spec["mode"] == "two_level":
        mmap = _vi_metric_map(spec.get("v2", False))
        if spec.get("v2"):
            # route valuation through mid-cycle earnings variant
            mmap = dict(mmap)
        drop = set(spec.get("drop_components") or [])
        weights = {c: w for c, w in VI_COMPONENTS.items() if c not in drop}
        for sd, grp in by_date.items():
            syms = [r["sym"] for r in grp]
            metric_rank: dict[str, dict[str, float]] = {}
            for metric, (comp, direction) in mmap.items():
                if comp in drop:
                    continue
                src = ("earnings_yield_v2"
                       if (spec.get("v2") and metric == "earnings_yield")
                       else metric)
                vals = [(r["sym"], r[src])
                        for r in grp
                        if isinstance(r.get(src), (int, float))
                        and math.isfinite(r[src])]
                rk = _rank_map(vals)
                for sym, v in vals:
                    rr = rk[sym]
                    metric_rank.setdefault(sym, {})[metric] = (
                        rr if direction > 0
                        else 1.0 - rr + 1.0 / max(len(vals), 1))
            for r in grp:
                sym = r["sym"]
                comps = {}
                for comp in weights:
                    rs = [metric_rank[sym][m]
                          for m, (c, _) in mmap.items()
                          if c == comp and c not in drop
                          and m in metric_rank.get(sym, {})]
                    if rs:
                        comps[comp] = sum(rs) / len(rs)
                if len(comps) >= vib.MIN_COMPONENTS or (
                        drop and len(comps) >= max(2, len(weights) - 1)):
                    wsum = sum(weights[c] for c in comps)
                    out[(sym, sd)] = sum(
                        weights[c] * comps[c] for c in comps) / wsum
        return out

    # flat
    metrics = spec["metrics"]
    min_m = spec.get("min_metrics", max(1, len(metrics) - 1))
    for sd, grp in by_date.items():
        metric_rank: dict[str, dict[str, float]] = {}
        for metric, (w, direction) in metrics.items():
            vals = [(r["sym"], r[metric])
                    for r in grp
                    if isinstance(r.get(metric), (int, float))
                    and math.isfinite(r[metric])]
            rk = _rank_map(vals)
            for sym, v in vals:
                rr = rk[sym]
                metric_rank.setdefault(sym, {})[metric] = (
                    rr if direction > 0
                    else 1.0 - rr + 1.0 / max(len(vals), 1))
        for r in grp:
            sym = r["sym"]
            acc, wsum, cnt = 0.0, 0.0, 0
            for metric, (w, _) in metrics.items():
                if metric in metric_rank.get(sym, {}):
                    acc += w * metric_rank[sym][metric]
                    wsum += w
                    cnt += 1
            if cnt >= min_m and wsum > 0:
                out[(sym, sd)] = acc / wsum
    return out


# ------------------------------------------------------------ evaluation --

def attach_returns(rows: list[dict], per_sym: dict[str, dict],
                   score_dates: list[str]) -> tuple[dict, dict]:
    """fwd returns per (sym,date) + per-date universe bench means.
    Returns (fwd[(sym,date)] = {mo: ret}, bench[(date,mo)] = mean)."""
    fr_cache = {sym: vib.fwd_returns(rec["bars"])
                for sym, rec in per_sym.items()}
    times_cache = {sym: [b[0] for b in rec["bars"]["bars"]]
                   for sym, rec in per_sym.items()}
    fwd: dict[tuple, dict] = {}
    bench_vals: dict[tuple, list] = {}
    for sym, fr in fr_cache.items():
        times = times_cache[sym]
        for sd in score_dates:
            i = bisect.bisect_left(times, vib._ts(sd))
            if i >= len(times):
                continue
            row = fr.get(i) or {}
            if row:
                fwd[(sym, sd)] = row
                for mo in HORIZONS:
                    if mo in row:
                        bench_vals.setdefault((sd, mo), []).append(row[mo])
    bench = {k: sum(v) / len(v) for k, v in bench_vals.items() if v}
    return fwd, bench


def evaluate(strat_id: str, spec: dict, signals: dict, rows: list[dict],
             fwd: dict, bench: dict, score_dates: list[str]) -> dict:
    res: dict = {"id": strat_id, "desc": spec.get("desc", ""),
                 "kind": spec["kind"], "horizons": {}, "warnings": []}
    by_date: dict[str, list[str]] = {}
    for (sym, sd) in signals:
        by_date.setdefault(sd, []).append(sym)

    for mo in HORIZONS:
        per_date_ic = []
        n_obs = 0
        quint_ret: dict[int, list[float]] = {q: [] for q in range(5)}
        quint_exc: dict[int, list[float]] = {q: [] for q in range(5)}
        hits = []
        for sd in score_dates:
            syms = [s for s in by_date.get(sd, [])
                    if (s, sd) in fwd and mo in fwd[(s, sd)]]
            if len(syms) < MIN_PER_DATE:
                continue
            xs = [signals[(s, sd)] for s in syms]
            ys = [fwd[(s, sd)][mo] for s in syms]
            ic = vib._spearman(xs, ys)
            if ic is not None:
                per_date_ic.append((sd, ic, len(syms)))
            n_obs += len(syms)
            order = sorted(syms, key=lambda s: signals[(s, sd)])
            nq = len(order)
            bm = sum(ys) / len(ys)
            for i, s in enumerate(order):
                q = min(i * 5 // nq, 4)
                rr = fwd[(s, sd)][mo]
                quint_ret[q].append(rr)
                quint_exc[q].append(rr - bm)
            top = order[nq - max(1, nq // 5):]
            hits.append(sum(1 for s in top
                            if fwd[(s, sd)][mo] > bm) / len(top))
        ics = [v for _, v, _ in per_date_ic]
        h: dict = {"n_obs": n_obs, "n_dates": len(per_date_ic)}
        if n_obs >= MIN_OBS and len(ics) >= 4:
            mean_ic = statistics.mean(ics)
            sd_ic = statistics.stdev(ics) if len(ics) > 1 else None
            h["ic_mean"] = mean_ic
            h["ic_t"] = (mean_ic / (sd_ic / math.sqrt(len(ics)))
                         if sd_ic else None)
            h["icir"] = (mean_ic / sd_ic) if sd_ic else None
            h["ic_pos_frac"] = sum(1 for v in ics if v > 0) / len(ics)
            h["ic_by_year"] = {}
            years: dict[str, list[float]] = {}
            for d, v, _ in per_date_ic:
                years.setdefault(d[:4], []).append(v)
            for y, vs in sorted(years.items()):
                h["ic_by_year"][y] = round(statistics.mean(vs), 4)
            h["quintile_mean"] = {
                str(q): (statistics.mean(quint_ret[q])
                         if quint_ret[q] else None) for q in range(5)}
            h["quintile_excess_mean"] = {
                str(q): round(statistics.mean(quint_exc[q]), 5)
                if quint_exc[q] else None for q in range(5)}
            q0, q4 = h["quintile_mean"]["0"], h["quintile_mean"]["4"]
            h["spread_q5_q1"] = ((q4 - q0)
                                 if q0 is not None and q4 is not None
                                 else None)
            h["hit_rate_top"] = statistics.mean(hits) if hits else None
        else:
            h["note"] = "INSUFFICIENT-DATA"
        res["horizons"][str(mo)] = h

    # ---- portfolio simulation: quarterly top-quintile, 3m forward ----
    mo = 3
    sim_dates = []
    port_series, bench_series, tover_series = [], [], []
    prev_members: set[str] = set()
    for sd in score_dates:
        syms = [s for s in by_date.get(sd, [])
                if (s, sd) in fwd and mo in fwd[(s, sd)]]
        if len(syms) < MIN_PER_DATE:
            continue
        order = sorted(syms, key=lambda s: -signals[(s, sd)])
        n_top = max(TOP_N_MIN, len(order) // 5)
        members = order[:n_top]
        pret = sum(fwd[(s, sd)][mo] for s in members) / len(members)
        bm = bench.get((sd, mo))
        if bm is None:
            continue
        if prev_members:
            changed = len([s for s in members if s not in prev_members])
            tover_series.append(changed / len(members))
        prev_members = set(members)
        sim_dates.append(sd)
        port_series.append(pret)
        bench_series.append(bm)
    sim: dict = {"n_periods": len(sim_dates)}
    if len(sim_dates) >= MIN_SIM_DATES:
        def compound(rs):
            x = 1.0
            for r in rs:
                x *= 1.0 + r
            return x
        years = (vib._ts(sim_dates[-1]) - vib._ts(sim_dates[0])) \
            / (365.25 * 86400) + 0.25
        gross_tot = compound(port_series)
        bench_tot = compound(bench_series)
        cagr = gross_tot ** (1 / years) - 1 if years > 0 else None
        bench_cagr = bench_tot ** (1 / years) - 1 if years > 0 else None
        mean_to = (statistics.mean(tover_series)
                   if tover_series else None)
        net = {}
        for cr in COST_RATES:
            drag = (mean_to or 0.5) * cr
            net_series = [r - drag for r in port_series]
            net_tot = compound(net_series)
            nc = net_tot ** (1 / years) - 1 if years > 0 else None
            net[f"{cr:.4f}"] = {
                "cagr": nc,
                "excess": (nc - bench_cagr)
                if nc is not None and bench_cagr is not None else None}
        # sharpe of quarterly returns, maxdd on gross path
        if len(port_series) > 2:
            m_ = statistics.mean(port_series)
            s_ = statistics.stdev(port_series)
            sharpe = (m_ / s_ * 2.0) if s_ else None
        else:
            sharpe = None
        peak, maxdd = 1.0, 0.0
        x = 1.0
        for r in port_series:
            x *= 1.0 + r
            peak = max(peak, x)
            maxdd = min(maxdd, x / peak - 1.0)
        sim.update({
            "first": sim_dates[0], "last": sim_dates[-1],
            "years": round(years, 2),
            "cagr_gross": cagr, "bench_cagr": bench_cagr,
            "excess_cagr_gross": (cagr - bench_cagr)
            if cagr is not None and bench_cagr is not None else None,
            "net": net,
            "mean_turnover": mean_to,
            "sharpe_q_ann": sharpe,
            "max_drawdown": maxdd,
            "total_gross": gross_tot - 1, "total_bench": bench_tot - 1,
        })
    else:
        sim["note"] = "INSUFFICIENT-DATA"
    res["portfolio_sim"] = sim
    return res


# -------------------------------------------------------------- report --

def _pct(x, nd=1):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def write_report(path_md: Path, payload: dict) -> None:
    results = payload["results"]
    lines = [
        f"# vi-eval scoreboard — strategy evaluation "
        f"({payload['generated_at'][:10]})",
        "",
        f"TH universe {payload['n_universe']} names, "
        f"{payload['n_dates']} quarterly score dates "
        f"({payload['score_dates'][0]}..{payload['score_dates'][-1]}), "
        f"PIT fundamentals (150d lag), adjclose total return. "
        f"Harness: scripts/vi-evaluate.py (DEV-2430 slice 1).",
        "",
        "Every strategy is reduced to a per-date cross-sectional signal "
        "and evaluated through the identical path. Random-control shows "
        "what luck looks like — any strategy not clearly beating it on "
        "multiple measures is not evidence of edge.",
        "",
        "## Scoreboard (ranked by net excess CAGR @ "
        f"{BASE_COST * 100:.2f}% round-trip cost)",
        "",
        "| # | strategy | IC mean (12m) | ICIR | IC+ frac | IC by year "
        "(12m) | Q5-Q1 (12m) | hit% | CAGR net | **excess net** | "
        "Sharpe | maxDD | turnover |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    ranked = sorted(
        results,
        key=lambda r: -((r["portfolio_sim"].get("net") or {})
                        .get(f"{BASE_COST:.4f}", {})
                        .get("excess") or -99))
    for i, r in enumerate(ranked, 1):
        h12 = r["horizons"].get("12") or {}
        sim = r["portfolio_sim"]
        net = (sim.get("net") or {}).get(f"{BASE_COST:.4f}") or {}
        byyr = h12.get("ic_by_year") or {}
        yr_s = " ".join(f"{y}:{v:+.2f}" for y, v in sorted(byyr.items()))
        lines.append(
            f"| {i} | {r['id']} | {_f(h12.get('ic_mean'))} | "
            f"{_f(h12.get('icir'), 2)} | {_pct(h12.get('ic_pos_frac'), 0)}"
            f" | {yr_s or '—'} | {_pct(h12.get('spread_q5_q1'))} | "
            f"{_pct(h12.get('hit_rate_top'), 0)} | "
            f"{_pct(net.get('cagr'))} | **{_pct(net.get('excess'))}** | "
            f"{_f(sim.get('sharpe_q_ann'), 2)} | "
            f"{_pct(sim.get('max_drawdown'))} | "
            f"{_pct(sim.get('mean_turnover'), 0)} |")
    lines += [
        "",
        "## Per-horizon IC detail",
        "",
        "| strategy | horizon | n obs | dates | IC mean | t | IC+ frac "
        "| Q5-Q1 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        for mo in HORIZONS:
            h = r["horizons"].get(str(mo)) or {}
            if h.get("note"):
                lines.append(f"| {r['id']} | {mo}m | {h.get('n_obs', 0)} "
                             f"| — | INSUFFICIENT | | | |")
                continue
            lines.append(
                f"| {r['id']} | {mo}m | {h.get('n_obs')} | "
                f"{h.get('n_dates')} | {_f(h.get('ic_mean'))} | "
                f"{_f(h.get('ic_t'), 1)} | {_pct(h.get('ic_pos_frac'), 0)}"
                f" | {_pct(h.get('spread_q5_q1'))} |")
    lines += [
        "",
        "## Cost sensitivity (excess CAGR, net)",
        "",
        "| strategy | gross excess | net @0.15% | net @0.30% |",
        "|---|---|---|---|",
    ]
    for r in results:
        sim = r["portfolio_sim"]
        n15 = (sim.get("net") or {}).get("0.0015") or {}
        n30 = (sim.get("net") or {}).get("0.0030") or {}
        lines.append(
            f"| {r['id']} | {_pct(sim.get('excess_cagr_gross'))} | "
            f"{_pct(n15.get('excess'))} | {_pct(n30.get('excess'))} |")
    lines += [
        "",
        "## Caveats (inherited from vi-backtest method)",
        "",
        "- Survivorship-biased universe (today's liquid SET names).",
        "- Yahoo restatements leak into 'PIT' fundamentals.",
        "- Overlapping forward windows across quarterly dates -> "
        "t-stats optimistic; IC distribution + quintile spreads primary.",
        "- Portfolio sim compounds quarterly 3m forwards — no slippage "
        "beyond the flat cost drag, equal-weight assumption.",
        "- NO multiple-testing correction yet (slice 2): with "
        f"{len(results)} strategies on one dataset, the best result is "
        "partly selection. Compare against random-control, and treat "
        "small margins over it as noise.",
        "",
    ]
    path_md.write_text("\n".join(lines))


# ----------------------------------------------------------------- main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--strategy", default="",
                    help="comma list subset of strategy ids")
    ap.add_argument("--out-prefix", default="vi-eval")
    args = ap.parse_args()

    want = ([s.strip() for s in args.strategy.split(",") if s.strip()]
            or list(STRATEGIES))
    unknown = [s for s in want if s not in STRATEGIES]
    if unknown:
        print(f"unknown strategies: {unknown}", file=sys.stderr)
        return 2

    thai = viscore.thai_universe(args.thai, args.refresh)
    universe = [(s, "TH") for s in thai]
    if args.limit:
        universe = universe[: args.limit]
    score_dates = vib.quarter_ends(SCORE_START, SCORE_END)
    print(f"universe={len(universe)} score_dates={len(score_dates)}",
          flush=True)

    per_sym: dict[str, dict] = {}

    def work(item):
        sym, region = item
        ts = vib.fetch_timeseries(sym, args.refresh)
        bars_rec = vib.fetch_bars(sym, args.refresh)
        return sym, {"region": region, "ts": ts, "bars": bars_rec}

    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(work, u): u for u in universe}
        for fut in as_completed(futs):
            sym, _ = futs[fut]
            done += 1
            try:
                s, rec = fut.result()
                per_sym[s] = rec
            except Exception as e:  # noqa: BLE001
                print(f"[{done}/{len(universe)}] {sym}: FETCH FAIL {e}",
                      file=sys.stderr)
            if done % 20 == 0:
                print(f"  fetched {done}/{len(universe)}", flush=True)
    print(f"fetched ok={len(per_sym)}", flush=True)

    rows = build_panel(per_sym, score_dates, args.refresh)
    fwd, bench = attach_returns(rows, per_sym, score_dates)

    results = []
    for sid in want:
        spec = STRATEGIES[sid]
        signals = compute_signals(rows, sid, spec)
        r = evaluate(sid, spec, signals, rows, fwd, bench, score_dates)
        r["n_signals"] = len(signals)
        results.append(r)
        h12 = r["horizons"].get("12") or {}
        net = (r["portfolio_sim"].get("net") or {}).get(
            f"{BASE_COST:.4f}") or {}
        print(f"  {sid}: IC12={_f(h12.get('ic_mean'))} "
              f"excess_net={_pct(net.get('excess'))}", flush=True)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "contract_version": 1,
        "n_universe": len(universe), "n_fetched": len(per_sym),
        "n_dates": len(score_dates), "score_dates": score_dates,
        "horizons": list(HORIZONS),
        "cost_rates": list(COST_RATES), "base_cost": BASE_COST,
        "floors": {"min_per_date": MIN_PER_DATE, "min_obs": MIN_OBS,
                   "min_sim_dates": MIN_SIM_DATES},
        "results": results,
    }
    stamp = f"{datetime.now():%Y-%m-%d}"
    out_json = ROOT / "docs" / "reports" / f"{args.out_prefix}-{stamp}.json"
    out_md = ROOT / "docs" / "reports" / f"{args.out_prefix}-{stamp}.md"
    out_json.write_text(json.dumps(payload, indent=1, default=str))
    write_report(out_md, payload)
    print(f"\nwrote {out_json}\nwrote {out_md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
