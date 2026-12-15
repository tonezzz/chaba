#!/usr/bin/env python3
"""answer-sweep — executes answered board requests.

request-sweep escalates requests nobody answered; this sweep acts on the
ones that were. An answer sits inert until someone turns it into a board
action — answered asks piled up under awaiting_action with nothing
executing them (card knb-answer-action-triage). The sweep maps
unambiguous answer verbs onto the same transitions the board buttons
perform and leaves everything else flagged for human triage.

Runs inside the kanban-sync tick (15min, chaba-kanban-sync worktree on
tony-dell) — card writes hold /tmp/board-api.lock, the tick commits.

An answer resolves through, in order:

  1. option action — when the request's options are dicts and the answer
     matches one (exact 'id — label', bare id, or bare label), an
     explicit `action: queue|retry|close|hold|none` on that option wins.
     Opt-in per-option path: the emitter declares the consequence at
     request time, the sweep executes it blindly.
  2. verb word — else the first whitespace token of the answer's head
     (text before ' — '; dict-option ids count first) is looked up in
     VERBS. Only hard board verbs auto-fire; an answer that is a
     *decision* ('two-pools', 'move-cache', 'raise — spend') stays
     flagged — it chose WHAT, a human still owns the HOW. When the
     request had options and the answer matched none (free text), the
     soft assent family (yes/approve/continue/...) does not fire — a
     bare 'yes' is only read as 'queue' on a no-options ask.

Verbs and their board-api do_action equivalents:

  queue|dispatch|proceed|go|run|start|build|yes|yeah|approve|continue
      -> action.status=queued (done/review/doing -> backlog) — a dispatch
         session picks the card up; the answered request on the card is
         its marching orders. Attempt-capped cards refuse like
         do_action queue — the request stays flagged for do=retry
  retry -> queue + attempts reset (do_action retry — a fresh dispatch
         budget; the old +1 re-armed straight back into the cap)
  close|done|resolve|retire|archive
      -> column=done, action.status=done — merge-guarded: when the card
         has live session work dispatch_repos.guard cannot clear, the
         close defers (retried each tick — it lands once the merge
         does), never closes on faith
  hold|park|defer|wait|later|keep|stay|backlog
      -> action.status=idle, column=backlog — the recorded 'not now'
  superseded|duplicate|self-resolved|merged|n/a|nothing|skip
      -> none: stamped executed, no transition — the answer resolves the
         request without board work

Skip rules: done/lab cards; requests other executors own (id prefixes
lab-review -> lab-review-sweep, merge-conflict* -> merge-sweep's
re-raise lifecycle); verbs on cards whose action is starting/running
(deferred, not dropped — a 'close' becomes executable when the session
finishes; 'queued' is not busy — hold/close disarm it). Conflicting
recognized verbs on one card defer the card — a human untangles
'close' vs 'queue'.

An executed answer stamps `executed: "<date> <verb>"`; awaiting_action
clears when no unanswered-for-triage answer remains.

Spec-compose (KNB-0180 option 2, phase 1 — card
answer-sweep-auto-compose-spec): when every ask on a card is
answered/closed/executed, awaiting_action is still set, and the card
is an unarmed dispatch with no `spec:`, the answers are decision
dead-letters — the gap is composition, not answers. Phase 1 raised
ONE consolidated `spec-compose-<date>` request inlining the answered
asks+answers so a human could write the spec; the spec-compose-*
request id is the re-raise guard.

Consume-gap phase 2 (card answer-sweep-consume-gap, 2026-12-12 — the
mcp-devin-lane-coverage burn): phase 1 parked cards waiting on a
human spec-writing + queue click that never came. Now, when every ask
is resolved, awaiting_action is set, the card is an unarmed dispatch,
and the only residue is answered-but-unexecuted asks whose answers
map to no verb (decision dead letters — the answers ARE the marching
orders):

  1. spec-less -> compose_spec() renders title/goal/note/brief plus
     every answered ask->answer verbatim into card['spec'] (the
     composition is mechanical — the material is already on the card);
  2. apply_verb 'queue' re-arms through the SAME guards as every
     queue door (attempt cap, manual executor/lane, dispatch type) —
     and apply_verb itself refuses queue/retry while spec: is empty
     AND answered-unexecuted asks remain (board-api do_action carries
     the same backstop via dr.specless_answer_gap);
  3. on a successful arm every pending ask is stamped executed — the
     dead letters are consumed, awaiting_action clears.

A queue DEFER (attempt cap, guard refusal) leaves the asks
unexecuted — awaiting_action persists for human do=retry/triage, and
the spec compose is NOT rolled back (spec: written is strictly
better). spec-compose-* asks still get the phase-1 raise as a
fallback when the consume path can't run (e.g. compose produced
nothing), and their 'spec-written' option only resolves when spec:
is verifiably non-empty — answering it can no longer stamp executed
on an empty spec.

Usage: answer-sweep.py [--dry-run]
Env:   CHABA_REPO (cards checkout), ANSWER_SWEEP_MAX (executions cap,
       default 10)
"""

