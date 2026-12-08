#!/usr/bin/env python3
"""mcp-fleet-findings.py — open fleet findings -> deduped board-api cards/inbox.

Consumer for the daily mcp-fleet-report job (card
nesttools-fleet-findings-triage-loop, option C hybrid). Reads the L2 meta
(reports/mcp-fleet/meta.yml -> extra.findings, written by
scripts/mcp-inventory.py --consolidate) and acts ONLY on findings whose
human-owned triage state is ``open`` with no ``triage.card`` recorded:

  severity >= fleet_observation.finding_consumer.card_min_severity
      -> ensure ONE backlog card per finding via board-api /card.
         Card id = finding id (``mcp-<host>-<kind>`` — stable per
         host+kind), so repeat runs dedupe naturally: missing -> create,
         done -> reopen (the finding is still open in a FRESH report —
         that is the live verification), open -> comment only when the
         finding's server set changed. Suppressed and carded findings
         are never touched.
  below the floor (or digest disabled)
      -> folded into ONE signature-deduped board-api /inbox note —
         the digest lane, same pattern as scripts/nesttools/
         parity-delta.py. Posted only when the below-floor set changes.

The producer emits only ``info``/``warn`` severities today, so the
declared floor in ssot.mcp.yml is ``warn``: every actionable open
finding cards, ``info`` (usually intentional local tooling) digests.

Boundaries: triage state (fleet_observation.finding_triage) is
human-owned — this consumer never writes it, never writes card workflow
fields it did not create, and never edits report artifacts. A stale meta
(older than --max-age-hours) is never acted on.

Usage:
  mcp-fleet-findings.py [--meta PATH] [--ssot PATH] [--state PATH]
                        [--min-severity SEV] [--max-age-hours N]
                        [--no-card] [--no-digest] [--dry-run] [--json]

Env: BOARD_API (default https://idc03.taila0626a.ts.net:10000),
     MCP_FLEET_FINDINGS_STATE (default ~/var/chaba/mcp-fleet-findings.json)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
META = REPO / "reports" / "mcp-fleet" / "meta.yml"
SSOT_MCP = REPO / "docs" / "ssot" / "infrastructure" / "ssot.mcp.yml"
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
STATE = Path(os.environ.get(
    "MCP_FLEET_FINDINGS_STATE",
    str(Path.home() / "var/chaba/mcp-fleet-findings.json")))

SEVERITY_RANK = {"info": 0, "warn": 1, "critical": 2}
DEFAULT_FLOOR = "warn"
DEFAULT_MAX_AGE_H = 36.0
ACTOR = "chaba"


# ---------------------------------------------------------------- helpers

def http_json(method: str, url: str, body: dict | None = None,
              timeout: int = 30) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {"http": r.status, "ok": 200 <= r.status < 300,
                    "body": json.loads(r.read() or b"{}")}
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return {"http": e.code, "ok": False, "body": payload}
    except Exception as exc:
        return {"http": 0, "ok": False, "body": {}, "error": str(exc)}


def load_yaml(path: Path) -> dict:
    try:
        return yaml.safe_load(Path(path).read_text()) or {}
    except Exception:
        return {}


def meta_age_hours(meta: dict, now: datetime | None = None) -> float | None:
    """Age of meta.generated_at in hours; None when unparseable."""
    raw = str(meta.get("generated_at") or "")
    try:
        gen = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if gen.tzinfo is None:
        gen = gen.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return (now - gen).total_seconds() / 3600.0


def sev_rank(severity) -> int:
    return SEVERITY_RANK.get(str(severity or "info").lower(), 0)


def floor_rank(floor: str) -> int:
    return sev_rank(floor) if floor in SEVERITY_RANK else sev_rank(DEFAULT_FLOOR)


# ---------------------------------------------------------------- findings

def actionable(findings: list, floor: str) -> tuple[list, list]:
    """Split findings into (cardable, digestible) OPEN sets.

    Only triage.state == 'open' with no triage.card is actionable —
    suppressed never re-cards, carded never duplicates (both are the
    human-owned boundary declared in ssot.mcp.yml).
    """
    cardable, digest = [], []
    for f in findings or []:
        if not isinstance(f, dict):
            continue
        triage = f.get("triage") or {}
        if str(triage.get("state") or "open") != "open":
            continue
        if str(triage.get("card") or ""):
            continue
        (cardable if sev_rank(f.get("severity")) >= floor_rank(floor)
         else digest).append(f)
    return cardable, digest


def _sig_item(f: dict) -> dict:
    """Canonical dedupe identity — volatile detail text excluded; the
    server set stays because a changed failing/missing set is a new
    signal worth one comment."""
    return {"id": f.get("id"), "severity": f.get("severity"),
            "servers": sorted(f.get("servers") or [])}


def signature(items: list) -> str:
    slim = sorted((_sig_item(f) for f in items),
                  key=lambda d: json.dumps(d, sort_keys=True, default=str))
    return hashlib.sha256(
        json.dumps(slim, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


# ---------------------------------------------------------------- board-api

def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error' for one card id."""
    res = http_json("GET", f"{BOARD_API}/card/{card_id}", timeout=20)
    if res.get("http") == 404:
        return "missing"
    card = (res.get("body") or {}).get("card") or {}
    if res.get("ok") and card:
        return "done" if card.get("column") == "done" else "open"
    return "error"


