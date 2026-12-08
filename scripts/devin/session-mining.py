#!/usr/bin/env python3
"""session-mining.py — cross-session pattern mining over the MDDB devin
bank (card DEV-2022).

The per-session capture sweep (finish-and-close / session-capture)
only keeps what an agent remembers in the moment. This job reads the
N most recently updated devin session docs from ada-ha-bank-devin-tony
and asks the chat-local model to extract recurring themes: candidate
lessons, process misses, and repeated patterns — the things that only
become visible *across* sessions.

Output is a report doc in ada-cms-pages (key session-mining-<date>) plus,
with --promote, durable writes for recurring findings:

  lesson findings   -> board-api /lesson upsert by topic slug (the
                       chaba-lessons store + MDDB mirror; existing topics
                       are skipped — curated lessons are never auto-
                       appended). Dedupe is structural: the slug upsert
                       means the same topic can never double-file.
  process-miss / card findings -> board-api /card, id
                       audit-miss-session-mining-<slug>, column backlog.
                       The deterministic id + card-state check dedupes
                       across weekly runs; a done card is not reopened —
                       recurrence is noted in the report instead.

"Recurring" = the finding cites >=2 verified sampled sessions, or the
same topic slug surfaced in >=2 independent LLM batches. One-off
observations stay report-only. Per-run caps bound the blast radius
(--max-lessons/--max-cards).

Sources: MDDB only — local cli/summaries are pruned aggressively now;
the bank (main docs + .ovf-N chunks) is the durable corpus. .ovf-*
chunks and superseded resume-chain ancestors are excluded. Live
sessions reach the bank through the normal session-capture path before
they are old enough to mine.

Usage:
  session-mining.py [--limit N] [--chars K] [--batch B]
                    [--model M] [--dry-run] [--no-report] [--promote]
                    [--max-lessons N] [--max-cards N]
Env: LITELLM_URL/LITELLM_KEY or LITELLM_ENV_FILE (default
~/.config/secrets/litellm-chaba.env when present). BOARD_API for the
promote writes (default http://127.0.0.1:8787 — the job runs on idc03;
set BOARD_API to the tailnet URL from other hosts). MINING_PROMOTE=1
enables promote without the flag.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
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
# Unified mutation door — loopback on idc03 where the weekly job runs
# (same default as job-run-distill.py); override BOARD_API elsewhere.
BOARD_API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
# board-api actor() only accepts devin|ada|chaba|tony — the job files
# as 'chaba' (system actor, same as job-run-distill); 'session-mining'
# survives as provenance in tags/content/report refs.
MINING_FROM = "chaba"
MINING_TAG = "session-mining"
LESSON_LEVELS = {"intro", "working", "deep"}
# lesson-add.py --source choices plus the mining provenance (board-api
# LESSON_SOURCES accepts it once this lands on the served checkout;
# file_lesson falls back to "link" if the door predates it).
LESSON_SOURCES = ("mining", "link")

PROMPT = """You are mining Devin CLI session summaries for CROSS-SESSION patterns.
Below are {n} recent session summaries (truncated). Extract only things that
recur or generalize — not one-off task details.

Findings that recur may be AUTO-PROMOTED: kind=lesson -> filed as an
education lesson; kind=process-miss -> filed as a triage card. Be
conservative — a filed lesson/card is durable, so only flag patterns
you would defend in review.

Return STRICT JSON: {{"findings": [{{"topic": "short-slug", "kind":
"lesson|process-miss|pattern|tooling-gap", "insight": "1-2 sentences",
"sessions": ["key1","key2"], "suggested_action": "lesson|card|none"}}]}}
At most 8 findings, ranked by how often they appear. Empty list is fine.
"sessions" must contain ONLY exact session keys from the input below.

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
                   model: str, dry: bool, promoted: dict | None = None
                   ) -> str | None:
    today = datetime.now(timezone.utc).date().isoformat()
    key = f"session-mining-{today}"
    lines = [
        f"# Session mining — {today}",
        "",
        f"Source: {len(sessions)} most-recent active docs in "
        f"`{BANK}` (ovf chunks + superseded ancestors excluded).",
        f"Model: `{model}`. Findings are proposals — recurring ones "
        "are promoted by --promote (lesson upsert / audit-miss card); "
        "the rest wait for a human or dispatch.",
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
    if promoted is not None:
        lines += ["## Promoted this run", ""]
        for l in promoted.get("lessons") or []:
            lines.append(f"- lesson filed: `{l.get('slug')}` — "
                         f"{l.get('topic')} ({l.get('msg') or l.get('why')})")
        for c in promoted.get("cards") or []:
            lines.append(f"- card filed: `{c.get('id')}` — "
                         f"{c.get('topic')} ({c.get('msg') or c.get('why')})")
        skips = (promoted.get("lesson_skips") or []) + \
                (promoted.get("card_skips") or [])
        if skips:
            lines += ["", "### Not promoted", ""]
            for s in skips:
                lines.append(f"- {s.get('topic')}: {s.get('why')}")
        lines.append("")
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


# ------------------------------------------------------------- promote
def _lesson_slug(topic: str) -> str:
    """Same slug recipe as board-api do_lesson / lesson-miner — the
    upsert key that makes lesson filing idempotent."""
    return "lesson-" + hashlib.md5(
        topic.strip().lower().encode()).hexdigest()[:12]


def _evidence(f: dict, known: set) -> list:
    """Cited session keys verified against this run's sample — an
    LLM-invented key must not count toward recurrence."""
    return sorted({str(s) for s in (f.get("sessions") or [])
                   if str(s) in known})


def _recurring(f: dict, known: set) -> bool:
    return (len(_evidence(f, known)) >= 2
            or int(f.get("batches") or 0) >= 2)


def _promote_kind(f: dict) -> str | None:
    kind = str(f.get("kind") or "").lower()
    action = str(f.get("suggested_action") or "").lower()
    if kind == "lesson" or action == "lesson":
        return "lesson"
    if kind == "process-miss" or action == "card":
        return "card"
    return None


def _board_api(path: str, body: dict | None = None,
               timeout: int = 30) -> tuple:
    """(status, payload) against the unified mutation door — same
    contract job-run-distill.api uses."""
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url)
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}")
            except Exception:
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception:
        return 0, {}


