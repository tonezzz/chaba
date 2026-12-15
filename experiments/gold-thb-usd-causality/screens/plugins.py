#!/usr/bin/env python3
"""Screen plugins for the batch hypothesis harness (screens/run_screen.py).

Idea-evaluation pipeline v1 (OPS-2448). Two plugin families:

  builtin.*    stdlib-only engines that run ANYWHERE (no pandas, no lab
               data required beyond the CSVs a config names). New cheap
               tests register as YAML configs, not new scripts.

  subprocess    thin wrappers around the EXISTING bespoke research
               scripts (signal_screen.py, regime_calendar_screen.py,
               factor_test.py). They need the lab venv + gitignored data
               dir, so they only run on exec hosts (tony-dell) — elsewhere
               they report status=unavailable, which is recorded honestly.

Every plugin returns a dict:
  {"status": "ok"|"unavailable"|"error",
   "cells": [ {stats block per test}, ... ],
   "summary": {...}, "detail": "..."}

Stats block contract (per cell):
  n, hit_rate, mean_fwd_ret, t_stat, spread, net_spread,
  per_year_consistency, replicate, survive, multiple_testing_flag
"""
import csv
import math
import re
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------- utilities

def load_series(data_dir, spec):
    """Load {csv, col?, dir?} -> sorted [(date, float)] deduped.
    Missing file -> raises FileNotFoundError (caller maps to unavailable)."""
    p = Path(spec["csv"])
    if not p.is_absolute():
        p = Path(data_dir) / spec.get("dir", "") / p
    col = spec.get("col", "close")
    rows = []
    with open(p, newline="") as f:
        rdr = csv.DictReader(f)
        if col not in (rdr.fieldnames or []):
            raise ValueError(f"{p.name}: no column {col!r} "
                             f"(have {rdr.fieldnames})")
        for r in rdr:
            try:
                d = date.fromisoformat((r.get("date") or "")[:10])
                v = float(r.get(col) or "nan")
            except (ValueError, TypeError):
                continue
            if math.isfinite(v):
                rows.append((d, v))
    rows.sort()
    dedup = {}
    for d, v in rows:
        dedup[d] = v          # keep last on duplicate dates
    return sorted(dedup.items())


def fwd_returns(series, horizon):
    """[(date, fwd_ret)] for close[t+horizon]/close[t]-1."""
    out = []
    n = len(series)
    for i in range(n - horizon):
        d, c = series[i]
        _, c2 = series[i + horizon]
        if c:
            out.append((d, c2 / c - 1.0))
    return out


def _mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def _std(xs):
    if len(xs) < 2:
        return float("nan")
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _tstat(xs):
    if len(xs) < 2:
        return None
    s = _std(xs)
    if not s or s != s:
        return None
    return _mean(xs) / (s / math.sqrt(len(xs)))


def per_year_consistency(dated_rets, min_per_year=3):
    """Share of calendar years (>=min_per_year obs) with mean fwd > 0."""
    by_year = {}
    for d, r in dated_rets:
        by_year.setdefault(d.year, []).append(r)
    years = {y: rs for y, rs in by_year.items() if len(rs) >= min_per_year}
    if not years:
        return None
    pos = sum(1 for rs in years.values() if _mean(rs) > 0)
    return round(pos / len(years), 3)