def post_door(path: str, body: dict) -> tuple[bool, str]:
    res = http_json("POST", f"{BOARD_API}{path}", body, timeout=30)
    ok = bool(res.get("ok")) or res.get("http") == 200
    msg = str((res.get("body") or {}).get("message")
              or res.get("error") or res.get("http"))
    return ok, msg


def _card_body(f: dict, meta_generated: str) -> dict:
    fid = str(f.get("id") or "")
    sev = str(f.get("severity") or "info")
    servers = ", ".join(f.get("servers") or []) or "none"
    # board-api truncates brief at 600 chars — keep the triage
    # instruction inside that budget.
    brief = (
        "Auto-filed by scripts/mcp-fleet-findings.py (daily "
        f"mcp-fleet-report, meta {meta_generated[:10]}). "
        f"{str(f.get('detail') or '')[:160]} — servers: "
        f"{servers[:200]}. Evidence: reports/mcp-fleet/"
        "MCP-FLEET-REPORT.md on the job host + "
        "Reports:Fleet-MCP-Inventory wiki. Finding id " + fid +
        " is stable per host+kind. When worked, set "
        "fleet_observation.finding_triage." + fid +
        ".state=carded card=" + fid + " in ssot.mcp.yml. Close "
        "when the finding clears.")[:590]
    return {
        "id": fid[:120],
        "title": (f"MCP fleet finding {fid}: "
                  f"{f.get('kind')} on {f.get('host')}")[:120],
        "column": "backlog",
        "priority": "high" if sev == "critical" else "medium",
        "tags": ["mcp-fleet", "auto", "by:mcp-fleet-findings"],
        "brief": brief,
        "note": (f"fleet finding {fid} sev={sev} "
                 f"kind={f.get('kind')} host={f.get('host')} "
                 f"servers={servers}"[:500]),
        "text": "auto-card from mcp-fleet-findings",
        "from": ACTOR,
    }