from __future__ import annotations

import fcntl
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def _ensure_act(card: dict) -> dict:
    """Write-path twin of _act: materializes action as a dict (scalar
    marker replaced) so mutations persist."""
    a = _act(card)
    if a is not card.get("action"):
        card["action"] = a
    return a


def _ensure_claim(card: dict) -> dict:
    """Write-path claim normalizer — scalar claim replaced by {}."""
    c = card.get("claim")
    if not isinstance(c, dict):
        card["claim"] = c = {}
    return c


def _attempt_cap(card: dict) -> int:
    """dr.dispatch_attempt_cap with a degraded-mode floor — dr may be
    None (the close verb already degrades then); the action/env cap
    still applies so a capped card can't churn claims."""
    if dr is not None:
        return dr.dispatch_attempt_cap(card)
    try:
        return max(1, int(_act(card).get("max_attempts")
                        or os.environ.get("KANBAN_MAX_ATTEMPTS", "2")))
    except (TypeError, ValueError):
        return 2

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io
try:
    import dispatch_repos as dr
except Exception:  # close verb degrades to defer when the guard can't load
    dr = None

REPO = Path(os.environ.get(
    "CHABA_REPO", str(Path(__file__).resolve().parents[2])))
CARD_DIR = REPO / "docs" / "ssot" / "kanban" / "cards"
LOCK = Path("/tmp/board-api.lock")
MAX_ACTS = int(os.environ.get("ANSWER_SWEEP_MAX", "10"))
TZ = timezone(timedelta(hours=7))  # same stamp board-api's now() writes

# Requests another component executes — their answers are not generic
# verbs (lab-review outcomes stamp lab.outcome; merge-conflict answers
# are resolved by the human merge + re-raise lifecycle).
OWNED_PREFIXES = ("lab-review", "merge-conflict")

ACTIONS = {"queue", "retry", "close", "hold", "none"}

# First-token answer -> board action. 'none' = acknowledged, no
# transition. Deliberately conservative: decision-words (option ids like
# two-pools/move-cache, spend asks, hardware picks) are not verbs and
# stay for human triage.
VERBS = {
    "queue": "queue", "dispatch": "queue", "proceed": "queue",
    "go": "queue", "run": "queue", "start": "queue", "build": "queue",
    "yes": "queue", "yeah": "queue", "approve": "queue",
    "approved": "queue", "continue": "queue",
    "retry": "retry",
    "close": "close", "done": "close", "resolve": "close",
    "resolved": "close", "retire": "close", "archive": "close",
    "hold": "hold", "park": "hold", "parked": "hold", "defer": "hold",
    "wait": "hold", "later": "hold", "keep": "hold", "stay": "hold",
    "backlog": "hold", "postpone": "hold",
    "superseded": "none", "duplicate": "none", "self-resolved": "none",
    "merged": "none", "n/a": "none", "none": "none", "nothing": "none",
    "skip": "none", "no-op": "none",
}

# Assent words that only fire on option-less asks — on a multi-option
# request an unmatched 'yes' proves nothing about which option won.
SOFT = {"yes", "yeah", "approve", "approved", "continue", "go", "run",
        "start", "build"}

EM_DASH = re.compile(r"\s+[—–-]\s+|\s+[—–-]\s*|\s*—\s*")

# KNB-0180 option 2 phase 1 — spec-compose dead-letter detection.
# Request-id prefix is the re-raise guard: any spec-compose-* entry on
# the card (open, answered, closed) means the consolidated ask already
# exists — never raise a second one.
SPEC_COMPOSE_PREFIX = "spec-compose-"