def _post(path: str, body: dict, timeout: int = 60) -> tuple:
    st, payload = _board_api(path, body, timeout=timeout)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    err = payload.get("error") if isinstance(payload, dict) else ""
    return False, f"http {st}: {err or payload}"


def lesson_topic_slugs() -> set:
    """Existing chaba-lessons slugs via the door's topics op — callers
    hold no WP creds. Empty set on failure (fail-open: the slug upsert
    still dedupes, worst case is a re-file of an existing topic)."""
    st, payload = _board_api("/lesson", {"op": "topics",
                                         "from": MINING_FROM},
                             timeout=30)
    if st == 200 and isinstance(payload, dict):
        return {str(t.get("slug")) for t in (payload.get("topics") or [])
                if isinstance(t, dict) and t.get("slug")}
    print(f"  ! lesson topics fetch failed (http {st}) — dedupe degraded",
          file=sys.stderr)
    return set()


def _lesson_html(f: dict, today: str) -> str:
    ev = ", ".join(f.get("sessions") or []) or "(unverified)"
    return (
        "<p><strong>Cross-session pattern</strong> — mined from Devin "
        "session summaries by <code>session-mining.py</code>; promoted "
        "because it recurred across independent sessions/batches.</p>"
        f"<p>{f.get('insight', '')}</p>"
        "<ul>"
        f"<li>kind: {f.get('kind', '?')}</li>"
        f"<li>evidence sessions: {ev}</li>"
        f"<li>first flagged: {today} "
        "(ada-cms-pages/session-mining report)</li>"
        "</ul>")


