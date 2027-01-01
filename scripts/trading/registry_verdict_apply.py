#!/usr/bin/env python3
"""registry_verdict_apply.py — bridge ad-hoc eval verdicts into the registry.

Card ``trading-god-eval-loop-efficiency`` follow-up / OPS-3954 loop-closure.
``trl_stage.py registry-apply`` consumes stage-6 VERDICT *artifacts*; eval
dispatches and ``god-wave.py`` emit scorecard/tournament JSONs
(``trading-strategy-scorecard/v1``, ``god-wave/v1``,
``wave2-tournament/v1`` candidates) whose per-strategy ``verdict`` fields
never reached ``strategy-registry.json``. This script is the missing
verdict-apply path for those documents.

Usage:
  python3 scripts/trading/registry_verdict_apply.py \
      docs/reports/trading-strategy-eval/god-wave-2026-01-01.json \
      docs/reports/set-pead-study-2026-12-18.json        # dry-run (default)
  ... --write                                             # mutate registry
  ... --scan docs/reports/trading-strategy-eval          # whole dir

Verdict -> status map (program contract — reject/incubate/paper only,
never promote-on-insample):
  reject    -> reject
  incubate  -> incubate-paper
  paper     -> incubate-paper   (forward-paper continuation)
  dead      -> dead
  retire    -> retire

Transition guards (same spirit as trl_stage.apply_verdict):
  * live/pilot/adopt entries are NEVER touched (LIVE exit needs a fresh
    VERDICT on the incumbent).
  * terminal -> non-terminal requires --allow-resurrect.
  * incubate-paper -> reject requires --allow-demote (demotion is a
    real verdict event; make it explicit).
  * candidate -> reject/incubate-paper applies cleanly.
  * Entries already at the target status are a no-op (idempotent).

Single-writer rule: run --write ONLY on the served checkout
(~/CascadeProjects/chaba-tony-dell on idc03) or inside a dispatch
worktree whose merge goes through the normal sweep — never from a
random host checkout. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "experiments" / "trading-strategy-eval" / \
    "strategy-registry.json"

VERDICT_TO_STATUS = {
    "reject": "reject",
    "incubate": "incubate-paper",
    "paper": "incubate-paper",
    "dead": "dead",
    "retire": "retire",
}
LIVE_STATUSES = {"live", "pilot", "adopt"}
TERMINAL_STATUSES = {"dead", "retire", "reject"}
SCORECARD_SCHEMA = "trading-strategy-scorecard/v1"


def _iter_verdicts(doc: dict, source: str):
    """Yield (strategy_id, verdict, evidence_hint) from supported docs."""
    # scorecard-schema/v1: {"strategies": [{id, verdict, ...}]}
    for s in doc.get("strategies") or []:
        if isinstance(s, dict) and s.get("id") and s.get("verdict"):
            yield (str(s["id"]), str(s["verdict"]).lower(),
                   s.get("definition_hash"))
    # wave2-tournament/god-wave: {"candidates": [{id, verdict?}],
    #   "verdicts": {id: verdict}} — candidates may nest scorecard JSONs.
    verdicts = doc.get("verdicts") or {}
    if isinstance(verdicts, dict):
        for cid, v in verdicts.items():
            if isinstance(v, str):
                # candidate id may differ from strategy_id; prefer the
                # candidate's strategy_id when present
                sid = cid
                for c in doc.get("candidates") or []:
                    if isinstance(c, dict) and c.get("id") == cid:
                        sid = str(c.get("strategy_id") or cid)
                        break
                yield (sid, v.lower(), None)
    # god-wave candidates carry artifact scorecards; also scan nested
    # artifact jsons already loaded? keep it shallow — artifacts are
    # separate files passed via --scan.


def plan_transitions(paths: list[Path], registry: dict,
                     allow_resurrect: bool, allow_demote: bool) -> dict:
    idx = {s.get("id"): s for s in registry.get("strategies", [])
           if isinstance(s, dict)}
    plan = {"apply": [], "skip": [], "refuse": [], "warnings": []}
    seen = set()
    for path in paths:
        try:
            doc = json.loads(path.read_text())
        except Exception as e:
            plan["refuse"].append({"source": str(path),
                                   "reason": f"unreadable: {e}"})
            continue
        schema = doc.get("schema_version")
        if schema not in (SCORECARD_SCHEMA, "wave2-tournament/v1",
                          "god-wave/v1"):
            plan["warnings"].append(
                f"{path.name}: schema {schema!r} not a known verdict doc — "
                "scanned anyway")
        for sid, verdict, dh in _iter_verdicts(doc, str(path)):
            key = (sid, verdict, str(path))
            if key in seen:
                continue
            seen.add(key)
            target = VERDICT_TO_STATUS.get(verdict)
            if target is None:
                plan["skip"].append({"strategy": sid, "verdict": verdict,
                                     "source": path.name,
                                     "reason": "verdict not in contract map"})
                continue
            entry = idx.get(sid)
            if entry is None:
                plan["refuse"].append({"strategy": sid, "verdict": verdict,
                                       "source": path.name,
                                       "reason": "not in registry"})
                continue
            cur = str(entry.get("status") or "")
            if cur in LIVE_STATUSES:
                plan["refuse"].append({"strategy": sid, "verdict": verdict,
                                       "source": path.name,
                                       "reason": f"{cur} — LIVE exit "
                                                 "needs fresh VERDICT"})
                continue
            if cur == target:
                plan["skip"].append({"strategy": sid, "verdict": verdict,
                                     "source": path.name,
                                     "reason": f"already {cur}"})
                continue
            if cur in TERMINAL_STATUSES:
                if target not in TERMINAL_STATUSES \
                        and not allow_resurrect:
                    plan["refuse"].append({"strategy": sid, "verdict": verdict,
                                           "source": path.name,
                                           "reason": f"{cur} -> {target} "
                                                     "needs --allow-resurrect"})
                    continue
                if target in TERMINAL_STATUSES and target != cur:
                    # dead/reject/retire are distinct graveyard labels —
                    # never silently re-label a terminal entry.
                    plan["skip"].append({"strategy": sid, "verdict": verdict,
                                         "source": path.name,
                                         "reason": f"{cur} -> {target} "
                                                   "terminal re-label refused"})
                    continue
            if cur == "incubate-paper" and target == "reject" \
                    and not allow_demote:
                plan["refuse"].append({"strategy": sid, "verdict": verdict,
                                       "source": path.name,
                                       "reason": "incubate-paper -> reject "
                                                 "needs --allow-demote"})
                continue
            if not dh and schema == SCORECARD_SCHEMA:
                plan["warnings"].append(
                    f"{sid}: scorecard missing definition_hash — "
                    "frozen-rules evidence weak")
            plan["apply"].append({
                "strategy": sid, "verdict": verdict,
                "from": cur, "to": target,
                "source": str(path),
                "definition_hash": dh,
            })
    return plan


def apply_plan(plan: dict, registry: dict, write: bool) -> list[str]:
    changes = []
    idx = {s.get("id"): s for s in registry.get("strategies", [])
           if isinstance(s, dict)}
    today = date.today().isoformat()
    for item in plan["apply"]:
        sid, target = item["strategy"], item["to"]
        entry = idx[sid]
        old = entry.get("status")
        dec = dict(entry.get("decision") or {})
        dec.update({"date": today, "outcome": f"verdict-{item['verdict']}",
                    "evidence": item["source"],
                    "verdict": item["verdict"]})
        if write:
            entry["status"] = target
            entry["decision"] = dec
        changes.append(f"{sid}: {old!r} -> {target!r} "
                       f"(verdict={item['verdict']}, {item['source']})")
    return changes


def _expand(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        if p.is_dir():
            out.extend(sorted(p.rglob("*.json")))
        else:
            out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sources", nargs="+", type=Path,
                    help="scorecard/tournament JSON files or dirs")
    ap.add_argument("--registry", default=str(REGISTRY), type=Path)
    ap.add_argument("--write", action="store_true",
                    help="mutate strategy-registry.json (dry-run default)")
    ap.add_argument("--allow-resurrect", action="store_true")
    ap.add_argument("--allow-demote", action="store_true")
    args = ap.parse_args()

    registry = json.loads(args.registry.read_text())
    paths = _expand([p if p.is_absolute() else REPO / p
                     for p in args.sources])
    plan = plan_transitions(paths, registry, args.allow_resurrect,
                            args.allow_demote)
    changes = apply_plan(plan, registry, args.write)

    for w in plan["warnings"]:
        print(f"warn: {w}", file=sys.stderr)
    for r in plan["refuse"]:
        print(f"refuse: {r}", file=sys.stderr)
    mode = "WRITE" if args.write else "dry-run"
    print(f"registry-verdict-apply ({mode}): {len(changes)} transition(s), "
          f"{len(plan['skip'])} skip, {len(plan['refuse'])} refuse")
    for c in changes:
        print(f"  {c}")
    if args.write and changes:
        registry["updated"] = date.today().isoformat()
        args.registry.write_text(json.dumps(registry, indent=1) + "\n")
        print(f"wrote {args.registry}")
    return 0 if not plan["refuse"] else 2


if __name__ == "__main__":
    sys.exit(main())