# Dict options declare their consequence (KNB-0180 contract) — and none
# of them may arm dispatch: the spec quality bar is unresolved, so the
# only queue path stays the human board button / Phase 2.
SPEC_COMPOSE_OPTIONS = [
    {"id": "spec-written",
     "label": "spec composed into the card spec — resolve this ask ★",
     "action": "none"},
    {"id": "hold",
     "label": "hold — keep the card flagged for later",
     "action": "hold"},
    {"id": "close",
     "label": "close — abandon the work",
     "action": "close"},
]
SPEC_COMPOSE_SUGGESTED = ("spec-written — spec composed into the card "
                          "spec — resolve this ask ★")

# action.status values where a spec-compose ask is noise: already
# armed/in-flight, or the work already concluded.
SPEC_COMPOSE_SKIP_STATUS = {"queued", "starting", "running", "done"}


def now() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def today() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def comms_add(card: dict, frm: str, text: str) -> None:
    card.setdefault("comms", []).append(
        {"at": now(), "from": frm, "text": text[:500]})


def _opt_id(o) -> str:
    return str(o.get("id") or "") if isinstance(o, dict) else ""


def _opt_label(o) -> str:
    if isinstance(o, dict):
        return str(o.get("label") or o.get("id") or "")
    return str(o)


def _clean(s: str) -> str:
    return str(s or "").replace("★", "").replace("✓", "").strip()


def match_option(answer: str, opts: list):
    """The option the answer selected, or None. Dict options answer as
    'id — label'; a truncated/verbatim label still matches on bare id or
    the em-dash head."""
    norm = _clean(answer)
    for o in opts:
        oid, lbl = _opt_id(o), _opt_label(o)
        cands = {_clean(oid), _clean(lbl)}
        if oid and lbl:
            cands.add(_clean(f"{oid} — {lbl}"))
            cands.add(_clean(f"{oid} - {lbl}"))
        if norm in {c for c in cands if c}:
            return o
    head = EM_DASH.split(norm, 1)[0].strip()
    if head:
        for o in opts:
            if _opt_id(o) and head == _clean(_opt_id(o)):
                return o
    return None


def classify(req: dict) -> tuple[str | None, str]:
    """(action, why) for one answered request — action in ACTIONS, or
    None when the answer maps to no verb (stays for human triage)."""
    answer = _clean(req.get("answer"))
    if not answer:
        return None, "empty answer"
    opts = req.get("options") or []
    opt = match_option(answer, opts) if opts else None
    if isinstance(opt, dict) and opt.get("action"):
        act = str(opt["action"]).strip().lower()
        if act in ACTIONS:
            return act, f"option {_opt_id(opt)!r} action={act}"
        return None, f"option {_opt_id(opt)!r} bad action={act!r}"
    candidates = []
    if isinstance(opt, dict) and _opt_id(opt):
        candidates.append(_opt_id(opt))           # emitter-chosen id
    if opt is not None and not isinstance(opt, dict):
        candidates.append(_clean(opt).split()[0] if _clean(opt) else "")
    head = EM_DASH.split(answer, 1)[0].strip()
    first = head.split()[0] if head.split() else ""
    candidates += [first, first.split("-")[0] if "-" in first else ""]
    free_text = bool(opts) and opt is None
    for cand in candidates:
        verb = _clean(cand).lower().strip(".,!:")
        if not verb:
            continue
        act = VERBS.get(verb)
        if act is None:
            continue
        if free_text and verb in SOFT:
            continue  # unmatched free text on an options ask — too loose
        return act, f"verb {verb!r}"
    return None, "unmapped answer"


def pending(card: dict) -> list[dict]:
    """Answered, unexecuted, unowned requests + the card-level ask."""
    out = []
    for r in card.get("requests") or []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or "")
        # KNB-0178 (Tony-approved execute-answer): owned prefixes are
        # skipped because their answers used to have no executable shape.
        # merge-conflict asks now declare {id,label,action} options, so an
        # explicit-action answer IS executable — let only those through.
        # Legacy string-option merge-conflict answers stay owned: no
        # retroactive execution of the ~50 historical answered asks.
        owned = any(rid.startswith(p) for p in OWNED_PREFIXES)
        explicit = any(
            isinstance(o, dict)
            and str(o.get("action") or "").strip().lower() in ACTIONS
            for o in (r.get("options") or []))
        if owned and not explicit:
            continue
        if r.get("status") == "answered" and not r.get("executed"):
            out.append(r)
    ask = card.get("ask")
    if isinstance(ask, dict) and ask.get("status") == "answered" \
            and not ask.get("executed"):
        ask.setdefault("id", "ask")
        out.append(ask)
    return out


