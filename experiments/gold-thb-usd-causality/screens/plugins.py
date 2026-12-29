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
import json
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


# ------------------------------------------------- event-study parsers
#
# The news-event CAR lane (card lab-news-event-stock-study, register ideas
# news-event-promoted-car / news-event-chatter-car) evaluates through
# dedicated market-model machinery, not the builtin signal plugins —
# these parsers adapt that machinery's machine-readable outputs into the
# standard stats block so the eval still flows through run_screen.py.

REPO_ROOT = Path(__file__).resolve().parents[3]
FDI_DATA = REPO_ROOT / "experiments" / "fdi-sector-impact" / "data"


def _resolve_data_dir(arg):
    """Parser `arg` (config `output:` or stdout) -> data dir path.

    Empty/None, or a stdout blob (newlines / very long) -> the
    fdi-sector-impact data dir of THIS checkout. A relative path
    resolves against the repo root."""
    s = str(arg or "").strip()
    if not s or "\n" in s or len(s) > 200:
        return FDI_DATA
    p = Path(s)
    if not p.is_absolute():
        p = REPO_ROOT / p
    return p


def _binom_z(hits, n):
    """One-sided z for hits~Bin(n, 0.5) — sign_hit > 50% direction."""
    if not n:
        return None
    return (hits - n / 2.0) / (0.5 * math.sqrt(n))


def parse_news_event_es_cells(arg):
    """news_event_study.py outputs -> stats dict.

    Reads data/news_event_study_{th,us}.csv (event x basket x window
    CARs with sign_hit vs expected_dir) and emits one cell per
    market x basket x window — the literal unit of the
    news-event-promoted-car hypothesis ("sign_hit rate across basket x
    window cells exceeds 50% once the catalog reaches ~30 events").
    """
    d = _resolve_data_dir(arg)
    cells, unavailable = [], []
    for mkt in ("th", "us"):
        path = d / f"news_event_study_{mkt}.csv"
        if not path.exists():
            unavailable.append(f"{mkt}: {path} missing")
            continue
        groups = {}
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                sh = (r.get("sign_hit") or "").strip()
                if sh not in ("0", "1"):
                    continue
                key = (r.get("basket"), r.get("window"))
                groups.setdefault(key, []).append(int(sh))
        for (basket, window), hits_list in sorted(groups.items()):
            n = len(hits_list)
            hits = sum(hits_list)
            z = _binom_z(hits, n)
            cell = {
                "test": f"sign_hit {mkt}/{basket}/{window}",
                "market": mkt, "basket": basket, "window": window,
                "n": n,
                "hit_rate": round(hits / n, 4) if n else None,
                "sign_hits": hits,
                "t_stat": round(z, 3) if z is not None else None,
                "spread": None, "net_spread": None,
                "per_year_consistency": None, "replicate": None,
                # cheap-screen grade: n>=10 obs AND one-sided z>=1.5
                # (mirrors harness |t|>=1.5 survive rule)
                "survive": bool(n >= 10 and z is not None and z >= 1.5),
                "multiple_testing_flag":
                    "news-event-study family — promoted-event sign_hit "
                    "cells are obs-level not independent; catalog at "
                    "n~5 events is underpowered by design (hypothesis "
                    "needs ~30 promoted events)",
            }
            cells.append(cell)
    if not cells:
        return {"status": "unavailable",
                "detail": "; ".join(unavailable) or "no sign_hit rows",
                "cells": [], "summary": {}}
    survivors = [c for c in cells if c.get("survive")]
    scored = sum(c["n"] for c in cells)
    hits = sum(c.get("sign_hits", 0) for c in cells)
    best = max(cells, key=lambda c: c.get("t_stat") or -9, default=None)
    return {
        "status": "ok",
        "cells": cells,
        "summary": {
            "n_cells": len(cells),
            "n_survivors": len(survivors),
            "sign_scored_total": scored,
            "sign_hits_total": hits,
            "pooled_hit_rate": round(hits / scored, 4) if scored else None,
            "best": ({k: best.get(k) for k in
                      ("test", "n", "hit_rate", "t_stat", "survive")}
                     if best else None),
        },
        "detail": ("; ".join(unavailable) if unavailable else ""),
    }