def split_replicate(dated_all, dated_sig):
    """Signal edge vs SAME-HALF unconditional mean positive in both halves.

    dated_all: all [(date, fwd_ret)]; dated_sig: signal-true subset.
    Comparing each half's signal mean to that half's own unconditional
    mean keeps regime drift from producing false negatives."""
    if len(dated_sig) < 20:
        return None
    mid = dated_all[len(dated_all) // 2][0]
    edges = []
    for lo, hi in ((None, mid), (mid, None)):
        sig = [r for d, r in dated_sig
               if (lo is None or d > lo) and (hi is None or d <= hi)]
        un = [r for d, r in dated_all
              if (lo is None or d > lo) and (hi is None or d <= hi)]
        if len(sig) < 10 or len(un) < 30:
            return None
        edges.append(_mean(sig) - _mean(un))
    return bool(edges[0] > 0 and edges[1] > 0)


# ------------------------------------------------------- signal evaluation

def _signal_mask(spec, series):
    """Boolean mask aligned to series indices for one signal spec."""
    n = len(series)
    mask = [False] * n
    t = spec.get("type")
    if t == "month_in":
        months = set(spec.get("months") or [])
        for i, (d, _) in enumerate(series):
            mask[i] = d.month in months
    elif t == "dow_in":
        days = set(spec.get("days") or [])
        for i, (d, _) in enumerate(series):
            mask[i] = d.weekday() in days
    elif t == "tom":
        k = int(spec.get("n", 3))
        # first/last k trading days of each calendar month
        months = {}
        for i, (d, _) in enumerate(series):
            months.setdefault((d.year, d.month), []).append(i)
        for idxs in months.values():
            for i in idxs[:k] + idxs[-k:]:
                mask[i] = True
    elif t == "close_gt_sma":
        w = int(spec.get("n", 50))
        for i in range(w - 1, n):
            seg = [series[j][1] for j in range(i - w + 1, i + 1)]
            mask[i] = series[i][1] > _mean(seg)
    elif t == "mom_sign":
        w = int(spec.get("n", 20))
        for i in range(w, n):
            mask[i] = series[i][1] > series[i - w][1]
    else:
        raise ValueError(f"unknown signal type {t!r}")
    return mask


def _combine(parts, series, mode):
    """mode 'all_of' (AND) or 'any_of' (OR) over signal specs."""
    masks = [_signal_mask(p, series) for p in parts]
    return [all(m[i] for m in masks) if mode == "all_of"
            else any(m[i] for m in masks) for i in range(len(series))]


def eval_single_series(series, signal_spec, horizons, cost_bps,
                       min_obs, mt_flag):
    """Return list of cell dicts — one per horizon."""
    if "all_of" in signal_spec:
        mask = _combine(signal_spec["all_of"], series, "all_of")
    elif "any_of" in signal_spec:
        mask = _combine(signal_spec["any_of"], series, "any_of")
    else:
        mask = _signal_mask(signal_spec, series)

    cells = []
    for h in horizons:
        h = int(h)
        fwd_list = fwd_returns(series, h)
        sig_rets, dated_sig, dated_all = [], [], []
        for pos, (d, r) in enumerate(fwd_list):
            dated_all.append((d, r))
            # fwd_list pos aligns with series index pos (horizon offset)
            if mask[pos]:
                sig_rets.append(r)
                dated_sig.append((d, r))
        uncond = _mean([r for _, r in dated_all])
        n = len(sig_rets)
        mean = _mean(sig_rets) if n else float("nan")
        t = _tstat(sig_rets) if n >= 2 else None
        rep = split_replicate(dated_all, dated_sig)
        cell = {
            "horizon": h,
            "n": n,
            "hit_rate": round(sum(1 for r in sig_rets if r > 0) / n, 4)
            if n else None,
            "mean_fwd_ret": round(mean, 6) if n else None,
            "t_stat": round(t, 3) if t is not None else None,
            "spread": round(mean - uncond, 6) if n else None,
            "net_spread": (round(mean - uncond - cost_bps / 1e4, 6)
                           if n else None),
            "per_year_consistency": per_year_consistency(dated_sig),
            "replicate": rep,
            "uncond_mean": round(uncond, 6),
            "cost_bps": cost_bps,
            "multiple_testing_flag": mt_flag,
        }
        cell["survive"] = bool(
            n >= min_obs and rep is True
            and (t or 0) >= 1.5 and (cell["net_spread"] or 0) > 0)
        cells.append(cell)
    return cells


# ---------------------------------------------------------------- plugins

def plugin_single_series(cfg, ctx):
    """Generic cheap screen: one signal x horizons on daily closes.

    params:
      series: [{csv, col?, dir?, label?}, ...]   # evaluated independently
      signal: {type: ..., ...} | {all_of: [...]} | {any_of: [...]}
      horizons: [int trading days]
      cost_bps: float (default 0)
      min_obs: int (default 30)
    """
    p = cfg.get("params") or {}
    horizons = p.get("horizons") or [5]
    cost = float(p.get("cost_bps", 0))
    min_obs = int(p.get("min_obs", 30))
    reg_n = ctx.get("family_tests")
    n_cells_est = len(p.get("series") or []) * len(horizons)
    mt = (f"family '{cfg.get('family')}' — this run adds {n_cells_est} "
          f"cells; ~{reg_n if reg_n is not None else '?'} tests declared "
          "in idea-register experiment_counts — apply BH-FDR q=0.10 "
          "before claiming any cell")
    cells, unavailable = [], []
    for spec in p.get("series") or []:
        label = spec.get("label") or Path(spec["csv"]).stem
        try:
            series = load_series(ctx["data_dir"], spec)
        except Exception as e:
            unavailable.append(f"{label}: {e}")
            continue
        for cell in eval_single_series(series, p.get("signal") or {},
                                       horizons, cost, min_obs, mt):
            cell["series"] = label
            cells.append(cell)
    if not cells:
        return {"status": "unavailable",
                "detail": "; ".join(unavailable) or "no series loaded",
                "cells": [], "summary": {}}
    survivors = [c for c in cells if c.get("survive")]
    best = max(cells, key=lambda c: c.get("t_stat") or -9, default=None)
    return {
        "status": "ok",
        "cells": cells,
        "summary": {
            "n_cells": len(cells),
            "n_survivors": len(survivors),
            "best": ({k: best.get(k) for k in
                      ("series", "horizon", "n", "hit_rate", "t_stat",
                       "spread", "net_spread", "survive")}
                     if best else None),
        },
        "detail": ("; ".join(unavailable) if unavailable else ""),
    }


def plugin_pair_corr(cfg, ctx):
    """Lead-lag correlation screen: corr(x_ret[t], y_ret[t+lag]).

    params:
      x: {csv, col?, dir?}       # leader series
      y: {csv, col?, dir?}       # follower series
      lag: int (default 1)       # y responds lag trading days after x
      min_obs: int (default 60)
    """
    p = cfg.get("params") or {}
    lag = int(p.get("lag", 1))
    min_obs = int(p.get("min_obs", 60))
    reg_n = ctx.get("family_tests")
    mt = (f"family '{cfg.get('family')}' — pair-corr test; "
          f"~{reg_n if reg_n is not None else '?'} tests declared in "
          "idea-register experiment_counts — apply BH-FDR before "
          "claiming")
    try:
        xs = load_series(ctx["data_dir"], p["x"])
        ys = load_series(ctx["data_dir"], p["y"])
    except Exception as e:
        return {"status": "unavailable", "detail": str(e),
                "cells": [], "summary": {}}
    xmap, ymap = dict(xs), dict(ys)
    common = sorted(set(xmap) & set(ymap))
    if len(common) < min_obs + lag + 2:
        return {"status": "unavailable",
                "detail": f"only {len(common)} common dates",
                "cells": [], "summary": {}}
    xret = {common[i]: xmap[common[i]] / xmap[common[i - 1]] - 1
            for i in range(1, len(common))}
    yret = {common[i]: ymap[common[i]] / ymap[common[i - 1]] - 1
            for i in range(1, len(common))}
    pairs = [(xret[common[i]], yret[common[i + lag]])
             for i in range(1, len(common) - lag)
             if common[i] in xret and common[i + lag] in yret]
    n = len(pairs)
    if n < min_obs:
        return {"status": "unavailable",
                "detail": f"only {n} aligned pairs (<{min_obs})",
                "cells": [], "summary": {}}
    xs_l = [a for a, _ in pairs]
    ys_l = [b for _, b in pairs]
    mx, my = _mean(xs_l), _mean(ys_l)
    cov = sum((a - mx) * (b - my) for a, b in pairs)
    vx = sum((a - mx) ** 2 for a in xs_l)
    vy = sum((b - my) ** 2 for b in ys_l)
    corr = cov / math.sqrt(vx * vy) if vx and vy else float("nan")
    t = (corr * math.sqrt((n - 2) / max(1e-12, 1 - corr * corr))
         if corr == corr else None)
    hits = [1 if (a > 0) == (b > 0) else 0 for a, b in pairs if a != 0]
    up = [b for a, b in pairs if a > 0]
    dn = [b for a, b in pairs if a <= 0]
    spread = (_mean(up) - _mean(dn)) if up and dn else None
    cell = {
        "pair": f"{Path(p['x']['csv']).stem}->{Path(p['y']['csv']).stem}",
        "lag": lag,
        "n": n,
        "corr": round(corr, 4) if corr == corr else None,
        "t_stat": round(t, 3) if t is not None else None,
        "hit_rate": round(_mean(hits), 4) if hits else None,
        "spread": round(spread, 6) if spread is not None else None,
        "per_year_consistency": None,
        "replicate": None,
        "survive": bool(t is not None and abs(t) >= 2.0),
        "multiple_testing_flag": mt,
    }
    return {"status": "ok", "cells": [cell],
            "summary": {"n_cells": 1,
                        "n_survivors": int(cell["survive"]),
                        "best": cell}, "detail": ""}


# ------------------------------------------------- subprocess wrappers

def _run_cmd(cmd, cwd, timeout=600):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)


