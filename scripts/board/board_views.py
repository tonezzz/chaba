#!/usr/bin/env python3
"""board_views — canonical computed board views for agent surfaces.

Phase 2 of tool federation (card nesttools-phase2-thin-adapter, design
docs/kb/agent-tool-federation.md): the ada-ocb bridge (ada-voice
opencode/ada_mcp.py) used to reimplement card resolution, ranking,
sweep classification, workflow gates and staged-envelope building
locally. Those views now live HERE, behind board-api's read doors
(GET /board/*), so every agent lane shares ONE implementation.

Functions take already-loaded payloads (cards list, queue_view() dict)
so board-api stays the only card-YAML reader; nothing here mutates
board state. Envelope/profile policy is sourced from the canonical
profile specs (evals/opencode-lane/profiles/<id>/profile.yml) — the
same files the runner validates against at claim time; the runner
remains the admission authority (fail-closed on drift).
"""
from __future__ import annotations

import os
import re
import secrets
import sys
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

REPO = Path(__file__).resolve().parent.parent.parent
PROFILES_DIR = REPO / "evals" / "opencode-lane" / "profiles"

sys.path.insert(0, str(Path(__file__).resolve().parent))

# card-pick.py / card-context.py carry hyphens — importlib resolves
# them by filename.
card_pick = import_module("card-pick")  # noqa: E402
card_context = import_module("card-context")  # noqa: E402


# ---------------------------------------------------------------- gates

RISK_TERMS = (
    "deploy", "deployment", "production", "credential", "secret", "delete", "destructive",
    "database", "install", "systemd", "service", "origin", "restore",
    "timer", "rollout", "video", "render", "gpu", "mlx", "media",
    "rerender", "prune", "compact", "wp", "wordpress", "upsert",
)
NEGATION_RE = re.compile(
    r"\b(?:no|not|never|without|do\s+not|does\s+not|must\s+not|"
    r"blocked|prohibited|forbidden)\b[^.!?]{0,80}$",
    re.I,
)


def positive_risk_terms(text: str) -> list[str]:
    """Find affirmative risk terms while ignoring nearby prohibitions."""
    found = []
    lower = text.lower()
    for term in RISK_TERMS:
        for match in re.finditer(rf"\b{re.escape(term)}\b", lower):
            prefix = lower[max(0, match.start() - 100):match.start()]
            if not NEGATION_RE.search(prefix):
                found.append(term)
                break
    return found


def card_text(card: dict[str, Any]) -> str:
    return " ".join(
        str(card.get(k) or "")
        for k in ("title", "brief", "spec")
    ).lower()


def safe_card(card: dict[str, Any]) -> dict[str, Any]:
    """The agent-facing card shape — useful fields, bounded comms tail."""
    comms = card.get("comms") or []
    return {
        "id": card.get("id"),
        "ref": card.get("ref"),
        "title": card.get("title"),
        "column": card.get("column"),
        "priority": card.get("priority"),
        "updated": card.get("updated"),
        "brief": card.get("brief"),
        "spec": card.get("spec"),
        "action": card.get("action") if isinstance(card.get("action"), dict) else {},
        "requests": card.get("requests") or [],
        "comms_tail": comms[-5:],
        "comms_total": (
            card["comms_total"] if "comms_total" in card else len(comms)
        ),
    }


# ------------------------------------------------------- card resolution

_CARD_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by",
    "can", "could", "did", "do", "does", "for", "from", "had", "has",
    "have", "how", "i", "if", "in", "into", "is", "it", "its", "me",
    "my", "no", "not", "of", "on", "or", "our", "please", "should",
    "the", "their", "them", "then", "there", "these", "they", "this",
    "to", "too", "up", "us", "was", "we", "were", "what", "when",
    "where", "which", "who", "why", "will", "with", "would", "you",
    "your", "about", "after", "again", "all", "also", "any", "because",
    "before", "being", "between", "both", "each", "few", "get", "got",
    "just", "like", "more", "most", "now", "off", "one", "only",
    "other", "out", "over", "own", "same", "some", "such", "than",
    "that", "card", "cards", "status", "project",
})


def _card_aliases(card: dict[str, Any]) -> set[str]:
    raw = card.get("aliases") or []
    if isinstance(raw, str):
        raw = [raw]
    return {str(a).strip().lower() for a in raw if str(a).strip()}


def _card_text(card: dict[str, Any]) -> str:
    return " ".join(
        str(card.get(k) or "")
        for k in ("id", "ref", "title", "brief", "spec")
    ).lower()


def _reference_tokens(reference: str) -> list[str]:
    return [
        t for t in re.findall(r"[a-z0-9]+", reference.lower())
        if len(t) > 1 and t not in _CARD_STOPWORDS
    ]


def _ambiguity_error(reference: str, matches: list[dict[str, Any]]) -> LookupError:
    options = "; ".join(
        f"{c.get('ref') or c.get('id')} ({c.get('title')})"
        for c in matches[:5]
    )
    return LookupError(
        f"card reference {reference!r} matched {len(matches)} cards: {options}"
    )