def _corr_cell(name, c):
    """One correlation dict {n, spearman, spearman_p, ...} -> cell."""
    n = c.get("n") or 0
    rho = c.get("spearman")
    p = c.get("spearman_p")
    t = None
    if rho is not None and n and n > 2 and abs(rho) < 1:
        t = rho * math.sqrt((n - 2) / max(1e-12, 1 - rho * rho))
    return {
        "test": name,
        "n": n,
        "hit_rate": None,
        "t_stat": round(t, 3) if t is not None else None,
        "spearman": rho,
        "p_value": p,
        "spread": None, "net_spread": None,
        "per_year_consistency": None, "replicate": None,
        "survive": bool(n >= 10 and p is not None and p < 0.10
                        and t is not None and abs(t) >= 1.5),
        "multiple_testing_flag":
            "news-event-study family — correlation cells across "
            "chatter metrics; apply BH-FDR q=0.10 before claiming",
    }


# Cells that must never survive regardless of stats — semantic
# disqualifiers identified in docs/reports/2026-12-18-gdelt-backfill-
# event-news.md, not captured by the numeric gates:
#   c_informed/pre_n_vs_day0_n  correlates two chatter counts with each
#     other — not an outcome (CAR) test at all.
#   d_placebo/pre_n            event-targeted candidate fetches cluster
#     candidates near event dates by construction, so real events
#     mechanically "beat" placebo on pre_n — tautological leg; the
#     CAR-side placebo cells (absCAR_m5_0, car_p20) are the honest tests.
_NEVER_SURVIVE = {
    "c_informed/pre_n_vs_day0_n":
        "chatter-internal correlation, not a CAR/outcome test",
    "d_placebo/pre_n":
        "tautological placebo leg (event-targeted fetches cluster near "
        "event dates) — see 2026-12-18 report",
}


def parse_event_news_study_json(arg):
    """research/event_news_study.py -> data/event_news_study.json.

    Emits one cell per hypothesis test (a_anticipation correlations,
    b_momentum drift/sign-agree, c_informed, d_placebo real-vs-placebo,
    robust_adequate) — the news-event-chatter-car hypothesis unit.
    """
    d = _resolve_data_dir(arg)
    path = d / "event_news_study.json"
    if not path.exists():
        return {"status": "unavailable",
                "detail": f"{path} missing — run "
                          "research/event_news_study.py first",
                "cells": [], "summary": {}}
    try:
        res = json.loads(path.read_text())
    except Exception as e:
        return {"status": "error", "detail": f"bad json: {e}",
                "cells": [], "summary": {}}
    hyp = res.get("hypotheses") or {}
    cells = []
    for group, tests in hyp.items():
        if not isinstance(tests, dict):
            continue
        for name, val in tests.items():
            if not isinstance(val, dict):
                continue
            cell = None
            test_id = f"{group}/{name}"
            if "spearman" in val or "pearson" in val:
                cell = _corr_cell(test_id, val)
            elif "binom_p" in val:      # b_momentum.sign_agree_p20
                n = val.get("n") or 0
                rate = val.get("rate")
                p = val.get("binom_p")
                t = (_binom_z(round((rate or 0) * n), n)
                     if rate is not None else None)
                cell = {
                    "test": test_id,
                    "n": n, "hit_rate": rate,
                    "sign_agree": val.get("agree"),
                    "t_stat": round(t, 3) if t is not None else None,
                    "p_value": p,
                    "spread": None, "net_spread": None,
                    "per_year_consistency": None, "replicate": None,
                    "survive": bool(n >= 10 and p is not None
                                    and p < 0.10),
                    "multiple_testing_flag":
                        "news-event-study family — sign-agreement "
                        "binom test; apply BH-FDR before claiming",
                }
            elif "boot_p" in val:       # d_placebo plac_cmp cells
                n = val.get("n_real") or 0
                p = val.get("boot_p")
                rm, pm = val.get("real_mean"), val.get("plac_mean")
                cell = {
                    "test": test_id,
                    "n": n, "hit_rate": None,
                    "real_mean": rm, "plac_mean": pm,
                    "t_stat": None, "p_value": p,
                    "spread": (rm - pm
                               if rm is not None and pm is not None
                               else None),
                    "net_spread": None,
                    "per_year_consistency": None, "replicate": None,
                    "survive": bool(p is not None and p < 0.10
                                    and rm is not None and pm is not None
                                    and rm > pm),
                    "multiple_testing_flag":
                        "news-event-study family — placebo bootstrap "
                        "cells; real>plac direction per study verdict "
                        "logic",
                }
            elif "mean_absCAR_m5_0" in val:   # c_informed sub-groups
                cell = {
                    "test": test_id,
                    "n": val.get("n"), "hit_rate": None,
                    "mean_absCAR_m5_0": val.get("mean_absCAR_m5_0"),
                    "t_stat": None, "p_value": None,
                    "spread": None, "net_spread": None,
                    "per_year_consistency": None, "replicate": None,
                    "survive": False,
                    "multiple_testing_flag":
                        "informational subgroup mean — not a test",
                }
            if cell is not None:
                why = _NEVER_SURVIVE.get(test_id)
                if why:
                    cell["survive"] = False
                    cell["multiple_testing_flag"] += f"; DISQUALIFIED: {why}"
                cells.append(cell)
    if not cells:
        return {"status": "unavailable",
                "detail": "event_news_study.json has no hypothesis "
                          "cells (n_scored too small?)",
                "cells": [], "summary": {}}
    survivors = [c for c in cells if c.get("survive")]
    return {
        "status": "ok",
        "cells": cells,
        "summary": {
            "n_cells": len(cells),
            "n_survivors": len(survivors),
            "n_scored": res.get("n_scored"),
            "n_events_matched": res.get("n_events_matched"),
            "verdict": res.get("verdict"),
        },
        "detail": "",
    }



