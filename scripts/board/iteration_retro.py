#!/usr/bin/env python3
"""iteration_retro.py — Phase-4 plan-vs-actual metrics over the
dispatch-iteration ledger (OPS-3866).

Reads iterations.jsonl (one record per shadow/dry-run tick) and reports
what the loop proposed vs what the board actually did:

  - verdict histogram + per-tick plan size
  - would-queue adoption: proposed card later appears queued/claimed
  - queued->claimed latency per executor (cross-tick join on kind)
  - executor changes on queued items (reroute evidence)
  - hold-reason histogram (which gate binds most)
  - verdict churn per item + carried-streak distribution
  - source-health failure counts
  - per-sub-line (between-iteration) run stats: proposals, due ticks,
    last observed producer run (emit_run last_run/rc/hosts) — reads
    decision.summary.subline_runs (iteration-sublime-scheduler) plus
    kind=subline plan items for older ledger rows

Read-only: never touches the board. Usage:

  iteration_retro.py [--ledger PATH] [--json] [--since ISO]

Default ledger: ~/.local/state/dispatch-iteration/iterations.jsonl
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_LEDGER = (Path.home() / ".local" / "state"
                  / "dispatch-iteration" / "iterations.jsonl")


def _parse_at(s: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    if not a or not b:
        return None
    return round((b - a).total_seconds() / 60.0, 1)


def load_ledger(path: Path, since: str | None = None) -> list[dict]:
    cutoff = _parse_at(since) if since else None
    recs = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if cutoff:
                at = _parse_at(r.get("at"))
                if at and at < cutoff:
                    continue
            recs.append(r)
    recs.sort(key=lambda r: r.get("at") or "")
    return recs


def _subline_entry(sublines: dict, key: str, seed: dict) -> dict:
    rec = sublines.get(key)
    if rec is not None:
        return rec
    jobs = seed.get("jobs")
    rec = {"key": key, "id": seed.get("id"), "line": seed.get("line"),
           "phase": seed.get("phase"), "cadence": seed.get("cadence"),
           "jobs": ([str(j) for j in jobs] if isinstance(jobs, list)
                    else ([str(jobs)] if jobs else [])),
           "ticks_seen": 0, "due_ticks": 0, "proposals": 0,
           "first_due_at": None, "last_due_at": None,
           "last_run": None, "last_rc": None, "run_hosts": [],
           "basis": None, "last_proposed": None}
    sublines[key] = rec
    return rec


def _merge_subline_fields(rec: dict, src: dict) -> None:
    for f in ("last_run", "last_rc", "basis", "last_proposed"):
        if src.get(f) is not None:
            rec[f] = src[f]
    if src.get("run_hosts"):
        rec["run_hosts"] = src["run_hosts"]


def analyze(recs: list[dict]) -> dict:
    ticks = len(recs)
    verdict_hist = Counter()
    hold_reasons = Counter()
    plan_sizes = []
    src_fail = Counter()
    actuation = []
    sublines: dict[str, dict] = {}

    # per-id timelines: id -> [(at, kind, verdict, executor, line)]
    timelines: dict[str, list] = defaultdict(list)
    for r in recs:
        at = r.get("at")
        dec = r.get("decision") or {}
        plan = dec.get("plan") or []
        plan_sizes.append(len(plan))
        for p in plan:
            v = p.get("verdict") or "?"
            verdict_hist[v] += 1
            timelines[p.get("id") or ""].append(
                (at, p.get("kind"), v, p.get("executor"),
                 p.get("line"), p.get("reroute_to")))
            if p.get("kind") == "subline":
                sl = p.get("subline") or {}
                key = sl.get("key") or p.get("id") or ""
                if key:
                    rec = _subline_entry(sublines, key, sl)
                    rec["proposals"] += 1
                    _merge_subline_fields(rec, sl)
            if v == "would-hold":
                reason = str(p.get("reason") or "")
                hold_reasons[reason.split(":")[0].split(" (")[0]] += 1
        # per-tick sub-line status block — every declared
        # between-iteration sub-line, due or not (last_run evidence).
        for s in ((dec.get("summary") or {}).get("subline_runs")
                  or []):
            if not isinstance(s, dict):
                continue
            key = s.get("key") or ""
            if not key:
                continue
            rec = _subline_entry(sublines, key, s)
            rec["ticks_seen"] += 1
            if s.get("due"):
                rec["due_ticks"] += 1
                rec["first_due_at"] = rec["first_due_at"] or at
                rec["last_due_at"] = at
            _merge_subline_fields(rec, s)
        for name, h in (r.get("sources") or {}).items():
            if isinstance(h, dict) and h.get("ok") is False:
                src_fail[name] += 1
        act = r.get("actuation") or {}
        for res in act.get("results") or []:
            actuation.append({"at": at, **res})

    # would-queue adoption: first would-queue tick -> first later tick
    # where the id is queued/claimed/doing.
    wq_adopted = wq_ignored = 0
    wq_ids = set()
    for tid, tl in timelines.items():
        if not tid:
            continue
        first_wq = next((i for i, e in enumerate(tl)
                         if e[2] == "would-queue"), None)
        if first_wq is None:
            continue
        wq_ids.add(tid)
        later = tl[first_wq + 1:]
        if any(e[1] in ("queued", "claimed") for e in later):
            wq_adopted += 1
        else:
            wq_ignored += 1

    # queued->claimed latency + executor-at-claim, per executor.
    lat = defaultdict(list)
    exec_changes = []
    churn = Counter()
    for tid, tl in timelines.items():
        if not tid:
            continue
        prev_v = None
        for e in tl:
            _, kind, verdict, ex, line, reroute = e
            if prev_v is not None and prev_v != verdict:
                churn[tid] += 1
            prev_v = verdict
        # latency: first queued -> first claimed after it
        q_at = next((e[0] for e in tl if e[1] == "queued"), None)
        c_at = next((e[0] for e in tl
                     if e[1] == "claimed" and e[0] and q_at
                     and e[0] > q_at), None)
        if q_at and c_at:
            ex = next((e[3] for e in tl if e[1] == "claimed"
                       and e[0] == c_at), "?")
            m = _minutes(_parse_at(q_at), _parse_at(c_at))
            if m is not None:
                lat[str(ex)].append(m)
        # executor drift on queued items (reroute evidence)
        exs = [e[3] for e in tl if e[1] == "queued" and e[3]]
        if len(set(exs)) > 1:
            exec_changes.append({"id": tid, "executors": sorted(set(exs))})

    # carried streaks: max carried value seen per verdict
    carried_max = Counter()
    for r in recs:
        for p in (r.get("decision") or {}).get("plan") or []:
            c = p.get("carried") or 0
            if c:
                carried_max[p.get("verdict")] = max(
                    carried_max[p.get("verdict")], c)

    return {
        "ticks": ticks,
        "first": recs[0].get("at") if recs else None,
        "last": recs[-1].get("at") if recs else None,
        "avg_plan_size": round(sum(plan_sizes) / ticks, 1) if ticks else 0,
        "verdict_hist": dict(verdict_hist.most_common()),
        "hold_top": dict(hold_reasons.most_common(10)),
        "would_queue": {"proposed_ids": len(wq_ids),
                        "adopted": wq_adopted, "ignored": wq_ignored},
        "claim_latency_min": {
            ex: {"n": len(v),
                 "median": sorted(v)[len(v) // 2] if v else None,
                 "max": max(v) if v else None}
            for ex, v in sorted(lat.items())},
        "executor_changes_queued": exec_changes[:20],
        "churniest_items": churn.most_common(10),
        "carried_max": dict(carried_max),
        "source_failures": dict(src_fail),
        "sublines": {k: v for k, v in sorted(sublines.items())},
        "actuation_events": len(actuation),
        "actuation_sample": actuation[-5:],
    }


def render(rep: dict) -> str:
    out = ["# dispatch-iteration retro",
           f"ticks: {rep['ticks']}  {rep['first']} -> {rep['last']}",
           f"avg plan size: {rep['avg_plan_size']}", ""]
    out.append("## verdicts (item-ticks)")
    for v, n in rep["verdict_hist"].items():
        out.append(f"- {v}: {n}")
    out.append("\n## would-queue adoption")
    wq = rep["would_queue"]
    out.append(f"- proposed ids: {wq['proposed_ids']}  "
               f"adopted: {wq['adopted']}  ignored: {wq['ignored']}")
    out.append("\n## hold reasons (top)")
    for r, n in rep["hold_top"].items():
        out.append(f"- {r}: {n}")
    out.append("\n## claim latency queued->claimed (min)")
    for ex, s in rep["claim_latency_min"].items():
        out.append(f"- {ex}: n={s['n']} median={s['median']} "
                   f"max={s['max']}")
    if rep["executor_changes_queued"]:
        out.append("\n## queued-item executor changes")
        for e in rep["executor_changes_queued"]:
            out.append(f"- {e['id']}: {e['executors']}")
    out.append("\n## churniest items (verdict flips)")
    for tid, n in rep["churniest_items"]:
        out.append(f"- {tid}: {n}")
    out.append("\n## carried streak max by verdict")
    for v, n in rep["carried_max"].items():
        out.append(f"- {v}: {n}")
    if rep.get("sublines"):
        out.append("\n## sub-lines (between-iteration)")
        for key, s in rep["sublines"].items():
            bits = [f"proposals={s['proposals']}",
                    f"due_ticks={s['due_ticks']}/"
                    f"{s['ticks_seen'] or '?'}"]
            if s.get("last_run"):
                bits.append(f"last_run={str(s['last_run'])[:19]}")
                if s.get("last_rc") is not None:
                    bits.append(f"rc={s['last_rc']}")
                if s.get("run_hosts"):
                    bits.append(f"hosts={len(s['run_hosts'])}")
            elif s.get("basis") == "emit_run":
                bits.append("last_run=never")
            if s.get("basis"):
                bits.append(f"basis={s['basis']}")
            jobs = ",".join(s.get("jobs") or [])
            out.append(f"- {key} ({s.get('cadence') or '?'}"
                       + (f", jobs={jobs}" if jobs else "")
                       + "): " + " ".join(bits))
    if rep["source_failures"]:
        out.append("\n## source health failures")
        for s, n in rep["source_failures"].items():
            out.append(f"- {s}: {n}")
    out.append(f"\nactuation events: {rep['actuation_events']}")
    for a in rep["actuation_sample"]:
        out.append(f"- {json.dumps(a)[:200]}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", default=str(DEFAULT_LEDGER), type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--since", default=None,
                    help="ISO timestamp; only ticks at/after it")
    args = ap.parse_args()
    if not args.ledger.exists():
        print(f"no ledger at {args.ledger}", file=sys.stderr)
        return 1
    recs = load_ledger(args.ledger, args.since)
    if not recs:
        print("ledger empty for window", file=sys.stderr)
        return 1
    rep = analyze(recs)
    print(json.dumps(rep, indent=2) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
