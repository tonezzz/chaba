#!/usr/bin/env python3
"""session-mining.py — cross-session pattern mining over the MDDB devin
bank (card DEV-2022).

The per-session capture sweep (finish-and-close / session-capture)
only keeps what an agent remembers in the moment. This job reads the
N most recently updated devin session docs from ada-ha-bank-devin-tony
and asks the chat-local model to extract recurring themes: candidate
lessons, process misses, and repeated patterns — the things that only
become visible *across* sessions.

Output is a report doc in ada-cms-pages (key session-mining-<date>) —
"AI narrates, program ranks": findings are proposals for a human or
dispatch to promote into lessons/cards, never auto-filed. Dedupe
against chaba-lessons happens at promotion time (lesson-add.py upserts
by topic slug).

Sources: MDDB only — local cli/summaries are pruned aggressively now;
the bank (main docs + .ovf-N chunks) is the durable corpus. .ovf-*
chunks and superseded resume-chain ancestors are excluded.

Usage:
  session-mining.py [--limit N] [--chars K] [--batch B]
                    [--model M] [--dry-run] [--no-report]
Env: LITELLM_URL/LITELLM_KEY or LITELLM_ENV_FILE (default
~/.config/secrets/litellm-chaba.env when present).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "ada"))
sys.path.insert(0, str(REPO / "scripts"))

_spec = importlib.util.spec_from_file_location(
    "ada_sync", REPO / "scripts/ada/sync-ada-memory-to-mddb.py")
ada_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ada_sync)

import litellm_chat  # noqa: E402

BANK = "ada-ha-bank-devin-tony"
REPORT_COLLECTION = "ada-cms-pages"
# CMS content plane (same default as lesson-mddb-backfill.py).
CMS_MDBB = os.environ.get(
    "MDDB_CMS_URL", "http://100.102.134.91:11027/v1").rstrip("/")

PROMPT = """You are mining Devin CLI session summaries for CROSS-SESSION patterns.
Below are {n} recent session summaries (truncated). Extract only things that
recur or generalize — not one-off task details.

Return STRICT JSON: {{"findings": [{{"topic": "short-slug", "kind":
"lesson|process-miss|pattern|tooling-gap", "insight": "1-2 sentences",
"sessions": ["key1","key2"], "suggested_action": "lesson|card|none"}}]}}
At most 8 findings, ranked by how often they appear. Empty list is fine.