def _all_asks(card: dict) -> list[dict]:
    """Every ask-shaped entry on the card — requests[] dicts plus the
    card-level `ask` (the same set pending() triages)."""
    out = [r for r in (card.get("requests") or [])
           if isinstance(r, dict)]
    ask = card.get("ask")
    if isinstance(ask, dict):
        out.append(ask)
    return out


def _ask_resolved(r: dict) -> bool:
    """answered/closed/executed — nothing left for a human to answer."""
    if r.get("executed"):
        return True
    return str(r.get("status") or "open") in ("answered", "closed")


def spec_compose_ready(card: dict) -> bool:
    """KNB-0180 option 2 phase 1 — the dead-letter-compose state:

    awaiting_action still set, EVERY ask resolved (answered/closed/
    executed — no open ask remains), at least one answered-unexecuted
    ask (the unmapped decisions pending() holds — the composition
    material), action is an unarmed dispatch with no `spec:`, and no
    spec-compose-* request has ever been raised on this card.

    `spec:` is the dispatch-prompt source (dispatch_task.build_task_text
    falls back to title+note — exactly the low-quality prompt this
    guards); brief/note do not count. Never mutates the card."""
    if card.get("column") in ("done", "lab"):
        return False
    if not card.get("awaiting_action"):
        return False
    a = _act(card)
    if a.get("type") != "dispatch":
        return False
    if str(a.get("status") or "") in SPEC_COMPOSE_SKIP_STATUS:
        return False
    if str(card.get("spec") or "").strip():
        return False
    asks = _all_asks(card)
    if not asks or not all(_ask_resolved(r) for r in asks):
        return False
    # pending() non-empty = at least one answered ask still unexecuted
    # (unmapped decision answers — the dead letters this composes from).
    # All-executed cards have nothing left to compose and their stale
    # flag heals on its own.
    if not pending(card):
        return False
    return not any(str(r.get("id") or "").startswith(SPEC_COMPOSE_PREFIX)
                   for r in asks)


def raise_spec_compose(card: dict, ref: str | None = None) -> str | None:
    """Append the single consolidated spec-compose request — phase 1
    raise only, NEVER arms dispatch. Returns the request id, or None
    when the re-raise guard trips (a spec-compose-* request already
    exists on the card in any status). The caller's note becomes the
    card's comms line (main()'s fresh-notes path)."""
    asks = _all_asks(card)
    if any(str(r.get("id") or "").startswith(SPEC_COMPOSE_PREFIX)
           for r in asks):
        return None
    day = ref or today()
    rid = f"{SPEC_COMPOSE_PREFIX}{day}"
    reqs = card.get("requests")
    if not isinstance(reqs, list):
        card["requests"] = reqs = []
    taken = {str(r.get("id") or "") for r in reqs if isinstance(r, dict)}
    base, n = rid, 2
    while rid in taken:  # defensive — prefix guard should prevent this
        rid, n = f"{base}-{n}", n + 1
    answered = [r for r in asks
                if str(r.get("answer") or "").strip() or r.get("executed")]
    lines = []
    for r in answered[:15]:
        q = _clean(str(r.get("ask") or r.get("question") or ""))[:240]
        a = _clean(str(r.get("answer") or ""))[:300]
        done = " (executed)" if r.get("executed") else ""
        lines.append(f"- {r.get('id') or 'ask'}{done}: {q}\n"
                     f"  answer: {a or '(none)'}")
    if len(answered) > 15:
        lines.append(f"- … +{len(answered) - 15} more answered ask(s)")
    ask = ("Every ask on this card is answered/closed but it is still "
           "dispatch-typed with no `spec:` — the gap is composition, "
           "not answers (answer-sweep, KNB-0180 option 2 phase 1). "
           "Write the dispatch spec from these answers into the card's "
           "`spec:` field, then pick an option:\n\n"
           + ("\n".join(lines) or "- (no answered asks)"))
    reqs.append({"id": rid, "ask": ask[:6000], "status": "open",
                 "options": [dict(o) for o in SPEC_COMPOSE_OPTIONS],
                 "suggested": SPEC_COMPOSE_SUGGESTED,
                 "at": now(), "from": "chaba"})
    return rid


