#!/usr/bin/env python3
"""devin-session-audit-coverage.py — coverage triple for the devin-session-audit skill (AUD-2023).

The audit skill (.devin/skills/devin-session-audit) is agent-driven: it reads
every cli summary newer than ~/.local/share/devin/session-audit-marker,
verifies claimed artifacts landed, and files misses. SKILL.md step 8 requires
the audit to emit a coverage triple so capture discipline is measurable:

  sessions_in_window               summaries with mtime > marker
  sessions_audited                 of those, how many the auditor read
  sessions_with_capture_evidence   summaries showing a durable sink
                                   (lesson|card|ssot|focus-inbox|commit)

This script is the cheap mechanical half of that step — all inputs already
live in the summaries dir + marker file:

  * window resolution mirrors the skill (marker ISO/epoch, absent = 24h)
  * capture evidence is a grep heuristic over each summary
  * --record appends one row to the coverage ledger
    (~/.local/share/devin/session-audit-coverage.jsonl), which is the
    capture-metrics input: scripts/chaba/capture-metrics.py surfaces the
    latest row + trend as the "Devin session-audit coverage" signal.

Usage:
  devin-session-audit-coverage.py                    # compute + print JSON
  devin-session-audit-coverage.py --since "2026-12-01"
  devin-session-audit-coverage.py --record --audited 14
      # after a real audit; without --audited the row records null
  devin-session-audit-coverage.py --selftest

Env:
  DEVIN_SUMMARIES_DIR   summaries dir (default ~/.local/share/devin/cli/summaries)
  DEVIN_AUDIT_MARKER    marker path (default ~/.local/share/devin/session-audit-marker)
  COVERAGE_LEDGER       ledger path (default ~/.local/share/devin/session-audit-coverage.jsonl)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
SUMMARIES_DIR = Path(os.environ.get(
    "DEVIN_SUMMARIES_DIR",
    str(HOME / ".local/share/devin/cli/summaries")))
MARKER = Path(os.environ.get(
    "DEVIN_AUDIT_MARKER",
    str(HOME / ".local/share/devin/session-audit-marker")))
LEDGER = Path(os.environ.get(
    "COVERAGE_LEDGER",
    str(HOME / ".local/share/devin/session-audit-coverage.jsonl")))

# Cheap durable-sink heuristic from SKILL.md step 8. Word-boundary-ish on the
# repo/board nouns; deliberately broad — a false positive only flatters the
# ratio, a false negative would hide a real capture.
RE_CAPTURE = re.compile(
    r"lesson|kanban|\bcard\b|ssot|focus-inbox|commit|dispatch-outcome|"
    r"lessons?:|report-|cms[- ]page",
    re.I)


def marker_epoch() -> tuple[float, str]:
    """(epoch, source) — mirrors the skill: marker file else last 24h."""
    try:
        txt = MARKER.read_text().strip()
    except FileNotFoundError:
        return (datetime.now(timezone.utc).timestamp() - 86400,
                "default-24h")
    except OSError as exc:
        print(f"warn: marker unreadable ({exc}) — defaulting to 24h",
              file=sys.stderr)
        return (datetime.now(timezone.utc).timestamp() - 86400,
                "default-24h")
    try:
        return float(txt), "marker-epoch"
    except ValueError:
        try:
            return (datetime.fromisoformat(
                txt.replace("Z", "+00:00")).timestamp(), "marker-iso")
        except ValueError:
            print(f"warn: marker unparsable ({txt!r}) — defaulting to 24h",
                  file=sys.stderr)
            return (datetime.now(timezone.utc).timestamp() - 86400,
                    "default-24h")


def parse_since(text: str) -> float:
    """Accept ISO date/datetime or epoch seconds."""
    try:
        return float(text)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).replace(
                tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    raise SystemExit(f"--since: cannot parse {text!r} "
                     "(want ISO date/datetime or epoch)")


def window_sessions(since_epoch: float) -> list[dict]:
    """Summaries with mtime > window start, each with capture-evidence flag."""
    if not SUMMARIES_DIR.is_dir():
        return []
    out = []
    for p in SUMMARIES_DIR.glob("history_*.md"):
        try:
            mt = p.stat().st_mtime
        except OSError:
            continue
        if mt <= since_epoch:
            continue
        try:
            # Window is small (one audit interval); read whole summaries —
            # ~300KB each, still trivial, and evidence can sit mid-file.
            evidence = bool(RE_CAPTURE.search(
                p.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            evidence = False
        out.append({
            "file": p.name,
            "mtime": datetime.fromtimestamp(mt, timezone.utc)
                     .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "capture_evidence": evidence,
        })
    out.sort(key=lambda r: r["mtime"])
    return out


def compute(since_epoch: float) -> dict:
    sessions = window_sessions(since_epoch)
    return {
        "window_start_epoch": since_epoch,
        "sessions_in_window": len(sessions),
        "sessions_audited": None,   # filled by --audited / --record
        "sessions_with_capture_evidence": sum(
            1 for s in sessions if s["capture_evidence"]),
        "sessions": sessions,
    }


def record(result: dict, audited: int | None) -> Path:
    row = {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_start": datetime.fromtimestamp(
            result["window_start_epoch"], timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sessions_in_window": result["sessions_in_window"],
        "sessions_audited": audited,
        "sessions_with_capture_evidence":
            result["sessions_with_capture_evidence"],
        "evidence_ratio": (
            round(result["sessions_with_capture_evidence"]
                  / audited, 3) if audited else None),
        "host": os.uname().nodename.split(".")[0],
    }
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return LEDGER


def self_test() -> int:
    import tempfile
    global SUMMARIES_DIR, MARKER, LEDGER
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        SUMMARIES_DIR = tmp / "summaries"
        MARKER = tmp / "marker"
        LEDGER = tmp / "coverage.jsonl"
        SUMMARIES_DIR.mkdir()
        now = datetime.now(timezone.utc).timestamp()
        old = now - 3 * 86400
        # in-window, with evidence
        (SUMMARIES_DIR / "history_aaa.md").write_text(
            "summary ... committed fix, see card X-1 ... lessons: []")
        os.utime(SUMMARIES_DIR / "history_aaa.md", (now, now))
        # in-window, no evidence
        (SUMMARIES_DIR / "history_bbb.md").write_text("nothing durable")
        os.utime(SUMMARIES_DIR / "history_bbb.md", (now - 60, now - 60))
        # out of window
        (SUMMARIES_DIR / "history_ccc.md").write_text("old card ref")
        os.utime(SUMMARIES_DIR / "history_ccc.md", (old, old))
        # non-history file ignored
        (SUMMARIES_DIR / "notes.md").write_text("card")
        os.utime(SUMMARIES_DIR / "notes.md", (now, now))
        MARKER.write_text(datetime.fromtimestamp(
            now - 86400, timezone.utc).isoformat())

        ep, src = marker_epoch()
        assert src == "marker-iso" and ep > old
        res = compute(ep)
        assert res["sessions_in_window"] == 2, res
        assert res["sessions_with_capture_evidence"] == 1, res
        assert res["sessions_audited"] is None

        ledger = record(res, audited=2)
        rows = [json.loads(l) for l in ledger.read_text().splitlines()]
        assert len(rows) == 1 and rows[0]["sessions_audited"] == 2
        assert rows[0]["evidence_ratio"] == 0.5, rows[0]

        # absent marker -> 24h default; all three files older than 24h? no:
        # aaa/bbb are ~now so still in window under default too.
        MARKER.unlink()
        ep2, src2 = marker_epoch()
        assert src2 == "default-24h"
        res2 = compute(ep2)
        assert res2["sessions_in_window"] == 2, res2
    print("selftest ok")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", help="window start override (ISO or epoch)")
    ap.add_argument("--audited", type=int,
                    help="sessions actually read/verified (default: in_window)")
    ap.add_argument("--record", action="store_true",
                    help="append the triple to the coverage ledger")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return self_test()

    if args.since:
        since, src = parse_since(args.since), "--since"
    else:
        since, src = marker_epoch()

    res = compute(since)
    if args.audited is not None:
        audited = args.audited
    elif args.record:
        # honest ledger row: window computed, audit count not declared
        audited = None
    else:
        # pre-audit display assumes the skill's full-coverage expectation
        audited = res["sessions_in_window"]
    res["sessions_audited"] = audited
    res["window_start_source"] = src
    if res["sessions_audited"]:
        res["evidence_ratio"] = round(
            res["sessions_with_capture_evidence"] / res["sessions_audited"], 3)
    else:
        res["evidence_ratio"] = None

    if args.record:
        res["ledger"] = str(record(res, audited))

    slim = {k: v for k, v in res.items() if k != "sessions"}
    print(json.dumps(slim, indent=2, ensure_ascii=False))
    if "--verbose" in sys.argv or os.environ.get("COVERAGE_VERBOSE"):
        print(json.dumps(res["sessions"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