{sessions}"""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48]


def load_sessions(mddb, limit: int, chars: int) -> list[dict]:
    docs = mddb.list_docs(BANK)
    out = []
    for d in docs:
        k = d.get("key") or ""
        if ".ovf-" in k:
            continue
        if not (k.startswith("devin/") or k.startswith("devin-session/")):
            continue
        meta = d.get("meta") or {}
        if meta.get("status") == ["superseded"]:
            continue
        body = (d.get("contentMd") or "").strip()
        if len(body) < 200:
            continue
        out.append({
            "key": k,
            "updated": int(d.get("updatedAt") or 0),
            "date": (meta.get("date") or [""])[0],
            "body": body[:chars],
        })
    out.sort(key=lambda s: s["updated"], reverse=True)
    return out[:limit]


def _post_json(url: str, payload: dict, timeout: int = 60):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def publish_report(findings: list[dict], sessions: list[dict],
                   model: str, dry: bool) -> str | None:
    today = datetime.now(timezone.utc).date().isoformat()
    key = f"session-mining-{today}"
    lines = [
        f"# Session mining — {today}",
        "",
        f"Source: {len(sessions)} most-recent active docs in "
        f"`{BANK}` (ovf chunks + superseded ancestors excluded).",
        f"Model: `{model}`. Findings are proposals — promote via "
        "lesson-add.py / board-api, dedupe by topic slug.",
        "",
        "## Findings",
        "",
    ]
    if not findings:
        lines.append("_No cross-session patterns found._")
    for i, f in enumerate(findings, 1):
        lines += [
            f"### {i}. {f.get('topic', 'untitled')}",
            f"- kind: `{f.get('kind', '?')}` · action: "
            f"`{f.get('suggested_action', 'none')}`",
            f"- insight: {f.get('insight', '')}",
            f"- sessions: {', '.join('`' + s + '`' for s in f.get('sessions', []))}",
            "",
        ]
    lines += ["## Session sample", ""]
    for s in sessions:
        lines.append(f"- `{s['key']}` ({s['date']})")
    body = "\n".join(lines)
    if dry:
        print(f"(dry) would publish {REPORT_COLLECTION}/{key} "
              f"({len(body)} chars)")
        return key
    meta = {"kind": ["report"], "status": ["active"], "scope": ["tony"],
            "bank": ["devin-mining"], "source": ["session-mining"],
            "date": [today], "subject": ["session-mining"]}
    _post_json(f"{CMS_MDBB}/add",
               {"collection": REPORT_COLLECTION, "key": key,
                "lang": "en", "contentMd": body, "meta": meta},
               timeout=120)
    print(f"published {REPORT_COLLECTION}/{key}")
    return key


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=30,
                    help="most-recent sessions to mine (default 30)")
    ap.add_argument("--chars", type=int, default=6000,
                    help="per-session char budget (default 6000)")
    ap.add_argument("--batch", type=int, default=2,
                    help="sessions per LLM call (default 2 — larger "
                         "batches exceed lane timeouts, verified "
                         "2026-12-08)")
    ap.add_argument("--timeout", type=int, default=360,
                    help="per-batch LLM timeout seconds (default 360 — "
                         "mining-sized prompts need >90s on local lanes)")
    ap.add_argument("--model", default=litellm_chat.DEFAULT_MODEL)
    ap.add_argument("--mddb", default=ada_sync.MDDB)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-report", action="store_true")
    args = ap.parse_args()

    if not os.environ.get("LITELLM_ENV_FILE"):
        candidate = Path.home() / ".config/secrets/litellm-chaba.env"
        if candidate.exists():
            os.environ["LITELLM_ENV_FILE"] = str(candidate)

    mddb = ada_sync.Mddb(args.mddb, timeout=120)
    sessions = load_sessions(mddb, args.limit, args.chars)
    print(f"mining {len(sessions)} sessions "
          f"(limit={args.limit}, chars={args.chars})")
    if not sessions:
        return 0

    findings: list[dict] = []
    batches_ok = 0
    for i in range(0, len(sessions), args.batch):
        chunk = sessions[i:i + args.batch]
        blob = "\n\n".join(
            f"### session {s['key']} (date {s['date']})\n{s['body']}"
            for s in chunk)
        data = litellm_chat.chat_json(
            PROMPT.format(n=len(chunk), sessions=blob),
            model=args.model, temperature=0.2, max_tokens=2048,
            timeout=args.timeout)
        if not isinstance(data, dict):
            print(f"  ! batch {i // args.batch + 1} model call/parse "
                  "failed — skipping")
            continue
        for f in data.get("findings", []):
            f["_slug"] = _slug(str(f.get("topic", "")))
            findings.append(f)
        batches_ok += 1
        time.sleep(0.5)

    if batches_ok == 0:
        print("all model batches failed — not publishing an empty report",
              file=sys.stderr)
        return 1

    # Merge same-topic findings across batches; count session evidence.
    merged: dict[str, dict] = {}
    for f in findings:
        slot = merged.setdefault(f["_slug"], {
            "topic": f.get("topic", f["_slug"]), "kind": f.get("kind", ""),
            "insight": f.get("insight", ""),
            "suggested_action": f.get("suggested_action", "none"),
            "sessions": set(), "batches": 0})
        slot["sessions"].update(f.get("sessions", []))
        slot["batches"] += 1
        if not slot["insight"] and f.get("insight"):
            slot["insight"] = f["insight"]
    ranked = sorted(merged.values(),
                    key=lambda s: (s["batches"], len(s["sessions"])),
                    reverse=True)[:12]
    for s in ranked:
        s["sessions"] = sorted(s["sessions"])[:6]
        s.pop("batches", None)

    print(f"{len(ranked)} findings "
          f"({len(findings)} raw across {len(sessions)} sessions)")
    for f in ranked:
        print(f"  - {f['topic']} [{f['kind']}] -> {f['suggested_action']}")

    if not args.no_report:
        publish_report(ranked, sessions, args.model, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
