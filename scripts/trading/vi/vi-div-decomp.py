#!/usr/bin/env python3
"""vi-div-decomp.py — decompose the VI-score edge: dividends vs price.

The Phase-2 backtest showed the TH edge lives in valuation /
balance-sheet / dividends. This script answers: HOW MUCH of the
top-quintile excess return is dividend income vs price appreciation?

Method (point-in-time, TH obs from vi-backtest-*.json):
  For each obs (sym, score_date) with a full forward window:
    entry  = last bar on/before score_date (raw close c0, adj a0)
    exit   = last bar on/before score_date + horizon
    total  = a1/a0 - 1                      (matches fwd_* approx)
    divs   = sum of per-share divs in (d0, d0+horizon]
    divret = divs / c0                      (income return approx)
    priceret = total - divret               (approx residual)
  Quintiles of score within each date -> mean total/div/priceret per
  quintile -> spread Q5-Q1 decomposed into div vs price parts.

Caveats: divret approx ignores reinvestment timing; per-share amounts
as-declared (bonus/split distortion, rare); survivorship bias inherited.

Usage: vi-div-decomp.py [--bt-json PATH]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "reports"
BAR_DIR = ROOT / "data" / "vi-backtest" / "bars"
DAY = 86400


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vb = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")


def bar_index(times, t):
    """last index with times[i] <= t, or None."""
    import bisect
    i = bisect.bisect_right(times, t) - 1
    return i if i >= 0 else None


def obs_window(rec, sd, horizon_days):
    """(c0, a0, c1, a1, div_sum) or None if window incomplete."""
    bars = rec.get("bars") or []
    if not bars:
        return None
    times = [b[0] for b in bars]
    closes = [b[4] for b in bars]
    adjs = [b[6] for b in bars]
    s = vb._ts(sd)
    i0 = bar_index(times, s)
    if i0 is None:
        return None
    i1 = bar_index(times, s + horizon_days * DAY)
    if i1 is None or i1 <= i0:
        return None
    # require the exit bar be near the horizon end (not stale)
    last_t = times[-1]
    if s + horizon_days * DAY - last_t > 45 * DAY:
        return None  # forward window not fully observable yet
    divs = sum(a for t, a in (rec.get("divs") or [])
               if s < t <= s + horizon_days * DAY)
    return closes[i0], adjs[i0], closes[i1], adjs[i1], divs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt-json", default="")
    args = ap.parse_args()
    bt_path = Path(args.bt_json) if args.bt_json else \
        max(REPORT_DIR.glob("vi-backtest-2*.json"))
    bt = json.loads(bt_path.read_text())
    obs = [o for o in bt["obs"] if o.get("region") == "TH"]
    print(f"{len(obs)} TH obs from {bt_path.name}", flush=True)

    bars_cache = {}
    def get_bars(sym):
        if sym not in bars_cache:
            bars_cache[sym] = vb.fetch_bars(sym, False)
        return bars_cache[sym]

    HORIZONS = {"fwd_12": 365, "fwd_6": 182}
    out = {h: [] for h in HORIZONS}
    for o in obs:
        if o.get("score") is None:
            continue
        rec = get_bars(o["sym"])
        for h, days in HORIZONS.items():
            w = obs_window(rec, o["date"], days)
            if w is None:
                continue
            c0, a0, c1, a1, divs = w
            if not c0 or not a0:
                continue
            total = a1 / a0 - 1.0
            divret = divs / c0
            out[h].append({
                "sym": o["sym"], "date": o["date"], "score": o["score"],
                "total": total, "divret": divret,
                "priceret": total - divret,
                "fwd": o.get(h), "bench": o.get("bench_" + h.split("_")[1]),
            })
    for h in out:
        print(f"{h}: {len(out[h])} obs", flush=True)

    # ---- quintile decomposition per horizon ----
    analysis = {}
    for h, rows in out.items():
        by_date = defaultdict(list)
        for r in rows:
            by_date[r["date"]].append(r)
        quint = defaultdict(list)
        for d, rs in by_date.items():
            rs.sort(key=lambda r: r["score"], reverse=True)
            n = len(rs)
            for i, r in enumerate(rs):
                q = min(5, int(i * 5 / n) + 1)  # 1=top score
                quint[q].append(r)
        qstats = {}
        for q in range(1, 6):
            rs = quint[q]
            if not rs:
                continue
            qstats[q] = {
                "n": len(rs),
                "total": round(statistics.mean(r["total"] for r in rs), 4),
                "divret": round(statistics.mean(r["divret"] for r in rs), 4),
                "priceret": round(statistics.mean(r["priceret"] for r in rs), 4),
                "div_share": round(
                    statistics.mean(r["divret"] for r in rs) /
                    statistics.mean(r["total"] for r in rs), 3)
                    if statistics.mean(r["total"] for r in rs) else None,
            }
        spread_total = (qstats[1]["total"] - qstats[5]["total"])
        spread_div = (qstats[1]["divret"] - qstats[5]["divret"])
        spread_price = (qstats[1]["priceret"] - qstats[5]["priceret"])
        analysis[h] = {
            "quintiles": qstats,
            "spread_total": round(spread_total, 4),
            "spread_div": round(spread_div, 4),
            "spread_price": round(spread_price, 4),
            "div_share_of_spread": round(spread_div / spread_total, 3)
                if spread_total else None,
        }

    # ---- headline: does score predict divret itself? ----
    # correlation score vs divret and score vs priceret per horizon
    def spear(xs, ys):
        # rank spearman via average ranks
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

    for h, rows in out.items():
        xs = [r["score"] for r in rows]
        analysis[h]["spearman_score_vs_divret"] = round(
            spear(xs, [r["divret"] for r in rows]), 4)
        analysis[h]["spearman_score_vs_priceret"] = round(
            spear(xs, [r["priceret"] for r in rows]), 4)
        analysis[h]["spearman_score_vs_total"] = round(
            spear(xs, [r["total"] for r in rows]), 4)

    payload = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "method": "PIT obs; total=adj return, divret=sum(divs)/"
                         "entry raw close, priceret=residual",
               "n": {h: len(r) for h, r in out.items()},
               "analysis": analysis}
    stamp = datetime.now().strftime("%Y-%m-%d")
    jp = REPORT_DIR / f"vi-div-decomp-{stamp}.json"
    mp = REPORT_DIR / f"vi-div-decomp-{stamp}.md"
    jp.write_text(json.dumps(payload, indent=1))
    write_md(mp, payload)
    print(f"wrote {mp}", flush=True)
    return 0


def write_md(path: Path, p: dict) -> None:
    a = p["analysis"]
    L = [f"# VI edge decomposition — dividends vs price "
         f"({p['generated_at'][:10]})\n"]
    for h, d in a.items():
        L.append(f"\n## {h} (n={p['n'][h]})\n")
        L.append("| Q | n | total | divret | priceret | div/total |")
        L.append("|---|---|---|---|---|---|")
        for q in range(1, 6):
            s = d["quintiles"].get(q)
            if not s:
                continue
            L.append(f"| Q{q} | {s['n']} | {s['total']*100:+.1f}% | "
                     f"{s['divret']*100:+.1f}% | {s['priceret']*100:+.1f}% | "
                     f"{(s['div_share'] or 0)*100:.0f}% |")
        L.append(f"\nQ1−Q5 spread: total {d['spread_total']*100:+.1f}% = "
                 f"div {d['spread_div']*100:+.1f}% + price "
                 f"{d['spread_price']*100:+.1f}% "
                 f"→ **div share of spread: "
                 f"{(d['div_share_of_spread'] or 0)*100:.0f}%**")
        L.append(f"\nSpearman(score, component): total "
                 f"{d['spearman_score_vs_total']}, divret "
                 f"{d['spearman_score_vs_divret']}, priceret "
                 f"{d['spearman_score_vs_priceret']}")
    L.append("\n## Caveats\n- divret = sum(per-share divs)/entry close, "
             "no reinvestment timing.\n- Per-share amounts as-declared "
             "(bonus/split distortion, rare).\n- Survivorship bias "
             "inherited.\n")
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