def parse_usd_pressure_rotation_json(path):
    """research/usd_pressure_rotation.py JSON -> per-regime screen cells.

    The research script reports raw conditional diffs. This parser flips
    their sign because the registered hypothesis is adverse: positive
    `spread`/`t_stat` here means returns were weaker inside the regime,
    as hypothesized. `raw_diff` retains the unflipped conditional diff.
    """
    try:
        res = json.loads(Path(path).read_text())
    except Exception as e:
        return {"status": "error", "detail": f"bad json: {e}",
                "cells": [], "summary": {}}
    raw_cells = res.get("cells") or []
    if not raw_cells:
        return {"status": "unavailable",
                "detail": "no cells in usd_pressure_rotation output",
                "cells": [], "summary": {}}
    cells = []
    for c in raw_cells:
        diff = c.get("nonoverlap_diff")
        t_raw = c.get("nonoverlap_t_approx")
        n_true = c.get("nonoverlap_n_true") or 0
        outcome = c.get("outcome")
        signal = c.get("signal")
        split = c.get("split") or {}
        # positive effect/t = support for adverse-regime hypothesis
        effect = -diff if diff is not None else None
        t_signed = -t_raw if t_raw is not None else None
        informational = outcome == "expetro"
        replicate = split.get("adverse_replicates")
        survive = bool(
            not informational and n_true >= 15 and effect is not None
            and effect > 0 and t_signed is not None and t_signed >= 1.5
            and replicate)
        cells.append({
            "test": f"{c.get('asset')}/{signal}/{outcome}/h{c.get('horizon')}",
            "series": c.get("asset"),
            "signal": signal,
            "horizon": c.get("horizon"),
            "outcome": outcome,
            "n": n_true,
            "hit_rate": c.get("nonoverlap_hit_true"),
            "t_stat": round(t_signed, 3) if t_signed is not None else None,
            "spread": round(effect, 6) if effect is not None else None,
            "net_spread": None,
            "raw_diff": diff,
            "raw_t": t_raw,
            "overlap_raw_diff": c.get("overlap_diff"),
            "overlap_raw_t": c.get("overlap_t_approx"),
            "mean_true": c.get("nonoverlap_mean_true"),
            "mean_false": c.get("nonoverlap_mean_false"),
            "per_year_consistency": None,
            "replicate": replicate,
            "survive": survive,
            "multiple_testing_flag":
                "set-usd-pressure-rotation family — multi-asset x "
                "multi-regime x horizon x outcome exploratory cells; "
                "nonoverlap t is low-power but phase-dependent; apply "
                "BH-FDR q=0.10 and frozen walk-forward before claiming",
        })
    survivors = [c for c in cells if c.get("survive")]
    primary = [c for c in cells
               if c.get("series") == "PTT" and c.get("outcome") in ("abs", "exset")]
    best = max(primary or cells, key=lambda c: c.get("t_stat") or -99,
               default=None)
    return {
        "status": "ok",
        "cells": cells,
        "summary": {
            "n_cells": len(cells),
            "n_survivors": len(survivors),
            "primary_ptt_best": ({k: best.get(k) for k in
                                  ("test", "n", "t_stat", "spread",
                                   "raw_diff", "replicate", "survive")}
                                 if best else None),
            "data_end": (res.get("meta") or {}).get("data_end"),
            "foreign_flow": (res.get("meta") or {}).get("foreign_flow"),
            "oil_diag": res.get("oil_diag"),
            "errors": (res.get("meta") or {}).get("errors"),
        },
        "detail": "signed positive = adverse-regime support",
    }


