#!/usr/bin/env python3
"""vi-flags-backtest.py — do forensic flags predict forward returns?

Joins point-in-time flag scores with the Phase-2 backtest observations.
For every obs (sym, score_date) in docs/reports/vi-backtest-*.json we
rebuild the fundamentals panel a trader could see at that date —
every annual/quarterly asOfDate must be published >= LAG_DAYS before
the score date (same 150d convention as vi-backtest.py) — run
vi-flags.score_name() unchanged, and attach the obs' realized
fwd_3/6/12m + benchmark returns.

TH universe only (the validated sleeve; US showed no score edge).

Questions answered:
  1. Do HIGH-flag names underperform clean names forward?
  2. Which individual flags carry signal?
  3. Dose-response: more flags -> worse returns?
  4. Gating question: within the TOP-score half (the names the gate
     would actually pick), do flags still separate winners from losers?
  5. Stability: does the flag->return relation hold across years?

Usage:
    vi-flags-backtest.py [--refresh] [--max-age 75] [--out-prefix vi-flags-backtest]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
REPORT_DIR = ROOT / "docs" / "reports"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vf = _load("vi_flags", SCRIPTS / "trading" / "vi" / "vi-flags.py")   # loads vi-backtest as vb
vb = vf._vbmod()

LAG = vb.LAG_DAYS  # 150 — same publication-lag convention


def pit_freq(ts: dict, score_date: str) -> dict:
    """{type:{asof:val}} restricted to periods published by score_date."""
    ok = vb._eligible_dates(ts, score_date)
    return {t: {d: v for d, v in s.items() if d in ok}
            for t, s in (ts or {}).items()}


def pit_rec(ts_rec: dict, score_date: str) -> dict:
    return {
        "symbol": ts_rec.get("symbol"),
        "annual": pit_freq(ts_rec.get("annual") or {}, score_date),
        "quarterly": pit_freq(ts_rec.get("quarterly") or {}, score_date),
        "fetched_at": ts_rec.get("fetched_at"),
    }


# ---------------------------------------------------------------- stats --

def _stats(rows: list[dict], key: str = "fwd_12") -> dict:
    vals = [r[key] for r in rows if r.get(key) is not None]
    exc = [r[key] - r["bench_" + key.split("_")[1]]
           for r in rows
           if r.get(key) is not None and r.get("bench_" + key.split("_")[1]) is not None]
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "mean": round(statistics.mean(vals), 4),
        "median": round(statistics.median(vals), 4),
        "excess_mean": round(statistics.mean(exc), 4) if exc else None,
        "hit_rate": round(sum(1 for v in vals if v > 0) / len(vals), 3),
    }


def group_stats(rows: list[dict], key: str, horizons=("fwd_12", "fwd_6", "fwd_3")):
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return {str(k): {h: _stats(v, h) for h in horizons}
            for k, v in sorted(groups.items(), key=lambda kv: str(kv[0]))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--max-age", type=int, default=75)
    ap.add_argument("--bt-json", default="")
    ap.add_argument("--out-prefix", default="vi-flags-backtest")
    args = ap.parse_args()

    bt_path = Path(args.bt_json) if args.bt_json else \
        max(REPORT_DIR.glob("vi-backtest-*.json"))
    bt = json.loads(bt_path.read_text())
    obs = [o for o in bt["obs"] if o.get("region") == "TH"]
    syms = sorted({o["sym"] for o in obs})
    print(f"backtest: {bt_path.name} — {len(obs)} TH obs, {len(syms)} symbols",
          flush=True)

    # ---- fetch timeseries (cached in data/vi-flags/timeseries/) ----
    ns = argparse.Namespace(refresh=args.refresh, max_age=args.max_age)
    ts_all = vf.fetch_all(syms, ns)
    print(f"timeseries fetched: {len(ts_all)}", flush=True)

    # ---- score flags point-in-time per obs ----
    rows = []
    done = 0
    for o in obs:
        sd = o["date"]
        rec = ts_all.get(o["sym"])
        if not rec:
            continue
        sc = vf.score_name(pit_rec(rec, sd))
        fl = sc["flags"]
        row = {
            "sym": o["sym"], "date": sd, "region": o["region"],
            "score": o.get("score"),
            "fwd_3": o.get("fwd_3"), "fwd_6": o.get("fwd_6"),
            "fwd_12": o.get("fwd_12"),
            "bench_3": o.get("bench_3"), "bench_6": o.get("bench_6"),
            "bench_12": o.get("bench_12"),
            "flag_count": sc["flag_count"],
            "worst_severity": sc["worst_severity"],
            "has_data": sc["has_data"],
        }
        for name, f in fl.items():
            row[f"flag_{name}"] = bool(f.get("flag"))
            row[f"sev_{name}"] = f.get("severity")
        rows.append(row)
        done += 1
        if done % 200 == 0:
            print(f"  scored {done}/{len(obs)}", flush=True)
    print(f"scored {len(rows)} obs", flush=True)

    # ---- analyses ----
    FLAG_NAMES = list(vf.FLAG_FNS)
    analysis = {}

    analysis["by_worst_severity"] = group_stats(
        rows, lambda r: r["worst_severity"])

    analysis["by_flag_count"] = group_stats(
        rows, lambda r: min(r["flag_count"], 4))

    per_flag = {}
    for fn in FLAG_NAMES:
        per_flag[fn] = group_stats(
            rows, lambda r, k=f"flag_{fn}": "flag" if r.get(k) else "clean")
    analysis["per_flag"] = per_flag

    # gating question: within each date's top-score half
    by_date = defaultdict(list)
    for r in rows:
        if r.get("score") is not None:
            by_date[r["date"]].append(r)
    top_rows = []
    for d, rs in by_date.items():
        rs.sort(key=lambda r: r["score"], reverse=True)
        top_rows.extend(rs[: max(1, len(rs) // 2)])
    analysis["top_score_half"] = {
        "overall": {h: _stats(top_rows, h) for h in ("fwd_12", "fwd_6")},
        "by_worst_severity": group_stats(top_rows,
                                       lambda r: r["worst_severity"]),
    }

    # per-year stability (fwd_12 only)
    by_year = defaultdict(list)
    for r in rows:
        by_year[r["date"][:4]].append(r)
    analysis["by_year_severity"] = {
        y: group_stats(rs, lambda r: r["worst_severity"])
        for y, rs in sorted(by_year.items())}

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": ("PIT flags: annual+quarterly asOfDates filtered by "
                   f"{LAG}d publication lag, vi-flags.score_name() "
                   "unchanged; joined to " + bt_path.name +
                   " TH obs (fwd returns vs equal-weight bench)"),
        "n_obs": len(rows),
        "n_symbols": len(syms),
        "n_with_fwd12": sum(1 for r in rows if r.get("fwd_12") is not None),
        "analysis": analysis,
        "rows": rows,
    }

    stamp = datetime.now().strftime("%Y-%m-%d")
    json_path = REPORT_DIR / f"{args.out_prefix}-{stamp}.json"
    md_path = REPORT_DIR / f"{args.out_prefix}-{stamp}.md"
    json_path.write_text(json.dumps(payload, indent=1))
    write_md(md_path, payload)
    print(f"wrote {md_path} + {json_path}", flush=True)
    return 0


def _g(s: dict) -> str:
    if not s or s.get("n", 0) == 0:
        return "—"
    return (f"n={s['n']} avg={s['mean']*100:+.1f}% "
            f"xs={s['excess_mean']*100:+.1f}% hit={s['hit_rate']*100:.0f}%")


def write_md(path: Path, p: dict) -> None:
    a = p["analysis"]
    L = []
    L.append(f"# VI forensic flags — backtest ({p['generated_at'][:10]})\n")
    L.append(f"{p['n_obs']} TH obs across {p['n_symbols']} symbols; "
             f"{p['n_with_fwd12']} with 12m forward returns.\n")
    L.append("Point-in-time: fundamentals filtered by 150d publication "
             "lag, flags computed by `vi-flags.score_name()` unchanged, "
             "joined to Phase-2 backtest forward returns.\n")

    sev_order = ["none", "low", "medium", "high"]
    L.append("\n## Worst severity vs forward returns\n")
    L.append("| severity | fwd_12 | fwd_6 | fwd_3 |")
    L.append("|---|---|---|---|")
    for sev in sev_order:
        hs = a["by_worst_severity"].get(sev)
        if hs:
            L.append(f"| {sev} | {_g(hs.get('fwd_12'))} | {_g(hs.get('fwd_6'))} "
                     f"| {_g(hs.get('fwd_3'))} |")

    L.append("\n## Flag count dose-response\n")
    L.append("| flags | fwd_12 | fwd_6 |")
    L.append("|---|---|---|")
    for fc, hs in a["by_flag_count"].items():
        L.append(f"| {fc} | {_g(hs.get('fwd_12'))} | {_g(hs.get('fwd_6'))} |")

    L.append("\n## Per-flag: flagged vs clean (fwd_12)\n")
    L.append("| flag | clean | flagged |")
    L.append("|---|---|---|")
    for fn, gs in a["per_flag"].items():
        c, f = gs.get("clean", {}), gs.get("flag", {})
        L.append(f"| {fn} | {_g(c.get('fwd_12'))} | {_g(f.get('fwd_12'))} |")

    L.append("\n## Gating question — top-score half per date\n")
    L.append(f"Overall: {_g(a['top_score_half']['overall'].get('fwd_12'))}")
    L.append("\n| severity | fwd_12 | fwd_6 |")
    L.append("|---|---|---|")
    for sev in sev_order:
        hs = a["top_score_half"]["by_worst_severity"].get(sev)
        if hs:
            L.append(f"| {sev} | {_g(hs.get('fwd_12'))} | {_g(hs.get('fwd_6'))} |")

    L.append("\n## Per-year stability (fwd_12, by worst severity)\n")
    for y, gs in a["by_year_severity"].items():
        L.append(f"\n**{y}**")
        L.append("| severity | fwd_12 |")
        L.append("|---|---|")
        for sev in sev_order:
            hs = gs.get(sev)
            if hs:
                L.append(f"| {sev} | {_g(hs.get('fwd_12'))} |")

    L.append("\n## Caveats\n"
             "- Flags run on ANNUAL series (~5 FY depth) — quarterly "
             "cross-checks thin out for early score dates.\n"
             "- Survivorship-biased universe (same as Phase-2).\n"
             "- fwd_12 obs shrink toward recent dates; per-year table "
             "shows declining n.\n"
             "- 'excess' = mean(fwd - equal-weight TH bench) paired per obs.\n")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