def ensure_card(f: dict, meta_generated: str,
                card_sigs: dict, dry_run: bool) -> str:
    """Create-or-update the backlog card for one actionable finding.

    card_sigs maps finding id -> last-seen signature so an unchanged
    open card is left alone (no daily comment spam — the card itself
    is the durable signal).
    """
    fid = str(f.get("id") or "")
    if not fid:
        return "no-id"
    sig = signature([f])
    state = card_state(fid)
    if state == "missing":
        if dry_run:
            return "would-card"
        ok, msg = post_door("/card", _card_body(f, meta_generated))
        if ok:
            card_sigs[fid] = sig
            return "carded"
        if "exists" not in msg:
            return f"card-failed: {msg}"
        state = card_state(fid)  # raced — the card appeared mid-run
    servers = ", ".join(f.get("servers") or []) or "none"
    text = (f"[mcp-fleet] finding still open — {f.get('kind')} on "
            f"{f.get('host')}, sev={f.get('severity')}, "
            f"servers: {servers}. Report: reports/mcp-fleet/"
            "MCP-FLEET-REPORT.md")[:500]
    if state == "done":
        # The finding is open in a FRESH meta — that is the live check;
        # no extra probe needed before reopening.
        if dry_run:
            return "would-reopen"
        ok, msg = post_door("/action", {
            "id": fid, "do": "move", "column": "backlog",
            "from": ACTOR,
            "reason": "mcp-fleet finding still open in latest report"})
        if ok:
            post_door("/comment", {"id": fid, "from": ACTOR, "text": text})
            card_sigs[fid] = sig
            return "reopened"
        return f"reopen-failed: {msg}"
    if state in ("open", "error"):
        if card_sigs.get(fid) == sig:
            return "exists-unchanged"
        if dry_run:
            return "would-comment"
        ok, msg = post_door("/comment", {"id": fid, "from": ACTOR,
                                         "text": text})
        if ok:
            card_sigs[fid] = sig
            return "commented"
        return f"comment-failed: {msg}"
    return f"unknown-state: {state}"


# ---------------------------------------------------------------- digest

def digest_text(digest: list, carded_count: int, floor: str,
                meta_generated: str) -> str:
    lines = [f"mcp-fleet findings digest ({meta_generated[:10]}): "
             f"{len(digest)} open below card floor '{floor}'"
             + (f"; {carded_count} carded finding(s) have cards"
                if carded_count else "")]
    ordered = sorted(digest, key=lambda f: (
        -sev_rank(f.get("severity")), str(f.get("id"))))
    for i, f in enumerate(ordered[:8], 1):
        servers = ", ".join(f.get("servers") or []) or "none"
        lines.append(f"{i}. [{f.get('severity')}] {f.get('id')} "
                     f"{f.get('host')}: {str(f.get('detail') or '')[:140]}"
                     f" — servers: {servers}")
    if len(ordered) > 8:
        lines.append(f"… +{len(ordered) - 8} more — see "
                     "reports/mcp-fleet/MCP-FLEET-REPORT.md and "
                     "Reports:Fleet-MCP-Inventory")
    return "\n".join(lines)[:3900]


def digest_priority(digest: list) -> str:
    top = max((sev_rank(f.get("severity")) for f in digest), default=0)
    return {2: "high", 1: "medium"}.get(top, "low")


def post_inbox(text: str, priority: str) -> bool:
    body = {"text": text, "label": "mcp-fleet-findings",
            "priority": priority,
            "tags": ["mcp-fleet", "observability", "auto"],
            "owner": "tony", "session": "mcp-fleet-report"}
    res = http_json("POST", f"{BOARD_API}/inbox", body, timeout=30)
    if res.get("ok"):
        print(f"[+] inbox digest posted (http {res.get('http')})",
              file=sys.stderr)
        return True
    print(f"[!] inbox post failed: http={res.get('http')} "
          f"{res.get('error') or res.get('body')}", file=sys.stderr)
    return False


# ---------------------------------------------------------------- config

