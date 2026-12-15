#!/usr/bin/env python3
"""clustered_edge.py — clustering-robust event-study edge stats.

Motivation (card screen-cluster-robust-stats / MED-2561): factor and
candlestick screens fire thousands of overlapping signals across
symbols and adjacent days. Treating each signal as an independent
observation inflates t-stats by ~sqrt(cluster size) — the 2026-12-15
candlestick screen produced |t| > 8 on patterns that are really just
short-term reversal.

Two cheap fixes, both here:

1. daily_collapsed_edge — collapse signals to one observation per
   calendar day (cross-sectional mean signal return minus that day's
   cross-sectional baseline mean). Kills same-day correlation, which is
   the dominant term in these panels.

2. newey_west_t — Newey-West HAC standard errors with lag = h-1 so
   overlapping h-day forward returns don't understate uncertainty.

Usage:
    from clustered_edge import daily_collapsed_edge, day_baselines

    base = day_baselines(all_forward_pairs, h=20)   # {date: mean ret}
    res = daily_collapsed_edge(signal_pairs, base, nw_lag=19)
    # res = {edge, t, n_days, p, mean_sig, mean_base}
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime


def _day_key(d) -> str:
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, date):
        return d.isoformat()
    return str(d)[:10]


def day_baselines(pairs, h=None):
    """pairs: iterable of (date, ret) for EVERY bar's h-day forward
    return (not just signals). Returns {day: mean ret}.

    h is accepted for call-site readability; the pairs are assumed to
    already be for one horizon.
    """
    acc = defaultdict(list)
    for d, r in pairs:
        if r is None:
            continue
        acc[_day_key(d)].append(float(r))
    return {d: sum(v) / len(v) for d, v in acc.items()}


def daily_collapsed_edge(signal_pairs, baseline_by_date, nw_lag=0):
    """Cluster-robust edge for event signals.

    signal_pairs: iterable of (signal_date, forward_return)
    baseline_by_date: {day: mean forward return across all bars that day}
                      from day_baselines() — must be same horizon.
    nw_lag: Newey-West lag; pass h-1 for h-day overlapping returns.

    Returns dict(edge, t, n_days, p, mean_sig, mean_base, daily_diffs).
    edge = mean over days of (mean signal ret that day - baseline that
    day). Days with signals but no baseline are skipped.
    """
    sig = defaultdict(list)
    for d, r in signal_pairs:
        if r is None:
            continue
        sig[_day_key(d)].append(float(r))

    diffs = []
    for d in sorted(sig):
        b = baseline_by_date.get(d)
        if b is None:
            continue
        diffs.append(sum(sig[d]) / len(sig[d]) - b)

    n = len(diffs)
    if n < 3:
        return dict(edge=float("nan"), t=float("nan"), n_days=n,
                    p=float("nan"), mean_sig=float("nan"),
                    mean_base=float("nan"), daily_diffs=diffs)

    mean = sum(diffs) / n
    # Newey-West variance of the mean
    u = [x - mean for x in diffs]
    gamma0 = sum(x * x for x in u) / n
    s2 = gamma0
    for lag in range(1, min(nw_lag, n - 1) + 1):
        w = 1.0 - lag / (nw_lag + 1.0)          # Bartlett weight
        cov = sum(u[i] * u[i - lag] for i in range(lag, n)) / n
        s2 += 2.0 * w * cov
    var_mean = s2 / n
    if var_mean <= 0:
        return dict(edge=mean, t=0.0 if mean == 0 else
                    math.copysign(float("inf"), mean), n_days=n,
                    p=0.0, mean_sig=float("nan"), mean_base=float("nan"),
                    daily_diffs=diffs)
    se = math.sqrt(var_mean)
    t = mean / se
    p = math.erfc(abs(t) / math.sqrt(2.0))    # normal approx, two-sided
    mean_sig = sum(sum(v) for v in sig.values()) / sum(
        len(v) for v in sig.values())
    used = [baseline_by_date[d] for d in sig if d in baseline_by_date]
    return dict(edge=mean, t=float(t), n_days=n, p=float(p),
                mean_sig=mean_sig,
                mean_base=(sum(used) / len(used)) if used else float("nan"),
                daily_diffs=diffs)
