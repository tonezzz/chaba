#!/usr/bin/env python3
"""vi-mom-interact.py — does momentum add to (or subtract from) the VI score?

Two validated-ish signals in the same repo:
  - VI business score (Phase-2 backtest: TH 12m rho ~+0.17, value tilt)
  - 6m price momentum (set_factor_paper OOS experiment, different strategy)

Question: interaction — does conditioning on momentum improve the
score's forward returns, or does the score already contain it?

Method (PIT, TH obs from vi-backtest-*.json):
  mom6 = adjclose return over ~126 trading days ending at score_date
         (needs >=126 bars before date; skips recent listings)
  mom12 = adjclose return over ~252 trading days (reported too)
  Analyses per horizon (fwd_6, fwd_12):
    - Spearman(mom, fwd) vs Spearman(score, fwd) vs combo rank
    - score-top-half x mom-top-half 2x2 -> mean excess vs bench
    - mom quintiles WITHIN score-top-half (does mom sort winners?)
    - score quintiles WITHIN mom-top-half
    - combo = mean pct-rank(score, mom) -> quintile spread

Caveats: momentum crashes / 1m reversal not modeled; single window
2022-2026; multiple comparisons across variants — treat as exploratory.

Usage: vi-mom-interact.py [--bt-json PATH]
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "reports"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vb = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")


def spear(xs, ys):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    n = len(rx)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx) ** 0.5
    vy = sum((b - my) ** 2 for b in ry) ** 0.5
    return cov / (vx * vy) if vx and vy else None


def pct_ranks(vals):
    """0..1 percentile rank per element (average ties)."""
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    r = [0.0] * len(vals)
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2 / max(1, len(vals) - 1)
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def mom_at(rec, sd, lookback_bars):
    bars = rec.get("bars") or []
    if len(bars) <= lookback_bars:
        return None
    times = [b[0] for b in bars]
    adjs = [b[6] for b in bars]
    s = vb._ts(sd)
    i1 = bisect.bisect_right(times, s) - 1
    if i1 is None or i1 < lookback_bars:
        return None
    i0 = i1 - lookback_bars
    if adjs[i0] <= 0:
        return None
    return adjs[i1] / adjs[i0] - 1.0


def excess(rows, key):
    vals = [r[key] - r["bench_" + key.split("_")[1]]
            for r in rows
            if r.get(key) is not None
            and r.get("bench_" + key.split("_")[1]) is not None]
    return round(statistics.mean(vals), 4) if vals else None


def mean_fwd(rows, key):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return round(statistics.mean(vals), 4) if vals else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt-json", default="")
    args = ap.parse_args()
    bt_path = Path(args.bt_json) if args.bt_json else \
        max(REPORT_DIR.glob("vi-backtest-2*.json"))
    bt = json.loads(bt_path.read_text())
    obs = [o for o in bt["obs"] if o.get("region") == "TH"
           and o.get("score") is not None]
    print(f"{len(obs)} TH obs", flush=True)

    bars_cache = {}
    def get_bars(sym):
        if sym not in bars_cache:
            bars_cache[sym] = vb.fetch_bars(sym, False)
        return bars_cache[sym]

    rows = []
    for o in obs:
        rec = get_bars(o["sym"])
        m6 = mom_at(rec, o["date"], 126)
        m12 = mom_at(rec, o["date"], 252)
        rows.append({
            "sym": o["sym"], "date": o["date"], "score": o["score"],
            "mom6": m6, "mom12": m12,
            "fwd_3": o.get("fwd_3"), "fwd_6": o.get("fwd_6"),
            "fwd_12": o.get("fwd_12"),
            "bench_3": o.get("bench_3"), "bench_6": o.get("bench_6"),
            "bench_12": o.get("bench_12"),
        })
    have_mom = [r for r in rows if r["mom6"] is not None]
    print(f"with mom6: {len(have_mom)}", flush=True)

    analysis = {}
    for h in ("fwd_6", "fwd_12"):
        rs = [r for r in have_mom if r.get(h) is not None]
        if len(rs) < 50:
            continue
        xs_score = [r["score"] for r in rs]
        xs_mom = [r["mom6"] for r in rs]
        ys = [r[h] for r in rs]
        # combo rank
        combo = [ (a + b) / 2 for a, b in
                  zip(pct_ranks(xs_score), pct_ranks(xs_mom)) ]
        ys_combo = ys
        d = {
            "n": len(rs),
            "spearman_score": round(spear(xs_score, ys), 4),
            "spearman_mom6": round(spear(xs_mom, ys), 4),
            "spearman_combo": round(spear(combo, ys_combo), 4),
            "spearman_mom12": round(
                spear([r["mom12"] for r in rs if r["mom12"] is not None],
                      [r[h] for r in rs if r["mom12"] is not None]), 4)
                if sum(1 for r in rs if r["mom12"] is not None) > 50
                else None,
        }

        # 2x2: score top-half x mom6 top-half (within each date)
        by_date = defaultdict(list)
        for r in rs:
            by_date[r["date"]].append(r)
        cells = defaultdict(list)
        for dt, drs in by_date.items():
            drs_s = sorted(drs, key=lambda r: r["score"], reverse=True)
            half_s = {id(r) for r in drs_s[:len(drs_s)//2]}
            drs_m = sorted(drs, key=lambda r: r["mom6"], reverse=True)
            half_m = {id(r) for r in drs_m[:len(drs_m)//2]}
            for r in drs:
                key = ("S+" if id(r) in half_s else "S-") + \
                      ("M+" if id(r) in half_m else "M-")
                cells[key].append(r)
        d["cells_2x2"] = {k: {"n": len(v), "mean": mean_fwd(v, h),
                              "excess": excess(v, h)}
                          for k, v in sorted(cells.items())}

        # mom quintiles within score-top-half
        stop = []
        for dt, drs in by_date.items():
            drs_s = sorted(drs, key=lambda r: r["score"], reverse=True)
            stop.extend(drs_s[:len(drs_s)//2])
        stop_m = sorted(stop, key=lambda r: r["mom6"])
        nq = max(1, len(stop_m) // 5)
        d["mom_quintiles_within_topscore"] = [
            {"q": i + 1, "n": len(stop_m[i*nq:(i+1)*nq]),
             "mean": mean_fwd(stop_m[i*nq:(i+1)*nq], h),
             "excess": excess(stop_m[i*nq:(i+1)*nq], h)}
            for i in range(5) if stop_m[i*nq:(i+1)*nq]]

        # combo quintiles (pooled pct ranks across all dates)
        allscore = pct_ranks([r["score"] for r in rs])
        allmom = pct_ranks([r["mom6"] for r in rs])
        combo_all = [(a + b) / 2 for a, b in zip(allscore, allmom)]
        order = sorted(range(len(rs)), key=lambda i: combo_all[i],
                       reverse=True)
        nq2 = max(1, len(order) // 5)
        d["combo_quintiles"] = [
            {"q": i + 1, "n": len(order[i*nq2:(i+1)*nq2]),
             "mean": mean_fwd([rs[i] for i in order[i*nq2:(i+1)*nq2]], h),
             "excess": excess([rs[i] for i in order[i*nq2:(i+1)*nq2]], h)}
            for i in range(5) if order[i*nq2:(i+1)*nq2]]
        analysis[h] = d

    payload = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "method": "PIT obs; mom6=126-bar adj return, mom12=252-bar; "
                         "2x2 halves within date; combo=mean pct-rank",
               "n_rows": len(rows), "n_with_mom": len(have_mom),
               "analysis": analysis, "rows": rows}
    stamp = datetime.now().strftime("%Y-%m-%d")
    jp = REPORT_DIR / f"vi-mom-interact-{stamp}.json"
    mp = REPORT_DIR / f"vi-mom-interact-{stamp}.md"
    jp.write_text(json.dumps(payload, indent=1))
    write_md(mp, payload)
    print(f"wrote {mp}", flush=True)
    return 0


def _p(x):
    return f"{x*100:+.1f}%" if x is not None else "—"


def write_md(path: Path, p: dict) -> None:
    a = p["analysis"]
    L = [f"# VI score x momentum interaction ({p['generated_at'][:10]})\n",
         f"{p['n_rows']} TH obs, {p['n_with_mom']} with 6m momentum.\n"]
    for h, d in a.items():
        L.append(f"\n## {h} (n={d['n']})\n")
        L.append(f"Spearman: score {d['spearman_score']}, "
                 f"mom6 {d['spearman_mom6']}, combo {d['spearman_combo']}"
                 + (f", mom12 {d['spearman_mom12']}"
                    if d.get('spearman_mom12') is not None else ""))
        L.append("\n2x2 (score-half x mom6-half, within date):\n")
        L.append("| cell | n | mean fwd | excess vs bench |")
        L.append("|---|---|---|---|")
        for k, v in d["cells_2x2"].items():
            L.append(f"| {k} | {v['n']} | {_p(v['mean'])} | "
                     f"{_p(v['excess'])} |")
        L.append("\nMom6 quintiles within score-top-half:\n")
        L.append("| q | n | mean | excess |")
        L.append("|---|---|---|---|")
        for v in d["mom_quintiles_within_topscore"]:
            L.append(f"| {v['q']} | {v['n']} | {_p(v['mean'])} | "
                     f"{_p(v['excess'])} |")
        L.append("\nCombo (score+mom rank) quintiles:\n")
        L.append("| q | n | mean | excess |")
        L.append("|---|---|---|---|")
        for v in d["combo_quintiles"]:
            L.append(f"| {v['q']} | {v['n']} | {_p(v['mean'])} | "
                     f"{_p(v['excess'])} |")
    L.append("\n## Caveats\n- Single window, overlapping obs; "
             "exploratory.\n- mom uses adjclose (total return); no "
             "momentum-crash/reversal overlays.\n- Multiple variants "
             "tested — discount single-cell 'wins'.\n")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