def consumer_config(ssot: dict) -> dict:
    cfg = ((ssot.get("fleet_observation") or {})
           .get("finding_consumer") or {})
    floor = str(cfg.get("card_min_severity") or DEFAULT_FLOOR)
    return {
        "floor": floor if floor in SEVERITY_RANK else DEFAULT_FLOOR,
        "digest": bool(cfg.get("digest", True)),
        "max_age_hours": float(cfg.get("max_meta_age_hours")
                               or DEFAULT_MAX_AGE_H),
    }


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--meta", default=str(META),
                    help="L2 meta.yml written by mcp-inventory --consolidate")
    ap.add_argument("--ssot", default=str(SSOT_MCP))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--min-severity", default=None,
                    help="override fleet_observation.finding_consumer."
                         "card_min_severity (info|warn|critical)")
    ap.add_argument("--max-age-hours", type=float, default=None)
    ap.add_argument("--no-card", action="store_true",
                    help="skip auto-card even for floor+ findings")
    ap.add_argument("--no-digest", action="store_true",
                    help="skip the /inbox digest note")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print; no posts, no state write")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    meta_path = Path(args.meta)
    if not meta_path.exists():
        print(f"[!] no meta at {meta_path} — run "
              "mcp-inventory.py --consolidate first", file=sys.stderr)
        return 1
    meta = load_yaml(meta_path)
    extra = meta.get("extra") or {}
    findings = extra.get("findings")
    if findings is None:
        print(f"[!] {meta_path} predates the findings export "
              "(extra.findings) — rerun mcp-inventory.py "
              "--consolidate", file=sys.stderr)
        return 3

    cfg = consumer_config(load_yaml(Path(args.ssot)))
    floor = args.min_severity or cfg["floor"]
    max_age = args.max_age_hours or cfg["max_age_hours"]

    age = meta_age_hours(meta)
    if age is None or age > max_age:
        print(f"[!] meta generated_at={meta.get('generated_at')!r} "
              f"age={age if age is None else round(age, 1)}h > "
              f"{max_age}h — refusing to act on stale findings",
              file=sys.stderr)
        return 2

    meta_generated = str(meta.get("generated_at") or "")
    open_findings = [f for f in findings
                     if str((f.get("triage") or {}).get("state")
                            or "open") == "open"]
    cardable, digest = actionable(findings, floor)

    state_path = Path(args.state)
    prev_state = {}
    if state_path.exists():
        try:
            prev_state = json.loads(state_path.read_text())
        except Exception:
            prev_state = {}
    card_sigs = dict(prev_state.get("cards") or {})
    prev_sig = prev_state.get("digest_sig")

    result = {
        "meta": str(meta_path), "generated_at": meta_generated,
        "floor": floor, "open": len(open_findings),
        "cardable": len(cardable), "digest": len(digest),
        "actions": [], "digest_posted": False, "dry_run": args.dry_run,
    }

    if not args.json:
        print(f"[*] mcp-fleet findings {meta_generated[:10]}: "
              f"{len(open_findings)} open "
              f"({len(cardable)} >= '{floor}' -> card, "
              f"{len(digest)} -> digest)")
        for f in sorted(cardable + digest,
                        key=lambda x: str(x.get("id"))):
            t = f.get("triage") or {}
            print(f"    {f.get('id')} sev={f.get('severity')} "
                  f"state={t.get('state')} card={t.get('card') or '-'}")

    if args.dry_run:
        result["dry_run"] = True
        return 0

    # --- card pass: every run, idempotent per finding id
    if cardable and not args.no_card:
        for f in sorted(cardable, key=lambda x: str(x.get("id"))):
            status = ensure_card(f, meta_generated, card_sigs,
                                 dry_run=False)
            result["actions"].append({"id": f.get("id"), "action": status})
            if not args.json:
                print(f"    card {f.get('id')}: {status}")

    # --- digest pass: signature-deduped, only when the below-floor set
    # changes (and only when non-empty — resolution needs no note)
    digest_sig = signature(digest) if digest else ""
    if digest and cfg["digest"] and not args.no_digest \
            and digest_sig != prev_sig:
        text = digest_text(digest, len(cardable), floor, meta_generated)
        result["digest_posted"] = post_inbox(
            text, digest_priority(digest))
    result["digest_sig"] = digest_sig

    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "digest_sig": digest_sig,
            "at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "meta_generated_at": meta_generated,
            "open": len(open_findings),
            "cardable": len(cardable), "digest": len(digest),
            "digest_posted": result["digest_posted"],
            "cards": card_sigs,
            "actions": result["actions"],
        }, indent=1))
        tmp.replace(state_path)
    except OSError as exc:
        print(f"[!] state write failed: {exc}", file=sys.stderr)

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