def compose_spec(card: dict) -> str:
    """Mechanical spec composition — consume-gap phase 2.

    The dead-letter answers ARE the marching orders: render the card's
    title/goal/note/brief plus every answered ask->answer verbatim so
    dispatch_task.build_task_text has real material instead of the
    title+note fallback. spec-compose-* asks are process artifacts,
    not decisions — excluded from the material. Returns '' only when
    there is literally nothing to say (no title-ish fields and no
    answered asks)."""
    lines = []
    for key in ("title", "goal", "note", "brief"):
        v = _clean(str(card.get(key) or "")).strip()
        if v:
            lines.append(v)
    answered = [r for r in _all_asks(card)
                if not str(r.get("id") or "").startswith(SPEC_COMPOSE_PREFIX)
                and (str(r.get("answer") or "").strip()
                     or r.get("executed"))]
    if answered:
        lines.append("")
        lines.append("Decisions captured in answered board asks "
                     "(answer-sweep auto-compose):")
        for r in answered[:20]:
            q = _clean(str(r.get("ask") or r.get("question") or ""))[:300]
            a = _clean(str(r.get("answer") or ""))[:400]
            lines.append(f"- {r.get('id') or 'ask'}: {q}")
            if a:
                lines.append(f"  answer: {a}")
        if len(answered) > 20:
            lines.append(f"- … +{len(answered) - 20} more answered ask(s)")
    return "\n".join(lines).strip()[:12000]


def deadletter_blockers(card: dict) -> list[str]:
    """Pending asks whose classified verb must NOT be auto-queued over —
    a deferred 'close'/'hold' answer is triage, not marching orders.
    'queue'- and 'retry'-mapped and unmapped (decision) answers don't
    block: the re-arm IS their execution (consume_deadletters picks the
    retry verb when a pending answer asked for it — fresh budget is the
    recorded intent, not autonomous churn)."""
    out = []
    for r in pending(card):
        act, _why = classify(r)
        if act in ("close", "hold"):
            out.append(act)
    return out


def deadletter_ready(card: dict) -> bool:
    """The consume-gap state (phase 2): awaiting_action set, EVERY ask
    resolved (answered/closed/executed — nothing left for a human to
    answer), at least one answered-unexecuted ask (pending — the
    dead letters), dispatch-typed and unarmed, and no pending answer
    mapping to close/hold (retry maps are honored, not blocked).
    Unlike spec_compose_ready this does
    NOT require spec: empty — spec-ful cards with decision dead
    letters re-arm the same way (the answers live on the card the
    dispatch reads)."""
    if card.get("column") in ("done", "lab"):
        return False
    if not card.get("awaiting_action"):
        return False
    a = _act(card)
    if a.get("type") != "dispatch":
        return False
    if str(a.get("status") or "") in SPEC_COMPOSE_SKIP_STATUS:
        return False
    asks = _all_asks(card)
    if not asks or not all(_ask_resolved(r) for r in asks):
        return False
    if not pending(card):
        return False
    return not deadletter_blockers(card)


def consume_deadletters(card: dict, ref: str,
                        budget: list[int]) -> list[str]:
    """Close the 'answered -> parked' gap (consume-gap phase 2).

    spec-less -> compose_spec() writes card['spec'] first (the queue
    guard refuses spec-less arming while asks are unexecuted); then
    apply_verb 'queue' re-arms through the standard guards. On success
    every pending ask is stamped executed — consumed, awaiting_action
    clears. On DEFER the asks stay unexecuted and the flag persists;
    a written spec is kept (strictly better than the empty one)."""
    notes = []
    if budget[0] <= 0:
        return ["answer-sweep: dead-letter consume deferred — "
                "ANSWER_SWEEP_MAX reached"]
    composed = False
    if not str(card.get("spec") or "").strip():
        spec = compose_spec(card)
        if not spec:
            return ["answer-sweep: dead-letter consume deferred — "
                    "spec compose produced nothing"]
        card["spec"] = spec
        composed = True
    # a pending 'retry' answer is a recorded fresh-budget intent —
    # honor it (attempts reset) instead of plain queue's cap refusal
    verb = "retry" if any(classify(r)[0] == "retry"
                          for r in pending(card)) else "queue"
    out = apply_verb(card, verb)
    if out.startswith("DEFER:"):
        why = out[6:]
        notes.append(f"answer-sweep: dead-letter consume deferred — "
                     f"{why}")
        if composed:
            notes.append("answer-sweep: spec: auto-composed from the "
                         "answered asks (kept — spec-less queue stays "
                         "refused)")
        return notes
    n = len(pending(card))
    for r in pending(card):
        r["executed"] = f"{ref} consume"
    notes.append(
        f"answer-sweep: consumed {n} dead-letter "
        f"answer(s) -> {out}" + (" (spec auto-composed)" if composed
                                else ""))
    budget[0] -= 1
    return notes