def _read_csv_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_signal_screen_grid(csv_path):
    """research/signal_screen.py --out grid -> stats dict."""
    rows = _read_csv_rows(csv_path)
    n_cells = len(rows)
    surv = [r for r in rows if str(r.get("survive")).lower() == "true"]
    strong = [r for r in surv
              if abs(_f(r.get("tstat_all")) or 0) >= 2.0
              and str(r.get("material")).lower() == "true"]
    best = max(rows, key=lambda r: abs(_f(r.get("tstat_all")) or 0),
               default=None)
    return {
        "status": "ok",
        "cells": [{
            "test": "signal_screen_grid",
            "n": n_cells,
            "hit_rate": round(len(surv) / n_cells, 4) if n_cells else None,
            "t_stat": _f(best.get("tstat_all")) if best else None,
            "spread": _f(best.get("ann_edge_pct")) if best else None,
            "per_year_consistency": None,
            "survive": bool(strong),
            "multiple_testing_flag":
                f"grid of {n_cells} cells — script applies split-half "
                "gate; apply BH-FDR across family before claiming",
            "best_cell": ({k: best.get(k) for k in
                           ("asset", "signal", "horizon", "edge_all",
                            "tstat_all", "ann_edge_pct")}
                          if best else None),
        }],
        "summary": {"n_cells": n_cells, "n_survivors": len(surv),
                    "n_strong": len(strong)},
        "detail": "",
    }


