#!/usr/bin/env python3
"""recall_event.py -- append-only recall telemetry for Chaba layered memory.

The read path (L0-L3) has no usage signal today: we know what render-memory
wrote, but not what a session actually used. This module records three
event kinds in one JSONL ledger (default ~/.local/share/chaba/recall/
recall-events.jsonl, override CHABA_RECALL_OUT):

  inject  render-memory wrote a profile context: per-section chars, total,
          dropped sections, over-hard flag. Emitted by render-memory.py.
  query   a recall lookup happened: query text (hashed + kept), arm
          (L0|L1|L2|L3|distilled), refs returned, latency_ms.
  cite    a session used a ref: which section/arm surfaced it, whether it
          answered the question, and the session id.

The ledger is runtime spool, NOT a canonical sink (same posture as the
capture events.jsonl). Rollup turns it into the metrics that feed
docs/ssot/ssot.repeat-asks.yml and the memory-recall-benchmark card.

Usage:
  recall_event.py inject --profile devin --chars 9800 --sections '{"agent": 1200}'
  recall_event.py query --arm L0+L1 --query "where is the deploy lock" \
      --ref docs/ssot/infrastructure/ssot.devin-claims.yml --latency-ms 42
  recall_event.py cite --ref docs/ssot/... --section project --session ses_x --answered
  recall_event.py metrics [--days 30] [--out PATH]
  recall_event.py self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path

OUT = Path(os.environ.get("CHABA_RECALL_OUT")
           or Path.home() / ".local/share/chaba/recall")
LEDGER = "recall-events.jsonl"
KINDS = ("inject", "query", "cite")


def ledger_path() -> Path:
    return OUT / LEDGER


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _event_id(ts: str, kind: str, payload: dict) -> str:
    h = hashlib.sha256(
        (ts + kind + json.dumps(payload, sort_keys=True)).encode()).hexdigest()
    return f"recall-{h[:12]}"


def emit(kind: str, **fields) -> dict:
    """Append one event, return it. Never raises on a write failure --
    telemetry must not break the caller (render-memory, sessions)."""
    if kind not in KINDS:
        raise ValueError(f"unknown recall event kind: {kind}")
    ev = {"kind": kind, "ts": _now(), **fields}
    ev["event_id"] = _event_id(ev["ts"], kind, fields)
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        with open(ledger_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError as e:
        print(f"warn: recall ledger write failed: {e}", file=sys.stderr)
    return ev


def load_events(days: int | None = None) -> list[dict]:
    cutoff = None
    if days:
        cutoff = dt.datetime.now().astimezone() - dt.timedelta(days=days)
    out = []
    try:
        with open(ledger_path(), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if cutoff:
                    try:
                        if dt.datetime.fromisoformat(ev["ts"]) < cutoff:
                            continue
                    except (KeyError, ValueError):
                        pass
                out.append(ev)
    except OSError:
        return []
    return out


def rollup(events: list[dict]) -> dict:
    """Aggregate the ledger into the metrics the benchmark reads:
    injection frequency/size by section, citation rate per section,
    arm hit counts, top cited refs, answered rate."""
    injects = [e for e in events if e["kind"] == "inject"]
    cites = [e for e in events if e["kind"] == "cite"]
    queries = [e for e in events if e["kind"] == "query"]
    sections: dict[str, dict] = {}
    for e in injects:
        for name, chars in (e.get("sections") or {}).items():
            s = sections.setdefault(name, {"injected": 0, "chars": 0, "cited": 0})
            s["injected"] += 1
            s["chars"] += int(chars or 0)
    for e in cites:
        name = e.get("section") or "unknown"
        s = sections.setdefault(name, {"injected": 0, "chars": 0, "cited": 0})
        s["cited"] += 1
    for s in sections.values():
        s["citation_rate"] = round(s["cited"] / s["injected"], 3) if s["injected"] else None
    arms: dict[str, int] = {}
    for e in queries:
        arms[e.get("arm") or "?"] = arms.get(e.get("arm") or "?", 0) + 1
    refs: dict[str, int] = {}
    for e in cites:
        ref = e.get("ref")
        if ref:
            refs[ref] = refs.get(ref, 0) + 1
    answered = sum(1 for e in cites if e.get("answered"))
    return {
        "generated": _now(),
        "events": len(events),
        "injects": len(injects),
        "queries": len(queries),
        "cites": len(cites),
        "answered_rate": round(answered / len(cites), 3) if cites else None,
        "arms": arms,
        "sections": sections,
        "top_refs": sorted(refs.items(), key=lambda kv: -kv[1])[:15],
        "avg_inject_chars": round(
            sum(int(e.get("chars") or 0) for e in injects) / len(injects))
        if injects else None,
    }


def render_markdown(m: dict) -> str:
    lines = [
        "# Recall telemetry",
        "",
        f"- as_of: {m['generated']}",
        f"- events: {m['events']} (inject {m['injects']}, query {m['queries']}, cite {m['cites']})",
        f"- answered rate: {m['answered_rate']}",
        f"- avg injected L0 chars: {m['avg_inject_chars']}",
        f"- arms: {m['arms']}",
        "",
        "| section | injected | chars | cited | citation rate |",
        "|---|---|---|---|---|",
    ]
    for name, s in sorted(m["sections"].items()):
        lines.append(
            f"| {name} | {s['injected']} | {s['chars']} | {s['cited']} | {s['citation_rate']} |")
    if m["top_refs"]:
        lines += ["", "Top cited refs:"]
        lines += [f"- {ref} x{n}" for ref, n in m["top_refs"]]
    return "\n".join(lines) + "\n"


def _self_test() -> int:
    import tempfile
    global OUT
    with tempfile.TemporaryDirectory() as td:
        OUT = Path(td)
        emit("inject", profile="devin", chars=100,
             sections={"agent": 40, "project": 60})
        emit("inject", profile="devin", chars=80, sections={"agent": 80})
        emit("query", arm="L0+L1", query="where is the deploy lock",
             ref="docs/ssot/x.yml", latency_ms=12)
        emit("cite", ref="docs/ssot/x.yml", section="agent", answered=True)
        m = rollup(load_events())
        assert m["injects"] == 2 and m["queries"] == 1 and m["cites"] == 1, m
        assert m["sections"]["agent"]["injected"] == 2, m["sections"]
        assert m["sections"]["agent"]["cited"] == 1, m["sections"]
        assert m["answered_rate"] == 1.0, m
        assert m["top_refs"][0] == ("docs/ssot/x.yml", 1), m["top_refs"]
        md = render_markdown(m)
        assert "| agent | 2 | 120 | 1 | 0.5 |" in md, md
    print("self-test ok")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inject", help="record a rendered context injection")
    p.add_argument("--profile", required=True)
    p.add_argument("--chars", type=int, default=0)
    p.add_argument("--sections", default="{}", help="JSON {section: chars}")
    p.add_argument("--dropped", default="", help="comma-separated dropped sections")
    p.add_argument("--over-hard", action="store_true")

    p = sub.add_parser("query", help="record a recall lookup")
    p.add_argument("--arm", required=True, help="L0|L1|L2|L3|distilled or a combination")
    p.add_argument("--query", required=True)
    p.add_argument("--ref", action="append", default=[])
    p.add_argument("--latency-ms", type=int, default=None)
    p.add_argument("--session", default=None)

    p = sub.add_parser("cite", help="record that a session used a ref")
    p.add_argument("--ref", required=True)
    p.add_argument("--section", default=None)
    p.add_argument("--arm", default="L0")
    p.add_argument("--session", default=None)
    p.add_argument("--answered", action="store_true")

    p = sub.add_parser("metrics", help="roll the ledger up")
    p.add_argument("--days", type=int, default=None)
    p.add_argument("--out", default=None, help="write markdown here too")
    p.add_argument("--json", action="store_true")

    sub.add_parser("self-test")

    a = ap.parse_args()
    if a.cmd == "self-test":
        return _self_test()
    if a.cmd == "inject":
        try:
            sections = json.loads(a.sections)
        except json.JSONDecodeError:
            print("error: --sections must be JSON", file=sys.stderr)
            return 2
        emit("inject", profile=a.profile, chars=a.chars, sections=sections,
             dropped=[x for x in a.dropped.split(",") if x],
             over_hard=bool(a.over_hard))
        return 0
    if a.cmd == "query":
        emit("query", arm=a.arm, query=a.query, query_hash=hashlib.sha256(
            a.query.lower().encode()).hexdigest()[:12], refs=a.ref,
            latency_ms=a.latency_ms, session=a.session)
        return 0
    if a.cmd == "cite":
        emit("cite", ref=a.ref, section=a.section, arm=a.arm,
             session=a.session, answered=bool(a.answered))
        return 0
    m = rollup(load_events(a.days))
    md = render_markdown(m)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(md, encoding="utf-8")
    print(json.dumps(m, indent=2) if a.json else md, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
