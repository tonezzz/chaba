#!/usr/bin/env python3
"""vi-eval-feedback.py — delta detector + board-api feedback for the
vi-eval scoreboard (DEV-2430 slice 3).

Compares the newest two docs/reports/vi-eval-*.json runs and posts a
board-api comment to the program card ONLY when something material
changed — silence is the correct default for an uneventful month.
Material = any of:
  * a new strategy enters/exits the scoreboard
  * the #1 ranked strategy (net excess CAGR) changes
  * any strategy's boot CI p5 crosses zero (either direction)
  * any strategy newly passes/fails the decision-grade bar
    (CI p5 > 0 AND DSR >= 0.95)
  * 12m IC sign flip on any registered production-relevant strategy
    (vi-v1, vi-v2)
  * kill-criteria style decay: vi-v1 12m IC_by_year latest year <= 0

Usage:
    vi-eval-feedback.py            # detect + post if material
    vi-eval-feedback.py --dry-run  # print what would be posted
    vi-eval-feedback.py --force    # post even when nothing material
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CARD = "trading-skill-gym-tools-for-clawbot-herm-2eef71"
PRODUCTION_STRATS = ("vi-v1", "vi-v2")


def _load_runs() -> tuple[dict | None, dict | None]:
    files = sorted((ROOT / "docs" / "reports").glob("vi-eval-*.json"))
    if not files:
        return None, None
    try:
        latest = json.loads(files[-1].read_text())
    except (OSError, json.JSONDecodeError):
        return None, None
    prev = None
    for f in reversed(files[:-1]):
        try:
            prev = json.loads(f.read_text())
            break
        except (OSError, json.JSONDecodeError):
            continue
    return latest, prev


def _cost_key(payload: dict) -> str:
    bc = payload.get("base_cost")
    return f"{bc:.4f}" if isinstance(bc, (int, float)) else "0.0015"


def _ranked(results: list[dict], payload: dict) -> list[str]:
    key_name = _cost_key(payload)

    def key(r):
        return -((r.get("portfolio_sim", {}).get("net") or {})
                 .get(key_name, {}).get("excess") or -99)
    return [r["id"] for r in sorted(results, key=key)]


def _passes_bar(r: dict) -> bool:
    st = r.get("stats") or {}
    ci = st.get("boot_excess_ci") or {}
    dsr = ((st.get("sharpe") or {}).get("dsr")) or 0
    return bool(ci) and (ci.get("p5") or -1) > 0 and dsr >= 0.95


def detect(latest: dict, prev: dict | None) -> list[str]:
    out = []
    lr = {r["id"]: r for r in latest.get("results") or []}
    pr = {r["id"]: r for r in (prev or {}).get("results") or []}
    if not prev:
        out.append("first recorded run — baseline established")
        return out
    new = sorted(set(lr) - set(pr))
    gone = sorted(set(pr) - set(lr))
    if new:
        out.append(f"new strategies on scoreboard: {', '.join(new)}")
    if gone:
        out.append(f"strategies dropped: {', '.join(gone)}")
    top_l = _ranked(list(lr.values()), latest)
    top_p = _ranked(list(pr.values()), prev or {})
    if top_l and top_p and top_l[0] != top_p[0]:
        out.append(f"#1 changed: {top_p[0]} -> {top_l[0]}")
    for sid, r in lr.items():
        if sid not in pr:
            continue
        st_new = (r.get("stats") or {}).get("boot_excess_ci") or {}
        st_old = (pr[sid].get("stats") or {}).get("boot_excess_ci") or {}
        if st_new and st_old:
            p5n, p5o = st_new.get("p5"), st_old.get("p5")
            if p5n is not None and p5o is not None:
                if p5o <= 0 < p5n:
                    out.append(f"{sid}: CI p5 crossed ABOVE zero "
                               f"({p5o:+.1%} -> {p5n:+.1%})")
                elif p5o > 0 >= p5n:
                    out.append(f"{sid}: CI p5 fell BELOW zero "
                               f"({p5o:+.1%} -> {p5n:+.1%})")
        was, now = _passes_bar(pr[sid]), _passes_bar(r)
        if now and not was:
            out.append(f"{sid}: NOW PASSES the decision-grade bar "
                       "(CI p5>0 + DSR>=0.95)")
        elif was and not now:
            out.append(f"{sid}: LOST the decision-grade bar")
        ic_new = ((r.get("horizons") or {}).get("12") or {}).get("ic_mean")
        ic_old = ((pr[sid].get("horizons") or {})
                  .get("12") or {}).get("ic_mean")
        if (sid in PRODUCTION_STRATS and ic_new is not None
                and ic_old is not None and (ic_new < 0) != (ic_old < 0)):
            out.append(f"{sid}: 12m IC sign flip "
                       f"({ic_old:+.3f} -> {ic_new:+.3f})")
    for sid in PRODUCTION_STRATS:
        r = lr.get(sid)
        if not r:
            continue
        byyr = (((r.get("horizons") or {}).get("12") or {})
                .get("ic_by_year")) or {}
        if byyr:
            latest_yr = sorted(byyr)[-1]
            if byyr[latest_yr] <= 0:
                out.append(f"DECAY ALERT: {sid} 12m IC in {latest_yr} "
                           f"<= 0 ({byyr[latest_yr]:+.3f}) — kill-criteria "
                           "territory")
    return out


def post(text: str) -> int:
    cli = ROOT / "scripts" / "board" / "board-cli.py"
    rc = subprocess.run(
        [sys.executable, str(cli), "comment", CARD, text,
         "--from", "vi-eval"],
        capture_output=True, text=True)
    if rc.returncode != 0 or '"ok": true' not in rc.stdout:
        print(f"board-api post failed: {rc.stdout} {rc.stderr}",
              file=sys.stderr)
        return 1
    print("posted to card")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    latest, prev = _load_runs()
    if not latest:
        print("no vi-eval-*.json found", file=sys.stderr)
        return 1
    findings = detect(latest, prev)
    if not findings and not args.force:
        print("no material delta — staying quiet")
        return 0
    gen = latest.get("generated_at", "")[:10]
    ranked = _ranked(latest.get("results") or [], latest)
    body = [f"VI-EVAL DELTA ({gen}): " + "; ".join(findings)
            if findings else f"VI-EVAL monthly refresh ({gen}) "
                             "(forced, no material delta)"]
    body.append(f"current ranking: {' > '.join(ranked[:5])}")
    dsr_pass = [r["id"] for r in latest.get("results") or []
                if _passes_bar(r)]
    body.append(f"decision-grade pass list: "
                f"{', '.join(dsr_pass) if dsr_pass else 'EMPTY'}")
    # sealed-OOS layer runs on the same host — mention freshness only,
    # never the verdict numbers (job-local by protocol)
    sealed_dir = ROOT / "data" / "vi-eval" / "sealed"
    sealed = sorted(sealed_dir.glob("sealed-*.json")) \
        if sealed_dir.is_dir() else []
    if sealed:
        body.append(f"sealed-OOS verdict on file: {sealed[-1].name} "
                    "(job-local, not published)")
    text = "\n".join(body)
    if args.dry_run:
        print(text)
        return 0
    return post(text)


if __name__ == "__main__":
    sys.exit(main())