def parse_regime_calendar_grid(csv_path):
    """research/regime_calendar_screen.py --out grid -> stats dict."""
    rows = _read_csv_rows(csv_path)
    cal = [r for r in rows
           if any(k in str(r.get("signal", "")).lower()
                  for k in ("dow", "tom", "month", "weekday"))]
    if not cal:
        cal = rows
    rep = [r for r in cal
           if str(r.get("replicates")).lower() == "true"]
    best = max(cal,
               key=lambda r: abs(_f(r.get("tstat", r.get("t"))) or 0),
               default=None)
    return {
        "status": "ok",
        "cells": [{
            "test": "regime_calendar_grid",
            "n": len(cal),
            "hit_rate": (round(len(rep) / len(cal), 4)
                         if cal else None),
            "t_stat": (_f(best.get("tstat", best.get("t")))
                       if best else None),
            "spread": (_f(best.get("edge_vs_uncond",
                                   best.get("edge_all")))
                       if best else None),
            "per_year_consistency": None,
            "survive": bool(rep),
            "multiple_testing_flag":
                f"grid of {len(cal)} cells — apply BH-FDR across family",
        }],
        "summary": {"n_cells": len(cal), "n_replicated": len(rep)},
        "detail": "",
    }


def parse_factor_test_stdout(text):
    """research/factor_test.py stdout lines -> stats dict."""
    factors = []
    for line in text.splitlines():
        m = re.match(r"^\s*(\S+)\s+ret=([+-][\d.]+%)\s+cagr="
                     r"([+-][\d.]+%)\s+sharpe=([-\d.]+)\s+maxdd="
                     r"([+-][\d.]+%)\s*\|\s*SET50\s+bh=([+-][\d.]+%)",
                     line)
        if m:
            factors.append({
                "label": m.group(1),
                "ret": float(m.group(2).rstrip("%")) / 100,
                "sharpe": float(m.group(4)),
            })
    if not factors:
        return {"status": "error",
                "detail": "no factor_test output lines parsed",
                "cells": [], "summary": {}}
    best = max(factors, key=lambda f: f["sharpe"])
    yrs_approx = 9.0  # script default window ~2016->data end
    return {
        "status": "ok",
        "cells": [{
            "test": "factor_test_basket",
            "n": len(factors),
            "hit_rate": round(sum(1 for f in factors
                                  if f["ret"] > 0) / len(factors), 4),
            "t_stat": round(best["sharpe"] * math.sqrt(yrs_approx), 3),
            "spread": round(best["ret"], 6),
            "per_year_consistency": None,
            "survive": best["sharpe"] >= 1.0,
            "multiple_testing_flag":
                f"{len(factors)} factor variants — apply BH-FDR "
                "across family before claiming",
            "best_factor": best["label"],
        }],
        "summary": {"n_factors": len(factors),
                    "best_sharpe": best["sharpe"]},
        "detail": "",
    }