def close_ok(card: dict) -> tuple[bool, str]:
    """Merge-guard for the close verb — stricter than the board button:
    an unresolvable guard defers instead of allowing."""
    a = _act(card)
    if a.get("type") != "dispatch" or not a.get("task_id") or dr is None:
        return True, ""
    try:
        g = dr.guard(card)
    except Exception as e:
        return False, f"merge guard erred: {e}"
    if g["note"]:
        comms_add(card, "chaba", g["note"])
    if not g["allowed"]:
        return False, g["summary"]
    return True, ""


def apply_verb(card: dict, verb: str) -> str:
    """do_action equivalents; returns the comms-worthy outcome."""
    a = _ensure_act(card)
    if verb in ("queue", "retry") and a.get("type") not in (None,
                                                          "dispatch"):
        # a 'queue' answer must not flip a manual/container/script card
        # into a devin dispatch — those belong to a human/runner-agent
        return f"DEFER:card action type={a.get('type')} — not " \
               "dispatch-claimable"
    if verb in ("queue", "retry") and (
            str(a.get("executor") or "") == "manual"
            or str(a.get("lane") or "") == "manual"):
        # same human-owned contract as board-api: manual executor/lane is
        # Tony's hands — an answered 'queue' must not arm it for runners
        return "DEFER:action executor/lane=manual — Tony's hands, " \
               "not dispatch-claimable"
    if verb in ("queue", "retry") \
            and not str(card.get("spec") or "").strip() \
            and pending(card):
        # consume-gap backstop (mirrors board-api do_action via
        # dr.specless_answer_gap): never arm a dispatch while
        # answered-but-unexecuted asks sit on a spec-less card — the
        # prompt would fall back to title+note. consume_deadletters
        # writes spec: from the answers BEFORE calling here, so the
        # auto-rearm path passes; a human-written spec: passes too.
        return ("DEFER:spec: empty with answered-but-unexecuted "
                "asks — answer-sweep auto-composes spec: from the "
                "answers; a human can write spec: directly")
    if verb == "queue":
        a.setdefault("type", "dispatch")
        # same attempt-cap guard as board-api do_action queue — an
        # answered 'queue' on a capped card must not re-arm into claim
        # churn (the 2026-11-24 fleet-wide retry storm); the request
        # stays flagged for a human do=retry. Parity exception: a
        # verified card's attempts belong to the delivered cycle —
        # re-queue starts a fresh budget like do=retry.
        if a.get("verified") is True:
            a["attempts"] = 0
        att = int(a.get("attempts") or 0)
        max_att = _attempt_cap(card)
        if att >= max_att:
            a["status"] = "failed"
            reason = (f"attempt cap reached ({att}/{max_att}) — "
                      "/action do=retry re-arms it")
            a.setdefault("last_failure", reason)
            return f"DEFER:{reason}"
        a["status"] = "queued"
        if dr is not None:
            dr.stamp_queued(a)
        else:
            a["queued_at"] = int(datetime.now().timestamp())
        a.pop("runner", None)
        a.pop("task_id", None)
        a.pop("verified", None)
        _ensure_claim(card).pop("session", None)
        if card.get("column") in ("done", "review", "doing"):
            card["column"] = "backlog"
        return "queued for processing"
    if verb == "retry":
        a["status"] = "queued"
        if dr is not None:
            dr.stamp_queued(a)
        else:
            a["queued_at"] = int(datetime.now().timestamp())
        prev = a.pop("result", None)
        # Same contract as board-api do_action retry: only failure-
        # looking results become last_failure — a clean 'exit=0 …'
        # outcome must not pose as RETRY_RAILS' prior failure. dr may
        # be unavailable (optional import) — then keep the old
        # promote-always behavior rather than guess.
        if dr is not None:
            if dr.result_is_failure(prev):
                a["last_failure"] = str(prev)[:300]
            elif prev and not dr.result_is_failure(
                    str(a.get("last_failure") or "")):
                a.pop("last_failure", None)
        elif prev:
            a["last_failure"] = str(prev)[:300]
        a.pop("runner", None)
        a.pop("task_id", None)  # stale unit id must not survive re-arm
        # do_action retry parity: a human re-arm gets a fresh dispatch
        # budget — attempts reset to 0, not +1 (the bump re-armed
        # straight back into the cap it was escaping)
        a["attempts"] = 0
        a.pop("verified", None)
        _ensure_claim(card).pop("session", None)
        if card.get("column") in ("done", "review", "doing"):
            card["column"] = "backlog"
        return "re-queued"
    if verb == "close":
        ok, why = close_ok(card)
        if not ok:
            return f"DEFER:{why}"
        card["column"] = "done"
        a["status"] = "done"
        _ensure_claim(card).pop("session", None)
        return "moved to done"
    if verb == "hold":
        a["status"] = "idle"
        if card.get("column") != "backlog":
            card["column"] = "backlog"
        return "put on hold"
    return f"DEFER:unknown verb {verb}"