def file_lesson(f: dict, today: str) -> tuple:
    """Upsert one mined lesson. Returns (ok, message)."""
    topic = str(f.get("topic") or "").strip()
    level = str(f.get("level") or "").strip().lower()
    if level not in LESSON_LEVELS:
        level = "working"
    body = {"topic": topic, "level": level, "content":
            _lesson_html(f, today), "from": MINING_FROM,
            "status": "open"}
    last = ""
    for source in LESSON_SOURCES:
        body["source"] = source
        ok, msg = _post("/lesson", body, timeout=180)
        if ok:
            return True, msg
        last = msg
        # a 400 naming 'source' means the door predates the 'mining'
        # provenance — fall through to 'link' rather than failing.
        if "source" not in last.lower():
            break
    return False, last


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error' — same contract as
    job-run-distill.card_state."""
    st, payload = _board_api(f"/card/{card_id}", timeout=30)
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def miss_card_id(f: dict) -> str:
    # board-api caps card ids at 61 chars ([a-z0-9-]); the prefix is 27,
    # so the topic slug gets 30.
    return ("audit-miss-session-mining-"
            + _slug(str(f.get("topic", "")))[:30].rstrip("-"))


def file_miss_card(f: dict, today: str, report_key: str) -> tuple:
    topic = str(f.get("topic") or "").strip()
    ev = ", ".join(str(s) for s in (f.get("sessions") or [])) or "?"
    body = {
        "id": miss_card_id(f),
        "title": f"Session-mining miss: {topic}"[:120],
        "column": "backlog",
        "priority": "low",
        "tags": ["audit", MINING_TAG, "process-miss"],
        "from": MINING_FROM,
        "brief": ("Recurring process miss surfaced by cross-session "
                  "mining of Devin session summaries — the same failure "
                  "mode appeared in multiple sessions, so it is a "
                  "pattern, not a one-off. Triage: fix the procedure/"
                  "tooling gap or document why it is acceptable."),
        "note": (f"Topic: {topic}\nKind: {f.get('kind', '?')}\n"
                 f"Insight: {f.get('insight', '')}\n"
                 f"Evidence sessions: {ev}\n"
                 f"Source report: ada-cms-pages/{report_key}\n"
                 f"Filed by session-mining.py --promote ({today})."),
        "text": "auto-card from session-mining",
    }
    return _post("/card", body, timeout=60)


def promote(ranked: list, sessions: list, today: str,
            report_key: str, max_lessons: int, max_cards: int,
            dry: bool) -> dict:
    """Durable writes for recurring findings. Returns a summary dict
    the report renders; every skip carries a reason."""
    known = {s["key"] for s in sessions}
    out = {"lessons": [], "lesson_skips": [], "cards": [],
           "card_skips": []}
    topics: set | None = None
    n_lessons = n_cards = 0
    for f in ranked:
        pk = _promote_kind(f)
        if pk is None:
            continue
        ev = _evidence(f, known)
        if not _recurring(f, known):
            (out["lesson_skips"] if pk == "lesson"
             else out["card_skips"]).append(
                {"topic": f.get("topic"), "why":
                 f"not recurring (verified sessions: {len(ev)}, "
                 f"batches: {f.get('batches', 0)})"})
            continue
        if pk == "lesson":
            if n_lessons >= max_lessons:
                out["lesson_skips"].append(
                    {"topic": f.get("topic"), "why": "over --max-lessons"})
                continue
            if topics is None:
                topics = lesson_topic_slugs()
            lslug = _lesson_slug(str(f.get("topic") or ""))
            if lslug in topics:
                out["lesson_skips"].append(
                    {"topic": f.get("topic"),
                     "why": "topic already a lesson — curated content "
                            "is never auto-appended"})
                continue
            if dry:
                out["lessons"].append(
                    {"topic": f.get("topic"), "slug": lslug,
                     "why": "dry-run"})
                n_lessons += 1
                continue
            ok, msg = file_lesson(f, today)
            if ok:
                n_lessons += 1
                out["lessons"].append(
                    {"topic": f.get("topic"), "slug": lslug, "msg": msg})
                print(f"  lesson filed: {f.get('topic')} -> {lslug}")
            else:
                out["lesson_skips"].append(
                    {"topic": f.get("topic"), "why": f"file failed: {msg}"})
                print(f"  ! lesson file failed {f.get('topic')}: {msg}",
                      file=sys.stderr)
        else:
            if n_cards >= max_cards:
                out["card_skips"].append(
                    {"topic": f.get("topic"), "why": "over --max-cards"})
                continue
            cid = miss_card_id(f)
            st = "missing" if dry else card_state(cid)
            if st == "missing":
                if dry:
                    out["cards"].append(
                        {"id": cid, "topic": f.get("topic"),
                         "why": "dry-run"})
                    n_cards += 1
                    continue
                ok, msg = file_miss_card(f, today, report_key)
                if ok:
                    n_cards += 1
                    out["cards"].append(
                        {"id": cid, "topic": f.get("topic"), "msg": msg})
                    print(f"  card filed: {cid}")
                else:
                    out["card_skips"].append(
                        {"topic": f.get("topic"),
                         "why": f"card create failed: {msg}"})
                    print(f"  ! card create failed {cid}: {msg}",
                          file=sys.stderr)
            elif st == "open":
                out["card_skips"].append(
                    {"topic": f.get("topic"),
                     "why": f"card {cid} already open"})
            elif st == "done":
                out["card_skips"].append(
                    {"topic": f.get("topic"),
                     "why": f"card {cid} done — recurrence noted in "
                            "report, not reopened"})
            else:
                out["card_skips"].append(
                    {"topic": f.get("topic"),
                     "why": f"card state check failed ({st})"})
    return out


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
    ap.add_argument("--promote", action="store_true",
                    help="file recurring findings: lessons -> /lesson "
                         "upsert, process-misses -> audit-miss-session-"
                         "mining-* cards (also MINING_PROMOTE=1)")
    ap.add_argument("--max-lessons", type=int,
                    default=int(os.environ.get("MINING_MAX_LESSONS", "3")))
    ap.add_argument("--max-cards", type=int,
                    default=int(os.environ.get("MINING_MAX_CARDS", "2")))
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

    print(f"{len(ranked)} findings "
          f"({len(findings)} raw across {len(sessions)} sessions)")
    for f in ranked:
        print(f"  - {f['topic']} [{f['kind']}] -> {f['suggested_action']}")

    promoted = None
    if args.promote or os.environ.get("MINING_PROMOTE"):
        today = datetime.now(timezone.utc).date().isoformat()
        promoted = promote(ranked, sessions, today,
                           f"session-mining-{today}",
                           args.max_lessons, args.max_cards,
                           dry=args.dry_run)

    if not args.no_report:
        publish_report(ranked, sessions, args.model, args.dry_run,
                       promoted)
    return 0


if __name__ == "__main__":
    sys.exit(main())