SUBPROCESS_PARSERS = {
    "signal_screen_grid": parse_signal_screen_grid,
    "regime_calendar_grid": parse_regime_calendar_grid,
    "factor_test_stdout": parse_factor_test_stdout,
}


def plugin_subprocess(cfg, ctx):
    """Wrap an existing research script.

    params:
      command: argv list — {data} and {tmp} placeholders expanded
      parser:  key into SUBPROCESS_PARSERS
      output:  file the command writes for grid parsers (default: pass
               stdout to *_stdout parsers)
      cwd:     working dir (default: lab dir)
      timeout: seconds (default 600)
    """
    p = cfg.get("params") or {}
    cmd = [str(x).replace("{data}", str(ctx["data_dir"]))
           .replace("{tmp}", str(ctx["tmp_dir"]))
           for x in p.get("command") or []]
    if not cmd:
        return {"status": "error", "detail": "no command",
                "cells": [], "summary": {}}
    cwd = Path(p.get("cwd") or ctx["lab_dir"])
    parser_name = p.get("parser")
    try:
        r = _run_cmd(cmd, cwd=cwd, timeout=int(p.get("timeout", 600)))
    except FileNotFoundError as e:
        return {"status": "unavailable", "detail": f"cmd missing: {e}",
                "cells": [], "summary": {}}
    except subprocess.TimeoutExpired:
        return {"status": "error", "detail": "timeout",
                "cells": [], "summary": {}}
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "")[-400:]
        if "ModuleNotFoundError" in tail or "ImportError" in tail \
                or "No such file" in tail:
            return {"status": "unavailable",
                    "detail": f"rc={r.returncode}: {tail[:200]}",
                    "cells": [], "summary": {}}
        return {"status": "error",
                "detail": f"rc={r.returncode}: {tail[:300]}",
                "cells": [], "summary": {}}
    parser = SUBPROCESS_PARSERS.get(parser_name)
    if not parser:
        return {"status": "error",
                "detail": f"unknown parser {parser_name!r}",
                "cells": [], "summary": {}}
    arg = p.get("output") or r.stdout
    try:
        res = parser(arg)
    except Exception as e:
        return {"status": "error", "detail": f"parser failed: {e}",
                "cells": [], "summary": {}}
    res["detail"] = (res.get("detail") or "") + \
        f" [rc=0]"
    return res


PLUGINS = {
    "builtin.single_series": plugin_single_series,
    "builtin.pair_corr": plugin_pair_corr,
    "subprocess": plugin_subprocess,
}


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