def triage_card(card: dict, ref: str, budget: list[int]) -> tuple[list, list]:
    """(acted, notes) — executes at most one verb per card per pass."""
    reqs = pending(card)
    if not reqs:
        return [], []
    a = _act(card)
    # busy = a dispatch is claimed/in flight — verbs defer rather than
    # race the runner. 'queued' is NOT busy: a hold/close answer disarms
    # it (the answer IS the triage), matching the board buttons.
    busy = a.get("status") in ("starting", "running")
    noops, verbs, unmapped = [], {}, []
    for r in reqs:
        act, why = classify(r)
        if act is None:
            unmapped.append(r)
        elif act == "none":
            noops.append((r, why))
        else:
            verbs.setdefault(act, []).append((r, why))
    acted, notes = [], []

    def stamp(rs, verb, note_extra=""):
        for r, _why in rs:
            r["executed"] = f"{ref} {verb}"
            acted.append(str(r.get("id") or "ask"))
        if note_extra:
            notes.append(note_extra)

    for r, why in noops:  # resolution receipts — always safe to stamp
        rid = str(r.get("id") or "")
        if rid.startswith(SPEC_COMPOSE_PREFIX) \
                and not str(card.get("spec") or "").strip():
            # spec-compose verify (consume-gap): 'spec-written' resolves
            # the ask ONLY when spec: is verifiably non-empty — the
            # 2026-12-12 mcp-devin-lane-coverage stamp closed the ask
            # on an empty spec and the card re-armed spec-less. Left
            # unexecuted, consume_deadletters auto-composes spec: from
            # the inlined answers and re-arms on this same pass.
            notes.append(
                f"answer-sweep: '{_clean(r.get('answer'))[:60]}' leaves "
                f"{rid} unresolved — card spec: still empty "
                "(auto-compose owns it)")
            continue
        r["executed"] = f"{ref} none"
        acted.append(str(r.get("id") or "ask"))
        notes.append(f"answer-sweep: '{_clean(r.get('answer'))[:60]}' "
                     f"resolves {r.get('id')} — no board action ({why})")

    live = [v for v in verbs if v in ("queue", "retry", "close", "hold")]
    if len(live) > 1:
        notes.append(
            f"answer-sweep: conflicting answered verbs {live} — "
            "needs human triage")
    elif live:
        verb = live[0]
        if busy:
            # in flight — a 'queue' answer's intent is satisfied;
            # retry/close/hold wait for the session to finish
            if verb == "queue":
                stamp(verbs[verb], f"queue (already {a.get('status')})")
            else:
                notes.append(
                    f"answer-sweep: '{verb}' deferred — action already "
                    f"{a.get('status')}")
        elif a.get("status") == "queued" and verb == "queue":
            stamp(verbs[verb], "queue (already queued)")
        elif budget[0] <= 0:
            notes.append(f"answer-sweep: '{verb}' deferred — "
                         "ANSWER_SWEEP_MAX reached")
        else:
            out = apply_verb(card, verb)
            if out.startswith("DEFER:"):
                notes.append(f"answer-sweep: '{verb}' deferred — "
                             f"{out[6:]}")
            else:
                stamp(verbs[verb], verb)
                notes.append(f"answer-sweep: executed "
                             f"'{_clean(verbs[verb][0][0].get('answer'))[:60]}'"
                             f" -> {out}")
                budget[0] -= 1
    if unmapped and (acted or notes):
        notes.append(f"answer-sweep: {len(unmapped)} answered request(s) "
                     "still unmapped — stays flagged")
    return acted, notes


def card_needs_triage(card: dict) -> bool:
    """awaiting_action should persist while an answered request is still
    unexecuted (unmapped answers included — they ARE the triage). The
    flag is meaningless on done/lab cards — cleared there."""
    if card.get("column") in ("done", "lab"):
        return False
    return bool(pending(card))


