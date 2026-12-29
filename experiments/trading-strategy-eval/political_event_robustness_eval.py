#!/usr/bin/env python3
"""political_event_robustness_eval.py — Robustness, subtype-split, cluster-dedup,
and causal tradability audit for SET political events (card
robustness-pass-political-event-promote-6a09ca, event-taxonomy class
`political_event`, n=24, 2005-2026).

Tests:
  1. Baseline windows [-1,+1], [-1,+5], [-1,+21] vs anchor-shift placebo
     (B=2000, sampling dates at least +/-21td away from ANY event date).
  2. <30 calendar-day cluster deduplication (keeping earliest event per cluster).
  3. Subtype split: court_ruling, election, crisis, pm_change, coup, plus
     grouped crisis+court_ruling vs electoral (election) / election+pm_change.
  4. Causal tradable entries: E_t0_close [0,+21] and E_t1_open [+1,+21],
     net of 30 bps round-trip (0.0030).
  5. Era split: 2005-2015 vs 2016-2026.

Run with the gold venv:
  /home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
      experiments/trading-strategy-eval/political_event_robustness_eval.py

Outputs:
  docs/reports/trading-strategy-eval/political-event-robustness-<date>.json
  docs/reports/trading-strategy-eval/political-event-robustness-<date>.md
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVENTS = ROOT / "experiments" / "event-store" / "events" / "political_event.jsonl"
DEFAULT_SET_CSV = Path("/home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set_pit_stocks/SET.csv")
DEFAULT_OUT_DIR = ROOT / "docs" / "reports" / "trading-strategy-eval"
RT_COST_FRAC = 0.0030  # 30 bps RT


def load_events(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    rows.sort(key=lambda r: str(r.get("ann_date") or ""))
    return rows


def load_set(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    for c in ("open", "high", "low", "close"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.set_index("date")


def map_t0(ann_date: str, dates: pd.DatetimeIndex) -> int | None:
    d = pd.Timestamp(ann_date)
    pos = int(dates.searchsorted(d, side="left"))
    return pos if pos < len(dates) else None


def cluster_dedup(events: list[dict[str, Any]], gap_days: int = 30) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    last_dt: pd.Timestamp | None = None
    for ev in sorted(events, key=lambda r: str(r.get("ann_date") or "")):
        dt = pd.Timestamp(ev["ann_date"])
        if last_dt is None or (dt - last_dt).days >= gap_days:
            kept.append(ev)
            last_dt = dt
    return kept


def window_ret(df: pd.DataFrame, t0: int, a: int, b: int, entry_col: str = "close") -> float | None:
    ia = t0 + a
    ib = t0 + b
    if ia < 0 or ib >= len(df) or ia >= ib:
        return None
    px_a = float(df.iloc[ia][entry_col])
    px_b = float(df.iloc[ib]["close"])
    if not np.isfinite(px_a) or not np.isfinite(px_b) or px_a <= 0 or px_b <= 0:
        return None
    return px_b / px_a - 1.0


def _stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "mean_pct": None, "median_pct": None, "hit_rate": None, "t_stat": None, "min_pct": None, "max_pct": None}
    arr = np.asarray(vals, dtype=float)
    n = int(arr.size)
    mean = float(np.mean(arr))
    med = float(np.median(arr))
    hit = float(np.mean(arr > 0.0))
    if n >= 2:
        sd = float(np.std(arr, ddof=1))
        t = float(mean / (sd / math.sqrt(n))) if sd > 0 else 0.0
    else:
        t = None
    return {
        "n": n,
        "mean_pct": round(mean * 100.0, 3),
        "median_pct": round(med * 100.0, 3),
        "hit_rate": round(hit, 3),
        "t_stat": round(t, 2) if t is not None else None,
        "min_pct": round(float(np.min(arr)) * 100.0, 2),
        "max_pct": round(float(np.max(arr)) * 100.0, 2),
    }


def anchor_shift_placebo(
    df: pd.DataFrame,
    event_positions: list[int],
    a: int,
    b: int,
    entry_col: str,
    b_draws: int,
    rng: np.random.Generator,
    excl_td: int = 21,
) -> dict[str, Any]:
    n = len(event_positions)
    if n == 0:
        return {"placebo_mean_pct": None, "p_two_sided": None, "p_pos": None, "p_neg": None, "pool_size": 0}
    # Eligible anchor dates >= excl_td away from ANY event date and inside valid bounds
    lo = max(0, -a)
    hi = len(df) - 1 - max(0, b)
    ev_set = np.asarray(event_positions, dtype=int)
    pool = []
    for i in range(lo, hi + 1):
        if np.min(np.abs(ev_set - i)) > excl_td:
            r = window_ret(df, i, a, b, entry_col=entry_col)
            if r is not None:
                pool.append(r)
    if len(pool) < n:
        return {"placebo_mean_pct": None, "p_two_sided": None, "p_pos": None, "p_neg": None, "pool_size": len(pool)}
    pool_arr = np.asarray(pool, dtype=float)
    obs_vals = [window_ret(df, p, a, b, entry_col=entry_col) for p in event_positions]
    obs_vals = [v for v in obs_vals if v is not None]
    obs_mean = float(np.mean(obs_vals))

    idx = rng.integers(0, pool_arr.size, size=(b_draws, len(obs_vals)))
    draws = pool_arr[idx].mean(axis=1)
    p_pos = float((np.sum(draws >= obs_mean) + 1) / (b_draws + 1))
    p_neg = float((np.sum(draws <= obs_mean) + 1) / (b_draws + 1))
    p_two = float((np.sum(np.abs(draws) >= abs(obs_mean)) + 1) / (b_draws + 1))
    return {
        "placebo_mean_pct": round(float(np.mean(draws)) * 100.0, 3),
        "p_pos": round(p_pos, 4),
        "p_neg": round(p_neg, 4),
        "p_two_sided": round(p_two, 4),
        "pool_size": int(pool_arr.size),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    ap.add_argument("--set-csv", type=Path, default=DEFAULT_SET_CSV)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--date", default="2026-12-29")
    ap.add_argument("--placebo-b", type=int, default=2000)
    args = ap.parse_args()

    df = load_set(args.set_csv)
    dates = df.index
    raw_events = load_events(args.events)
    dedup_events = cluster_dedup(raw_events, gap_days=30)

    def _enrich(evs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for ev in evs:
            t0 = map_t0(ev["ann_date"], dates)
            if t0 is None:
                continue
            st = str(ev.get("subtype") or (ev.get("meta") or {}).get("type") or "unknown").lower()
            yr = int(dates[t0].year)
            out.append({
                "ann_date": ev["ann_date"],
                "t0_date": str(dates[t0].date()),
                "t0_pos": t0,
                "subtype": st,
                "title": ev.get("title") or "",
                "year": yr,
                "era": "2005-2015" if yr <= 2015 else "2016-2026",
            })
        return out

    all_evs = _enrich(raw_events)
    dd_evs = _enrich(dedup_events)
    all_t0s = [e["t0_pos"] for e in all_evs]
    rng = np.random.default_rng(42)

    # 1. Baseline & causal windows (raw vs <30d dedup)
    windows = [
        ("m1p1", -1, 1, "close", 0.0),
        ("m1p5", -1, 5, "close", 0.0),
        ("m1p21", -1, 21, "close", 0.0),
        ("E_t0_close_0p21_gross", 0, 21, "close", 0.0),
        ("E_t0_close_0p21_net30", 0, 21, "close", RT_COST_FRAC),
        ("E_t1_open_1p21_gross", 1, 21, "open", 0.0),
        ("E_t1_open_1p21_net30", 1, 21, "open", RT_COST_FRAC),
    ]

    window_results: dict[str, Any] = {}
    for wname, a, b, ecol, cost in windows:
        for cohort_name, cohort in (("all", all_evs), ("dedup30d", dd_evs)):
            vals = []
            for e in cohort:
                r = window_ret(df, e["t0_pos"], a, b, entry_col=ecol)
                if r is not None:
                    vals.append(r - cost)
            st = _stats(vals)
            if cost == 0.0:
                pb = anchor_shift_placebo(df, [e["t0_pos"] for e in cohort], a, b, ecol, args.placebo_b, rng)
            else:
                pb = None
            window_results[f"{cohort_name}:{wname}"] = {"stats": st, "placebo": pb}

    # 2. Subtype split (on baseline m1p21 and causal E_t0_close_0p21_net30 & E_t1_open_1p21_net30)
    subtypes = sorted({e["subtype"] for e in all_evs})
    groups = {st: [e for e in all_evs if e["subtype"] == st] for st in subtypes}
    groups["crisis+court_ruling"] = [e for e in all_evs if e["subtype"] in ("crisis", "court_ruling")]
    groups["electoral(election)"] = [e for e in all_evs if e["subtype"] == "election"]
    groups["election+pm_change"] = [e for e in all_evs if e["subtype"] in ("election", "pm_change")]

    subtype_results: dict[str, Any] = {}
    for gname, gevs in groups.items():
        if not gevs:
            continue
        r_m1p21 = [window_ret(df, e["t0_pos"], -1, 21, "close") for e in gevs]
        r_t0_n = [window_ret(df, e["t0_pos"], 0, 21, "close") for e in gevs]
        r_t1_n = [window_ret(df, e["t0_pos"], 1, 21, "open") for e in gevs]
        r_m1p21 = [v for v in r_m1p21 if v is not None]
        r_t0_n = [v - RT_COST_FRAC for v in r_t0_n if v is not None]
        r_t1_n = [v - RT_COST_FRAC for v in r_t1_n if v is not None]
        pb_t0 = anchor_shift_placebo(df, [e["t0_pos"] for e in gevs], 0, 21, "close", args.placebo_b, rng)
        subtype_results[gname] = {
            "n": len(gevs),
            "dates": [e["ann_date"] for e in gevs],
            "m1p21_gross": _stats(r_m1p21),
            "E_t0_close_0p21_net30": _stats(r_t0_n),
            "E_t1_open_1p21_net30": _stats(r_t1_n),
            "placebo_t0_0p21": pb_t0,
        }

    # 3. Era split (2005-2015 vs 2016-2026)
    era_results: dict[str, Any] = {}
    for era in ("2005-2015", "2016-2026"):
        eevs = [e for e in all_evs if e["era"] == era]
        deevs = [e for e in dd_evs if e["era"] == era]
        for label, cohort in (("all", eevs), ("dedup30d", deevs)):
            r_m1p21 = [v for v in (window_ret(df, e["t0_pos"], -1, 21, "close") for e in cohort) if v is not None]
            r_t0 = [v - RT_COST_FRAC for v in (window_ret(df, e["t0_pos"], 0, 21, "close") for e in cohort) if v is not None]
            r_t1 = [v - RT_COST_FRAC for v in (window_ret(df, e["t0_pos"], 1, 21, "open") for e in cohort) if v is not None]
            era_results[f"{label}:{era}"] = {
                "n": len(cohort),
                "m1p21_gross": _stats(r_m1p21),
                "E_t0_close_0p21_net30": _stats(r_t0),
                "E_t1_open_1p21_net30": _stats(r_t1),
            }

    # Event-level detail table
    event_rows = []
    for e in all_evs:
        dd_flag = any(d["ann_date"] == e["ann_date"] and d["title"] == e["title"] for d in dd_evs)
        r_m1p1 = window_ret(df, e["t0_pos"], -1, 1, "close")
        r_m1p21 = window_ret(df, e["t0_pos"], -1, 21, "close")
        r_t0 = window_ret(df, e["t0_pos"], 0, 21, "close")
        r_t1 = window_ret(df, e["t0_pos"], 1, 21, "open")
        event_rows.append({
            **e,
            "kept_dedup30d": dd_flag,
            "m1p1_pct": round(r_m1p1 * 100.0, 2) if r_m1p1 is not None else None,
            "m1p21_pct": round(r_m1p21 * 100.0, 2) if r_m1p21 is not None else None,
            "t0_0p21_net30_pct": round((r_t0 - RT_COST_FRAC) * 100.0, 2) if r_t0 is not None else None,
            "t1_1p21_net30_pct": round((r_t1 - RT_COST_FRAC) * 100.0, 2) if r_t1 is not None else None,
        })

    # Honest verdict determination
    all_t0 = window_results["all:E_t0_close_0p21_net30"]["stats"]
    dd_t0 = window_results["dedup30d:E_t0_close_0p21_net30"]["stats"]
    all_t1 = window_results["all:E_t1_open_1p21_net30"]["stats"]
    dd_t0_pb = window_results["dedup30d:E_t0_close_0p21_gross"]["placebo"]
    e1 = era_results["all:2005-2015"]["E_t0_close_0p21_net30"]
    e2 = era_results["all:2016-2026"]["E_t0_close_0p21_net30"]

    both_eras_same_sign = (
        e1["mean_pct"] is not None and e2["mean_pct"] is not None
        and (e1["mean_pct"] * e2["mean_pct"] > 0)
    )
    dd_survives = (
        dd_t0["mean_pct"] is not None and all_t0["mean_pct"] is not None
        and abs(dd_t0["mean_pct"]) > 0.5
        and (dd_t0_pb["p_two_sided"] or 1.0) < 0.05
    )

    if dd_survives and both_eras_same_sign and dd_t0["n"] >= 15:
        verdict = "pass"
        verdict_note = "Causal post-event drift survives <30d cluster dedup, anchor-shift placebo p<0.05, 30 bps RT, and consistent sign across both eras."
    elif (
        (all_t0["mean_pct"] is not None and abs(all_t0["mean_pct"]) > 0.5)
        and (dd_t0_pb["p_two_sided"] or 1.0) < 0.15
    ):
        verdict = "marginal"
        verdict_note = "Directionally non-zero post-event drift, but thin-n (<=24 events), cluster/era sensitivity, or weak causal placebo p-value blocks promotion to tradeable rule."
    else:
        verdict = "dead"
        verdict_note = "Post-political-event SET drift does NOT survive cluster dedup, anchor-shift placebo, causal entry, and 30 bps RT costs."

    out_data = {
        "schema_version": "political-event-robustness-eval/v1",
        "date": args.date,
        "set_window": [str(dates.min().date()), str(dates.max().date())],
        "n_raw": len(all_evs),
        "n_dedup30d": len(dd_evs),
        "rt_cost_bps": RT_COST_FRAC * 10000.0,
        "placebo_b": args.placebo_b,
        "verdict": verdict,
        "verdict_note": verdict_note,
        "scored_variants_grid": 4,
        "windows": window_results,
        "subtypes": subtype_results,
        "eras": era_results,
        "events": event_rows,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / f"political-event-robustness-{args.date}.json"
    md_path = args.out_dir / f"political-event-robustness-{args.date}.md"
    json_path.write_text(json.dumps(out_data, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# SET Political Event Drift — Robustness & Tradability Audit ({args.date})",
        "",
        f"**Verdict:** `{verdict.upper()}` — {verdict_note}",
        "",
        f"- Raw events: **{len(all_evs)}** · After `<30d` cluster dedup: **{len(dd_evs)}** · RT cost: **30 bps**",
        f"- SET index window: `{out_data['set_window'][0]}` → `{out_data['set_window'][1]}` · Anchor-shift placebo: `B={args.placebo_b}` (`±21td` exclusion)",
        "",
        "## 1. Baseline & Causal Windows (All vs `<30d` Dedup)",
        "",
        "| Cohort | Window | n | Mean | Median | Hit | t-stat | Placebo Mean | p (2-sided) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for k, v in window_results.items():
        cohort, wname = k.split(":", 1)
        st = v["stats"]
        pb = v["placebo"]
        pm = f"{pb['placebo_mean_pct']:+.2f}%" if pb and pb["placebo_mean_pct"] is not None else "—"
        p2 = f"{pb['p_two_sided']:.4f}" if pb and pb["p_two_sided"] is not None else "—"
        lines.append(
            f"| `{cohort}` | `{wname}` | {st['n']} | **{st['mean_pct']:+.2f}%** | {st['median_pct']:+.2f}% | "
            f"{st['hit_rate']:.0%} | {st['t_stat']} | {pm} | {p2} |"
        )

    lines += [
        "",
        "## 2. Subtype Split",
        "",
        "| Subtype / Group | n | `[-1,+21]` gross | `[0,+21]` net 30bps | `[+1,+21]` open net 30bps | Placebo `[0,+21]` p (2s) |",
        "|---|---|---|---|---|---|",
    ]
    for gname, g in subtype_results.items():
        m = g["m1p21_gross"]
        c0 = g["E_t0_close_0p21_net30"]
        c1 = g["E_t1_open_1p21_net30"]
        pb = g["placebo_t0_0p21"]
        p2 = f"{pb['p_two_sided']:.4f}" if pb and pb["p_two_sided"] is not None else "—"
        lines.append(
            f"| `{gname}` | {g['n']} | {m['mean_pct']:+.2f}% (med {m['median_pct']:+.2f}%) | "
            f"**{c0['mean_pct']:+.2f}%** (t={c0['t_stat']}, hit={c0['hit_rate']:.0%}) | "
            f"{c1['mean_pct']:+.2f}% (t={c1['t_stat']}) | {p2} |"
        )

    lines += [
        "",
        "## 3. Era Split (`2005–2015` vs `2016–2026`)",
        "",
        "| Cohort | Era | n | `[-1,+21]` gross | `[0,+21]` net 30bps | `[+1,+21]` open net 30bps |",
        "|---|---|---|---|---|---|",
    ]
    for k, er in era_results.items():
        cohort, era = k.split(":", 1)
        m = er["m1p21_gross"]
        c0 = er["E_t0_close_0p21_net30"]
        c1 = er["E_t1_open_1p21_net30"]
        lines.append(
            f"| `{cohort}` | `{era}` | {er['n']} | {m['mean_pct']:+.2f}% | "
            f"**{c0['mean_pct']:+.2f}%** (t={c0['t_stat']}) | {c1['mean_pct']:+.2f}% (t={c1['t_stat']}) |"
        )

    lines += [
        "",
        "## 4. Event-Level Table",
        "",
        "| Date | t0 | Subtype | Kept | `[-1,+1]` | `[-1,+21]` | `[0,+21]` net | `[+1,+21]` net | Title |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in event_rows:
        f = lambda x: f"{x:+.2f}%" if x is not None else "—"
        lines.append(
            f"| {r['ann_date']} | {r['t0_date']} | `{r['subtype']}` | {'Y' if r['kept_dedup30d'] else 'N'} | "
            f"{f(r['m1p1_pct'])} | {f(r['m1p21_pct'])} | {f(r['t0_0p21_net30_pct'])} | {f(r['t1_1p21_net30_pct'])} | "
            f"{r['title'][:60]} |"
        )
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"VERDICT={verdict} — {verdict_note}")
    print(f"WROTE {md_path} and {json_path}")
    print(f"  all={len(all_evs)} dedup30d={len(dd_evs)}")
    for k in ("all:m1p1", "all:m1p5", "all:m1p21", "dedup30d:m1p21", "all:E_t0_close_0p21_net30", "dedup30d:E_t0_close_0p21_net30", "all:E_t1_open_1p21_net30", "dedup30d:E_t1_open_1p21_net30"):
        v = window_results[k]
        st = v["stats"]
        pb = v["placebo"]
        pstr = f" p2s={pb['p_two_sided']:.4f}" if pb and pb["p_two_sided"] is not None else ""
        print(f"  {k:32s} n={st['n']:2d} mean={st['mean_pct']:+6.2f}% med={st['median_pct']:+6.2f}% hit={st['hit_rate']:.0%} t={st['t_stat']}{pstr}")
    for gname, g in subtype_results.items():
        c0 = g["E_t0_close_0p21_net30"]
        print(f"  SUB {gname:20s} n={g['n']:2d} t0_net={c0['mean_pct']:+6.2f}% med={c0['median_pct']:+6.2f}% t={c0['t_stat']} p2s={g['placebo_t0_0p21']['p_two_sided']}")
    for k, er in era_results.items():
        c0 = er["E_t0_close_0p21_net30"]
        print(f"  ERA {k:20s} n={er['n']:2d} t0_net={c0['mean_pct']:+6.2f}% med={c0['median_pct']:+6.2f}% t={c0['t_stat']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