def plugin_subprocess(cfg, ctx):
    """Wrap an existing research script.

    params:
      command: argv list — {data}, {tmp}, {repo}, {lab} placeholders
               expanded ({repo}=checkout root, {lab}=gold-lab dir)
      parser:  key into SUBPROCESS_PARSERS
      output:  file the command writes for grid parsers (default: pass
               stdout to *_stdout parsers); also resolved as the data
               dir hint for the event-study parsers
      cwd:     working dir (default: lab dir; {repo}/{lab} expanded)
      timeout: seconds (default 600)
    """
    p = cfg.get("params") or {}
    repl = {"{data}": str(ctx["data_dir"]),
            "{tmp}": str(ctx["tmp_dir"]),
            "{repo}": str(ctx["repo"]),
            "{lab}": str(ctx["lab_dir"])}
    cmd = [str(x).replace("{data}", repl["{data}"])
           .replace("{tmp}", repl["{tmp}"])
           .replace("{repo}", repl["{repo}"])
           .replace("{lab}", repl["{lab}"])
           for x in p.get("command") or []]
    if not cmd:
        return {"status": "error", "detail": "no command",
                "cells": [], "summary": {}}
    cwd_s = str(p.get("cwd") or ctx["lab_dir"])
    for k, v in repl.items():
        cwd_s = cwd_s.replace(k, v)
    cwd = Path(cwd_s)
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
    out_s = str(p.get("output") or "")
    for k, v in repl.items():
        out_s = out_s.replace(k, v)
    arg = out_s or r.stdout
    try:
        res = parser(arg)
    except Exception as e:
        return {"status": "error", "detail": f"parser failed: {e}",
                "cells": [], "summary": {}}
    res["detail"] = (res.get("detail") or "") + \
        f" [rc=0]"
    return res


