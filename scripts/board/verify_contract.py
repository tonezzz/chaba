#!/usr/bin/env python3
"""verify: contract — the machine-checkable done-condition on kanban cards
(card goal-driven-auto-closeout-pipeline / OPS-1893).

`verify:` on a card accepts TWO shapes:

  verify: "prose criterion"            # legacy scalar — the release-
                                       # lifecycle gate
                                       # (scripts/ada/lifecycle-check.py
                                       # verify_gate + board-invariants V1)
                                       # owns it. Untouched by this module.

  verify:                              # NEW structured contract — what
    checks:                            # verify-closeout runs post-merge
      - {id: svc-health,               # from the exec checkout
         check: "http 200 https://…/health"}
      - {id: jobs-manifest,
         check: "ssot-check docs/ssot/infrastructure/ssot.jobs.yml has jobs"}
    deploy_hosts: [idc03]              # optional — deploy-window batches
                                       # ONE render-jobs --install +
                                       # repo-sync converge per host

A bare list of {id, check} maps is accepted as shorthand for
{checks: [...]}.

Close ownership: a verified dispatch card carrying a structured verify:
is HELD in review by merge-sweep (never auto-closed there) and closed by
verify-closeout.py via board-api POST /verify-close — which re-checks
close_gate() under the write flock so the lane/recoverability/request
gates can't be raced. Cards failing any check land in review with the
failing evidence, never silent done.

Safety boundary (same class rules as OPS-1726 / emergency-brake):
auto-close only when the card's action.lane is in the declared
auto_close_lanes set (ssot.kanban.yml verify_closeout block — default
{free_lane}) AND recoverability is not in the never-auto-close set
(default {R3, R4} — secrets/identity and prod/destructive/deploy).
Verify commands themselves stay read-only / --check-first per card spec.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import goals as goallib  # noqa: E402 — scripts/lib/goals.py check grammar

REPO = Path(os.environ.get(
    "CHABA_REPO", str(Path(__file__).resolve().parents[2])))
KANBAN_SSOT = REPO / "docs" / "ssot" / "kanban" / "ssot.kanban.yml"

# Defaults mirror the spec: "auto-close only for lanes declared
# auto_close_ok (free_lane default); prod/destructive/spend cards still
# require human gate". The SSOT block overrides; a missing/unreadable
# file falls back to these (fail toward the declared default, not open).
DEFAULT_AUTO_CLOSE_LANES = frozenset({"free_lane"})
DEFAULT_NEVER_AUTO_CLOSE = frozenset({"R3", "R4"})

_policy_cache: dict = {"mtime": None, "data": {}}


def _load_policy() -> dict:
    """verify_closeout block of ssot.kanban.yml, mtime-cached."""
    try:
        mt = KANBAN_SSOT.stat().st_mtime
    except OSError:
        return {}
    if _policy_cache["mtime"] == mt:
        return _policy_cache["data"]
    import yaml
    try:
        data = yaml.safe_load(KANBAN_SSOT.read_text()) or {}
    except Exception:
        data = {}
    block = data.get("verify_closeout") if isinstance(data, dict) else None
    _policy_cache.update(mtime=mt,
                         data=block if isinstance(block, dict) else {})
    return _policy_cache["data"]


def auto_close_lanes() -> frozenset:
    raw = _load_policy().get("auto_close_lanes")
    if isinstance(raw, list) and raw:
        return frozenset(str(x).strip() for x in raw if str(x).strip())
    return DEFAULT_AUTO_CLOSE_LANES


def never_auto_close() -> frozenset:
    raw = _load_policy().get("never_auto_close_recoverability")
    if isinstance(raw, list) and raw:
        return frozenset(str(x).strip().upper() for x in raw
                         if str(x).strip())
    return DEFAULT_NEVER_AUTO_CLOSE


def is_structured(card: dict) -> bool:
    """True when card['verify'] is the machine-checkable block (dict or
    bare checks list) — not the legacy prose scalar."""
    v = (card or {}).get("verify")
    return isinstance(v, (dict, list))


def normalize_verify(raw) -> tuple[list[dict], list[str], list[str]]:
    """Raw verify: value -> (checks, deploy_hosts, errors).

    checks entries normalize to {id, check} — the goals grammar.
    deploy_hosts is a list of host ids (ssot.jobs.yml keys). Prose
    scalars return ([], [], ['prose — not a structured verify: block']).
    """
    if isinstance(raw, str) or raw is None:
        return [], [], ["verify: is prose, not a structured block"]
    if isinstance(raw, list):
        block = {"checks": raw}
    elif isinstance(raw, dict):
        block = raw
    else:
        return [], [], [f"verify: must be a string, a checks list, or "
                        f"a map — got {type(raw).__name__}"]

    checks_raw = block.get("checks")
    if checks_raw is None and isinstance(raw, list):
        checks_raw = raw
    if not isinstance(checks_raw, list) or not checks_raw:
        return [], [], ["verify.checks must be a non-empty list of "
                        "{id, check} maps"]

    checks, errors = [], []
    for i, g in enumerate(checks_raw):
        if not isinstance(g, dict):
            errors.append(f"verify.checks[{i}]: needs {{id, check}}")
            continue
        gid = str(g.get("id") or "").strip()
        check = g.get("check")
        if not gid:
            errors.append(f"verify.checks[{i}]: missing id")
            continue
        if not isinstance(check, str) or not check.strip():
            errors.append(f"verify {gid}: missing check")
            continue
        try:
            goallib.parse_check(check)
        except ValueError as e:
            errors.append(f"verify {gid}: {e}")
            continue
        checks.append({"id": gid, "check": check.strip()})

    hosts_raw = block.get("deploy_hosts") or []
    deploy_hosts = []
    if not isinstance(hosts_raw, list):
        errors.append("verify.deploy_hosts must be a list of host ids")
    else:
        for h in hosts_raw:
            h = str(h or "").strip()
            if not h:
                continue
            if any(c in h for c in " \t\n'\""):
                errors.append(f"verify.deploy_hosts: bad host id {h!r}")
                continue
            deploy_hosts.append(h)
    return checks, deploy_hosts, errors


def validate_verify(raw) -> tuple[dict | None, list[str]]:
    """board-api door: raw verify: -> (normalized block | None, errors).

    Returns (None, []) for legacy prose scalars — they pass through
    untouched (the lifecycle gate owns them). Structured values must
    fully validate or the create/update is rejected."""
    if isinstance(raw, str) or raw is None:
        return None, []
    checks, hosts, errors = normalize_verify(raw)
    if errors:
        return None, errors
    return {"checks": checks, "deploy_hosts": hosts}, []


def verify_block(card: dict) -> dict | None:
    """Normalized structured verify for a card, or None when the card
    carries prose/no verify:. Re-validates — a hand-edited card can
    carry a malformed block; callers must treat None as 'not ours'."""
    if not is_structured(card):
        return None
    block, errors = validate_verify(card.get("verify"))
    return None if errors else block


def _open_blockers(card: dict) -> list[str]:
    """Open requests + unanswered ask — parity with
    merge-sweep.close_hold_reason / kanban-act.gate_hold_reason."""
    out = [
        str(r.get("id") or r.get("ask", "?"))[:30]
        for r in card.get("requests") or []
        if isinstance(r, dict)
        and (r.get("status") or "open") != "answered"]
    ask = card.get("ask") or {}
    if (isinstance(ask, dict) and ask.get("question")
            and (ask.get("status") or "open") != "answered"):
        out.append("ask")
    return out


def close_gate(card: dict) -> tuple[bool, str]:
    """(ok, reason) — may verify-closeout close this card?

    Every condition must hold; the reason names the FIRST failing gate
    so card comms can say exactly why a human is still needed.
    """
    block = verify_block(card)
    if block is None:
        return False, "no valid structured verify: block"
    col = str(card.get("column") or "")
    if col not in ("doing", "review"):
        return False, f"column={col or '?'} — verify-closeout owns " \
                      "doing/review only"
    a = card.get("action") or {}
    if not isinstance(a, dict):
        a = {}
    if str(a.get("type") or "") != "dispatch":
        return False, f"action.type={a.get('type') or '?'} — not a " \
                      "dispatch card"
    if a.get("verified") is not True:
        return False, "action.verified is not true — merge not proven"
    lane = str(a.get("lane") or "").strip()
    if lane not in auto_close_lanes():
        return False, (f"lane {lane or '(unset)'} not in "
                       f"auto_close_lanes {sorted(auto_close_lanes())}")
    rec = str(card.get("recoverability") or "").strip().upper()
    if rec in never_auto_close():
        return False, (f"recoverability {rec} — never auto-close "
                       "(prod/destructive/secrets class)")
    kind = str(card.get("review_kind") or "verify").strip().lower()
    if kind != "verify":
        return False, f"review_kind={kind} — human-gated"
    blockers = _open_blockers(card)
    if blockers:
        return False, f"open request(s) {blockers} block close"
    return True, ""


def fail_signature(results: list[dict]) -> str:
    """Stable signature of a failing check set — comms debounce key so
    a re-run reporting the same failures doesn't spam the card."""
    parts = []
    for r in results or []:
        if isinstance(r, dict) and r.get("ok") is not True:
            parts.append(f"{r.get('id')}:{(r.get('evidence') or '')[:60]}")
    return "|".join(sorted(parts))


