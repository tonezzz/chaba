#!/usr/bin/env python3
"""triage_close_candidates — read-only close-candidate report for kanban cards.

Scores cards in a board column for "probably safe to close" using evidence
heuristics, and emits a markdown table (+ optional JSON) with the signals,
the evidence comms, and a proposed `board-cli action <id> close` command
for a human to confirm. It NEVER mutates cards — every board call is a
read (`board-cli get` -> GET /cards).

Heuristics (card triage-close-candidate-report):

  positive signals
    - action.status / action.result done|merged|verified|complete while
      the card sits outside column=done
    - action.verified=true, action.result=exit=0
    - comms carry resolution evidence (delivered/merged/landed/
      implemented/fixed/all clear/no alert/fp=cleared/verified/closed by/
      auto-closed/deployed/...) with NO unresolved blocker comm after the
      last positive one (reopen / still-suspicious / needs-* / failed /
      explicit "Next:" work all count as blockers)
    - only CI/mail/stamp/defer noise after the last positive comm
      ("CI/mail noise after deliverable")
    - duplicate/rollout/superseded comms pointing at a tracker card that
      is itself live (doing/review/queued) or already done
    - *-spec-gap remainder cards superseded by a newer -spec-gap gen, or
      whose parent/base card is closed

  negative filters
    - action.status queued|running|starting|claimed|... (active work —
      filtered out entirely, not just scored down)
    - recent failed run (action.status=failed, result/last_failure
      exit=1/start failed) with no superseding positive comm after it
    - open requests[] / card.ask (pending owner decision, human gate)
    - awaiting_action=true, or comms declaring explicit open next work
      ("Next: ...", "keep open", "remaining", "follow-up", "phase N")
    - "moved done -> backlog" / reopened comms after the last positive
      evidence (owner override — heavy penalty)

Input (spec: `board-cli get --column backlog --json`):
    default     runs `board-cli get --column <col> --limit <n>` itself;
                --column any|all fetches every column and merges.
                board-cli has no --json flag — its output IS json.
    --input F   parse a saved `board-cli get` dump instead of fetching
                (envelope {"cards":[...]} or a bare list both work)
    --stdin     same, reading the dump from stdin

Tracker/spec-gap lookups need cards outside the scored column, so ids
referenced by duplicate/spec-gap comms are fetched lazily via
`board-cli get <id>` (narrow reads per docs/kb/board-api-read-door.md,
cached, capped by --max-lookups).

Usage:
    triage_close_candidates.py [--column backlog|doing|review|any]
                               [--limit N] [--min-score N]
                               [--input FILE|-] [--show-all]
                               [--out FILE] [--json] [--json-out FILE]

Scheduling (report-only): the script is read-only and side-effect free,
so a systemd timer or cron line can run it unattended, e.g.

    python3 scripts/board/triage_close_candidates.py \\
        --column backlog --out reports/triage-close-candidates.md \\
        --json-out reports/triage-close-candidates.json

Env: BOARD_API is honoured by board-cli (loopback on idc03, tailnet
fallback elsewhere). BOARD_CLI overrides the board-cli path.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BOARD_CLI = Path(os.environ.get(
    "BOARD_CLI", str(Path(__file__).resolve().parent / "board-cli.py")))
ICT = timezone(timedelta(hours=7))

COLUMNS = ("lab", "backlog", "doing", "review", "done")
ACTIVE_STATUSES = {
    "queued", "running", "starting", "claimed", "dispatching",
    "in_progress", "pending", "waiting_approval", "awaiting_approval",
}
DONE_STATUSES = {
    "done", "complete", "completed", "resolved", "closed", "success",
    "merged", "verified", "landed", "fixed", "delivered", "implemented",
    "superseded",
}
MAX_LAZY_FETCH = 80

# comm classes, evaluated in order: noise -> neg -> pos -> neutral.
# NOISE first: stamp/schema/defer/pub comms routinely contain words like
# 'verified' (spec_verified=...) that must not count as evidence.
NOISE_RE = re.compile(r"""(?x)^\s*(?:
      possible\ duplicate/overlap | NOTE:\ possible | card\ stamped: |
      schema: | spec-refs | WARNING:\ unclaimable | classified\ as |
      queued\ for\ processing | spec\ host\ pin | auto-armed |
      auto-card\ from | auto-routed\ to | primer\ injected |
      worktree\ GC | pub\ (?:milestone|alert|progress|report|news|lesson) |
      answer-sweep: | claimed\b | started\b | finished\ \(ok\) |
      retry\ requested |
      queue\ skipped | closeout\ reverify | staged\ profile |
      \S+\ defers?: | \S+\ retry\ backoff | spec\ drafted |
      backlog-spec-enrich | idea-pipeline | merge-sweep:\ zero-commit |
      \[mail-ci-cardify\]
    )""", re.I)

# informational comms — analysis/context, never resolution evidence.
# They can still be NEG (a blocker mention stays a blocker); they just
# can't be POS. Checked after noise+neg, before pos.
INFO_RE = re.compile(r"""(?x)^\s*(?:
      Overlap\ check | QUOTA | CATALOG | Design\ input |
      SPEC\ CORRECTION | QUEUE\ ORDER | HYPOTHESIS | wave-\d |
      Background: | Context: | Idea\b | PLAN\b | Proposal\b
    )""", re.I)

NEG_RE = re.compile(r"""(?x)(?<!\w)(?:
      moved\ done\ ->\ backlog | re-?open\w* | not\ safe |
      still\ suspicious | needs[-\s]\w+ | blocked | waiting\ (?:on|for) |
      (?<!no\ )(?<!without\ )\bpending\b | open\ question |
      fail\w* | exit=1 | start\ failed | keep\ open | next\s*: |
      follow-?up | remaining | to\ do | TODO | phase\ \d+ |
      still\ (?:open|failing|suspicious) | human\ (?:gate|only|decision) |
      awaiting | in\ progress | active/ | not\ yet\ (?:pushed|deployed|
      merged|landed|verified) | held\ in\ review |
      spec\ coverage\ incomplete | zero-commit | unmerged | unverified |
      unresolved | incomplete | partial\w* | diverged | drift |
      rate-limited | overloaded | queue\s+after | blocked\s+by |
      depends\s+on | sequencing\s+after |
      concurrency\ cap | retry\ cap | needs-triage | decision\ needed |
      do\ not\ close | don't\ close | escalate[sd]?\b
    )(?!\w)""", re.I)

POS_RE = re.compile(r"""(?x)(?<!\w)(?:
      closed\ by | auto-clos\w* | delivered | merged | landed |
      implemented | fixed | all\ clear | no\ alert | fp=cleared |
      verified | resolved | deployed | shipped | complete[ds]? |
      done(?!-) | success | exit=0 | green | healthy | superseded |
      close-?out | rescue\ done | root\ cause\ (?:found|identified) |
      confirmed\ (?:fixed|resolved|working|healthy) |
      no\ longer\ (?:failing|alerting|suspicious)
    )(?!\w)""", re.I)

REOPEN_RE = re.compile(
    r"moved\ done\ ->\ backlog|re-?open|not\ safe\ to\ auto-close", re.I)

# "DUPLICATE of <id>", "superseded by <id>", "covered by <id> dispatch",
# "tracked by", "consolidated into", "same spec as" ... The id group is
# verified against the board before it scores — noise tokens simply
# fail the lookup.
DUP_RE = re.compile(
    r"(?<!\w)(?:duplicate|dup|superseded|tracked\ by|consolidated\ into|"
    r"rollout|rolled?\ into|covered\ by|same\ (?:spec|scope|card)|"
    r"handled\ by|owned\ by|folded\ into)(?!\w)[^\n]{0,100}?"
    r"`?([a-z][a-z0-9][a-z0-9._-]{6,})`?", re.I)

SPEC_GAP_RE = re.compile(r"^(?P<base>.*?)(?P<sg>(?:-spec-gap)+)$")

STOPWORD_IDS = {
    "dispatch", "backlog", "review", "doing", "kanban", "master",
    "runner", "devin", "chaba", "tony", "idc03", "idc02", "commit",
    "branch", "merged", "system", "card", "cards", "job", "jobs",
}


def _act(card: dict) -> dict:
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def _comms(card: dict) -> list:
    return [m for m in (card.get("comms") or [])
            if isinstance(m, dict) and (m.get("text") or "").strip()]


def classify_comms(card: dict) -> list:
    """-> [(cls, comm)] cls in noise|neg|info|pos|neutral, board order."""
    out = []
    for m in _comms(card):
        t = m["text"]
        if NOISE_RE.search(t):
            cls = "noise"
        elif NEG_RE.search(t):
            cls = "neg"
        elif INFO_RE.search(t):
            cls = "info"
        elif POS_RE.search(t):
            cls = "pos"
        else:
            cls = "neutral"
        out.append((cls, m))
    return out


def open_requests(card: dict) -> list:
    """Unanswered requests/ask — same semantics as waiting_cards."""
    out = []
    for r in card.get("requests") or []:
        if isinstance(r, dict) and (r.get("status") or "open") not in (
                "answered", "closed", "done"):
            out.append(str(r.get("id") or r.get("ask") or "?")[:60])
    ask = card.get("ask") or {}
    if (isinstance(ask, dict) and ask.get("question")
            and (ask.get("status") or "open") not in (
                "answered", "closed", "done")):
        out.append("ask")
    return out


# ---------- board access (read-only) ----------

def _cli_json(args: list) -> dict | list | None:
    """Run `board-cli <args>` and parse its JSON stdout. None on failure."""
    try:
        r = subprocess.run(
            [sys.executable, str(BOARD_CLI)] + args,
            capture_output=True, text=True, timeout=300)
    except Exception as exc:
        print(f"triage: board-cli {' '.join(args)} failed: {exc}",
              file=sys.stderr)
        return None
    if r.returncode != 0:
        print(f"triage: board-cli {' '.join(args)} rc={r.returncode}: "
              f"{(r.stderr or r.stdout).strip()[:200]}", file=sys.stderr)
        return None
    try:
        return json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        print("triage: board-cli returned non-JSON", file=sys.stderr)
        return None


def _cards_of(payload) -> list:
    if isinstance(payload, dict):
        return payload.get("cards") or []
    if isinstance(payload, list):
        return payload
    return []


def fetch_column(column: str, limit: int) -> list:
    """board-cli get for one column; 'any'/'all' merges every column."""
    cols = COLUMNS if column in ("any", "all", "") else (column,)
    seen, out = set(), []
    for col in cols:
        payload = _cli_json(["get", "--column", col, "--limit",
                             str(limit)])
        for c in _cards_of(payload):
            cid = c.get("id")
            if cid and cid not in seen:
                seen.add(cid)
                out.append(c)
    return out


def load_input(args) -> tuple[list, str]:
    """-> (cards, source-description)."""
    if args.stdin:
        payload = json.loads(sys.stdin.read() or "{}")
        return _cards_of(payload), "stdin"
    if args.input:
        p = Path(args.input)
        payload = json.loads(p.read_text() or "{}")
        return _cards_of(payload), str(p)
    return fetch_column(args.column, args.limit), \
        f"board-cli get --column {args.column} --limit {args.limit}"


class BoardIndex:
    """id -> card for the scored set plus lazily-fetched lookups."""

    def __init__(self, cards: list, max_lookups: int = MAX_LAZY_FETCH):
        self.by_id = {c.get("id"): c for c in cards if c.get("id")}
        self.fetches = 0
        self.missed = set()
        self.max_lookups = max_lookups

    def get(self, cid: str):
        cid = cid.strip().strip("`'\".,;:()[]")
        # card ids are lowercase slugs; ALL-CAPS tokens are refs
        # (SYS-3715, KNB-1234), not card ids
        if (not cid or cid in STOPWORD_IDS or cid.isupper()
                or len(cid) < 8):
            return None
        if cid in self.by_id:
            return self.by_id[cid]
        if cid in self.missed or self.fetches >= self.max_lookups:
            return None
        self.fetches += 1
        payload = _cli_json(["get", cid, "--limit", "5"])
        for c in _cards_of(payload):
            if c.get("id") == cid:
                self.by_id[cid] = c
                return c
        self.missed.add(cid)
        return None

    def state_of(self, cid: str) -> str:
        """'done'|'active'|'other'|'missing' for a referenced card id."""
        c = self.get(cid)
        if not c:
            return "missing"
        col = str(c.get("column") or "")
        st = str(_act(c).get("status") or "").lower()
        if col == "done" or st == "done":
            return "done"
        if col in ("doing", "review") or st in ACTIVE_STATUSES \
                or st == "queued":
            return "active"
        return "other"


# ---------- scoring ----------

def _result_class(result: str) -> str:
    r = (result or "").strip().lower()
    if not r:
        return "none"
    if r.startswith("exit=0") or "verified" in r or "merged" in r:
        return "ok"
    if (r.startswith("exit=1") or r.startswith("start failed")
            or "failed" in r or "no delivered work" in r
            or "did not exit 0" in r):
        return "fail"
    return "other"


def score_card(card: dict, index: BoardIndex) -> dict:
    cid = str(card.get("id") or "?")
    column = str(card.get("column") or "")
    action = _act(card)
    status = str(action.get("status") or "").lower()
    result = str(action.get("result") or "")
    cls = classify_comms(card)

    score, signals, evidence, notes = 0, [], [], []
    excluded, why = False, ""

    # --- hard filter: active work is never a close candidate ---------
    if status in ACTIVE_STATUSES:
        excluded, why = True, f"action.status={status} (active)"

    # --- negative: open owner decision / human gate ------------------
    reqs = open_requests(card)
    if reqs:
        score -= 4
        signals.append(f"open request(s): {', '.join(reqs[:3])}")
        evidence.append(f"requests: {reqs[0]}")
    if card.get("awaiting_action"):
        score -= 3
        signals.append("awaiting_action set (human gate)")

    # --- action.status / result vs column -----------------------------
    if column != "done":
        if status in DONE_STATUSES:
            score += 4
            signals.append(f"action.status={status} but column={column}")
        elif status == "failed":
            score -= 3
            signals.append("action.status=failed")
        elif status == "idle":
            notes.append("action.status=idle (parked)")
    rc = _result_class(result)
    if rc == "ok":
        score += 1
        signals.append(f"action.result={result.strip()[:40]!r} reads ok")
    elif rc == "fail":
        score -= 2
        signals.append(f"action.result failure: {result.strip()[:50]!r}")
    ver = action.get("verified")
    if ver is True:
        score += 2
        signals.append("action.verified=true")
    elif ver is False:
        score -= 1
        signals.append("action.verified=false")
    if action.get("last_failure"):
        score -= 2
        signals.append("action.last_failure recorded")

    # --- comms chronology ---------------------------------------------
    pos_idx = [i for i, (c, _) in enumerate(cls) if c == "pos"]
    neg_idx = [i for i, (c, _) in enumerate(cls) if c == "neg"]
    if pos_idx:
        last_pos = pos_idx[-1]
        reopen_after = [i for i in neg_idx
                        if i > last_pos
                        and REOPEN_RE.search(cls[i][1]["text"])]
        neg_after = [i for i in neg_idx if i > last_pos]
        if reopen_after:
            score -= 10
            signals.append("reopened/moved done->backlog after close "
                           "evidence (owner override)")
            evidence.append(cls[reopen_after[-1]][1]["text"][:160])
        elif neg_after:
            score -= 2
            signals.append("blocker comm after last positive evidence")
            evidence.append(cls[neg_after[-1]][1]["text"][:160])
        else:
            score += 3
            signals.append("resolution evidence in comms, no blocker "
                           "after")
            evidence.append(cls[last_pos][1]["text"][:160])
            after = cls[last_pos + 1:]
            if after and all(c in ("noise", "neutral", "info")
                             for c, _ in after):
                score += 1
                signals.append("only CI/mail/stamp noise after "
                               "deliverable")
    else:
        real = [(c, m) for c, m in cls if c != "noise"]
        if any(REOPEN_RE.search(m["text"]) for _, m in real):
            score -= 3
            signals.append("reopened history, no newer resolution "
                           "evidence")
        if real and real[-1][0] == "neg":
            score -= 2
            signals.append("latest substantive comm still negative")
            evidence.append(real[-1][1]["text"][:160])

    # --- duplicate / rollout / tracker references ---------------------
    # only non-noise comms: creation-time "possible duplicate/overlap"
    # hints are chaba noise, not a declared tracker
    for ccls, m in cls:
        if ccls == "noise":
            continue
        for mm in DUP_RE.finditer(m["text"]):
            ref = mm.group(1)
            if ref.lower() == cid.lower():
                continue
            state = index.state_of(ref)
            if state == "missing":
                continue
            if state == "active":
                score += 3
                signals.append(f"tracked by live card {ref}")
                evidence.append(f"{ref}: {(index.get(ref) or {}).get('column')}"
                                f"/{_act(index.get(ref) or {}).get('status')}")
            elif state == "done":
                score += 2
                signals.append(f"duplicate of closed card {ref}")
            else:
                score += 1
                signals.append(f"duplicate/superseded ref {ref} "
                               "(still backlog-side)")
            break  # one tracker ref per comm is enough

    # --- spec-gap remainder --------------------------------------------
    sg = SPEC_GAP_RE.match(cid)
    if sg:
        base, ng = sg.group("base"), sg.group("sg").count("-spec-gap")
        # newer gen = same base with MORE -spec-gap suffixes
        newer_id = base + "-spec-gap" * (ng + 1)
        if index.state_of(newer_id) != "missing":
            score += 3
            signals.append(f"superseded by newer gen {newer_id}")
        # immediate parent gen (or base card when ng == 1); for deeper
        # gens also probe the base card at a weaker weight
        parent_id = base + "-spec-gap" * (ng - 1) if ng > 1 else base
        pstate = index.state_of(parent_id)
        if pstate == "done":
            score += 2
            signals.append(f"parent {parent_id} closed")
        elif ng > 1 and index.state_of(base) == "done":
            score += 1
            signals.append(f"base card {base} closed")
        elif pstate == "missing" and ng == 1:
            notes.append(f"no parent card {base} on board")

    return {
        "id": cid, "title": card.get("title") or "",
        "column": column, "action_status": status or None,
        "score": score, "signals": signals, "evidence": evidence,
        "notes": notes, "excluded": excluded, "why": why,
        "requests": reqs,
    }


def proposed_close(cid: str) -> str:
    # --from defaults to devin in board-cli; add --from <name> to sign
    # the close with your own identity
    return f"python3 scripts/board/board-cli.py action {cid} close"


def to_markdown(rows: list, meta: dict) -> str:
    out = [
        f"# Close-candidate triage — {meta['column']}",
        "",
        f"generated {meta['generated']} · scored {meta['scored']} cards "
        f"· {meta['candidates']} candidates (score>={meta['min_score']}) "
        f"· source: {meta['source']}",
        "",
        "Read-only report — confirm each row before running the proposed "
        "command. `board-cli action <id> close` moves the card to done.",
        "",
        "| id | title | score | signals | evidence | proposed close |",
        "|---|---|---:|---|---|---|",
    ]
    for r in rows:
        sig = "; ".join(r["signals"]) or "-"
        if r.get("excluded"):
            sig = f"EXCLUDED ({r.get('why') or 'active'}); {sig}"
        ev = "; ".join(r["evidence"]) or "-"
        ev = ev.replace("|", "\\|").replace("\n", " ")[:220]
        title = str(r["title"]).replace("|", "\\|").replace("\n", " ")[:80]
        out.append(
            f"| `{r['id']}` | {title} | {r['score']} | {sig} | {ev} | "
            f"`{proposed_close(r['id'])}` |")
    out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--column", default="backlog",
                    help="column to score: backlog|doing|review|done|"
                         "lab|any|all (any/all = every column, done "
                         "cards still need no close so they score low)")
    ap.add_argument("--limit", type=int, default=1000,
                    help="board-cli get --limit per column (cap 1000)")
    ap.add_argument("--min-score", type=int, default=3,
                    help="candidate threshold (default 3)")
    ap.add_argument("--input", metavar="FILE",
                    help="parse a saved board-cli get JSON dump instead "
                         "of fetching ('-' = stdin)")
    ap.add_argument("--stdin", action="store_true",
                    help="read the board-cli get JSON dump from stdin")
    ap.add_argument("--show-all", action="store_true",
                    help="include non-candidate rows in the output")
    ap.add_argument("--out", metavar="FILE",
                    help="write the markdown report here (default stdout)")
    ap.add_argument("--json", action="store_true",
                    help="emit JSON instead of the markdown table")
    ap.add_argument("--json-out", metavar="FILE",
                    help="also write the JSON payload to FILE")
    ap.add_argument("--max-lookups", type=int, default=MAX_LAZY_FETCH,
                    help="cap on lazy board-cli get <id> lookups for "
                         "tracker/spec-gap resolution")
    args = ap.parse_args()

    args.stdin = args.stdin or args.input == "-"

    cards, source = load_input(args)
    if args.column not in ("any", "all", ""):
        cards = [c for c in cards if c.get("column") == args.column]
    # cards already in done need no close proposal — drop them unless
    # the caller explicitly scored the done column
    if args.column not in ("done",):
        cards = [c for c in cards if c.get("column") != "done"]

    index = BoardIndex(cards, max_lookups=args.max_lookups)
    rows = []
    for c in cards:
        rows.append(score_card(c, index))

    candidates = [r for r in rows
                  if not r["excluded"] and r["score"] >= args.min_score]
    candidates.sort(key=lambda r: (-r["score"], r["id"]))
    shown = candidates if not args.show_all else sorted(
        rows, key=lambda r: (-r["score"], r["id"]))

    meta = {
        "generated": datetime.now(ICT).strftime("%Y-%m-%d %H:%M %z"),
        "column": args.column, "scored": len(rows),
        "candidates": len(candidates), "min_score": args.min_score,
        "source": source, "lookups": index.fetches,
    }
    payload = {"meta": meta, "candidates": candidates,
               "all": rows if args.show_all else None}

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2))
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        md = to_markdown(shown, meta)
        if args.out:
            Path(args.out).write_text(md)
            print(f"wrote {args.out} "
                  f"({len(candidates)} candidates)", file=sys.stderr)
        else:
            print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