def parse_usd_pressure_strict_json(path):
    """research/usd_pressure_strict.py JSON -> strict validation cells.

    Effects are direction-normalized: positive spread/t means evidence in
    the hypothesized direction. Basket-scan rows are informational because
    sector baskets overlap heavily; only confirmatory key rows can
    produce survivors.
    """
    try:
        res = json.loads(Path(path).read_text())
    except Exception as e:
        return {"status": "error", "detail": f"bad json: {e}",
                "cells": [], "summary": {}}
    key_rows = res.get("key_tests") or []
    if not key_rows:
        return {"status": "unavailable",
                "detail": "no key_tests in usd_pressure_strict output",
                "cells": [], "summary": {}}
    phase_all = res.get("phase_robustness") or {}
    cells = []
    for r in key_rows:
        non = r.get("nonoverlap") or {}
        direction = r.get("direction")
        raw_diff = non.get("diff")
        raw_t = non.get("t_approx")
        effect = (-raw_diff if direction == "negative" else raw_diff) if raw_diff is not None else None
        signed_t = (-raw_t if direction == "negative" else raw_t) if raw_t is not None else None
        repkey = "negative_replicates" if direction == "negative" else "positive_replicates"
        replicate = (r.get("split") or {}).get(repkey)
        phase = phase_all.get(r.get("id")) or {}
        phase_frac = phase.get("effect_positive_frac")
        q = r.get("bh_q")
        placebo_p = (r.get("placebo") or {}).get("p_one_sided")
        survive = bool(
            r.get("confirmatory")
            and effect is not None and effect > 0
            and signed_t is not None and signed_t >= 1.5
            and q is not None and q <= 0.10
            and replicate
            and phase_frac is not None and phase_frac >= 0.75
            and (non.get("n_true") or 0) >= 15)
        cells.append({
            "test": f"key/{r.get('id')}",
            "series": r.get("group"),
            "signal": r.get("signal"),
            "horizon": r.get("horizon"),
            "outcome": r.get("outcome"),
            "direction": direction,
            "n": non.get("n_true"),
            "hit_rate": non.get("hit_true"),
            "t_stat": round(signed_t, 3) if signed_t is not None else None,
            "spread": round(effect, 6) if effect is not None else None,
            "net_spread": None,
            "raw_diff": raw_diff,
            "raw_t": raw_t,
            "mean_true": non.get("mean_true"),
            "mean_false": non.get("mean_false"),
            "placebo_p": placebo_p,
            "bh_q": q,
            "phase_positive_frac": phase_frac,
            "phase_t_median": phase.get("signed_t_median"),
            "per_year_consistency": None,
            "replicate": replicate,
            "survive": survive,
            "multiple_testing_flag":
                "strict key grid — 14 confirmatory horizon/outcome cells plus "
                "informational single-name/excess/defensive-absolute sensitivities; "
                "BH-FDR over circular-shift placebo p-values plus all-phase "
                "sign check; h21/h63 and basket outcomes remain correlated",
        })
    for r in res.get("basket_scan") or []:
        raw_diff = r.get("diff")
        raw_t = r.get("t_approx")
        effect = -raw_diff if raw_diff is not None else None
        signed_t = -raw_t if raw_t is not None else None
        cells.append({
            "test": f"scan/{r.get('basket')}/h{r.get('horizon')}",
            "series": r.get("basket"),
            "signal": "usd_pressure",
            "horizon": r.get("horizon"),
            "outcome": "basket_absolute_return",
            "direction": "negative",
            "n": r.get("n_true"),
            "hit_rate": r.get("hit_true"),
            "t_stat": round(signed_t, 3) if signed_t is not None else None,
            "spread": round(effect, 6) if effect is not None else None,
            "net_spread": None,
            "raw_diff": raw_diff,
            "raw_t": raw_t,
            "placebo_p": r.get("placebo_p"),
            "bh_q": r.get("bh_q_norm"),
            "per_year_consistency": None,
            "replicate": r.get("negative_replicates"),
            "survive": False,
            "multiple_testing_flag":
                "informational overlapping-basket scan — mechanism/cross-section "
                "evidence only, not an independent survivor count",
        })
    survivors = [c for c in cells if c.get("survive")]
    return {
        "status": "ok",
        "cells": cells,
        "summary": {
            "n_cells": len(cells),
            "n_survivors": len(survivors),
            "survivors": [c["test"] for c in survivors],
            "meta": res.get("meta"),
            "key_tests": key_rows,
            "basket_scan": res.get("basket_scan"),
            "state_decomposition": res.get("state_decomposition"),
            "interactions": res.get("interactions"),
            "timing_shape": res.get("timing_shape"),
            "control_regressions": res.get("control_regressions"),
            "era_replication": res.get("era_replication"),
            "phase_robustness": res.get("phase_robustness"),
            "walkforward": res.get("walkforward"),
        },
        "detail": "positive spread/t = hypothesized-direction support; scan cells informational",
    }


SUBPROCESS_PARSERS = {
    "signal_screen_grid": parse_signal_screen_grid,
    "regime_calendar_grid": parse_regime_calendar_grid,
    "factor_test_stdout": parse_factor_test_stdout,
    "news_event_es_cells": parse_news_event_es_cells,
    "event_news_study_json": parse_event_news_study_json,
    "usd_pressure_rotation_json": parse_usd_pressure_rotation_json,
    "usd_pressure_strict_json": parse_usd_pressure_strict_json,
}


PLUGINS = {
    "builtin.single_series": plugin_single_series,
    "builtin.pair_corr": plugin_pair_corr,
    "subprocess": plugin_subprocess,
}


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