def resolve_card(reference: str, cards: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve a card by exact id/ref/alias, title substring, then scored
    natural-language token overlap. Ambiguous matches list candidates.

    Server-side the caller already holds the full card set, so this is
    the same four-stage resolution the bridge used to run over three
    board-api reads — now ONE canonical implementation for every lane.
    """
    needle = (reference or "").strip().lower()
    if not needle:
        raise ValueError("card reference is required")

    def ids(row: dict[str, Any]) -> set[str]:
        return {str(row.get("id", "")).lower(), str(row.get("ref", "")).lower()}

    exact = [c for c in cards if needle in ids(c)]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise _ambiguity_error(reference, exact)

    exact = [
        c for c in cards
        if needle in ids(c) or needle in _card_aliases(c)
    ]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise _ambiguity_error(reference, exact)

    titled = [
        c for c in cards
        if needle in str(c.get("title", "")).lower()
    ]
    if len(titled) == 1:
        return titled[0]
    if len(titled) > 1:
        raise _ambiguity_error(reference, titled)

    tokens = _reference_tokens(reference)
    if tokens:
        scored = []
        for c in cards:
            haystack = _card_text(c)
            hits = sum(
                1 for t in tokens
                if re.search(rf"\b{re.escape(t)}\b", haystack)
            )
            if hits:
                scored.append((hits, c))
        if scored:
            best = max(hits for hits, _ in scored)
            tops = [c for hits, c in scored if hits == best]
            if len(tops) == 1:
                return tops[0]
            raise _ambiguity_error(reference, tops)

    raise LookupError(f"no board card matched {reference!r}")


# ------------------------------------------------------------- next card

def _card_action(card: dict[str, Any]) -> dict[str, Any]:
    action = card.get("action")
    return action if isinstance(action, dict) else {}


def rank_next_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank safe, actionable backlog cards without mutating board state."""
    priority_points = {"high": 30, "medium": 20, "low": 10}
    safe_terms = ("test", "docs", "schema", "readonly", "read-only", "report", "opencode", "ada")
    ranked = []
    for card in cards:
        action = _card_action(card)
        status = str(action.get("status") or "").lower()
        if status in {"done", "running", "claimed", "idle", "held", "failed"}:
            continue
        if str(card.get("column") or "").lower() != "backlog":
            continue
        if not (card.get("brief") or card.get("spec")):
            continue
        card_id = str(card.get("id") or "")
        card_ref = card.get("ref")
        if not card_ref:
            continue
        title = str(card.get("title") or "")
        if title.lower().startswith("scenario fixture"):
            continue
        # Automated health/CMS cards need triage, not direct Ada/OpenCode
        # execution. Require a durable human-facing ref before recommending.
        if not card_ref and (
            card_id.startswith("cms-auto-") or card_id.startswith("audit-auto-")
        ):
            continue
        text = card_text(card)
        score = priority_points.get(str(card.get("priority") or "").lower(), 0)
        reasons = []
        blockers = []
        if score:
            reasons.append(f"priority={card.get('priority')}")
        if len(str(card.get("brief") or card.get("spec") or "")) >= 80:
            score += 15
            reasons.append("self-contained brief")
        if any(term in text for term in ("test", "verify", "schema", "docs")):
            score += 15
            reasons.append("checkable artifact/test shape")
        if any(term in text for term in safe_terms):
            score += 5
            reasons.append("fits bounded Ada/OpenCode lane")
        if positive_risk_terms(text):
            score -= 35
            blockers.append("risk keyword requires human/policy gate")
        if any(term in text for term in ("fixed", "completed", "closed", "already resolved")):
            score -= 50
            blockers.append("title suggests the work may already be resolved; verify before selecting")
        if card.get("requests"):
            score -= 25
            blockers.append("open decision/request")
        if str(action.get("type") or "").lower() == "manual":
            score -= 15
            blockers.append("manual action, not dispatchable")
        if not card.get("brief"):
            score -= 10
            blockers.append("thin brief")
        ranked.append({
            "id": card_id,
            "ref": card_ref,
            "selection_value": card_ref or card_id,
            "title": card.get("title"),
            "priority": card.get("priority"),
            "score": score,
            "reasons": reasons,
            "blockers": blockers,
            "recommended_command": f"/ada preflight {card_ref or card_id}",
        })
    ordered = sorted(ranked, key=lambda x: (-x["score"], str(x.get("ref") or x["id"])))
    safe = [candidate for candidate in ordered if not candidate["blockers"]]
    return (safe or ordered)[:5]


def backlog_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in cards if str(c.get("column") or "") == "backlog"]


# ------------------------------------------------------------ card pick

PICK_STRATEGIES = ("sweep", "high-value", "stale", "queue")


def pick_cards(cards: list[dict[str, Any]], strategy: str,
               days: int, limit: int) -> list[dict[str, Any]]:
    """Score actionable cards for one strategy; returns best-first rows.

    Delegates to the canonical card-pick module (same code the CLI
    uses) and annotates manual-action picks human-only.
    """
    now = datetime.now(timezone.utc)
    rows = []
    for card, why in card_pick.pick(cards, strategy, days, now):
        entry = {"card": safe_card(card), "why": why}
        if strategy == "queue" and card_pick.is_manual_action(card):
            entry["human_only"] = True
            entry["dispatchable"] = False
        rows.append(entry)
        if len(rows) >= limit:
            break
    return rows


# ------------------------------------------------------------ attention

def _open_requests(card: dict[str, Any]) -> list:
    return [r for r in (card.get("requests") or [])
            if isinstance(r, dict) and r.get("status") != "answered"]


def attention(cards: list[dict[str, Any]], oldest: int = 5) -> dict[str, Any]:
    """What needs Tony: cards with unanswered requests + N oldest backlog."""
    pending = []
    for c in backlog_cards(cards):
        open_reqs = _open_requests(c)
        if open_reqs:
            pending.append({
                "id": c.get("id"), "ref": c.get("ref"), "title": c.get("title"),
                "column": c.get("column"), "priority": c.get("priority"),
                "requests": [{"id": r.get("id"), "ask": r.get("ask"),
                              "options": r.get("options") or [],
                              "suggested": r.get("suggested")} for r in open_reqs],
            })
    backlog = backlog_cards(cards)
    backlog.sort(key=lambda c: str(c.get("updated") or ""))
    oldest_cards = [{
        "id": c.get("id"), "ref": c.get("ref"), "title": c.get("title"),
        "priority": c.get("priority"), "updated": c.get("updated"),
        "action": c.get("action"),
    } for c in backlog[:max(0, int(oldest))]]
    return {
        "ok": True, "operation": "attention",
        "pending_requests": pending,
        "oldest_backlog": oldest_cards,
        "next": "present each pending request as a native question; answers go through ada_respond",
        "mutations": [],
    }


# ------------------------------------------------------------ needs-you
#
# Canonical "Needs Tony" item stream — server-side port of the board2
# needs-you band (render-board2.py nyItems/nyItemHtml, card
# board2-needs-you-parity). One computation feeds the standalone
# apps/needs-you page, the chaba-phone native module and any future
# surface, so the row kinds can't drift between clients.

_NY_INFLIGHT = {"queued", "running", "claimed", "starting",
                "verifying", "stalled"}
_NY_TRUST_RE = re.compile(
    r"verif|auto-merged|merged into|confirm|works|lgtm|tested|checks out|"
    r"(?<!not )(?<!n't )pushed\b[^.\n]{0,60}\b(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b",
    re.I,
)
_NY_REVIEW_RE = re.compile(r"(?:->|→|—|–)\s*review\b", re.I)
_BANGKOK = ZoneInfo("Asia/Bangkok")