def _selftest() -> None:
    card = {"id": "x", "column": "review",
            "action": {"type": "dispatch", "verified": True,
                       "lane": "free_lane"},
            "verify": {"checks": [{"id": "a",
                                   "check": "file-exists /tmp"}]}}
    ok, why = close_gate(card)
    assert ok, why
    assert is_structured(card)
    # prose stays legacy
    card2 = dict(card, verify="run the thing")
    assert not is_structured(card2)
    ok, why = close_gate(card2)
    assert not ok
    # lane gate
    card3 = dict(card)
    card3["action"] = dict(card["action"], lane="paid_frontier")
    ok, why = close_gate(card3)
    assert not ok and "auto_close_lanes" in why, why
    # recoverability gate
    card4 = dict(card, recoverability="R4")
    ok, why = close_gate(card4)
    assert not ok and "R4" in why, why
    # merge not proven
    card5 = dict(card)
    card5["action"] = dict(card["action"], verified=False)
    ok, _ = close_gate(card5)
    assert not ok
    # open request blocks
    card6 = dict(card, requests=[{"id": "q1", "status": "open"}])
    ok, why = close_gate(card6)
    assert not ok and "q1" in why, why
    # bare list shorthand
    card7 = dict(card, verify=[{"id": "a", "check": "file-exists /tmp"}])
    ok, why = close_gate(card7)
    assert ok, why
    # validation errors
    blk, errs = validate_verify({"checks": [{"id": "a"}]})
    assert blk is None and errs
    blk, errs = validate_verify("prose")
    assert blk is None and not errs
    blk, errs = validate_verify({"checks": [{"id": "a",
                                             "check": "file-exists /tmp"}],
                                 "deploy_hosts": ["idc03"]})
    assert blk and blk["deploy_hosts"] == ["idc03"] and not errs
    print("verify_contract selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print(__doc__)
