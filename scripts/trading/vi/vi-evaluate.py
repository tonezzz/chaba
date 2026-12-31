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
  * Optional spec modifiers (any kind):
      - "regime": {field, agg, op, value} — a per-date market gate.
        agg over the cross-section (median|mean|frac_pos) of a panel
        field; dates failing op/value emit NO signals (flat/cash).
        This is the skill-gym regime-conditioning primitive — e.g.
        trade momentum only when median mom_6_1 > 0.
      - "products": [{a, b, weight, dir_a?, dir_b?, combine?}] —
        rank_combo flat mode only. Interaction terms: the product
        (combine="mul", default) or agreement (combine="agree") of the
        two fields' directional percentile ranks, weighted into the
        same signal sum. Lets a skill express "value works only when
        momentum confirms" style conditioning without new data.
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
    vi-evaluate.py --sealed-from 2025-01-01   # move the seal boundary
    vi-evaluate.py --sealed        # + sealed-OOS pass (job host / vi-eval-refresh)
    vi-evaluate.py --rescore docs/reports/vi-eval-2026-12-16.json
                                   # recompute net columns + stats at the
                                   # current COST_RATES/BASE_COST, no refetch
"""
from __future__ import annotations

import argparse
import bisect
import getpass
import importlib.util
import json
import math
import socket
import statistics
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = ROOT / "data" / "vi-eval"
SCORE_START = "2022-06-30"
SCORE_END = "2026-09-30"
HORIZONS = (3, 6, 12)
MIN_PER_DATE = 8
MIN_OBS = 60
MIN_SIM_DATES = 8
COST_RATES = (0.0015, 0.0030, 0.0040)   # round-trip per unit turnover
BASE_COST = 0.0030   # headline rate; 0.0040 matches live vi-paper COST_RT
TOP_N_MIN = 5                   # portfolio floor even if quintile smaller

# ---------------------------------------------------------- sealed OOS --
# DEV-2430 slice 5 (card skill-gym-slice5-sealed-oos): the trailing
# SEAL_QUARTERS quarterly score dates are the sealed holdout. Default
# runs evaluate only the pre-seal ("tuning") window so dispatch/dev
# sessions can never see sealed verdicts; the sealed pass runs ONLY
# under the monthly vi-eval-refresh.service unit (auto-detected via
# /proc/self/cgroup) or with an explicit --sealed flag on the job
# host. Sealed verdicts are written to data/vi-eval/sealed/ — inside
# the gitignored data/ tree, so they can never be committed or pushed —
# and every write is appended to data/vi-eval/sealed-audit.jsonl.
# Protocol: docs/kb/skill-gym.md "Sealed window".

SEAL_QUARTERS = 8
SEALED_DIR = EVAL_DIR / "sealed"
SEALED_AUDIT = EVAL_DIR / "sealed-audit.jsonl"
SEALED_JOB_UNIT = "vi-eval-refresh.service"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vib = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
viscore = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")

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


# ------------------------------------------------------ skill registry --
# DEV-2430 slice 4: agent-submitted skills live in skills/*.yml and merge
# into the strategy set under a `skill-` namespace so they can never
# shadow the builtins. Schema (see docs/kb/skill-gym.md):
#   id, version, author_agent, parent_card, evidence_pointer,
#   strategy_spec (same shape as the STRATEGIES entries above),
#   provenance{episode_source, created}

SKILLS_DIR = ROOT / "skills"
SKILL_ID_PREFIX = "skill-"
SKILL_REQUIRED = ("id", "version", "author_agent", "parent_card",
                  "evidence_pointer", "strategy_spec", "provenance")


def _validate_skill(doc: dict, path: Path) -> list[str]:
    errs = []
    if not isinstance(doc, dict):
        return [f"{path}: top level must be a mapping"]
    for k in SKILL_REQUIRED:
        if k not in doc:
            errs.append(f"{path}: missing required key '{k}'")
    sid = doc.get("id")
    if sid is not None and (not isinstance(sid, str)
                            or not sid.replace("-", "").replace("_", "")
                            .isalnum()):
        errs.append(f"{path}: id must be a slug string, got {sid!r}")
    spec = doc.get("strategy_spec")
    if spec is not None:
        if not isinstance(spec, dict):
            errs.append(f"{path}: strategy_spec must be a mapping")
            return errs
        if spec.get("kind") not in ("rank_combo", "price", "random"):
            errs.append(f"{path}: strategy_spec.kind must be one of "
                        f"rank_combo|price|random, got {spec.get('kind')!r}")
        reg = spec.get("regime")
        if reg is not None:
            if not isinstance(reg, dict) or not reg.get("field") \
                    or reg.get("op") not in ("gt", "ge", "lt", "le") \
                    or not isinstance(reg.get("value"), (int, float)):
                errs.append(f"{path}: strategy_spec.regime must be "
                            "{field, agg?: median|mean|frac_pos, "
                            "op: gt|ge|lt|le, value: number}")
        prods = spec.get("products")
        if prods is not None:
            if spec.get("kind") != "rank_combo" \
                    or spec.get("mode") == "two_level":
                errs.append(f"{path}: strategy_spec.products is only "
                            "valid for rank_combo flat mode")
            elif not isinstance(prods, list):
                errs.append(f"{path}: strategy_spec.products must be a "
                            "list of {a, b, weight, ...}")
            else:
                for i, p in enumerate(prods):
                    if not isinstance(p, dict) or not p.get("a") \
                            or not p.get("b"):
                        errs.append(f"{path}: products[{i}] needs "
                                    "string fields a and b")
                    elif not isinstance(p.get("weight", 1),
                                        (int, float)):
                        errs.append(f"{path}: products[{i}].weight must "
                                    "be a number")
    return errs


def load_skill_registry(skills_dir: Path | None = None,
                        strict: bool = False) -> tuple[dict, list[str]]:
    """Read skills/*.yml -> ({eval_id: strategy_spec}, errors).

    eval_id is `skill-<id>` — skills can never collide with the 13
    builtins. strict=True raises RuntimeError on the first bad file
    (used by the eval door); the monthly run uses strict=False and
    skips bad files with a warning so one malformed skill can't kill
    the scoreboard."""
    sdir = Path(skills_dir) if skills_dir else SKILLS_DIR
    out: dict[str, dict] = {}
    errors: list[str] = []
    if not sdir.is_dir():
        return out, errors
    for path in sorted(sdir.glob("*.yml")) + sorted(sdir.glob("*.yaml")):
        try:
            doc = yaml.safe_load(path.read_text())
        except (OSError, yaml.YAMLError) as e:
            errors.append(f"{path}: YAML parse error: {e}")
            if strict:
                raise RuntimeError(errors[-1])
            continue
        errs = _validate_skill(doc or {}, path)
        if errs:
            errors.extend(errs)
            if strict:
                raise RuntimeError("; ".join(errs))
            continue
        spec = dict(doc["strategy_spec"])
        eval_id = SKILL_ID_PREFIX + doc["id"]
        if eval_id in out:
            errors.append(f"{path}: duplicate skill id {doc['id']!r}")
            if strict:
                raise RuntimeError(errors[-1])
            continue
        desc = spec.get("desc") or ""
        tag = (f"[skill {doc['id']} v{doc.get('version')}]"
               f" author={doc.get('author_agent')}")
        spec["desc"] = f"{desc} {tag}".strip()
        spec["_skill"] = {k: doc[k] for k in SKILL_REQUIRED}
        out[eval_id] = spec
    return out, errors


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


def _component_weights(spec: dict, drop: set) -> dict:
    """two_level component weights: explicit `component_weights` map
    (zero/negative entries dropped) wins over the vi-v1 WEIGHTS minus
    `drop_components`. Malformed entries are skipped, never fatal."""
    cw = spec.get("component_weights")
    if cw:
        weights = {}
        for c, w in cw.items():
            try:
                w = float(w)
            except (TypeError, ValueError):
                continue
            if w > 0 and c not in drop:
                weights[c] = w
        if weights:
            return weights
    return {c: w for c, w in VI_COMPONENTS.items() if c not in drop}


def _regime_dates(rows: list[dict], spec: dict) -> set[str] | None:
    """Optional per-date market gate -> allowed score dates, or None
    when the spec has no `regime` block. The aggregate is cross-sectional
    over the panel (median/mean/frac_pos of `field`), so it is a market
    regime proxy, not a per-name filter. A date with no finite values
    for the field fails closed (excluded). Gate stats are recorded on
    spec["_gate"] so evaluate() can surface them in warnings."""
    reg = spec.get("regime")
    if not reg:
        return None
    field = reg.get("field")
    agg = reg.get("agg", "median")
    op = reg.get("op")
    val = reg.get("value")
    ops = {"gt": lambda a, b: a > b, "ge": lambda a, b: a >= b,
           "lt": lambda a, b: a < b, "le": lambda a, b: a <= b}
    by_date: dict[str, list[float]] = {}
    for r in rows:
        v = r.get(field)
        if isinstance(v, (int, float)) and math.isfinite(v):
            by_date.setdefault(r["date"], []).append(float(v))
    allowed: set[str] = set()
    for d, vs in by_date.items():
        if agg == "median":
            a = statistics.median(vs)
        elif agg == "mean":
            a = sum(vs) / len(vs)
        elif agg == "frac_pos":
            a = sum(1 for v in vs if v > 0) / len(vs)
        else:
            a = statistics.median(vs)
        if ops[op](a, val):
            allowed.add(d)
    spec["_gate"] = {"field": field, "agg": agg, "op": op, "value": val,
                     "dates_passed": len(allowed),
                     "dates_total": len(by_date)}
    return allowed


def compute_signals(rows: list[dict], strat_id: str, spec: dict) -> dict:
    """{(sym,date): raw signal}. Missing/None = excluded."""
    gate = _regime_dates(rows, spec)
    if gate is not None:
        rows = [r for r in rows if r["date"] in gate]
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
        explicit = bool(drop) or bool(spec.get("component_weights"))
        weights = _component_weights(spec, drop)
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
                        explicit and len(comps) >= max(2, len(weights) - 1)):
                    wsum = sum(weights[c] for c in comps)
                    out[(sym, sd)] = sum(
                        weights[c] * comps[c] for c in comps) / wsum
        return out

    # flat
    metrics = spec.get("metrics") or {}
    min_m = spec.get("min_metrics", max(1, len(metrics) - 1))
    prods = spec.get("products") or []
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
        # product terms: interaction value per sym -> its own
        # percentile rank, so terms mix on the same (0,1] scale as
        # metric ranks regardless of combine mode. Each factor gets a
        # directed percentile rank (dir_a/dir_b override, else the
        # metric's direction if the field is also a metric, else +1).
        prod_rank: list[dict[str, float]] = []
        for p in prods:
            sides = []
            for f, dkey in ((p["a"], "dir_a"), (p["b"], "dir_b")):
                d = p.get(dkey, (metrics.get(f) or (0, +1))[1])
                vals = [(r["sym"], r[f]) for r in grp
                        if isinstance(r.get(f), (int, float))
                        and math.isfinite(r[f])]
                if not vals:
                    sides.append({})
                    continue
                rk = _rank_map(vals)
                n = max(len(vals), 1)
                sides.append({s: (rk[s] if d > 0
                                  else 1.0 - rk[s] + 1.0 / n)
                              for s, _ in vals})
            ra, rb = sides
            tv = {s: (ra[s] * rb[s] + (1.0 - ra[s]) * (1.0 - rb[s])
                      if p.get("combine") == "agree"
                      else ra[s] * rb[s])
                  for s in set(ra) & set(rb)}
            rk2 = _rank_map(list(tv.items()))
            prod_rank.append({s: rk2[s] for s in tv})
        for r in grp:
            sym = r["sym"]
            acc, wsum, cnt = 0.0, 0.0, 0
            for metric, (w, _) in metrics.items():
                if metric in metric_rank.get(sym, {}):
                    acc += w * metric_rank[sym][metric]
                    wsum += w
                    cnt += 1
            for i, p in enumerate(prods):
                w = float(p.get("weight", 1.0))
                if sym in prod_rank[i]:
                    acc += w * prod_rank[i][sym]
                    wsum += abs(w)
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
             fwd: dict, bench: dict, score_dates: list[str],
             horizons=HORIZONS) -> dict:
    res: dict = {"id": strat_id, "desc": spec.get("desc", ""),
                 "kind": spec["kind"], "horizons": {}, "warnings": []}
    gate = spec.get("_gate")
    if gate:
        res["warnings"].append(
            f"regime gate {gate['field']} {gate['agg']} "
            f"{gate['op']} {gate['value']}: "
            f"{gate['dates_passed']}/{gate['dates_total']} score "
            "dates passed")
        if not gate["dates_passed"]:
            res["warnings"].append(
                "regime gate excluded every score date — no signals")
    by_date: dict[str, list[str]] = {}
    for (sym, sd) in signals:
        by_date.setdefault(sd, []).append(sym)

    for mo in horizons:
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
            res.setdefault("_ic", {})[str(mo)] = per_date_ic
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
        res["_sim"] = {"dates": sim_dates, "port": port_series,
                       "bench": bench_series,
                       "mean_turnover": mean_to}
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


# --------------------------------------------------------- stats layer --
# Slice 2 (DEV-2430): bootstrap CIs, paired tests, deflated Sharpe.
# stdlib only; NormalDist covers the normal CDF/inverse.

import random as _random
from statistics import NormalDist as _ND

N_BOOT = 2000
BOOT_SEED = 7
EULER_GAMMA = 0.5772156649


def _net_series(sim_raw: dict, cost: float) -> tuple[list, list]:
    """(net port rets, bench rets) per period using the mean-turnover
    drag consistent with the point-estimate sim."""
    drag = (sim_raw.get("mean_turnover") or 0.5) * cost
    return ([r - drag for r in sim_raw["port"]],
            list(sim_raw["bench"]))


def _cagr(series: list[float]) -> float | None:
    if not series:
        return None
    x = 1.0
    for r in series:
        x *= 1.0 + r
        if x <= 0:
            return -1.0
    years = len(series) * 0.25
    return x ** (1.0 / years) - 1.0 if years > 0 else None


def boot_excess_ci(net: list[float], bench: list[float],
                   n_boot: int = N_BOOT, seed: int = BOOT_SEED
                   ) -> dict | None:
    """Bootstrap CI of net excess CAGR: resample period indices with
    replacement, same indices for port and bench."""
    n = len(net)
    if n < MIN_SIM_DATES:
        return None
    rng = _random.Random(seed)
    reps = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        pc = _cagr([net[i] for i in idx])
        bc = _cagr([bench[i] for i in idx])
        if pc is not None and bc is not None:
            reps.append(pc - bc)
    if len(reps) < n_boot * 0.9:
        return None
    reps.sort()
    def q(p):
        return reps[min(len(reps) - 1, int(p * len(reps)))]
    return {"p5": q(0.05), "p50": q(0.50), "p95": q(0.95),
            "frac_pos": sum(1 for r in reps if r > 0) / len(reps)}


def paired_diff(net_a: list[float], net_b: list[float],
                dates_a: list[str], dates_b: list[str],
                n_boot: int = N_BOOT, seed: int = BOOT_SEED) -> dict | None:
    """Paired comparison on common dates: bootstrap CI of the CAGR diff
    plus a two-sided sign test on per-period differences."""
    common = [d for d in dates_a if d in set(dates_b)]
    if len(common) < MIN_SIM_DATES:
        return None
    ia = {d: i for i, d in enumerate(dates_a)}
    ib = {d: i for i, d in enumerate(dates_b)}
    da = [net_a[ia[d]] for d in common]
    db = [net_b[ib[d]] for d in common]
    diffs = [a - b for a, b in zip(da, db)]
    n = len(diffs)
    wins = sum(1 for x in diffs if x > 0)
    # two-sided sign test p-value (exact binomial, p=0.5)
    from math import comb
    k = min(wins, n - wins)
    p_sign = min(1.0, 2.0 * sum(comb(n, i) for i in range(k + 1))
                 / 2.0 ** n)
    rng = _random.Random(seed + 1)
    reps = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        ca = _cagr([da[i] for i in idx])
        cb = _cagr([db[i] for i in idx])
        if ca is not None and cb is not None:
            reps.append(ca - cb)
    reps.sort()
    def q(p):
        return reps[min(len(reps) - 1, int(p * len(reps)))]
    return {"diff_p5": q(0.05), "diff_p50": q(0.50),
            "diff_p95": q(0.95), "sign_wins": wins, "sign_n": n,
            "sign_p": p_sign,
            "frac_pos": sum(1 for r in reps if r > 0) / len(reps)}


def _moments(xs: list[float]) -> tuple[float, float, float]:
    """(mean, skewness, kurtosis-nonexcess) of a return series."""
    n = len(xs)
    m = sum(xs) / n
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 <= 0:
        return m, 0.0, 3.0
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    return m, m3 / m2 ** 1.5, m4 / m2 ** 2


def sharpe_stats(series_map: dict[str, list[float]]) -> dict[str, dict]:
    """PSR + deflated Sharpe per strategy. series_map: id -> per-period
    net returns. SR in per-period units throughout."""
    nd = _ND()
    srs, parts = {}, {}
    for sid, xs in series_map.items():
        T = len(xs)
        if T < MIN_SIM_DATES:
            continue
        m, skew, kurt = _moments(xs)
        var = sum((x - m) ** 2 for x in xs) / (T - 1)
        if var <= 0:
            continue
        sd = math.sqrt(var)
        sr = m / sd
        srs[sid] = sr
        parts[sid] = {"T": T, "sr_period": sr, "sr_ann": sr * 2.0,
                      "skew": skew, "kurt": kurt}
    n_trials = len(srs)
    if n_trials < 2:
        return parts
    # cross-sectional variance of the trials' SR estimates
    sv = list(srs.values())
    mean_sr = sum(sv) / len(sv)
    var_sr = sum((x - mean_sr) ** 2 for x in sv) / max(1, len(sv) - 1)
    # expected max SR under the null (Bailey & Lopez de Prado)
    z1 = nd.inv_cdf(1.0 - 1.0 / n_trials)
    z2 = nd.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    sr0_star = math.sqrt(var_sr) * ((1 - EULER_GAMMA) * z1
                                    + EULER_GAMMA * z2)
    for sid, st in parts.items():
        T, sr = st["T"], st["sr_period"]
        denom0 = math.sqrt(max(1e-12, 1 - st["skew"] * sr
                               + (st["kurt"] - 1) / 4.0 * sr ** 2))
        def psr(sr0):
            return nd.cdf((sr - sr0) * math.sqrt(T - 1) / denom0)
        st["psr_vs_zero"] = psr(0.0)
        st["dsr"] = psr(sr0_star)
    return {"n_trials": n_trials, "var_sr": var_sr,
            "sr0_star": sr0_star, "per_strategy": parts}


def run_stats_layer(results: list[dict]) -> dict:
    """Compute bootstrap/paired/DSR stats across all evaluated strategies
    and attach them into each result dict (in place)."""
    cost = BASE_COST
    raw = {}
    for r in results:
        sim = r.get("_sim")
        if sim:
            net, bench = _net_series(sim, cost)
            raw[r["id"]] = {"net": net, "bench": bench,
                            "dates": sim["dates"]}
    for sid, rr in raw.items():
        tgt = next(r for r in results if r["id"] == sid)
        st = tgt.setdefault("stats", {})
        st["boot_excess_ci"] = boot_excess_ci(rr["net"], rr["bench"])
    for base in ("random-control", "vi-v1"):
        if base not in raw:
            continue
        for sid, rr in raw.items():
            if sid == base:
                continue
            d = paired_diff(rr["net"], raw[base]["net"],
                            rr["dates"], raw[base]["dates"])
            key = f"paired_vs_{base.replace('-', '_')}"
            tgt = next(r for r in results if r["id"] == sid)
            tgt.setdefault("stats", {})[key] = d
    sr_map = {sid: rr["net"] for sid, rr in raw.items()}
    dsr_all = sharpe_stats(sr_map)
    per = (dsr_all or {}).get("per_strategy") or {}
    for sid, st in per.items():
        tgt = next((r for r in results if r["id"] == sid), None)
        if tgt is not None:
            tgt.setdefault("stats", {})["sharpe"] = {
                k: v for k, v in st.items()}
    return {"n_boot": N_BOOT, "boot_seed": BOOT_SEED,
            "cost_basis": cost,
            "dsr_meta": {k: v for k, v in (dsr_all or {}).items()
                         if k != "per_strategy"}}


# -------------------------------------------------------------- report --

def _pct(x, nd=1):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _f(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}"


def _sealed_note(payload: dict) -> str:
    sw = payload.get("sealed_window") or {}
    dates = sw.get("dates") or []
    if not sw.get("from") or not dates:
        return ("No sealed OOS window configured for this run — "
                "the full score-date range is the tuning view.")
    return (f"Sealed OOS window ({sw['from']}..{dates[-1]}, "
            f"{len(dates)} quarter-ends) is excluded from this tuning "
            "view — evaluated only by the monthly vi-eval-refresh job; "
            "verdicts stay job-local (docs/kb/skill-gym.md).")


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
        f"Harness: scripts/trading/vi/vi-evaluate.py (DEV-2430 slice 1).",
        "",
        _sealed_note(payload),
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
        "| strategy | gross excess | "
        + " | ".join(f"net @{c * 100:.2f}%" for c in COST_RATES)
        + " |",
        "|---|---|" + "---|" * len(COST_RATES),
    ]
    for r in results:
        sim = r["portfolio_sim"]
        cells = []
        for c in COST_RATES:
            nc = (sim.get("net") or {}).get(f"{c:.4f}") or {}
            cells.append(_pct(nc.get("excess")))
        lines.append(
            f"| {r['id']} | {_pct(sim.get('excess_cagr_gross'))} | "
            + " | ".join(cells) + " |")
    lines += [
        "",
        "## Statistical confidence (slice 2 — DEV-2430)",
        "",
        "Bootstrap over quarterly periods (n=2000, paired indices) of "
        f"net excess CAGR @{BASE_COST * 100:.2f}% cost. Sign test = "
        "two-sided exact binomial on per-period paired diffs. PSR/DSR "
        "per Bailey & Lopez de Prado: DSR >= 0.95 means the Sharpe "
        "clears the expected best-of-N-trials null at 95%.",
        "",
        "| strategy | excess CI [p5, p95] | frac>0 | vs vi-v1 diff CI "
        "| sign p | vs random diff CI | sign p | PSR | DSR | verdict |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        st = r.get("stats") or {}
        ci = st.get("boot_excess_ci") or {}
        pv = st.get("paired_vs_vi_v1") or {}
        pr = st.get("paired_vs_random_control") or {}
        sh = st.get("sharpe") or {}
        def ci_s(c, lo="diff_p5", hi="diff_p95"):
            if not c:
                return "—"
            return f"[{_pct(c.get(lo))}, {_pct(c.get(hi))}]"
        def psig(x):
            if x is None:
                return "—"
            return f"{x:.3f}"
        verdict = []
        if ci and (ci.get("p5") or 0) > 0:
            verdict.append("CI+")
        if (sh.get("dsr") or 0) >= 0.95:
            verdict.append("DSR-pass")
        if pv and (pv.get("diff_p5") or -99) > 0:
            verdict.append(">vi-v1")
        lines.append(
            f"| {r['id']} | "
            + (f"[{_pct(ci.get('p5'))}, {_pct(ci.get('p95'))}]"
               if ci else "—")
            + f" | {_pct(ci.get('frac_pos'), 0) if ci else '—'} | "
            + (ci_s(pv) if r['id'] != 'vi-v1' else "(baseline)")
            + f" | {psig(pv.get('sign_p')) if r['id'] != 'vi-v1' else '—'}"
            f" | {ci_s(pr) if r['id'] != 'random-control' else '(baseline)'}"
            f" | {psig(pr.get('sign_p')) if r['id'] != 'random-control' else '—'}"
            f" | {_f(sh.get('psr_vs_zero'), 2)} | {_f(sh.get('dsr'), 2)}"
            f" | {' '.join(verdict) or '—'} |")
    lines += [
        "",
        "Read: a strategy decision-grade positive needs CI p5 > 0 AND "
        "DSR >= 0.95 AND a positive paired diff vs both baselines. "
        "With overlapping quarterly windows the bootstrap understates "
        "dependence — treat p5s as optimistic; slice 3+ can add block "
        "bootstrap.",
        "",
    ]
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
        "- Multiple-testing correction now present (DSR above) but "
        f"only across the {len(results)} strategies IN THIS RUN — every "
        "variant ever tried informally also counts as a trial and is "
        "not in N. Treat DSR as a floor on skepticism, not a ceiling.",
        "",
    ]
    path_md.write_text("\n".join(lines))


# ------------------------------------------------------- sealed window --

def default_sealed_from(score_dates: list[str]) -> str | None:
    """Seal boundary = first date of the trailing SEAL_QUARTERS tail.
    None when the window is too short to seal anything."""
    if len(score_dates) <= SEAL_QUARTERS:
        return None
    return score_dates[-SEAL_QUARTERS]


def split_sealed(score_dates: list[str],
                 sealed_from: str | None) -> tuple[list[str], list[str]]:
    """(tuning_dates, sealed_dates) — tuning is everything before the
    boundary, sealed is the boundary tail."""
    if not sealed_from:
        return list(score_dates), []
    return ([d for d in score_dates if d < sealed_from],
            [d for d in score_dates if d >= sealed_from])


def running_under_sealed_job() -> bool:
    """True iff this process runs inside the monthly vi-eval-refresh
    systemd unit — the only sanctioned sealed-verdict writer. Detected
    via the unit name in /proc/self/cgroup so no ExecStart change or
    secret is needed."""
    try:
        return SEALED_JOB_UNIT in Path("/proc/self/cgroup").read_text()
    except OSError:
        return False


def _git_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _extract_raw(results: list[dict]) -> dict:
    """Move _sim/_ic out of result dicts into the compact raw_series
    payload slot (same shape main() writes for reports)."""
    raw_series = {}
    for r in results:
        sim = r.pop("_sim", None)
        ic = r.pop("_ic", None)
        if sim or ic:
            raw_series[r["id"]] = {
                "sim": sim,
                "ic": {k: [[d, v] for d, v, _ in rows]
                       for k, rows in (ic or {}).items()}}
    return raw_series


def write_sealed_artifact(payload: dict, sealed_dates: list[str],
                          via: dict) -> Path:
    """Write the sealed verdict under data/vi-eval/sealed/ (gitignored —
    can never reach origin) and append the audit record."""
    SEALED_DIR.mkdir(parents=True, exist_ok=True)
    path = SEALED_DIR / f"sealed-{datetime.now():%Y-%m-%d}.json"
    path.write_text(json.dumps(payload, indent=1, default=str))
    audit = {
        "at": datetime.now(timezone.utc).isoformat(),
        "host": socket.gethostname(),
        "user": getpass.getuser(),
        "via": via,
        "git_head": _git_head(),
        "sealed_from": (payload.get("sealed_window") or {}).get("from"),
        "n_sealed_dates": len(sealed_dates),
        "n_strategies": len(payload.get("results") or []),
        "partial": bool(payload.get("partial")),
        "artifact": str(path),
    }
    with SEALED_AUDIT.open("a") as f:
        f.write(json.dumps(audit) + "\n")
    return path


def sealed_verdicts() -> list[Path]:
    """All local sealed verdict artifacts, oldest -> newest."""
    if not SEALED_DIR.is_dir():
        return []
    return sorted(SEALED_DIR.glob("sealed-*.json"))


def sealed_oos_status(eval_id: str) -> dict:
    """Newest job-local sealed verdict row for eval_id -> acceptance
    input for the eval door. The sealed window applies the screen bar:
    enough observations AND positive 3m IC mean."""
    newest = None
    for path in reversed(sealed_verdicts()):
        try:
            blob = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if newest is None:
            newest = path.name
        if blob.get("partial"):
            continue    # debugging artifacts never gate acceptance
        for r in blob.get("results") or []:
            if r.get("id") != eval_id:
                continue
            h3 = (r.get("horizons") or {}).get(str(3)) or {}
            sufficient = ((h3.get("n_obs") or 0) >= MIN_OBS
                          and not h3.get("note"))
            ic_pos = (h3.get("ic_mean") or 0) > 0
            return {
                "status": "pass" if sufficient and ic_pos else "fail",
                "artifact": str(path),
                "sealed_window": blob.get("sealed_window"),
                "ic_mean_3m": h3.get("ic_mean"),
                "n_obs": h3.get("n_obs"),
                "generated_at": blob.get("generated_at"),
            }
    if newest:
        return {"status": "pending",
                "detail": f"{eval_id} not in sealed verdicts on this "
                          f"host (newest: {newest}) — awaits the next "
                          "monthly vi-eval run"}
    return {"status": "pending",
            "detail": "no sealed verdict on this host — sealed-OOS "
                      "verdicts are written only by the monthly "
                      "vi-eval-refresh.service job into "
                      "data/vi-eval/sealed/ on the job host"}


# ----------------------------------------------------------------- main --

def rescore_payload(payload: dict, source: str) -> dict:
    """Recompute the cost-dependent fields of a saved vi-eval payload at
    the CURRENT COST_RATES/BASE_COST — no data refetch. raw_series
    carries per-period port/bench returns + mean turnover, so net CAGRs,
    the stats layer (bootstrap/paired/DSR, all at BASE_COST) and the
    scoreboard ranking reproduce exactly offline. IC/quantile fields are
    cost-independent and carried over unchanged."""
    raw = payload.get("raw_series") or {}
    results = payload.get("results") or []
    for r in results:
        r.pop("stats", None)
        sim_raw = (raw.get(r.get("id")) or {}).get("sim")
        if not sim_raw:
            continue
        sim = r.get("portfolio_sim") or {}
        years = sim.get("years")
        bench_cagr = sim.get("bench_cagr")
        mean_to = sim_raw.get("mean_turnover")
        if years and bench_cagr is not None:
            net = {}
            for cr in COST_RATES:
                drag = (mean_to or 0.5) * cr
                tot = 1.0
                for ret in sim_raw["port"]:
                    tot *= 1.0 + (ret - drag)
                nc = tot ** (1 / years) - 1 if years > 0 else None
                net[f"{cr:.4f}"] = {
                    "cagr": nc,
                    "excess": (nc - bench_cagr)
                    if nc is not None else None}
            sim["net"] = net
        r["_sim"] = sim_raw
    payload["cost_rates"] = list(COST_RATES)
    payload["base_cost"] = BASE_COST
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    payload["rescore"] = {
        "source": source,
        "note": "net columns + stats layer recomputed at current "
                "COST_RATES/BASE_COST from raw_series; cost-independent "
                "fields unchanged"}
    payload["stats_meta"] = run_stats_layer(results)
    for r in results:
        r.pop("_sim", None)
    return payload


def prepare_data(thai_n: int = 80, limit: int = 0, refresh: bool = False,
                 workers: int = 6):
    """Fetch/cache universe data, build the PIT panel, attach forward
    returns. Shared by main() and the eval door (vi-skill-eval.py) so a
    skill is always scored on identical data."""
    thai = viscore.thai_universe(thai_n, refresh)
    universe = [(s, "TH") for s in thai]
    if limit:
        universe = universe[: limit]
    score_dates = vib.quarter_ends(SCORE_START, SCORE_END)
    print(f"universe={len(universe)} score_dates={len(score_dates)}",
          flush=True)

    per_sym: dict[str, dict] = {}

    def work(item):
        sym, region = item
        ts = vib.fetch_timeseries(sym, refresh)
        bars_rec = vib.fetch_bars(sym, refresh)
        return sym, {"region": region, "ts": ts, "bars": bars_rec}

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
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

    rows = build_panel(per_sym, score_dates, refresh)
    fwd, bench = attach_returns(rows, per_sym, score_dates)
    return universe, per_sym, rows, fwd, bench, score_dates


def resolve_strategies(strategy_arg: str) -> tuple[dict, list[str]]:
    """Builtin STRATEGIES merged with skills/*.yml under `skill-` ids.
    Returns (strategy_map, warnings)."""
    skills, warns = load_skill_registry()
    for w in warns:
        print(f"warn: skill registry: {w}", file=sys.stderr)
    merged = dict(STRATEGIES)
    merged.update(skills)
    want = ([s.strip() for s in strategy_arg.split(",") if s.strip()]
            or list(merged))
    unknown = [s for s in want if s not in merged]
    return {s: merged[s] for s in want if s in merged}, unknown


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--strategy", default="",
                    help="comma list subset of strategy ids "
                         "(builtins + skill-<id> from skills/*.yml)")
    ap.add_argument("--no-skills", action="store_true",
                    help="evaluate builtins only, ignore skills/*.yml")
    ap.add_argument("--out-prefix", default="vi-eval")
    ap.add_argument("--sealed-from", default="",
                    help="seal boundary YYYY-MM-DD — score dates >= this "
                         "form the sealed OOS window (default: start of "
                         f"the last {SEAL_QUARTERS} quarter-ends)")
    ap.add_argument("--sealed", action="store_true",
                    help="also run the sealed-window pass and write the "
                         "job-local sealed verdict + audit record "
                         "(auto-enabled inside vi-eval-refresh.service)")
    ap.add_argument("--rescore", default="",
                    help="path to a saved vi-eval-*.json payload — "
                         "recompute cost-dependent fields at the current "
                         "COST_RATES/BASE_COST and rewrite the report "
                         "(no data fetch)")
    args = ap.parse_args()

    if args.rescore:
        src = Path(args.rescore)
        payload = rescore_payload(json.loads(src.read_text()), str(src))
        stamp = (payload.get("generated_at") or "")[:10] \
            or f"{datetime.now():%Y-%m-%d}"
        out_json = (ROOT / "docs" / "reports"
                    / f"{args.out_prefix}-{stamp}.json")
        out_md = (ROOT / "docs" / "reports"
                  / f"{args.out_prefix}-{stamp}.md")
        out_json.write_text(json.dumps(payload, indent=1, default=str))
        write_report(out_md, payload)
        print(f"rescored {src} ->\nwrote {out_json}\nwrote {out_md}")
        return 0

    if args.sealed_from:
        try:
            datetime.strptime(args.sealed_from, "%Y-%m-%d")
        except ValueError:
            print(f"--sealed-from must be YYYY-MM-DD, got "
                  f"{args.sealed_from!r}", file=sys.stderr)
            return 2

    if args.no_skills:
        want = ([s.strip() for s in args.strategy.split(",") if s.strip()]
                or list(STRATEGIES))
        unknown = [s for s in want if s not in STRATEGIES]
        strat_map = {s: STRATEGIES[s] for s in want if s in STRATEGIES}
    else:
        strat_map, unknown = resolve_strategies(args.strategy)
    if unknown:
        print(f"unknown strategies: {unknown}", file=sys.stderr)
        return 2

    (universe, per_sym, rows, fwd, bench,
     score_dates) = prepare_data(args.thai, args.limit, args.refresh,
                                 args.workers)

    # ---- sealed window split (DEV-2430 slice 5) ----
    default_sf = default_sealed_from(score_dates)
    if args.sealed_from and default_sf and args.sealed_from > default_sf:
        # a later boundary would UNSEAL data — the flag may tighten the
        # seal, never loosen it (unsealing is a code change)
        print(f"warn: --sealed-from {args.sealed_from} is later than the "
              f"default boundary {default_sf} — ignoring it (would "
              "unseal the holdout)", file=sys.stderr)
        args.sealed_from = ""
    sealed_from = args.sealed_from or default_sf
    tuning_dates, sealed_dates = split_sealed(score_dates, sealed_from)
    via_cgroup = running_under_sealed_job()
    sealed_mode = bool(args.sealed or via_cgroup)
    do_sealed = sealed_mode and bool(sealed_dates)
    if sealed_mode and not sealed_dates:
        print("warn: sealed window is empty for this --sealed-from — "
              "nothing to seal", file=sys.stderr)
    if do_sealed and args.limit:
        print("warn: --sealed with --limit produces a partial-window "
              "smoke artifact — skipping sealed pass", file=sys.stderr)
        do_sealed = False
    print(f"score_dates={len(score_dates)} tuning={len(tuning_dates)} "
          f"sealed={len(sealed_dates)} (from={sealed_from}) "
          f"sealed_mode={sealed_mode} via_cgroup={via_cgroup}",
          flush=True)

    results = []
    seal_results = []
    for sid, spec in strat_map.items():
        signals = compute_signals(rows, sid, spec)
        r = evaluate(sid, spec, signals, rows, fwd, bench, tuning_dates)
        r["n_signals"] = len(signals)
        results.append(r)
        if do_sealed:
            rs = evaluate(sid, spec, signals, rows, fwd, bench,
                          sealed_dates)
            rs["n_signals"] = len(signals)
            seal_results.append(rs)
        h12 = r["horizons"].get("12") or {}
        net = (r["portfolio_sim"].get("net") or {}).get(
            f"{BASE_COST:.4f}") or {}
        print(f"  {sid}: IC12={_f(h12.get('ic_mean'))} "
              f"excess_net={_pct(net.get('excess'))}", flush=True)

    stats_meta = run_stats_layer(results)
    print('stats layer: bootstrap CIs + paired tests + DSR done', flush=True)

    raw_series = _extract_raw(results)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "contract_version": 1,
        "n_universe": len(universe), "n_fetched": len(per_sym),
        "n_dates": len(tuning_dates), "score_dates": tuning_dates,
        "horizons": list(HORIZONS),
        "cost_rates": list(COST_RATES), "base_cost": BASE_COST,
        "floors": {"min_per_date": MIN_PER_DATE, "min_obs": MIN_OBS,
                   "min_sim_dates": MIN_SIM_DATES},
        "stats_meta": stats_meta,
        "results": results,
        "raw_series": raw_series,
        "sealed_window": {
            "from": sealed_from,
            "quarters": SEAL_QUARTERS,
            "dates": sealed_dates,
            "policy": "sealed tail is evaluated only by the monthly "
                      "vi-eval-refresh.service job; verdicts stay "
                      "job-local in data/vi-eval/sealed/ (gitignored) "
                      "+ data/vi-eval/sealed-audit.jsonl — see "
                      "docs/kb/skill-gym.md",
        },
    }
    stamp = f"{datetime.now():%Y-%m-%d}"
    out_json = ROOT / "docs" / "reports" / f"{args.out_prefix}-{stamp}.json"
    out_md = ROOT / "docs" / "reports" / f"{args.out_prefix}-{stamp}.md"
    out_json.write_text(json.dumps(payload, indent=1, default=str))
    write_report(out_md, payload)
    print(f"\nwrote {out_json}\nwrote {out_md}")

    # ---- sealed-OOS pass: job-local verdict, never committed ----
    if do_sealed:
        try:
            seal_stats = run_stats_layer(seal_results)
            seal_raw = _extract_raw(seal_results)
            seal_payload = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "contract_version": 1,
                "sealed": True,
                "kind": "vi-eval-sealed-verdict",
                "n_universe": len(universe), "n_fetched": len(per_sym),
                "n_dates": len(sealed_dates),
                "score_dates": sealed_dates,
                "horizons": list(HORIZONS),
                "cost_rates": list(COST_RATES), "base_cost": BASE_COST,
                "floors": {"min_per_date": MIN_PER_DATE,
                           "min_obs": MIN_OBS,
                           "min_sim_dates": MIN_SIM_DATES},
                "stats_meta": seal_stats,
                "results": seal_results,
                "raw_series": seal_raw,
                "sealed_window": payload["sealed_window"],
                "partial": bool(args.strategy) or bool(args.no_skills),
                "strategies": sorted(strat_map),
            }
            via = {"job_cgroup": via_cgroup, "cli_flag": bool(args.sealed)}
            sp = write_sealed_artifact(seal_payload, sealed_dates, via)
            print(f"sealed verdict -> {sp} "
                  f"(audit: {SEALED_AUDIT})", flush=True)
        except Exception as e:  # noqa: BLE001 — never block the commit
            print(f"SEALED PASS FAILED: {e}", file=sys.stderr)
            try:
                with SEALED_AUDIT.open("a") as f:
                    f.write(json.dumps({
                        "at": datetime.now(timezone.utc).isoformat(),
                        "host": socket.gethostname(),
                        "user": getpass.getuser(),
                        "via": {"job_cgroup": via_cgroup,
                                "cli_flag": bool(args.sealed)},
                        "git_head": _git_head(),
                        "error": str(e),
                    }) + "\n")
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