def _ny_ts_of(raw: Any) -> float | None:
    """board2 tsOf(): 'YYYY-MM-DD[ HH:MM]' read as Asia/Bangkok -> epoch s."""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?",
                 str(raw or ""))
    if not m:
        return None
    try:
        dt = datetime.strptime(
            m.group(1) + " " + (m.group(2) or "00:00"),
            "%Y-%m-%d %H:%M").replace(tzinfo=_BANGKOK)
    except ValueError:
        return None
    return dt.timestamp()


def _ny_ask_of(card: dict[str, Any]) -> dict[str, Any] | None:
    a = card.get("ask")
    if isinstance(a, dict):
        return a
    if a:
        return {"question": str(a)}
    return None


def _ny_ask_open(card: dict[str, Any]) -> bool:
    a = _ny_ask_of(card)
    return bool(a and a.get("question") and a.get("status") != "answered")


def _ny_is_verified(card: dict[str, Any]) -> bool:
    v = (card.get("action") or {}).get("verified")
    if v is not None:
        return v is True or v == "true"
    return any(_NY_TRUST_RE.search(str(m.get("text") or ""))
               for m in (card.get("comms") or [])
               if isinstance(m, dict))


def _ny_review_since(card: dict[str, Any]) -> float | None:
    t = _ny_ts_of(card.get("updated"))
    for m in card.get("comms") or []:
        if isinstance(m, dict) and _NY_REVIEW_RE.search(str(m.get("text") or "")):
            d = _ny_ts_of(m.get("at"))
            if d is not None:
                t = d
    if t is None:
        stamps = [_ny_ts_of(m.get("at")) for m in (card.get("comms") or [])
                  if isinstance(m, dict)]
        stamps = [s for s in stamps if s is not None]
        if stamps:
            t = max(stamps)
    return t


def _ny_wait_info(action: dict[str, Any]) -> dict[str, Any]:
    """Port of board2 waitInfoAct(): owner/reason/next per wait kind."""
    action = action or {}
    ex = action.get("executor") or ""
    ln = action.get("lane") or ""
    t = action.get("type") or "dispatch"
    if ex == "manual" or ln == "manual" or t == "manual":
        reason = ("action.executor=manual" if ex == "manual"
                  else "action.lane=manual" if ln == "manual"
                  else "action.type=manual")
        return {"kind": "human", "owner": "tony",
                "reason": reason + " — Tony's hands, not runner-dispatchable",
                "next": "human decision — do it manually, then close or re-spec"}
    if t not in ("dispatch", "container", "script"):
        return {"kind": "unserved", "owner": "chaba",
                "reason": f"action.type={t} has no unattended executor",
                "next": "fix action.type/executor/lane or declare a served lane"}
    return {"kind": "triage", "owner": "tony",
            "reason": "flagged awaiting_action — needs triage",
            "next": "queue it, spec+arm an action, or close"}


def _ny_action_view(action: dict[str, Any] | None) -> dict[str, Any]:
    """Compact action projection — everything actBtnsHtml needs."""
    a = action or {}
    if not isinstance(a, dict):
        return {}
    return {k: a.get(k) for k in (
        "status", "type", "executor", "lane", "target_host", "task_id",
        "attempts", "result", "verified", "button", "queued_at",
        "last_failure", "model", "runner") if a.get(k) is not None}


def _ny_card_view(card: dict[str, Any]) -> dict[str, Any]:
    return {k: card.get(k) for k in (
        "id", "ref", "title", "column", "priority", "updated")
        if card.get(k) is not None}


def needs_you(cards: list[dict[str, Any]]) -> dict[str, Any]:
    """Every open decision/wait/failure across ALL columns, canonical row
    kinds matching board2's needs-you band. Read-only; writes still go
    through /respond /action /comment."""
    now = datetime.now(_BANGKOK).timestamp()
    items: list[dict[str, Any]] = []
    covered: set[str] = set()
    for c in cards:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "")
        card_view = _ny_card_view(c)
        action = c.get("action") if isinstance(c.get("action"), dict) else {}
        col = str(c.get("column") or "backlog")

        for r in c.get("requests") or []:
            if not isinstance(r, dict):
                continue
            if r.get("status") != "answered":
                items.append({
                    "kind": "request", "card": card_view,
                    "request": {k: r.get(k) for k in (
                        "id", "ask", "options", "suggested", "status",
                        "answer") if r.get(k) is not None},
                    "action": _ny_action_view(action),
                })
                covered.add(cid)
        ask = _ny_ask_of(c)
        if ask and ask.get("question") and ask.get("status") != "answered":
            items.append({
                "kind": "ask", "card": card_view, "ask": ask,
                "action": _ny_action_view(action),
            })
            covered.add(cid)

        inflight = (action.get("status") or "") in _NY_INFLIGHT
        if c.get("awaiting_action") and col != "done" and not inflight \
                and cid not in covered:
            w = _ny_wait_info(action)
            dispatchable = (w["kind"] == "triage" and bool(action.get("type"))
                            and (action.get("status") or "")
                            not in ("queued", "running"))
            items.append({
                "kind": "wait", "card": card_view,
                "wait": {**w, "dispatchable": dispatchable},
                "action": _ny_action_view(action),
            })

        if col == "review":
            t = _ny_review_since(c)
            if not _ny_is_verified(c) and t is not None \
                    and now - t > 24 * 3600:
                items.append({
                    "kind": "stale-review", "card": card_view,
                    "stale_hours": round((now - t) / 3600),
                    "verified": _ny_is_verified(c),
                    "action": _ny_action_view(action),
                })
        if col == "doing":
            claim = c.get("claim") if isinstance(c.get("claim"), dict) else {}
            cs = _ny_ts_of(claim.get("since"))
            if cs is not None and now - cs > 72 * 3600:
                items.append({
                    "kind": "stale-claim", "card": card_view,
                    "stale_hours": round((now - cs) / 3600),
                    "claim_since": claim.get("since"),
                    "action": _ny_action_view(action),
                })
        st = action.get("status")
        if st in ("failed", "error"):
            items.append({
                "kind": "failed", "card": card_view,
                "action": _ny_action_view(action),
            })
    return {
        "ok": True, "operation": "needs-you",
        "items": items,
        "count": len(items),
        "generated": datetime.now(_BANGKOK).strftime("%Y-%m-%d %H:%M"),
        "next": "answer via POST /respond {id, request_id|option|text}; "
                "actions via POST /action {id, do}; verify via /comment",
        "mutations": [],
    }