def main(cards=None) -> int:
    dry = "--dry-run" in sys.argv
    ref = today()
    report = []
    # pass 1 (unlocked): cards with answers to execute OR an
    # awaiting_action flag to heal (pre-flag answers still count)
    cands = []
    if cards is not None:
        for card in cards:
            cid = card.get("id")
            if not cid: continue
            p = CARD_DIR / f"{cid}.yml"
            if card.get("awaiting_action") or (
                    card.get("column") not in ("done", "lab")
                    and pending(card)):
                cands.append((p, cid))
    else:
        for p in sorted(CARD_DIR.glob("*.yml")):
            try:
                card = yaml.safe_load(p.read_text()) or {}
            except Exception:
                continue
            if card.get("awaiting_action") or (
                    card.get("column") not in ("done", "lab")
                    and pending(card)):
                cands.append((p, card.get("id") or p.stem))
    if not cands:
        print("answer-sweep: no answered requests awaiting triage")
        return 0
    if dry:
        for p, cid in cands:
            card = yaml.safe_load(p.read_text()) or {}
            if card.get("column") in ("done", "lab"):
                if card.get("awaiting_action"):
                    print(f"  {cid}: done/lab — would clear stale flag")
                continue
            reqs = pending(card)
            kinds = [(str(r.get("id")), classify(r)) for r in reqs]
            flag = "" if card.get("awaiting_action") else " +flag"
            compose = " +spec-compose" if spec_compose_ready(card) else ""
            consume = " +consume" if deadletter_ready(card) else ""
            print(f"  {cid}: " + "; ".join(
                f"{rid}={act or 'unmapped'} ({why})"
                for rid, (act, why) in kinds) + flag + compose + consume)
        print(f"answer-sweep: dry-run — {len(cands)} card(s) with "
              "answered requests")
        return 0

    budget = [MAX_ACTS]
    with LOCK.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        for p, cid in cands:
            try:
                card = yaml.safe_load(p.read_text()) or {}
            except Exception:
                continue
            if card.get("column") in ("done", "lab"):
                acted, notes = [], []  # flag hygiene only on done/lab
            else:
                acted, notes = triage_card(card, ref, budget)
                # consume-gap phase 2: dead-letter answers ARE the
                # marching orders — compose spec: if needed and re-arm
                # through the standard queue guards. Skipped when this
                # pass just executed a 'hold' (a same-tick hold must
                # not be overridden by the consume re-arm).
                held_now = any(
                    str(r.get("executed") or "") == f"{ref} hold"
                    for r in _all_asks(card))
                if deadletter_ready(card) and not held_now:
                    notes += consume_deadletters(card, ref, budget)
                    acted += [str(r.get("id") or "ask")
                              for r in _all_asks(card)
                              if str(r.get("executed") or "")
                              == f"{ref} consume"]
                # KNB-0180 option 2 phase 1 fallback: all asks resolved +
                # awaiting_action + unarmed dispatch + no spec -> raise
                # the single consolidated spec-compose request. Raise
                # only — never arms dispatch (the consume path owns
                # arming now; this covers the degenerate compose-
                # produced-nothing case).
                if spec_compose_ready(card):
                    rid = raise_spec_compose(card, ref)
                    if rid:
                        notes.append(
                            f"answer-sweep: raised {rid} — all asks "
                            "answered, dispatch card has no spec and "
                            "auto-compose produced nothing; spec "
                            "composition stays human (phase 1 fallback)")
            # deferred-verb notes repeat every tick — dedup against the
            # card's recent comms so a held card doesn't spam the log
            recent = {str(m.get("text")) for m in
                      (card.get("comms") or [])[-8:]}
            fresh = [n for n in notes if n not in recent]
            needs = card_needs_triage(card)
            flag_flip = bool(card.get("awaiting_action")) != needs
            if not acted and not fresh and not flag_flip:
                continue
            if needs:
                card["awaiting_action"] = True
            else:
                card.pop("awaiting_action", None)
            for n in fresh:
                comms_add(card, "chaba", n)
            card["updated"] = now()
            card_io.atomic_dump_card(p, card)
            report.append(f"{cid} ({len(acted)} executed)")
    print("answer-sweep: "
          + (f"{len(report)} card(s) triaged: {', '.join(report)}"
             if report else "answers still unmapped — none executable"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
