#!/usr/bin/env python3
"""recall-miss-miner — persistent golden-set miss tracker (MEM-3347).

Reads the weekly ablation artifact (~/.local/share/chaba/recall/
ablation-latest.json, written by memory-recall-ablation Sun 10:30),
appends a per-run record to miss-history.jsonl, and classifies misses
that persist across runs:

  stale-case   — expect_ref no longer exists in the repo -> golden case drifted
  ranking-gap  — an arm ranks the ref but below hit threshold -> near miss
  corpus-gap   — expect_ref exists, no arm surfaces it -> real retrieval gap

"Persistent" = union-miss (no arm hit) in >= MIN_RUNS of the last
HISTORY_WINDOW recorded runs. Posts ONE board-api comment on the standing
watch card, and only when the persistent-miss signature changes — weekly
cadence must not spam the board when nothing moved.

State lives under ~/.local/share/chaba/recall/ (runtime, not canonical).

Usage:
  recall-miss-miner.py [--ablation PATH] [--state-dir DIR]
                       [--repo PATH] [--dry-run] [--self-test]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_ABLATION = Path.home() / ".local/share/chaba/recall/ablation-latest.json"
DEFAULT_STATE = Path.home() / ".local/share/chaba/recall"
WATCH_CARD = "memory-golden-miss-watch"
MIN_RUNS = 2          # persistent = missed in at least this many runs
HISTORY_WINDOW = 4    # consider only the last N recorded runs
RANKING_GAP_MAX = 50  # L2 rank <= this counts as a near miss, not a deep miss

ARMS = ("L0", "L1", "L2", "D")


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _union_hit(case: dict) -> bool:
    arms = case.get("arms") or {}
    return any((arms.get(a) or {}).get("hit") for a in ARMS)


def _best_rank(case: dict) -> tuple[str | None, int | None]:
    """Best (lowest) rank across arms that record one."""
    best_arm, best = None, None
    for a in ARMS:
        r = ((case.get("arms") or {}).get(a) or {}).get("rank")
        if isinstance(r, int) and (best is None or r < best):
            best_arm, best = a, r
    return best_arm, best


def classify(case: dict, repo: Path) -> str:
    ref = case.get("expect_ref") or ""
    if ref and not (repo / ref).exists():
        return "stale-case"
    arm, rank = _best_rank(case)
    if arm and rank is not None and rank <= RANKING_GAP_MAX:
        return "ranking-gap"
    return "corpus-gap"


def persistent_misses(history: list[dict], cases: list[dict],
                      repo: Path) -> dict[str, dict]:
    """case_id -> {question, expect_ref, cls, runs, last_seen} for misses
    seen in >= MIN_RUNS of the last HISTORY_WINDOW runs."""
    window = history[-HISTORY_WINDOW:]
    by_id = {c["id"]: c for c in cases if not c.get("no_answer")}
    counts: dict[str, int] = {}
    last_seen: dict[str, str] = {}
    for rec in window:
        for mid in rec.get("missed") or []:
            counts[mid] = counts.get(mid, 0) + 1
            last_seen[mid] = rec.get("date", "")
    out = {}
    for mid, n in counts.items():
        if n < MIN_RUNS or mid not in by_id:
            continue
        case = by_id[mid]
        out[mid] = {
            "question": case.get("question", ""),
            "expect_ref": case.get("expect_ref", ""),
            "cls": classify(case, repo),
            "runs": n,
            "window": len(window),
            "last_seen": last_seen.get(mid, ""),
        }
    return out


def signature(persist: dict[str, dict]) -> str:
    body = "\n".join(f"{k}:{v['cls']}" for k, v in sorted(persist.items()))
    return hashlib.sha1(body.encode()).hexdigest()[:12]


def render_report(persist: dict[str, dict], as_of: str) -> str:
    lines = [
        f"# Recall golden-set miss report — {as_of}",
        "",
        f"Persistent misses (>= {MIN_RUNS} of last {HISTORY_WINDOW} runs): "
        f"**{len(persist)}**",
        "",
        "| case | class | runs | expect_ref | question |",
        "|---|---|---|---|---|",
    ]
    for mid, m in sorted(persist.items()):
        lines.append(
            f"| `{mid}` | {m['cls']} | {m['runs']}/{m['window']} | "
            f"`{m['expect_ref']}` | {m['question'][:70]} |")
    lines += [
        "",
        "Classes: `stale-case` = expect_ref gone (fix the golden case); "
        "`ranking-gap` = arm ranks it <= "
        f"{RANKING_GAP_MAX} but misses top-k (tune ranking); "
        "`corpus-gap` = ref exists, nothing surfaces it (coverage work).",
        "",
    ]
    return "\n".join(lines)


def post_comment(card: str, body: str, actor: str) -> bool:
    cli = REPO / "scripts/board/board-cli.py"
    proc = subprocess.run(
        [sys.executable, str(cli), "comment", card, body, "--from", actor],
        capture_output=True, text=True, timeout=120)
    return proc.returncode == 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ablation", type=Path, default=DEFAULT_ABLATION)
    ap.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    ap.add_argument("--repo", type=Path, default=REPO)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--actor", default="recall-miss-miner")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        case = {"id": "x", "no_answer": False, "question": "q?",
                "expect_ref": "docs/nope.yml",
                "arms": {a: {"hit": False, "rank": None} for a in ARMS}}
        assert classify(case, args.repo) == "stale-case"
        case["expect_ref"] = "docs/ssot/chaba/recall-golden.yml"
        case["arms"]["L2"]["rank"] = 10
        assert classify(case, args.repo) == "ranking-gap"
        case["arms"]["L2"]["rank"] = 5000
        assert classify(case, args.repo) == "corpus-gap"
        print("self-test ok")
        return 0

    if not args.ablation.exists():
        print(f"miss-miner: no ablation artifact at {args.ablation} — skip",
              file=sys.stderr)
        return 0
    abl = json.loads(args.ablation.read_text())
    cases = abl.get("cases") or []
    today = dt.date.today().isoformat()

    missed = sorted(c["id"] for c in cases
                    if not c.get("no_answer") and not _union_hit(c))
    state_dir = args.state_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    hist_path = state_dir / "miss-history.jsonl"
    state_path = state_dir / "miss-state.json"
    report_path = state_dir / f"miss-report-{today}.md"

    history = _load_jsonl(hist_path)
    if history and history[-1].get("date") == today:
        history = history[:-1]  # idempotent re-run same day
    history.append({"date": today, "missed": missed})
    hist_path.write_text("\n".join(json.dumps(r) for r in history) + "\n")

    persist = persistent_misses(history, cases, args.repo)
    report = render_report(persist, today)
    report_path.write_text(report)

    sig = signature(persist)
    prev = {}
    if state_path.exists():
        try:
            prev = json.loads(state_path.read_text())
        except json.JSONDecodeError:
            pass
    changed = prev.get("signature") != sig
    state_path.write_text(json.dumps({
        "signature": sig, "as_of": today,
        "persistent": sorted(persist),
    }, indent=2) + "\n")

    print(f"miss-miner: {len(missed)} missed this run, "
          f"{len(persist)} persistent -> {report_path}")

    if changed and persist and not args.dry_run:
        by_cls: dict[str, list[str]] = {}
        for mid, m in persist.items():
            by_cls.setdefault(m["cls"], []).append(mid)
        body = (f"Recall golden-set persistent misses changed "
                f"({today}, sig {sig}):\n")
        for cls in ("stale-case", "ranking-gap", "corpus-gap"):
            ids = by_cls.get(cls)
            if ids:
                body += f"- {cls} ({len(ids)}): {', '.join(sorted(ids))}\n"
        body += ("Full report: "
                 f"~/.local/share/chaba/recall/miss-report-{today}.md on "
                 "tony-dell. Action: stale-case -> fix golden case; "
                 "ranking-gap -> tune L2; corpus-gap -> coverage work.")
        ok = post_comment(WATCH_CARD, body, args.actor)
        print(f"miss-miner: board comment {'posted' if ok else 'FAILED'} "
              f"on {WATCH_CARD}")
    elif not changed:
        print("miss-miner: signature unchanged — no board comment")
    return 0


if __name__ == "__main__":
    sys.exit(main())