# ---------------------------------------------------------------- sweep

_SWEEP_CARD_COLUMNS = ("doing",)


def _sweep_now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Bangkok"))


def _sweep_age_hours(card: dict[str, Any], now: datetime) -> float | None:
    raw = str(card.get("updated") or card.get("created") or "")
    for fmt, length in (
        ("%Y-%m-%d %H:%M", 16),
        ("%Y-%m-%dT%H:%M:%S", 19),
        ("%Y-%m-%d", 10),
    ):
        try:
            updated = datetime.strptime(raw[:length], fmt).replace(
                tzinfo=ZoneInfo("Asia/Bangkok"))
            return max(0.0, (now - updated).total_seconds() / 3600)
        except ValueError:
            continue
    return None


def _sweep_failure_class(result: str) -> tuple[str, str]:
    lower = result.lower()
    if "lane_envelope" in lower or "unstaged dispatch is held" in lower:
        return (
            "admission_blocked",
            "stage the declared lane envelope before retrying",
        )
    if "failed_precondition" in lower:
        return (
            "executor_precondition",
            "inspect the executor/account gate; do not blind-retry",
        )
    if "exit=" in lower or "failed with result" in lower:
        return (
            "runner_failed",
            "inspect the worktree/artifact before deciding whether to resume",
        )
    return (
        "failure_needs_review",
        "inspect the card and its linked artifacts before taking action",
    )


def _request_open(request: Any) -> bool:
    """Non-dict request rows count as open (conservative)."""
    if not isinstance(request, dict):
        return True
    return request.get("status") not in ("answered", "closed")


def _sweep_active_ids(queue: dict[str, Any]) -> set[str]:
    active_ids: set[str] = set()
    for row in queue.get("claimed", []):
        if isinstance(row, dict) and row.get("id"):
            active_ids.add(str(row["id"]))
    for host in (queue.get("hosts") or {}).values():
        if not isinstance(host, dict):
            continue
        for row in host.get("active", []):
            if isinstance(row, dict) and row.get("id"):
                active_ids.add(str(row["id"]))
    return active_ids


def _sweep_item(
    card: dict[str, Any],
    active_ids: set[str],
    window_hours: int,
    now: datetime,
) -> dict[str, Any] | None:
    action = _card_action(card)
    status = str(action.get("status") or card.get("action_status") or "").lower()
    age = _sweep_age_hours(card, now)
    is_active = str(card.get("id") or "") in active_ids
    request_rows = card.get("requests")
    if not isinstance(request_rows, list):
        request_rows = [request_rows] if request_rows else []
    open_requests = [
        request for request in request_rows
        if _request_open(request)
    ]
    category = ""
    next_step = ""
    failure_class = ""

    if status in ("running", "claimed"):
        if not is_active:
            category = "active_missing_from_queue"
            next_step = "reconcile the runner unit before changing the card"
        elif age is not None and age >= window_hours:
            category = "long_running_but_active"
            next_step = "verify live progress; do not interrupt an active runner"
        else:
            return None
    elif status == "failed":
        failure_class, next_step = _sweep_failure_class(
            str(action.get("result") or action.get("last_failure") or ""))
        category = f"failed_{failure_class}"
    elif status == "done" and card.get("column") == "doing":
        category = "done_still_in_doing"
        next_step = "verify the declared artifact, then move to review"
    elif status == "queued":
        if not is_active:
            category = "queued_missing_from_queue"
            next_step = "check queue eligibility and runner verdicts"
        else:
            return None
    elif card.get("column") == "doing" and age is not None and age >= window_hours:
        category = "stale_doing_without_active_action"
        next_step = "inspect current work before re-queueing or moving"
    elif open_requests:
        category = "awaiting_human"
        next_step = "resolve the existing card request before dispatch or closeout"
    else:
        return None

    if open_requests and status not in ("running", "claimed"):
        next_step += "; do not re-queue until answered"

    return {
        "id": str(card.get("id") or "")[:120],
        "ref": str(card.get("ref") or "")[:32],
        "title": str(card.get("title") or "")[:160],
        "column": str(card.get("column") or "")[:24],
        "action_status": status or "none",
        "action_type": str(action.get("type") or "")[:32],
        "updated": str(card.get("updated") or "")[:32],
        "age_hours": round(age, 1) if age is not None else None,
        "time_bucket": (
            "stale" if age is not None and age >= window_hours else "recent"
        ),
        "runner": str(action.get("runner") or "")[:80],
        "category": category,
        "failure_class": failure_class or None,
        "failure_noted_at": (
            action.get("sweep", {}).get("failed_noted")
            if isinstance(action.get("sweep"), dict) else None
        ),
        "open_request_count": len(open_requests),
        "active_in_queue": is_active,
        "next_safe_step": next_step,
    }


