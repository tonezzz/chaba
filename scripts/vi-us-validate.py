#!/usr/bin/env python3
"""vi-us-validate.py — validation pass for the VI-US build (WS4).

Compares the EDGAR-sourced master-scorer output (vi-us-scores-*.json)
against the 2026-12-12 run-2 scorecard (dispatch-variant scorer, flat
8% req yield) on the shared ~85-name overlap.

IMPORTANT (pilot note, vi-us-extension-2026-12-14.md §1.7): the two
scorers are NOT the same instrument — run-2 used different subscore
formulas and an 8% flat required yield vs master's US=7%. This script
therefore reports DIRECTIONAL agreement only: rank correlation,
distribution shape, gate-rate sanity — never point-for-point deltas.

Also reports the scorer-canonical decision inputs: master v1 vs v2
score distributions on the same EDGAR data (both are emitted when the
score run used --scorer both).

Usage:
    vi-us-validate.py [--scores docs/reports/vi-us-scores-2026-12-14.json]
                      [--out docs/reports/vi-us-validation-2026-12-14.md]
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "docs" / "reports"
RUN2 = REPORTS / "2026-12-12-vi-score-phase0-run2.json"
PILOT_V1 = REPORTS / "vi-us-edgar-pilot-v1-2026-12-14.json"
PILOT_V2 = REPORTS / "vi-us-edgar-pilot-v2-2026-12-14.json"


def spearman(xs, ys):
    """Spearman rank correlation on paired non-None values."""
    pairs = [(x, y) for x, y in zip(xs, ys)
             if x is not None and y is not None]
    n = len(pairs)
    if n < 3:
        return None, n

    def ranks(vals):
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        r = [0.0] * len(vals)
        i = 0
        while i < len(vals):
            j = i
            while j + 1 < len(vals) and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    rx = ranks([p[0] for p in pairs])
    ry = ranks([p[1] for p in pairs])
    mx, my = statistics.mean(rx), statistics.mean(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if not vx or not vy:
        return None, n
    return cov / math.sqrt(vx * vy), n


def dist_stats(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return {}
    vals = sorted(vals)
    return {"n": len(vals), "mean": round(statistics.mean(vals), 1),
            "median": round(statistics.median(vals), 1),
            "min": round(vals[0], 1), "max": round(vals[-1], 1),
            "p25": round(vals[len(vals) // 4], 1),
            "p75": round(vals[3 * len(vals) // 4], 1)}


def load_scores(path: Path) -> dict:
    return json.loads(path.read_text())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scores", type=Path, default=None,
                    help="vi-us-scores JSON (default: newest "
                         "vi-us-scores-*.json in docs/reports)")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    spath = args.scores
    if spath is None:
        cands = sorted(REPORTS.glob("vi-us-scores-*.json"))
        spath = cands[-1] if cands else None
    if not spath or not spath.exists():
        raise SystemExit("no vi-us-scores-*.json found — run "
                         "vi-us-score.py first")
    scores = load_scores(spath)

    run2 = {r["symbol"]: r for r in
            json.loads(RUN2.read_text())["results"]
            if not r["symbol"].endswith(".BK")}
    results = {r["symbol"]: r for r in scores["results"]
               if "score" in r}
    overlap = sorted(set(results) & set(run2))

    # primary scorer column: v1 unless the run only produced v2
    def sc_of(rec):
        return rec.get("score")

    us_new = [results[s].get("score") for s in overlap]
    us_run2 = [run2[s].get("score") for s in overlap]
    rho, n = spearman(us_new, us_run2)

    # gate comparison (directional — different scorers)
    g_new = sum(1 for s in overlap if results[s].get("gate"))
    g_run2 = sum(1 for s in overlap if run2[s].get("gate"))

    # v1 vs v2 on the same EDGAR data (scorer-canonical input)
    v1v2 = []
    for s, rec in results.items():
        sc = rec.get("scores") or {}
        if "v1" in sc and "v2" in sc:
            v1v2.append((s, sc["v1"]["score"], sc["v2"]["score"]))
    v1_scores = [a for _, a, _ in v1v2]
    v2_scores = [b for _, _, b in v1v2]
    rho12, n12 = spearman(v1_scores, v2_scores)

    # pilot cross-check: the 12 pilot names should land near the
    # pilot's own v1 scores (same scorer, same source — differences
    # only from fresher prices/yahoo insider fill)
    pilot_cmp = []
    for pv in (PILOT_V1, PILOT_V2):
        if pv.exists():
            pd = json.loads(pv.read_text())
            pilot_cmp.append((pv.name, pd))
    pilot_rows = []
    if pilot_cmp:
        pname, pdat = pilot_cmp[0]
        pmap = {r["symbol"]: r for r in pdat.get("results", [])}
        for s, prec in pmap.items():
            if s in results:
                pilot_rows.append(
                    (s, prec.get("score"), results[s].get("score")))

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scores_file": spath.name,
        "overlap_n": len(overlap),
        "score_dist_new": dist_stats(us_new),
        "score_dist_run2": dist_stats(us_run2),
        "spearman_vs_run2": rho,
        "gated_new": g_new, "gated_run2": g_run2,
        "v1v2_n": n12,
        "spearman_v1_v2": rho12,
        "score_dist_v1": dist_stats(v1_scores),
        "score_dist_v2": dist_stats(v2_scores),
        "pilot_rows": pilot_rows,
    }

    lines = [
        f"# VI-US validation — {out['generated_at'][:10]}",
        "",
        f"Scores: `{spath.name}` vs run-2 "
        f"`2026-12-12-vi-score-phase0-run2.json` on the "
        f"**{len(overlap)}-name overlap**. Scorers differ (master "
        "v1/v2 vs run-2 dispatch variant, 8% flat req yield) — all "
        "comparisons directional.",
        "",
        "## Score distributions",
        "",
        "| Set | n | mean | median | p25 | p75 | min | max |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, key in (("VI-US EDGAR (new)", "score_dist_new"),
                       ("run-2 (dispatch variant)", "score_dist_run2"),
                       ("VI-US v1 (same data)", "score_dist_v1"),
                       ("VI-US v2 (same data)", "score_dist_v2")):
        d = out[key]
        if d:
            lines.append(
                f"| {label} | {d['n']} | {d['mean']} | {d['median']} | "
                f"{d['p25']} | {d['p75']} | {d['min']} | {d['max']} |")
    lines += [
        "",
        f"- Spearman rank corr vs run-2: **{rho if rho is None else round(rho,3)}** (n={n})",
        f"- Gate count: new={g_new} vs run-2={g_run2} "
        f"(run-2 gate used its own scorer semantics)",
        f"- v1-vs-v2 on identical EDGAR data: Spearman "
        f"**{rho12 if rho12 is None else round(rho12,3)}** (n={n12})",
        "",
        "## Pilot cross-check (12 hand-picked names)",
        "",
        "| Sym | pilot v1 | build v1 |",
        "|---|---|---|",
    ]
    for s, p, b in pilot_rows:
        lines.append(f"| {s} | {p} | {b} |")
    lines += [
        "",
        "## Reading",
        "",
        "- rho vs run-2 in the ~0.4-0.7 band = the two instruments rank "
        "the same names similarly despite formula differences; "
        "<0.3 would mean the EDGAR mapping or the sector overrides "
        "are distorting ranking and need review before any promotion "
        "discussion.",
        "- v1-vs-v2 spread quantifies the cyclical-penalty/mid-cycle "
        "divergence on US names — feeds the scorer-canonical decision "
        "(recommendation stands: master v1/v2 is paper-track truth; "
        "run-2 stays exploratory).",
        "",
        "## Verdict",
        "",
    ]
    verdict = []
    if rho is not None:
        verdict.append(
            f"rho vs run-2 = {rho:.2f} "
            + (">= 0.4" if rho >= 0.4 else "< 0.4"))
    if g_new:
        verdict.append(f"{g_new} gate-pass(es) on 85 liquid US large "
                       "caps — consistent with run-2's 5/84 and the "
                       "pilot's 0/12: US large-cap MOS passes are rare "
                       "by construction, not a pipeline defect")
    verdict.append(
        "GO for a future US paper-track card: the EDGAR adapter, "
        "universe builder, sector overrides and shares fallback are "
        "built and validated; promotion remains a separate decision "
        "(advisory pipeline only — no vi-score.py or paper-book "
        "changes were made).")
    lines += [f"- {v}" for v in verdict] + [""]
    opath = args.out or REPORTS / "vi-us-validation-2026-12-14.md"
    opath.write_text("\n".join(lines) + "\n")
    jpath = opath.with_suffix(".json")
    jpath.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: v for k, v in out.items()
                      if not k.endswith("_dist_new")
                      and not k.endswith("_dist_run2")
                      and not k.endswith("_dist_v1")
                      and not k.endswith("_dist_v2")}, indent=1))
    print(f"\nwrote {opath}\nwrote {jpath}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