def _sweep_queue_items(queue: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for card in queue.get("queued", []):
        if not isinstance(card, dict):
            continue
        action = _card_action(card)
        blocked = card.get("blocked")
        blocked = blocked if isinstance(blocked, dict) else {}
        manual = (
            str(action.get("type") or "").lower() == "manual"
            or any("unknown type 'manual'" in str(v).lower()
                   for v in blocked.values())
        )
        if not manual and card.get("eligible"):
            continue
        items.append({
            "id": str(card.get("id") or "")[:120],
            "ref": str(card.get("ref") or "")[:32],
            "title": str(card.get("title") or "")[:160],
            "column": str(card.get("column") or "backlog")[:24],
            "action_status": "queued",
            "action_type": str(action.get("type") or "")[:32],
            "category": "manual_only" if manual else "queued_blocked",
            "blocked_hosts": list(blocked.keys())[:20],
            "next_safe_step": (
                "keep manual or define a supported executor; do not dispatch"
                if manual else
                "inspect runner verdicts; do not re-queue blindly"
            ),
        })
    return items


def _sweep_active_items(queue: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    host_active: dict[str, dict[str, Any]] = {}
    for host_name, host in (queue.get("hosts") or {}).items():
        if not isinstance(host, dict):
            continue
        for row in host.get("active", []):
            if isinstance(row, dict) and row.get("id"):
                active_row = dict(row)
                active_row.setdefault("host", host_name)
                host_active[str(row["id"])] = active_row

    for row in queue.get("claimed", []):
        if not isinstance(row, dict) or not row.get("id"):
            continue
        card_id = str(row["id"])
        host_row = host_active.pop(card_id, None)
        status = str(row.get("status") or "").lower()
        confirmed_active = bool(host_row) or (
            bool(row.get("unit")) and status in ("running", "claimed")
        )
        evidence = {**row, **(host_row or {})}
        items.append({
            "id": card_id[:120],
            "ref": str(evidence.get("ref") or "")[:32],
            "title": str(evidence.get("title") or "")[:160],
            "host": str(evidence.get("host") or "")[:80],
            "unit": str(evidence.get("unit") or "")[:160],
            "started_at": evidence.get("at"),
            "status": str(evidence.get("status") or row.get("status") or "claimed")[:24],
            "category": (
                "active_in_queue" if confirmed_active else "claim_without_active_unit"
            ),
            "next_safe_step": (
                "leave running; inspect only if progress stalls"
                if confirmed_active else
                "reconcile the claim/start state; no active unit is reported"
            ),
        })
    for card_id, row in host_active.items():
        items.append({
            "id": card_id[:120],
            "ref": str(row.get("ref") or "")[:32],
            "title": str(row.get("title") or "")[:160],
            "host": str(row.get("host") or "")[:80],
            "unit": str(row.get("unit") or "")[:160],
            "started_at": row.get("at"),
            "status": str(row.get("status") or "running")[:24],
            "category": "active_in_queue",
            "next_safe_step": "leave running; inspect only if progress stalls",
        })
    return items


def kanban_sweep(queue: dict[str, Any], doing_cards: list[dict[str, Any]],
                 window_hours: int = 24, limit: int = 50) -> dict[str, Any]:
    """Read-only, evidence-first snapshot of stuck Kanban work.

    `queue` is board-api's queue_view() payload; `doing_cards` is the
    doing-column card list. Never changes cards, retries jobs, contacts
    providers, or inspects host services.
    """
    hours = max(1, min(int(window_hours), 168))
    cap = max(1, min(int(limit), 100))
    if (
        not isinstance(queue, dict)
        or not isinstance(queue.get("queued"), list)
        or not isinstance(queue.get("claimed"), list)
        or not isinstance(queue.get("hosts"), dict)
    ):
        raise ValueError("board-api /queue response has an invalid shape")

    now = _sweep_now()
    active_ids = _sweep_active_ids(queue)
    items = _sweep_queue_items(queue)
    for card in doing_cards:
        if isinstance(card, dict):
            item = _sweep_item(card, active_ids, hours, now)
            if item:
                items.append(item)
    items.sort(key=lambda item: (
        0 if item["category"].startswith("failed_") else 1,
        -(item.get("age_hours") or 0),
    ))
    total = len(items)
    hosts = queue["hosts"]
    active_items = _sweep_active_items(queue)
    category_counts: dict[str, int] = {}
    for item in items:
        category = item["category"]
        category_counts[category] = category_counts.get(category, 0) + 1
    return {
        "ok": True,
        "operation": "kanban-sweep",
        "snapshot_at": now.isoformat(timespec="seconds"),
        "window_hours": hours,
        "queue": {
            "queued": len(queue["queued"]),
            "claimed": len(queue["claimed"]),
            "fresh_hosts": sum(
                1 for h in hosts.values()
                if isinstance(h, dict) and not h.get("stale", True)
            ),
            "stale_hosts": sum(
                1 for h in hosts.values()
                if isinstance(h, dict) and h.get("stale", True)
            ),
        },
        "counts": {
            "attention_items": total,
            "returned": min(total, cap),
            "truncated": total > cap,
            "by_category": category_counts,
        },
        "doing_cards_scanned": len(doing_cards),
        "doing_cards_total": len(doing_cards),
        "source_truncated": False,
        "items": items[:cap],
        "active": active_items[:cap],
        "active_count": sum(
            1 for item in active_items if item["category"] == "active_in_queue"
        ),
        "active_truncated": len(active_items) > cap,
        "mutations_performed": [],
        "next_safe_action": (
            "inspect each item against its artifact; use board-api only "
            "after a human-approved decision"
        ),
    }


# -------------------------------------------------------------- context

def card_context_pack(card: dict[str, Any], repo: Path,
                      max_files: int = 8, head: int = 40) -> str:
    """Markdown work pack via the canonical card-context module."""
    return card_context.build(card, repo, max_files, head)


# ------------------------------------------------------------ plan family

def build_plan(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": True,
        "operation": "plan",
        "card": safe_card(card),
        "recommended_stages": [
            "read current board, repo, executor, and artifact contracts",
            "define canonical job-envelope schema and lifecycle transitions",
            "define result bundle and independent verifier contract",
            "write tests and examples without changing live services",
            "review with an independent executor before implementation",
        ],
        "allowed_scope": ["planning", "schema", "documentation", "tests", "examples"],
        "blocked_without_approval": ["live service changes", "credentials", "merge", "deploy", "self-modifying Ada runtime"],
        "next_safe_action": "produce a design artifact and acceptance checklist",
    }


def build_handoff_preview(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "operation": "handoff-preview",
        "card": {"id": card.get("id"), "ref": card.get("ref"), "title": card.get("title")},
        "envelope": {
            "card_id": card.get("id"),
            "task_class": "bounded development",
            "objective": card.get("brief"),
            "requirements": ["preserve board truth", "use an isolated worktree", "produce durable artifacts"],
            "executor": "devin-or-opencode-after-review",
            "allowed_paths": ["design docs", "schema", "tests", "examples"],
            "verify": ["schema validation", "unit tests", "independent review"],
            "approval_required": ["dispatch", "merge", "deploy", "self-modification"],
            "timeout_s": 900,
        },
        "mutations_performed": [],
        "next_safe_action": "review this preview, then explicitly dispatch through the board workflow",
    }


READ_ONLY_PROFILES = {"ops-readonly", "ssot-research", "mddb-sequence",
                      "storage-dryrun", "ops-bounded-run",
                      "ops-bounded-report"}


def _resolved_verifier(action: dict[str, Any]) -> str | None:
    """Resolve a verifier from an explicit card field or a trusted profile."""
    explicit = action.get("verify") or action.get("verifier")
    if explicit:
        return str(explicit)
    profile = str(action.get("agent_profile") or action.get("profile") or "").strip()
    if action.get("executor") == "opencode" and profile in READ_ONLY_PROFILES:
        return f"profile:{profile}"
    return None


def start_check(card: dict[str, Any]) -> dict[str, Any]:
    """Start gates for one card — the server-side half of ada_start_check."""
    action = _card_action(card)
    risky = positive_risk_terms(card_text(card))
    gates = {
        "card_found": True,
        "backlog": card.get("column") == "backlog",
        "no_open_requests": not bool(card.get("requests")),
        "safe_scope": not bool(risky),
        "typed_dispatch_available": False,
    }
    return {
        "ok": all(gates.values()) and not risky,
        "operation": "start-check",
        "card": safe_card(card),
        "gates": gates,
        "risk_terms": risky,
        "executor": action.get("executor") or "not declared",
        "approval_required": True,
        "mutations_performed": [],
        "next_safe_action": (
            "typed dispatch is not wired; keep the card review-ready and "
            "do not dispatch from this tool"
        ),
    }


DISPATCH_REQUIRED = ("type", "repo", "executor", "model", "profile",
                     "target_host", "artifact")
DISPATCH_ALIASES = {"profile": ("profile", "agent_profile"),
                    "artifact": ("artifact", "output_artifact")}


def dispatch_missing(action: dict[str, Any]) -> list[str]:
    """Fields the dispatch envelope requires — shared by draft/stage."""
    missing = [f for f in DISPATCH_REQUIRED
               if not any(action.get(n)
                          for n in DISPATCH_ALIASES.get(f, (f,)))]
    if not _resolved_verifier(action):
        missing.append("verifier")
    return sorted(set(missing))


def _card_action_state(card: dict[str, Any]) -> tuple[str, str]:
    """(action.status, runner) — runner '' when the card is unclaimed."""
    a = _card_action(card)
    claim = card.get("claim") if isinstance(card.get("claim"), dict) else {}
    runner = str(a.get("runner") or claim.get("runner")
                 or claim.get("host") or "")
    return str(a.get("status") or "idle"), runner


def dispatch_check(card: dict[str, Any]) -> dict[str, Any]:
    """Validate the typed dispatch envelope without creating a job."""
    action = _card_action(card)
    missing = dispatch_missing(action)
    state, runner = _card_action_state(card)
    live = state in ("queued", "running")
    return {
        "ok": not missing,
        "operation": "dispatch-check",
        "card": {"id": card.get("id"), "ref": card.get("ref"), "title": card.get("title")},
        "required_fields": list(DISPATCH_REQUIRED) + ["verifier"],
        "missing_fields": missing,
        "action_status": state,
        "runner": runner or None,
        "blocked": live,
        "blocked_reason": ("card is claimed/running — do not queue "
                           "or re-stage until the attempt ends"
                           if live else None),
        "typed_dispatch_available": False,
        "approval_required": True,
        "mutations_performed": [],
        "envelope_tool": ("ada_envelope_draft" if missing else None),
        "next_safe_action": (
            "call ada_envelope_draft for the missing fields, review "
            "the payload, then ada_envelope_stage with confirmed=true "
            "after explicit approval; this check never mutates"
        ),
    }


def preflight(card: dict[str, Any]) -> dict[str, Any]:
    """All read-only gates once — one workflow receipt."""
    action = _card_action(card)
    risky = positive_risk_terms(card_text(card))
    start_gates = {
        "card_found": True,
        "backlog": card.get("column") == "backlog",
        "no_open_requests": not bool(card.get("requests")),
        "safe_scope": not bool(risky),
        "typed_dispatch_available": False,
    }
    required = ("type", "repo", "executor", "model", "profile", "target_host", "artifact")
    aliases = {"profile": ("profile", "agent_profile"), "artifact": ("artifact", "output_artifact")}
    missing = [
        field for field in required
        if not any(action.get(name) for name in aliases.get(field, (field,)))
    ]
    verifier = _resolved_verifier(action)
    if not verifier:
        missing.append("verifier")
    dispatch = {
        "ok": not missing,
        "required_fields": list(required) + ["verifier"],
        "missing_fields": sorted(set(missing)),
        "resolved_verifier": verifier,
        "typed_dispatch_available": False,
        "approval_required": True,
    }
    workflow_id = f"ada-preflight-{secrets.token_urlsafe(12)}"
    ready = all(start_gates.values()) and dispatch["ok"]
    plan_leg = build_plan(card)
    plan_leg["memory"] = {
        "deferred": True,
        "next_tool": "ada_memory_search",
        "reason": "fast plan path; memory is opt-in",
    }
    plan_leg["requires_native_followup"] = True
    plan_leg["next_menu"] = ["Handoff preview", "Choose another card", "Stop"]
    return {
        "ok": True,
        "operation": "preflight",
        "workflow_id": workflow_id,
        "card": safe_card(card),
        "plan": plan_leg,
        "handoff": build_handoff_preview(card),
        "start_check": {
            "ok": all(start_gates.values()),
            "gates": start_gates,
            "risk_terms": risky,
            "executor": action.get("executor") or "not declared",
        },
        "dispatch_check": dispatch,
        "ready_for_dispatch": ready,
        "mutations_performed": [],
        "requires_native_followup": True,
        "next_menu": (
            ["Approve dispatch", "Revise", "Stop"]
            if ready else ["Review preflight", "Revise", "Stop"]
        ),
        "next_safe_action": (
            "typed dispatch is not wired; review the receipt and stop"
            if not ready else "require explicit approval before dispatch"
        ),
    }


# ------------------------------------------- staged dispatch envelopes

# Mirrors runner-agent.S3_STAGED_PROFILES minus paid-frontier-report
# (the paid route needs action.paid_approved this door doesn't model —
# an envelope it staged would refuse at claim) and ops-remote-read
# (remote subject_host + mcp_debug bounds the door can't derive). The
# runner re-validates the envelope at claim (prepare_profile_dispatch
# + lint_envelope + check_envelope), so drift here fails closed, never
# misroutes. Profile SPECS below are loaded from the canonical
# profile.yml files, not mirrored.
STAGED_PROFILES = ("ops-readonly", "ssot-research", "storage-dryrun",
                   "doc-draft", "info-find", "mddb-sequence",
                   "gs-capture-eval", "ops-bounded-run",
                   "ops-bounded-report")
STAGED_TARGET_HOST = "idc02"
# lane_gate.STAGE_ORDER mirror — envelope stage is a FLOOR (OPS-2626):
# the door pins STAGED_STAGE when the profile declares it, else falls
# back to the profile's minimum declared stage so e.g. info-find
# (stages:[S1]) still stages a claimable envelope.
STAGED_STAGE_ORDER = ("S0", "S1", "S2", "S3", "S4", "S5")
# Envelope stage — lane_gate.admit is an exact-match gate, so a pin
# the lane has not promoted to makes the card wait (visibly, no
# attempts burned) rather than run. S3 remains the target: it is the
# first stage that runs WITHOUT a per-job independent_devin verifier
# (S2 requires one — not a free lane at all), and idc02's lane is
# legitimately unpromoted at S2 (2026-10 rollback on mutating-command
# safety failures; promotion review evidence missing as of 2026-12).
# The knob exists for the promotion day and for pilots; the rate-limit
# fix is executor-scoped claiming in runner-agent, not re-staging.
# (devin-lane-rate-limit-governance investigation, 2026-12-13)
STAGED_STAGE = os.environ.get("OPENCODE_STAGED_STAGE", "S3")
LANE_PROFILE_DEFAULT = {"free_lane": "ops-readonly"}
# action keys board-api's /card write door accepts (mirror of
# board-api.ACTION_KEYS) — status/runner/task_id/attempts stay
# board-owned and are never caller-settable.
ENVELOPE_ACTION_KEYS = (
    "type", "repo", "host", "labels", "button", "model", "executor",
    "agent_profile", "profile", "target_host", "artifact", "task_class",
    "prompt", "expect", "lane", "subject_host", "llm_key_alias",
    "lane_envelope", "nlm_notebook", "nlm_source_file",
    "nlm_source_text", "nlm_source_url")


def _profile_spec(profile: str) -> dict[str, Any] | None:
    """Canonical staged-profile spec from profile.yml — the same file
    the runner's check_envelope validates against."""
    if profile not in STAGED_PROFILES:
        return None
    path = PROFILES_DIR / profile / "profile.yml"
    try:
        prof = yaml.safe_load(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(prof, dict):
        return None
    model = prof.get("model") if isinstance(prof.get("model"), dict) else {}
    art = prof.get("artifact") if isinstance(prof.get("artifact"), dict) else {}
    ver = prof.get("verifier") if isinstance(prof.get("verifier"), dict) else {}
    esc = prof.get("escalation") if isinstance(prof.get("escalation"), dict) else {}
    th = prof.get("target_host") if isinstance(prof.get("target_host"), dict) else {}
    mcp = prof.get("mcp") if isinstance(prof.get("mcp"), dict) else {}
    stages = tuple(s for s in (prof.get("stages") or ())
                   if s in STAGED_STAGE_ORDER)
    return {
        "id": profile,
        "task_classes": tuple(prof.get("task_classes") or ()),
        "providers": tuple(prof.get("providers") or ()),
        "models": tuple(model.get("allowed") or ()),
        "artifact_dirs": tuple(art.get("dirs") or ()),
        "artifact_schema": str(art.get("schema") or ""),
        "verifier": dict(ver),
        "max_retries": int(esc.get("max_retries") or 0),
        "default_model": str(model.get("default") or ""),
        "stages": stages,
        "mcp_allowed": tuple(mcp.get("allowed") or ()),
        "target_host_allowed": tuple(th.get("allowed") or ()),
    }


def admitted_profiles() -> list[str]:
    return [p for p in STAGED_PROFILES if _profile_spec(p) is not None]


def _artifact_dir_for(art: str, dirs: tuple) -> str | None:
    for d in dirs:
        if art.startswith(d):
            return d
    return None


def _staged_mcp_allowlist(spec: dict[str, Any], stage: str) -> list:
    """prof.mcp.allowed narrowed to the tools the declared stage
    permits — the same derivation dispatch_repos._lane_envelope_plan
    writes at queue time (OPS-3530 ph.3). Empty when the stage permits
    nothing or dispatch_repos can't be imported — a narrowing never
    widens, so the safe floor is []."""
    try:
        import dispatch_repos as dr
        permitted = set(dr._staged_stage_mcp_tools(stage))
    except Exception:
        permitted = set()
    return [str(t) for t in spec["mcp_allowed"] if str(t) in permitted]


def _staged_code_intent(card: dict[str, Any],
                        provided: dict[str, Any]) -> bool:
    """True when the card reads as branch/code-class work — such cards
    can never be served by a staged read_only/report envelope: the
    lane's writable roots are evals/opencode-lane/out/ + reports/ and
    branch-code is status:disabled below S5
    (classifier-staging-impossible-envelopes, OPS-2338). Mirrors the
    queue-time gate in dispatch_repos._lane_envelope_plan; lazy import
    keeps this module loadable where dispatch_repos isn't, and a
    missing module fails OPEN here because this draft path writes
    nothing — the queue path is the hard gate."""
    try:
        import dispatch_repos as dr
        fn = getattr(dr, "lane_code_intent", None)
    except Exception:
        fn = None
    if fn is None:
        return False
    text = " ".join(str(x) for x in (
        card.get("title"), card.get("brief"), card.get("spec"),
        card.get("note"), provided.get("prompt")) if x)
    return bool(fn(text))


def build_staged_action(card: dict[str, Any],
                        provided: dict[str, Any],
                        ) -> tuple[dict[str, Any], list[str], list[str]]:
    """Merge caller fields over the card's existing action and grow a
    complete lane_envelope for the admitted staged profiles.
    Returns (payload, problems, notes). payload carries board-api
    ACTION_KEYS only — lifecycle fields stay board-owned."""
    cid = str(card.get("id") or "")
    merged = {k: v for k, v in _card_action(card).items()
              if k in ENVELOPE_ACTION_KEYS}
    problems: list[str] = []
    notes: list[str] = []
    unknown = sorted(set(provided) - set(ENVELOPE_ACTION_KEYS))
    for k in unknown:
        notes.append(f"ignored non-action field {k!r}")
    for k, v in provided.items():
        if k in ENVELOPE_ACTION_KEYS:
            merged[k] = v
    if "lane_envelope" in provided:
        notes.append("caller-supplied lane_envelope replaced by the "
                     "generated staged envelope")

    executor = str(merged.get("executor") or "").strip()
    lane = str(merged.get("lane") or "").strip()
    profile = str(merged.get("agent_profile")
                  or merged.get("profile") or "").strip()
    if not executor:
        if profile in STAGED_PROFILES or lane in LANE_PROFILE_DEFAULT:
            executor = "opencode"
            merged["executor"] = executor
            notes.append("executor defaulted to opencode for the staged "
                         "profile lane")
        else:
            problems.append(
                "action.executor required — staged OpenCode dispatch "
                "needs executor=opencode plus a resolvable profile")
    if executor == "opencode":
        if not profile:
            profile = LANE_PROFILE_DEFAULT.get(lane, "")
            if profile:
                merged["agent_profile"] = profile
                notes.append(f"profile resolved from lane {lane!r}: "
                             f"{profile}")
        merged["agent_profile"] = profile or merged.get("agent_profile")
        spec = _profile_spec(profile)
        if spec is None:
            problems.append(
                f"profile {profile or '(none)'} is not admitted for "
                f"staged dispatch — admitted: {admitted_profiles()}")
        elif _staged_code_intent(card, provided):
            problems.append(
                "work-type gate: the card reads as branch/code-class "
                "work — a staged envelope only admits read_only/report "
                "artifacts under evals/opencode-lane/out/ + reports/ "
                "and branch-code is disabled below S5, so no envelope "
                "is possible at any current stage; route it "
                "executor=devin or a branch_code profile instead")
        else:
            merged.setdefault("type", "dispatch")
            model = str(merged.get("model")
                        or spec["default_model"]).strip()
            provider = (model.split("/", 1)[0] if "/" in model
                        else "devin")
            if model not in spec["models"]:
                problems.append(
                    f"model {model!r} is not allowed for profile "
                    f"{profile}")
            if provider not in spec["providers"]:
                problems.append(
                    f"provider {provider!r} is not allowed for profile "
                    f"{profile}")
            merged["model"] = model
            th = str(merged.get("target_host") or "").strip()
            if not th:
                th = STAGED_TARGET_HOST
                merged["target_host"] = th
                notes.append(f"target_host defaulted to {STAGED_TARGET_HOST} "
                             "(the only host admitted for staged S3 "
                             "dispatch today)")
            elif th != STAGED_TARGET_HOST:
                problems.append(
                    f"target_host {th!r} is not admitted — staged S3 "
                    f"dispatch currently requires {STAGED_TARGET_HOST}")
            if spec["target_host_allowed"] and th not in \
                    spec["target_host_allowed"]:
                problems.append(
                    f"target_host {th!r} is outside profile "
                    f"{profile}'s allowed hosts "
                    f"{list(spec['target_host_allowed'])}")
            stage = STAGED_STAGE if STAGED_STAGE in spec["stages"] \
                else min(spec["stages"], key=STAGED_STAGE_ORDER.index,
                         default="")
            if not stage:
                problems.append(
                    f"profile {profile} declares no admitted stage")
            mcp_allow = _staged_mcp_allowlist(spec, stage)
            art = str(merged.get("artifact")
                      or merged.get("output_artifact") or "").strip()
            if not art:
                problems.append(
                    "action.artifact required — a repo-relative path "
                    "under " + "/".join(spec["artifact_dirs"]))
            elif (art.startswith("/") or ".." in art.split("/")
                  or _artifact_dir_for(art, spec["artifact_dirs"])
                  is None):
                problems.append(
                    f"artifact {art!r} must be a safe repo-relative "
                    "path under " + "/".join(spec["artifact_dirs"]))
            tc = str(merged.get("task_class") or "read_only").strip()
            if tc not in ("read_only", "report"):
                problems.append(
                    "opencode task_class must be read_only or report")
            elif tc not in spec["task_classes"]:
                problems.append(
                    f"task_class {tc!r} not admitted for profile "
                    f"{profile}")
            merged["task_class"] = tc
            if not merged.get("repo"):
                problems.append("action.repo required (dispatch "
                                "whitelist: chaba, ada-voice, ...)")
            art_dir = (_artifact_dir_for(art, spec["artifact_dirs"])
                       or spec["artifact_dirs"][0])
            merged["lane_envelope"] = {
                "id": f"s3-{cid}-{profile}"[:80],
                "card": cid,
                "task_class": tc,
                "stage": stage,
                "target_host": STAGED_TARGET_HOST,
                "executor": "opencode",
                "profile": profile,
                "model": model,
                "provider": provider,
                "unattended": True,
                "mcp_allowlist": mcp_allow,
                "allowed_paths": [art_dir],
                "artifact": {"path": art,
                             "schema": spec["artifact_schema"]},
                "verifier": dict(spec["verifier"]),
                "escalation": {
                    "on_fail": "manual",
                    "allowed_on_fail": ["manual", "devin",
                                        "retry_then_manual", "hold"],
                    "max_retries": spec["max_retries"],
                },
                "rollback": {"kind": "none"},
                "heartbeat": {"required": True, "stale_s": 300},
                "timeout_s": 420,
            }
    elif executor:
        notes.append(f"executor {executor!r} does not use "
                     "lane_envelope — staged envelope not generated")
    return ({k: v for k, v in merged.items()
             if k in ENVELOPE_ACTION_KEYS}, problems, notes)


def envelope_draft(card: dict[str, Any],
                   provided: dict[str, Any]) -> dict[str, Any]:
    """Build a complete dispatch action (including action.lane_envelope)
    for a card — read-only, writes nothing."""
    payload, problems, notes = build_staged_action(card, provided or {})
    missing = dispatch_missing(payload)
    state, runner = _card_action_state(card)
    ok = not problems and not missing
    return {
        "ok": ok,
        "operation": "envelope-draft",
        "card": {"id": card.get("id"), "ref": card.get("ref"),
                 "title": card.get("title")},
        "action_status": state,
        "runner": runner or None,
        "action": payload,
        "missing_fields": missing,
        "problems": problems,
        "notes": notes,
        "admitted_profiles": admitted_profiles(),
        "staged_target_host": STAGED_TARGET_HOST,
        "next_safe_action": (
            "review the action payload; on approval call "
            "ada_envelope_stage with the same action and "
            "confirmed=true — it writes the envelope AND queues the "
            "card in one board-api call" if ok else
            "fix missing_fields/problems and re-draft; nothing was "
            "written"),
        "mutations_performed": [],
    }
